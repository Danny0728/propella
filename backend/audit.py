from database import audit_logs_collection
from models import generate_uuid
from datetime import datetime

async def log_audit(user_id: str, user_name: str, action: str, entity_type: str,
                    entity_id: str, old_value: dict = None, new_value: dict = None,
                    details: str = ""):
    """Log an audit event."""
    doc = {
        "id": generate_uuid(),
        "user_id": user_id,
        "user_name": user_name,
        "action": action,  # create, update, delete, restore, login, etc.
        "entity_type": entity_type,  # lead, user, property, payroll, etc.
        "entity_id": entity_id,
        "old_value": old_value,
        "new_value": new_value,
        "details": details,
        "timestamp": datetime.utcnow().isoformat()
    }
    await audit_logs_collection.insert_one(doc)
