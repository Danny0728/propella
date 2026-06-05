import os
from motor.motor_asyncio import AsyncIOMotorClient

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
MONGO_DB = os.environ.get("MONGO_DB", "crm_telephony")

client = AsyncIOMotorClient(MONGO_URL)
db = client[MONGO_DB]

# Collections
users_collection = db["users"]
leads_collection = db["leads"]
call_logs_collection = db["call_logs"]
activity_logs_collection = db["activity_logs"]
manual_call_logs_collection = db["manual_call_logs"]
twilio_numbers_collection = db["twilio_numbers"]
properties_collection = db["properties"]
meetings_collection = db["meetings"]
deals_collection = db["deals"]
payroll_collection = db["payroll"]
audit_logs_collection = db["audit_logs"]
config_collection = db["config"]
attendance_collection = db["attendance"]
reminders_collection = db["reminders"]
