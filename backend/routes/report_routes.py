import io
import csv
from fastapi import APIRouter, HTTPException, Depends, Query
from fastapi.responses import StreamingResponse
from auth import require_admin, require_hr_or_above
from database import (
    audit_logs_collection, leads_collection, users_collection,
    properties_collection, payroll_collection, meetings_collection,
    deals_collection, attendance_collection, call_logs_collection,
    manual_call_logs_collection, activity_logs_collection
)
from datetime import datetime

router = APIRouter(prefix="/api", tags=["reports"])

# --- Audit Logs ---
@router.get("/audit-logs")
async def get_audit_logs(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    entity_type: str = None,
    user_id: str = None,
    admin=Depends(require_admin)
):
    query = {}
    if entity_type:
        query["entity_type"] = entity_type
    if user_id:
        query["user_id"] = user_id
    total = await audit_logs_collection.count_documents(query)
    cursor = audit_logs_collection.find(query, {"_id": 0}).sort("timestamp", -1).skip(skip).limit(limit)
    logs = await cursor.to_list(length=limit)
    return {"total": total, "logs": logs}

# --- Reports ---
@router.get("/reports/executive/{agent_id}")
async def executive_report(
    agent_id: str,
    period: str = "monthly",  # monthly, quarterly, half_yearly, yearly
    month: int = None,
    year: int = None,
    admin=Depends(require_admin)
):
    now = datetime.utcnow()
    y = year or now.year
    m = month or now.month

    # Calculate date range
    if period == "monthly":
        start = f"{y}-{m:02d}-01"
        em = m + 1 if m < 12 else 1
        ey = y if m < 12 else y + 1
        end = f"{ey}-{em:02d}-01"
    elif period == "quarterly":
        q_start = ((m - 1) // 3) * 3 + 1
        start = f"{y}-{q_start:02d}-01"
        q_end = q_start + 3
        ey = y if q_end <= 12 else y + 1
        q_end = q_end if q_end <= 12 else q_end - 12
        end = f"{ey}-{q_end:02d}-01"
    elif period == "half_yearly":
        start = f"{y}-01-01" if m <= 6 else f"{y}-07-01"
        end = f"{y}-07-01" if m <= 6 else f"{y+1}-01-01"
    else:  # yearly
        start = f"{y}-01-01"
        end = f"{y+1}-01-01"

    agent = await users_collection.find_one({"id": agent_id}, {"_id": 0, "password_hash": 0})
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Meetings
    meetings_total = await meetings_collection.count_documents({
        "agent_id": agent_id, "meeting_date": {"$gte": start, "$lt": end}, "is_deleted": {"$ne": True}
    })
    meetings_completed = await meetings_collection.count_documents({
        "agent_id": agent_id, "status": "completed", "meeting_date": {"$gte": start, "$lt": end}, "is_deleted": {"$ne": True}
    })

    # Deals
    deals_total = await deals_collection.count_documents({
        "agent_id": agent_id, "created_at": {"$gte": start, "$lt": end}, "is_deleted": {"$ne": True}
    })
    deals_closed = await deals_collection.count_documents({
        "agent_id": agent_id, "status": "closed", "is_deleted": {"$ne": True}
    })

    # Commission
    comm_pipeline = [
        {"$match": {"agent_id": agent_id, "status": "closed", "closed_at": {"$gte": start, "$lt": end}, "is_deleted": {"$ne": True}}},
        {"$group": {"_id": None, "total": {"$sum": "$commission_amount"}}}
    ]
    comm_result = await deals_collection.aggregate(comm_pipeline).to_list(length=1)
    total_commission = comm_result[0]["total"] if comm_result else 0

    # Calls
    voip_calls = await call_logs_collection.count_documents({"agent_id": agent_id, "timestamp": {"$gte": start, "$lt": end}})
    manual_calls = await manual_call_logs_collection.count_documents({"agent_id": agent_id, "timestamp": {"$gte": start, "$lt": end}})

    # Attendance
    attendance = await attendance_collection.count_documents({"agent_id": agent_id, "date": {"$gte": start, "$lt": end}})

    # Active time
    active_heartbeats = await activity_logs_collection.count_documents({
        "agent_id": agent_id, "event_type": "heartbeat", "timestamp": {"$gte": start, "$lt": end}
    })

    # Payroll
    payrolls = await payroll_collection.find({
        "agent_id": agent_id, "is_deleted": {"$ne": True},
        "period": {"$gte": start[:7], "$lte": end[:7]}
    }, {"_id": 0}).to_list(length=12)
    total_salary = sum(p.get("total_pay", 0) for p in payrolls)

    return {
        "agent": agent,
        "period": {"start": start, "end": end, "type": period},
        "meetings": {"total": meetings_total, "completed": meetings_completed},
        "deals": {"total": deals_total, "closed": deals_closed},
        "commission": round(total_commission, 2),
        "calls": {"voip": voip_calls, "manual": manual_calls, "total": voip_calls + manual_calls},
        "attendance_days": attendance,
        "active_minutes": active_heartbeats,
        "salary_total": round(total_salary, 2),
        "payrolls": payrolls
    }

# --- Full Data Export ---
@router.get("/export/full")
async def export_full_data(admin=Depends(require_admin)):
    """Export ALL CRM data as ZIP with separate CSV files."""
    import zipfile
    zip_buffer = io.BytesIO()

    def make_csv(headers, rows):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(headers)
        for r in rows:
            w.writerow(r)
        return buf.getvalue().encode("utf-8")

    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        users = await users_collection.find({}, {"_id": 0, "password_hash": 0}).to_list(10000)
        agent_map = {u["id"]: u["name"] for u in users if u.get("id")}
        zf.writestr("1_users.csv", make_csv(
            ["Name","Username","Email","Phone","Role","Status","Joining Date","Commission %"],
            [[u.get("name"),u.get("username"),u.get("email"),u.get("phone"),u.get("role"),
              "Active" if u.get("is_active") else "Inactive",u.get("joining_date"),u.get("commission_rate",1)] for u in users]
        ))
        leads = await leads_collection.find({"is_deleted":{"$ne":True}},{"_id":0}).to_list(50000)
        zf.writestr("2_leads.csv", make_csv(
            ["Name","Phone","Email","Source","Status","Assigned To","Property Interest","Budget (AED)","Contact Count","Created Date"],
            [[l.get("name"),l.get("phone"),l.get("email"),l.get("source"),l.get("status"),
              agent_map.get(l.get("assigned_agent_id"),"Unassigned"),l.get("property_interest"),
              l.get("budget"),l.get("contact_count",0),str(l.get("created_at",""))[:10]] for l in leads]
        ))
        dl = await deals_collection.find({"is_deleted":{"$ne":True}},{"_id":0}).to_list(50000)
        zf.writestr("3_deals.csv", make_csv(
            ["Lead","Agent","Property","Deal Value (AED)","Commission %","Commission (AED)","Status","Created","Due Date"],
            [[d.get("lead_name"),d.get("agent_name"),d.get("property_name"),d.get("deal_value"),
              d.get("commission_percentage"),d.get("commission_amount"),d.get("status"),
              str(d.get("created_at",""))[:10],str(d.get("commission_due_date",""))[:10]] for d in dl]
        ))
        meets = await meetings_collection.find({"is_deleted":{"$ne":True}},{"_id":0}).to_list(50000)
        zf.writestr("4_meetings.csv", make_csv(
            ["Agent","Lead","Date","Status","Notes"],
            [[m.get("agent_name"),m.get("lead_name"),m.get("meeting_date"),m.get("status"),m.get("notes")] for m in meets]
        ))
        pays = await payroll_collection.find({"is_deleted":{"$ne":True}},{"_id":0}).to_list(10000)
        zf.writestr("5_payroll.csv", make_csv(
            ["Agent","Period","Meetings Completed","Meeting Pay (INR)","Bonus (INR)","Commission (INR)","Total Pay (INR)"],
            [[p.get("agent_name"),p.get("period"),p.get("completed_meetings"),p.get("meeting_payout"),
              p.get("bonus_earned"),p.get("total_commission"),p.get("total_pay")] for p in pays]
        ))

    zip_buffer.seek(0)
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=kapsons_crm_{datetime.utcnow().strftime('%Y%m%d')}.zip"}
    )

# --- Attendance ---
@router.get("/attendance")
async def get_attendance(
    agent_id: str = None,
    month: int = None,
    year: int = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    user=Depends(require_hr_or_above)
):
    query = {}
    if agent_id:
        query["agent_id"] = agent_id
    if month and year:
        start = f"{year}-{month:02d}-01"
        em = month + 1 if month < 12 else 1
        ey = year if month < 12 else year + 1
        end = f"{ey}-{em:02d}-01"
        query["date"] = {"$gte": start, "$lt": end}

    total = await attendance_collection.count_documents(query)
    cursor = attendance_collection.find(query, {"_id": 0}).sort("date", -1).skip(skip).limit(limit)
    records = await cursor.to_list(length=limit)
    return {"total": total, "attendance": records}

@router.get("/reminders")
async def get_reminders(user=Depends(require_hr_or_above)):
    from database import reminders_collection
    from auth import get_current_user
    # For now return all pending reminders
    query = {"is_done": False, "reminder_date": {"$lte": datetime.utcnow().isoformat()}}
    reminders = await reminders_collection.find(query, {"_id": 0}).sort("reminder_date", 1).to_list(length=100)
    return {"reminders": reminders}
