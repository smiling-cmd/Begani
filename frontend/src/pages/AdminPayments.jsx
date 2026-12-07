import { useCallback, useEffect, useState } from 'react';
import { Wallet } from 'lucide-react';
import api from '../api';
import Sidebar from '../components/Sidebar';
import { getErrorMessage } from '../components/admin/adminHelpers';
import { ConfirmDialog, StatusChip } from '../components/admin/AdminUi';
import { SkeletonList } from '../components/Skeleton';

const TABS = [['refunds', 'Refunds to send'], ['payouts', 'Counsellor payouts']];
const FILTERS = {
  refunds: [['pending', 'To send'], ['succeeded', 'Sent'], ['all', 'All']],
  payouts: [['pending', 'To pay'], ['paid', 'Paid'], ['all', 'All']],
};

const money = (n) => `KES ${Number(n || 0).toLocaleString()}`;
const formatWhen = (iso) => (iso ? new Date(iso).toLocaleString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Africa/Nairobi' }) : '');

export default function AdminPayments() {
  const [tab, setTab] = useState('refunds');
  const [filter, setFilter] = useState('pending');
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [action, setAction] = useState(null);
  const [reference, setReference] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');

  const load = useCallback(async (which, status) => {
    try {
      const { data } = await api.get(`/api/payments/admin/${which}/`, { params: { status } });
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

  const switchTab = (value) => {
    setLoading(true);
    setNotice('');
    setRows([]);
    setFilter('pending');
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
    setAction(row);
  };

  const submit = async () => {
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

  const isRefunds = tab === 'refunds';

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="page-content admin-content-page admin-content-page-wide">
        <header className="page-heading">
          <div className="eyebrow"><Wallet size={16} /> Money</div>
          <h1>Payments</h1>
          <p>Students pay into the university Paybill. Send refunds and counsellor payouts from it by M-Pesa, then record the confirmation code here so everyone is told.</p>
        </header>

        <section className="panel admin-content-panel is-wide">
          <div className="ap-toolbar">
            <div className="ap-filters" role="group" aria-label="Choose a list">
              {TABS.map(([value, label]) => (
                <button key={value} type="button" className="ap-filter" aria-pressed={tab === value} onClick={() => switchTab(value)}>{label}</button>
              ))}
            </div>
            <div className="ap-filters" role="group" aria-label="Filter">
              {FILTERS[tab].map(([value, label]) => (
                <button key={value} type="button" className="ap-filter" aria-pressed={filter === value} onClick={() => chooseFilter(value)}>{label}</button>
              ))}
            </div>
          </div>
          {error && <p className="form-message error" role="alert">{error}</p>}
          {notice && <p className="form-message success" role="status">{notice}</p>}

          {loading ? <SkeletonList label="Loading" rows={3} /> : rows.length === 0 ? (
            <p className="ap-empty">{filter === 'pending' ? 'Nothing to do here.' : 'Nothing found.'}</p>
          ) : (
            <ul className="ap-list">
              {rows.map((row) => (isRefunds ? (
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
                    <h3>{money(row.net_kes)} to {row.therapist_name} <StatusChip status={row.status === 'paid' ? 'paid' : 'pending'} /></h3>
                    <p>Session {formatWhen(row.session_at)} with {row.student_alias}</p>
                    <div className="ap-meta">
                      <span>Fee {money(row.gross_kes)}</span>
                      <span>Commission {money(row.commission_kes)}</span>
                      {row.has_account ? <span>{row.account_name} · {row.phone}</span> : <span>No M-Pesa number saved yet</span>}
                      {row.mpesa_reference && <span>Code {row.mpesa_reference}</span>}
                    </div>
                  </div>
                  {row.status !== 'paid' && (
                    <div className="ap-row-actions">
                      <button type="button" className="button ap-small" disabled={!row.has_account} onClick={() => open(row)}>Mark as paid</button>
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
              : `Send ${money(action.net_kes)} to ${action.account_name} (${action.phone}) from the Paybill, then enter the M-Pesa confirmation code.`}
          </p>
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
