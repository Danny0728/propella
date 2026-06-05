from fastapi import APIRouter, Request, HTTPException, Depends, Query
from fastapi.responses import PlainTextResponse
from auth import get_current_user, require_admin
from database import leads_collection, db
from models import generate_uuid
from datetime import datetime
from phone_utils import normalize_phone
import os, hmac, hashlib, json

router = APIRouter(prefix="/api/meta", tags=["meta"])
meta_config_col = db["meta_config"]

@router.get("/webhook")
async def verify_webhook(
    hub_mode: str = Query(None, alias="hub.mode"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
    hub_challenge: str = Query(None, alias="hub.challenge")
):
    """Facebook webhook verification."""
    config = await meta_config_col.find_one({"type": "meta_config"})
    verify_token = config.get("verify_token", "") if config else ""
    if hub_mode == "subscribe" and hub_verify_token == verify_token:
        return PlainTextResponse(hub_challenge)
    raise HTTPException(status_code=403, detail="Verification failed")

@router.post("/webhook")
async def receive_leads(request: Request):
    """Receive Facebook Lead Ads via webhook."""
    body = await request.body()
    config = await meta_config_col.find_one({"type": "meta_config"})
    if not config:
        return {"status": "no config"}

    # Verify signature
    app_secret = config.get("app_secret", "")
    if app_secret:
        signature = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise HTTPException(status_code=403, detail="Invalid signature")

    data = json.loads(body)
    leads_inserted = 0

    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "leadgen":
                continue
            value = change.get("value", {})
            lead_id_fb = value.get("leadgen_id", "")

            # Fetch lead details from Meta
            import httpx
            access_token = config.get("access_token", "")
            if access_token and lead_id_fb:
                try:
                    async with httpx.AsyncClient() as client:
                        res = await client.get(
                            f"https://graph.facebook.com/v18.0/{lead_id_fb}",
                            params={"access_token": access_token, "fields": "field_data,created_time"}
                        )
                        lead_data = res.json()
                        fields = {f["name"]: f["values"][0] if f["values"] else "" for f in lead_data.get("field_data", [])}

                        name = fields.get("full_name") or fields.get("first_name", "") + " " + fields.get("last_name", "")
                        phone = normalize_phone(fields.get("phone_number", "") or fields.get("mobile", ""))
                        email = fields.get("email", "")

                        if not name.strip():
                            now = datetime.utcnow()
                            prefix = now.strftime("%d%b%y").upper()
                            day_start = now.replace(hour=0,minute=0,second=0,microsecond=0).isoformat()
                            count = await leads_collection.count_documents({"name": {"$regex": f"^{prefix}"}, "created_at": {"$gte": day_start}})
                            name = f"{prefix}{count+1:04d}"

                        lead_doc = {
                            "id": generate_uuid(),
                            "name": name.strip(),
                            "phone": phone,
                            "email": email,
                            "source": "facebook_ads",
                            "status": "new",
                            "assigned_agent_id": None,
                            "notes": "",
                            "property_interest": "",
                            "budget": "",
                            "occupation": "",
                            "is_urgent": True,
                            "client_notes": [],
                            "assignment_history": [],
                            "churn_status": None,
                            "churn_date": None,
                            "is_deleted": False,
                            "created_by": "meta_webhook",
                            "created_at": datetime.utcnow().isoformat(),
                            "updated_at": datetime.utcnow().isoformat()
                        }
                        await leads_collection.insert_one(lead_doc)
                        leads_inserted += 1
                except Exception as e:
                    print(f"Meta lead fetch error: {e}")

    return {"status": "ok", "leads_inserted": leads_inserted}

@router.get("/config")
async def get_meta_config(user=Depends(get_current_user)):
    config = await meta_config_col.find_one({"type": "meta_config"}, {"_id": 0, "app_secret": 0})
    return config or {}

@router.post("/config")
async def save_meta_config(req: dict, admin=Depends(require_admin)):
    req["type"] = "meta_config"
    await meta_config_col.update_one({"type": "meta_config"}, {"$set": req}, upsert=True)
    return {"message": "Meta config saved"}
