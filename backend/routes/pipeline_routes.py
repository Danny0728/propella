from fastapi import APIRouter, Depends, Query
from auth import get_current_user
from database import leads_collection, reminders_collection, users_collection
from datetime import datetime, timedelta

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])

@router.get("/daily")
async def get_daily_pipeline(
    date: str = Query(None),
    user=Depends(get_current_user)
):
    """Get contact cards for a specific date based on reminders."""
    target = datetime.strptime(date, "%Y-%m-%d") if date else datetime.utcnow()
    day_start = target.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    day_end = target.replace(hour=23, minute=59, second=59).isoformat()

    query = {
        "reminder_date": {"$gte": day_start, "$lte": day_end}
    }
    if user["role"] == "executive":
        query["agent_id"] = user["id"]

    reminders = await reminders_collection.find(query, {"_id": 0}).to_list(200)

    cards = []
    for r in reminders:
        lead = await leads_collection.find_one({"id": r["lead_id"], "is_deleted": {"$ne": True}}, {"_id": 0})
        if not lead:
            continue
        cards.append({
            "reminder_id": r["id"],
            "is_done": r.get("is_done", False),
            "reminder_note": r.get("note", ""),
            "reminder_date": r["reminder_date"],
            "lead": lead
        })

    return {"date": target.strftime("%Y-%m-%d"), "cards": cards}


@router.get("/status-summary")
async def get_status_summary(user=Depends(get_current_user)):
    """Get lead counts by status."""
    match = {"is_deleted": {"$ne": True}}
    if user["role"] == "executive":
        match["assigned_agent_id"] = user["id"]

    statuses = ["new", "contacted", "interested", "not_interested", "callback", "not_picked", "won", "lost"]
    summary = {}
    for s in statuses:
        q = {**match, "status": s}
        summary[s] = await leads_collection.count_documents(q)

    total = await leads_collection.count_documents(match)
    summary["total"] = total
    return summary


@router.put("/reminders/{reminder_id}/done")
async def mark_reminder_done(reminder_id: str, user=Depends(get_current_user)):
    await reminders_collection.update_one(
        {"id": reminder_id},
        {"$set": {"is_done": True}}
    )
    return {"message": "Reminder marked as done"}
