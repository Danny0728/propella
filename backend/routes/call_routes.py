from fastapi import APIRouter, HTTPException, Depends, Request, Query
from fastapi.responses import PlainTextResponse
from models import OutboundCallRequest, ManualCallLog, generate_uuid
from auth import get_current_user
from database import call_logs_collection, manual_call_logs_collection, users_collection, leads_collection
import os
from twilio_service import make_outbound_call, generate_outbound_twiml, generate_inbound_twiml, get_agent_for_twilio_number
from datetime import datetime
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["calls"])

@router.post("/calls/outbound")
async def initiate_outbound_call(req: OutboundCallRequest, user=Depends(get_current_user)):
    """Click-to-call: Initiate an outbound call via Twilio."""
    if False:
        raise HTTPException(status_code=403, detail="Only VoIP agents can make Twilio calls")
    
    agent_id = req.agent_id or user["id"]
    
    try:
        # Increment contact count on lead
        if req.lead_id:
            await leads_collection.update_one(
                {"id": req.lead_id},
                {"$inc": {"contact_count": 1}, "$set": {"last_contacted": datetime.utcnow().isoformat()}}
            )
        result = await make_outbound_call(
            agent_id=agent_id,
            phone_number=req.phone_number,
            lead_id=req.lead_id
        )
        return result
    except Exception as e:
        logger.error(f"Outbound call error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/calls/manual")
async def log_manual_call(req: ManualCallLog, user=Depends(get_current_user)):
    """Normal agents log manual calls."""
    log = {
        "id": generate_uuid(),
        "agent_id": user["id"],
        "lead_id": req.lead_id,
        "notes": req.notes,
        "duration_minutes": req.duration_minutes,
        "timestamp": datetime.utcnow().isoformat()
    }
    await manual_call_logs_collection.insert_one(log)
    log.pop("_id", None)
    return log

@router.get("/calls")
async def get_call_logs(
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=500),
    agent_id: str = None,
    time_filter: str = None,
    user=Depends(get_current_user)
):
    """Get call logs."""
    query = {}
    if user.get("role") != "admin":
        query["agent_id"] = user["id"]
    elif agent_id:
        query["agent_id"] = agent_id
    
    if time_filter:
        from datetime import timedelta
        now = datetime.utcnow()
        if time_filter == "1h": since = now - timedelta(hours=1)
        elif time_filter == "3h": since = now - timedelta(hours=3)
        elif time_filter == "6h": since = now - timedelta(hours=6)
        elif time_filter == "today": since = now.replace(hour=0,minute=0,second=0,microsecond=0)
        elif time_filter == "week": since = now - timedelta(days=7)
        else: since = None
        if since:
            query["timestamp"] = {"$gte": since.isoformat()}
    total = await call_logs_collection.count_documents(query)
    cursor = call_logs_collection.find(query, {"_id": 0}).sort("timestamp", -1).skip(skip).limit(limit)
    logs = await cursor.to_list(length=limit)

    # Enrich with agent names
    agent_cache = {}
    for log in logs:
        aid = log.get("agent_id")
        if aid and aid not in agent_cache:
            agent = await users_collection.find_one({"id": aid}, {"name": 1})
            agent_cache[aid] = agent.get("name", "Unknown") if agent else "Unknown"
        if aid:
            log["agent_name"] = agent_cache[aid]

    # Also get manual call logs
    manual_query = {}
    if user.get("role") != "admin":
        manual_query["agent_id"] = user["id"]
    elif agent_id:
        manual_query["agent_id"] = agent_id
    
    manual_total = await manual_call_logs_collection.count_documents(manual_query)
    manual_cursor = manual_call_logs_collection.find(manual_query, {"_id": 0}).sort("timestamp", -1).skip(skip).limit(limit)
    manual_logs = await manual_cursor.to_list(length=limit)
    
    return {
        "total_voip": total,
        "total_manual": manual_total,
        "voip_calls": logs,
        "manual_calls": manual_logs
    }

# --- Twilio Webhooks ---

@router.post("/twilio/voice/outbound")
async def twilio_voice_outbound(request: Request):
    """TwiML for outbound calls - called by Twilio when call connects."""
    twiml = generate_outbound_twiml()
    return PlainTextResponse(content=twiml, media_type="application/xml")

@router.post("/twilio/bridge")
async def twilio_bridge(request: Request):
    """After agent answers their phone, connect them to the client."""
    from twilio.twiml.voice_response import VoiceResponse, Dial
    to_number = request.query_params.get("to", "")
    twilio_number = request.query_params.get("twilio_number", "")
    response = VoiceResponse()
    if not to_number:
        response.say("Error: no client number provided.", voice="alice")
    else:
        response.say("Connecting you to your client now.", voice="alice")
        dial = Dial(caller_id=twilio_number, timeout=30)
        dial.number(to_number)
        response.append(dial)
    return PlainTextResponse(content=str(response), media_type="application/xml")

