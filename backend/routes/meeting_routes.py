from fastapi import APIRouter, HTTPException, Depends, Query
from models import MeetingCreate, MeetingUpdate, generate_uuid
from auth import get_current_user, require_admin
from database import meetings_collection, leads_collection, users_collection
from audit import log_audit
from datetime import datetime

router = APIRouter(prefix="/api/meetings", tags=["meetings"])

@router.get("")
async def get_meetings(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    agent_id: str = None,
    status: str = None,
    month: int = None,
    year: int = None,
    user=Depends(get_current_user)
):
    query = {"is_deleted": {"$ne": True}}
    if user.get("role") == "executive":
        query["agent_id"] = user["id"]
    elif agent_id:
        query["agent_id"] = agent_id
    if status:
        query["status"] = status
    if month and year:
        start = f"{year}-{month:02d}-01"
        end_month = month + 1 if month < 12 else 1
        end_year = year if month < 12 else year + 1
        end = f"{end_year}-{end_month:02d}-01"
        query["meeting_date"] = {"$gte": start, "$lt": end}

    total = await meetings_collection.count_documents(query)
    cursor = meetings_collection.find(query, {"_id": 0}).sort("meeting_date", -1).skip(skip).limit(limit)
    meetings = await cursor.to_list(length=limit)
    return {"total": total, "meetings": meetings}

@router.post("")
async def create_meeting(req: MeetingCreate, user=Depends(get_current_user)):
    doc = {
        "id": generate_uuid(),
        "lead_id": req.lead_id,
        "property_id": req.property_id,
        "agent_id": user["id"],
        "agent_name": user["name"],
        "meeting_date": req.meeting_date,
        "notes": req.notes,
        "status": req.status,
        "is_deleted": False,
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat()
    }
    # Get lead name
    lead = await leads_collection.find_one({"id": req.lead_id}, {"name": 1, "phone": 1})
    if lead:
        doc["lead_name"] = lead.get("name", "")
        doc["lead_phone"] = lead.get("phone", "")

    await meetings_collection.insert_one(doc)
    doc.pop("_id", None)
    await log_audit(user["id"], user["name"], "create", "meeting", doc["id"],
                    new_value={"lead_id": req.lead_id, "date": req.meeting_date})
    return doc

@router.put("/{meeting_id}")
async def update_meeting(meeting_id: str, update: MeetingUpdate, user=Depends(get_current_user)):
    meeting = await meetings_collection.find_one({"id": meeting_id, "is_deleted": {"$ne": True}})
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    old_vals = {k: meeting.get(k) for k in update.dict().keys() if update.dict()[k] is not None}
    update_data = {k: v for k, v in update.dict().items() if v is not None}
    update_data["updated_at"] = datetime.utcnow().isoformat()
    await meetings_collection.update_one({"id": meeting_id}, {"$set": update_data})
    await log_audit(user["id"], user["name"], "update", "meeting", meeting_id,
                    old_value=old_vals, new_value=update_data)
    updated = await meetings_collection.find_one({"id": meeting_id}, {"_id": 0})
    return updated

@router.delete("/{meeting_id}")
async def delete_meeting(meeting_id: str, admin=Depends(require_admin)):
    meeting = await meetings_collection.find_one({"id": meeting_id, "is_deleted": {"$ne": True}})
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    await meetings_collection.update_one({"id": meeting_id}, {"$set": {"is_deleted": True, "deleted_at": datetime.utcnow().isoformat()}})
    await log_audit(admin["id"], admin["name"], "soft_delete", "meeting", meeting_id)
    return {"message": "Meeting archived"}
