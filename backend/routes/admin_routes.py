from fastapi import APIRouter, HTTPException, Depends, Query
from models import AgentTypeUpdate, TwilioNumberAssign, TwilioNumberCreate, generate_uuid
from auth import require_admin
from database import (
    users_collection, call_logs_collection, manual_call_logs_collection,
    activity_logs_collection, twilio_numbers_collection, leads_collection
)
from twilio_service import delete_twilio_recording, fetch_twilio_recordings
from datetime import datetime

router = APIRouter(prefix="/api/admin", tags=["admin"])

@router.get("/dashboard")
async def admin_dashboard(admin=Depends(require_admin)):
    """Get admin dashboard stats."""
    voip_count = await users_collection.count_documents({"agent_type": "voip_agent", "is_deleted": {"$ne": True}})
    normal_count = await users_collection.count_documents({"$or": [{"agent_type": "normal_agent"}, {"agent_type": {"$exists": False}}], "role": {"$ne": "admin"}, "is_deleted": {"$ne": True}})
    total_leads = await leads_collection.count_documents({"is_deleted": {"$ne": True}})
    total_voip_calls = await call_logs_collection.count_documents({})
    total_manual_calls = await manual_call_logs_collection.count_documents({})
    
    agents = await users_collection.find(
        {"role": {"$ne": "admin"}, "is_deleted": {"$ne": True}},
        {"_id": 0, "password_hash": 0}
    ).to_list(length=200)
    
    agent_stats = []
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    
    for agent in agents:
        aid = agent["id"]
        
        # Call counts
        voip_calls = await call_logs_collection.count_documents({"agent_id": aid, "timestamp": {"$gte": today_start.isoformat()}})
        manual_calls = await manual_call_logs_collection.count_documents({"agent_id": aid, "timestamp": {"$gte": today_start.isoformat()}})
        
        # Total talk time today (VoIP)
        pipeline = [
            {"$match": {"agent_id": aid, "duration": {"$gt": 0}, "timestamp": {"$gte": today_start.isoformat()}}},
            {"$group": {"_id": None, "total_duration": {"$sum": "$duration"}}}
        ]
        talk_time_result = await call_logs_collection.aggregate(pipeline).to_list(length=1)
        total_talk_time = talk_time_result[0]["total_duration"] if talk_time_result else 0
        
        # Active time today
        active_heartbeats = await activity_logs_collection.count_documents({
            "agent_id": aid,
            "event_type": "heartbeat",
            "timestamp": {"$gte": today_start.isoformat()}
        })
        
        # Assigned leads
        assigned_leads = await leads_collection.count_documents({"assigned_agent_id": aid})
        
        agent_stats.append({
            **agent,
            "voip_calls": voip_calls,
            "manual_calls": manual_calls,
            "total_talk_time_seconds": total_talk_time,
            "active_minutes_today": active_heartbeats,
            "assigned_leads": assigned_leads
        })
    
    # Pipeline status summary
    from database import leads_collection as lc
    statuses = ["new","contacted","interested","not_interested","callback","not_picked","won","lost"]
    pipeline_summary = {}
    for s in statuses:
        pipeline_summary[s] = await lc.count_documents({"status": s, "is_deleted": {"$ne": True}})

    return {
        "summary": {
            "voip_agents": voip_count,
            "normal_agents": normal_count,
            "total_leads": total_leads,
            "total_voip_calls": total_voip_calls,
            "total_manual_calls": total_manual_calls
        },
        "agent_stats": agent_stats,
        "pipeline_summary": pipeline_summary
    }

@router.put("/agents/{agent_id}/commission")
async def update_agent_commission(agent_id: str, req: dict, admin=Depends(require_admin)):
    """Set per-agent commission rate."""
    from database import users_collection
    rate = req.get("commission_rate")
    if rate is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="commission_rate required")
    await users_collection.update_one({"id": agent_id}, {"$set": {"commission_rate": float(rate)}})
    return {"message": f"Commission rate set to {rate}%"}

