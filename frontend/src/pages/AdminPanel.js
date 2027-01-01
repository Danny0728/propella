import React, { useState, useEffect, useCallback } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import { can, HIERARCHY_ROLES, FUNCTIONAL_ROLES } from '../utils/roles';
import api, { errorMessage } from '../utils/api';
import {
  Shield, Plus, X, RefreshCw, UserCheck, UserX,
  Key, Edit2, Users, ChevronDown, ChevronUp, Copy, Check,
} from 'lucide-react';

const ROLE_BADGE = {
  admin:     'bg-red-500/20 text-red-400',
  director:  'bg-purple-500/20 text-purple-400',
  sales_lead:'bg-blue-500/20 text-blue-400',
  manager:   'bg-cyan-500/20 text-cyan-400',
  executive: 'bg-green-500/20 text-green-400',
  hr:        'bg-yellow-500/20 text-yellow-400',
  marketing: 'bg-pink-500/20 text-pink-400',
  it:        'bg-gray-500/20 text-gray-400',
};

const PERMISSION_GROUPS = [
  {
    label: 'Leads',
    keys: ['view_own_leads', 'add_lead', 'view_team_leads', 'assign_leads', 'bulk_upload_leads'],
  },
  {
    label: 'Calls & Meetings',
    keys: ['log_call', 'add_meeting', 'view_own_calls', 'view_own_meetings', 'view_team_calls', 'view_team_meetings'],
  },
  {
    label: 'CRM',
    keys: ['view_deals', 'manage_deals', 'view_properties', 'manage_properties'],
  },
  {
    label: 'Reporting',
    keys: ['view_reports', 'view_revenue_dashboard', 'view_audit_logs'],
  },
  {
    label: 'Payroll & HR',
    keys: ['view_own_payroll', 'view_team_payroll', 'view_payroll', 'manage_payroll',
           'view_attendance', 'view_activity', 'view_location',
           'manage_incentives', 'approve_incentives', 'onboard_users'],
  },
  {
    label: 'Admin',
    keys: ['manage_users', 'manage_config'],
  },
];

const PERM_LABEL = {
  view_own_leads: 'View Own Leads', add_lead: 'Add Lead',
  view_team_leads: 'View Team Leads', assign_leads: 'Assign Leads',
  bulk_upload_leads: 'Bulk Upload Leads', log_call: 'Log Call',
  add_meeting: 'Add Meeting', view_own_calls: 'View Own Calls',
  view_own_meetings: 'View Own Meetings', view_team_calls: 'View Team Calls',
  view_team_meetings: 'View Team Meetings', view_deals: 'View Deals',
  manage_deals: 'Manage Deals', view_properties: 'View Properties',
  manage_properties: 'Manage Properties', view_reports: 'View Reports',
  view_revenue_dashboard: 'Revenue Dashboard', view_audit_logs: 'Audit Logs',
  view_own_payroll: 'View Own Payroll', view_team_payroll: 'View Team Payroll',
  view_payroll: 'View Payroll', manage_payroll: 'Manage Payroll',
  view_attendance: 'View Attendance', view_activity: 'View Activity',
  view_location: 'View Location', manage_incentives: 'Manage Incentives',
  approve_incentives: 'Approve Incentives', onboard_users: 'Onboard Users',
  manage_users: 'Manage Users', manage_config: 'Manage Config',
};

const EMPTY_FORM = {
  email: '', full_name: '', phone: '', role: 'executive',
  reports_to: '', joining_date: '',
};

