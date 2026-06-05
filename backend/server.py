import os
import logging
import time
from contextlib import asynccontextmanager
from urllib.parse import urlparse
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from database import client, users_collection, leads_collection, config_collection, MONGO_DB
from auth import hash_password
from models import generate_uuid
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

from routes.auth_routes import router as auth_router
from routes.lead_routes import router as lead_router
from routes.agent_routes import router as agent_router
from routes.call_routes import router as call_router
from routes.activity_routes import router as activity_router
from routes.admin_routes import router as admin_router
from routes.property_routes import router as property_router
from routes.meeting_routes import router as meeting_router
from routes.deal_routes import router as deal_router
from routes.payroll_routes import router as payroll_router
from routes.config_routes import router as config_router
from routes.report_routes import router as report_router


async def seed_admin():
    admin = await users_collection.find_one({"username": "admin"})
    if not admin:
        admin_doc = {
            "id": generate_uuid(),
            "username": "admin",
            "password_hash": hash_password("Kunalmainadmin"),
            "name": "Admin",
            "email": "admin@dubaiprophub.com",
            "phone": "",
            "role": "admin",
            "agent_type": None,
            "twilio_number": None,
            "is_active": True,
            "is_deleted": False,
            "joining_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "created_at": datetime.utcnow().isoformat()
        }
        await users_collection.insert_one(admin_doc)
        logger.info("Admin user created: admin / Kunalmainadmin")
    else:
        # Ensure admin has new fields
        updates = {}
        if "is_deleted" not in admin:
            updates["is_deleted"] = False
        if "agent_type" not in admin:
            updates["agent_type"] = None
        if "joining_date" not in admin:
            updates["joining_date"] = datetime.utcnow().strftime("%Y-%m-%d")
        if updates:
            await users_collection.update_one({"username": "admin"}, {"$set": updates})
        logger.info("Admin user already exists")

    # Seed default config
    config = await config_collection.find_one({"type": "app_config"})
    if not config:
        from routes.config_routes import DEFAULT_CONFIG
        config_doc = {**DEFAULT_CONFIG, "id": generate_uuid(), "created_at": datetime.utcnow().isoformat()}
        await config_collection.insert_one(config_doc)
        logger.info("Default config created")

    # Migrate existing users: add missing fields
    await users_collection.update_many(
        {"is_deleted": {"$exists": False}},
        {"$set": {"is_deleted": False}}
    )
    await users_collection.update_many(
        {"agent_type": {"$exists": False}},
        {"$set": {"agent_type": "normal_agent"}}
    )
    await users_collection.update_many(
        {"joining_date": {"$exists": False}},
        {"$set": {"joining_date": datetime.utcnow().strftime("%Y-%m-%d")}}
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting CRM Telephony Server...")
    await seed_admin()
    await users_collection.create_index("id", unique=True)
    await users_collection.create_index("username", unique=True)
    yield
    logger.info("Shutting down...")


app = FastAPI(
    title="DubaiProp Hub CRM",
    description="Full CRM with Telephony, HR, Payroll",
    version="2.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(lead_router)
app.include_router(agent_router)
app.include_router(call_router)
app.include_router(activity_router)
app.include_router(admin_router)
app.include_router(property_router)
app.include_router(meeting_router)
app.include_router(deal_router)
app.include_router(payroll_router)
app.include_router(config_router)
app.include_router(report_router)

from routes.pipeline_routes import router as pipeline_router
app.include_router(pipeline_router)

from routes.property_routes_v2 import router as property_v2_router
app.include_router(property_v2_router)

from routes.group_routes import router as group_router
app.include_router(group_router)

from routes.meta_routes import router as meta_router
app.include_router(meta_router)

from routes.meta_routes import router as meta_router
app.include_router(meta_router)


def _mongo_hostname_for_display() -> str:
    url = os.environ.get("MONGO_URL", "")
    try:
        return urlparse(url).hostname or "unknown"
    except Exception:
        return "unknown"


@app.get("/api/health")
async def health_check():
    mongo = {
        "database": MONGO_DB,
        "host": _mongo_hostname_for_display(),
    }
    try:
        t0 = time.perf_counter()
        await client.admin.command("ping")
        mongo["ping_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        mongo["ok"] = True
        mongo["users_count"] = await users_collection.count_documents({})
        mongo["leads_count"] = await leads_collection.count_documents({})
    except Exception as e:
        mongo["ok"] = False
        mongo["error"] = str(e)

    return {
        "status": "healthy" if mongo.get("ok") else "degraded",
        "timestamp": datetime.utcnow().isoformat(),
        "twilio_configured": bool(os.environ.get("TWILIO_ACCOUNT_SID")),
        "version": "2.0.0",
        "mongodb": mongo,
    }
