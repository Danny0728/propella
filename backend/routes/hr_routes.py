import uuid
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends, Response
from typing import Optional

from pymongo.errors import DuplicateKeyError

from audit import log_audit
from database import (
    payroll, attendance, activity_logs, meetings, deals,
    location_tracking, incentives, users as users_col, org_config,
)
from auth import get_current_user, get_visible_user_ids, require_permission
from models import PayrollGenerate, LocationPing, HeartbeatRequest, IncentiveCreate, IncentiveApprove
from payslip import render_payslip
from periods import day_start_utc, local_month
from routes.config_routes import DEFAULT_CONFIG

router = APIRouter(prefix="/api/hr", tags=["hr"])


# ---- Payroll -------------------------------------------------------------
# Payouts are set in rupees. Commissions and incentives are in dollars, so they
# are converted at the organization's rate, which is kept on the payslip.

@router.post("/payroll/generate")
async def generate_payroll(
    body: PayrollGenerate,
    current_user: dict = Depends(require_permission("manage_payroll")),
):
    """
    Create or refresh the month's payslips: one for every active executive, and one
    for anybody else who earned something, such as a manager or someone who has left.
    """
    org_id = current_user["org_id"]
    period = f"{body.year}-{body.month:02d}"
    if period > local_month():
        raise HTTPException(400, "Payroll cannot be generated for a future month")
    next_period = f"{body.year + body.month // 12}-{body.month % 12 + 1:02d}"
    previous = (body.year - 1, 12) if body.month == 1 else (body.year, body.month - 1)
    in_period = {"$gte": f"{period}-01", "$lt": f"{next_period}-01"}  # plain dates
    start, end = day_start_utc(f"{period}-01"), day_start_utc(f"{next_period}-01")  # timestamps

    config = {**DEFAULT_CONFIG, **(await org_config.find_one({"org_id": org_id}) or {})}
    target = config["monthly_target_meetings"]
    rate = config["usd_to_inr_rate"]

    held = {"org_id": org_id, "is_deleted": False, "status": "completed", "meeting_date": in_period}
    sold = {"org_id": org_id, "is_deleted": False, "status": "closed", "closed_at": {"$gte": start, "$lt": end}}
    # An approved incentive is paid once: the first payroll run that includes it claims it
    due = {
        "org_id": org_id, "status": "approved",
        "paid_period": {"$in": [None, period]}, "updated_at": {"$lt": end},
    }
    this_month = {"org_id": org_id, "month": body.month, "year": body.year}
    earners = {
        *await meetings.distinct("agent_id", held),
        *await deals.distinct("agent_id", sold),
        *await incentives.distinct("user_id", due),
        *await payroll.distinct("user_id", this_month),
    }
    query: dict = {"$and": [
        {"org_id": org_id},
        {"$or": [{"role": "executive", "is_active": True}, {"_id": {"$in": list(earners)}}]},
    ]}
    if body.user_id:
        query["$and"].append({"_id": body.user_id})
    records = []
    for person in await users_col.find(query).to_list(None):
        uid = person["_id"]
        meeting_count = await meetings.count_documents({**held, "agent_id": uid})
        closed = await deals.find({**sold, "agent_id": uid}).to_list(None)
        commission_usd = sum(d["commission_amount"] for d in closed)

        await incentives.update_many({**due, "user_id": uid}, {"$set": {"paid_period": period}})
        paid = await incentives.find(
            {"org_id": org_id, "user_id": uid, "status": "approved", "paid_period": period}
        ).to_list(None)
        incentives_usd = sum(i["amount"] for i in paid)

        last = await payroll.find_one(
            {"org_id": org_id, "user_id": uid, "year": previous[0], "month": previous[1]}
        )
        meeting_payout = round(config["base_payout_per_meeting"] * min(meeting_count, target), 2)
        bonus = round(config["bonus_payout_above_target"] * max(meeting_count - target, 0), 2)
        commission = round(commission_usd * rate, 2)
        incentive_total = round(incentives_usd * rate, 2)
        now = datetime.utcnow().isoformat()
        record = {
            "user_name": person.get("full_name", ""),
            "period": period,
            "currency": "INR",
            "usd_to_inr_rate": rate,
            "meeting_count": meeting_count,
            "target_meetings": target,
            "meeting_payout": meeting_payout,
            "bonus": bonus,
            "deal_count": len(closed),
            "commission_usd": round(commission_usd, 2),
            "commission": commission,
            "incentives_usd": round(incentives_usd, 2),
            "incentives": incentive_total,
            "attendance_days": await attendance.count_documents(
                {"org_id": org_id, "user_id": uid, "date": in_period}
            ),
            "missed_target_twice": bool(
                last and person["role"] == "executive" and meeting_count < target
                and last.get("meeting_count", 0) < last.get("target_meetings", target)
            ),
            "total": round(meeting_payout + bonus + commission + incentive_total, 2),
            "status": "generated",
            "generated_by": current_user["_id"],
            "updated_at": now,
        }
        key = {**this_month, "user_id": uid}
        # The ID is built from the key, so two runs at once cannot create two payslips
        new = {"_id": f"{org_id}-{uid}-{period}", "created_at": now}
        try:
            before = await payroll.find_one_and_update(key, {"$set": record, "$setOnInsert": new}, upsert=True)
        except DuplicateKeyError:
            before = await payroll.find_one_and_update(key, {"$set": record})
        records.append(_public(await payroll.find_one(key)))
        old_total = before["total"] if before else None
        if old_total != record["total"]:
            await log_audit(current_user, "generate", "payroll", records[-1]["id"],
                            old={"total": old_total}, new={"total": record["total"]},
                            details=f"{person.get('full_name', '')}, {period}: Rs. {record['total']:,.2f}"
                                    + (f" (was Rs. {old_total:,.2f})" if before else ""))

    return {"message": f"Generated {len(records)} payslips", "records": records}


