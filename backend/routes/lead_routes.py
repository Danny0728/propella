import io
import csv
import random
from phone_utils import normalize_phone
from fastapi import APIRouter, HTTPException, Depends, Query, UploadFile, File
from models import LeadCreate, LeadUpdate, LeadNoteCreate, LeadAssignRequest, generate_uuid
from auth import get_current_user, require_admin
from database import leads_collection, users_collection, reminders_collection
from audit import log_audit
from datetime import datetime, timedelta

router = APIRouter(prefix="/api/leads", tags=["leads"])

@router.get("")
async def get_leads(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    status: str = None,
    assigned_agent_id: str = None,
    assigned: str = None,
    agent_id: str = None,
    occupation: str = None,
    group_id: str = None,
    batch_id: str = None,
    sort_by: str = None,
    search: str = None,
    include_deleted: bool = False,
    user=Depends(get_current_user)
):
    if include_deleted:
        query = {"is_deleted": True}
    else:
        query = {"is_deleted": {"$ne": True}}
    if status:
        query["status"] = status
    if assigned_agent_id:
        query["assigned_agent_id"] = assigned_agent_id
    if assigned == "true":
        query["assigned_agent_id"] = {"$ne": None}
    elif assigned == "false":
        query["assigned_agent_id"] = None
    if agent_id:
        query["assigned_agent_id"] = agent_id
    if occupation:
        query["occupation"] = {"$regex": occupation, "$options": "i"}
    if group_id:
        query["group_id"] = group_id
    if batch_id:
        query["batch_id"] = batch_id
    if search:
        query["$or"] = [
            {"name": {"$regex": search, "$options": "i"}},
            {"phone": {"$regex": search, "$options": "i"}},
            {"email": {"$regex": search, "$options": "i"}}
        ]

    # Executives only see their leads
    if user.get("role") == "executive":
        query["assigned_agent_id"] = user["id"]

    total = await leads_collection.count_documents(query)
    sort_field = "contact_count" if sort_by == "contact_count" else "created_at"
    sort_dir = -1
    cursor = leads_collection.find(query, {"_id": 0}).sort(sort_field, sort_dir).skip(skip).limit(limit)
    leads = await cursor.to_list(length=limit)

    return {"total": total, "leads": leads}

@router.get("/occupations")
async def get_occupations(user=Depends(get_current_user)):
    """Get unique occupation values from all leads."""
    query = {"is_deleted": {"$ne": True}, "occupation": {"$nin": [None, ""]}}
    if user.get("role") == "executive":
        query["assigned_agent_id"] = user["id"]
    occs = await leads_collection.distinct("occupation", query)
    return {"occupations": sorted([o for o in occs if o])}
    if not lead_name:
        count = await leads_collection.count_documents({})
        lead_name = f"Lead #{count + 1:04d}"

    # Normalize phone
    lead_phone = normalize_phone(lead.phone) if lead.phone else ""

    # Reject if no valid phone
    import re as _re2
    if len(_re2.sub(r"[^\d]", "", lead_phone)) < 7:
        raise HTTPException(status_code=400, detail="A valid phone number is required to add a lead.")

    lead_doc = {
        "id": generate_uuid(),
        "name": lead_name,
        "phone": lead_phone,
        "email": lead.email,
        "source": lead.source,
        "status": lead.status,
        "assigned_agent_id": lead.assigned_agent_id or (user["id"] if user["role"] == "executive" else None),
        "notes": lead.notes,
        "property_interest": lead.property_interest,
        "budget": lead.budget,
        "occupation": lead.occupation,
        "client_notes": [],
        "assignment_history": [],
        "churn_status": None,
        "churn_date": None,
        "is_deleted": False,
        "created_by": user["id"],
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat()
    }

    if lead_doc["assigned_agent_id"]:
        lead_doc["assignment_history"].append({
            "agent_id": lead_doc["assigned_agent_id"],
            "assigned_at": datetime.utcnow().isoformat(),
            "assigned_by": user["id"]
        })
    await leads_collection.insert_one(lead_doc)
    lead_doc.pop("_id", None)
    await log_audit(user["id"], user["name"], "create", "lead", lead_doc["id"],
                    new_value={"name": lead_name, "status": lead.status})
    return lead_doc
