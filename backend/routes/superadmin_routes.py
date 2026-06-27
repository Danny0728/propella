from datetime import datetime, timedelta
from fastapi import APIRouter, HTTPException, Depends, Request

from database import organizations, org_invitations, users
from auth import require_superadmin, generate_invite_token, effective_permissions
from email_service import send_org_invite
from models import OrgCreate, OrgUpdate

router = APIRouter(prefix="/api/superadmin", tags=["superadmin"])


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

    now = datetime.utcnow().isoformat()
    org = {
        "_id": __import__("uuid").uuid4().__str__(),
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
        "_id": __import__("uuid").uuid4().__str__(),
        "org_id": org["_id"],
        "email": body.admin_email,
        "token_hash": token_hash,
        "role": "admin",
        "status": "pending",
        "expires_at": (datetime.utcnow() + timedelta(days=7)).isoformat(),
        "created_at": now,
    }
    await org_invitations.insert_one(invite)

    send_org_invite(body.admin_email, body.name, raw_token, invite["_id"])

    return {"message": "Organization created and invite sent", "org_id": org["_id"]}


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

    await org_invitations.update_many(
        {"org_id": org_id, "status": "pending"},
        {"$set": {"status": "revoked"}}
    )

    raw_token, token_hash = generate_invite_token()
    now = datetime.utcnow().isoformat()
    invite = {
        "_id": __import__("uuid").uuid4().__str__(),
        "org_id": org_id,
        "email": org["admin_email"],
        "token_hash": token_hash,
        "role": "admin",
        "status": "pending",
        "expires_at": (datetime.utcnow() + timedelta(days=7)).isoformat(),
        "created_at": now,
    }
    await org_invitations.insert_one(invite)
    send_org_invite(org["admin_email"], org["name"], raw_token, invite["_id"])
    return {"message": "Invite resent"}


# ---- Org users (read-only audit) ----------------------------------------

@router.get("/orgs/{org_id}/users")
async def list_org_users(org_id: str, _=Depends(require_superadmin)):
    docs = await users.find({"org_id": org_id}, {"password_hash": 0}).to_list(None)
    return [_serialize(d) for d in docs]
