// Permission-based helpers — check against user.permissions array from JWT
// The backend is the source of truth; this file is for UI gating only.

export const HIERARCHY_ROLES = ['executive', 'manager', 'sales_lead', 'director', 'admin'];
export const FUNCTIONAL_ROLES = ['hr', 'marketing', 'it'];

// Check if user has a specific permission
export const hasPermission = (user, permission) => {
  if (!user) return false;
  if (user.is_superadmin) return true;
  return (user.permissions || []).includes(permission);
};

// Check if user's hierarchy role is at least minRole
const ROLE_LEVEL = { executive: 1, manager: 2, sales_lead: 3, director: 4, admin: 5 };
export const hasRole = (user, minRole) => {
  if (!user) return false;
  if (user.is_superadmin) return true;
  return (ROLE_LEVEL[user.role] || 0) >= (ROLE_LEVEL[minRole] || 0);
};

// Convenience shorthands used in components
export const can = {
  viewRevenueDashboard: (u) => hasPermission(u, 'view_revenue_dashboard'),
  manageUsers:          (u) => hasPermission(u, 'manage_users'),
  manageConfig:         (u) => hasPermission(u, 'manage_config'),
  assignLeads:          (u) => hasPermission(u, 'assign_leads'),
  viewAllLeads:         (u) => hasPermission(u, 'assign_leads'),
  uploadBulk:           (u) => hasPermission(u, 'bulk_upload_leads'),
  bulkUploadLeads:      (u) => hasPermission(u, 'bulk_upload_leads'),
  softDeleteLead:       (u) => hasPermission(u, 'add_lead') || hasPermission(u, 'assign_leads'),
  permDeleteLead:       (u) => hasPermission(u, 'manage_users'),
  viewReports:          (u) => hasPermission(u, 'view_reports'),
  viewPayroll:          (u) => ['view_payroll', 'manage_payroll', 'view_team_payroll', 'view_own_payroll'].some((p) => hasPermission(u, p)),
  managePayroll:        (u) => hasPermission(u, 'manage_payroll'),
  viewAuditLogs:        (u) => hasPermission(u, 'view_audit_logs'),
  viewProperties:       (u) => hasPermission(u, 'view_properties'),
  manageProperties:     (u) => hasPermission(u, 'manage_properties'),
  addMeeting:           (u) => hasPermission(u, 'add_meeting'),
  viewDeals:            (u) => hasPermission(u, 'view_deals') || hasPermission(u, 'manage_deals'),
  manageDeals:          (u) => hasPermission(u, 'manage_deals'),
  viewLocation:         (u) => hasPermission(u, 'view_location'),
  manageIncentives:     (u) => hasPermission(u, 'manage_incentives'),
  approveIncentives:    (u) => hasPermission(u, 'approve_incentives'),
  isSuperadmin:         (u) => u?.is_superadmin === true,
};
