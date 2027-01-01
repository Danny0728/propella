import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends

from database import users
from audit import log_audit, log_update
from auth import (
    get_current_user, require_role,
    check_seat_limit, hash_password, effective_permissions,
    generate_temp_password, get_visible_user_ids, granted_extras,
    ALL_PERMISSIONS, ROLE_DEFAULT_PERMISSIONS,
)
from models import ALL_ROLES, UserCreate, UserUpdate, UserPermissionsUpdate

router = APIRouter(prefix="/api/users", tags=["users"])

def _safe(doc: dict) -> dict:
    doc = {k: v for k, v in doc.items() if k != "password_hash"}
    doc["id"] = doc.pop("_id")
    return doc


def _check_assignable_role(role: str):
    if role == "admin":
        raise HTTPException(400, "Cannot assign admin role. An organisation can only have one admin.")
    if role not in ALL_ROLES:
        raise HTTPException(400, f"Unknown role: {role}")


async def _check_reports_to(org_id: str, manager_id: str, user_id: Optional[str] = None):
    """The manager must be active in this org and must not report to the user, directly or not."""
    manager = await users.find_one({"_id": manager_id, "org_id": org_id, "is_active": True})
    if not manager:
        raise HTTPException(400, "The selected manager is not an active user in your organization")
    seen = set()
    while manager and manager["_id"] not in seen:
        if manager["_id"] == user_id:
            raise HTTPException(400, "This would make the user report to themselves")
        seen.add(manager["_id"])
        manager = await users.find_one({"_id": manager.get("reports_to"), "org_id": org_id})


async def _get_target(user_id: str, current_user: dict) -> dict:
    target = await users.find_one({"_id": user_id, "org_id": current_user["org_id"]})
    if not target:
        raise HTTPException(404, "User not found")
    return target


@router.post("")
async def create_user(
    body: UserCreate,
    current_user: dict = Depends(require_role("admin")),
):
    _check_assignable_role(body.role)
    org_id = current_user["org_id"]
    if body.reports_to:
        await _check_reports_to(org_id, body.reports_to)
    await check_seat_limit(org_id)

    existing = await users.find_one({"email": body.email})
    if existing:
        raise HTTPException(400, "Email already in use")

    now = datetime.utcnow().isoformat()
    perms = effective_permissions(body.role, [])
    temp_password = generate_temp_password()
    user_id = str(uuid.uuid4())

    doc = {
        "_id": user_id,
        "org_id": org_id,
        "email": body.email,
        "password_hash": hash_password(temp_password),
        "must_change_password": True,
        "full_name": body.full_name,
        "phone": body.phone,
        "role": body.role,
        "permissions": perms,
        "reports_to": body.reports_to or None,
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
    await log_audit(current_user, "create", "user", user_id,
                    new={"full_name": body.full_name, "email": body.email, "role": body.role})
    return {**_safe(doc), "temp_password": temp_password}


@router.get("")
async def list_users(include_inactive: bool = False, current_user: dict = Depends(get_current_user)):
    org_id = current_user["org_id"]
    visible_ids = await get_visible_user_ids(current_user)

    query: dict = {"org_id": org_id}
    if not (include_inactive and current_user.get("role") == "admin"):
        query["is_active"] = True
    if visible_ids and current_user.get("role") != "admin":
        query["_id"] = {"$in": visible_ids}

    docs = await users.find(query, {"password_hash": 0, "profile_picture": 0}).to_list(None)
    return [_safe(d) for d in docs]


@router.get("/{user_id}")
async def get_user(user_id: str, current_user: dict = Depends(get_current_user)):
    if user_id not in await get_visible_user_ids(current_user):
        raise HTTPException(404, "User not found")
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
    target = await _get_target(user_id, current_user)
    # reports_to may be cleared; for the other fields null means "leave alone"
    update = {
        k: v for k, v in body.model_dump(exclude_unset=True).items()
        if v is not None or k == "reports_to"
    }
    if update.get("role") == target["role"]:
        del update["role"]
    if "role" in update:
        if target["role"] == "admin":
            raise HTTPException(400, "The organisation's only admin cannot change role")
        _check_assignable_role(update["role"])
        update["extra_permissions"] = granted_extras(target)
        update["permissions"] = effective_permissions(update["role"], update["extra_permissions"])
    if "reports_to" in update:
        update["reports_to"] = update["reports_to"] or None
        if update["reports_to"] and update["reports_to"] != target.get("reports_to"):
            await _check_reports_to(current_user["org_id"], update["reports_to"], user_id)
    if not update:
        raise HTTPException(400, "Nothing to update")
    update["updated_at"] = datetime.utcnow().isoformat()
    result = await users.update_one(
        {"_id": user_id, "org_id": current_user["org_id"]},
        {"$set": update},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "User not found")
    await log_update(current_user, "user", target, update)
    return {"message": "User updated"}


@router.put("/{user_id}/permissions")
async def update_permissions(
    user_id: str,
    body: UserPermissionsUpdate,
    current_user: dict = Depends(require_role("admin")),
):
    target = await _get_target(user_id, current_user)
    unknown = set(body.permissions) - ALL_PERMISSIONS
    if unknown:
        raise HTTPException(400, f"Unknown permissions: {', '.join(sorted(unknown))}")

    # Merge role defaults with extra permissions requested
    merged = effective_permissions(target["role"], body.permissions)
    # Remember extras separately, so they survive a role that includes them by default
    requested = set(body.permissions)
    extras = (requested - set(ROLE_DEFAULT_PERMISSIONS.get(target["role"], []))) | (
        requested & set(granted_extras(target))
    )
    await users.update_one(
        {"_id": user_id},
        {"$set": {"permissions": merged, "extra_permissions": sorted(extras), "updated_at": datetime.utcnow().isoformat()}},
    )
    await log_update(current_user, "user", target, {"permissions": merged})
    return {"message": "Permissions updated", "permissions": merged}


@router.post("/{user_id}/deactivate")
async def deactivate_user(user_id: str, current_user: dict = Depends(require_role("admin"))):
    target = await _get_target(user_id, current_user)
    if target["role"] == "admin":
        raise HTTPException(400, "The organisation's only admin cannot be deactivated")
    result = await users.update_one(
        {"_id": user_id, "org_id": current_user["org_id"]},
        {"$set": {"is_active": False, "updated_at": datetime.utcnow().isoformat()}},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "User not found")
    await log_audit(current_user, "deactivate", "user", user_id)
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
    await log_audit(current_user, "activate", "user", user_id)
    return {"message": "User activated"}


@router.post("/{user_id}/reset-password")
async def reset_password(user_id: str, current_user: dict = Depends(require_role("admin"))):
    temp_password = generate_temp_password()
    result = await users.update_one(
        {"_id": user_id, "org_id": current_user["org_id"]},
        {"$set": {
            "password_hash": hash_password(temp_password),
            "must_change_password": True,
            "updated_at": datetime.utcnow().isoformat(),
        }, "$inc": {"token_version": 1}},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "User not found")
    await log_audit(current_user, "reset_password", "user", user_id)
    return {"message": "Password reset", "temp_password": temp_password}


@router.get("/permissions/defaults")
async def get_permission_defaults(_=Depends(get_current_user)):
    return ROLE_DEFAULT_PERMISSIONS
