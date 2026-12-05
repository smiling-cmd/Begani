import { useCallback, useEffect, useState } from 'react';
import { BarChart3, Download, RefreshCw } from 'lucide-react';
import api from '../api';
import Sidebar from '../components/Sidebar';
import { getErrorMessage } from '../components/admin/adminHelpers';
import { SkeletonList } from '../components/Skeleton';
import './TherapistReports.css';

const toDate = (date) => {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

const today = new Date();
const firstOfMonth = new Date(today.getFullYear(), today.getMonth(), 1);

const formatCount = (value) => Number(value || 0).toLocaleString();
const formatKes = (value) => `KES ${Number(value || 0).toLocaleString()}`;

export default function AdminReports() {
  const [start, setStart] = useState(toDate(firstOfMonth));
  const [end, setEnd] = useState(toDate(today));
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const response = await api.get('/api/administration/reports/', { params: { start, end } });
      setData(response.data);
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'Could not generate the report.'));
    } finally {
      setLoading(false);
    }
  }, [start, end]);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect
    void load();
  }, [load]);

  const downloadCsv = async () => {
    setNotice('');
    setError('');
    try {
      const response = await api.get('/api/administration/reports/csv/', {
        params: { start, end },
        responseType: 'blob',
      });
      const url = window.URL.createObjectURL(response.data);
      const link = document.createElement('a');
      link.href = url;
      link.download = `begani-admin-report-${start}-to-${end}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      setNotice('CSV report downloaded.');
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'Could not download the CSV report.'));
    }
  };

  const bookingStatuses = data ? Object.entries(data.bookings.by_status) : [];
  const noShowStatuses = data ? Object.entries(data.no_shows.by_status) : [];

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="page-content admin-content-page admin-content-page-wide">
        <header className="page-heading">
          <div className="eyebrow"><BarChart3 size={16} /> Administration</div>
          <h1>Admin reports</h1>
          <p>Generate an anonymised operational summary for a selected period.</p>
        </header>

        <section className="panel admin-content-panel is-wide">
          <div className="ap-toolbar admin-report-toolbar">
            <div className="admin-report-dates">
              <label className="admin-form-field">
                <span>From</span>
                <input type="date" value={start} max={end} onChange={(event) => setStart(event.target.value)} />
              </label>
              <label className="admin-form-field">
                <span>To</span>
                <input type="date" value={end} min={start} onChange={(event) => setEnd(event.target.value)} />
              </label>
            </div>
            <div className="ap-row-actions">
              <button type="button" className="button button-secondary ap-small" onClick={load} disabled={loading}>
                <RefreshCw size={15} /> Refresh
              </button>
              <button type="button" className="button ap-small" onClick={downloadCsv} disabled={loading || !data}>
                <Download size={15} /> Download CSV
              </button>
            </div>
          </div>

          {error && <p className="form-message error" role="alert">{error}</p>}
          {notice && <p className="form-message success" role="status">{notice}</p>}

          {loading ? (
            <SkeletonList label="Generating report" rows={4} />
          ) : data ? (
            <>
              <div className="report-stats">
                <StatCard title="Students joined" value={formatCount(data.users.students)} />
                <StatCard title="Bookings" value={formatCount(data.bookings.total)} />
                <StatCard title="Activity registrations" value={formatCount(data.activities.registrations)} />
                <StatCard title="Payments received" value={formatKes(data.payments.succeeded_kes)} />
                <StatCard title="Refunds paid" value={formatKes(data.refunds.succeeded_kes)} />
                <StatCard title="Therapist payouts" value={formatKes(data.payouts.paid_kes)} />
              </div>

              <div className="admin-report-grid">
                <ReportTable title="Bookings by status" rows={bookingStatuses} />
                <ReportTable title="No-show reports" rows={noShowStatuses} />
                <ReportTable title="Therapists by status" rows={Object.entries(data.therapists_by_status)} />
                <ReportTable title="Activity registrations" rows={[
                  ['Created', data.activities.created],
                  ['Registrations', data.activities.registrations],
                  ['Attendees', data.activities.attendees],
                ]} />
              </div>
            </>
          ) : null}
        </section>
      </main>
    </div>
  );
}

function StatCard({ title, value }) {
  return (
    <div className="panel report-stat">
      <strong>{value}</strong>
      <span>{title}</span>
    </div>
  );
}

function ReportTable({ title, rows }) {
  return (
    <section className="panel admin-report-table" aria-label={title}>
      <h2>{title}</h2>
      {rows.length === 0 ? (
        <p className="report-empty">No records in this period.</p>
      ) : (
        <table>
          <tbody>
            {rows.map(([label, value]) => (
              <tr key={label}>
                <th>{label.replaceAll('_', ' ')}</th>
                <td>{formatCount(value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
