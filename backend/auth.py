import os
import jwt
import bcrypt
import string
import random
from datetime import datetime, timedelta
from fastapi import HTTPException, Request
from database import users_collection

JWT_SECRET = os.environ.get("JWT_SECRET", "crm_telephony_secret_key_2025_xk9Lm")
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24

ROLE_HIERARCHY = {
    "admin": 5,
    "toplevman": 4,
    "manager": 3,
    "marketing": 3,
    "hr": 2,
    "executive": 1
}

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))

def generate_password(length=10):
    chars = string.ascii_letters + string.digits + "!@#$"
    return ''.join(random.choice(chars) for _ in range(length))

def create_token(user_id: str, role: str) -> str:
    payload = {
        "user_id": user_id,
        "role": role,
        "exp": datetime.utcnow() + timedelta(hours=JWT_EXPIRATION_HOURS),
        "iat": datetime.utcnow()
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

async def get_current_user(request: Request):
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid authorization header")
    token = auth_header.split(" ")[1]
    payload = decode_token(token)
    user = await users_collection.find_one({"id": payload["user_id"], "is_deleted": {"$ne": True}})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if not user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Account is disabled")
    return user

async def require_admin(request: Request):
    user = await get_current_user(request)
    if user.get("role") not in ["admin", "toplevman"]:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


async def require_true_admin(request: Request):
    user = await get_current_user(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Super admin only")
    return user
async def require_role(request: Request, min_role: str = "executive"):
    user = await get_current_user(request)
    user_level = ROLE_HIERARCHY.get(user.get("role", "executive"), 0)
    required_level = ROLE_HIERARCHY.get(min_role, 0)
    if user_level < required_level:
        raise HTTPException(status_code=403, detail=f"Requires {min_role} role or higher")
    return user

async def require_admin_or_manager(request: Request):
    return await require_role(request, "manager")

async def require_hr_or_above(request: Request):
    return await require_role(request, "hr")
