import { useCallback, useEffect, useState } from 'react';
import { Users } from 'lucide-react';
import api from '../api';
import Sidebar from '../components/Sidebar';
import { getErrorMessage } from '../components/admin/adminHelpers';
import { ConfirmDialog, StatusChip } from '../components/admin/AdminUi';
import { SkeletonList } from '../components/Skeleton';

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
  const [form, setForm] = useState({ full_name: '', email: '', phone: '' });
  const [fieldErrors, setFieldErrors] = useState({});
  const [toggle, setToggle] = useState(null);
  const [adding, setAdding] = useState(false);
  const [nc, setNc] = useState({ full_name: '', display_name: '', email: '', phone: '', type: 'private', category: 'counsellor', format: 'both', fee_kes: '', location_text: '' });
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');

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
    setForm({ full_name: user.full_name, email: user.email, phone: user.phone });
    setFieldErrors({});
    setActionError('');
    setEdit(user);
  };

  const saveEdit = async () => {
    setBusy(true);
    setFieldErrors({});
    setActionError('');
    try {
      await api.patch(`/api/admin/users/${edit.id}/`, form);
      setNotice('Details updated.');
      setEdit(null);
      await load(role, search);
    } catch (requestError) {
      const data = requestError?.response?.data;
      if (data && (data.email || data.phone)) setFieldErrors(data);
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

  const openAdd = () => {
    setNc({ full_name: '', display_name: '', email: '', phone: '', type: 'private', category: 'counsellor', format: 'both', fee_kes: '', location_text: '' });
    setFieldErrors({});
    setActionError('');
    setAdding(true);
  };

  const saveAdd = async () => {
    setBusy(true);
    setFieldErrors({});
    setActionError('');
    try {
      const { data } = await api.post('/api/admin/users/counsellors/', nc);
      setNotice(data.invite_sent ? `Counsellor added. An email with a link to choose a password was sent to ${data.email}.` : `Counsellor added, but the email could not be sent. Ask them to use “Forgot password” with ${data.email}.`);
      setAdding(false);
      setRole('therapist');
      await load('therapist', search);
    } catch (requestError) {
      const data = requestError?.response?.data;
      if (data && typeof data === 'object' && !data.detail && !data.error) setFieldErrors(data);
      else setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  };

  const updateNc = (event) => setNc((f) => ({ ...f, [event.target.name]: event.target.value }));

  const update = (event) => setForm((f) => ({ ...f, [event.target.name]: event.target.value }));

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
            <button type="button" className="button ap-small" onClick={openAdd}>Add counsellor</button>
            <form onSubmit={(event) => { event.preventDefault(); setLoading(true); setSearch(query.trim()); }}>
              <input aria-label="Search accounts" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search name, alias, email or phone" />
            </form>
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
        </ConfirmDialog>
      )}

      {adding && (
        <ConfirmDialog title="Add a counsellor" confirmLabel="Add and send invite" busy={busy} error={actionError} onConfirm={saveAdd} onClose={() => setAdding(false)}>
          <p>They will get an email with a link to choose their own password. The account is approved straight away.</p>
          {[['full_name', 'Full name', 'text'], ['display_name', 'Name students see (optional)', 'text'], ['email', 'Email', 'email'], ['phone', 'Phone', 'tel']].map(([name, label, type]) => (
            <label className="admin-form-field" key={name}><span>{label}</span>
              <input name={name} type={type} value={nc[name]} onChange={updateNc} aria-invalid={Boolean(fieldErrors[name])} />
              {fieldErrors[name] && <span className="form-message error" role="alert">{fieldErrors[name]}</span>}</label>
          ))}
          <label className="admin-form-field"><span>Type</span>
            <select name="type" value={nc.type} onChange={updateNc}><option value="private">Private therapist (paid)</option><option value="school_counsellor">School counsellor (free)</option></select></label>
          <label className="admin-form-field"><span>Category</span>
            <select name="category" value={nc.category} onChange={updateNc}><option value="counsellor">Counsellor</option><option value="psychologist">Psychologist</option><option value="psychiatrist">Psychiatrist</option><option value="school_staff">School staff</option></select></label>
          <label className="admin-form-field"><span>Sessions</span>
            <select name="format" value={nc.format} onChange={updateNc}><option value="both">Online and in person</option><option value="online">Online</option><option value="in_person">In person</option></select></label>
          {nc.type === 'private' && (
            <label className="admin-form-field"><span>Session fee (KES)</span>
              <input name="fee_kes" type="number" min="0" value={nc.fee_kes} onChange={updateNc} aria-invalid={Boolean(fieldErrors.fee_kes)} />
              {fieldErrors.fee_kes && <span className="form-message error" role="alert">{fieldErrors.fee_kes}</span>}</label>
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
    </div>
  );
}
