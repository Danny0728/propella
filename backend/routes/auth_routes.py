from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from models import LoginRequest, RegisterRequest, PasswordResetRequest, UserUpdateRequest, generate_uuid
from auth import hash_password, verify_password, create_token, get_current_user, require_admin, require_hr_or_above, generate_password
from database import users_collection
from audit import log_audit
from datetime import datetime

router = APIRouter(prefix="/api/auth", tags=["auth"])

@router.post("/login")
async def login(req: LoginRequest):
    # Support login by username OR email
    user = await users_collection.find_one({
        "$or": [{"username": req.username}, {"email": req.username}],
        "is_deleted": {"$ne": True}
    })
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Account is disabled")

    token = create_token(user["id"], user["role"])

    # Log attendance
    from database import attendance_collection
    today = datetime.utcnow().strftime("%Y-%m-%d")
    existing = await attendance_collection.find_one({"agent_id": user["id"], "date": today})
    if not existing:
        await attendance_collection.insert_one({
            "id": generate_uuid(),
            "agent_id": user["id"],
            "date": today,
            "login_time": datetime.utcnow().isoformat(),
            "logout_time": None,
            "active_minutes": 0
        })
    
    return {
        "token": token,
        "user": {
            "id": user["id"],
            "username": user["username"],
            "name": user["name"],
            "email": user.get("email", ""),
            "phone": user.get("phone", ""),
            "role": user["role"],
            "agent_type": user.get("agent_type", "normal_agent"),
            "twilio_number": user.get("twilio_number"),
            "is_active": user.get("is_active", True),
            "joining_date": user.get("joining_date", ""),
        }
    }

@router.post("/register")
async def register(req: RegisterRequest, admin=Depends(require_admin)):
    """Admin creates user account. Auto-generates password if not provided."""
    existing = await users_collection.find_one({
        "$or": [{"username": req.username}, {"email": req.email}],
        "is_deleted": {"$ne": True}
    })
    if existing:
        raise HTTPException(status_code=400, detail="Username or email already exists")

    auto_password = req.password or generate_password()

    user = {
        "id": generate_uuid(),
        "username": req.username,
        "password_hash": hash_password(auto_password),
        "name": req.name,
        "email": req.email or "",
        "phone": req.phone or "",
        "role": req.role,
        "agent_type": "normal_agent",
        "twilio_number": None,
        "is_active": True,
        "is_deleted": False,
        "joining_date": datetime.utcnow().strftime("%Y-%m-%d"),
        "created_by": admin["id"],
        "created_at": datetime.utcnow().isoformat()
    }
    await users_collection.insert_one(user)

    await log_audit(admin["id"], admin["name"], "create", "user", user["id"],
                    new_value={"username": user["username"], "role": user["role"]})

    return {
        "id": user["id"],
        "username": user["username"],
        "name": user["name"],
        "email": user["email"],
        "phone": user["phone"],
        "role": user["role"],
        "is_active": True,
        "generated_password": auto_password,
        "joining_date": user["joining_date"],
        "message": f"User created. Password: {auto_password} — share securely with the executive."
    }

@router.put("/users/{user_id}")
async def update_user(user_id: str, req: UserUpdateRequest, admin=Depends(require_admin)):
    """Admin updates user details."""
    user = await users_collection.find_one({"id": user_id, "is_deleted": {"$ne": True}})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    old_vals = {k: user.get(k) for k in ["name", "email", "phone", "role", "agent_type", "is_active", "joining_date"]}
    update_data = {k: v for k, v in req.dict().items() if v is not None}
    if not update_data:
        raise HTTPException(status_code=400, detail="No fields to update")

    update_data["updated_at"] = datetime.utcnow().isoformat()
    await users_collection.update_one({"id": user_id}, {"$set": update_data})

    await log_audit(admin["id"], admin["name"], "update", "user", user_id,
                    old_value=old_vals, new_value=update_data)

    updated = await users_collection.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
    return updated

@router.post("/users/{user_id}/reset-password")
async def reset_password(user_id: str, req: PasswordResetRequest, admin=Depends(require_admin)):
    """Admin resets user password."""
    user = await users_collection.find_one({"id": user_id, "is_deleted": {"$ne": True}})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    await users_collection.update_one(
        {"id": user_id},
        {"$set": {"password_hash": hash_password(req.new_password)}}
    )
    await log_audit(admin["id"], admin["name"], "reset_password", "user", user_id)
    return {"message": "Password reset successfully"}

@router.post("/users/{user_id}/deactivate")
async def deactivate_user(user_id: str, admin=Depends(require_admin)):
    user = await users_collection.find_one({"id": user_id, "is_deleted": {"$ne": True}})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    await users_collection.update_one({"id": user_id}, {"$set": {"is_active": False}})
    await log_audit(admin["id"], admin["name"], "deactivate", "user", user_id)
    return {"message": "User deactivated"}

