import base64
import uuid
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File

from database import users, attendance
from auth import (
    verify_password, create_token, get_current_user,
    hash_password, validate_new_password, is_org_active,
    LEGACY_SHARED_PASSWORD,
)
from models import LoginRequest, ChangePasswordRequest, ProfileUpdate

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
    if not await is_org_active(user):
        raise HTTPException(403, "Your organization is inactive. Contact support.")

    if body.password == LEGACY_SHARED_PASSWORD:
        # Everyone who ever had an account knows this password, so it proves nothing.
        # An org's only admin has nobody to reset them, so they may log in and change it.
        if user["role"] != "admin":
            raise HTTPException(403, "This password is no longer accepted. Ask your admin to reset it.")
        user["must_change_password"] = True
        await users.update_one({"_id": user["_id"]}, {"$set": {"must_change_password": True}})

    token = create_token(
        user["_id"],
        user.get("org_id"),
        user["role"],
        user.get("permissions", []),
        user.get("is_superadmin", False),
        user.get("token_version", 0),
    )

    # Mark attendance for today
    today = datetime.utcnow().strftime("%Y-%m-%d")
    if user.get("org_id"):
        existing = await attendance.find_one({"user_id": user["_id"], "date": today})
        if not existing:
            await attendance.insert_one({
                "_id": str(uuid.uuid4()),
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
async def update_profile(body: ProfileUpdate, current_user: dict = Depends(get_current_user)):
    update = body.model_dump(exclude_none=True)
    if not update:
        raise HTTPException(400, "No updatable fields provided")
    if "full_name" in update and not update["full_name"].strip():
        raise HTTPException(400, "Name cannot be empty")
    update["updated_at"] = datetime.utcnow().isoformat()
    await users.update_one({"_id": current_user["_id"]}, {"$set": update})
    return {"message": "Profile updated", **update}


PICTURE_SIGNATURES = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
}
MAX_PICTURE_BYTES = 512 * 1024


@router.post("/profile/picture")
async def upload_picture(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    """Store the picture as a data URI, the same way org logos are stored."""
    content = await file.read(MAX_PICTURE_BYTES + 1)
    if len(content) > MAX_PICTURE_BYTES:
        raise HTTPException(400, "Image too large (max 512KB)")
    mime = next((m for sig, m in PICTURE_SIGNATURES.items() if content.startswith(sig)), None)
    if not mime:
        raise HTTPException(400, "Only JPG or PNG images allowed")
    data_uri = f"data:{mime};base64,{base64.b64encode(content).decode()}"
    await users.update_one(
        {"_id": current_user["_id"]},
        {"$set": {"profile_picture": data_uri, "updated_at": datetime.utcnow().isoformat()}},
    )
    return {"profile_picture": data_uri}


@router.put("/profile/password")
async def change_password(body: ChangePasswordRequest, current_user: dict = Depends(get_current_user)):
    if not verify_password(body.current_password, current_user["password_hash"]):
        raise HTTPException(400, "Current password is incorrect")
    validate_new_password(body.new_password)
    if body.new_password == body.current_password:
        raise HTTPException(400, "New password must be different from the current one")
    await users.update_one(
        {"_id": current_user["_id"]},
        {"$set": {"password_hash": hash_password(body.new_password),
                  "must_change_password": False,
                  "updated_at": datetime.utcnow().isoformat()},
         "$inc": {"token_version": 1}}
    )
    # Other sessions are now invalid; this one continues on a new token
    user = await users.find_one({"_id": current_user["_id"]})
    token = create_token(
        user["_id"], user.get("org_id"), user["role"], user.get("permissions", []),
        user.get("is_superadmin", False), user["token_version"],
    )
    return {"message": "Password changed", "token": token}
