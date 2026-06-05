from fastapi import APIRouter, Depends
from models import HeartbeatRequest, generate_uuid
from auth import get_current_user
from database import activity_logs_collection
from datetime import datetime, timedelta

router = APIRouter(prefix="/api/activity", tags=["activity"])

@router.post("/heartbeat")
async def heartbeat(req: HeartbeatRequest, user=Depends(get_current_user)):
    """Track agent activity with periodic heartbeats."""
    log = {
        "id": generate_uuid(),
        "agent_id": user["id"],
        "event_type": "idle_heartbeat" if req.is_idle else "heartbeat",
        "session_id": req.session_id,
        "timestamp": datetime.utcnow().isoformat()
    }
    await activity_logs_collection.insert_one(log)
    return {"status": "ok"}

@router.post("/login-event")
async def login_event(user=Depends(get_current_user)):
    """Record login event."""
    log = {
        "id": generate_uuid(),
        "agent_id": user["id"],
        "event_type": "login",
        "session_id": generate_uuid(),
        "timestamp": datetime.utcnow().isoformat()
    }
    await activity_logs_collection.insert_one(log)
    return {"status": "ok", "session_id": log["session_id"]}

@router.post("/logout-event")
async def logout_event(user=Depends(get_current_user)):
    """Record logout event."""
    log = {
        "id": generate_uuid(),
        "agent_id": user["id"],
        "event_type": "logout",
        "session_id": "",
        "timestamp": datetime.utcnow().isoformat()
    }
    await activity_logs_collection.insert_one(log)
    return {"status": "ok"}

@router.get("/stats")
async def get_activity_stats(agent_id: str = None, user=Depends(get_current_user)):
    """Get activity stats for an agent."""
    target_id = agent_id if user.get("role") == "admin" and agent_id else user["id"]
    
    # Get today's activity
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Count heartbeats today (each heartbeat = ~1 minute of activity)
    active_heartbeats = await activity_logs_collection.count_documents({
        "agent_id": target_id,
        "event_type": "heartbeat",
        "timestamp": {"$gte": today_start.isoformat()}
    })
    
    idle_heartbeats = await activity_logs_collection.count_documents({
        "agent_id": target_id,
        "event_type": "idle_heartbeat",
        "timestamp": {"$gte": today_start.isoformat()}
    })
    
    # Get login events today
    login_events = await activity_logs_collection.count_documents({
        "agent_id": target_id,
        "event_type": "login",
        "timestamp": {"$gte": today_start.isoformat()}
    })
    
    # Get last login
    last_login = await activity_logs_collection.find_one(
        {"agent_id": target_id, "event_type": "login"},
        sort=[("timestamp", -1)]
    )
    
    return {
        "agent_id": target_id,
        "today_active_minutes": active_heartbeats,  # Each heartbeat ~ 1 min
        "today_idle_minutes": idle_heartbeats,
        "total_logins_today": login_events,
        "last_login": last_login["timestamp"] if last_login else None
    }
