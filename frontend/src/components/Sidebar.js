import React from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { useConfig } from '../contexts/ConfigContext';
import { can } from '../utils/roles';
import {
  LayoutDashboard, Users, FileText, Building2, Handshake,
  DollarSign, BarChart2, Settings, LogOut, UserCog, Globe,
  MapPin, Award, Shield,
} from 'lucide-react';

const navClass = ({ isActive }) =>
  `flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-colors ${
    isActive
      ? 'bg-indigo-600 text-white'
      : 'text-gray-400 hover:bg-gray-800 hover:text-white'
  }`;

const Section = ({ label, children }) => (
  <>
    <p className="px-3 pt-4 pb-1 text-xs text-gray-600 uppercase tracking-wider">{label}</p>
    {children}
  </>
);

const LOGO_SHAPE_CLASS = {
  rectangle: 'w-10 h-7 rounded-lg',
  square: 'w-9 h-9 rounded-lg',
  circle: 'w-9 h-9 rounded-full',
};

export default function Sidebar() {
  const { user, logout } = useAuth();
  const { config } = useConfig();
  const navigate = useNavigate();

  const handleLogout = () => { logout(); navigate('/login'); };

  return (
    <aside className="w-60 min-h-screen bg-gray-900 flex flex-col border-r border-gray-800">
      <div className="px-4 py-5 border-b border-gray-800 flex items-center gap-2">
        {config?.logo_data && (
          <img
            src={config.logo_data}
            alt="Logo"
            className={`${LOGO_SHAPE_CLASS[config?.logo_shape] || LOGO_SHAPE_CLASS.square} object-cover border border-gray-700 flex-shrink-0`}
          />
        )}
        {config?.show_app_name !== false && (
          <span className="text-xl font-bold text-white truncate">{config?.app_name || 'Propella'}</span>
        )}
        {config?.show_tagline !== false && (
          <span className="ml-1 text-xs text-indigo-400 font-medium uppercase tracking-wider">CRM</span>
        )}
      </div>

      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {can.isSuperadmin(user) && (
          <Section label="Platform">
            <NavLink to="/superadmin" className={navClass}><Globe size={16} /> Organizations</NavLink>
          </Section>
        )}

        <Section label="Main">
          <NavLink to="/" end className={navClass}><LayoutDashboard size={16} /> Dashboard</NavLink>
          <NavLink to="/leads" className={navClass}><FileText size={16} /> Leads</NavLink>
        </Section>

        {(can.viewProperties(user) || can.manageDeals(user) || can.assignLeads(user)) && (
          <Section label="Sales">
            {can.viewProperties(user) && (
              <NavLink to="/properties" className={navClass}><Building2 size={16} /> Properties</NavLink>
            )}
            {can.manageDeals(user) && (
              <NavLink to="/deals" className={navClass}><Handshake size={16} /> Deals</NavLink>
            )}
            {can.assignLeads(user) && (
              <NavLink to="/team" className={navClass}><Users size={16} /> Team</NavLink>
            )}
          </Section>
        )}

        {(can.managePayroll(user) || can.viewLocation(user) || can.manageIncentives(user)) && (
          <Section label="HR">
            {can.managePayroll(user) && (
              <NavLink to="/payroll" className={navClass}><DollarSign size={16} /> Payroll</NavLink>
            )}
            {can.viewLocation(user) && (
              <NavLink to="/location" className={navClass}><MapPin size={16} /> Location</NavLink>
            )}
            {can.manageIncentives(user) && (
              <NavLink to="/incentives" className={navClass}><Award size={16} /> Incentives</NavLink>
            )}
          </Section>
        )}

        {can.viewReports(user) && (
          <Section label="Analytics">
            <NavLink to="/reports" className={navClass}><BarChart2 size={16} /> Reports</NavLink>
          </Section>
        )}

        {can.manageUsers(user) && (
          <Section label="Admin">
            <NavLink to="/admin" className={navClass}><UserCog size={16} /> User Management</NavLink>
            {can.manageConfig(user) && (
              <NavLink to="/settings" className={navClass}><Settings size={16} /> Settings</NavLink>
            )}
            {can.viewAuditLogs(user) && (
              <NavLink to="/audit" className={navClass}><Shield size={16} /> Audit Logs</NavLink>
            )}
          </Section>
        )}
      </nav>

      <div className="px-4 py-4 border-t border-gray-800">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-full bg-indigo-600 flex items-center justify-center text-white text-sm font-semibold">
            {user?.full_name?.[0]?.toUpperCase() || '?'}
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-sm text-white truncate">{user?.full_name}</p>
            <p className="text-xs text-gray-500 capitalize">{user?.role?.replace('_', ' ')}</p>
          </div>
          <button onClick={handleLogout} className="text-gray-500 hover:text-red-400 transition-colors">
            <LogOut size={16} />
          </button>
        </div>
      </div>
    </aside>
  );
}
