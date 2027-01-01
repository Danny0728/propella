import React, { useState, useEffect, useCallback } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import { can } from '../utils/roles';
import api, { errorMessage } from '../utils/api';
import UnitSelect from '../components/UnitSelect';
import { Plus, Briefcase, Check, Edit2, X } from 'lucide-react';

const STATUS_COLORS = {
  pending: 'bg-yellow-500/10 text-yellow-400',
  closed: 'bg-green-500/10 text-green-400',
  cancelled: 'bg-red-500/10 text-red-400',
};

export default function Deals() {
  const { user } = useAuth();
  const toast = useToast();
  const canManage = can.manageDeals(user);
  const [deals, setDeals] = useState([]);
  const [leads, setLeads] = useState([]);
  const [closed, setClosed] = useState({ count: 0, value: 0, commission: 0 });
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({ lead_id: '', property_id: '', deal_value: '', notes: '' });

  const load = useCallback(async () => {
    try {
      const [dealRes, leadRes] = await Promise.all([
        api.get('/api/deals?limit=500'),
        canManage ? api.get('/api/leads?limit=500&assigned=true') : { data: { leads: [] } }
      ]);
      setDeals(dealRes.data.deals);
      setTotal(dealRes.data.total);
      setLeads(leadRes.data.leads);
      setClosed(dealRes.data.closed);
    } catch (err) { toast.error(errorMessage(err, 'Could not load deals')); }
    finally { setLoading(false); }
  }, [canManage, toast]);

  useEffect(() => { load(); }, [load]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const data = { ...form, deal_value: parseFloat(form.deal_value) || 0 };
    try {
      await api.post('/api/deals', data);
      setShowForm(false); setForm({ lead_id: '', property_id: '', deal_value: '', notes: '' }); load();
    } catch (err) { toast.error(errorMessage(err, 'Could not create the deal')); }
  };

  const change = async (request) => {
    try { await request(); load(); }
    catch (err) { toast.error(errorMessage(err, 'Could not update the deal')); }
  };

  const handleClose = (deal) => {
    if (!window.confirm(`Close this deal at $${deal.deal_value.toLocaleString()}? This cannot be changed later.`)) return;
    change(() => api.put(`/api/deals/${deal.id}`, { status: 'closed' }));
  };

  const handleCancel = (id) => {
    if (!window.confirm('Cancel this deal?')) return;
    change(() => api.put(`/api/deals/${id}`, { status: 'cancelled' }));
  };

  const handleDelete = (id) => {
    if (!window.confirm('Archive this deal? It will no longer count towards pay.')) return;
    change(() => api.delete(`/api/deals/${id}`));
  };

  const handleSetValue = (deal) => {
    const answer = window.prompt('Deal value (USD)', deal.deal_value || '');
    if (answer === null) return;
    const value = Number(answer.replace(/,/g, ''));
    if (!(value > 0)) { toast.error('Enter an amount above 0'); return; }
    change(() => api.put(`/api/deals/${deal.id}`, { deal_value: value }));
  };

  const selectUnit = (unit) => setForm({
    ...form, property_id: unit?.id || '', deal_value: unit?.price_usd ? String(unit.price_usd) : form.deal_value,
  });

  const getCommissionTimer = (deal) => {
    if (!deal.commission_due_date || deal.status === 'cancelled') return null;
    const due = new Date(deal.commission_due_date);
    const now = new Date();
    const daysLeft = Math.ceil((due - now) / 86400000);
    if (daysLeft < 0) return { label: 'Overdue by ' + Math.abs(daysLeft) + 'd', color: 'text-red-400' };
    if (daysLeft < 30) return { label: daysLeft + ' days left', color: 'text-orange-400' };
    if (daysLeft < 90) return { label: Math.ceil(daysLeft/30) + ' months left', color: 'text-yellow-400' };
    return { label: Math.ceil(daysLeft/30) + ' months left', color: 'text-green-400' };
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div><h3 className="text-xl font-bold text-white">Deals ({total})</h3><p className="text-dark-400 text-sm">Track deals and commissions</p></div>
        {canManage && <button onClick={() => setShowForm(true)} className="flex items-center gap-2 px-4 py-2.5 bg-primary-500 hover:bg-primary-600 text-dark-900 font-medium rounded-lg text-sm"><Plus className="w-4 h-4" />New Deal</button>}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="glass rounded-xl p-4"><div className="text-2xl font-bold text-white">${closed.value.toLocaleString()}</div><div className="text-sm text-dark-400">Closed Deal Value</div></div>
        <div className="glass rounded-xl p-4"><div className="text-2xl font-bold text-green-400">${closed.commission.toLocaleString()}</div><div className="text-sm text-dark-400">Total Commission</div></div>
        <div className="glass rounded-xl p-4"><div className="text-2xl font-bold text-white">{closed.count}</div><div className="text-sm text-dark-400">Closed Deals</div></div>
      </div>

      {loading ? <div className="flex justify-center h-32"><div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-500"></div></div> :
      deals.length === 0 ? <div className="glass rounded-xl p-8 text-center"><Briefcase className="w-12 h-12 text-dark-500 mx-auto mb-3" /><p className="text-dark-400">No deals yet</p></div> :
      <div className="space-y-3">
        {deals.map(d => (
          <div key={d.id} className="glass rounded-xl p-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-2 mb-1">
                  <h4 className="text-white font-medium">{d.property_name || 'Property'}</h4>
                  <span className={`px-2 py-0.5 rounded text-xs font-medium ${STATUS_COLORS[d.status] || ''}`}>{d.status}</span>
                </div>
                <div className="flex flex-wrap gap-3 text-xs text-dark-400">
                  <span>Lead: {d.lead_name}</span>
                  <span>Agent: {d.agent_name}</span>
                  <span className="text-white font-medium">${d.deal_value?.toLocaleString()}</span>
                  <span className="text-green-400">Commission: ${d.commission_amount?.toLocaleString()} ({d.commission_percentage}%)</span>
                  <span>{new Date(d.created_at).toLocaleDateString()}</span>
                  {(() => { const t = getCommissionTimer(d); return t ? <span className={`font-medium ${t.color}`}>⏱ Commission due: {t.label}</span> : null; })()}
                </div>
              </div>
              {canManage && (
                <div className="flex gap-2">
                  {d.status === 'pending' && <>
                    <button onClick={() => handleSetValue(d)} className="px-3 py-1.5 bg-blue-500/10 text-blue-400 hover:bg-blue-500/20 rounded text-xs flex items-center gap-1"><Edit2 className="w-3 h-3" />Set Value</button>
                    <button onClick={() => handleClose(d)} className="px-3 py-1.5 bg-green-500/10 text-green-400 hover:bg-green-500/20 rounded text-xs flex items-center gap-1"><Check className="w-3 h-3" />Close Deal</button>
                    <button onClick={() => handleCancel(d.id)} className="px-3 py-1.5 bg-red-500/10 text-red-400 hover:bg-red-500/20 rounded text-xs flex items-center gap-1"><X className="w-3 h-3" />Cancel</button>
                  </>}
                  <button onClick={() => handleDelete(d.id)} className="px-3 py-1.5 bg-dark-700 text-dark-300 hover:bg-dark-600 rounded text-xs flex items-center gap-1"><X className="w-3 h-3" />Archive</button>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>}

      {showForm && (
        <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4">
          <div className="bg-dark-900 border border-dark-700 rounded-2xl w-full max-w-md">
            <div className="flex items-center justify-between p-5 border-b border-dark-700">
              <h3 className="text-lg font-semibold text-white">New Deal</h3>
              <button onClick={() => setShowForm(false)} className="p-1 text-dark-400 hover:text-white"><X className="w-5 h-5" /></button>
            </div>
            <form onSubmit={handleSubmit} className="p-5 space-y-4">
              <div><label className="block text-sm text-dark-300 mb-1">Lead *</label><select value={form.lead_id} onChange={e => setForm({...form, lead_id: e.target.value})} required className="w-full px-3 py-2 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm"><option value="">Select Lead</option>{leads.map(l => <option key={l.id} value={l.id}>{l.name}</option>)}</select></div>
              <div><label className="block text-sm text-dark-300 mb-1">Property *</label><UnitSelect value={form.property_id} onChange={selectUnit} required /></div>
              <div><label className="block text-sm text-dark-300 mb-1">Deal Value (USD) *</label><input type="number" value={form.deal_value} onChange={e => setForm({...form, deal_value: e.target.value})} required className="w-full px-3 py-2 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm" /></div>
              <div><label className="block text-sm text-dark-300 mb-1">Notes</label><textarea value={form.notes} onChange={e => setForm({...form, notes: e.target.value})} className="w-full px-3 py-2 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm resize-none h-16" /></div>
              <div className="flex gap-3"><button type="button" onClick={() => setShowForm(false)} className="flex-1 py-2.5 bg-dark-800 text-dark-300 rounded-lg text-sm">Cancel</button><button type="submit" className="flex-1 py-2.5 bg-primary-500 hover:bg-primary-600 text-dark-900 rounded-lg text-sm font-medium">Create Deal</button></div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
