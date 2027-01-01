import csv
import io
import random
import re
import uuid
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from audit import log_audit, log_update
from auth import get_current_user, get_visible_user_ids, require_permission, require_role
from database import leads, org_config, users as users_col
from models import (
    ActivityLogEntry, LeadAssignRequest, LeadCreate, LeadUpdate, parse_budget,
)
from phone_utils import normalize_phone
from routes.deal_routes import open_deal_for_won_lead
from routes.property_routes_v2 import require_unit

router = APIRouter(prefix="/api/leads", tags=["leads"])

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
DEFAULT_RECHURN_DAYS = 7


def _now() -> str:
    return datetime.utcnow().isoformat()


def _safe(doc: dict) -> dict:
    doc["id"] = doc.pop("_id")
    return doc


def _can(user: dict, permission: str) -> bool:
    return permission in user.get("permissions", [])


async def visible_leads_query(user: dict, deleted: bool = False) -> dict:
    """
    Admins see every lead in the org. Everyone else sees leads assigned to
    their subtree, plus unassigned leads created in it (e.g. uploads).

    Add further filters through "$and" so they can only narrow this, never replace it.
    """
    query: dict = {"org_id": user["org_id"], "is_deleted": deleted}
    if user.get("role") != "admin":
        visible = await get_visible_user_ids(user)
        query["$or"] = [
            {"assigned_to": {"$in": visible}},
            {"assigned_to": None, "created_by": {"$in": visible}},
        ]
    return query


async def get_visible_lead(lead_id: str, user: dict, deleted: bool = False) -> dict:
    query = await visible_leads_query(user, deleted)
    lead = await leads.find_one({**query, "_id": lead_id})
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead


async def _check_assignees(user: dict, user_ids: List[str]):
    """Assignees must be active and inside the current user's part of the org."""
    wanted = set(user_ids)
    allowed = wanted & set(await get_visible_user_ids(user))
    found = await users_col.count_documents({
        "_id": {"$in": list(allowed)}, "org_id": user["org_id"], "is_active": True,
    })
    if found != len(wanted):
        raise HTTPException(400, "Leads can only be assigned to active users in your team")


def _history(user_id: Optional[str], assigned_by: str, now: str) -> dict:
    return {"user_id": user_id, "assigned_at": now, "assigned_by": assigned_by}


def _valid_phone(raw: str, country: Optional[str] = None) -> Optional[str]:
    phone = normalize_phone(raw or "", country) or ""
    return phone if len(re.sub(r"\D", "", phone)) >= 7 else None


def _new_lead(user: dict, now: str, **fields) -> dict:
    return {
        "_id": str(uuid.uuid4()),
        "org_id": user["org_id"],
        "name": "",
        "phone": "",
        "email": "",
        "source": "",
        "status": "new",
        "assigned_to": None,
        "source_type": "manual",
        "property_interest": "",
        "property_interest_id": None,
        "budget": None,
        "occupation": "",
        "description": "",
        "activity_log": [],
        "assignment_history": [],
        "churn_status": "none",
        "churn_date": None,
        "group_id": None,
        "batch_id": None,
        "contact_count": 0,
        "is_deleted": False,
        "created_by": user["_id"],
        "created_at": now,
        "updated_at": now,
        **fields,
    }


# ---- List and create -----------------------------------------------------

