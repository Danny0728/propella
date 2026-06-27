import uuid
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from typing import Optional

from database import leads, users as users_col
from auth import get_current_user, require_permission, get_visible_user_ids
from models import LeadCreate, LeadUpdate, LeadAssignRequest, ActivityLogEntry

router = APIRouter(prefix="/api/leads", tags=["leads"])


def _safe(doc: dict) -> dict:
    doc["id"] = doc.pop("_id")
    return doc


async def _build_visibility_query(current_user: dict) -> dict:
    org_id = current_user["org_id"]
    role = current_user.get("role", "executive")
    query: dict = {"org_id": org_id, "is_deleted": False}

    if role == "executive":
        query["assigned_to"] = current_user["_id"]
    elif role != "admin":
        visible = await get_visible_user_ids(current_user)
        if visible:
            query["assigned_to"] = {"$in": visible}

    return query


# ---- CRUD ----------------------------------------------------------------

@router.post("")
async def create_lead(
    body: LeadCreate,
    current_user: dict = Depends(get_current_user),
):
    if "add_lead" not in current_user.get("permissions", []):
        raise HTTPException(403, "Permission 'add_lead' required")

    now = datetime.utcnow().isoformat()
    lead_id = str(uuid.uuid4())
    doc = {
        "_id": lead_id,
        "org_id": current_user["org_id"],
        "name": body.name,
        "phone": body.phone,
        "email": body.email,
        "source": body.source,
        "status": body.status,
        "assigned_to": body.assigned_to,
        "source_type": "manual",
        "property_interest_id": body.property_interest_id,
        "budget": body.budget,
        "occupation": body.occupation,
        "description": body.description,
        "activity_log": [],
        "assignment_history": [],
        "churn_status": "none",
        "churn_date": None,
        "group_id": None,
        "batch_id": None,
        "contact_count": 0,
        "is_deleted": False,
        "created_by": current_user["_id"],
        "created_at": now,
        "updated_at": now,
    }
    await leads.insert_one(doc)
    return _safe(doc)


