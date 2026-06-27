"""
Run once to bootstrap the platform superadmin.

Usage:
    python seed_superadmin.py
    python seed_superadmin.py --email admin@propella.io --password MyPass@123
"""

import asyncio
import argparse
import os
import uuid
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()

import motor.motor_asyncio
import bcrypt

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
DB_NAME   = os.getenv("DB_NAME", "propella")

client = motor.motor_asyncio.AsyncIOMotorClient(MONGO_URL)
db     = client[DB_NAME]
users  = db["users"]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


async def seed(email: str, password: str):
    existing = await users.find_one({"email": email})
    if existing:
        print(f"[!] User with email '{email}' already exists. Aborting.")
        return

    doc = {
        "_id":           str(uuid.uuid4()),
        "org_id":        None,
        "email":         email,
        "password_hash": hash_password(password),
        "full_name":     "Super Admin",
        "phone":         None,
        "role":          "superadmin",
        "permissions":   [],
        "reports_to":    None,
        "is_active":     True,
        "is_superadmin": True,
        "is_onboarded":  True,
        "joining_date":  datetime.utcnow().strftime("%Y-%m-%d"),
        "created_by":    None,
        "created_at":    datetime.utcnow().isoformat(),
        "updated_at":    datetime.utcnow().isoformat(),
    }

    await users.insert_one(doc)
    print(f"[+] Superadmin created successfully.")
    print(f"    Email   : {email}")
    print(f"    Password: {password}")
    print(f"    ID      : {doc['_id']}")
    print()
    print("    Now login via POST /api/auth/login and use the token for /api/superadmin/* routes.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the platform superadmin")
    parser.add_argument("--email",    default="superadmin@propella.io")
    parser.add_argument("--password", default="Propella@123")
    args = parser.parse_args()

    asyncio.run(seed(args.email, args.password))
