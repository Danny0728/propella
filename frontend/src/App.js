import React from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { ConfigProvider } from './contexts/ConfigContext';
import { ToastProvider } from './contexts/ToastContext';
import ProtectedRoute from './components/ProtectedRoute';
import Sidebar from './components/Sidebar';

// Pages
import Login from './pages/Login';
import Onboarding from './pages/Onboarding';
import SuperadminPanel from './pages/SuperadminPanel';
import Dashboard from './pages/Dashboard';
import Leads from './pages/Leads';
import Properties from './pages/Properties';
import Meetings from './pages/Meetings';
import Deals from './pages/Deals';
import Payroll from './pages/Payroll';
import Reports from './pages/Reports';
import Settings from './pages/Settings';
import AuditLogs from './pages/AuditLogs';
import AdminPanel from './pages/AdminPanel';
import Profile from './pages/Profile';

function AppShell({ children }) {
  return (
    <div className="min-h-screen bg-gray-950 flex">
      <Sidebar />
      <main className="flex-1 overflow-y-auto p-6">{children}</main>
    </div>
  );
}

function LoginPage() {
  const { user } = useAuth();
  if (user) return <Navigate to={user.is_superadmin ? '/superadmin' : '/'} replace />;
  return <Login />;
}

function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <ConfigProvider>
          <Router>
            <Routes>
              {/* Public */}
              <Route path="/login" element={<LoginPage />} />
              <Route path="/onboarding" element={<Onboarding />} />

              {/* Superadmin only */}
              <Route path="/superadmin" element={
                <ProtectedRoute requireSuperadmin>
                  <AppShell><SuperadminPanel /></AppShell>
                </ProtectedRoute>
              } />

              {/* Org users */}
              <Route path="/" element={<ProtectedRoute><AppShell><Dashboard /></AppShell></ProtectedRoute>} />
              <Route path="/leads" element={<ProtectedRoute><AppShell><Leads /></AppShell></ProtectedRoute>} />
              <Route path="/properties" element={<ProtectedRoute><AppShell><Properties /></AppShell></ProtectedRoute>} />
              <Route path="/meetings" element={<ProtectedRoute><AppShell><Meetings /></AppShell></ProtectedRoute>} />
              <Route path="/deals" element={<ProtectedRoute><AppShell><Deals /></AppShell></ProtectedRoute>} />
              <Route path="/payroll" element={<ProtectedRoute><AppShell><Payroll /></AppShell></ProtectedRoute>} />
              <Route path="/reports" element={<ProtectedRoute><AppShell><Reports /></AppShell></ProtectedRoute>} />
              <Route path="/settings" element={<ProtectedRoute><AppShell><Settings /></AppShell></ProtectedRoute>} />
              <Route path="/audit" element={<ProtectedRoute><AppShell><AuditLogs /></AppShell></ProtectedRoute>} />
              <Route path="/admin" element={<ProtectedRoute><AppShell><AdminPanel /></AppShell></ProtectedRoute>} />
              <Route path="/profile" element={<ProtectedRoute><AppShell><Profile /></AppShell></ProtectedRoute>} />

              {/* Fallback */}
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Router>
        </ConfigProvider>
      </AuthProvider>
    </ToastProvider>
  );
}

export default App;
