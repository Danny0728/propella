import io
from fastapi import APIRouter, HTTPException, Depends, Query
from fastapi.responses import StreamingResponse
from models import PayrollGenerate, generate_uuid
from auth import require_admin, require_hr_or_above
from database import (
    payroll_collection, meetings_collection, deals_collection,
    users_collection, config_collection, attendance_collection
)
from audit import log_audit
from datetime import datetime

router = APIRouter(prefix="/api/payroll", tags=["payroll"])

@router.post("/generate")
async def generate_payroll(req: PayrollGenerate, admin=Depends(require_admin)):
    """Generate monthly payroll for one or all executives."""
    config = await config_collection.find_one({"type": "app_config"})
    target_meetings = config.get("monthly_target_meetings", 8) if config else 8
    base_payout = config.get("base_payout_per_meeting", 1875) if config else 1875
    bonus_payout = config.get("bonus_payout_above_target", 3000) if config else 3000
    commission_pct = config.get("commission_percentage", 1.0) if config else 1.0

    # Get executives
    query = {"role": "executive", "is_deleted": {"$ne": True}}
    if req.agent_id:
        query["id"] = req.agent_id
    executives = await users_collection.find(query).to_list(length=200)

    start_date = f"{req.year}-{req.month:02d}-01"
    end_month = req.month + 1 if req.month < 12 else 1
    end_year = req.year if req.month < 12 else req.year + 1
    end_date = f"{end_year}-{end_month:02d}-01"

    generated = []

    for exec_user in executives:
        eid = exec_user["id"]

        # Check if payroll already exists
        existing = await payroll_collection.find_one({
            "agent_id": eid, "month": req.month, "year": req.year, "is_deleted": {"$ne": True}
        })
        if existing:
            # Regenerate - delete old
            await payroll_collection.update_one({"id": existing["id"]}, {"$set": {"is_deleted": True}})

        # Count completed meetings
        completed_meetings = await meetings_collection.count_documents({
            "agent_id": eid,
            "status": "completed",
            "meeting_date": {"$gte": start_date, "$lt": end_date},
            "is_deleted": {"$ne": True}
        })

        # Calculate meeting payout
        if completed_meetings <= target_meetings:
            meeting_payout = completed_meetings * base_payout
            bonus_earned = 0
        else:
            meeting_payout = target_meetings * base_payout
            bonus_earned = (completed_meetings - target_meetings) * bonus_payout

        # Calculate commission from closed deals
        pipeline = [
            {"$match": {
                "agent_id": eid,
                "status": "closed",
                "closed_at": {"$gte": start_date, "$lt": end_date},
                "is_deleted": {"$ne": True}
            }},
            {"$group": {"_id": None, "total_commission": {"$sum": "$commission_amount"}, "deal_count": {"$sum": 1}}}
        ]
        commission_result = await deals_collection.aggregate(pipeline).to_list(length=1)
        total_commission = commission_result[0]["total_commission"] if commission_result else 0
        deal_count = commission_result[0]["deal_count"] if commission_result else 0

        # Attendance
        attendance_days = await attendance_collection.count_documents({
            "agent_id": eid,
            "date": {"$gte": start_date, "$lt": end_date}
        })

        total_pay = meeting_payout + bonus_earned + total_commission

        # Flag: missed target 2 consecutive months
        prev_month = req.month - 1 if req.month > 1 else 12
        prev_year = req.year if req.month > 1 else req.year - 1
        prev_payroll = await payroll_collection.find_one({
            "agent_id": eid, "month": prev_month, "year": prev_year, "is_deleted": {"$ne": True}
        })
        consecutive_miss = False
        if prev_payroll and prev_payroll.get("completed_meetings", 0) < target_meetings and completed_meetings < target_meetings:
            consecutive_miss = True

        payroll_doc = {
            "id": generate_uuid(),
            "agent_id": eid,
            "agent_name": exec_user["name"],
            "month": req.month,
            "year": req.year,
            "period": f"{req.year}-{req.month:02d}",
            "completed_meetings": completed_meetings,
            "target_meetings": target_meetings,
            "base_payout_per_meeting": base_payout,
            "meeting_payout": meeting_payout,
            "bonus_payout_rate": bonus_payout,
            "bonus_earned": bonus_earned,
            "deal_count": deal_count,
            "commission_percentage": commission_pct,
            "total_commission": round(total_commission, 2),
            "total_pay": round(total_pay, 2),
            "attendance_days": attendance_days,
            "consecutive_miss_flag": consecutive_miss,
            "is_deleted": False,
            "generated_at": datetime.utcnow().isoformat(),
            "generated_by": admin["id"]
        }
        await payroll_collection.insert_one(payroll_doc)
        payroll_doc.pop("_id", None)
        generated.append(payroll_doc)

        await log_audit(admin["id"], admin["name"], "generate", "payroll", payroll_doc["id"],
                        new_value={"agent": exec_user["name"], "total": total_pay, "month": req.month})

    return {"message": f"Payroll generated for {len(generated)} executives", "payrolls": generated}