@router.post("")
async def create_lead(
    body: LeadCreate,
    current_user: dict = Depends(require_permission("add_lead")),
):
    phone = _valid_phone(body.phone)
    if not phone:
        raise HTTPException(400, "A valid phone number is required")

    # A lead nobody picked an owner for belongs to whoever created it
    assignee = body.assigned_to or current_user["_id"]
    if assignee != current_user["_id"]:
        if not _can(current_user, "assign_leads"):
            raise HTTPException(403, "You can only create leads for yourself")
        await _check_assignees(current_user, [assignee])

    fields = body.model_dump()
    if body.property_interest_id:
        unit = await require_unit(current_user["org_id"], body.property_interest_id)
        fields["property_interest"] = unit["label"]

    now = _now()
    doc = _new_lead(current_user, now, **{
        **fields,
        "phone": phone,
        "assigned_to": assignee,
        "assignment_history": [_history(assignee, current_user["_id"], now)],
    })
    if doc["status"] == "not_picked":
        doc.update(churn_status="holding", churn_date=now)
    await leads.insert_one(doc)
    await log_audit(current_user, "create", "lead", doc["_id"],
                    new={"name": doc["name"], "status": doc["status"], "assigned_to": assignee})
    if doc["status"] == "won":
        await open_deal_for_won_lead(doc, current_user)
    return _safe(doc)


@router.get("")
async def list_leads(
    status: Optional[str] = None,
    assigned_to: Optional[str] = None,
    assigned: Optional[bool] = None,
    occupation: Optional[str] = None,
    search: Optional[str] = None,
    include_deleted: bool = False,
    sort_by: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    current_user: dict = Depends(get_current_user),
):
    filters: list = [await visible_leads_query(current_user, deleted=include_deleted)]
    if status:
        filters.append({"status": status})
    if assigned_to:
        filters.append({"assigned_to": assigned_to})
    if assigned is not None:
        filters.append({"assigned_to": {"$ne": None} if assigned else None})
    if occupation:
        filters.append({"occupation": occupation})
    if search and search.strip():
        pattern = {"$regex": re.escape(search.strip()), "$options": "i"}
        filters.append({"$or": [{"name": pattern}, {"phone": pattern}, {"email": pattern}]})

    query = {"$and": filters}
    sort_field = "contact_count" if sort_by == "contact_count" else "created_at"
    total = await leads.count_documents(query)
    docs = await (
        leads.find(query).sort([(sort_field, -1), ("_id", 1)]).skip(skip).limit(limit).to_list(None)
    )
    return {"total": total, "leads": [_safe(d) for d in docs]}


@router.get("/summary")
async def lead_summary(current_user: dict = Depends(get_current_user)):
    """Lead counts by status, for the dashboard."""
    rows = await leads.aggregate([
        {"$match": await visible_leads_query(current_user)},
        {"$group": {"_id": "$status", "count": {"$sum": 1}}},
    ]).to_list(None)
    by_status = {r["_id"]: r["count"] for r in rows}
    return {"total": sum(by_status.values()), "by_status": by_status}


@router.get("/occupations")
async def list_occupations(current_user: dict = Depends(get_current_user)):
    values = await leads.distinct("occupation", await visible_leads_query(current_user))
    return {"occupations": sorted(v for v in values if v)}


# ---- Assignment ----------------------------------------------------------

@router.post("/assign")
async def assign_leads(
    body: LeadAssignRequest,
    current_user: dict = Depends(require_permission("assign_leads")),
):
    """
    Share the selected leads out between users.

    selective       - in turn, between user_ids
    random_selected - at random, between user_ids
    fully_random    - at random, between all active executives in the caller's team
    """
    if body.mode not in ("selective", "random_selected", "fully_random"):
        raise HTTPException(400, f"Unsupported mode: {body.mode}")
    lead_ids = list(dict.fromkeys(body.lead_ids))
    if not lead_ids:
        raise HTTPException(400, "Select at least one lead")

    if body.mode == "fully_random":
        execs = await users_col.find({
            "_id": {"$in": await get_visible_user_ids(current_user)},
            "org_id": current_user["org_id"], "role": "executive", "is_active": True,
        }, {"_id": 1}).to_list(None)
        user_ids = [e["_id"] for e in execs]
        if not user_ids:
            raise HTTPException(400, "No active executives in your team")
    else:
        user_ids = list(dict.fromkeys(body.user_ids))
        if not user_ids:
            raise HTTPException(400, "Select at least one user")
        await _check_assignees(current_user, user_ids)

    query = await visible_leads_query(current_user)
    if await leads.count_documents({**query, "_id": {"$in": lead_ids}}) != len(lead_ids):
        raise HTTPException(404, "Some of the selected leads were not found")

    if body.mode != "selective":
        random.shuffle(lead_ids)
        random.shuffle(user_ids)
    now = _now()
    for i, lead_id in enumerate(lead_ids):
        assignee = user_ids[i % len(user_ids)]
        before = await leads.find_one_and_update(
            {"_id": lead_id, "org_id": current_user["org_id"]},
            {
                "$set": {"assigned_to": assignee, "updated_at": now},
                "$push": {"assignment_history": _history(assignee, current_user["_id"], now)},
            },
        )
        await log_audit(current_user, "assign", "lead", lead_id, new={"assigned_to": assignee})
        if before and before.get("status") == "won" and not before.get("assigned_to"):
            await open_deal_for_won_lead({**before, "assigned_to": assignee}, current_user)
    return {"message": f"Assigned {len(lead_ids)} leads"}