@router.post("")
async def create_lead(lead: LeadCreate, user=Depends(get_current_user)):
    """Create a single lead manually."""
    import re as _re2
    lead_name = lead.name.strip() if lead.name and lead.name.strip() else None
    if not lead_name:
        now = datetime.utcnow()
        prefix = now.strftime("%d%b%y").upper()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        count = await leads_collection.count_documents({
            "name": {"$regex": f"^{prefix}"},
            "created_at": {"$gte": day_start}
        })
        lead_name = f"{prefix}{count + 1:04d}"

    lead_phone = normalize_phone(lead.phone) if lead.phone else ""
    if len(_re2.sub(r"[^\d]", "", lead_phone)) < 7:
        raise HTTPException(status_code=400, detail="A valid phone number is required.")

    lead_doc = {
        "id": generate_uuid(),
        "name": lead_name,
        "phone": lead_phone,
        "email": lead.email,
        "source": lead.source,
        "status": lead.status,
        "assigned_agent_id": lead.assigned_agent_id or (user["id"] if user.get("role") == "executive" else None),
        "notes": lead.notes,
        "property_interest": lead.property_interest,
        "budget": lead.budget,
        "occupation": getattr(lead, "occupation", ""),
        "client_notes": [],
        "assignment_history": [],
        "churn_status": None,
        "churn_date": None,
        "is_deleted": False,
        "created_by": user["id"],
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat()
    }
    if lead_doc["assigned_agent_id"]:
        lead_doc["assignment_history"].append({
            "agent_id": lead_doc["assigned_agent_id"],
            "assigned_at": datetime.utcnow().isoformat(),
            "assigned_by": user["id"]
        })
    await leads_collection.insert_one(lead_doc)
    lead_doc.pop("_id", None)
    await log_audit(user["id"], user["name"], "create", "lead", lead_doc["id"],
                    new_value={"name": lead_name, "status": lead.status})
    return lead_doc

@router.get("/{lead_id}")
async def get_lead(lead_id: str, user=Depends(get_current_user)):
    lead = await leads_collection.find_one({"id": lead_id, "is_deleted": {"$ne": True}}, {"_id": 0})
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead

