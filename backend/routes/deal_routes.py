from fastapi import APIRouter, HTTPException, Depends, Query
from models import DealCreate, DealUpdate, generate_uuid
from auth import get_current_user, require_admin
from database import deals_collection, properties_collection, config_collection, leads_collection
from audit import log_audit
from datetime import datetime

router = APIRouter(prefix="/api/deals", tags=["deals"])

@router.get("")
async def get_deals(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    agent_id: str = None,
    status: str = None,
    user=Depends(get_current_user)
):
    query = {"is_deleted": {"$ne": True}}
    if user.get("role") == "executive":
        query["agent_id"] = user["id"]
    elif agent_id:
        query["agent_id"] = agent_id
    if status:
        query["status"] = status
    total = await deals_collection.count_documents(query)
    cursor = deals_collection.find(query, {"_id": 0}).sort("created_at", -1).skip(skip).limit(limit)
    deals = await cursor.to_list(length=limit)
    return {"total": total, "deals": deals}

@router.post("")
async def create_deal(req: DealCreate, user=Depends(get_current_user)):
    # Get commission config
    config = await config_collection.find_one({"type": "app_config"})
    commission_pct = config.get("commission_percentage", 1.0) if config else 1.0
    commission = req.deal_value * (commission_pct / 100)

    # Get lead and property info
    lead = await leads_collection.find_one({"id": req.lead_id}, {"name": 1})
    prop = await properties_collection.find_one({"id": req.property_id}, {"name": 1})

    doc = {
        "id": generate_uuid(),
        "lead_id": req.lead_id,
        "lead_name": lead.get("name", "") if lead else "",
        "property_id": req.property_id,
        "property_name": prop.get("name", "") if prop else "",
        "meeting_id": req.meeting_id,
        "agent_id": user["id"],
        "agent_name": user["name"],
        "deal_value": req.deal_value,
        "commission_percentage": commission_pct,
        "commission_amount": round(commission, 2),
        "status": "pending",
        "notes": req.notes,
        "is_deleted": False,
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat()
    }
    await deals_collection.insert_one(doc)
    doc.pop("_id", None)
    await log_audit(user["id"], user["name"], "create", "deal", doc["id"],
                    new_value={"deal_value": req.deal_value, "commission": commission})
    return doc

@router.put("/{deal_id}")
async def update_deal(deal_id: str, update: DealUpdate, admin=Depends(require_admin)):
    """Only admin can close/update deals."""
    deal = await deals_collection.find_one({"id": deal_id, "is_deleted": {"$ne": True}})
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    old_vals = {"status": deal.get("status"), "notes": deal.get("notes")}
    update_data = {k: v for k, v in update.dict().items() if v is not None}
    update_data["updated_at"] = datetime.utcnow().isoformat()

    # If closing deal, mark property as sold
    if update_data.get("status") == "closed" and deal.get("status") != "closed":
        update_data["closed_at"] = datetime.utcnow().isoformat()
        if deal.get("property_id"):
            await properties_collection.update_one(
                {"id": deal["property_id"]},
                {"$set": {"status": "sold", "updated_at": datetime.utcnow().isoformat()}}
            )

    await deals_collection.update_one({"id": deal_id}, {"$set": update_data})
    await log_audit(admin["id"], admin["name"], "update", "deal", deal_id,
                    old_value=old_vals, new_value=update_data)
    updated = await deals_collection.find_one({"id": deal_id}, {"_id": 0})
    return updated

@router.delete("/{deal_id}")
async def delete_deal(deal_id: str, admin=Depends(require_admin)):
    deal = await deals_collection.find_one({"id": deal_id, "is_deleted": {"$ne": True}})
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    await deals_collection.update_one({"id": deal_id}, {"$set": {"is_deleted": True, "deleted_at": datetime.utcnow().isoformat()}})
    await log_audit(admin["id"], admin["name"], "soft_delete", "deal", deal_id)
    return {"message": "Deal archived"}
