import os
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv

load_dotenv()

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
# MONGO_DB is the older name for the same setting
DB_NAME = os.getenv("DB_NAME") or os.getenv("MONGO_DB") or "propella"

client = AsyncIOMotorClient(MONGO_URL)
db = client[DB_NAME]

# Collections
organizations = db["organizations"]
org_invitations = db["org_invitations"]
org_config = db["org_config"]
users = db["users"]
leads = db["leads"]
properties = db["properties"]
developers = db["developers"]
projects = db["projects"]
unit_types = db["unit_types"]
meetings = db["meetings"]
deals = db["deals"]
call_logs = db["call_logs"]
manual_call_logs = db["manual_call_logs"]
payroll = db["payroll"]
attendance = db["attendance"]
activity_logs = db["activity_logs"]
audit_logs = db["audit_logs"]
lead_groups = db["lead_groups"]
lead_batches = db["lead_batches"]
reminders = db["reminders"]
location_tracking = db["location_tracking"]
incentives = db["incentives"]
exchange_rates = db["exchange_rates"]


async def create_indexes():
    await organizations.create_index("slug", unique=True)
    await organizations.create_index("admin_email")

    await org_invitations.create_index("token_hash")
    await org_invitations.create_index([("org_id", 1), ("status", 1)])

    await users.create_index("email", unique=True)
    await users.create_index([("org_id", 1), ("role", 1)])
    await users.create_index([("org_id", 1), ("reports_to", 1)])
    await users.create_index([("org_id", 1), ("is_active", 1)])

    await leads.create_index([("org_id", 1), ("status", 1)])
    await leads.create_index([("org_id", 1), ("assigned_to", 1)])
    await leads.create_index([("org_id", 1), ("is_deleted", 1)])
    await leads.create_index([("org_id", 1), ("group_id", 1)])
    await leads.create_index([("org_id", 1), ("churn_status", 1)])

    await properties.create_index([("org_id", 1), ("status", 1)])
    await properties.create_index([("org_id", 1), ("is_deleted", 1)])

    for inventory in (developers, projects, unit_types):
        await inventory.create_index([("org_id", 1), ("is_deleted", 1)])

    await meetings.create_index([("org_id", 1), ("agent_id", 1)])
    await meetings.create_index([("org_id", 1), ("lead_id", 1)])
    await meetings.create_index([("org_id", 1), ("meeting_date", -1)])

    await deals.create_index([("org_id", 1), ("agent_id", 1)])
    await deals.create_index([("org_id", 1), ("status", 1)])
    await deals.create_index([("org_id", 1), ("lead_id", 1)])

    await payroll.create_index([("org_id", 1), ("user_id", 1), ("month", 1), ("year", 1)])

    await attendance.create_index([("org_id", 1), ("user_id", 1), ("date", -1)])

    await activity_logs.create_index([("org_id", 1), ("user_id", 1), ("timestamp", -1)])

    await audit_logs.create_index([("org_id", 1), ("timestamp", -1)])

    await location_tracking.create_index([("org_id", 1), ("user_id", 1), ("timestamp", -1)])

    await incentives.create_index([("org_id", 1), ("user_id", 1)])
    await incentives.create_index([("org_id", 1), ("status", 1)])

    await call_logs.create_index([("org_id", 1), ("agent_id", 1), ("timestamp", -1)])

    await lead_groups.create_index([("org_id", 1), ("is_deleted", 1)])
