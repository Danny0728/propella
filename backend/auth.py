import os
import hashlib
import secrets
import bcrypt
from datetime import datetime, timedelta
from typing import List, Optional

import jwt
from fastapi import HTTPException, Request, Depends
from dotenv import load_dotenv

from database import users, organizations

load_dotenv()

JWT_SECRET = os.getenv("JWT_SECRET", "")
if len(JWT_SECRET) < 32 or JWT_SECRET.startswith("change-me"):
    raise RuntimeError(
        "JWT_SECRET must be set to a random value of at least 32 characters. "
        'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
    )
JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = 24

# Hierarchy level — higher number = more access
ROLE_HIERARCHY = {
    "executive": 1,
    "manager": 2,
    "sales_lead": 3,
    "director": 4,
    "admin": 5,
}

# Permissions each hierarchy role gets by default
ROLE_DEFAULT_PERMISSIONS = {
    "executive": [
        "view_own_leads", "add_lead", "log_call", "add_meeting",
        "view_own_calls", "view_own_meetings", "view_own_payroll",
    ],
    "manager": [
        "view_own_leads", "add_lead", "log_call", "add_meeting",
        "view_own_calls", "view_own_meetings", "view_own_payroll",
        "view_team_leads", "assign_leads", "view_team_calls",
        "view_team_meetings", "view_team_payroll",
    ],
    "sales_lead": [
        "view_own_leads", "add_lead", "log_call", "add_meeting",
        "view_own_calls", "view_own_meetings", "view_own_payroll",
        "view_team_leads", "assign_leads", "view_team_calls",
        "view_team_meetings", "view_team_payroll", "view_reports",
    ],
    "director": [
        "view_own_leads", "add_lead", "log_call", "add_meeting",
        "view_own_calls", "view_own_meetings", "view_own_payroll",
        "view_team_leads", "assign_leads", "view_team_calls",
        "view_team_meetings", "view_team_payroll", "view_reports",
        "view_deals", "view_properties",
    ],
    "admin": [
        "view_own_leads", "add_lead", "log_call", "add_meeting",
        "view_own_calls", "view_own_meetings", "view_own_payroll",
        "view_team_leads", "assign_leads", "view_team_calls",
        "view_team_meetings", "view_team_payroll", "view_reports",
        "view_deals", "manage_deals", "view_properties", "manage_properties",
        "manage_users", "manage_config", "view_audit_logs",
        "view_revenue_dashboard", "manage_payroll", "approve_incentives",
        "bulk_upload_leads",
    ],
    "hr": [
        "view_payroll", "manage_payroll", "view_attendance",
        "view_activity", "view_location", "manage_incentives",
        "onboard_users",
    ],
    "marketing": [
        "bulk_upload_leads", "view_lead_groups", "manage_lead_groups",
        "view_meta_settings", "manage_meta_settings",
    ],
    "it": [],
}


# ---------------------------------------------------------------------------
# Password helpers
# ---------------------------------------------------------------------------

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


MIN_PASSWORD_LENGTH = 8

# Earlier versions gave every new or reset account this same password.
LEGACY_SHARED_PASSWORD = "Propella@123"


def generate_temp_password() -> str:
    return secrets.token_urlsafe(12)