@router.post("/process-rechurn")
async def process_rechurn(current_user: dict = Depends(require_role("admin"))):
    """Hand leads that have been 'not picked' for long enough to a different executive."""
    org_id = current_user["org_id"]
    config = await org_config.find_one({"org_id": org_id}) or {}
    days = config.get("rechurn_days", DEFAULT_RECHURN_DAYS)
    cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

    due = await leads.find({
        "org_id": org_id, "is_deleted": False, "status": "not_picked",
        "churn_status": "holding", "churn_date": {"$lte": cutoff},
    }).to_list(None)
    if not due:
        return {"message": "No leads to re-churn", "count": 0}

    execs = await users_col.find(
        {"org_id": org_id, "role": "executive", "is_active": True}, {"_id": 1}
    ).to_list(None)
    exec_ids = [e["_id"] for e in execs]

    count = 0
    now = _now()
    for lead in due:
        options = [e for e in exec_ids if e != lead.get("assigned_to")]
        if not options:
            continue
        assignee = random.choice(options)
        await leads.update_one(
            {"_id": lead["_id"]},
            {
                "$set": {
                    "assigned_to": assignee, "status": "new",
                    "churn_status": "rechurned", "churn_date": None, "updated_at": now,
                },
                "$push": {"assignment_history": _history(assignee, current_user["_id"], now)},
            },
        )
        await log_audit(current_user, "rechurn", "lead", lead["_id"],
                        old={"assigned_to": lead.get("assigned_to")}, new={"assigned_to": assignee})
        count += 1
    if not count:
        return {"message": "No other active executives to take these leads", "count": 0}
    return {"message": f"{count} leads re-churned", "count": count}


# ---- Bulk upload ---------------------------------------------------------

COLUMN_ALIASES = {
    "name": {"name", "full_name", "client_name", "lead_name", "customer_name", "contact_name"},
    "phone": {"phone", "mobile", "phone_number", "contact", "mobile_number", "contact_number", "cell"},
    "email": {"email", "email_address", "e_mail", "mail"},
    "source": {"source", "lead_source", "channel", "media_type", "media"},
    "description": {"description", "notes", "note", "remarks", "comment", "comments"},
    "budget": {"budget", "amount", "value"},
    "occupation": {"occupation", "job", "profession", "designation", "work"},
}
COLUMNS = {alias: field for field, aliases in COLUMN_ALIASES.items() for alias in aliases}


def _read_rows(filename: str, content: bytes) -> List[list]:
    if filename.endswith(".csv"):
        return list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
    import openpyxl
    sheet = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
    return [list(row) for row in sheet.iter_rows(values_only=True)]


