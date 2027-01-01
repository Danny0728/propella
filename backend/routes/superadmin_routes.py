import asyncio
import logging
import uuid
from datetime import datetime, timedelta
from fastapi import APIRouter, HTTPException, Depends

from database import organizations, org_invitations, users
from auth import require_superadmin, generate_invite_token
from email_service import send_org_invite
from models import OrgCreate, OrgUpdate

router = APIRouter(prefix="/api/superadmin", tags=["superadmin"])
logger = logging.getLogger(__name__)


async def _send_invite(*args) -> bool:
    """The email client blocks, so run it in a thread. Returns False if sending failed."""
    try:
        await asyncio.to_thread(send_org_invite, *args)
        return True
    except Exception:
        logger.exception("Could not send the org invite email")
        return False


def _serialize(doc: dict) -> dict:
    doc["id"] = str(doc.pop("_id"))
    return doc


# ---- Orgs ----------------------------------------------------------------

@router.post("/orgs")
async def create_org(body: OrgCreate, _=Depends(require_superadmin)):
    slug = body.name.lower().replace(" ", "-")
    existing = await organizations.find_one({"slug": slug})
    if existing:
        raise HTTPException(400, "An organization with this name already exists")
    if await users.find_one({"email": body.admin_email}):
        raise HTTPException(400, "The admin email already belongs to an account")

    now = datetime.utcnow().isoformat()
    org = {
        "_id": str(uuid.uuid4()),
        "name": body.name,
        "slug": slug,
        "billing_email": body.billing_email,
        "admin_email": body.admin_email,
        "plan": body.plan,
        "max_users": body.max_users,
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    await organizations.insert_one(org)

    raw_token, token_hash = generate_invite_token()
    invite = {
        "_id": str(uuid.uuid4()),
        "org_id": org["_id"],
        "email": body.admin_email,
        "token_hash": token_hash,
        "role": "admin",
        "status": "pending",
        "expires_at": (datetime.utcnow() + timedelta(days=7)).isoformat(),
        "created_at": now,
    }
    await org_invitations.insert_one(invite)

    sent = await _send_invite(body.admin_email, body.name, raw_token, invite["_id"])
    message = (
        "Organization created and invite sent" if sent
        else "Organization created, but the invite email failed. Use Resend Invite to try again."
    )
    return {"message": message, "org_id": org["_id"], "invite_sent": sent}


@router.get("/orgs")
async def list_orgs(_=Depends(require_superadmin)):
    docs = await organizations.find({}).to_list(None)
    result = []
    for doc in docs:
        org = _serialize(doc)
        org["user_count"] = await users.count_documents(
            {"org_id": org["id"], "is_active": True}
        )
        result.append(org)
    return result


@router.get("/orgs/{org_id}")
async def get_org(org_id: str, _=Depends(require_superadmin)):
    doc = await organizations.find_one({"_id": org_id})
    if not doc:
        raise HTTPException(404, "Organization not found")
    return _serialize(doc)


@router.put("/orgs/{org_id}")
async def update_org(org_id: str, body: OrgUpdate, _=Depends(require_superadmin)):
    update = {k: v for k, v in body.model_dump().items() if v is not None}
    if not update:
        raise HTTPException(400, "No fields to update")
    update["updated_at"] = datetime.utcnow().isoformat()
    await organizations.update_one({"_id": org_id}, {"$set": update})
    return {"message": "Organization updated"}


@router.post("/orgs/{org_id}/resend-invite")
async def resend_invite(org_id: str, _=Depends(require_superadmin)):
    org = await organizations.find_one({"_id": org_id})
    if not org:
        raise HTTPException(404, "Organization not found")
    if await users.find_one({"email": org["admin_email"]}):
        raise HTTPException(400, "This admin has already activated their account")

    await org_invitations.update_many(
        {"org_id": org_id, "status": "pending"},
        {"$set": {"status": "revoked"}}
    )

    raw_token, token_hash = generate_invite_token()
    now = datetime.utcnow().isoformat()
    invite = {
        "_id": str(uuid.uuid4()),
        "org_id": org_id,
        "email": org["admin_email"],
        "token_hash": token_hash,
        "role": "admin",
        "status": "pending",
        "expires_at": (datetime.utcnow() + timedelta(days=7)).isoformat(),
        "created_at": now,
    }
    await org_invitations.insert_one(invite)
    if not await _send_invite(org["admin_email"], org["name"], raw_token, invite["_id"]):
        raise HTTPException(502, "The invite email could not be sent. Check the email settings.")
    return {"message": "Invite resent"}


# ---- Org users (read-only audit) ----------------------------------------

@router.get("/orgs/{org_id}/users")
async def list_org_users(org_id: str, _=Depends(require_superadmin)):
    docs = await users.find({"org_id": org_id}, {"password_hash": 0}).to_list(None)
    return [_serialize(d) for d in docs]