def validate_new_password(password: str):
    if len(password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(400, f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if password == LEGACY_SHARED_PASSWORD:
        raise HTTPException(400, "Choose a different password")


# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------

def create_token(user_id: str, org_id: Optional[str], role: str,
                 permissions: List[str], is_superadmin: bool, token_version: int = 0) -> str:
    payload = {
        "user_id": user_id,
        "org_id": org_id,
        "role": role,
        "permissions": permissions,
        "is_superadmin": is_superadmin,
        "token_version": token_version,
        "exp": datetime.utcnow() + timedelta(hours=JWT_EXPIRY_HOURS),
        "iat": datetime.utcnow(),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")


# ---------------------------------------------------------------------------
# Invitation token helpers
# ---------------------------------------------------------------------------

def generate_invite_token() -> tuple[str, str]:
    """Returns (raw_token, token_hash). Store hash; send raw in email."""
    raw = secrets.token_urlsafe(32)
    hashed = hashlib.sha256(raw.encode()).hexdigest()
    return raw, hashed


def hash_invite_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# ---------------------------------------------------------------------------
# FastAPI dependencies
# ---------------------------------------------------------------------------

def _extract_token(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(401, "Missing or invalid authorization header")
    return header.split(" ", 1)[1]


async def get_current_user(request: Request) -> dict:
    token = _extract_token(request)
    payload = decode_token(token)
    user = await users.find_one({"_id": payload["user_id"], "is_active": True})
    if not user:
        raise HTTPException(401, "User not found or inactive")
    # The version goes up on every password change, which ends all older sessions
    if payload.get("token_version", 0) != user.get("token_version", 0):
        raise HTTPException(401, "Session expired. Please log in again.")
    if not await is_org_active(user):
        raise HTTPException(401, "Organization is inactive")
    if user.get("must_change_password") and request.url.path not in PASSWORD_CHANGE_PATHS:
        raise HTTPException(403, "Password change required")
    return user


# The only endpoints open to a user still on a temporary password
PASSWORD_CHANGE_PATHS = {"/api/auth/me", "/api/auth/profile/password"}


async def is_org_active(user: dict) -> bool:
    if user.get("is_superadmin"):
        return True
    org = await organizations.find_one({"_id": user.get("org_id")}, {"is_active": 1})
    return bool(org and org.get("is_active", True))


async def require_superadmin(request: Request) -> dict:
    user = await get_current_user(request)
    if not user.get("is_superadmin"):
        raise HTTPException(403, "Superadmin access required")
    return user


def require_permission(permission: str):
    """Returns a FastAPI dependency that checks for a specific permission."""
    async def _dep(request: Request) -> dict:
        user = await get_current_user(request)
        if user.get("is_superadmin"):
            return user
        if permission not in user.get("permissions", []):
            raise HTTPException(403, f"Permission '{permission}' required")
        return user
    return _dep


def require_role(min_role: str):
    """Returns a FastAPI dependency that enforces minimum hierarchy level."""
    async def _dep(request: Request) -> dict:
        user = await get_current_user(request)
        if user.get("is_superadmin"):
            return user
        level = ROLE_HIERARCHY.get(user.get("role", "executive"), 0)
        required = ROLE_HIERARCHY.get(min_role, 0)
        if level < required:
            raise HTTPException(403, f"Role '{min_role}' or higher required")
        return user
    return _dep


# ---------------------------------------------------------------------------
# Visibility resolver — returns user IDs the current user can see
# ---------------------------------------------------------------------------

async def get_visible_user_ids(current_user: dict) -> List[str]:
    """
    Resolves the subtree of user IDs visible to `current_user` based on
    the reports_to chain.

    - admin / superadmin  → all users in org
    - director            → their sales_leads + managers + executives (3 hops)
    - sales_lead          → their managers + executives (2 hops)
    - manager             → their executives (1 hop)
    - executive           → only themselves
    - functional roles    → only themselves (unless they also have hierarchy role)

    Deactivated users are included so their leads stay visible to their managers.
    """
    if current_user.get("is_superadmin"):
        return []  # caller should skip filter for superadmin

    org_id = current_user["org_id"]
    role = current_user.get("role", "executive")
    uid = current_user["_id"]

    if role == "admin":
        all_users = await users.find(
            {"org_id": org_id},
            {"_id": 1}
        ).to_list(None)
        return [u["_id"] for u in all_users]

    visible = [uid]
    current_level_ids = [uid]

    max_hops = {"director": 3, "sales_lead": 2, "manager": 1}.get(role, 0)

    for _ in range(max_hops):
        children = await users.find(
            {"org_id": org_id, "reports_to": {"$in": current_level_ids}},
            {"_id": 1}
        ).to_list(None)
        child_ids = [c["_id"] for c in children]
        if not child_ids:
            break
        visible.extend(child_ids)
        current_level_ids = child_ids

    return visible


# ---------------------------------------------------------------------------
# Seat limit check
# ---------------------------------------------------------------------------

async def check_seat_limit(org_id: str):
    org = await organizations.find_one({"_id": org_id})
    if not org:
        raise HTTPException(404, "Organization not found")
    count = await users.count_documents(
        {"org_id": org_id, "is_active": True, "is_superadmin": {"$ne": True}}
    )
    if count >= org.get("max_users", 20):
        raise HTTPException(403, "Seat limit reached. Contact support to upgrade.")


# ---------------------------------------------------------------------------
# Effective permissions helper
# ---------------------------------------------------------------------------

ALL_PERMISSIONS = {p for perms in ROLE_DEFAULT_PERMISSIONS.values() for p in perms}


def granted_extras(user: dict) -> List[str]:
    """Permissions an admin granted on top of the role. Older accounts only have the merged list."""
    if "extra_permissions" in user:
        return user["extra_permissions"]
    defaults = ROLE_DEFAULT_PERMISSIONS.get(user["role"], [])
    return sorted(set(user.get("permissions", [])) - set(defaults))


def effective_permissions(role: str, extra_permissions: List[str]) -> List[str]:
    base = set(ROLE_DEFAULT_PERMISSIONS.get(role, []))
    base.update(extra_permissions)
    return sorted(base)
