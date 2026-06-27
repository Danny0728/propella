from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends, Request

from database import users, attendance
from auth import (
    verify_password, create_token, get_current_user,
    hash_password, effective_permissions,
)
from models import LoginRequest, ChangePasswordRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _safe_user(doc: dict) -> dict:
    doc = {k: v for k, v in doc.items() if k != "password_hash"}
    doc["id"] = doc.pop("_id")
    return doc


@router.post("/login")
async def login(body: LoginRequest):
    user = await users.find_one({"email": body.email, "is_active": True})
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Invalid credentials")

    token = create_token(
        user["_id"],
        user.get("org_id"),
        user["role"],
        user.get("permissions", []),
        user.get("is_superadmin", False),
    )

    # Mark attendance for today
    today = datetime.utcnow().strftime("%Y-%m-%d")
    if user.get("org_id"):
        existing = await attendance.find_one({"user_id": user["_id"], "date": today})
        if not existing:
            await attendance.insert_one({
                "_id": __import__("uuid").uuid4().__str__(),
                "org_id": user["org_id"],
                "user_id": user["_id"],
                "date": today,
                "login_time": datetime.utcnow().isoformat(),
                "logout_time": None,
                "active_minutes": 0,
            })

    return {"token": token, "user": _safe_user(dict(user))}


@router.get("/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    return _safe_user(dict(current_user))


@router.put("/profile")
async def update_profile(body: dict, current_user: dict = Depends(get_current_user)):
    allowed = {"full_name", "phone"}
    update = {k: v for k, v in body.items() if k in allowed and v is not None}
    if not update:
        raise HTTPException(400, "No updatable fields provided")
    update["updated_at"] = datetime.utcnow().isoformat()
    await users.update_one({"_id": current_user["_id"]}, {"$set": update})
    return {"message": "Profile updated"}


@router.put("/profile/password")
async def change_password(body: ChangePasswordRequest, current_user: dict = Depends(get_current_user)):
    if not verify_password(body.current_password, current_user["password_hash"]):
        raise HTTPException(400, "Current password is incorrect")
    if len(body.new_password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    await users.update_one(
        {"_id": current_user["_id"]},
        {"$set": {"password_hash": hash_password(body.new_password),
                  "updated_at": datetime.utcnow().isoformat()}}
    )
    return {"message": "Password changed"}