@router.put("/{lead_id}")
async def update_lead(lead_id: str, update: LeadUpdate, user=Depends(get_current_user)):
    lead = await leads_collection.find_one({"id": lead_id, "is_deleted": {"$ne": True}})
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    old_vals = {k: lead.get(k) for k in update.dict().keys() if update.dict()[k] is not None}
    # Allow explicit null for assigned_agent_id (to unassign)
    update_data = {}
    for k, v in update.dict().items():
        if v is not None:
            update_data[k] = v
        elif k == 'assigned_agent_id':  # allow unassigning
            update_data[k] = None
    update_data["updated_at"] = datetime.utcnow().isoformat()

    # Handle re-churn: if status changes to "not_picked"
    if update_data.get("status") == "not_picked" and lead.get("status") != "not_picked":
        update_data["churn_status"] = "holding"
        update_data["churn_date"] = datetime.utcnow().isoformat()

    # Auto-create deal when lead is marked as won
    if update_data.get("status") == "won" and lead.get("status") != "won":
        from database import deals_collection, config_collection, users_collection
        from datetime import timedelta
        config = await config_collection.find_one({"type": "app_config"})
        default_commission = config.get("commission_percentage", 1.0) if config else 1.0
        agent_id = lead.get("assigned_agent_id")
        agent = await users_collection.find_one({"id": agent_id}) if agent_id else None
        commission_pct = agent.get("commission_rate", default_commission) if agent else default_commission
        unit_type_id = lead.get("property_interest_id") or update_data.get("property_interest_id")
        deal_value = 0.0
        property_label = lead.get("property_interest", "")
        from database import db
        unit = None
        if unit_type_id:
            unit = await db["unit_types"].find_one({"id": unit_type_id})
        if not unit and property_label:
            unit = await db["unit_types"].find_one({"$or": [
                {"project_name": {"$regex": property_label.split(" - ")[1] if " - " in property_label else property_label, "$options": "i"}},
            ]})
        if unit:
            deal_value = unit.get("price_aed", 0.0)
            property_label = f"{unit.get('developer_name','')} - {unit.get('project_name','')} - {unit.get('bedroom','')} {unit.get('unit_type','')}"
        commission_amount = round(deal_value * (commission_pct / 100), 2)
        from datetime import timedelta
        due_date = (datetime.utcnow() + timedelta(days=180)).isoformat()
        deal_doc = {
            "id": generate_uuid(),
            "lead_id": lead_id,
            "lead_name": lead.get("name", ""),
            "property_id": unit_type_id or "",
            "property_name": property_label,
            "agent_id": agent_id or "",
            "agent_name": agent.get("name", "") if agent else "",
            "deal_value": deal_value,
            "commission_percentage": commission_pct,
            "commission_amount": commission_amount,
            "status": "pending",
            "commission_due_date": due_date,
            "notes": "Auto-created on lead won",
            "is_deleted": False,
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat()
        }
        await deals_collection.insert_one(deal_doc)
        update_data["auto_deal_id"] = deal_doc["id"]

    # Track assignment changes
    if "assigned_agent_id" in update_data and update_data["assigned_agent_id"] != lead.get("assigned_agent_id"):
        history = lead.get("assignment_history", [])
        history.append({
            "agent_id": update_data["assigned_agent_id"],
            "assigned_at": datetime.utcnow().isoformat(),
            "assigned_by": user["id"]
        })
    await leads_collection.update_one({"id": lead_id}, {"$set": update_data})
    await log_audit(user["id"], user["name"], "update", "lead", lead_id,
                    old_value=old_vals, new_value=update_data)

    updated = await leads_collection.find_one({"id": lead_id}, {"_id": 0})
    return updated

@router.delete("/{lead_id}")
async def delete_lead(lead_id: str, permanent: bool = False, user=Depends(get_current_user)):
    """Soft delete."""
    if permanent:
        await leads_collection.delete_one({"id": lead_id})
        await log_audit(user["id"], user["name"], "permanent_delete", "lead", lead_id)
        return {"message": "Lead permanently deleted"}
    lead = await leads_collection.find_one({"id": lead_id})
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    await leads_collection.update_one({"id": lead_id}, {"$set": {"is_deleted": True, "deleted_at": datetime.utcnow().isoformat()}})
    await log_audit(user["id"], user["name"], "soft_delete", "lead", lead_id)
    return {"message": "Lead archived"}

@router.post("/{lead_id}/restore")
async def restore_lead(lead_id: str, admin=Depends(require_admin)):
    lead = await leads_collection.find_one({"id": lead_id, "is_deleted": True})
    if not lead:
        raise HTTPException(status_code=404, detail="Archived lead not found")
    await leads_collection.update_one({"id": lead_id}, {"$set": {"is_deleted": False}})
    await log_audit(admin["id"], admin["name"], "restore", "lead", lead_id)
    return {"message": "Lead restored"}

@router.post("/{lead_id}/notes")
async def add_note(lead_id: str, note: LeadNoteCreate, user=Depends(get_current_user)):
    lead = await leads_collection.find_one({"id": lead_id, "is_deleted": {"$ne": True}})
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    note_doc = {
        "id": generate_uuid(),
        "content": note.content,
        "meeting_date": note.meeting_date,
        "created_by": user["id"],
        "created_by_name": user["name"],
        "created_at": datetime.utcnow().isoformat()
    }

    await leads_collection.update_one(
        {"id": lead_id},
        {"$push": {"client_notes": note_doc}}
    )

    # Create reminder if specified
    if note.reminder_days and note.reminder_days > 0:
        reminder = {
            "id": generate_uuid(),
            "lead_id": lead_id,
            "agent_id": user["id"],
            "reminder_date": (datetime.utcnow() + timedelta(days=note.reminder_days)).isoformat(),
            "note": note.content,
            "is_done": False,
            "created_at": datetime.utcnow().isoformat()
        }
        await reminders_collection.insert_one(reminder)

    return note_doc