def _public(doc: dict) -> dict:
    doc["id"] = doc.pop("_id")
    return doc


async def _payroll_query(user: dict) -> dict:
    """HR and admins see everyone, team leads their team, everyone else their own payslips."""
    permissions = set(user.get("permissions", []))
    query: dict = {"org_id": user["org_id"]}
    if permissions & {"view_payroll", "manage_payroll"}:
        return query
    if "view_team_payroll" in permissions:
        query["user_id"] = {"$in": await get_visible_user_ids(user)}
    elif "view_own_payroll" in permissions:
        query["user_id"] = user["_id"]
    else:
        raise HTTPException(403, "Permission 'view_payroll' required")
    return query


@router.get("/payroll")
async def list_payroll(
    month: Optional[int] = None,
    year: Optional[int] = None,
    user_id: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    filters: list = [await _payroll_query(current_user)]
    for field, value in (("month", month), ("year", year), ("user_id", user_id)):
        if value:
            filters.append({field: value})
    docs = await payroll.find({"$and": filters}).sort(
        [("year", -1), ("month", -1), ("user_name", 1)]
    ).to_list(None)
    return [_public(d) for d in docs]


@router.get("/payroll/{payroll_id}/pdf")
async def download_payslip(payroll_id: str, current_user: dict = Depends(get_current_user)):
    record = await payroll.find_one({"$and": [await _payroll_query(current_user), {"_id": payroll_id}]})
    if not record:
        raise HTTPException(404, "Payslip not found")
    config = {**DEFAULT_CONFIG, **(await org_config.find_one({"org_id": current_user["org_id"]}) or {})}
    return Response(
        render_payslip(record, config["app_name"]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="payslip_{record["year"]}-{record["month"]:02d}.pdf"'},
    )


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
    person = await users_col.find_one({"_id": body.user_id, "org_id": current_user["org_id"]})
    if not person:
        raise HTTPException(404, "User not found")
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
    await log_audit(current_user, "create", "incentive", doc["_id"],
                    new={"user": person.get("full_name", ""), "amount": body.amount, "reason": body.reason})
    doc["id"] = doc.pop("_id")
    return doc


@router.get("/incentives")
async def list_incentives(
    user_id: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    if not {"manage_incentives", "approve_incentives"} & set(current_user.get("permissions", [])):
        raise HTTPException(403, "Permission 'manage_incentives' required")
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
        {"_id": incentive_id, "org_id": current_user["org_id"], "status": "pending"},
        {"$set": {
            "status": body.status,
            "approved_by": current_user["_id"],
            "updated_at": datetime.utcnow().isoformat(),
        }},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "No pending incentive found")
    await log_audit(current_user, body.status, "incentive", incentive_id)
    return {"message": f"Incentive {body.status}"}