@router.get("")
async def list_leads(
    status: Optional[str] = None,
    assigned_to: Optional[str] = None,
    group_id: Optional[str] = None,
    search: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    query = await _build_visibility_query(current_user)

    if status:
        query["status"] = status
    if assigned_to and current_user.get("role") != "executive":
        query["assigned_to"] = assigned_to
    if group_id:
        query["group_id"] = group_id
    if search:
        query["$or"] = [
            {"name": {"$regex": search, "$options": "i"}},
            {"phone": {"$regex": search, "$options": "i"}},
            {"email": {"$regex": search, "$options": "i"}},
        ]

    docs = await leads.find(query).sort("created_at", -1).to_list(None)
    return [_safe(d) for d in docs]


@router.get("/{lead_id}")
async def get_lead(lead_id: str, current_user: dict = Depends(get_current_user)):
    query = await _build_visibility_query(current_user)
    query["_id"] = lead_id
    doc = await leads.find_one(query)
    if not doc:
        raise HTTPException(404, "Lead not found")
    return _safe(doc)


@router.put("/{lead_id}")
async def update_lead(
    lead_id: str,
    body: LeadUpdate,
    current_user: dict = Depends(get_current_user),
):
    query = await _build_visibility_query(current_user)
    query["_id"] = lead_id
    lead = await leads.find_one(query)
    if not lead:
        raise HTTPException(404, "Lead not found")

    update = {k: v for k, v in body.model_dump().items() if v is not None}
    if not update:
        raise HTTPException(400, "Nothing to update")

    if update.get("status") == "not_picked" and lead.get("status") != "not_picked":
        update["churn_status"] = "holding"
        update["churn_date"] = datetime.utcnow().isoformat()

    update["updated_at"] = datetime.utcnow().isoformat()
    await leads.update_one({"_id": lead_id}, {"$set": update})
    return {"message": "Lead updated"}


@router.delete("/{lead_id}")
async def delete_lead(
    lead_id: str,
    permanent: bool = False,
    current_user: dict = Depends(get_current_user),
):
    lead = await leads.find_one({"_id": lead_id, "org_id": current_user["org_id"]})
    if not lead:
        raise HTTPException(404, "Lead not found")

    if permanent:
        if "manage_users" not in current_user.get("permissions", []):
            raise HTTPException(403, "Only admins can permanently delete leads")
        await leads.delete_one({"_id": lead_id})
    else:
        await leads.update_one(
            {"_id": lead_id},
            {"$set": {"is_deleted": True, "updated_at": datetime.utcnow().isoformat()}},
        )
    return {"message": "Lead deleted"}


# ---- Activity log --------------------------------------------------------

@router.post("/{lead_id}/activity")
async def add_activity(
    lead_id: str,
    body: ActivityLogEntry,
    current_user: dict = Depends(get_current_user),
):
    query = await _build_visibility_query(current_user)
    query["_id"] = lead_id
    lead = await leads.find_one(query)
    if not lead:
        raise HTTPException(404, "Lead not found")

    entry = {
        "id": str(uuid.uuid4()),
        "notes": body.notes,
        "created_by": current_user["_id"],
        "created_by_name": current_user.get("full_name", ""),
        "created_at": datetime.utcnow().isoformat(),
    }
    await leads.update_one(
        {"_id": lead_id},
        {
            "$push": {"activity_log": entry},
            "$inc": {"contact_count": 1},
            "$set": {"updated_at": datetime.utcnow().isoformat()},
        },
    )
    return entry


# ---- Assignment ----------------------------------------------------------

@router.post("/assign")
async def assign_leads(
    body: LeadAssignRequest,
    current_user: dict = Depends(require_permission("assign_leads")),
):
    org_id = current_user["org_id"]
    now = datetime.utcnow().isoformat()

    if body.mode == "selective":
        if not body.lead_ids or not body.user_ids:
            raise HTTPException(400, "lead_ids and user_ids required for selective mode")
        for i, lead_id in enumerate(body.lead_ids):
            assignee = body.user_ids[i % len(body.user_ids)]
            await leads.update_one(
                {"_id": lead_id, "org_id": org_id},
                {
                    "$set": {"assigned_to": assignee, "updated_at": now},
                    "$push": {"assignment_history": {
                        "user_id": assignee,
                        "assigned_at": now,
                        "assigned_by": current_user["_id"],
                    }},
                },
            )
    else:
        raise HTTPException(400, f"Unsupported mode: {body.mode}")

    return {"message": f"Assigned {len(body.lead_ids)} leads"}


# ---- Bulk upload ---------------------------------------------------------

@router.post("/upload")
async def bulk_upload(
    file: UploadFile = File(...),
    current_user: dict = Depends(require_permission("bulk_upload_leads")),
):
    import csv, io
    if not file.filename.endswith(".csv"):
        raise HTTPException(400, "Only CSV files are supported")

    content = await file.read()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    org_id = current_user["org_id"]
    now = datetime.utcnow().isoformat()
    inserted = 0

    for row in reader:
        doc = {
            "_id": str(uuid.uuid4()),
            "org_id": org_id,
            "name": row.get("name", ""),
            "phone": row.get("phone", ""),
            "email": row.get("email", ""),
            "source": row.get("source", ""),
            "status": "new",
            "assigned_to": None,
            "source_type": "bulk_upload",
            "property_interest_id": None,
            "budget": float(row["budget"]) if row.get("budget") else None,
            "occupation": row.get("occupation", ""),
            "description": row.get("description", ""),
            "activity_log": [],
            "assignment_history": [],
            "churn_status": "none",
            "churn_date": None,
            "group_id": None,
            "batch_id": None,
            "contact_count": 0,
            "is_deleted": False,
            "created_by": current_user["_id"],
            "created_at": now,
            "updated_at": now,
        }
        await leads.insert_one(doc)
        inserted += 1

    return {"message": f"Uploaded {inserted} leads"}