@router.get("/{lead_id}/notes")
async def get_notes(lead_id: str, user=Depends(get_current_user)):
    lead = await leads_collection.find_one({"id": lead_id, "is_deleted": {"$ne": True}}, {"_id": 0})
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return {"notes": lead.get("client_notes", [])}

# --- Lead Assignment ---
@router.post("/assign")
async def assign_leads(req: LeadAssignRequest, admin=Depends(require_admin)):
    """Assign leads to executives in various modes."""
    if req.mode == "selective":
        # Assign specific leads to specific agents
        if not req.lead_ids or not req.agent_ids:
            raise HTTPException(status_code=400, detail="Need lead_ids and agent_ids for selective mode")
        count = 0
        for i, lid in enumerate(req.lead_ids):
            agent_id = req.agent_ids[i % len(req.agent_ids)]
            await _assign_lead(lid, agent_id, admin["id"])
            count += 1
        return {"message": f"{count} leads assigned selectively"}

    elif req.mode == "batch":
        # Assign all provided leads to provided agents equally
        if not req.lead_ids or not req.agent_ids:
            raise HTTPException(status_code=400, detail="Need lead_ids and agent_ids for batch mode")
        count = 0
        for i, lid in enumerate(req.lead_ids):
            agent_id = req.agent_ids[i % len(req.agent_ids)]
            await _assign_lead(lid, agent_id, admin["id"])
            count += 1
        return {"message": f"{count} leads assigned in batch"}

    elif req.mode == "random_selected":
        # Assign X leads randomly across selected agents
        if not req.agent_ids:
            raise HTTPException(status_code=400, detail="Need agent_ids for random_selected mode")
        unassigned = await leads_collection.find(
            {"assigned_agent_id": None, "is_deleted": {"$ne": True}},
            {"id": 1}
        ).to_list(length=1000)
        leads_to_assign = unassigned[:req.count_per_agent * len(req.agent_ids)] if req.count_per_agent else unassigned
        random.shuffle(leads_to_assign)
        count = 0
        for i, lead in enumerate(leads_to_assign):
            agent_id = req.agent_ids[i % len(req.agent_ids)]
            await _assign_lead(lead["id"], agent_id, admin["id"])
            count += 1
        return {"message": f"{count} leads randomly assigned to selected agents"}

    elif req.mode == "fully_random":
        # Assign all unassigned leads randomly to all active executives
        agents = await users_collection.find(
            {"role": "executive", "is_active": True, "is_deleted": {"$ne": True}},
            {"id": 1}
        ).to_list(length=100)
        if not agents:
            raise HTTPException(status_code=400, detail="No active executives found")
        agent_ids = [a["id"] for a in agents]
        unassigned = await leads_collection.find(
            {"assigned_agent_id": None, "is_deleted": {"$ne": True}},
            {"id": 1}
        ).to_list(length=5000)
        random.shuffle(unassigned)
        count = 0
        for i, lead in enumerate(unassigned):
            agent_id = agent_ids[i % len(agent_ids)]
            await _assign_lead(lead["id"], agent_id, admin["id"])
            count += 1
        return {"message": f"{count} leads fully randomly assigned"}

    raise HTTPException(status_code=400, detail="Invalid assignment mode")

async def _assign_lead(lead_id: str, agent_id: str, assigned_by: str):
    await leads_collection.update_one(
        {"id": lead_id},
        {
            "$set": {"assigned_agent_id": agent_id, "updated_at": datetime.utcnow().isoformat()},
            "$push": {"assignment_history": {
                "agent_id": agent_id,
                "assigned_at": datetime.utcnow().isoformat(),
                "assigned_by": assigned_by
            }}
        }
    )

