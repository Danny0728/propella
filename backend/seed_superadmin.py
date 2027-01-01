"""
Run once to bootstrap the platform superadmin.

Usage:
    python seed_superadmin.py --email you@example.com
    python seed_superadmin.py --email you@example.com --reset   # new password for an existing superadmin

A random password is generated and printed once unless --password is given.
"""

import asyncio
import argparse
import os
import secrets
import uuid
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()

import motor.motor_asyncio
import bcrypt

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
DB_NAME   = os.getenv("DB_NAME") or os.getenv("MONGO_DB") or "propella"

client = motor.motor_asyncio.AsyncIOMotorClient(MONGO_URL)
db     = client[DB_NAME]
users  = db["users"]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


async def seed(email: str, password: str, reset: bool = False):
    if reset:
        result = await users.update_one(
            {"email": email, "is_superadmin": True},
            {"$set": {"password_hash": hash_password(password),
                      "updated_at": datetime.utcnow().isoformat()},
             "$inc": {"token_version": 1}},
        )
        if result.matched_count:
            print(f"[+] New password for {email}: {password}")
        else:
            print(f"[!] No superadmin with email '{email}'.")
        return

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
    parser.add_argument("--password", help="at least 12 characters; random if omitted")
    parser.add_argument("--reset",    action="store_true", help="reset an existing superadmin's password")
    args = parser.parse_args()

    password = args.password or secrets.token_urlsafe(16)
    if len(password) < 12 or password == "Propella@123":
        parser.error("choose a password of at least 12 characters")

    asyncio.run(seed(args.email, password, args.reset))
