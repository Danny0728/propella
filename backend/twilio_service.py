import os
import logging
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Dial
from database import call_logs_collection, users_collection, twilio_numbers_collection
from models import generate_uuid
from datetime import datetime

logger = logging.getLogger(__name__)

TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_PHONE_NUMBER = os.environ.get("TWILIO_PHONE_NUMBER", "")
APP_DOMAIN = os.environ.get("APP_DOMAIN", "")

def get_twilio_client():
    if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
        return Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    return None

async def make_outbound_call(agent_id: str, phone_number: str, lead_id: str = None):
    """Bridge call: Twilio calls agent's phone first, then connects to client."""
    client = get_twilio_client()
    if not client:
        raise Exception("Twilio client not configured")

    agent = await users_collection.find_one({"id": agent_id})
    if not agent:
        raise Exception("Agent not found")

    agent_phone = agent.get("phone")
    if not agent_phone:
        raise Exception("Agent has no personal phone number set. Please update your profile.")

    from_number = TWILIO_PHONE_NUMBER
    if not from_number:
        raise Exception("No Twilio number configured in .env")

    base_url = f"https://{APP_DOMAIN}" if APP_DOMAIN else ""
    if not base_url:
        raise Exception("APP_DOMAIN not set in .env")

    from urllib.parse import quote
    bridge_url = f"{base_url}/api/twilio/bridge?to={quote(phone_number)}&twilio_number={quote(from_number)}"

    call = client.calls.create(
        to=agent_phone,
        from_=from_number,
        url=bridge_url,
        method="POST",
        status_callback=f"{base_url}/api/twilio/call/status",
        status_callback_event=["initiated", "ringing", "answered", "completed"],
        status_callback_method="POST",
        record=True,
        recording_status_callback=f"{base_url}/api/twilio/recording/callback",
        recording_status_callback_event=["completed"],
        recording_status_callback_method="POST",
    )

    call_log = {
        "id": generate_uuid(),
        "agent_id": agent_id,
        "lead_id": lead_id,
        "call_sid": call.sid,
        "direction": "outbound",
        "from_number": from_number,
        "to_number": phone_number,
        "agent_phone": agent_phone,
        "duration": 0,
        "status": "initiated",
        "recording_url": None,
        "recording_sid": None,
        "twilio_number_used": from_number,
        "timestamp": datetime.utcnow().isoformat(),
        "is_voip": True
    }
    await call_logs_collection.insert_one(call_log)

    return {
        "success": True,
        "call_sid": call.sid,
        "call_log_id": call_log["id"],
        "message": f"Calling your phone ({agent_phone}) first, then connecting to client ({phone_number})",
        "from": from_number,
        "to": phone_number
    }

def generate_outbound_twiml():
    """Generate TwiML for outbound call connection."""
    response = VoiceResponse()
    response.say("Connecting your call. This call is being recorded.", voice="alice")
    response.dial(timeout=30)
    return str(response)

def generate_inbound_twiml(forward_to: str, twilio_number: str):
    """Generate TwiML for inbound call - forwards to agent's mobile."""
    response = VoiceResponse()
    response.say("Please hold while we connect you.", voice="alice")
    
    dial = Dial(
        caller_id=twilio_number,
        record="record-from-answer-dual",
        timeout=30
    )
    dial.number(forward_to)
    response.append(dial)
    
    return str(response)

async def get_agent_for_twilio_number(twilio_number: str):
    """Find the agent assigned to a Twilio number."""
    agent = await users_collection.find_one({"twilio_number": twilio_number, "role": "voip_agent"})
    return agent

async def fetch_twilio_recordings(call_sid: str = None):
    """Fetch recordings from Twilio API."""
    client = get_twilio_client()
    if not client:
        return []
    
    try:
        if call_sid:
            recordings = client.recordings.list(call_sid=call_sid, limit=20)
        else:
            recordings = client.recordings.list(limit=50)
        
        return [{
            "sid": r.sid,
            "call_sid": r.call_sid,
            "duration": r.duration,
            "date_created": str(r.date_created),
            "uri": f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Recordings/{r.sid}.mp3"
        } for r in recordings]
    except Exception as e:
        logger.error(f"Error fetching recordings: {e}")
        return []

async def delete_twilio_recording(recording_sid: str):
    """Delete a recording from Twilio (admin only)."""
    client = get_twilio_client()
    if not client:
        raise Exception("Twilio client not configured")
    
    try:
        client.recordings(recording_sid).delete()
        # Also remove from our DB
        await call_logs_collection.update_many(
            {"recording_sid": recording_sid},
            {"$set": {"recording_url": None, "recording_sid": None}}
        )
        return True
    except Exception as e:
        logger.error(f"Error deleting recording: {e}")
        raise
