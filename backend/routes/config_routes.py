from fastapi import APIRouter, HTTPException, Depends, Query, UploadFile, File
import httpx
import os
from auth import require_admin
from database import config_collection
from models import ConfigUpdate, generate_uuid
from audit import log_audit
from datetime import datetime

router = APIRouter(prefix="/api/config", tags=["config"])

DEFAULT_CONFIG = {
    "type": "app_config",
    "app_name": "DubaiProp Hub",
    "dashboard_headline": "Cross-Border Real Estate CRM",
    "total_sales_display": "1K+",
    "total_properties_display": "100+",
    "monthly_target_meetings": 8,
    "base_payout_per_meeting": 1875,
    "bonus_payout_above_target": 3000,
    "commission_percentage": 1.0,
    "commission_percentage_alt": 0.8,
    "currency": "AED",
    "show_app_name": True,
    "show_tagline": True,
    "logo_shape": "square",
    "aed_to_inr_rate": 22.5,
    "rechurn_days": 15,
}

@router.post("/upload-logo")
async def upload_logo(file: UploadFile = File(...), admin=Depends(require_admin)):
    """Upload a new logo image."""
    import shutil
    allowed = [".jpg", ".jpeg", ".png", ".svg", ".webp"]
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in allowed:
        raise HTTPException(status_code=400, detail="Only image files allowed")
    content = await file.read()
    logo_path = "/var/www/assets/logo.jpg"
    with open(logo_path, "wb") as f:
        f.write(content)
    return {"message": "Logo updated successfully", "path": "/logo.jpg"}

@router.post("/upload-favicon")
async def upload_favicon(file: UploadFile = File(...), admin=Depends(require_admin)):
    """Upload a new favicon."""
    data = await file.read()
    ext = os.path.splitext(file.filename)[1].lower() or '.png'
    for path in ["/var/www/assets/favicon.ico", "/var/www/assets/favicon.svg", "/var/www/assets/favicon.png"]:
        try:
            import os as _os
            if _os.path.exists(path):
                _os.remove(path)
        except: pass
    save_path = f"/var/www/assets/favicon{ext}"
    with open(save_path, "wb") as f:
        f.write(data)
    return {"message": "Favicon updated", "path": f"/favicon{ext}"}

@router.get("/exchange-rate")
async def get_live_exchange_rate():
    """Fetch live AED to INR rate from public API."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            res = await client.get("https://open.er-api.com/v6/latest/AED")
            data = res.json()
            rate = data["rates"]["INR"]
            # Update config with latest rate
            await config_collection.update_one(
                {"type": "app_config"},
                {"$set": {"aed_to_inr_rate": rate, "rate_updated_at": datetime.utcnow().isoformat()}}
            )
            return {"aed_to_inr_rate": rate, "source": "live", "updated_at": datetime.utcnow().isoformat()}
    except Exception as e:
        config = await config_collection.find_one({"type": "app_config"})
        return {"aed_to_inr_rate": config.get("aed_to_inr_rate", 22.5) if config else 22.5, "source": "cached", "error": str(e)}

@router.get("")
async def get_config():
    """Get app configuration. Public for branding."""
    config = await config_collection.find_one({"type": "app_config"}, {"_id": 0})
    if not config:
        # Create default
        config = {**DEFAULT_CONFIG, "id": generate_uuid(), "created_at": datetime.utcnow().isoformat()}
        await config_collection.insert_one(config)
        config.pop("_id", None)
    return config

@router.put("")
async def update_config(req: ConfigUpdate, admin=Depends(require_admin)):
    """Admin updates configuration."""
    config = await config_collection.find_one({"type": "app_config"})
    if not config:
        config = {**DEFAULT_CONFIG, "id": generate_uuid(), "created_at": datetime.utcnow().isoformat()}
        await config_collection.insert_one(config)

    old_vals = {k: config.get(k) for k in req.dict().keys() if req.dict()[k] is not None}
    update_data = {k: v for k, v in req.dict().items() if v is not None}
    update_data["updated_at"] = datetime.utcnow().isoformat()

    await config_collection.update_one({"type": "app_config"}, {"$set": update_data})
    await log_audit(admin["id"], admin["name"], "update", "config", "app_config",
                    old_value=old_vals, new_value=update_data)

    updated = await config_collection.find_one({"type": "app_config"}, {"_id": 0})
    return updated
