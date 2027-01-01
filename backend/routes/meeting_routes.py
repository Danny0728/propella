from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from audit import log_audit, log_update
from auth import get_current_user, get_visible_user_ids, require_permission, require_role
from database import meetings, users
from models import MeetingCreate, MeetingUpdate, generate_uuid
from routes.lead_routes import get_visible_lead
from routes.property_routes_v2 import require_unit

router = APIRouter(prefix="/api/meetings", tags=["meetings"])

STATUSES = ("scheduled", "completed", "cancelled", "no_show")


def _safe(doc: dict) -> dict:
    doc["id"] = doc.pop("_id")
    return doc


async def _meetings_query(user: dict) -> dict:
    query: dict = {"org_id": user["org_id"], "is_deleted": False}
    if user.get("role") != "admin":
        query["agent_id"] = {"$in": await get_visible_user_ids(user)}
    return query


async def _get_meeting(meeting_id: str, user: dict) -> dict:
    meeting = await meetings.find_one({**await _meetings_query(user), "_id": meeting_id})
    if not meeting:
        raise HTTPException(404, "Meeting not found")
    return meeting


@router.get("")
async def list_meetings(
    status: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    current_user: dict = Depends(get_current_user),
):
    query = await _meetings_query(current_user)
    if status:
        query["status"] = status
    total = await meetings.count_documents(query)
    docs = await meetings.find(query).sort([("meeting_date", -1), ("_id", 1)]).skip(skip).limit(limit).to_list(None)
    return {"total": total, "meetings": [_safe(d) for d in docs]}


@router.post("")
async def create_meeting(
    body: MeetingCreate,
    current_user: dict = Depends(require_permission("add_meeting")),
):
    lead = await get_visible_lead(body.lead_id, current_user)
    unit = await require_unit(current_user["org_id"], body.property_id) if body.property_id else None
    # Like deals, a meeting counts for the lead's owner, whoever books it
    agent = current_user
    if lead.get("assigned_to"):
        agent = await users.find_one({"_id": lead["assigned_to"], "org_id": current_user["org_id"]}) or agent
    now = datetime.utcnow().isoformat()
    doc = {
        "_id": generate_uuid(),
        "org_id": current_user["org_id"],
        "lead_id": lead["_id"],
        "lead_name": lead.get("name", ""),
        "lead_phone": lead.get("phone", ""),
        "property_id": unit["_id"] if unit else None,
        "property_name": unit["label"] if unit else "",
        "agent_id": agent["_id"],
        "agent_name": agent.get("full_name", ""),
        "meeting_date": body.meeting_date,
        "notes": body.notes,
        "status": "scheduled",
        "is_deleted": False,
        "created_by": current_user["_id"],
        "created_at": now,
        "updated_at": now,
    }
    await meetings.insert_one(doc)
    await log_audit(current_user, "create", "meeting", doc["_id"],
                    new={"lead": doc["lead_name"], "meeting_date": doc["meeting_date"]})
    return _safe(doc)


@router.put("/{meeting_id}")
async def update_meeting(
    meeting_id: str,
    body: MeetingUpdate,
    current_user: dict = Depends(get_current_user),
):
    meeting = await _get_meeting(meeting_id, current_user)
    update = body.model_dump(exclude_none=True)
    if not update:
        raise HTTPException(400, "Nothing to update")
    if "status" in update and update["status"] not in STATUSES:
        raise HTTPException(400, f"status must be one of: {', '.join(STATUSES)}")
    # Completed meetings are paid, so only an admin may correct a finished one
    if (meeting["status"] != "scheduled" and {"status", "meeting_date"} & set(update)
            and current_user.get("role") != "admin"):
        raise HTTPException(400, f"This meeting is already {meeting['status']}. Ask an admin to change it.")
    update["updated_at"] = datetime.utcnow().isoformat()
    await meetings.update_one({"_id": meeting_id}, {"$set": update})
    await log_update(current_user, "meeting", meeting, update)
    return _safe({**meeting, **update})


@router.delete("/{meeting_id}")
async def archive_meeting(meeting_id: str, current_user: dict = Depends(require_role("admin"))):
    await _get_meeting(meeting_id, current_user)
    now = datetime.utcnow().isoformat()
    await meetings.update_one({"_id": meeting_id}, {"$set": {"is_deleted": True, "updated_at": now}})
    await log_audit(current_user, "archive", "meeting", meeting_id)
    return {"message": "Meeting archived"}
