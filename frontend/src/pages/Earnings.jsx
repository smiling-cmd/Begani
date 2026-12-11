import { useState, useEffect, useContext, useCallback } from 'react';
import { Wallet } from 'lucide-react';
import { AuthContext } from '../context/AuthContext';
import PayoutAccountCard from '../components/PayoutAccountCard';
import Sidebar from '../components/Sidebar';
import api from '../api';
import './TherapistReports.css';
import { SkeletonList } from '../components/Skeleton';

const PAYOUT_STATUS_LABELS = {
  paid: 'Paid out',
  pending: 'Pending payout',
  failed: 'Payout failed',
  processing: 'Sending now',
  awaiting_otp: 'Sending now',
};

const money = (value) => `KES ${Number(value ?? 0).toLocaleString()}`;
const formatDay = (value) => new Date(value).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });

export default function Earnings() {
  const { token } = useContext(AuthContext);
  const [earnings, setEarnings] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  const loadEarnings = useCallback(() => {
    if (!token) return Promise.resolve();
    return api.get('/api/payments/earnings/').then(({ data }) => {
      setEarnings(data);
      setError('');
    }).catch(() => {
      setError('Could not load your earnings right now. Check your connection and try again.');
    }).finally(() => {
      setLoading(false);
    });
  }, [token]);

  useEffect(() => {
    // attempt changes when the person taps "Try again"
    void loadEarnings();
  }, [attempt, loadEarnings]);

  useEffect(() => {
    if (!token) return undefined;
    const interval = window.setInterval(() => { void loadEarnings(); }, 30000);
    return () => window.clearInterval(interval);
  }, [loadEarnings, token]);

  const items = earnings?.items ?? [];
  const commissionRate = Number(earnings?.commission_rate_percent ?? 0);
  const showDash = loading ? '—' : undefined;

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="page-content">
        <header className="page-heading">
          <div className="eyebrow"><Wallet size={16} aria-hidden="true" /> Your earnings</div>
          <h1>Earnings</h1>
          <p>Students pay through M-Pesa when you confirm a session. You are paid after the session is marked completed: your share, minus the commission, is sent to your M-Pesa number by the university admin or automatically.</p>
        </header>

        {error && (
          <div className="form-message error" role="alert">
            <p style={{ margin: '0 0 8px' }}>{error}</p>
            <button type="button" className="button button-secondary" onClick={() => { setError(''); setLoading(true); setAttempt((count) => count + 1); }}>Try again</button>
          </div>
        )}
        <PayoutAccountCard />
        {earnings?.estimated && (
          <p className="report-note">
            Some completed sessions do not have a payout record yet. Those figures use the platform commission rate ({commissionRate}%) until the payout is issued.
          </p>
        )}

        <div className="report-stats">
          <SummaryCard
            label={`Paid by students, session coming up (${earnings?.upcoming_paid_count ?? 0})`}
            value={showDash ?? money(earnings?.upcoming_paid_kes)}
          />
          <SummaryCard label="Paid out to you" value={showDash ?? money(earnings?.paid_kes)} />
          <SummaryCard label="Held until sessions are done" value={showDash ?? money(earnings?.pending_kes)} />
          <SummaryCard label={`Commission deducted (${commissionRate}%)`} value={showDash ?? money(earnings?.commission_kes)} />
          <SummaryCard label="Total session value" value={showDash ?? money(earnings?.gross_kes)} />
        </div>

        <section className="panel report-panel" aria-labelledby="payments-title">
          <h2 id="payments-title">Payments and payouts</h2>

          {loading ? (
            <SkeletonList label="Loading your payments" rows={3} />
          ) : items.length === 0 ? (
            <p className="report-empty">No completed sessions yet. Paid sessions appear here once they are marked completed.</p>
          ) : (
            <table className="report-table">
              <thead>
                <tr>
                  <th scope="col">Date</th>
                  <th scope="col">Student</th>
                  <th scope="col">Amount</th>
                  <th scope="col">Commission</th>
                  <th scope="col">You receive</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td data-label="Date">{formatDay(item.starts_at)}</td>
                    <td data-label="Student">{item.student_alias}</td>
                    <td data-label="Amount">{money(item.gross_kes)}</td>
                    <td data-label="Commission">{money(item.commission_kes)}</td>
                    <td data-label="You receive" className="is-net">{money(item.net_kes)}</td>
                    <td data-label="Status">
                      <div className="earnings-payout-status">
                        <span className={`report-pill${['pending', 'processing', 'awaiting_otp'].includes(item.status) ? ' is-pending' : item.status === 'failed' ? ' is-failed' : ''}`}>
                          {PAYOUT_STATUS_LABELS[item.status] ?? item.status}
                        </span>
                        {item.mpesa_reference && <small className="earnings-payout-evidence">M-Pesa receipt: {item.mpesa_reference}</small>}
                        {item.paid_at && <small className="earnings-payout-evidence">Paid {formatDay(item.paid_at)}</small>}
                        {item.failure_reason && <small className="earnings-payout-failure">{item.failure_reason}</small>}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </main>
    </div>
  );
}

const SummaryCard = ({ label, value }) => (
  <div className="panel report-stat">
    <strong>{value}</strong>
    <span>{label}</span>
  </div>
);
