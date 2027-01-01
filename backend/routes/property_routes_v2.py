"""Property inventory: developers -> projects -> unit types, separate for each organization."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from audit import log_audit
from auth import get_current_user, require_permission
from database import developers, projects, unit_types
from models import DeveloperCreate, ProjectCreate, UnitTypeCreate, generate_uuid

router = APIRouter(prefix="/api/v2", tags=["properties"])

# Besides the Properties page, anyone who adds leads or meetings needs to pick a unit
READ_PERMISSIONS = {"view_properties", "manage_properties", "add_lead", "add_meeting"}


def _safe(doc: dict) -> dict:
    doc["id"] = doc.pop("_id")
    return doc


async def _get(collection, org_id: str, doc_id: str, label: str) -> dict:
    doc = await collection.find_one({"_id": doc_id, "org_id": org_id, "is_deleted": False})
    if not doc:
        raise HTTPException(404, f"{label} not found")
    return doc


async def find_unit(org_id: str, unit_id: str) -> Optional[dict]:
    """A unit type with its display label, or None if it or anything above it is archived."""
    try:
        unit = await _get(unit_types, org_id, unit_id, "Unit type")
        project = await _get(projects, org_id, unit["project_id"], "Project")
        developer = await _get(developers, org_id, project["developer_id"], "Developer")
    except HTTPException:
        return None
    unit["label"] = f"{developer['name']} - {project['name']} - {unit['bedroom']} {unit['unit_type']}"
    return unit


async def require_unit(org_id: str, unit_id: str) -> dict:
    unit = await find_unit(org_id, unit_id)
    if not unit:
        raise HTTPException(400, "The selected property is not available")
    return unit


async def _create(collection, user: dict, entity: str, fields: dict) -> dict:
    fields = {k: v.strip() if isinstance(v, str) else v for k, v in fields.items()}
    if "name" in fields and not fields["name"]:
        raise HTTPException(400, "Name is required")
    doc = {
        "_id": generate_uuid(),
        "org_id": user["org_id"],
        **fields,
        "is_deleted": False,
        "created_by": user["_id"],
        "created_at": datetime.utcnow().isoformat(),
    }
    await collection.insert_one(doc)
    await log_audit(user, "create", "property", doc["_id"], new=fields, details=entity)
    return _safe(doc)


async def _archive(collection, user: dict, entity: str, doc_id: str) -> dict:
    doc = await _get(collection, user["org_id"], doc_id, entity)
    await collection.update_one(
        {"_id": doc_id}, {"$set": {"is_deleted": True, "deleted_at": datetime.utcnow().isoformat()}}
    )
    name = doc.get("name") or f"{doc['bedroom']} {doc['unit_type']}"
    await log_audit(user, "archive", "property", doc_id, details=f"{entity}: {name}")
    return {"message": "Archived"}


@router.get("/property-tree")
async def property_tree(current_user: dict = Depends(get_current_user)):
    if not READ_PERMISSIONS & set(current_user.get("permissions", [])):
        raise HTTPException(403, "Permission 'view_properties' required")
    query = {"org_id": current_user["org_id"], "is_deleted": False}
    devs = [_safe(d) for d in await developers.find(query).sort("name", 1).to_list(None)]
    by_dev: dict = {}
    by_project: dict = {}
    for u in await unit_types.find(query).sort("created_at", 1).to_list(None):
        by_project.setdefault(u["project_id"], []).append(_safe(u))
    for p in await projects.find(query).sort("name", 1).to_list(None):
        p = _safe(p)
        p["unit_types"] = by_project.get(p["id"], [])
        by_dev.setdefault(p["developer_id"], []).append(p)
    for d in devs:
        d["projects"] = by_dev.get(d["id"], [])
    return {"tree": devs}


manage = require_permission("manage_properties")


@router.post("/developers")
async def create_developer(body: DeveloperCreate, current_user: dict = Depends(manage)):
    return await _create(developers, current_user, "Developer", body.model_dump())


@router.post("/projects")
async def create_project(body: ProjectCreate, current_user: dict = Depends(manage)):
    await _get(developers, current_user["org_id"], body.developer_id, "Developer")
    return await _create(projects, current_user, "Project", body.model_dump())


@router.post("/unit-types")
async def create_unit_type(body: UnitTypeCreate, current_user: dict = Depends(manage)):
    await _get(projects, current_user["org_id"], body.project_id, "Project")
    return await _create(unit_types, current_user, "Unit type", body.model_dump())


@router.delete("/developers/{doc_id}")
async def archive_developer(doc_id: str, current_user: dict = Depends(manage)):
    return await _archive(developers, current_user, "Developer", doc_id)


@router.delete("/projects/{doc_id}")
async def archive_project(doc_id: str, current_user: dict = Depends(manage)):
    return await _archive(projects, current_user, "Project", doc_id)


@router.delete("/unit-types/{doc_id}")
async def archive_unit_type(doc_id: str, current_user: dict = Depends(manage)):
    return await _archive(unit_types, current_user, "Unit type", doc_id)