@router.put("/agents/{agent_id}/type")
async def update_agent_type(agent_id: str, req: AgentTypeUpdate, admin=Depends(require_admin)):
    """Switch agent between VoIP and Normal."""
    if req.role not in ["voip_agent", "normal_agent"]:
        raise HTTPException(status_code=400, detail="Role must be voip_agent or normal_agent")
    
    import os
    twilio_number = os.environ.get("TWILIO_PHONE_NUMBER", "")
    
    if req.role == "normal_agent":
        update_data = {"agent_type": "normal_agent", "twilio_number": None}
    else:  # voip_agent
        update_data = {"agent_type": "voip_agent", "twilio_number": twilio_number}
    
    result = await users_collection.update_one(
        {"id": agent_id},
        {"$set": update_data}
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    agent = await users_collection.find_one({"id": agent_id}, {"_id": 0, "password_hash": 0})
    return agent

@router.put("/agents/{agent_id}/twilio-number")
async def assign_twilio_number(agent_id: str, req: TwilioNumberAssign, admin=Depends(require_admin)):
    """Assign or unassign a Twilio number to an agent."""
    agent = await users_collection.find_one({"id": agent_id})
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    if req.twilio_number_id:
        # Assign number
        twilio_num = await twilio_numbers_collection.find_one({"id": req.twilio_number_id})
        if not twilio_num:
            raise HTTPException(status_code=404, detail="Twilio number not found")
        
        # Unassign from current holder
        if twilio_num.get("assigned_agent_id"):
            await users_collection.update_one(
                {"id": twilio_num["assigned_agent_id"]},
                {"$set": {"twilio_number": None}}
            )
        
        # Assign to new agent
        await users_collection.update_one(
            {"id": agent_id},
            {"$set": {"twilio_number": twilio_num["phone_number"], "role": "voip_agent"}}
        )
        await twilio_numbers_collection.update_one(
            {"id": req.twilio_number_id},
            {"$set": {"assigned_agent_id": agent_id}}
        )
    else:
        # Unassign
        old_number = agent.get("twilio_number")
        await users_collection.update_one(
            {"id": agent_id},
            {"$set": {"twilio_number": None}}
        )
        if old_number:
            await twilio_numbers_collection.update_one(
                {"phone_number": old_number},
                {"$set": {"assigned_agent_id": None}}
            )
    
    agent = await users_collection.find_one({"id": agent_id}, {"_id": 0, "password_hash": 0})
    return agent

# --- Twilio Numbers Pool ---
@router.get("/twilio-numbers")
async def get_twilio_numbers(admin=Depends(require_admin)):
    numbers = await twilio_numbers_collection.find({}, {"_id": 0}).to_list(length=100)
    return {"numbers": numbers}

@router.post("/twilio-numbers")
async def add_twilio_number(req: TwilioNumberCreate, admin=Depends(require_admin)):
    existing = await twilio_numbers_collection.find_one({"phone_number": req.phone_number})
    if existing:
        raise HTTPException(status_code=400, detail="Number already exists")
    
    num_doc = {
        "id": generate_uuid(),
        "phone_number": req.phone_number,
        "friendly_name": req.friendly_name,
        "assigned_agent_id": None,
        "is_active": True,
        "created_at": datetime.utcnow().isoformat()
    }
    await twilio_numbers_collection.insert_one(num_doc)
    num_doc.pop("_id", None)
    return num_doc

@router.delete("/twilio-numbers/{number_id}")
async def remove_twilio_number(number_id: str, admin=Depends(require_admin)):
    num = await twilio_numbers_collection.find_one({"id": number_id})
    if not num:
        raise HTTPException(status_code=404, detail="Number not found")
    
    # Unassign from any agent
    if num.get("assigned_agent_id"):
        await users_collection.update_one(
            {"id": num["assigned_agent_id"]},
            {"$set": {"twilio_number": None}}
        )
    
    await twilio_numbers_collection.delete_one({"id": number_id})
    return {"message": "Number removed"}

# --- Recordings ---
@router.get("/recordings")
async def get_recordings(
    agent_id: str = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    admin=Depends(require_admin)
):
    query = {"recording_url": {"$ne": None}}
    if agent_id:
        query["agent_id"] = agent_id
    
    total = await call_logs_collection.count_documents(query)
    cursor = call_logs_collection.find(query, {"_id": 0}).sort("timestamp", -1).skip(skip).limit(limit)
    recordings = await cursor.to_list(length=limit)
    
    return {"total": total, "recordings": recordings}

@router.delete("/recordings/{recording_sid}")
async def admin_delete_recording(recording_sid: str, admin=Depends(require_admin)):
    """Admin only: delete a recording."""
    try:
        await delete_twilio_recording(recording_sid)
        return {"message": "Recording deleted"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
