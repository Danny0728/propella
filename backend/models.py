from pydantic import BaseModel, field_validator
from typing import Optional, List
from datetime import datetime
import math
import uuid


def generate_uuid() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


# ---------------------------------------------------------------------------
# Organizations (superadmin)
# ---------------------------------------------------------------------------

class OrgCreate(BaseModel):
    name: str
    billing_email: str
    admin_email: str
    plan: str = "basic"
    max_users: int = 20


class OrgUpdate(BaseModel):
    name: Optional[str] = None
    plan: Optional[str] = None
    max_users: Optional[int] = None
    is_active: Optional[bool] = None


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------

class InviteCompleteRequest(BaseModel):
    invitation_id: str
    token: str
    full_name: str
    password: str


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

HIERARCHY_ROLES = ["executive", "manager", "sales_lead", "director", "admin"]
FUNCTIONAL_ROLES = ["hr", "marketing", "it"]
ALL_ROLES = HIERARCHY_ROLES + FUNCTIONAL_ROLES


class UserCreate(BaseModel):
    email: str
    full_name: str
    phone: str = ""
    role: str = "executive"
    reports_to: Optional[str] = None
    joining_date: Optional[str] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None
    reports_to: Optional[str] = None
    joining_date: Optional[str] = None


class UserPermissionsUpdate(BaseModel):
    permissions: List[str]


class UserOut(BaseModel):
    id: str
    org_id: str
    email: str
    full_name: str
    phone: str
    role: str
    permissions: List[str]
    reports_to: Optional[str]
    is_active: bool
    is_onboarded: bool
    profile_picture: Optional[str]
    joining_date: Optional[str]
    created_at: str


# ---------------------------------------------------------------------------
# Leads
# ---------------------------------------------------------------------------

LEAD_STATUSES = [
    "new", "contacted", "interested", "not_interested",
    "callback", "not_picked", "won", "lost",
]


def parse_budget(value):
    """Accept 50000, "50,000" or blank. NaN and infinity are refused: JSON cannot carry them."""
    if isinstance(value, str):
        value = value.replace(",", "").strip()
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("must be a number")
    if not math.isfinite(number):
        raise ValueError("must be a number")
    return number


class LeadFields(BaseModel):
    @field_validator("budget", mode="before", check_fields=False)
    @classmethod
    def _budget(cls, v):
        return parse_budget(v)

    @field_validator("assigned_to", "property_interest_id", mode="before", check_fields=False)
    @classmethod
    def _blank_to_none(cls, v):
        return v or None

    @field_validator("status", check_fields=False)
    @classmethod
    def _status(cls, v):
        if v is not None and v not in LEAD_STATUSES:
            raise ValueError(f"status must be one of: {', '.join(LEAD_STATUSES)}")
        return v


class ActivityLogEntry(BaseModel):
    notes: str
    meeting_date: Optional[str] = None


class LeadCreate(LeadFields):
    name: str = ""
    phone: str = ""
    email: str = ""
    source: str = ""
    status: str = "new"
    assigned_to: Optional[str] = None
    property_interest: str = ""
    property_interest_id: Optional[str] = None
    budget: Optional[float] = None
    occupation: str = ""
    description: str = ""


class LeadUpdate(LeadFields):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    source: Optional[str] = None
    status: Optional[str] = None
    assigned_to: Optional[str] = None
    property_interest: Optional[str] = None
    property_interest_id: Optional[str] = None
    budget: Optional[float] = None
    occupation: Optional[str] = None
    description: Optional[str] = None


class LeadAssignRequest(BaseModel):
    lead_ids: List[str] = []
    user_ids: List[str] = []
    mode: str = "selective"


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------

class PropertyCreate(BaseModel):
    name: str
    location: str = ""
    value: float = 0
    status: str = "available"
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


# ---------------------------------------------------------------------------
# Meetings
# ---------------------------------------------------------------------------

class MeetingCreate(BaseModel):
    lead_id: str
    property_id: Optional[str] = None
    meeting_date: str
    notes: str = ""
    status: str = "scheduled"


class MeetingUpdate(BaseModel):
    meeting_date: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    property_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Deals
# ---------------------------------------------------------------------------

class DealCreate(BaseModel):
    lead_id: str
    property_id: str
    meeting_id: Optional[str] = None
    deal_value: float
    notes: str = ""


class DealUpdate(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None


# ---------------------------------------------------------------------------
# Org Config
# ---------------------------------------------------------------------------

class OrgConfigUpdate(BaseModel):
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
    usd_to_inr_rate: Optional[float] = None
    show_app_name: Optional[bool] = None
    show_tagline: Optional[bool] = None
    logo_shape: Optional[str] = None


# ---------------------------------------------------------------------------
# HR
# ---------------------------------------------------------------------------

class PayrollGenerate(BaseModel):
    month: int
    year: int
    user_id: Optional[str] = None


class LocationPing(BaseModel):
    lat: float
    lng: float
    accuracy: Optional[float] = None


class IncentiveCreate(BaseModel):
    user_id: str
    amount: float
    reason: str


class IncentiveApprove(BaseModel):
    status: str  # approved | rejected


# ---------------------------------------------------------------------------
# Calls
# ---------------------------------------------------------------------------

class ManualCallLog(BaseModel):
    lead_id: Optional[str] = None
    notes: str = ""
    duration_minutes: int = 0


# ---------------------------------------------------------------------------
# Activity
# ---------------------------------------------------------------------------

class HeartbeatRequest(BaseModel):
    is_idle: bool = False
