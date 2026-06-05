from fastapi import APIRouter, Depends
from auth import get_current_user
from database import users_collection

router = APIRouter(prefix="/api/agents", tags=["agents"])

@router.get("")
async def get_agents(user=Depends(get_current_user)):
    agents = await users_collection.find(
        {"role": {"$in": ["executive", "voip_agent", "normal_agent", "manager", "hr"]}, "is_deleted": {"$ne": True}, "username": {"$ne": "admin"}},
        {"_id": 0, "password_hash": 0}
    ).to_list(length=200)
    return {"agents": agents}

@router.get("/{agent_id}")
async def get_agent(agent_id: str, user=Depends(get_current_user)):
    agent = await users_collection.find_one(
        {"id": agent_id, "is_deleted": {"$ne": True}},
        {"_id": 0, "password_hash": 0}
    )
    if not agent:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent
