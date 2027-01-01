import uuid
from datetime import datetime
from fastapi import APIRouter, HTTPException

from database import org_invitations, organizations, org_config, users
from auth import hash_invite_token, hash_password, create_token, effective_permissions, validate_new_password
from models import InviteCompleteRequest

router = APIRouter(prefix="/api/invite", tags=["invite"])


@router.get("/validate")
async def validate_invite(token: str, id: str):
    token_hash = hash_invite_token(token)
    invite = await org_invitations.find_one({"_id": id, "token_hash": token_hash})
    if not invite:
        raise HTTPException(400, "Invalid or expired invitation link")
    if invite["status"] != "pending":
        raise HTTPException(400, f"Invitation is {invite['status']}")
    if datetime.utcnow().isoformat() > invite["expires_at"]:
        await org_invitations.update_one({"_id": id}, {"$set": {"status": "expired"}})
        raise HTTPException(400, "Invitation link has expired")

    org = await organizations.find_one({"_id": invite["org_id"]})
    return {
        "org_name": org["name"] if org else "",
        "email": invite["email"],
        "invitation_id": invite["_id"],
    }


@router.post("/complete")
async def complete_invite(body: InviteCompleteRequest):
    validate_new_password(body.password)
    token_hash = hash_invite_token(body.token)
    invite = await org_invitations.find_one(
        {"_id": body.invitation_id, "token_hash": token_hash}
    )
    if not invite:
        raise HTTPException(400, "Invalid invitation")
    if invite["status"] != "pending":
        raise HTTPException(400, f"Invitation is {invite['status']}")
    if datetime.utcnow().isoformat() > invite["expires_at"]:
        raise HTTPException(400, "Invitation has expired")

    org_id = invite["org_id"]
    role = invite["role"]

    org = await organizations.find_one({"_id": org_id})
    if not org or not org.get("is_active", True):
        raise HTTPException(400, "This organization is inactive")

    existing = await users.find_one({"email": invite["email"]})
    if existing:
        raise HTTPException(400, "An account with this email already exists")

    now = datetime.utcnow().isoformat()
    perms = effective_permissions(role, [])
    user_id = str(uuid.uuid4())

    user_doc = {
        "_id": user_id,
        "org_id": org_id,
        "email": invite["email"],
        "password_hash": hash_password(body.password),
        "full_name": body.full_name,
        "phone": "",
        "role": role,
        "permissions": perms,
        "reports_to": None,
        "is_active": True,
        "is_superadmin": False,
        "is_onboarded": True,
        "profile_picture": None,
        "joining_date": now[:10],
        "created_by": "invite",
        "created_at": now,
        "updated_at": now,
    }
    await users.insert_one(user_doc)

    # create default org_config on first admin onboard
    existing_config = await org_config.find_one({"org_id": org_id})
    if not existing_config:
        await org_config.insert_one({
            "_id": str(uuid.uuid4()),
            "org_id": org_id,
            "app_name": "Propella CRM",
            "dashboard_headline": "Welcome to your CRM",
            "monthly_target_meetings": 8,
            "base_payout_per_meeting": 500.0,
            "bonus_payout_above_target": 1000.0,
            "commission_percentage": 1.0,
            "currency": "USD",
            "rechurn_days": 7,
            "logo_url": None,
            "favicon_url": None,
            "created_at": now,
            "updated_at": now,
        })

    await org_invitations.update_one(
        {"_id": body.invitation_id},
        {"$set": {"status": "accepted"}}
    )

    token = create_token(user_id, org_id, role, perms, is_superadmin=False)
    return {
        "token": token,
        "user": {
            "id": user_id,
            "email": invite["email"],
            "full_name": body.full_name,
            "role": role,
            "org_id": org_id,
            "permissions": perms,
            "is_superadmin": False,
        },
    }
