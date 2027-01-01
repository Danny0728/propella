from pydantic import BaseModel, Field, field_validator
from typing import Optional, List
from datetime import date, datetime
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

# Amounts end up in JSON and in people's pay, so refuse negatives, NaN and infinity
MAX_AMOUNT = 1e12


def amount(default=..., **kw):
    return Field(default, allow_inf_nan=False, **{"ge": 0, "le": MAX_AMOUNT, **kw})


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
    bedroom: str
    unit_type: str
    area_sqft: float = amount(0)
    price_usd: float = amount(0)


# ---------------------------------------------------------------------------
# Meetings
# ---------------------------------------------------------------------------

def _valid_date(value):
    if value is not None:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError("must be a date like 2027-01-31")
    return value


class MeetingCreate(BaseModel):
    lead_id: str
    property_id: Optional[str] = None
    meeting_date: str
    notes: str = ""

    _date = field_validator("meeting_date")(_valid_date)


class MeetingUpdate(BaseModel):
    meeting_date: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None

    _date = field_validator("meeting_date")(_valid_date)


# ---------------------------------------------------------------------------
# Deals
# ---------------------------------------------------------------------------

class DealCreate(BaseModel):
    lead_id: str
    property_id: str
    deal_value: float = amount(gt=0)
    notes: str = ""


class DealUpdate(BaseModel):
    status: Optional[str] = None
    deal_value: Optional[float] = amount(None, gt=0)
    notes: Optional[str] = None


# ---------------------------------------------------------------------------
# Org Config
# ---------------------------------------------------------------------------

class OrgConfigUpdate(BaseModel):
    app_name: Optional[str] = None
    dashboard_headline: Optional[str] = None
    total_sales_display: Optional[str] = None
    total_properties_display: Optional[str] = None
    monthly_target_meetings: Optional[int] = Field(None, ge=0, le=1000)
    base_payout_per_meeting: Optional[float] = amount(None)
    bonus_payout_above_target: Optional[float] = amount(None)
    commission_percentage: Optional[float] = amount(None, le=100)
    commission_percentage_alt: Optional[float] = amount(None, le=100)
    rechurn_days: Optional[int] = Field(None, ge=1, le=3650)
    currency: Optional[str] = None
    usd_to_inr_rate: Optional[float] = amount(None, gt=0)
    show_app_name: Optional[bool] = None
    show_tagline: Optional[bool] = None
    logo_shape: Optional[str] = None


# ---------------------------------------------------------------------------
# HR
# ---------------------------------------------------------------------------

class PayrollGenerate(BaseModel):
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2000, le=2100)
    user_id: Optional[str] = None


class LocationPing(BaseModel):
    lat: float
    lng: float
    accuracy: Optional[float] = None


class IncentiveCreate(BaseModel):
    user_id: str
    amount: float = amount(gt=0)  # USD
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
