from typing import Optional

from fastapi import APIRouter, Depends, Query

from auth import require_permission
from database import audit_logs

router = APIRouter(prefix="/api/audit-logs", tags=["audit"])


@router.get("")
async def list_audit_logs(
    entity_type: Optional[str] = None,
    user_id: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    current_user: dict = Depends(require_permission("view_audit_logs")),
):
    query: dict = {"org_id": current_user["org_id"]}
    if entity_type:
        query["entity_type"] = entity_type
    if user_id:
        query["user_id"] = user_id
    total = await audit_logs.count_documents(query)
    docs = await audit_logs.find(query).sort([("timestamp", -1), ("_id", 1)]).skip(skip).limit(limit).to_list(None)
    for d in docs:
        d["id"] = d.pop("_id")
    return {"total": total, "logs": docs}
