import { useCallback, useEffect, useMemo, useState } from 'react';
import { Search, Wallet, X } from 'lucide-react';
import api from '../api';
import Sidebar from '../components/Sidebar';
import { getErrorMessage } from '../components/admin/adminHelpers';
import { ConfirmDialog, StatusChip } from '../components/admin/AdminUi';
import { SkeletonList } from '../components/Skeleton';

const TABS = [['received', 'Payments received'], ['refunds', 'Refunds to send'], ['payouts', 'Counsellor payouts']];
const FILTERS = {
  received: [['all', 'All payments'], ['session', 'Therapist bookings'], ['activity', 'Activity payments']],
  refunds: [['pending', 'To send'], ['succeeded', 'Sent'], ['all', 'All']],
  payouts: [['pending', 'To pay'], ['paid', 'Paid'], ['all', 'All']],
};

const money = (n) => `KES ${Number(n || 0).toLocaleString()}`;
const formatWhen = (iso) => (iso ? new Date(iso).toLocaleString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Africa/Nairobi' }) : '');

export default function AdminPayments() {
  const [tab, setTab] = useState('received');
  const [filter, setFilter] = useState('all');
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [action, setAction] = useState(null);
  const [reference, setReference] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');
  const [retryingPayoutId, setRetryingPayoutId] = useState('');
  const [payoutHealth, setPayoutHealth] = useState(null);
  const [payoutConfirmed, setPayoutConfirmed] = useState(false);
  const [search, setSearch] = useState('');

  const loadPayoutHealth = useCallback(async () => {
    try {
      const { data } = await api.get('/api/payments/admin/payouts/configuration/');
      setPayoutHealth(data);
    } catch {
      setPayoutHealth(null);
    }
  }, []);

  const load = useCallback(async (which, status) => {
    try {
      const params = which === 'received' ? { kind: status } : { status };
      const { data } = await api.get(`/api/payments/admin/${which}/`, { params });
      setRows(Array.isArray(data) ? data : []);
      setError('');
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'Could not load this list.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect
    void load(tab, filter);
  }, [load, tab, filter]);

  useEffect(() => {
    if (tab !== 'payouts') return undefined;
    void loadPayoutHealth();
    return undefined;
  }, [loadPayoutHealth, tab]);

  useEffect(() => {
    if (tab !== 'received' && tab !== 'payouts') return undefined;
    const interval = window.setInterval(() => { void load(tab, filter); }, 30000);
    return () => window.clearInterval(interval);
  }, [filter, load, tab]);

  const switchTab = (value) => {
    setLoading(true);
    setNotice('');
    setRows([]);
    setSearch('');
    setFilter(value === 'received' ? 'all' : 'pending');
    setTab(value);
  };

  const chooseFilter = (value) => {
    setLoading(true);
    setNotice('');
    setFilter(value);
  };

  const open = (row) => {
    setReference('');
    setNote('');
    setActionError('');
    setPayoutConfirmed(false);
    setAction(row);
  };

  const submit = async () => {
    if (!isRefunds && !payoutConfirmed) {
      setActionError('Confirm the amount and recipient before recording this manual payout.');
      return;
    }
    setBusy(true);
    setActionError('');
    try {
      const url = tab === 'refunds'
        ? `/api/payments/admin/refunds/${action.id}/complete/`
        : `/api/payments/admin/payouts/${action.id}/mark-paid/`;
      await api.post(url, { mpesa_reference: reference.trim(), note: note.trim() });
      setNotice(tab === 'refunds' ? 'Refund recorded. The student has been told.' : 'Payout recorded. The counsellor has been told.');
      setAction(null);
      await load(tab, filter);
    } catch (requestError) {
      setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  };

  const retryPayout = async (row) => {
    setRetryingPayoutId(row.id);
    setError('');
    setNotice('');
    try {
      const { data } = await api.post(`/api/payments/admin/payouts/${row.id}/retry/`);
      setNotice(data.failure_reason || (data.status === 'processing' ? 'Automatic payout started. Waiting for Safaricom confirmation.' : 'Payout retry submitted.'));
      await load(tab, filter);
      await loadPayoutHealth();
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'Could not retry this payout.'));
    } finally {
      setRetryingPayoutId('');
    }
  };

  const isRefunds = tab === 'refunds';
  const isReceived = tab === 'received';
  const visibleRows = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    if (!term) return rows;
    return rows.filter((row) => {
      const values = isReceived
        ? [row.student_alias, row.subject, row.receipt]
        : isRefunds
          ? [row.student_alias, row.subject, row.phone, row.phone_masked, row.mpesa_reference]
          : [row.therapist_name, row.student_alias, row.account_name, row.phone, row.mpesa_reference, row.transfer_reference];
      return values.filter(Boolean).some((value) => String(value).toLocaleLowerCase().includes(term));
    });
  }, [isReceived, isRefunds, rows, search]);

  return (
    <div className="app-shell">
      <Sidebar />
      <main id="main-content" className="page-content admin-content-page admin-content-page-wide">
        <header className="page-heading">
          <div className="eyebrow"><Wallet size={16} /> Money</div>
          <h1>Payments</h1>
          <p>Verified payments appear here automatically. Therapist payouts start after a completed session and are confirmed by Safaricom.</p>
        </header>

        <section className="panel admin-content-panel is-wide">
          <div className="ap-toolbar">
            <div className="ap-filters" role="group" aria-label="Choose a list">
              {TABS.map(([value, label]) => (
                <button key={value} type="button" className="ap-filter" aria-pressed={tab === value} onClick={() => switchTab(value)}>{label}</button>
              ))}
            </div>
            <div className="ap-filters" role="group" aria-label={isReceived ? 'Filter payments' : 'Filter'}>
              {FILTERS[tab].map(([value, label]) => (
                <button key={value} type="button" className="ap-filter" aria-pressed={filter === value} onClick={() => chooseFilter(value)}>{label}</button>
              ))}
            </div>
          </div>
          <label className="ap-search">
            <Search size={16} aria-hidden="true" />
            <span className="sr-only">Search this list</span>
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder={isReceived ? 'Search student, session or receipt' : isRefunds ? 'Search student, phone or receipt' : 'Search counsellor, student or Safaricom ID'} />
            {search && <button type="button" className="ap-search-clear" aria-label="Clear search" onClick={() => setSearch('')}><X size={15} /></button>}
          </label>
          {error && <p className="form-message error" role="alert">{error}</p>}
          {notice && <p className="form-message success" role="status">{notice}</p>}
          {tab === 'payouts' && payoutHealth && (
            <section className={`ap-payout-health${payoutHealth.ready ? '' : ' is-attention'}`} aria-live="polite">
              <h2>{payoutHealth.ready ? 'Automatic payouts are ready' : 'Automatic payouts need setup'}</h2>
              <div className="ap-health-summary">
                <span>{payoutHealth.summary.awaiting_count} awaiting · {money(payoutHealth.summary.awaiting_kes)}</span>
                <span>{payoutHealth.summary.attention_count} need attention</span>
                <span>{money(payoutHealth.summary.paid_this_month_kes)} paid this month</span>
              </div>
              {!payoutHealth.ready && <p>Complete the missing checks in the deployment environment, then the scheduler will safely retry payouts blocked by configuration.</p>}
              <div className="ap-health-checks" aria-label="Automatic payout setup checks">
                {Object.entries(payoutHealth.checks).map(([label, ready]) => (
                  <span key={label} className={`ap-health-check ${ready ? 'is-ready' : 'is-missing'}`}>{ready ? '✓' : '×'} {label}</span>
                ))}
              </div>
            </section>
          )}

          {loading ? <SkeletonList label="Loading" rows={3} /> : visibleRows.length === 0 ? (
            <p className="ap-empty">{search ? 'No payments match that search.' : isReceived ? 'No confirmed payments yet.' : filter === 'pending' ? 'Nothing to do here.' : 'Nothing found.'}</p>
          ) : (
            <ul className="ap-list">
              {visibleRows.map((row) => (isReceived ? (
                <li className="ap-row" key={row.id}>
                  <div className="ap-row-main">
                    <h3>{row.student_alias} · {row.kind === 'session' ? 'Session payment' : 'Activity payment'} <StatusChip status="paid" /></h3>
                    <p>{row.subject}</p>
                    <div className="ap-meta">
                      <span>Fee {money(row.fee_kes)}</span>
                      <span>Confirmed {formatWhen(row.paid_at)}</span>
                      {row.receipt && <span>Receipt {row.receipt}</span>}
                    </div>
                  </div>
                </li>
              ) : isRefunds ? (
                <li className="ap-row" key={row.id}>
                  <div className="ap-row-main">
                    <h3>{money(row.amount)} to {row.student_alias} <StatusChip status={row.status} /></h3>
                    <p>{row.subject}</p>
                    <p>Reason: {row.reason}</p>
                    <div className="ap-meta">
                      <span>Send to {row.phone || row.phone_masked}</span>
                      {row.paid_receipt && <span>Paid with {row.paid_receipt}</span>}
                      <span>Requested {formatWhen(row.requested_at)}</span>
                      {row.mpesa_reference && <span>Refund code {row.mpesa_reference}</span>}
                    </div>
                    {row.admin_note && <p>Note: {row.admin_note}</p>}
                  </div>
                  {row.status === 'pending' && (
                    <div className="ap-row-actions">
                      <button type="button" className="button ap-small" onClick={() => open(row)}>Mark as sent</button>
                    </div>
                  )}
                </li>
              ) : (
                <li className="ap-row" key={row.id}>
                  <div className="ap-row-main">
                    <h3>{money(row.net_kes)} to {row.therapist_name} <StatusChip status={row.status} /></h3>
                    <p>Session {formatWhen(row.session_at)} with {row.student_alias}</p>
                    <div className="ap-meta">
                      <span>Fee {money(row.gross_kes)}</span>
                      <span>Commission {money(row.commission_kes)}</span>
                      {row.has_account ? <span>{row.account_name} · {row.phone}</span> : <span>No M-Pesa number saved yet</span>}
                      {row.mpesa_reference && <span>Code {row.mpesa_reference}</span>}
                      {row.transfer_reference && <span>Safaricom ID {row.transfer_reference}</span>}
                      {row.last_attempt_at && <span>Last attempt {formatWhen(row.last_attempt_at)}</span>}
                    </div>
                    {row.failure_reason && <p className="form-message error" role="status">{row.failure_reason}</p>}
                  </div>
                  {row.status !== 'paid' && (
                    <div className="ap-row-actions">
                      {['pending', 'failed'].includes(row.status) && (
                        <button
                          type="button"
                          className="button button-secondary ap-small"
                          disabled={!row.has_account || retryingPayoutId === row.id}
                          onClick={() => retryPayout(row)}
                        >
                          {retryingPayoutId === row.id ? 'Starting…' : 'Retry automatic payout'}
                        </button>
                      )}
                      {row.can_reconcile && <button type="button" className="button ap-small" onClick={() => open(row)}>Reconcile payout</button>}
                      {!['processing', 'awaiting_otp'].includes(row.status) && (
                        <button type="button" className="button ap-small" onClick={() => open(row)}>Record manual payout</button>
                      )}
                    </div>
                  )}
                </li>
              )))}
            </ul>
          )}
        </section>
      </main>

      {action && (
        <ConfirmDialog
          title={isRefunds ? 'Record the refund' : 'Record the payout'}
          confirmLabel="Save"
          busy={busy}
          error={actionError}
          onConfirm={submit}
          onClose={() => setAction(null)}
        >
          <p>
            {isRefunds
              ? `Send ${money(action.amount)} to ${action.phone || action.phone_masked} from the Paybill, then enter the M-Pesa confirmation code.`
              : action.status === 'processing'
                ? `First verify the automatic transfer with Safaricom. If it succeeded, enter its M-Pesa receipt here. Do not send another payment.`
                : `Only use this for a payout you sent manually. Send ${money(action.net_kes)} to ${action.account_name} (${action.phone}), then enter the M-Pesa confirmation code.`}
          </p>
          {!isRefunds && (
            <label className="ap-check">
              <input type="checkbox" checked={payoutConfirmed} onChange={(event) => setPayoutConfirmed(event.target.checked)} />
              <span>{action.status === 'processing' ? 'I verified this transfer with Safaricom and the receipt is correct.' : 'I confirm the amount and recipient match the payment I sent.'}</span>
            </label>
          )}
          <label className="admin-form-field">
            <span>M-Pesa confirmation code</span>
            <input value={reference} onChange={(event) => setReference(event.target.value)} maxLength={20} autoCapitalize="characters" />
          </label>
          {isRefunds && (
            <label className="admin-form-field">
              <span>Note (optional)</span>
              <input value={note} onChange={(event) => setNote(event.target.value)} maxLength={255} />
            </label>
          )}
        </ConfirmDialog>
      )}
    </div>
  );
}
