from fastapi import APIRouter, HTTPException, Depends, Query
from auth import get_current_user, require_admin
from database import db, leads_collection, users_collection
from models import generate_uuid
from datetime import datetime

router = APIRouter(prefix="/api/groups", tags=["groups"])
groups_col = db["lead_groups"]
batches_col = db["lead_batches"]

@router.get("")
async def get_groups(user=Depends(get_current_user)):
    groups = await groups_col.find({"is_deleted": {"$ne": True}}, {"_id": 0}).sort("created_at", -1).to_list(200)
    for g in groups:
        g["batches"] = await batches_col.find({"group_id": g["id"]}, {"_id": 0}).sort("batch_number", 1).to_list(500)
        for b in g["batches"]:
            if b.get("assigned_agent_id"):
                agent = await users_collection.find_one({"id": b["assigned_agent_id"]}, {"name": 1})
                b["assigned_agent_name"] = agent.get("name", "") if agent else ""
    return {"groups": groups}

@router.put("/{group_id}")
async def update_group(group_id: str, body: dict, admin=Depends(require_admin)):
    await groups_col.update_one({"id": group_id}, {"$set": {"name": body.get("name"), "updated_at": datetime.utcnow().isoformat()}})
    return {"message": "Updated"}

@router.put("/{group_id}/archive")
async def archive_group(group_id: str, admin=Depends(require_admin)):
    """Soft delete a group (keep leads)."""
    await groups_col.update_one({"id": group_id}, {"$set": {"is_deleted": True}})
    return {"message": "Group archived"}

@router.delete("/{group_id}")
async def delete_group(group_id: str, admin=Depends(require_admin)):
    """Permanently delete a group and all its leads and batches."""
    await leads_collection.delete_many({"group_id": group_id})
    await batches_col.delete_many({"group_id": group_id})
    await groups_col.delete_one({"id": group_id})
    return {"message": "Group and all leads permanently deleted"}

@router.put("/batches/{batch_id}/assign")
async def assign_batch(batch_id: str, body: dict, admin=Depends(require_admin)):
    agent_id = body.get("agent_id")
    if not agent_id:
        raise HTTPException(status_code=400, detail="agent_id required")
    agent = await users_collection.find_one({"id": agent_id}, {"name": 1})
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    await batches_col.update_one(
        {"id": batch_id},
        {"$set": {"assigned_agent_id": agent_id, "assigned_agent_name": agent["name"], "status": "assigned", "assigned_at": datetime.utcnow().isoformat()}}
    )
    # Assign all leads in this batch to the agent
    result = await leads_collection.update_many(
        {"batch_id": batch_id},
        {"$set": {
            "assigned_agent_id": agent_id,
            "updated_at": datetime.utcnow().isoformat()
        },
        "$push": {"assignment_history": {
            "agent_id": agent_id,
            "assigned_at": datetime.utcnow().isoformat(),
            "assigned_by": "batch_assignment"
        }}}
    )
    return {"message": f"Batch assigned to {agent['name']}", "leads_updated": result.modified_count}

@router.put("/batches/{batch_id}/unassign")
async def unassign_batch(batch_id: str, admin=Depends(require_admin)):
    await batches_col.update_one(
        {"id": batch_id},
        {"$set": {"assigned_agent_id": None, "assigned_agent_name": "", "status": "unassigned"}}
    )
    await leads_collection.update_many(
        {"batch_id": batch_id},
        {"$set": {"assigned_agent_id": None, "updated_at": datetime.utcnow().isoformat()}}
    )
    return {"message": "Batch unassigned"}
