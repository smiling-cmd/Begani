import { useCallback, useEffect, useState } from 'react';
import { Copy, UserPlus, Users } from 'lucide-react';
import api from '../api';
import Sidebar from '../components/Sidebar';
import { getErrorMessage } from '../components/admin/adminHelpers';
import { ConfirmDialog, Modal, StatusChip } from '../components/admin/AdminUi';
import { SkeletonList } from '../components/Skeleton';
import TherapistDialog from '../components/admin/TherapistDialog';

const ROLES = [['', 'Everyone'], ['student', 'Students'], ['therapist', 'Counsellors']];

export default function AdminUsers() {
  const [role, setRole] = useState('');
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [edit, setEdit] = useState(null);
  const [form, setForm] = useState({ full_name: '', email: '', phone: '', alias: '' });
  const [fieldErrors, setFieldErrors] = useState({});
  const [toggle, setToggle] = useState(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');
  const [createTherapist, setCreateTherapist] = useState(false);
  const [credentials, setCredentials] = useState(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async (r, q) => {
    try {
      const { data } = await api.get('/api/admin/users/', { params: { role: r || undefined, q: q || undefined } });
      setRows(Array.isArray(data) ? data : []);
      setError('');
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'Could not load accounts.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect
    void load(role, search);
  }, [load, role, search]);

  const openEdit = (user) => {
    setForm({ full_name: user.full_name || '', email: user.email, phone: user.phone || '', alias: user.alias || '' });
    setFieldErrors({});
    setActionError('');
    setEdit(user);
  };

  const saveEdit = async () => {
    setBusy(true);
    setFieldErrors({});
    setActionError('');
    try {
      const payload = edit.role === 'student'
        ? form
        : { full_name: form.full_name, email: form.email, phone: form.phone };
      await api.patch(`/api/admin/users/${edit.id}/`, payload);
      setNotice('Details updated.');
      setEdit(null);
      await load(role, search);
    } catch (requestError) {
      const data = requestError?.response?.data;
      if (data && (data.email || data.phone || data.alias)) setFieldErrors(data);
      else setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  };

  const runToggle = async () => {
    setBusy(true);
    setActionError('');
    try {
      await api.post(`/api/admin/users/${toggle.id}/active/`, { is_active: !toggle.is_active });
      setNotice(toggle.is_active ? 'Account switched off.' : 'Account switched on.');
      setToggle(null);
      await load(role, search);
    } catch (requestError) {
      setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  };

  const update = (event) => setForm((f) => ({ ...f, [event.target.name]: event.target.value }));

  const onTherapistCreated = (result) => {
    setCreateTherapist(false);
    setCredentials({
      email: result.therapist.email,
      password: result.temporary_password,
      name: result.therapist.display_name,
    });
    void load(role, search);
  };

  const copyPassword = async () => {
    try {
      await navigator.clipboard.writeText(credentials.password);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="page-content admin-content-page admin-content-page-wide">
        <header className="page-heading">
          <div className="eyebrow"><Users size={16} /> People</div>
          <h1>Accounts</h1>
          <p>Fix a student’s or counsellor’s email or phone number when they ask, or switch an account off. Accounts are never deleted, so bookings and payment records stay intact. People can also change their own phone number in Settings.</p>
        </header>

        <section className="panel admin-content-panel is-wide">
          <div className="ap-toolbar">
            <div className="ap-filters" role="group" aria-label="Filter by role">
              {ROLES.map(([value, label]) => (
                <button key={label} type="button" className="ap-filter" aria-pressed={role === value} onClick={() => { setLoading(true); setRole(value); }}>{label}</button>
              ))}
            </div>
            <div className="ap-row-actions">
              <form onSubmit={(event) => { event.preventDefault(); setLoading(true); setSearch(query.trim()); }}>
                <input aria-label="Search accounts" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search name, alias, email or phone" />
              </form>
              <button type="button" className="button ap-small" onClick={() => setCreateTherapist(true)}>
                <UserPlus size={15} /> Add counsellor
              </button>
            </div>
          </div>
          {error && <p className="form-message error" role="alert">{error}</p>}
          {notice && <p className="form-message success" role="status">{notice}</p>}

          {loading ? <SkeletonList label="Loading accounts" rows={4} /> : rows.length === 0 ? (
            <p className="ap-empty">No accounts found.</p>
          ) : (
            <ul className="ap-list">
              {rows.map((user) => (
                <li className="ap-row" key={user.id}>
                  <div className="ap-row-main">
                    <h3>{user.display_name || user.full_name || user.email} <StatusChip status={user.is_active ? 'active' : 'inactive'} /></h3>
                    <p>{user.role === 'therapist' ? 'Counsellor' : 'Student'} · {user.full_name || 'No name'}</p>
                    <div className="ap-meta">
                      <span>{user.email}{user.email_verified ? '' : ' (not verified)'}</span>
                      <span>{user.phone || 'No phone'}</span>
                    </div>
                  </div>
                  <div className="ap-row-actions">
                    <button type="button" className="button button-secondary ap-small" onClick={() => openEdit(user)}>Edit</button>
                    <button type="button" className="text-button" onClick={() => { setActionError(''); setToggle(user); }}>{user.is_active ? 'Switch off' : 'Switch on'}</button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </main>

      {edit && (
        <ConfirmDialog title="Edit account" confirmLabel="Save" busy={busy} error={actionError} onConfirm={saveEdit} onClose={() => setEdit(null)}>
          <label className="admin-form-field"><span>Full name</span>
            <input name="full_name" value={form.full_name} onChange={update} maxLength={150} /></label>
          <label className="admin-form-field"><span>Email (they sign in with this)</span>
            <input name="email" type="email" value={form.email} onChange={update} aria-invalid={Boolean(fieldErrors.email)} />
            {fieldErrors.email && <span className="form-message error" role="alert">{fieldErrors.email}</span>}</label>
          <label className="admin-form-field"><span>Phone</span>
            <input name="phone" type="tel" value={form.phone} onChange={update} maxLength={20} aria-invalid={Boolean(fieldErrors.phone)} />
            {fieldErrors.phone && <span className="form-message error" role="alert">{fieldErrors.phone}</span>}</label>
          {edit.role === 'student' && (
            <label className="admin-form-field"><span>Public alias</span>
              <input name="alias" value={form.alias} onChange={update} maxLength={50} aria-invalid={Boolean(fieldErrors.alias)} />
              {fieldErrors.alias && <span className="form-message error" role="alert">{fieldErrors.alias}</span>}</label>
          )}
        </ConfirmDialog>
      )}

      {toggle && (
        <ConfirmDialog
          title={toggle.is_active ? 'Switch this account off?' : 'Switch this account on?'}
          confirmLabel={toggle.is_active ? 'Switch off' : 'Switch on'}
          danger={toggle.is_active} busy={busy} error={actionError} onConfirm={runToggle} onClose={() => setToggle(null)}
        >
          <p>{toggle.is_active
            ? `${toggle.email} will not be able to sign in. Their bookings and records are kept.`
            : `${toggle.email} will be able to sign in again.`}</p>
        </ConfirmDialog>
      )}
      {createTherapist && (
        <TherapistDialog
          mode="create"
          onClose={() => setCreateTherapist(false)}
          onSaved={onTherapistCreated}
        />
      )}
      {credentials && (
        <Modal title="Counsellor created" onClose={() => { setCredentials(null); setCopied(false); }}>
          <p className="muted-copy"><strong>{credentials.name}</strong> can sign in with this email and one-time password. The password is shown only now, so hand it over securely.</p>
          <p className="muted-copy" style={{ marginBottom: 0 }}>Email: {credentials.email}</p>
          <div className="ap-secret">
            <code>{credentials.password}</code>
            <button type="button" className="button button-secondary ap-small" onClick={copyPassword}>
              <Copy size={14} /> {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
          <div className="ap-dialog-actions">
            <button type="button" className="button" onClick={() => { setCredentials(null); setCopied(false); }}>Done</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