# --- Lead Upload ---
@router.post("/upload")
async def upload_leads(file: UploadFile = File(...), default_country: str = None, group_name: str = None, batch_size: int = 200, user=Depends(require_admin)):
    """Upload leads from CSV or Excel file."""
    filename = (file.filename or '').lower().strip()
    content_type = (file.content_type or '').lower()
    content = await file.read()
    leads_data = []

    # Detect file type
    if filename.endswith('.pdf') or b'%PDF' in content[:10] or 'pdf' in content_type:
        file_type = 'pdf'
    elif filename.endswith(('.xlsx','.xls')) or content[:2] == b'PK' or 'excel' in content_type or 'spreadsheet' in content_type:
        file_type = 'xlsx'
    else:
        file_type = 'csv'

    try:
        if file_type == 'csv':
            text = content.decode('utf-8')
            reader = csv.DictReader(io.StringIO(text))
            for row in reader:
                leads_data.append(_normalize_lead_row(row))

        elif file_type == 'xlsx':
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(content))
            ws = wb.active
            headers = [str(cell.value or '').strip().lower() for cell in ws[1]]
            for row in ws.iter_rows(min_row=2, values_only=True):
                row_dict = {headers[i]: str(v or '') for i, v in enumerate(row) if i < len(headers)}
                leads_data.append(_normalize_lead_row(row_dict))

        elif file_type == 'pdf':
            import pdfplumber, re
            with pdfplumber.open(io.BytesIO(content)) as pdf:
                all_pages = pdf.pages
                all_text_pages = [p.extract_text() or "" for p in all_pages]

                # Step 1: Try standard table extraction (works for most PDFs)
                for page in all_pages:
                    tables = page.extract_tables()
                    for table in tables:
                        if not table or len(table) < 2:
                            continue
                        headers = [str(h or '').strip().lower() for h in table[0]]
                        if any(k in ' '.join(headers) for k in ['name','phone','mobile','email','contact']):
                            for row in table[1:]:
                                row_dict = {headers[i]: str(v or '').strip() for i, v in enumerate(row) if i < len(headers)}
                                leads_data.append(_normalize_lead_row(row_dict))

                # Step 2: If no leads found, try split-section (names first half, phones second half)
                if not leads_data:
                    name_lines = []
                    phone_lines = []
                    in_phone_section = False
                    for page_text in all_text_pages:
                        for line in [l.strip() for l in page_text.split("\n") if l.strip()]:
                            upper = line.upper()
                            if "PHONE NUMBER" in upper and ("EMAIL" in upper or "MOBILE" in upper):
                                in_phone_section = True
                                continue
                            if upper.startswith("UNIT NUMBER") or upper == "PHONE NUMBER":
                                if "PHONE" in upper:
                                    in_phone_section = True
                                continue
                            first = line.split()[0] if line.split() else ""
                            if not in_phone_section and re.match(r"^\d{6,}", first.replace("+","")):
                                in_phone_section = True
                            if in_phone_section:
                                parts = line.split()
                                ph = parts[0] if parts else ""
                                em = next((p for p in parts if "@" in p), "")
                                if ph and len(re.sub(r"[^\d]","",ph)) >= 7:
                                    phone_lines.append({"phone": ph, "email": em})
                            else:
                                parts = line.split(None, 1)
                                if len(parts) == 2 and parts[0].isdigit():
                                    name_lines.append(parts[1].strip().title())
                                elif parts and not re.match(r"^\d+$", parts[0]):
                                    name_lines.append(line.strip().title())
                    for i, name in enumerate(name_lines):
                        if not name or len(name) < 2:
                            continue
                        pd2 = phone_lines[i] if i < len(phone_lines) else {}
                        ph2 = pd2.get("phone","").strip()
                        if not ph2 or len(__import__("re").sub(r"[^\d]","",ph2)) < 7:
                            continue
                        leads_data.append({"name": name, "phone": ph2, "email": pd2.get("email",""), "source": "pdf_upload"})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error parsing file: {str(e)}")

    # Insert leads
    inserted = 0
    for ld in leads_data:
        if not ld.get("name"):
            continue
        raw_phone_input = str(ld.get("phone", "") or "").strip()
        raw_phone = normalize_phone(raw_phone_input, default_country) if raw_phone_input else ""

        # Skip leads with no valid phone number
        import re as _re
        phone_digits = _re.sub(r"[^\d]", "", raw_phone)
        if len(phone_digits) < 7:
            continue

        raw_name = (ld.get("name", "") or "").strip()
        if not raw_name:
            # Generate daily code: DDMMMYY + 4-digit sequence
            from datetime import datetime as _dt
            _now = _dt.utcnow()
            _prefix = _now.strftime("%d%b%y").upper()
            _day_start = _now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            _day_count = await leads_collection.count_documents({
                "name": {"$regex": f"^{_prefix}"},
                "created_at": {"$gte": _day_start}
            })
            raw_name = f"{_prefix}{_day_count + inserted + 1:04d}"

        lead_doc = {
            "id": generate_uuid(),
            "name": raw_name,
            "phone": raw_phone,
            "email": ld.get("email", ""),
            "source": ld.get("source", "upload"),
            "status": "new",
            "assigned_agent_id": None,
            "notes": ld.get("notes", ""),
            "property_interest": ld.get("property_interest", ""),
            "budget": ld.get("budget", ""),
            "client_notes": [],
            "assignment_history": [],
            "churn_status": None,
            "churn_date": None,
            "is_deleted": False,
            "created_by": user["id"],
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat()
        }
        await leads_collection.insert_one(lead_doc)
        inserted += 1

    await log_audit(user["id"], user["name"], "upload", "lead", "bulk",
                    details=f"Uploaded {inserted} leads from {file.filename}")

    # Create group and batches if group_name provided
    group_id = None
    if group_name and inserted > 0:
        from database import db as _db
        groups_col = _db["lead_groups"]
        batches_col = _db["lead_batches"]
        group_id = generate_uuid()
        batch_count = (inserted + batch_size - 1) // batch_size
        group_doc = {
            "id": group_id, "name": group_name, "filename": file.filename,
            "total_leads": inserted, "batch_size": batch_size, "batch_count": batch_count,
            "is_deleted": False, "created_by": user["id"], "created_at": datetime.utcnow().isoformat()
        }
        await groups_col.insert_one(group_doc)
        # Assign batch_ids to leads
        all_leads = await leads_collection.find({"group_id": group_id}, {"id": 1}).to_list(100000)
        # Actually get the leads we just inserted by created_at range
        cutoff = datetime.utcnow().isoformat()
        recent_leads = await leads_collection.find(
            {"created_by": user["id"], "batch_id": {"$exists": False}},
            {"id": 1}
        ).sort("created_at", -1).limit(inserted).to_list(inserted)
        recent_leads.reverse()
        for batch_num in range(batch_count):
            batch_leads = recent_leads[batch_num*batch_size:(batch_num+1)*batch_size]
            batch_id = generate_uuid()
            batch_doc = {
                "id": batch_id, "group_id": group_id, "group_name": group_name,
                "batch_number": batch_num + 1,
                "batch_name": f"Batch {batch_num + 1}",
                "lead_count": len(batch_leads),
                "assigned_agent_id": None, "status": "unassigned",
                "created_at": datetime.utcnow().isoformat()
            }
            await batches_col.insert_one(batch_doc)
            lead_ids = [l["id"] for l in batch_leads]
            await leads_collection.update_many(
                {"id": {"$in": lead_ids}},
                {"$set": {"group_id": group_id, "group_name": group_name, "batch_id": batch_id, "batch_number": batch_num + 1}}
            )

    return {"message": f"{inserted} leads uploaded successfully", "count": inserted, "group_id": group_id}

