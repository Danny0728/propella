from fastapi import APIRouter, HTTPException, Depends, Query
from models import PropertyCreate, PropertyUpdate, generate_uuid
from auth import get_current_user, require_admin
from database import properties_collection
from audit import log_audit
from datetime import datetime

router = APIRouter(prefix="/api/properties", tags=["properties"])

@router.get("")
async def get_properties(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    status: str = None,
    search: str = None,
    include_deleted: bool = False,
    user=Depends(get_current_user)
):
    query = {} if include_deleted else {"is_deleted": {"$ne": True}}
    if status:
        query["status"] = status
    if search:
        query["$or"] = [
            {"name": {"$regex": search, "$options": "i"}},
            {"location": {"$regex": search, "$options": "i"}}
        ]
    total = await properties_collection.count_documents(query)
    cursor = properties_collection.find(query, {"_id": 0}).sort("created_at", -1).skip(skip).limit(limit)
    properties = await cursor.to_list(length=limit)
    return {"total": total, "properties": properties}

@router.post("")
async def create_property(prop: PropertyCreate, admin=Depends(require_admin)):
    doc = {
        "id": generate_uuid(),
        "name": prop.name,
        "location": prop.location,
        "value": prop.value,
        "status": prop.status,
        "description": prop.description,
        "property_type": prop.property_type,
        "bedrooms": prop.bedrooms,
        "area_sqft": prop.area_sqft,
        "is_deleted": False,
        "created_by": admin["id"],
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat()
    }
    await properties_collection.insert_one(doc)
    doc.pop("_id", None)
    await log_audit(admin["id"], admin["name"], "create", "property", doc["id"],
                    new_value={"name": prop.name, "value": prop.value})
    return doc

@router.get("/{prop_id}")
async def get_property(prop_id: str, user=Depends(get_current_user)):
    prop = await properties_collection.find_one({"id": prop_id, "is_deleted": {"$ne": True}}, {"_id": 0})
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    return prop

@router.put("/{prop_id}")
async def update_property(prop_id: str, update: PropertyUpdate, admin=Depends(require_admin)):
    prop = await properties_collection.find_one({"id": prop_id, "is_deleted": {"$ne": True}})
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    old_vals = {k: prop.get(k) for k in update.dict().keys() if update.dict()[k] is not None}
    update_data = {k: v for k, v in update.dict().items() if v is not None}
    update_data["updated_at"] = datetime.utcnow().isoformat()
    await properties_collection.update_one({"id": prop_id}, {"$set": update_data})
    await log_audit(admin["id"], admin["name"], "update", "property", prop_id,
                    old_value=old_vals, new_value=update_data)
    updated = await properties_collection.find_one({"id": prop_id}, {"_id": 0})
    return updated

@router.delete("/{prop_id}")
async def delete_property(prop_id: str, admin=Depends(require_admin)):
    prop = await properties_collection.find_one({"id": prop_id, "is_deleted": {"$ne": True}})
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    await properties_collection.update_one({"id": prop_id}, {"$set": {"is_deleted": True, "deleted_at": datetime.utcnow().isoformat()}})
    await log_audit(admin["id"], admin["name"], "soft_delete", "property", prop_id)
    return {"message": "Property archived"}

@router.post("/{prop_id}/restore")
async def restore_property(prop_id: str, admin=Depends(require_admin)):
    prop = await properties_collection.find_one({"id": prop_id, "is_deleted": True})
    if not prop:
        raise HTTPException(status_code=404, detail="Archived property not found")
    await properties_collection.update_one({"id": prop_id}, {"$set": {"is_deleted": False}})
    await log_audit(admin["id"], admin["name"], "restore", "property", prop_id)
    return {"message": "Property restored"}
