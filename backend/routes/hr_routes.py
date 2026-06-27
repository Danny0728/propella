import uuid
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends
from typing import Optional

from database import (
    payroll, attendance, activity_logs,
    location_tracking, incentives, users as users_col,
    org_config, exchange_rates,
)
from auth import get_current_user, require_permission
from models import PayrollGenerate, LocationPing, HeartbeatRequest, IncentiveCreate, IncentiveApprove

router = APIRouter(prefix="/api/hr", tags=["hr"])


def _require_hr_permission(perm: str):
    return require_permission(perm)


# ---- Payroll -------------------------------------------------------------

@router.post("/payroll/generate")
async def generate_payroll(
    body: PayrollGenerate,
    current_user: dict = Depends(require_permission("manage_payroll")),
):
    org_id = current_user["org_id"]
    config = await org_config.find_one({"org_id": org_id})
    if not config:
        raise HTTPException(404, "Org config not found")

    target_month = body.month
    target_year = body.year
    base_payout = config.get("base_payout_per_meeting", 500)
    bonus_payout = config.get("bonus_payout_above_target", 1000)
    target_meetings = config.get("monthly_target_meetings", 8)
    commission_pct = config.get("commission_percentage", 1.0)

    query: dict = {"org_id": org_id, "role": "executive", "is_active": True}
    if body.user_id:
        query["_id"] = body.user_id

    execs = await users_col.find(query).to_list(None)
    results = []

    for exec_user in execs:
        uid = exec_user["_id"]
        month_str = f"{target_year}-{target_month:02d}"

        from database import meetings, deals
        meeting_count = await meetings.count_documents({
            "org_id": org_id,
            "agent_id": uid,
            "status": "completed",
            "meeting_date": {"$regex": f"^{month_str}"},
        })

        meeting_payout = base_payout * min(meeting_count, target_meetings)
        bonus = 0.0
        if meeting_count > target_meetings:
            bonus = bonus_payout * (meeting_count - target_meetings)

        deal_docs = await deals.find({
            "org_id": org_id,
            "agent_id": uid,
            "status": "closed",
            "closed_at": {"$regex": f"^{month_str}"},
        }).to_list(None)
        commission = sum(d.get("deal_value", 0) * (commission_pct / 100) for d in deal_docs)

        att_count = await attendance.count_documents({
            "org_id": org_id,
            "user_id": uid,
            "date": {"$regex": f"^{month_str}"},
        })

        incentive_sum = 0.0
        incentive_docs = await incentives.find({
            "org_id": org_id,
            "user_id": uid,
            "status": "approved",
        }).to_list(None)
        incentive_sum = sum(i.get("amount", 0) for i in incentive_docs)

        total = meeting_payout + bonus + commission + incentive_sum
        now = datetime.utcnow().isoformat()

        record = {
            "_id": str(uuid.uuid4()),
            "org_id": org_id,
            "user_id": uid,
            "month": target_month,
            "year": target_year,
            "meeting_count": meeting_count,
            "meeting_payout": meeting_payout,
            "bonus": bonus,
            "commission": commission,
            "attendance_days": att_count,
            "incentives": incentive_sum,
            "total": total,
            "status": "generated",
            "created_at": now,
            "updated_at": now,
        }
        await payroll.replace_one(
            {"org_id": org_id, "user_id": uid, "month": target_month, "year": target_year},
            record,
            upsert=True,
        )
        results.append(record)

    return {"generated": len(results), "records": results}


@router.get("/payroll")
async def list_payroll(
    month: Optional[int] = None,
    year: Optional[int] = None,
    user_id: Optional[str] = None,
    current_user: dict = Depends(require_permission("view_payroll")),
):
    query: dict = {"org_id": current_user["org_id"]}
    if month:
        query["month"] = month
    if year:
        query["year"] = year
    if user_id:
        query["user_id"] = user_id
    elif current_user.get("role") == "executive":
        query["user_id"] = current_user["_id"]

    docs = await payroll.find(query).sort("year", -1).to_list(None)
    for d in docs:
        d["id"] = d.pop("_id")
    return docs


# ---- Attendance ----------------------------------------------------------