@router.get("/calls/recording/{recording_sid}")
async def proxy_recording(recording_sid: str):
    """Proxy Twilio recording so browser needs no auth."""
    import httpx, os
    from fastapi.responses import StreamingResponse
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "")
    token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Recordings/{recording_sid}.mp3"
    async with httpx.AsyncClient() as c:
        r = await c.get(url, auth=(sid, token))
    return StreamingResponse(iter([r.content]), media_type="audio/mpeg",
        headers={"Content-Disposition": f"inline; filename={recording_sid}.mp3"})

@router.post("/twilio/voice/incoming")
async def twilio_voice_incoming(request: Request):
    """Smart inbound routing: match caller to lead, route to assigned agent. Fallback to ring-all."""
    from twilio.twiml.voice_response import VoiceResponse, Dial
    form_data = await request.form()
    from_number = form_data.get("From", "")
    to_number = form_data.get("To", "")
    call_sid = form_data.get("CallSid", "")
    logger.info(f"Incoming call from {from_number} to {to_number}, SID: {call_sid}")

    response = VoiceResponse()
    routed_to = "all_executives"
    agent_id = None

    # Try to match caller's number to a lead and route to assigned agent
    from database import leads_collection as lc
    normalized = from_number.replace(" ", "").replace("-", "")
    lead = await lc.find_one({
        "$or": [
            {"phone": from_number},
            {"phone": normalized},
            {"phone": {"$regex": normalized[-9:] if len(normalized) >= 9 else normalized}}
        ],
        "assigned_agent_id": {"$ne": None},
        "is_deleted": {"$ne": True}
    })

    if lead and lead.get("assigned_agent_id"):
        agent = await users_collection.find_one(
            {"id": lead["assigned_agent_id"], "phone": {"$nin": [None, ""]}},
            {"id": 1, "phone": 1, "name": 1}
        )
        if agent and agent.get("phone"):
            response.say(f"Connecting you to your agent.", voice="alice")
            dial = Dial(timeout=30, record="record-from-answer-dual", caller_id=to_number)
            dial.number(agent["phone"])
            response.append(dial)
            routed_to = agent["phone"]
            agent_id = agent["id"]
            logger.info(f"Routed {from_number} to assigned agent {agent.get('name')} ({agent['phone']})")
    
    if routed_to == "all_executives":
        # No lead match — ring all executives
        agents = await users_collection.find(
            {"role": "executive", "is_active": {"$ne": False}, "is_deleted": {"$ne": True}, "phone": {"$nin": [None, ""]}},
            {"id": 1, "phone": 1}
        ).to_list(20)

        if not agents:
            response.say("Sorry, no agents are available right now. Please try again later.", voice="alice")
        else:
            response.say("Please hold while we connect you to an agent.", voice="alice")
            dial = Dial(timeout=30, record="record-from-answer-dual")
            for a in agents:
                if a.get("phone"):
                    dial.number(a["phone"])
            response.append(dial)
        routed_to = "all_executives (" + ", ".join([a.get("phone","") for a in (agents if agents else [])]) + ")"

    call_log = {
        "id": generate_uuid(),
        "agent_id": agent_id,
        "lead_id": lead.get("id") if lead else None,
        "call_sid": call_sid,
        "direction": "inbound",
        "from_number": from_number,
        "to_number": from_number,
        "routed_to": routed_to,
        "duration": 0,
        "status": "ringing",
        "recording_url": None,
        "recording_sid": None,
        "twilio_number_used": to_number,
        "timestamp": datetime.utcnow().isoformat(),
        "is_voip": True
    }
    await call_logs_collection.insert_one(call_log)
    return PlainTextResponse(content=str(response), media_type="application/xml")

@router.post("/twilio/call/status")
async def twilio_call_status(request: Request):
    """Handle call status webhooks from Twilio."""
    form_data = await request.form()
    call_sid = form_data.get("CallSid", "")
    call_status = form_data.get("CallStatus", "")
    call_duration = form_data.get("CallDuration", "0")
    
    logger.info(f"Call status: {call_sid} -> {call_status}, duration: {call_duration}s")
    
    update_data = {"status": call_status}
    if call_duration:
        update_data["duration"] = int(call_duration)
    
    await call_logs_collection.update_one(
        {"call_sid": call_sid},
        {"$set": update_data}
    )
    
    return {"status": "ok"}

@router.post("/twilio/recording/callback")
async def twilio_recording_callback(request: Request):
    """Handle recording completion callbacks."""
    form_data = await request.form()
    recording_sid = form_data.get("RecordingSid", "")
    call_sid = form_data.get("CallSid", "")
    recording_url = form_data.get("RecordingUrl", "")
    recording_duration = form_data.get("RecordingDuration", "0")
    recording_status = form_data.get("RecordingStatus", "")
    
    logger.info(f"Recording callback: {recording_sid} for call {call_sid}, status: {recording_status}")
    
    if recording_status == "completed" and recording_url:
        await call_logs_collection.update_one(
            {"call_sid": call_sid},
            {"$set": {
                "recording_url": f"{recording_url}.mp3",
                "recording_sid": recording_sid,
                "recording_duration": int(recording_duration)
            }}
        )
    
    return {"status": "ok"}