def _normalize_lead_row(row: dict) -> dict:
    """Auto-detect and normalize column names."""
    result = {}
    for key, val in row.items():
        k = key.strip().lower().replace(' ', '_')
        if k in ('name', 'full_name', 'client_name', 'lead_name', 'customer_name', 'contact_name', 'contact'):
            result['name'] = val.strip()
        elif k in ('phone', 'mobile', 'phone_number', 'contact', 'mobile_number', 'cell'):
            result['phone'] = val.strip()
        elif k in ('email', 'email_address', 'e_mail', 'mail'):
            result['email'] = val.strip()
        elif k in ('source', 'lead_source', 'channel', 'media_type', 'media'):
            result['source'] = val.strip()
        elif k in ('notes', 'note', 'remarks', 'comment', 'comments'):
            result['notes'] = val.strip()
        elif k in ('__skip_property__',):  # Don't auto-import property interest from uploads
            result['property_interest'] = val.strip()
        elif k in ('budget', 'amount', 'value'):
            result['budget'] = val.strip()
        elif k in ('occupation', 'job', 'profession', 'designation', 'work'):
            result['occupation'] = val.strip()
    return result

@router.get("/{lead_id}/timeline")
async def get_lead_timeline(lead_id: str, user=Depends(get_current_user)):
    """Get full timeline of a lead: assignments, calls, notes."""
    from database import call_logs_collection, users_collection
    
    lead = await leads_collection.find_one({"id": lead_id}, {"_id": 0})
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    
    events = []
    
    # Assignment history
    for h in lead.get("assignment_history", []):
        agent = await users_collection.find_one({"id": h["agent_id"]}, {"name": 1})
        events.append({
            "type": "assigned",
            "timestamp": h["assigned_at"],
            "label": f"Assigned to {agent['name'] if agent else 'Unknown'}",
            "by": h.get("assigned_by", "")
        })
    
    # Call logs
    calls = await call_logs_collection.find({"lead_id": lead_id}, {"_id": 0}).to_list(100)
    for c in calls:
        events.append({
            "type": "call",
            "timestamp": c.get("timestamp", ""),
            "label": f"Call {c.get('direction','outbound')} — {c.get('status','')} ({c.get('duration',0)}s)",
            "recording_url": c.get("recording_url")
        })
    
    # Notes
    for n in lead.get("client_notes", []):
        events.append({
            "type": "note",
            "timestamp": n.get("created_at", ""),
            "label": f"Note by {n.get('created_by_name','')}: {n.get('content','')[:80]}",
        })
    
    # Sort by timestamp
    events.sort(key=lambda x: x.get("timestamp",""), reverse=True)
    
    return {
        "lead_id": lead_id,
        "contact_count": lead.get("contact_count", 0),
        "last_contacted": lead.get("last_contacted"),
        "events": events
    }

