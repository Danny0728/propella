from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from audit import log_audit, log_update
from auth import get_current_user, get_visible_user_ids, require_permission
from database import deals, leads, org_config, users
from models import DealCreate, DealUpdate, generate_uuid
from routes.config_routes import DEFAULT_CONFIG
from routes.property_routes_v2 import find_unit, require_unit

router = APIRouter(prefix="/api/deals", tags=["deals"])

COMMISSION_DUE_DAYS = 180


def _safe(doc: dict) -> dict:
    doc["id"] = doc.pop("_id")
    return doc


def _commission(value: float, percentage: float) -> float:
    return round(value * percentage / 100, 2)


async def _open_deal(lead: dict, unit: Optional[dict], value: float, notes: str, user: dict) -> dict:
    """The lead's owner earns the commission, whoever records the deal."""
    agent = await users.find_one({"_id": lead["assigned_to"], "org_id": user["org_id"]}) or {}
    config = await org_config.find_one({"org_id": user["org_id"]}) or {}
    percentage = config.get("commission_percentage", DEFAULT_CONFIG["commission_percentage"])
    now = datetime.utcnow()
    doc = {
        "_id": generate_uuid(),
        "org_id": user["org_id"],
        "lead_id": lead["_id"],
        "lead_name": lead.get("name", ""),
        "property_id": unit["_id"] if unit else None,
        "property_name": unit["label"] if unit else lead.get("property_interest", ""),
        "agent_id": lead["assigned_to"],
        "agent_name": agent.get("full_name", ""),
        "deal_value": value,
        "commission_percentage": percentage,
        "commission_amount": _commission(value, percentage),
        "commission_due_date": (now + timedelta(days=COMMISSION_DUE_DAYS)).isoformat(),
        "status": "pending",
        "closed_at": None,
        "notes": notes,
        "is_deleted": False,
        "created_by": user["_id"],
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }
    await deals.insert_one(doc)
    await log_audit(user, "create", "deal", doc["_id"],
                    new={"lead": doc["lead_name"], "deal_value": value, "agent": doc["agent_name"]},
                    details=notes)
    return doc


async def open_deal_for_won_lead(lead: dict, user: dict):
    """Winning a lead opens a pending deal for an admin to check, price and close."""
    if not lead.get("assigned_to"):
        return
    if await deals.find_one({
        "org_id": user["org_id"], "lead_id": lead["_id"],
        "status": {"$ne": "cancelled"}, "is_deleted": False,
    }):
        return
    unit = None
    if lead.get("property_interest_id"):
        unit = await find_unit(user["org_id"], lead["property_interest_id"])
    await _open_deal(lead, unit, unit["price_usd"] if unit else 0, "Opened when the lead was won", user)


async def _deals_query(user: dict) -> dict:
    if not {"view_deals", "manage_deals"} & set(user.get("permissions", [])):
        raise HTTPException(403, "Permission 'view_deals' required")
    query: dict = {"org_id": user["org_id"], "is_deleted": False}
    if user.get("role") != "admin":
        query["agent_id"] = {"$in": await get_visible_user_ids(user)}
    return query


async def _get_deal(deal_id: str, user: dict) -> dict:
    deal = await deals.find_one({**await _deals_query(user), "_id": deal_id})
    if not deal:
        raise HTTPException(404, "Deal not found")
    return deal


@router.get("")
async def list_deals(
    status: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    current_user: dict = Depends(get_current_user),
):
    visible = await _deals_query(current_user)
    query = {**visible, "status": status} if status else visible
    total = await deals.count_documents(query)
    docs = await deals.find(query).sort([("created_at", -1), ("_id", 1)]).skip(skip).limit(limit).to_list(None)
    closed = await deals.aggregate([
        {"$match": {**visible, "status": "closed"}},
        {"$group": {"_id": None, "count": {"$sum": 1}, "value": {"$sum": "$deal_value"},
                    "commission": {"$sum": "$commission_amount"}}},
        {"$project": {"_id": 0}},
    ]).to_list(1)
    return {
        "total": total,
        "deals": [_safe(d) for d in docs],
        "closed": closed[0] if closed else {"count": 0, "value": 0, "commission": 0},
    }


@router.post("")
async def create_deal(
    body: DealCreate,
    current_user: dict = Depends(require_permission("manage_deals")),
):
    query: dict = {"_id": body.lead_id, "org_id": current_user["org_id"], "is_deleted": False}
    if current_user.get("role") != "admin":
        query["assigned_to"] = {"$in": await get_visible_user_ids(current_user)}
    lead = await leads.find_one(query)
    if not lead:
        raise HTTPException(404, "Lead not found")
    if not lead.get("assigned_to"):
        raise HTTPException(400, "Assign this lead to someone first. They earn the commission.")
    unit = await require_unit(current_user["org_id"], body.property_id)
    return _safe(await _open_deal(lead, unit, body.deal_value, body.notes, current_user))


@router.put("/{deal_id}")
async def update_deal(
    deal_id: str,
    body: DealUpdate,
    current_user: dict = Depends(require_permission("manage_deals")),
):
    deal = await _get_deal(deal_id, current_user)
    update = body.model_dump(exclude_none=True)
    if not update:
        raise HTTPException(400, "Nothing to update")

    # A closed deal may already be in someone's pay, so its value and status are final
    if deal["status"] != "pending" and {"status", "deal_value"} & set(update):
        raise HTTPException(400, f"This deal is already {deal['status']}")
    if "deal_value" in update:
        update["commission_amount"] = _commission(update["deal_value"], deal["commission_percentage"])
    if "status" in update:
        if update["status"] not in ("closed", "cancelled"):
            raise HTTPException(400, "status must be 'closed' or 'cancelled'")
        if update["status"] == "closed":
            if not update.get("deal_value", deal["deal_value"]):
                raise HTTPException(400, "Set the deal value before closing it")
            update["closed_at"] = datetime.utcnow().isoformat()

    update["updated_at"] = datetime.utcnow().isoformat()
    result = await deals.update_one({"_id": deal_id, "status": deal["status"]}, {"$set": update})
    if not result.matched_count:
        raise HTTPException(409, "Someone else just changed this deal. Refresh and try again.")
    await log_update(current_user, "deal", deal, update)
    return _safe({**deal, **update})


@router.delete("/{deal_id}")
async def archive_deal(
    deal_id: str,
    current_user: dict = Depends(require_permission("manage_deals")),
):
    deal = await _get_deal(deal_id, current_user)
    now = datetime.utcnow().isoformat()
    await deals.update_one({"_id": deal_id}, {"$set": {"is_deleted": True, "updated_at": now}})
    await log_audit(current_user, "archive", "deal", deal_id,
                    old={"status": deal["status"], "deal_value": deal["deal_value"]})
    return {"message": "Deal archived"}