@router.post("/upload")
async def bulk_upload(
    file: UploadFile = File(...),
    default_country: Optional[str] = None,
    current_user: dict = Depends(require_permission("bulk_upload_leads")),
):
    filename = (file.filename or "").lower()
    if not filename.endswith((".csv", ".xlsx")):
        raise HTTPException(400, "Only CSV and Excel (.xlsx) files are supported")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File too large (max 5MB)")
    try:
        rows = _read_rows(filename, content)
    except Exception:
        raise HTTPException(400, "Could not read the file. Save it as UTF-8 CSV or .xlsx and try again.")

    header = [
        COLUMNS.get(re.sub(r"[\s-]+", "_", str(h or "").strip().lower()))
        for h in (rows[0] if rows else [])
    ]
    if "phone" not in header:
        raise HTTPException(400, "The file needs a header row with a phone column")

    now = _now()
    docs, skipped = [], 0
    for row in rows[1:]:
        # Several columns can mean the same field (Phone, Mobile): use the first
        # filled one, and for phone the first that holds a valid number
        values, phone = {}, None
        for field, cell in zip(header, row):
            text = "" if cell is None else str(cell).strip()
            if not field or not text:
                continue
            values.setdefault(field, text)
            if field == "phone" and not phone:
                phone = _valid_phone(text, default_country)
        if not values:
            continue
        if not phone:
            skipped += 1
            continue
        try:
            values["budget"] = parse_budget(values.get("budget"))
        except ValueError:
            # Keep the lead; put the unreadable budget where someone will see it
            note = f"Budget: {values['budget']}"
            values["description"] = "\n".join(filter(None, [values.get("description"), note]))
            values["budget"] = None
        docs.append(_new_lead(
            current_user, now, **{**values, "phone": phone, "source_type": "bulk_upload"}
        ))

    if docs:
        await leads.insert_many(docs)
        await log_audit(current_user, "upload", "lead", details=f"{len(docs)} leads from {file.filename}")
    message = f"Uploaded {len(docs)} leads"
    if skipped:
        message += f", skipped {skipped} without a valid phone number"
    return {"message": message, "count": len(docs), "skipped": skipped}


# ---- Single lead ---------------------------------------------------------

@router.get("/{lead_id}")
async def get_lead(lead_id: str, current_user: dict = Depends(get_current_user)):
    return _safe(await get_visible_lead(lead_id, current_user))


@router.put("/{lead_id}")
async def update_lead(
    lead_id: str,
    body: LeadUpdate,
    current_user: dict = Depends(get_current_user),
):
    lead = await get_visible_lead(lead_id, current_user)

    # These may be cleared; for the other fields null means "leave alone"
    clearable = {"assigned_to", "budget", "property_interest_id"}
    update = {
        k: v for k, v in body.model_dump(exclude_unset=True).items()
        if v is not None or k in clearable
    }
    if not update:
        raise HTTPException(400, "Nothing to update")

    if "phone" in update and update["phone"] != lead.get("phone"):
        update["phone"] = _valid_phone(update["phone"])
        if not update["phone"]:
            raise HTTPException(400, "A valid phone number is required")

    unit_id = update.get("property_interest_id")
    if unit_id and unit_id == lead.get("property_interest_id"):
        update.pop("property_interest", None)  # the label belongs to the unit
    elif unit_id:
        update["property_interest"] = (await require_unit(current_user["org_id"], unit_id))["label"]

    now = _now()
    change: dict = {"$set": update}
    if "assigned_to" in update and update["assigned_to"] != lead.get("assigned_to"):
        if not _can(current_user, "assign_leads"):
            raise HTTPException(403, "Permission 'assign_leads' required")
        if update["assigned_to"]:
            await _check_assignees(current_user, [update["assigned_to"]])
        change["$push"] = {
            "assignment_history": _history(update["assigned_to"], current_user["_id"], now)
        }

    if "status" in update and update["status"] != lead.get("status"):
        if update["status"] == "not_picked":
            update.update(churn_status="holding", churn_date=now)
        elif lead.get("churn_status") == "holding":
            # Somebody reached the client, so the lead must not be re-churned
            update.update(churn_status="none", churn_date=None)

    update["updated_at"] = now
    # Only apply this to the lead as it was read. Otherwise a double click could win it twice.
    unchanged = {"status": lead.get("status"), "assigned_to": lead.get("assigned_to")}
    result = await leads.update_one({"_id": lead_id, **unchanged}, change)
    if not result.matched_count:
        raise HTTPException(409, "Someone else just changed this lead. Refresh and try again.")
    await log_update(current_user, "lead", lead, update)
    after = {**lead, **update}
    newly_won = lead.get("status") != "won"
    first_owner = not lead.get("assigned_to") and after.get("assigned_to")
    if after["status"] == "won" and (newly_won or first_owner):
        await open_deal_for_won_lead(after, current_user)
    return {"message": "Lead updated"}


