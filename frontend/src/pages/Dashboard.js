import React, { useState, useEffect } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { can } from '../utils/roles';
import api from '../utils/api';
import { FileText, Users, Handshake, DollarSign, TrendingUp, Clock } from 'lucide-react';

function StatCard({ icon: Icon, label, value, sub, color = 'indigo' }) {
  const colors = {
    indigo: 'bg-indigo-500/10 text-indigo-400',
    green:  'bg-green-500/10 text-green-400',
    yellow: 'bg-yellow-500/10 text-yellow-400',
    purple: 'bg-purple-500/10 text-purple-400',
  };
  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-5">
      <div className="flex items-center justify-between mb-3">
        <span className="text-sm text-gray-500">{label}</span>
        <div className={`p-2 rounded-lg ${colors[color]}`}>
          <Icon size={16} />
        </div>
      </div>
      <p className="text-2xl font-bold text-white">{value ?? '—'}</p>
      {sub && <p className="text-xs text-gray-600 mt-1">{sub}</p>}
    </div>
  );
}

const STATUS_COLORS = {
  new: 'bg-blue-500', contacted: 'bg-cyan-500', interested: 'bg-green-500',
  not_interested: 'bg-red-500', callback: 'bg-yellow-500',
  not_picked: 'bg-orange-500', won: 'bg-emerald-500', lost: 'bg-gray-500',
};

export default function Dashboard() {
  const { user } = useAuth();
  const [leads, setLeads] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get('/api/leads?limit=200')
      .then((r) => setLeads(r.data))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const total = leads.length;
  const won   = leads.filter((l) => l.status === 'new' || l.status === 'won').length;
  const active = leads.filter((l) => !['won','lost'].includes(l.status)).length;

  // Group by status for pipeline bar
  const byStatus = leads.reduce((acc, l) => {
    acc[l.status] = (acc[l.status] || 0) + 1;
    return acc;
  }, {});

  const greetingName = user?.full_name?.split(' ')[0] || 'there';
  const hour = new Date().getHours();
  const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';

  return (
    <div className="p-6 space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-white">{greeting}, {greetingName} 👋</h1>
        <p className="text-gray-500 text-sm mt-1 capitalize">
          {user?.role?.replace('_', ' ')} · {user?.org_id ? 'Org Dashboard' : 'Platform'}
        </p>
      </div>

      {loading ? (
        <div className="flex justify-center py-20">
          <div className="w-8 h-8 border-4 border-indigo-500 border-t-transparent rounded-full animate-spin" />
        </div>
      ) : (
        <>
          {/* Stats */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard icon={FileText}   label="Total Leads"   value={total}  color="indigo" />
            <StatCard icon={TrendingUp} label="Active"        value={active} color="green"  />
            <StatCard icon={Handshake}  label="Won"           value={leads.filter(l => l.status === 'won').length} color="yellow" />
            <StatCard icon={Clock}      label="Callbacks"     value={leads.filter(l => l.status === 'callback').length} color="purple" />
          </div>

          {/* Pipeline breakdown */}
          {total > 0 && (
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-5">
              <h2 className="text-sm font-medium text-gray-400 mb-4">Lead Pipeline</h2>
              <div className="flex h-3 rounded-full overflow-hidden gap-0.5">
                {Object.entries(byStatus).map(([status, count]) => (
                  <div
                    key={status}
                    title={`${status}: ${count}`}
                    className={`${STATUS_COLORS[status] || 'bg-gray-600'} rounded-full`}
                    style={{ width: `${(count / total) * 100}%` }}
                  />
                ))}
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-2 mt-4">
                {Object.entries(byStatus).map(([status, count]) => (
                  <div key={status} className="flex items-center gap-1.5 text-xs text-gray-500">
                    <div className={`w-2 h-2 rounded-full ${STATUS_COLORS[status] || 'bg-gray-600'}`} />
                    <span className="capitalize">{status.replace('_', ' ')}</span>
                    <span className="text-gray-600">({count})</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Recent leads */}
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-5">
            <h2 className="text-sm font-medium text-gray-400 mb-4">Recent Leads</h2>
            {leads.length === 0 ? (
              <p className="text-gray-600 text-sm text-center py-6">No leads yet.</p>
            ) : (
              <div className="space-y-2">
                {leads.slice(0, 8).map((lead) => (
                  <div key={lead.id} className="flex items-center justify-between py-2 border-b border-gray-800 last:border-0">
                    <div>
                      <p className="text-sm text-white font-medium">{lead.name || lead.phone || 'Unnamed'}</p>
                      <p className="text-xs text-gray-600">{lead.source || 'No source'} · {lead.occupation || '—'}</p>
                    </div>
                    <span className={`text-xs px-2 py-0.5 rounded-full capitalize font-medium ${
                      lead.status === 'won' ? 'bg-green-900/40 text-green-400' :
                      lead.status === 'lost' ? 'bg-red-900/40 text-red-400' :
                      'bg-gray-800 text-gray-400'
                    }`}>
                      {lead.status?.replace('_', ' ')}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