@router.post("/users/{user_id}/activate")
async def activate_user(user_id: str, admin=Depends(require_admin)):
    user = await users_collection.find_one({"id": user_id, "is_deleted": {"$ne": True}})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    await users_collection.update_one({"id": user_id}, {"$set": {"is_active": True}})
    await log_audit(admin["id"], admin["name"], "activate", "user", user_id)
    return {"message": "User activated"}

@router.delete("/users/{user_id}")
async def soft_delete_user(user_id: str, admin=Depends(require_admin)):
    """Soft delete — mark as deleted, don't remove."""
    user = await users_collection.find_one({"id": user_id, "is_deleted": {"$ne": True}})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    await users_collection.update_one({"id": user_id}, {"$set": {"is_deleted": True, "is_active": False, "deleted_at": datetime.utcnow().isoformat()}})
    await log_audit(admin["id"], admin["name"], "soft_delete", "user", user_id)
    return {"message": "User archived"}

@router.post("/users/{user_id}/restore")
async def restore_user(user_id: str, admin=Depends(require_admin)):
    """Restore soft-deleted user."""
    user = await users_collection.find_one({"id": user_id, "is_deleted": True})
    if not user:
        raise HTTPException(status_code=404, detail="Archived user not found")
    await users_collection.update_one({"id": user_id}, {"$set": {"is_deleted": False, "is_active": True}})
    await log_audit(admin["id"], admin["name"], "restore", "user", user_id)
    return {"message": "User restored"}

@router.get("/users")
async def list_users(include_deleted: bool = False, admin=Depends(require_admin)):
    """List all users."""
    query = {} if include_deleted else {"is_deleted": {"$ne": True}}
    users = await users_collection.find(query, {"_id": 0, "password_hash": 0}).to_list(length=500)
    return {"users": users}

@router.get("/me")
async def get_me(user=Depends(get_current_user)):
    return {
        "id": user["id"],
        "username": user["username"],
        "name": user["name"],
        "email": user.get("email", ""),
        "phone": user.get("phone", ""),
        "role": user["role"],
        "agent_type": user.get("agent_type", "normal_agent"),
        "twilio_number": user.get("twilio_number"),
        "is_active": user.get("is_active", True),
        "joining_date": user.get("joining_date", ""),
    }

@router.get("/profile")
async def get_profile(user=Depends(get_current_user)):
    u = await users_collection.find_one({"id": user["id"]}, {"_id": 0, "password_hash": 0})
    return u

@router.put("/profile")
async def update_profile(req: dict, user=Depends(get_current_user)):
    """User updates their own profile."""
    allowed = ["name", "email", "phone", "username"]
    update = {k: v for k, v in req.items() if k in allowed and v is not None}
    if update:
        update["updated_at"] = __import__("datetime").datetime.utcnow().isoformat()
        await users_collection.update_one({"id": user["id"]}, {"$set": update})
    return {"message": "Profile updated"}

@router.put("/profile/password")
async def change_password(req: dict, user=Depends(get_current_user)):
    """User changes their own password."""
    new_password = req.get("new_password", "")
    if len(new_password) < 6:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    import bcrypt
    hashed = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
    await users_collection.update_one({"id": user["id"]}, {"$set": {"password_hash": hashed}})
    return {"message": "Password changed successfully"}

@router.post("/profile/picture")
async def upload_profile_picture(file: UploadFile = File(...), user=Depends(get_current_user)):
    """Upload profile picture."""
    import os, shutil
    os.makedirs("/var/www/assets/profiles", exist_ok=True)
    ext = os.path.splitext(file.filename)[1].lower() or ".jpg"
    path = f"/var/www/assets/profiles/{user['id']}{ext}"
    data = await file.read()
    with open(path, "wb") as f:
        f.write(data)
    url = f"/profiles/{user['id']}{ext}"
    await users_collection.update_one({"id": user["id"]}, {"$set": {"profile_picture": url}})
    return {"message": "Picture uploaded", "url": url}

@router.put("/users/{user_id}")
async def admin_update_user(user_id: str, req: dict, admin=Depends(require_admin)):
    """Admin updates any user's details."""
    allowed = ["name", "email", "phone", "username", "commission_rate"]
    update = {k: v for k, v in req.items() if k in allowed and v is not None}
    if update:
        update["updated_at"] = __import__("datetime").datetime.utcnow().isoformat()
        await users_collection.update_one({"id": user_id}, {"$set": update})
    return {"message": "User updated"}
