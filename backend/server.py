import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

from database import create_indexes
from cron.exchange_rate_cron import run_cron

from routes.auth_routes import router as auth_router
from routes.invite_routes import router as invite_router
from routes.superadmin_routes import router as superadmin_router
from routes.user_routes import router as user_router
from routes.lead_routes import router as lead_router
from routes.hr_routes import router as hr_router
from routes.config_routes import router as config_router
from routes.report_routes import router as report_router
from routes.property_routes_v2 import router as property_router
from routes.meeting_routes import router as meeting_router
from routes.deal_routes import router as deal_router
from routes.audit_routes import router as audit_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_indexes()
    asyncio.create_task(run_cron())
    logger.info("Propella CRM backend started")
    yield


app = FastAPI(title="Propella CRM", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(invite_router)
app.include_router(superadmin_router)
app.include_router(user_router)
app.include_router(lead_router)
app.include_router(hr_router)
app.include_router(config_router)
app.include_router(report_router)
app.include_router(property_router)
app.include_router(meeting_router)
app.include_router(deal_router)
app.include_router(audit_router)


@app.get("/health")
async def health():
    return {"status": "ok"}