# --- Re-churn Processing ---
@router.post("/process-rechurn")
async def process_rechurn(admin=Depends(require_admin)):
    """Process re-churn: reassign leads marked 'not_picked' after 15 days."""
    from database import config_collection
    config = await config_collection.find_one({"type": "app_config"})
    rechurn_days = config.get("rechurn_days", 15) if config else 15

    cutoff = (datetime.utcnow() - timedelta(days=rechurn_days)).isoformat()

    churnable = await leads_collection.find({
        "churn_status": "holding",
        "churn_date": {"$lte": cutoff},
        "is_deleted": {"$ne": True}
    }).to_list(length=500)

    if not churnable:
        return {"message": "No leads to re-churn", "count": 0}

    # Get active executives
    agents = await users_collection.find(
        {"role": "executive", "is_active": True, "is_deleted": {"$ne": True}},
        {"id": 1}
    ).to_list(length=100)

    if not agents:
        return {"message": "No active executives for re-churn", "count": 0}

    agent_ids = [a["id"] for a in agents]
    reassigned = 0

    for lead in churnable:
        # Avoid assigning to same executive or last assigned
        previous_agents = [h["agent_id"] for h in lead.get("assignment_history", [])]
        available = [a for a in agent_ids if a not in previous_agents[-1:]]
        if not available:
            available = agent_ids  # fallback

        new_agent = random.choice(available)
        await leads_collection.update_one(
            {"id": lead["id"]},
            {
                "$set": {
                    "assigned_agent_id": new_agent,
                    "status": "new",
                    "churn_status": "rechurned",
                    "churn_date": None,
                    "updated_at": datetime.utcnow().isoformat()
                },
                "$push": {"assignment_history": {
                    "agent_id": new_agent,
                    "assigned_at": datetime.utcnow().isoformat(),
                    "assigned_by": "system_rechurn"
                }}
            }
        )
        reassigned += 1

    await log_audit(admin["id"], admin["name"], "rechurn", "lead", "bulk",
                    details=f"Re-churned {reassigned} leads")

    return {"message": f"{reassigned} leads re-churned", "count": reassigned}
