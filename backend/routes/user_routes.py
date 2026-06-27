import uuid
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends, Request

from database import users, organizations
from auth import (
    get_current_user, require_role, require_permission,
    check_seat_limit, hash_password, effective_permissions,
    get_visible_user_ids, ROLE_DEFAULT_PERMISSIONS,
)
from models import UserCreate, UserUpdate, UserPermissionsUpdate

router = APIRouter(prefix="/api/users", tags=["users"])

TEMP_PASSWORD = "Propella@123"


def _safe(doc: dict) -> dict:
    doc = {k: v for k, v in doc.items() if k != "password_hash"}
    doc["id"] = doc.pop("_id")
    return doc


@router.post("")
async def create_user(
    body: UserCreate,
    current_user: dict = Depends(require_role("admin")),
):
    if body.role == "admin":
        raise HTTPException(400, "Cannot assign admin role. An organisation can only have one admin.")

    org_id = current_user["org_id"]
    await check_seat_limit(org_id)

    existing = await users.find_one({"email": body.email})
    if existing:
        raise HTTPException(400, "Email already in use")

    now = datetime.utcnow().isoformat()
    perms = effective_permissions(body.role, [])
    user_id = str(uuid.uuid4())

    doc = {
        "_id": user_id,
        "org_id": org_id,
        "email": body.email,
        "password_hash": hash_password(TEMP_PASSWORD),
        "full_name": body.full_name,
        "phone": body.phone,
        "role": body.role,
        "permissions": perms,
        "reports_to": body.reports_to,
        "is_active": True,
        "is_superadmin": False,
        "is_onboarded": False,
        "profile_picture": None,
        "joining_date": body.joining_date or now[:10],
        "created_by": current_user["_id"],
        "created_at": now,
        "updated_at": now,
    }
    await users.insert_one(doc)
    return {**_safe(doc), "temp_password": TEMP_PASSWORD}


@router.get("")
async def list_users(current_user: dict = Depends(get_current_user)):
    org_id = current_user["org_id"]
    visible_ids = await get_visible_user_ids(current_user)

    query: dict = {"org_id": org_id, "is_active": True}
    if visible_ids and current_user.get("role") != "admin":
        query["_id"] = {"$in": visible_ids}

    docs = await users.find(query, {"password_hash": 0}).to_list(None)
    return [_safe(d) for d in docs]


@router.get("/{user_id}")
async def get_user(user_id: str, current_user: dict = Depends(get_current_user)):
    doc = await users.find_one(
        {"_id": user_id, "org_id": current_user["org_id"]},
        {"password_hash": 0},
    )
    if not doc:
        raise HTTPException(404, "User not found")
    return _safe(doc)


@router.put("/{user_id}")
async def update_user(
    user_id: str,
    body: UserUpdate,
    current_user: dict = Depends(require_role("admin")),
):
    update = {k: v for k, v in body.model_dump().items() if v is not None}
    if update.get("role") == "admin":
        raise HTTPException(400, "Cannot assign admin role. An organisation can only have one admin.")
    if not update:
        raise HTTPException(400, "Nothing to update")
    update["updated_at"] = datetime.utcnow().isoformat()
    result = await users.update_one(
        {"_id": user_id, "org_id": current_user["org_id"]},
        {"$set": update},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "User not found")
    return {"message": "User updated"}


@router.put("/{user_id}/permissions")
async def update_permissions(
    user_id: str,
    body: UserPermissionsUpdate,
    current_user: dict = Depends(require_role("admin")),
):
    target = await users.find_one({"_id": user_id, "org_id": current_user["org_id"]})
    if not target:
        raise HTTPException(404, "User not found")

    # Merge role defaults with extra permissions requested
    merged = effective_permissions(target["role"], body.permissions)
    await users.update_one(
        {"_id": user_id},
        {"$set": {"permissions": merged, "updated_at": datetime.utcnow().isoformat()}},
    )
    return {"message": "Permissions updated", "permissions": merged}


@router.post("/{user_id}/deactivate")
async def deactivate_user(user_id: str, current_user: dict = Depends(require_role("admin"))):
    result = await users.update_one(
        {"_id": user_id, "org_id": current_user["org_id"]},
        {"$set": {"is_active": False, "updated_at": datetime.utcnow().isoformat()}},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "User not found")
    return {"message": "User deactivated"}


@router.post("/{user_id}/activate")
async def activate_user(user_id: str, current_user: dict = Depends(require_role("admin"))):
    await check_seat_limit(current_user["org_id"])
    result = await users.update_one(
        {"_id": user_id, "org_id": current_user["org_id"]},
        {"$set": {"is_active": True, "updated_at": datetime.utcnow().isoformat()}},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "User not found")
    return {"message": "User activated"}


@router.post("/{user_id}/reset-password")
async def reset_password(user_id: str, current_user: dict = Depends(require_role("admin"))):
    result = await users.update_one(
        {"_id": user_id, "org_id": current_user["org_id"]},
        {"$set": {
            "password_hash": hash_password(TEMP_PASSWORD),
            "updated_at": datetime.utcnow().isoformat(),
        }},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "User not found")
    return {"message": "Password reset", "temp_password": TEMP_PASSWORD}


@router.get("/permissions/defaults")
async def get_permission_defaults(_=Depends(get_current_user)):
    return ROLE_DEFAULT_PERMISSIONS
