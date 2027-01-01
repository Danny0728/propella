"""
API tests. They need a real MongoDB:

    docker run --rm -p 27018:27017 mongo:7
    TEST_MONGO_URL=mongodb://localhost:27018 pytest

Each run uses its own database and drops it afterwards.
"""
import os
import sys
import uuid
from pathlib import Path

import pytest
from pymongo import MongoClient

MONGO_URL = os.environ.get("TEST_MONGO_URL", "mongodb://localhost:27018")
DB_NAME = f"propella_test_{uuid.uuid4().hex[:8]}"

# Set before the app is imported, so a developer's .env can never point tests at real data
os.environ.update(
    MONGO_URL=MONGO_URL, DB_NAME=DB_NAME, RESEND_API_KEY="", JWT_SECRET="test-secret-" + "x" * 32
)
sys.path.insert(0, str(Path(__file__).parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import server  # noqa: E402

PASSWORD = "correct-horse-1"
PASSWORD_HASH = auth.hash_password(PASSWORD)


@pytest.fixture(scope="session")
def client():
    async def no_cron():
        pass

    server.run_cron = no_cron
    with TestClient(server.app) as c:
        yield c
    MongoClient(MONGO_URL).drop_database(DB_NAME)


@pytest.fixture
def db(client):
    database = MongoClient(MONGO_URL)[DB_NAME]
    for name in database.list_collection_names():
        database[name].delete_many({})
    return database


class Org:
    """Two full chains, so cross-team access can be tested:

    admin -> director -> sales_lead -> manager  -> exec, exec2
                                    -> manager2 -> other_exec
    """

    def __init__(self, client, db, name):
        self.client, self.db, self.id = client, db, name
        db.organizations.insert_one({
            "_id": name, "name": name, "slug": name, "is_active": True,
            "max_users": 20, "admin_email": f"admin@{name}.com",
        })
        self.add("admin", "admin")
        self.add("director", "director", "admin")
        self.add("sales_lead", "sales_lead", "director")
        self.add("manager", "manager", "sales_lead")
        self.add("manager2", "manager", "sales_lead")
        self.add("exec", "executive", "manager")
        self.add("exec2", "executive", "manager")
        self.add("other_exec", "executive", "manager2")
        self.add("marketing", "marketing", "admin")

    def uid(self, key):
        return f"{self.id}-{key}"

    def add(self, key, role, boss=None, **extra):
        self.db.users.insert_one({
            "_id": self.uid(key), "org_id": self.id, "email": f"{key}@{self.id}.com",
            "password_hash": PASSWORD_HASH, "full_name": key, "phone": "", "role": role,
            "permissions": auth.effective_permissions(role, []),
            "reports_to": self.uid(boss) if boss else None,
            "is_active": True, "is_superadmin": False, **extra,
        })

    def call(self, key, method, url, **kw):
        token = auth.create_token(self.uid(key), self.id, "", [], False)
        return self.client.request(method, url, headers={"Authorization": f"Bearer {token}"}, **kw)

    def lead(self, key="exec", **fields):
        res = self.call(key, "POST", "/api/leads", json={"name": "L", "phone": "9876543210", **fields})
        assert res.status_code == 200, res.text
        return res.json()

    def lead_ids(self, key, query=""):
        res = self.call(key, "GET", f"/api/leads{query}")
        assert res.status_code == 200, res.text
        return {lead["id"] for lead in res.json()["leads"]}


@pytest.fixture
def org(client, db):
    return Org(client, db, "acme")


@pytest.fixture
def rival(client, db, org):
    return Org(client, db, "rival")