def _require_archive_permission(user: dict):
    if not (_can(user, "add_lead") or _can(user, "assign_leads")):
        raise HTTPException(403, "You don't have permission to archive leads")


@router.delete("/{lead_id}")
async def delete_lead(
    lead_id: str,
    permanent: bool = False,
    current_user: dict = Depends(get_current_user),
):
    """Archive a lead. With permanent=true, remove one that is already archived."""
    if permanent:
        if not _can(current_user, "manage_users"):
            raise HTTPException(403, "Only admins can permanently delete leads")
        lead = await get_visible_lead(lead_id, current_user, deleted=True)
        await leads.delete_one({"_id": lead_id})
        await log_audit(current_user, "delete", "lead", lead_id, details=lead.get("name", ""))
        return {"message": "Lead permanently deleted"}

    _require_archive_permission(current_user)
    await get_visible_lead(lead_id, current_user)
    await leads.update_one({"_id": lead_id}, {"$set": {"is_deleted": True, "updated_at": _now()}})
    await log_audit(current_user, "archive", "lead", lead_id)
    return {"message": "Lead archived"}


@router.post("/{lead_id}/restore")
async def restore_lead(lead_id: str, current_user: dict = Depends(get_current_user)):
    _require_archive_permission(current_user)
    await get_visible_lead(lead_id, current_user, deleted=True)
    await leads.update_one({"_id": lead_id}, {"$set": {"is_deleted": False, "updated_at": _now()}})
    await log_audit(current_user, "restore", "lead", lead_id)
    return {"message": "Lead restored"}


@router.post("/{lead_id}/activity")
async def add_activity(
    lead_id: str,
    body: ActivityLogEntry,
    current_user: dict = Depends(get_current_user),
):
    if not body.notes.strip():
        raise HTTPException(400, "Note cannot be empty")
    await get_visible_lead(lead_id, current_user)

    now = _now()
    entry = {
        "id": str(uuid.uuid4()),
        "notes": body.notes.strip(),
        "meeting_date": body.meeting_date or None,
        "created_by": current_user["_id"],
        "created_by_name": current_user.get("full_name", ""),
        "created_at": now,
    }
    await leads.update_one(
        {"_id": lead_id},
        {
            "$push": {"activity_log": entry},
            "$inc": {"contact_count": 1},
            "$set": {"updated_at": now},
        },
    )
    return entry


@router.get("/{lead_id}/timeline")
async def lead_timeline(lead_id: str, current_user: dict = Depends(get_current_user)):
    """Assignments and notes, newest first."""
    lead = await get_visible_lead(lead_id, current_user)
    history = lead.get("assignment_history", [])
    people = await users_col.find(
        {"_id": {"$in": [h["user_id"] for h in history]}, "org_id": current_user["org_id"]},
        {"full_name": 1},
    ).to_list(None)
    names = {p["_id"]: p["full_name"] for p in people}

    events = [
        {
            "type": "assigned",
            "timestamp": h["assigned_at"],
            "label": f"Assigned to {names.get(h['user_id'], 'Unknown')}" if h["user_id"] else "Unassigned",
        }
        for h in history
    ] + [
        {
            "type": "note",
            "timestamp": n["created_at"],
            "label": f"Note by {n.get('created_by_name', '')}: {n['notes']}",
        }
        for n in lead.get("activity_log", [])
    ]
    events.sort(key=lambda e: e["timestamp"], reverse=True)
    return {"lead_id": lead_id, "events": events}
