# PRD: Role & Permission System — Propella CRM

## Overview

Propella uses a two-layer permission model:
1. **Hierarchy Role** — defines where a user sits in the org chart and what data they can see
2. **Permissions array** — the union of their role's default permissions + any extra permissions granted by an admin

The backend is the source of truth. The frontend uses the `permissions` array from the JWT to gate UI elements.

---

## Platform Level

| Role | Who | Access |
|------|-----|--------|
| `superadmin` | Platform owner | Create/deactivate orgs, set seat limits, resend invites, read-only audit of any org |

The superadmin is **not part of any org** (`org_id: null`). They bypass all org-level permission checks.

---

## Org-Level Hierarchy Roles

### Reporting Chain
```
admin
  └── director (many)
        └── sales_lead (many per director)
              └── manager (many per sales_lead)
                    └── executive (many per manager)
```

Each user has a `reports_to` field pointing to their direct parent user.

### Data Visibility Rules

| Role | Can see |
|------|---------|
| `admin` | All data in the org |
| `director` | Their own subtree: sales_leads, managers, executives they manage. **Cannot** see the overall revenue/company dashboard |
| `sales_lead` | Their managers and those managers' executives |
| `manager` | Only their own executives |
| `executive` | Only their own assigned leads, calls, meetings |

Visibility is resolved server-side by walking the `reports_to` chain (max 3 hops).

### Default Permissions by Role

#### `executive`
- `view_own_leads` — see only assigned leads
- `add_lead` — add a single lead manually
- `log_call` — log call activity
- `add_meeting` — create meeting
- `view_own_calls`, `view_own_meetings` — own call/meeting history
- `view_own_payroll` — own payroll only

#### `manager`
All executive permissions, plus:
- `view_team_leads` — leads assigned to their executives
- `assign_leads` — assign leads within their team
- `view_team_calls`, `view_team_meetings`, `view_team_payroll`

#### `sales_lead`
All manager permissions, plus:
- `view_reports` — reports scoped to their subtree

#### `director`
All sales_lead permissions, plus:
- `view_deals`, `view_properties`
- **Does NOT have** `view_revenue_dashboard`

#### `admin`
Full access including:
- `manage_users` — create/edit/deactivate users
- `manage_config` — org settings
- `view_audit_logs`
- `view_revenue_dashboard` — overall revenue/ingress/egress (admin only)
- `manage_deals`, `manage_properties`
- `manage_payroll`, `approve_incentives`
- `bulk_upload_leads`

---

## Functional Roles (department roles)

These are not hierarchy positions — they are **extra permissions** an admin can grant to any user. A user's role/title does not change.

### `hr`
- `view_payroll` — view any user's payroll
- `manage_payroll` — generate payroll records
- `view_attendance` — attendance records
- `view_activity` — activity/hour logs
- `view_location` — location pings
- `manage_incentives` — create incentive requests
- `onboard_users` — can initiate user onboarding flows

**Requires admin approval for**: incentive creation (`approve_incentives` stays with admin)

### `marketing`
- `bulk_upload_leads` — upload leads via CSV
- `view_lead_groups`, `manage_lead_groups` — manage lead groups/batches
- `view_meta_settings`, `manage_meta_settings` — meta ad settings

### `it`
- TBD — reserved for future permissions

---

## Extra Permissions (Additive)

Admin can grant additional permissions to any user via the Admin Panel:
- Endpoint: `PUT /api/users/{user_id}/permissions`
- Body: `{ "permissions": ["bulk_upload_leads", "view_payroll"] }`
- The backend merges role defaults + extra permissions into the final `permissions` array
- Stored on the user document and included in the JWT

**Example**: An executive with `marketing` permissions can upload leads but remains an executive in the org chart.

---

## Permission Reference

| Permission | Description |
|-----------|-------------|
| `view_own_leads` | See own assigned leads |
| `view_team_leads` | See team's leads |
| `add_lead` | Manually create a lead |
| `assign_leads` | Assign leads to executives |
| `bulk_upload_leads` | Upload leads via CSV |
| `log_call` | Log a call on a lead |
| `add_meeting` | Create a meeting |
| `view_own_calls` | Own call logs |
| `view_team_calls` | Team call logs |
| `view_own_meetings` | Own meetings |
| `view_team_meetings` | Team meetings |
| `view_own_payroll` | Own payroll record. Everyone can read their own payslips, even without it |
| `view_team_payroll` | Team payroll |
| `view_payroll` | All payroll (HR) |
| `manage_payroll` | Generate payroll records and view everyone's payslips |
| `view_attendance` | Attendance records |
| `view_activity` | Activity/hours logs |
| `view_location` | Location tracking |
| `manage_incentives` | Create incentive requests |
| `approve_incentives` | Approve/reject incentives |
| `view_reports` | View scoped reports |
| `view_deals` | View deals for leads owned by their team |
| `manage_deals` | Create/update deals |
| `view_properties` | View property inventory. Anyone with `add_lead` or `add_meeting` can also read it, to pick a unit |
| `manage_properties` | Create/update properties |
| `manage_users` | Create/edit/deactivate users |
| `manage_config` | Update org settings |
| `view_audit_logs` | View audit trail |
| `view_revenue_dashboard` | Overall company revenue (admin only) |
| `view_lead_groups` | View lead groups |
| `manage_lead_groups` | Manage lead groups |
| `view_meta_settings` | View meta ad settings |
| `manage_meta_settings` | Edit meta ad settings |
| `onboard_users` | Initiate user onboarding |

---

## Seat Limits

- Set by superadmin per org (`max_users`)
- Enforced as a **hard block** on user creation/reactivation
- Error: `403 Seat limit reached. Contact support to upgrade.`
- Superadmin can increase `max_users` via `PUT /api/superadmin/orgs/{id}`

---

## Open Questions / Future

- `it` role permissions — TBD
- Self-service seat upgrade flow (currently requires superadmin)
- Custom role creation (currently predefined roles only)
