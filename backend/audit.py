from datetime import datetime
from typing import Optional

from database import audit_logs
from models import generate_uuid


async def log_audit(user: dict, action: str, entity_type: str, entity_id: str = "",
                    old: Optional[dict] = None, new: Optional[dict] = None, details: str = ""):
    """Record a change in the user's organization. Never pass passwords or tokens."""
    await audit_logs.insert_one({
        "_id": generate_uuid(),
        "org_id": user["org_id"],
        "user_id": user["_id"],
        "user_name": user.get("full_name", ""),
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "old_value": old,
        "new_value": new,
        "details": details,
        "timestamp": datetime.utcnow().isoformat(),
    })


async def log_update(user: dict, entity_type: str, before: dict, changes: dict, details: str = ""):
    """Record only the fields that really changed."""
    new = {k: v for k, v in changes.items() if k != "updated_at" and before.get(k) != v}
    if new:
        await log_audit(user, "update", entity_type, before["_id"],
                        old={k: before.get(k) for k in new}, new=new, details=details)