@router.get("/attendance")
async def get_attendance(
    user_id: Optional[str] = None,
    month: Optional[str] = None,
    current_user: dict = Depends(require_permission("view_attendance")),
):
    query: dict = {"org_id": current_user["org_id"]}
    if user_id:
        query["user_id"] = user_id
    if month:
        query["date"] = {"$regex": f"^{month}"}

    docs = await attendance.find(query).sort("date", -1).to_list(None)
    for d in docs:
        d["id"] = d.pop("_id")
    return docs


# ---- Activity / hours ----------------------------------------------------

@router.post("/heartbeat")
async def heartbeat(
    body: HeartbeatRequest,
    current_user: dict = Depends(get_current_user),
):
    log = {
        "_id": str(uuid.uuid4()),
        "org_id": current_user["org_id"],
        "user_id": current_user["_id"],
        "event_type": "idle_heartbeat" if body.is_idle else "heartbeat",
        "timestamp": datetime.utcnow().isoformat(),
    }
    await activity_logs.insert_one(log)
    return {"status": "ok"}


@router.get("/activity")
async def get_activity(
    user_id: Optional[str] = None,
    current_user: dict = Depends(require_permission("view_activity")),
):
    query: dict = {"org_id": current_user["org_id"]}
    if user_id:
        query["user_id"] = user_id
    docs = await activity_logs.find(query).sort("timestamp", -1).limit(500).to_list(None)
    for d in docs:
        d["id"] = d.pop("_id")
    return docs


# ---- Location tracking ---------------------------------------------------

@router.post("/location")
async def ping_location(
    body: LocationPing,
    current_user: dict = Depends(get_current_user),
):
    doc = {
        "_id": str(uuid.uuid4()),
        "org_id": current_user["org_id"],
        "user_id": current_user["_id"],
        "lat": body.lat,
        "lng": body.lng,
        "accuracy": body.accuracy,
        "timestamp": datetime.utcnow().isoformat(),
    }
    await location_tracking.insert_one(doc)
    return {"message": "Location recorded"}


@router.get("/location")
async def get_location(
    user_id: Optional[str] = None,
    current_user: dict = Depends(require_permission("view_location")),
):
    query: dict = {"org_id": current_user["org_id"]}
    if user_id:
        query["user_id"] = user_id
    docs = await location_tracking.find(query).sort("timestamp", -1).limit(200).to_list(None)
    for d in docs:
        d["id"] = d.pop("_id")
    return docs


# ---- Incentives ----------------------------------------------------------

@router.post("/incentives")
async def create_incentive(
    body: IncentiveCreate,
    current_user: dict = Depends(require_permission("manage_incentives")),
):
    now = datetime.utcnow().isoformat()
    doc = {
        "_id": str(uuid.uuid4()),
        "org_id": current_user["org_id"],
        "user_id": body.user_id,
        "amount": body.amount,
        "currency": "USD",
        "reason": body.reason,
        "status": "pending",
        "approved_by": None,
        "created_by": current_user["_id"],
        "created_at": now,
        "updated_at": now,
    }
    await incentives.insert_one(doc)
    doc["id"] = doc.pop("_id")
    return doc


@router.get("/incentives")
async def list_incentives(
    user_id: Optional[str] = None,
    current_user: dict = Depends(require_permission("manage_incentives")),
):
    query: dict = {"org_id": current_user["org_id"]}
    if user_id:
        query["user_id"] = user_id
    docs = await incentives.find(query).to_list(None)
    for d in docs:
        d["id"] = d.pop("_id")
    return docs


@router.put("/incentives/{incentive_id}/approve")
async def approve_incentive(
    incentive_id: str,
    body: IncentiveApprove,
    current_user: dict = Depends(require_permission("approve_incentives")),
):
    if body.status not in ("approved", "rejected"):
        raise HTTPException(400, "status must be 'approved' or 'rejected'")
    result = await incentives.update_one(
        {"_id": incentive_id, "org_id": current_user["org_id"]},
        {"$set": {
            "status": body.status,
            "approved_by": current_user["_id"],
            "updated_at": datetime.utcnow().isoformat(),
        }},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "Incentive not found")
    return {"message": f"Incentive {body.status}"}
