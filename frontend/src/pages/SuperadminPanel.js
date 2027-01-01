import React, { useState, useEffect } from 'react';
import api, { errorMessage } from '../utils/api';
import { useToast } from '../contexts/ToastContext';
import { Plus, RefreshCw, Users, CheckCircle, XCircle } from 'lucide-react';

const PLANS = ['trial', 'basic', 'pro'];

function OrgModal({ onClose, onSaved }) {
  const [form, setForm] = useState({ name: '', billing_email: '', admin_email: '', plan: 'basic', max_users: 20 });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await api.post('/api/superadmin/orgs', { ...form, max_users: Number(form.max_users) });
      onSaved(res.data);
    } catch (err) {
      setError(errorMessage(err, 'Failed to create org'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 px-4">
      <div className="bg-gray-900 rounded-xl w-full max-w-md border border-gray-700 p-6">
        <h2 className="text-white font-semibold text-lg mb-5">Add Organization</h2>
        {error && <p className="text-red-400 text-sm mb-4">{error}</p>}
        <form onSubmit={handleSubmit} className="space-y-4">
          {[
            { label: 'Organization name', key: 'name', type: 'text', placeholder: 'Acme Realty' },
            { label: 'Billing email', key: 'billing_email', type: 'email', placeholder: 'billing@acme.com' },
            { label: 'Admin email (invite sent here)', key: 'admin_email', type: 'email', placeholder: 'admin@acme.com' },
          ].map(({ label, key, type, placeholder }) => (
            <div key={key}>
              <label className="block text-sm text-gray-400 mb-1">{label}</label>
              <input type={type} value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })}
                placeholder={placeholder} required
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-indigo-500"
              />
            </div>
          ))}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm text-gray-400 mb-1">Plan</label>
              <select value={form.plan} onChange={(e) => setForm({ ...form, plan: e.target.value })}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-indigo-500">
                {PLANS.map((p) => <option key={p}>{p}</option>)}
              </select>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Max users</label>
              <input type="number" min={1} value={form.max_users} onChange={(e) => setForm({ ...form, max_users: e.target.value })}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-indigo-500"
              />
            </div>
          </div>
          <div className="flex gap-3 pt-2">
            <button type="button" onClick={onClose}
              className="flex-1 bg-gray-800 hover:bg-gray-700 text-white rounded-lg py-2 text-sm">
              Cancel
            </button>
            <button type="submit" disabled={loading}
              className="flex-1 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white rounded-lg py-2 text-sm font-medium">
              {loading ? 'Creating…' : 'Create & Send Invite'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function SuperadminPanel() {
  const toast = useToast();
  const [orgs, setOrgs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);

  const fetchOrgs = async () => {
    setLoading(true);
    try {
      const res = await api.get('/api/superadmin/orgs');
      setOrgs(res.data);
    } catch (err) {
      toast.error(errorMessage(err, 'Failed to load organizations'));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchOrgs(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const resendInvite = async (orgId) => {
    try {
      await api.post(`/api/superadmin/orgs/${orgId}/resend-invite`);
      toast.success('Invite resent');
    } catch (err) { toast.error(errorMessage(err, 'Could not resend the invite')); }
  };

  const toggleActive = async (org) => {
    try {
      await api.put(`/api/superadmin/orgs/${org.id}`, { is_active: !org.is_active });
      fetchOrgs();
    } catch (err) { toast.error(errorMessage(err, 'Could not update the organization')); }
  };

  return (
    <div className="p-6">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Organizations</h1>
          <p className="text-gray-500 text-sm mt-0.5">Manage all orgs on the platform</p>
        </div>
        <button onClick={() => setShowModal(true)}
          className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg text-sm font-medium">
          <Plus size={16} /> Add Organization
        </button>
      </div>

      {loading ? (
        <div className="flex justify-center py-20">
          <div className="w-8 h-8 border-4 border-indigo-500 border-t-transparent rounded-full animate-spin" />
        </div>
      ) : (
        <div className="grid gap-4">
          {orgs.map((org) => (
            <div key={org.id} className="bg-gray-900 border border-gray-800 rounded-xl p-5">
              <div className="flex items-start justify-between">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-white font-medium">{org.name}</h3>
                    <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                      org.is_active ? 'bg-green-900/40 text-green-400' : 'bg-red-900/40 text-red-400'
                    }`}>{org.is_active ? 'Active' : 'Inactive'}</span>
                    <span className="text-xs px-2 py-0.5 rounded-full bg-indigo-900/40 text-indigo-400 capitalize">{org.plan}</span>
                  </div>
                  <p className="text-gray-500 text-sm mt-1">{org.admin_email}</p>
                </div>
                <div className="flex items-center gap-2">
                  <button onClick={() => resendInvite(org.id)}
                    className="flex items-center gap-1.5 text-xs text-gray-400 hover:text-white bg-gray-800 hover:bg-gray-700 px-3 py-1.5 rounded-lg transition-colors">
                    <RefreshCw size={12} /> Resend Invite
                  </button>
                  <button onClick={() => toggleActive(org)}
                    className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg transition-colors ${
                      org.is_active
                        ? 'text-red-400 hover:text-red-300 bg-red-900/20 hover:bg-red-900/30'
                        : 'text-green-400 hover:text-green-300 bg-green-900/20 hover:bg-green-900/30'
                    }`}>
                    {org.is_active ? <><XCircle size={12} /> Deactivate</> : <><CheckCircle size={12} /> Activate</>}
                  </button>
                </div>
              </div>
              <div className="flex items-center gap-6 mt-4 pt-4 border-t border-gray-800">
                <div className="flex items-center gap-2 text-sm text-gray-400">
                  <Users size={14} />
                  <span>{org.user_count ?? 0} / {org.max_users} users</span>
                </div>
                <div className="text-sm text-gray-600">Billing: {org.billing_email}</div>
              </div>
            </div>
          ))}
          {orgs.length === 0 && (
            <p className="text-gray-600 text-center py-12">No organizations yet. Add one to get started.</p>
          )}
        </div>
      )}

      {showModal && (
        <OrgModal
          onClose={() => setShowModal(false)}
          onSaved={(res) => {
            setShowModal(false);
            toast[res.invite_sent ? 'success' : 'error'](res.message);
            fetchOrgs();
          }}
        />
      )}
    </div>
  );
}
