from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
import uuid

def generate_uuid():
    return str(uuid.uuid4())

# ---- Auth Models ----
class LoginRequest(BaseModel):
    username: str
    password: str

class RegisterRequest(BaseModel):
    username: str
    password: Optional[str] = None
    name: str
    email: Optional[str] = ""
    phone: Optional[str] = ""
    role: str = "executive"  # admin, manager, hr, executive

class UserOut(BaseModel):
    id: str
    username: str
    name: str
    email: str = ""
    phone: str = ""
    role: str
    twilio_number: Optional[str] = None
    agent_type: Optional[str] = None
    is_active: bool = True
    joining_date: Optional[str] = None
    created_at: str = ""

class PasswordResetRequest(BaseModel):
    new_password: str

class UserUpdateRequest(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None
    agent_type: Optional[str] = None
    is_active: Optional[bool] = None
    joining_date: Optional[str] = None

# ---- Lead Models ----
class LeadCreate(BaseModel):
    name: str
    phone: str = ""
    email: str = ""
    source: str = ""
    status: str = "new"
    assigned_agent_id: Optional[str] = None
    notes: str = ""
    property_interest: str = ""
    budget: str = ""
    occupation: str = ""
    occupation: str = ""

class LeadUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    source: Optional[str] = None
    status: Optional[str] = None
    assigned_agent_id: Optional[str] = None
    notes: Optional[str] = None
    property_interest: Optional[str] = None
    property_interest_id: Optional[str] = None
    occupation: Optional[str] = None
    occupation: Optional[str] = None
    budget: Optional[str] = None

class LeadNoteCreate(BaseModel):
    content: str
    meeting_date: Optional[str] = None
    reminder_days: Optional[int] = None

class LeadAssignRequest(BaseModel):
    lead_ids: List[str] = []
    agent_ids: List[str] = []
    mode: str = "selective"  # selective, batch, random_selected, fully_random
    count_per_agent: Optional[int] = None

# ---- Call Models ----
class OutboundCallRequest(BaseModel):
    lead_id: Optional[str] = None
    phone_number: str
    agent_id: Optional[str] = None

class ManualCallLog(BaseModel):
    lead_id: Optional[str] = None
    notes: str = ""
    duration_minutes: int = 0

# ---- Activity Models ----
class HeartbeatRequest(BaseModel):
    session_id: str
    is_idle: bool = False

# ---- Admin Models ----
class AgentTypeUpdate(BaseModel):
    role: str

class TwilioNumberAssign(BaseModel):
    twilio_number_id: Optional[str] = None

class TwilioNumberCreate(BaseModel):
    phone_number: str
    friendly_name: str = ""

# ---- Property Models ----
class PropertyCreate(BaseModel):
    name: str
    location: str = ""
    value: float = 0
    status: str = "available"  # available, sold, archived
    description: str = ""
    property_type: str = ""
    bedrooms: Optional[int] = None
    area_sqft: Optional[float] = None

class PropertyUpdate(BaseModel):
    name: Optional[str] = None
    location: Optional[str] = None
    value: Optional[float] = None
    status: Optional[str] = None
    description: Optional[str] = None
    property_type: Optional[str] = None
    bedrooms: Optional[int] = None
    area_sqft: Optional[float] = None

# ---- Meeting Models ----
class MeetingCreate(BaseModel):
    lead_id: str
    property_id: Optional[str] = None
    meeting_date: str
    notes: str = ""
    status: str = "scheduled"  # scheduled, completed, cancelled, no_show

class MeetingUpdate(BaseModel):
    meeting_date: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    property_id: Optional[str] = None

# ---- Deal Models ----
class DealCreate(BaseModel):
    lead_id: str
    property_id: str
    meeting_id: Optional[str] = None
    deal_value: float
    notes: str = ""

class DealUpdate(BaseModel):
    status: Optional[str] = None  # pending, closed, cancelled
    notes: Optional[str] = None

# ---- Config Models ----
class ConfigUpdate(BaseModel):
    app_name: Optional[str] = None
    dashboard_headline: Optional[str] = None
    total_sales_display: Optional[str] = None
    total_properties_display: Optional[str] = None
    monthly_target_meetings: Optional[int] = None
    base_payout_per_meeting: Optional[float] = None
    bonus_payout_above_target: Optional[float] = None
    commission_percentage: Optional[float] = None
    commission_percentage_alt: Optional[float] = None
    rechurn_days: Optional[int] = None
    currency: Optional[str] = None
    aed_to_inr_rate: Optional[float] = None
    show_app_name: Optional[bool] = None
    show_tagline: Optional[bool] = None
    logo_shape: Optional[str] = None

# ---- Payroll Models ----
class PayrollGenerate(BaseModel):
    month: int
    year: int
    agent_id: Optional[str] = None  # None = generate for all
