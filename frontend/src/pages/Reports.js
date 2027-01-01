import React, { useState, useEffect } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import { can } from '../utils/roles';
import api, { errorMessage } from '../utils/api';
import { FileText, Download, BarChart3 } from 'lucide-react';

export default function Reports() {
  const { user } = useAuth();
  const toast = useToast();
  const canView = can.viewReports(user);

  const [usersList, setUsersList] = useState([]);
  const [selectedUser, setSelectedUser] = useState('');
  const [period, setPeriod] = useState('monthly');
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (canView) {
      api.get('/api/users')
        .then(r => setUsersList(r.data))
        .catch(() => toast.error('Failed to load users'));
    }
  }, [canView, toast]);

  if (!canView) {
    return (
      <div className="glass rounded-xl p-8 text-center">
        <FileText className="w-12 h-12 text-dark-500 mx-auto mb-3" />
        <p className="text-dark-400">You don't have permission to view reports</p>
      </div>
    );
  }

  const loadReport = async () => {
    if (!selectedUser) return;
    setLoading(true);
    setReport(null);
    try {
      const now = new Date();
      const res = await api.get(
        `/api/reports/user/${selectedUser}?period=${period}&month=${now.getMonth() + 1}&year=${now.getFullYear()}`
      );
      setReport(res.data);
    } catch (err) {
      toast.error(errorMessage(err, 'Error loading report'));
    } finally {
      setLoading(false);
    }
  };

  const exportCSV = () => {
    if (!report) return;
    const rows = [
      ['Field', 'Value'],
      ['Name', report.user?.full_name],
      ['Role', report.user?.role],
      ['Period', `${report.period?.start} to ${report.period?.end}`],
      ['Meetings Completed', report.meetings?.completed],
      ['Meetings Total', report.meetings?.total],
      ['Deals Closed', report.deals?.closed],
      ['Commission (USD)', report.commission],
      ['Total Calls', report.calls?.total],
      ['Attendance Days', report.attendance_days],
      ['Active Heartbeats', report.active_minutes],
      ['Salary Total (INR)', report.salary_total],
    ];
    const csv = rows.map(r => r.join(',')).join('\n');
    const a = document.createElement('a');
    a.href = 'data:text/csv;charset=utf-8,' + encodeURIComponent(csv);
    a.download = `report_${report.user?.full_name?.replace(/\s+/g, '_')}_${report.period?.type}.csv`;
    a.click();
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <div className="p-2.5 rounded-xl bg-primary-500/10">
          <BarChart3 className="w-5 h-5 text-primary-400" />
        </div>
        <div>
          <h3 className="text-xl font-bold text-white">Reports</h3>
          <p className="text-dark-400 text-sm">User performance reports</p>
        </div>
      </div>

      <div className="glass rounded-xl p-5">
        <h4 className="text-white font-medium mb-3">Generate Report</h4>
        <div className="flex flex-col sm:flex-row gap-3 mb-4">
          <select
            value={selectedUser}
            onChange={e => { setSelectedUser(e.target.value); setReport(null); }}
            className="flex-1 px-3 py-2 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500"
          >
            <option value="">Select a user…</option>
            {usersList.map(u => (
              <option key={u.id} value={u.id}>{u.full_name} ({u.role})</option>
            ))}
          </select>

          <select
            value={period}
            onChange={e => setPeriod(e.target.value)}
            className="px-3 py-2 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500"
          >
            <option value="monthly">Monthly</option>
            <option value="quarterly">Quarterly</option>
            <option value="half_yearly">Half-Yearly</option>
            <option value="yearly">Yearly</option>
          </select>

          <button
            onClick={loadReport}
            disabled={!selectedUser || loading}
            className="px-6 py-2 bg-primary-500 hover:bg-primary-600 text-dark-900 font-medium rounded-lg text-sm disabled:opacity-50"
          >
            {loading ? 'Loading…' : 'Generate'}
          </button>

          {report && (
            <button
              onClick={exportCSV}
              className="px-4 py-2 bg-green-500/10 text-green-400 hover:bg-green-500/20 rounded-lg text-sm flex items-center gap-1"
            >
              <Download className="w-4 h-4" /> Export CSV
            </button>
          )}
        </div>

        {report && (
          <div className="space-y-4">
            {/* User header */}
            <div className="flex items-center gap-3 p-3 bg-dark-800/50 rounded-lg">
              <div className="w-10 h-10 rounded-full bg-primary-500/20 flex items-center justify-center">
                <span className="text-primary-400 font-bold">
                  {report.user?.full_name?.charAt(0)}
                </span>
              </div>
              <div>
                <p className="text-white font-medium">{report.user?.full_name}</p>
                <p className="text-dark-400 text-xs">
                  {report.user?.role} &bull; {report.period?.type} ({report.period?.start} → {report.period?.end})
                </p>
              </div>
            </div>

            {/* Stats grid */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <ReportStat
                label="Meetings"
                value={`${report.meetings?.completed ?? 0}/${report.meetings?.total ?? 0}`}
              />
              <ReportStat label="Deals Closed" value={report.deals?.closed ?? 0} />
              <ReportStat label="Commission" value={`$${(report.commission ?? 0).toLocaleString()}`} />
              <ReportStat label="Total Calls" value={report.calls?.total ?? 0} />
              <ReportStat label="Attendance" value={`${report.attendance_days ?? 0} days`} />
              <ReportStat label="Active Time" value={`${report.active_minutes ?? 0} min`} />
              <ReportStat label="Salary Total" value={`Rs. ${(report.salary_total ?? 0).toLocaleString()}`} />
            </div>

            {/* Payroll history */}
            {report.payrolls?.length > 0 && (
              <div>
                <h5 className="text-white font-medium mb-2">Payroll History</h5>
                <div className="space-y-2">
                  {report.payrolls.map((p, i) => (
                    <div key={i} className="flex justify-between items-center p-3 bg-dark-800/30 rounded-lg text-sm">
                      <span className="text-white">{p.period}</span>
                      <span className="text-dark-400">{p.meeting_count} meetings</span>
                      <span className="text-green-400 font-medium">Rs. {p.total?.toLocaleString()}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function ReportStat({ label, value }) {
  return (
    <div className="glass rounded-lg p-3 text-center">
      <div className="text-lg font-bold text-white">{value}</div>
      <div className="text-xs text-dark-400">{label}</div>
    </div>
  );
}
