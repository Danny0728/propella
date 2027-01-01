from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
import httpx
import os
import base64
from audit import log_audit, log_update
from auth import get_current_user, require_permission
from database import org_config
from models import OrgConfigUpdate
from datetime import datetime

router = APIRouter(prefix="/api/config", tags=["config"])

MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
}

DEFAULT_CONFIG = {
    "app_name": "Propella CRM",
    "dashboard_headline": "Welcome to your CRM",
    "total_sales_display": "1K+",
    "total_properties_display": "100+",
    "monthly_target_meetings": 8,
    "base_payout_per_meeting": 500.0,
    "bonus_payout_above_target": 1000.0,
    "commission_percentage": 1.0,
    "commission_percentage_alt": 0.8,
    "currency": "USD",
    "show_app_name": True,
    "show_tagline": True,
    "logo_shape": "square",
    "usd_to_inr_rate": 83.0,
    "rechurn_days": 7,
}

@router.post("/upload-logo")
async def upload_logo(file: UploadFile = File(...), admin=Depends(require_permission("manage_config"))):
    """Upload a new logo image, stored as a data URI on the org config."""
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in MIME_TYPES or ext == ".ico":
        raise HTTPException(status_code=400, detail="Only JPG, PNG, SVG, or WEBP images allowed")
    content = await file.read()
    if len(content) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image too large (max 2MB)")
    data_uri = f"data:{MIME_TYPES[ext]};base64,{base64.b64encode(content).decode()}"
    await org_config.update_one(
        {"org_id": admin["org_id"]},
        {"$set": {"logo_data": data_uri, "updated_at": datetime.utcnow().isoformat()}},
        upsert=True,
    )
    await log_audit(admin, "update", "config", details="Logo")
    return {"message": "Logo updated successfully", "logo_data": data_uri}

@router.post("/upload-favicon")
async def upload_favicon(file: UploadFile = File(...), admin=Depends(require_permission("manage_config"))):
    """Upload a new favicon, stored as a data URI on the org config."""
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in MIME_TYPES:
        raise HTTPException(status_code=400, detail="Only ICO, PNG, SVG, JPG, or WEBP images allowed")
    content = await file.read()
    if len(content) > 1 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image too large (max 1MB)")
    data_uri = f"data:{MIME_TYPES[ext]};base64,{base64.b64encode(content).decode()}"
    await org_config.update_one(
        {"org_id": admin["org_id"]},
        {"$set": {"favicon_data": data_uri, "updated_at": datetime.utcnow().isoformat()}},
        upsert=True,
    )
    await log_audit(admin, "update", "config", details="Favicon")
    return {"message": "Favicon updated", "favicon_data": data_uri}

@router.get("/exchange-rate")
async def get_live_exchange_rate(user=Depends(require_permission("manage_config"))):
    """Fetch live USD to INR rate from public API."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            res = await client.get("https://open.er-api.com/v6/latest/USD")
            data = res.json()
            rate = data["rates"]["INR"]
            before = await org_config.find_one({"org_id": user["org_id"]}) or {}
            await log_update(user, "config", {**DEFAULT_CONFIG, **before, "_id": user["org_id"]},
                             {"usd_to_inr_rate": rate}, details="Live rate")
            await org_config.update_one(
                {"org_id": user["org_id"]},
                {"$set": {"usd_to_inr_rate": rate, "rate_updated_at": datetime.utcnow().isoformat()}},
                upsert=True,
            )
            return {"usd_to_inr_rate": rate, "source": "live", "updated_at": datetime.utcnow().isoformat()}
    except Exception as e:
        config = await org_config.find_one({"org_id": user["org_id"]})
        return {"usd_to_inr_rate": config.get("usd_to_inr_rate", 83.0) if config else 83.0, "source": "cached", "error": str(e)}

@router.get("")
async def get_config(user=Depends(get_current_user)):
    """Get org configuration."""
    config = await org_config.find_one({"org_id": user["org_id"]}, {"_id": 0})
    return {**DEFAULT_CONFIG, **(config or {})}

@router.put("")
async def update_config(req: OrgConfigUpdate, admin=Depends(require_permission("manage_config"))):
    """Admin updates org configuration."""
    org_id = admin["org_id"]
    update_data = {k: v for k, v in req.dict().items() if v is not None}
    before = await org_config.find_one({"org_id": org_id}) or {}
    update_data["updated_at"] = datetime.utcnow().isoformat()

    await org_config.update_one({"org_id": org_id}, {"$set": update_data}, upsert=True)

    await log_update(admin, "config", {**DEFAULT_CONFIG, **before, "_id": org_id}, update_data)

    config = await org_config.find_one({"org_id": org_id}, {"_id": 0})
    return {**DEFAULT_CONFIG, **config}
