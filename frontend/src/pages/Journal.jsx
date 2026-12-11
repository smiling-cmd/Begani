import { useContext, useEffect, useState } from 'react';
import { BookOpen, PenLine } from 'lucide-react';
import api from '../api';
import Sidebar from '../components/Sidebar';
import { AuthContext } from '../context/AuthContext';
import { SkeletonList } from '../components/Skeleton';
import './Wellbeing.css';
import './WellbeingHub.css';

function getErrorMessage(error, fallback) {
  const detail = error.response?.data?.detail || error.response?.data;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return detail.join(' ');
  if (detail && typeof detail === 'object') {
    const messages = Object.values(detail).flat().filter((message) => typeof message === 'string');
    if (messages.length) return messages.join(' ');
  }
  return fallback;
}

function formatDate(value) {
  return new Date(value).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

export default function Journal() {
  const { token } = useContext(AuthContext);
  const [entries, setEntries] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [draft, setDraft] = useState('');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saveError, setSaveError] = useState('');

  useEffect(() => {
    if (!token) return undefined;
    let active = true;
    api.get('/api/wellbeing/journals/')
      .then(({ data }) => {
        if (active) setEntries(Array.isArray(data) ? data : data.results || []);
      })
      .catch(() => { if (active) setLoadError('Could not load your journal entries.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  const handleSave = async (event) => {
    event.preventDefault();
    const body = draft.trim();
    if (!body || saving) return;
    setSaving(true);
    setSaveError('');
    try {
      const { data } = await api.post('/api/wellbeing/journals/', { body });
      setEntries((current) => [data, ...current]);
      setDraft('');
      setSaved(true);
      window.setTimeout(() => setSaved(false), 3000);
    } catch (error) {
      setSaveError(getErrorMessage(error, 'Could not save your entry. Please try again.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="page-content wb-page">
        <header className="page-heading">
          <div className="eyebrow"><PenLine size={16} aria-hidden="true" /> Journal</div>
          <h1>Your journal</h1>
          <p>Write whatever is on your mind. Tua and counsellors do not see your journal.</p>
        </header>

        <section className="panel journal-panel wb-journal" aria-labelledby="journal-new-title">
          <div className="wb-title">
            <span className="wb-title-icon" aria-hidden="true"><BookOpen size={19} /></span>
            <div><h2 id="journal-new-title">New entry</h2><p>What would make tomorrow a little easier?</p></div>
          </div>
          <form onSubmit={handleSave} className="journal-form">
            <label className="sr-only" htmlFor="journal-entry">Write a private journal entry</label>
            <textarea
              id="journal-entry"
              value={draft}
              onChange={(event) => { setDraft(event.target.value); setSaved(false); }}
              placeholder="Write whatever is on your mind, or three things that went well today..."
              rows="6"
              maxLength="4000"
            />
            <div className="journal-form-footer">
              <span role="status">{saved ? 'Entry saved' : `${draft.length}/4000`}</span>
              <button type="submit" className="button" disabled={!draft.trim() || saving}>{saving ? 'Saving…' : 'Save entry'}</button>
            </div>
          </form>
          {saveError && <p className="form-message error" role="alert">{saveError}</p>}
        </section>

        <section className="panel journal-panel" aria-labelledby="journal-past-title">
          <div className="wb-title">
            <div><h2 id="journal-past-title">Past entries</h2><p>{entries.length} so far</p></div>
          </div>
          {loadError && <p className="form-message error" role="alert">{loadError}</p>}
          {loading ? <SkeletonList label="Loading your journal" rows={3} /> : entries.length === 0 ? (
            <p className="muted-copy journal-empty">No entries yet. Your writing is private to your account.</p>
          ) : (
            <div className="journal-list">
              {entries.map((entry) => (
                <article className="journal-entry" key={entry.id}>
                  <p>{entry.body}</p>
                  <time dateTime={entry.created_at}>{formatDate(entry.created_at)}</time>
                </article>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
