import uuid
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends, Query

from auth import require_permission, get_visible_user_ids
from periods import day_start_utc
from database import (
    users, meetings, deals, call_logs,
    payroll, attendance, activity_logs,
)

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _date_range(period: str, month: int, year: int):
    if period == "monthly":
        start = f"{year}-{month:02d}-01"
        em = month + 1 if month < 12 else 1
        ey = year if month < 12 else year + 1
        end = f"{ey}-{em:02d}-01"
    elif period == "quarterly":
        q_start = ((month - 1) // 3) * 3 + 1
        start = f"{year}-{q_start:02d}-01"
        q_end = q_start + 3
        ey = year if q_end <= 12 else year + 1
        q_end = q_end if q_end <= 12 else q_end - 12
        end = f"{ey}-{q_end:02d}-01"
    elif period == "half_yearly":
        start = f"{year}-01-01" if month <= 6 else f"{year}-07-01"
        end = f"{year}-07-01" if month <= 6 else f"{year + 1}-01-01"
    else:  # yearly
        start = f"{year}-01-01"
        end = f"{year + 1}-01-01"
    return start, end


@router.get("/user/{user_id}")
async def user_report(
    user_id: str,
    period: str = "monthly",
    month: int = Query(None, ge=1, le=12),
    year: int = Query(None, ge=2000, le=2100),
    current_user: dict = Depends(require_permission("view_reports")),
):
    org_id = current_user["org_id"]
    if user_id not in await get_visible_user_ids(current_user):
        raise HTTPException(404, "User not found")
    now = datetime.utcnow()
    start, end = _date_range(period, month or now.month, year or now.year)

    target = await users.find_one({"_id": user_id, "org_id": org_id}, {"password_hash": 0, "profile_picture": 0})
    if not target:
        raise HTTPException(404, "User not found")
    target["id"] = target.pop("_id")

    # Meetings
    meeting_base = {"org_id": org_id, "agent_id": user_id, "is_deleted": False, "meeting_date": {"$gte": start, "$lt": end}}
    meetings_total = await meetings.count_documents(meeting_base)
    meetings_completed = await meetings.count_documents({**meeting_base, "status": "completed"})

    # Deals
    deals_closed = await deals.count_documents({
        "org_id": org_id, "agent_id": user_id, "is_deleted": False, "status": "closed",
        "closed_at": {"$gte": day_start_utc(start), "$lt": day_start_utc(end)},
    })
    comm_pipeline = [
        {"$match": {"org_id": org_id, "agent_id": user_id, "is_deleted": False, "status": "closed",
                    "closed_at": {"$gte": day_start_utc(start), "$lt": day_start_utc(end)}}},
        {"$group": {"_id": None, "total": {"$sum": "$commission_amount"}}},
    ]
    comm_result = await deals.aggregate(comm_pipeline).to_list(1)
    total_commission = comm_result[0]["total"] if comm_result else 0

    # Calls
    voip = await call_logs.count_documents(
        {"org_id": org_id, "agent_id": user_id, "timestamp": {"$gte": start, "$lt": end}}
    )

    # Attendance
    att_days = await attendance.count_documents(
        {"org_id": org_id, "user_id": user_id, "date": {"$gte": start, "$lt": end}}
    )

    # Activity (heartbeats ≈ active minutes)
    active_heartbeats = await activity_logs.count_documents(
        {"org_id": org_id, "user_id": user_id, "timestamp": {"$gte": start, "$lt": end}}
    )

    # Payroll records that fall in the date range
    pay_docs = await payroll.find({"org_id": org_id, "user_id": user_id}).to_list(None)
    pay_in_range = [
        p for p in pay_docs
        if start[:7] <= f"{p.get('year', 0)}-{p.get('month', 0):02d}" < end[:7]
    ]
    total_pay = sum(p.get("total", 0) for p in pay_in_range)

    def _clean(p):
        p = dict(p)
        p.pop("_id", None)
        p["period"] = f"{p.get('year')}-{p.get('month', 0):02d}"
        return p

    return {
        "user": target,
        "period": {"start": start, "end": end, "type": period},
        "meetings": {"total": meetings_total, "completed": meetings_completed},
        "deals": {"closed": deals_closed},
        "commission": round(total_commission, 2),
        "calls": {"voip": voip, "total": voip},
        "attendance_days": att_days,
        "active_minutes": active_heartbeats,
        "salary_total": round(total_pay, 2),
        "payrolls": [_clean(p) for p in pay_in_range],
    }