export default function AdminPanel() {
  const { user } = useAuth();
  const toast = useToast();

  const [usersList, setUsersList] = useState([]);
  const [loading, setLoading] = useState(true);
  const [roleDefaults, setRoleDefaults] = useState({});

  const [showAddModal, setShowAddModal] = useState(false);
  const [editTarget, setEditTarget] = useState(null);      // user object to edit
  const [permTarget, setPermTarget] = useState(null);      // user object for permissions
  const [resetTarget, setResetTarget] = useState(null);    // user object for password reset
  const [createdInfo, setCreatedInfo] = useState(null);    // { user, temp_password }

  const [form, setForm] = useState(EMPTY_FORM);
  const [permChecked, setPermChecked] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [copied, setCopied] = useState(false);

  const loadUsers = useCallback(async () => {
    setLoading(true);
    try {
      const [usersRes, defaultsRes] = await Promise.all([
        api.get('/api/users?include_inactive=true'),
        api.get('/api/users/permissions/defaults'),
      ]);
      setUsersList(usersRes.data);
      setRoleDefaults(defaultsRes.data);
    } catch {
      toast.error('Failed to load users');
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => { loadUsers(); }, [loadUsers]);

  if (!can.manageUsers(user)) {
    return (
      <div className="glass rounded-xl p-8 text-center">
        <Shield className="w-12 h-12 text-dark-500 mx-auto mb-3" />
        <p className="text-dark-400">Admin access required</p>
      </div>
    );
  }

  // ── Add / Edit helpers ──────────────────────────────────────────────────────

  function openAdd() {
    setForm(EMPTY_FORM);
    setShowAddModal(true);
  }

  function openEdit(u) {
    setForm({
      email: u.email,
      full_name: u.full_name,
      phone: u.phone || '',
      role: u.role,
      reports_to: u.reports_to || '',
      joining_date: u.joining_date || '',
    });
    setEditTarget(u);
  }

  async function handleAdd(e) {
    e.preventDefault();
    setSubmitting(true);
    try {
      const payload = { ...form, reports_to: form.reports_to || null };
      const res = await api.post('/api/users', payload);
      setCreatedInfo({ user: res.data, temp_password: res.data.temp_password });
      setShowAddModal(false);
      setForm(EMPTY_FORM);
      loadUsers();
    } catch (err) {
      toast.error(errorMessage(err, 'Failed to create user'));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleEdit(e) {
    e.preventDefault();
    setSubmitting(true);
    try {
      const payload = { ...form, reports_to: form.reports_to || null };
      await api.put(`/api/users/${editTarget.id}`, payload);
      toast.success('User updated');
      setEditTarget(null);
      loadUsers();
    } catch (err) {
      toast.error(errorMessage(err, 'Failed to update user'));
    } finally {
      setSubmitting(false);
    }
  }

  // ── Permissions helpers ─────────────────────────────────────────────────────

  function openPermissions(u) {
    const checked = {};
    (u.permissions || []).forEach(p => { checked[p] = true; });
    setPermChecked(checked);
    setPermTarget(u);
  }

  async function handleSavePermissions() {
    setSubmitting(true);
    try {
      const perms = Object.keys(permChecked).filter(k => permChecked[k]);
      await api.put(`/api/users/${permTarget.id}/permissions`, { permissions: perms });
      toast.success('Permissions updated');
      setPermTarget(null);
      loadUsers();
    } catch (err) {
      toast.error(errorMessage(err, 'Failed to update permissions'));
    } finally {
      setSubmitting(false);
    }
  }

  // ── Status / password helpers ───────────────────────────────────────────────

  async function toggleActive(u) {
    const action = u.is_active ? 'deactivate' : 'activate';
    try {
      await api.post(`/api/users/${u.id}/${action}`);
      toast.success(`User ${action}d`);
      loadUsers();
    } catch (err) {
      toast.error(errorMessage(err, `Failed to ${action} user`));
    }
  }

  async function handleResetPassword() {
    setSubmitting(true);
    try {
      const res = await api.post(`/api/users/${resetTarget.id}/reset-password`);
      setCreatedInfo({ user: resetTarget, temp_password: res.data.temp_password });
      setResetTarget(null);
      toast.success('Password reset');
    } catch (err) {
      toast.error(errorMessage(err, 'Failed to reset password'));
    } finally {
      setSubmitting(false);
    }
  }

  function copyPassword(pw) {
    navigator.clipboard.writeText(pw).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  const activeUsers = usersList.filter(u => u.is_active);
  // Keep the current manager listed even if deactivated, so saving does not hide or lose them
  const otherUsers = usersList.filter(u =>
    u.id !== editTarget?.id && (u.is_active || u.id === editTarget?.reports_to));

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-500" />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-xl font-bold text-white">User Management</h3>
          <p className="text-dark-400 text-sm">{usersList.length} member{usersList.length !== 1 ? 's' : ''} in your organisation</p>
        </div>
        <div className="flex gap-2">
          <button onClick={loadUsers} className="p-2 text-dark-400 hover:text-white rounded-lg hover:bg-dark-800">
            <RefreshCw className="w-5 h-5" />
          </button>
          <button
            onClick={openAdd}
            className="flex items-center gap-2 px-4 py-2 bg-primary-500 hover:bg-primary-600 text-dark-900 font-medium rounded-lg text-sm"
          >
            <Plus className="w-4 h-4" /> Add User
          </button>
        </div>
      </div>

      {/* Users Table */}
      <div className="glass rounded-xl overflow-hidden">
        {usersList.length === 0 ? (
          <div className="p-10 text-center">
            <Users className="w-10 h-10 text-dark-500 mx-auto mb-2" />
            <p className="text-dark-400">No users yet. Add your first team member.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-dark-700">
                  <th className="text-left py-3 px-4 text-dark-400 font-medium">Name</th>
                  <th className="text-left py-3 px-4 text-dark-400 font-medium">Email</th>
                  <th className="text-left py-3 px-4 text-dark-400 font-medium">Role</th>
                  <th className="text-left py-3 px-4 text-dark-400 font-medium">Status</th>
                  <th className="text-left py-3 px-4 text-dark-400 font-medium">Joined</th>
                  <th className="text-right py-3 px-4 text-dark-400 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {usersList.map(u => (
                  <tr key={u.id} className="border-b border-dark-800 hover:bg-dark-800/30">
                    <td className="py-3 px-4">
                      <p className="text-white font-medium">{u.full_name}</p>
                      {u.phone && <p className="text-dark-500 text-xs">{u.phone}</p>}
                    </td>
                    <td className="py-3 px-4 text-dark-300">{u.email}</td>
                    <td className="py-3 px-4">
                      <span className={`px-2 py-0.5 rounded text-xs font-medium ${ROLE_BADGE[u.role] || 'bg-dark-600 text-dark-300'}`}>
                        {u.role}
                      </span>
                    </td>
                    <td className="py-3 px-4">
                      <span className={`px-2 py-0.5 rounded text-xs ${u.is_active ? 'bg-green-500/10 text-green-400' : 'bg-red-500/10 text-red-400'}`}>
                        {u.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-dark-400 text-xs">{u.joining_date || '—'}</td>
                    <td className="py-3 px-4">
                      <div className="flex items-center justify-end gap-1">
                        <ActionBtn icon={<Edit2 className="w-3.5 h-3.5" />} label="Edit" onClick={() => openEdit(u)} />
                        <ActionBtn icon={<Shield className="w-3.5 h-3.5" />} label="Permissions" onClick={() => openPermissions(u)} />
                        <ActionBtn icon={<Key className="w-3.5 h-3.5" />} label="Reset Password" onClick={() => setResetTarget(u)} />
                        {u.role !== 'admin' && (u.is_active
                          ? <ActionBtn icon={<UserX className="w-3.5 h-3.5" />} label="Deactivate" danger onClick={() => toggleActive(u)} />
                          : <ActionBtn icon={<UserCheck className="w-3.5 h-3.5" />} label="Activate" onClick={() => toggleActive(u)} />)}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* ── Add User Modal ───────────────────────────────────────────────────── */}
      {showAddModal && (
        <Modal title="Add User" onClose={() => setShowAddModal(false)}>
          <UserForm
            form={form} setForm={setForm}
            allUsers={activeUsers} onSubmit={handleAdd}
            submitting={submitting} submitLabel="Create User"
            onCancel={() => setShowAddModal(false)}
          />
        </Modal>
      )}

      {/* ── Edit User Modal ──────────────────────────────────────────────────── */}
      {editTarget && (
        <Modal title={`Edit — ${editTarget.full_name}`} onClose={() => setEditTarget(null)}>
          <UserForm
            form={form} setForm={setForm}
            allUsers={otherUsers} onSubmit={handleEdit}
            submitting={submitting} submitLabel="Save Changes"
            onCancel={() => setEditTarget(null)}
            disableEmail
          />
        </Modal>
      )}

      {/* ── Permissions Modal ────────────────────────────────────────────────── */}
      {permTarget && (
        <Modal title={`Permissions — ${permTarget.full_name}`} onClose={() => setPermTarget(null)} wide>
          <PermissionsEditor
            checked={permChecked} setChecked={setPermChecked}
            roleDefaults={roleDefaults[permTarget.role] || []}
            onSave={handleSavePermissions} onCancel={() => setPermTarget(null)}
            submitting={submitting}
          />
        </Modal>
      )}

      {/* ── Reset Password Confirm ───────────────────────────────────────────── */}
      {resetTarget && (
        <Modal title="Reset Password" onClose={() => setResetTarget(null)}>
          <div className="space-y-4">
            <p className="text-dark-300 text-sm">
              Reset password for <span className="text-white font-medium">{resetTarget.full_name}</span>?
              A temporary password will be generated.
            </p>
            <div className="flex gap-3">
              <button onClick={() => setResetTarget(null)}
                className="flex-1 py-2.5 bg-dark-800 text-dark-300 hover:text-white rounded-lg text-sm font-medium">
                Cancel
              </button>
              <button onClick={handleResetPassword} disabled={submitting}
                className="flex-1 py-2.5 bg-yellow-500 hover:bg-yellow-600 text-dark-900 rounded-lg text-sm font-medium disabled:opacity-50">
                {submitting ? 'Resetting…' : 'Reset Password'}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {/* ── Created / Reset Success ──────────────────────────────────────────── */}
      {createdInfo && (
        <Modal title="Temporary Password" onClose={() => { setCreatedInfo(null); setCopied(false); }}>
          <div className="space-y-4">
            <p className="text-dark-300 text-sm">
              Share these credentials with <span className="text-white font-medium">{createdInfo.user.full_name || createdInfo.user.email}</span>.
              They will be asked to choose their own password when they first log in. This one is shown only once.
            </p>
            <div className="bg-dark-800 rounded-lg p-4 space-y-2">
              <div className="flex justify-between text-sm">
                <span className="text-dark-400">Email</span>
                <span className="text-white">{createdInfo.user.email}</span>
              </div>
              <div className="flex justify-between items-center text-sm">
                <span className="text-dark-400">Temp Password</span>
                <div className="flex items-center gap-2">
                  <span className="text-primary-400 font-mono">{createdInfo.temp_password}</span>
                  <button onClick={() => copyPassword(createdInfo.temp_password)}
                    className="p-1 text-dark-400 hover:text-white rounded">
                    {copied ? <Check className="w-4 h-4 text-green-400" /> : <Copy className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            </div>
            <button
              onClick={() => { setCreatedInfo(null); setCopied(false); }}
              className="w-full py-2.5 bg-primary-500 hover:bg-primary-600 text-dark-900 rounded-lg text-sm font-medium"
            >
              Done
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}

// ── Sub-components ─────────────────────────────────────────────────────────────

function ActionBtn({ icon, label, onClick, danger }) {
  return (
    <button
      onClick={onClick}
      title={label}
      className={`p-1.5 rounded-lg transition-colors ${
        danger
          ? 'text-red-400 hover:bg-red-500/10'
          : 'text-dark-400 hover:text-white hover:bg-dark-700'
      }`}
    >
      {icon}
    </button>
  );
}

function Modal({ title, onClose, children, wide }) {
  return (
    <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4">
      <div className={`bg-dark-900 border border-dark-700 rounded-2xl w-full ${wide ? 'max-w-2xl' : 'max-w-md'}`}>
        <div className="flex items-center justify-between p-5 border-b border-dark-700">
          <h3 className="text-lg font-semibold text-white">{title}</h3>
          <button onClick={onClose} className="p-1 text-dark-400 hover:text-white">
            <X className="w-5 h-5" />
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

function UserForm({ form, setForm, allUsers, onSubmit, submitting, submitLabel, onCancel, disableEmail }) {
  const set = (k) => (e) => setForm(f => ({ ...f, [k]: e.target.value }));

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <Field label="Full Name *">
        <input type="text" value={form.full_name} onChange={set('full_name')} required
          placeholder="Jane Smith"
          className="w-full px-4 py-2.5 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500" />
      </Field>
      <Field label="Email *">
        <input type="email" value={form.email} onChange={set('email')} required
          disabled={disableEmail}
          placeholder="jane@company.com"
          className="w-full px-4 py-2.5 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500 disabled:opacity-50 disabled:cursor-not-allowed" />
      </Field>
      <Field label="Phone">
        <input type="tel" value={form.phone} onChange={set('phone')}
          placeholder="+1 555 000 0000"
          className="w-full px-4 py-2.5 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500" />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Role *">
          <select value={form.role} onChange={set('role')} disabled={form.role === 'admin'} className="w-full px-4 py-2.5 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500">
            {form.role === 'admin' && <option value="admin">admin</option>}
            {[...HIERARCHY_ROLES.filter(r => r !== 'admin'), ...FUNCTIONAL_ROLES].map(r => (
              <option key={r} value={r}>{r}</option>
            ))}
          </select>
        </Field>
        <Field label="Joining Date">
          <input type="date" value={form.joining_date} onChange={set('joining_date')}
            className="w-full px-4 py-2.5 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500" />
        </Field>
      </div>
      <Field label="Reports To">
        <select value={form.reports_to} onChange={set('reports_to')} className="w-full px-4 py-2.5 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500">
          <option value="">— None —</option>
          {allUsers.map(u => (
            <option key={u.id} value={u.id}>{u.full_name} ({u.role}{u.is_active ? '' : ', inactive'})</option>
          ))}
        </select>
      </Field>
      <div className="flex gap-3 pt-1">
        <button type="button" onClick={onCancel}
          className="flex-1 py-2.5 bg-dark-800 text-dark-300 hover:text-white rounded-lg text-sm font-medium">
          Cancel
        </button>
        <button type="submit" disabled={submitting}
          className="flex-1 py-2.5 bg-primary-500 hover:bg-primary-600 text-dark-900 rounded-lg text-sm font-medium disabled:opacity-50">
          {submitting ? 'Saving…' : submitLabel}
        </button>
      </div>
    </form>
  );
}

function Field({ label, children }) {
  return (
    <div>
      <label className="block text-sm text-dark-300 mb-1.5">{label}</label>
      {children}
    </div>
  );
}

function PermissionsEditor({ checked, setChecked, roleDefaults, onSave, onCancel, submitting }) {
  const [openGroups, setOpenGroups] = useState(() => PERMISSION_GROUPS.map(g => g.label));

  function toggle(key) {
    setChecked(prev => ({ ...prev, [key]: !prev[key] }));
  }

  function toggleGroup(keys) {
    const allOn = keys.every(k => checked[k]);
    setChecked(prev => {
      const next = { ...prev };
      keys.forEach(k => { next[k] = !allOn; });
      return next;
    });
  }

  function toggleGroupOpen(label) {
    setOpenGroups(prev =>
      prev.includes(label) ? prev.filter(l => l !== label) : [...prev, label]
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-dark-400 text-xs">
        Checked permissions are active. <span className="text-primary-400">Blue</span> = role default.
      </p>
      <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
        {PERMISSION_GROUPS.map(group => {
          const isOpen = openGroups.includes(group.label);
          const groupChecked = group.keys.filter(k => checked[k]).length;
          return (
            <div key={group.label} className="border border-dark-700 rounded-lg overflow-hidden">
              <button
                type="button"
                onClick={() => toggleGroupOpen(group.label)}
                className="w-full flex items-center justify-between px-4 py-2.5 bg-dark-800 hover:bg-dark-700 text-left"
              >
                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    checked={group.keys.every(k => checked[k])}
                    onChange={() => toggleGroup(group.keys)}
                    onClick={e => e.stopPropagation()}
                    className="rounded border-dark-600"
                  />
                  <span className="text-white text-sm font-medium">{group.label}</span>
                  <span className="text-dark-500 text-xs">{groupChecked}/{group.keys.length}</span>
                </div>
                {isOpen ? <ChevronUp className="w-4 h-4 text-dark-400" /> : <ChevronDown className="w-4 h-4 text-dark-400" />}
              </button>
              {isOpen && (
                <div className="grid grid-cols-2 gap-1 p-3 bg-dark-900">
                  {group.keys.map(key => {
                    const isDefault = roleDefaults.includes(key);
                    return (
                      <label key={key} className="flex items-center gap-2 p-1.5 rounded hover:bg-dark-800 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={!!checked[key]}
                          onChange={() => toggle(key)}
                          className="rounded border-dark-600"
                        />
                        <span className={`text-xs ${isDefault ? 'text-primary-400' : 'text-dark-300'}`}>
                          {PERM_LABEL[key] || key}
                        </span>
                      </label>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <div className="flex gap-3 pt-1">
        <button onClick={onCancel}
          className="flex-1 py-2.5 bg-dark-800 text-dark-300 hover:text-white rounded-lg text-sm font-medium">
          Cancel
        </button>
        <button onClick={onSave} disabled={submitting}
          className="flex-1 py-2.5 bg-primary-500 hover:bg-primary-600 text-dark-900 rounded-lg text-sm font-medium disabled:opacity-50">
          {submitting ? 'Saving…' : 'Save Permissions'}
        </button>
      </div>
    </div>
  );
}
