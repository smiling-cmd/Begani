import { useCallback, useEffect, useState } from 'react';
import { UserX } from 'lucide-react';
import api from '../api';
import Sidebar from '../components/Sidebar';
import { getErrorMessage } from '../components/admin/adminHelpers';
import { ConfirmDialog, StatusChip } from '../components/admin/AdminUi';
import { SkeletonList } from '../components/Skeleton';

const FILTERS = [['pending', 'Waiting for review'], ['upheld', 'Upheld'], ['dismissed', 'Dismissed'], ['', 'All']];
const REFUND_TEXT = {
  pending: 'Refund queued: send it from the Payments page',
  succeeded: 'Refund sent to the student',
  failed: 'Refund needs attention',
  not_paid: 'Payment pending; no refund to send',
  free: 'Free session',
};

const formatWhen = (iso) => new Date(iso).toLocaleString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Africa/Nairobi' });

export default function AdminNoShows() {
  const [filter, setFilter] = useState('pending');
  const [reports, setReports] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [review, setReview] = useState(null); // { report, decision }
  const [adminNote, setAdminNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [reviewError, setReviewError] = useState('');

  const load = useCallback(async (status) => {
    try {
      const { data } = await api.get('/api/bookings/admin/no-shows/', { params: status ? { status } : {} });
      setReports(Array.isArray(data) ? data : []);
      setError('');
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'Could not load the reports.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect
    void load(filter);
  }, [load, filter]);

  const choose = (value) => {
    setLoading(true);
    setNotice('');
    setFilter(value);
  };

  const openReview = (report, decision) => {
    setAdminNote('');
    setReviewError('');
    setReview({ report, decision });
  };

  const submitReview = async () => {
    setBusy(true);
    setReviewError('');
    try {
      await api.post(`/api/bookings/admin/no-shows/${review.report.id}/review/`, { decision: review.decision, admin_note: adminNote.trim() });
      setNotice(review.decision === 'upheld' ? 'Report upheld.' : 'Report dismissed. The student’s refund is left as it was.');
      setReview(null);
      await load(filter);
    } catch (requestError) {
      setReviewError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="page-content admin-content-page admin-content-page-wide">
        <header className="page-heading">
          <div className="eyebrow"><UserX size={16} /> Session quality</div>
          <h1>Missed sessions</h1>
          <p>Students can report a counsellor who did not show up within 24 hours. Paid sessions receive a refund straight away (you send it from the Payments page); unpaid sessions require no refund. Review what happened here.</p>
        </header>

        <section className="panel admin-content-panel is-wide">
          <div className="ap-toolbar">
            <div className="ap-filters" role="group" aria-label="Filter reports">
              {FILTERS.map(([value, label]) => (
                <button key={label} type="button" className="ap-filter" aria-pressed={filter === value} onClick={() => choose(value)}>{label}</button>
              ))}
            </div>
          </div>
          {error && <p className="form-message error" role="alert">{error}</p>}
          {notice && <p className="form-message success" role="status">{notice}</p>}

          {loading ? <SkeletonList label="Loading reports" rows={3} /> : reports.length === 0 ? (
            <p className="ap-empty">{filter === 'pending' ? 'Nothing waiting. All reports have been reviewed.' : 'No reports here.'}</p>
          ) : (
            <ul className="ap-list">
              {reports.map((report) => (
                <li className="ap-row" key={report.id}>
                  <div className="ap-row-main">
                    <h3>{report.therapist_name} <StatusChip status={report.status} /></h3>
                    <p>Session {formatWhen(report.starts_at)} · reported {formatWhen(report.created_at)} by {report.student_alias}</p>
                    {report.note && <p>“{report.note}”</p>}
                    <div className="ap-meta">
                      <span>{REFUND_TEXT[report.refund_status] || report.refund_status}</span>
                      {report.fee_kes > 0 && <span>KES {report.fee_kes.toLocaleString()}</span>}
                      <span>{report.therapist_no_shows_total} report{report.therapist_no_shows_total === 1 ? '' : 's'} against this counsellor</span>
                    </div>
                    {report.admin_note && <p>Admin note: {report.admin_note}</p>}
                  </div>
                  {report.status === 'pending' && (
                    <div className="ap-row-actions">
                      <button type="button" className="button ap-small" onClick={() => openReview(report, 'upheld')}>Uphold</button>
                      <button type="button" className="button button-secondary ap-small" onClick={() => openReview(report, 'dismissed')}>Dismiss</button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      </main>

      {review && (
        <ConfirmDialog
          title={review.decision === 'upheld' ? 'Uphold this report?' : 'Dismiss this report?'}
          confirmLabel={review.decision === 'upheld' ? 'Uphold' : 'Dismiss'}
          busy={busy}
          error={reviewError}
          onConfirm={submitReview}
          onClose={() => setReview(null)}
        >
          <p>
            {review.decision === 'upheld'
              ? `Confirms that ${review.report.therapist_name} missed the session. The refund stays.`
              : 'Use this if the counsellor did attend. A refund already queued or sent is not taken back, so follow that up separately if needed.'}
          </p>
          <label className="admin-form-field">
            <span>Note (optional, only admins see it)</span>
            <input value={adminNote} onChange={(event) => setAdminNote(event.target.value)} maxLength={500} />
          </label>
        </ConfirmDialog>
      )}
    </div>
  );
}
