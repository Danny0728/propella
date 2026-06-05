from fastapi import APIRouter, HTTPException, Depends
from database import db
from auth import get_current_user, require_admin
from models import generate_uuid
from datetime import datetime
from pydantic import BaseModel
from typing import Optional

router = APIRouter(prefix="/api/v2", tags=["properties-v2"])

developers_col = db["developers"]
projects_col = db["projects"]
unit_types_col = db["unit_types"]

# --- Models ---
class DeveloperCreate(BaseModel):
    name: str

class ProjectCreate(BaseModel):
    developer_id: str
    name: str
    location: str = ""
    booking_start: str = ""
    description: str = ""

class UnitTypeCreate(BaseModel):
    project_id: str
    bedroom: str  # studio/1br/2br/3br/4br/5br
    unit_type: str  # apartment/villa
    area_sqft: float = 0
    price_aed: float = 0

# --- Developers ---
@router.get("/developers")
async def get_developers(user=Depends(get_current_user)):
    devs = await developers_col.find({"is_deleted": {"$ne": True}}, {"_id": 0}).to_list(200)
    return {"developers": devs}

@router.post("/developers")
async def create_developer(body: DeveloperCreate, admin=Depends(require_admin)):
    doc = {"id": generate_uuid(), "name": body.name, "is_deleted": False, "created_at": datetime.utcnow().isoformat()}
    await developers_col.insert_one(doc)
    doc.pop("_id", None)
    return doc

@router.delete("/developers/{dev_id}")
async def archive_developer(dev_id: str, admin=Depends(require_admin)):
    await developers_col.update_one({"id": dev_id}, {"$set": {"is_deleted": True}})
    return {"message": "Archived"}

# --- Projects ---
@router.get("/projects")
async def get_projects(developer_id: str = None, user=Depends(get_current_user)):
    query = {"is_deleted": {"$ne": True}}
    if developer_id:
        query["developer_id"] = developer_id
    projects = await projects_col.find(query, {"_id": 0}).to_list(500)
    return {"projects": projects}

@router.post("/projects")
async def create_project(body: ProjectCreate, admin=Depends(require_admin)):
    dev = await developers_col.find_one({"id": body.developer_id})
    if not dev:
        raise HTTPException(status_code=404, detail="Developer not found")
    doc = {
        "id": generate_uuid(), "developer_id": body.developer_id,
        "developer_name": dev["name"], "name": body.name,
        "location": body.location, "booking_start": body.booking_start,
        "description": body.description, "status": "available",
        "is_deleted": False, "created_at": datetime.utcnow().isoformat()
    }
    await projects_col.insert_one(doc)
    doc.pop("_id", None)
    return doc

@router.put("/projects/{project_id}")
async def update_project(project_id: str, body: dict, admin=Depends(require_admin)):
    body.pop("id", None)
    body["updated_at"] = datetime.utcnow().isoformat()
    await projects_col.update_one({"id": project_id}, {"$set": body})
    return {"message": "Updated"}

@router.delete("/projects/{project_id}")
async def archive_project(project_id: str, admin=Depends(require_admin)):
    await projects_col.update_one({"id": project_id}, {"$set": {"is_deleted": True}})
    return {"message": "Archived"}

# --- Unit Types ---
@router.get("/unit-types")
async def get_unit_types(project_id: str = None, user=Depends(get_current_user)):
    query = {"is_deleted": {"$ne": True}}
    if project_id:
        query["project_id"] = project_id
    units = await unit_types_col.find(query, {"_id": 0}).to_list(1000)
    return {"unit_types": units}

@router.post("/unit-types")
async def create_unit_type(body: UnitTypeCreate, admin=Depends(require_admin)):
    project = await projects_col.find_one({"id": body.project_id})
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    doc = {
        "id": generate_uuid(), "project_id": body.project_id,
        "project_name": project["name"], "developer_name": project.get("developer_name",""),
        "developer_id": project.get("developer_id",""),
        "bedroom": body.bedroom, "unit_type": body.unit_type,
        "area_sqft": body.area_sqft, "price_aed": body.price_aed,
        "is_deleted": False, "created_at": datetime.utcnow().isoformat()
    }
    await unit_types_col.insert_one(doc)
    doc.pop("_id", None)
    return doc

@router.delete("/unit-types/{unit_id}")
async def archive_unit_type(unit_id: str, admin=Depends(require_admin)):
    await unit_types_col.update_one({"id": unit_id}, {"$set": {"is_deleted": True}})
    return {"message": "Archived"}

@router.get("/property-tree")
async def get_property_tree(user=Depends(get_current_user)):
    """Full hierarchy for dropdowns."""
    devs = await developers_col.find({"is_deleted": {"$ne": True}}, {"_id": 0}).to_list(200)
    projects = await projects_col.find({"is_deleted": {"$ne": True}}, {"_id": 0}).to_list(500)
    units = await unit_types_col.find({"is_deleted": {"$ne": True}}, {"_id": 0}).to_list(2000)

    for dev in devs:
        dev["projects"] = []
        for p in projects:
            if p["developer_id"] == dev["id"]:
                p["unit_types"] = [u for u in units if u["project_id"] == p["id"]]
                dev["projects"].append(p)

    return {"tree": devs}