@router.get("")
async def get_payrolls(
    month: int = None,
    year: int = None,
    agent_id: str = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    user=Depends(require_hr_or_above)
):
    query = {"is_deleted": {"$ne": True}}
    if month:
        query["month"] = month
    if year:
        query["year"] = year
    if agent_id:
        query["agent_id"] = agent_id
    total = await payroll_collection.count_documents(query)
    cursor = payroll_collection.find(query, {"_id": 0}).sort("generated_at", -1).skip(skip).limit(limit)
    payrolls = await cursor.to_list(length=limit)
    return {"total": total, "payrolls": payrolls}

@router.get("/my-slips")
async def get_my_payslips(request, user=Depends(require_hr_or_above)):
    """Get payslips for the logged-in user (any role can see their own)."""
    from auth import get_current_user
    current = await get_current_user(request)
    payrolls = await payroll_collection.find(
        {"agent_id": current["id"], "is_deleted": {"$ne": True}},
        {"_id": 0}
    ).sort("generated_at", -1).to_list(length=24)
    return {"payrolls": payrolls}

@router.get("/{payroll_id}/pdf")
async def download_salary_slip(payroll_id: str):
    """Generate PDF salary slip."""
    payroll = await payroll_collection.find_one({"id": payroll_id, "is_deleted": {"$ne": True}})
    if not payroll:
        raise HTTPException(status_code=404, detail="Payroll not found")

    # Get app config for branding
    config = await config_collection.find_one({"type": "app_config"})
    app_name = config.get("app_name", "DubaiProp Hub") if config else "DubaiProp Hub"

    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # Header
    pdf.set_font('Helvetica', 'B', 20)
    pdf.cell(0, 15, app_name, align='C', new_x="LMARGIN", new_y="NEXT")
    pdf.set_font('Helvetica', '', 10)
    pdf.cell(0, 8, 'Salary Slip', align='C', new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    # Employee Details
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 10, 'Employee Details', new_x="LMARGIN", new_y="NEXT")
    pdf.set_font('Helvetica', '', 10)
    pdf.cell(95, 8, f'Name: {payroll.get("agent_name", "")}', new_x="RIGHT")
    pdf.cell(95, 8, f'Period: {payroll.get("period", "")}', new_x="LMARGIN", new_y="NEXT")
    pdf.cell(95, 8, f'Attendance Days: {payroll.get("attendance_days", 0)}', new_x="RIGHT")
    pdf.cell(95, 8, f'Generated: {payroll.get("generated_at", "")[:10]}', new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    # Earnings Table
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 10, 'Earnings Breakdown', new_x="LMARGIN", new_y="NEXT")
    pdf.set_font('Helvetica', 'B', 10)
    pdf.set_fill_color(240, 240, 240)
    pdf.cell(120, 8, 'Description', border=1, fill=True, new_x="RIGHT")
    pdf.cell(70, 8, 'Amount', border=1, fill=True, align='R', new_x="LMARGIN", new_y="NEXT")

    pdf.set_font('Helvetica', '', 10)
    rows = [
        (f'Meetings ({payroll.get("completed_meetings", 0)}/{payroll.get("target_meetings", 8)}) x {payroll.get("base_payout_per_meeting", 0)}', payroll.get('meeting_payout', 0)),
        (f'Bonus (above target x {payroll.get("bonus_payout_rate", 0)})', payroll.get('bonus_earned', 0)),
        (f'Commission ({payroll.get("deal_count", 0)} deals @ {payroll.get("commission_percentage", 0)}%)', payroll.get('total_commission', 0)),
    ]
    for desc, amt in rows:
        pdf.cell(120, 8, desc, border=1, new_x="RIGHT")
        pdf.cell(70, 8, f'Rs. {amt:,.2f}', border=1, align='R', new_x="LMARGIN", new_y="NEXT")

    # Total
    pdf.set_font('Helvetica', 'B', 11)
    pdf.cell(120, 10, 'TOTAL PAY', border=1, fill=True, new_x="RIGHT")
    pdf.cell(70, 10, f'Rs. {payroll.get("total_pay", 0):,.2f}', border=1, fill=True, align='R', new_x="LMARGIN", new_y="NEXT")

    if payroll.get("consecutive_miss_flag"):
        pdf.ln(5)
        pdf.set_text_color(255, 0, 0)
        pdf.set_font('Helvetica', 'B', 10)
        pdf.cell(0, 8, 'WARNING: Missed target for 2 consecutive months', new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)

    pdf.ln(10)
    pdf.set_font('Helvetica', 'I', 8)
    pdf.cell(0, 8, 'This is a system-generated document.', align='C')

    pdf_output = pdf.output()
    buffer = io.BytesIO(pdf_output)
    buffer.seek(0)

    filename = f"salary_slip_{payroll.get('agent_name', 'exec').replace(' ', '_')}_{payroll.get('period', '')}.pdf"
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
