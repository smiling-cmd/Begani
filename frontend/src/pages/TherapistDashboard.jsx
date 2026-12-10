import { useCallback, useContext, useEffect, useState } from 'react';
import { AuthContext } from '../context/AuthContext';
import Sidebar from '../components/Sidebar';
import api from '../api';
import { CalendarCheck, CalendarDays, CalendarPlus, Clock3, MessageCircle, Trash2 } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { getGreeting } from '../utils/greeting';
import './TherapistDashboard.css';
import { SkeletonList } from '../components/Skeleton';

const WEEKDAYS = [
  { id: 'mon', label: 'Mon' },
  { id: 'tue', label: 'Tue' },
  { id: 'wed', label: 'Wed' },
  { id: 'thu', label: 'Thu' },
  { id: 'fri', label: 'Fri' },
  { id: 'sat', label: 'Sat' },
  { id: 'sun', label: 'Sun' },
];

function loadDashboard() {
  return Promise.all([
    api.get('/api/bookings/therapist-list/'),
    api.get('/api/counsellors/availability/'),
    api.get('/api/messaging/threads/'),
  ]);
}

function formatCountdown(value, now) {
  const milliseconds = Math.max(0, new Date(value).getTime() - now);
  const minutes = Math.floor(milliseconds / 60000);
  const seconds = Math.floor((milliseconds % 60000) / 1000);
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

const minimumSlotDate = new Date(Date.now() - new Date().getTimezoneOffset() * 60000)
  .toISOString()
  .slice(0, 10);

export default function TherapistDashboard() {
  const { token, user } = useContext(AuthContext);
  const navigate = useNavigate();
  const { greeting } = getGreeting('therapist');

  const [bookings, setBookings] = useState([]);
  const [slots, setSlots] = useState([]);
  const [threads, setThreads] = useState([]);
  const [priorityRequests, setPriorityRequests] = useState([]);
  const [priorityLoading, setPriorityLoading] = useState(true);
  const [priorityError, setPriorityError] = useState('');
  const [currentTime, setCurrentTime] = useState(() => Date.now());
  const [currentYear, setCurrentYear] = useState(() => new Date().getFullYear());
  const [loading, setLoading] = useState(true);
  const [slotDate, setSlotDate] = useState('');
  const [slotTime, setSlotTime] = useState('');
  const [addingSlot, setAddingSlot] = useState(false);
  const [weeklyDays, setWeeklyDays] = useState([]);
  const [weeklyStartDate, setWeeklyStartDate] = useState(minimumSlotDate);
  const [weeklyStartTime, setWeeklyStartTime] = useState('09:00');
  const [weeklyEndTime, setWeeklyEndTime] = useState('12:00');
  const [weeklyWeeks, setWeeklyWeeks] = useState('4');
  const [addingWeekly, setAddingWeekly] = useState(false);
  const [notice, setNotice] = useState({ type: '', text: '' });

  const fetchDashboard = useCallback(async () => {
    if (!token) return;
    try {
      const [bookingRes, slotRes, threadRes] = await loadDashboard();
      setBookings(Array.isArray(bookingRes.data) ? bookingRes.data : []);
      setSlots(Array.isArray(slotRes.data) ? slotRes.data : []);
      setThreads(Array.isArray(threadRes.data) ? threadRes.data : []);
    } catch (error) {
      setNotice({ type: 'error', retry: true, text: error.response?.data?.error || 'Could not load your dashboard.' });
    } finally {
      setLoading(false);
    }
  }, [token]);

  const fetchPriorityRequests = useCallback(async () => {
    if (!token) return;
    try {
      const { data } = await api.get('/api/tua/priority/assigned/');
      setPriorityRequests(Array.isArray(data) ? data : []);
      setPriorityError('');
    } catch (error) {
      setPriorityError(error.response?.data?.error || 'Could not load priority requests.');
    } finally {
      setPriorityLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (!token) return undefined;
    // Fetch on mount and whenever the token changes, then keep refreshing on a timer.
    // oxlint-disable-next-line react/set-state-in-effect
    void fetchDashboard();
    void fetchPriorityRequests();
    const dashboardRefresh = window.setInterval(() => void fetchDashboard(), 30000);
    const priorityRefresh = window.setInterval(() => void fetchPriorityRequests(), 10000);
    return () => {
      window.clearInterval(dashboardRefresh);
      window.clearInterval(priorityRefresh);
    };
  }, [fetchDashboard, fetchPriorityRequests, token]);

  useEffect(() => {
    const ticker = window.setInterval(() => {
      const now = Date.now();
      setCurrentTime(now);
      setCurrentYear((year) => {
        const nextYear = new Date(now).getFullYear();
        return year === nextYear ? year : nextYear;
      });
    }, 1000);
    return () => window.clearInterval(ticker);
  }, []);

  const handleStatusChange = async (bookingId, newStatus) => {
    try {
      await api.post(`/api/bookings/${bookingId}/status/`, { status: newStatus });
      setNotice({ type: 'success', text: `Booking ${newStatus}.` });
      fetchDashboard();
    } catch (error) {
      setNotice({ type: 'error', text: error.response?.data?.error || 'Failed to update the booking.' });
    }
  };

  const handleOpenPriorityRequest = async (requestId) => {
    try {
      const { data } = await api.post(`/api/tua/priority/${requestId}/accept/`, {});
      navigate(`/chat/${data.thread_id}`);
    } catch (error) {
      setNotice({ type: 'error', text: error.response?.data?.error || 'Could not open this priority chat.' });
      fetchDashboard();
    }
  };

  const handleAddSlot = async (event) => {
    event.preventDefault();
    setAddingSlot(true);
    setNotice({ type: '', text: '' });
    const start = new Date(`${slotDate}T${slotTime}`);
    try {
      await api.post('/api/counsellors/availability/create/', {
        starts_at: start.toISOString(),
      });
      setSlotDate('');
      setSlotTime('');
      setNotice({ type: 'success', text: 'Availability added. Students can now book this time.' });
      await fetchDashboard();
    } catch (error) {
      const data = error.response?.data;
      const message = typeof data === 'string' ? data : data?.error || data?.detail || Object.values(data || {}).flat().join(' ') || 'Failed to add availability.';
      setNotice({ type: 'error', text: message });
    } finally {
      setAddingSlot(false);
    }
  };

  const handleAddWeeklySlots = async (event) => {
    event.preventDefault();
    setAddingWeekly(true);
    setNotice({ type: '', text: '' });
    try {
      const { data } = await api.post('/api/counsellors/availability/weekly/', {
        days_of_week: weeklyDays,
        starts_on: weeklyStartDate,
        start_time: weeklyStartTime,
        end_time: weeklyEndTime,
        weeks: Number(weeklyWeeks),
        time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
      });
      setWeeklyDays([]);
      setNotice({
        type: 'success',
        text: `${data.length} bookable slots added using your ${weeklyWeeks}-week schedule.`,
      });
      await fetchDashboard();
    } catch (error) {
      const data = error.response?.data;
      const message = typeof data === 'string' ? data : data?.error || data?.detail || Object.values(data || {}).flat().join(' ') || 'Failed to add weekly availability.';
      setNotice({ type: 'error', text: message });
    } finally {
      setAddingWeekly(false);
    }
  };

  const handleRemoveSlot = async (slotId) => {
    try {
      await api.delete(`/api/counsellors/availability/${slotId}/`);
      setNotice({ type: 'success', text: 'Availability slot removed.' });
      await fetchDashboard();
    } catch (error) {
      setNotice({
        type: 'error',
        text: error.response?.data?.error || 'Could not remove this slot.',
      });
    }
  };

  const totalBookings = bookings.filter((booking) => new Date(booking.slot_time).getFullYear() === currentYear).length;
  const awaiting = bookings.filter((booking) => booking.status === 'requested').length;
  const upcoming = bookings.filter((booking) => booking.status === 'confirmed').length;
  const activePriorityRequests = priorityRequests.filter((item) => (
    item.status === 'accepted' || new Date(item.respond_by).getTime() > currentTime
  ));

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="page-content therapist-dashboard-content">
        <h1 className="therapist-dashboard-title">
          {greeting}, {user?.full_name || user?.alias || 'Therapist'}
        </h1>
        <p className="muted-copy therapist-dashboard-subtitle">Manage your appointments, availability, and chats here.</p>

        {notice.text && (
          <div role="status" className={`form-message ${notice.type}`}>
            {notice.text}
            {notice.retry && <button type="button" className="button button-secondary" style={{ marginLeft: 12 }} onClick={() => { setNotice({ type: '', text: '' }); setLoading(true); void fetchDashboard(); if (priorityError) { setPriorityLoading(true); void fetchPriorityRequests(); } }}>Try again</button>}
          </div>
        )}

        <div className="therapist-dashboard-stats">
          <StatCard title="Booked this year" value={loading ? '—' : totalBookings} icon={<CalendarDays size={18} />} />
          <StatCard title="Awaiting confirmation" value={loading ? '—' : awaiting} icon={<Clock3 size={18} />} />
          <StatCard title="Upcoming sessions" value={loading ? '—' : upcoming} icon={<CalendarCheck size={18} />} />
          <StatCard title="Ongoing chats" value={loading ? '—' : threads.length} icon={<MessageCircle size={18} />} />
        </div>

        <section className="panel therapist-priority-panel" aria-labelledby="priority-requests-title">
          <div className="therapist-priority-heading">
            <h2 id="priority-requests-title">Priority requests</h2>
            <span className="therapist-priority-badge">Urgent</span>
          </div>
          {priorityLoading ? <SkeletonList label="Loading priority requests" rows={2} /> : priorityError ? (
            <p style={muted} role="alert">{priorityError} <button type="button" className="text-button" onClick={() => { setPriorityLoading(true); void fetchPriorityRequests(); }}>Try again</button></p>
          ) : activePriorityRequests.length === 0 ? (
            <p style={muted}>No active priority requests.</p>
          ) : (
            <div className="therapist-priority-list">
              {activePriorityRequests.map((item) => (
                <article className="therapist-priority-item" key={item.id}>
                  <div className="therapist-priority-item-heading">
                    <span className="therapist-priority-badge">PRIORITY</span>
                    <strong>{item.student_alias}</strong>
                    {item.status === 'accepted' ? <span className="therapist-priority-accepted">Accepted</span> : (
                      <span className="therapist-priority-countdown" aria-label={`${formatCountdown(item.respond_by, currentTime)} remaining to respond`}>
                        <Clock3 size={15} /> {formatCountdown(item.respond_by, currentTime)}
                      </span>
                    )}
                  </div>
                  {item.phone && <p className="therapist-priority-phone">Shared with consent: <a href={`tel:${item.phone}`}>{item.phone}</a></p>}
                  <button className="therapist-priority-chat-link" type="button" onClick={() => handleOpenPriorityRequest(item.id)}>
                    {item.status === 'accepted' ? 'Open urgent chat' : 'Accept and open chat'} <MessageCircle size={15} />
                  </button>
                </article>
              ))}
            </div>
          )}
        </section>

        <div className="therapist-dashboard-grid">
          <section className="panel therapist-dashboard-card">
            <h2 className="therapist-dashboard-section-title"><CalendarPlus size={20} /> Add weekly availability</h2>
            <p className="muted-copy therapist-dashboard-intro">Choose the days and hours you’re available. Times use your local timezone, and each bookable session uses your configured session length.</p>
            <form onSubmit={handleAddWeeklySlots} style={{ display: 'grid', gap: '1rem' }}>
              <fieldset style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: '0.5rem', margin: 0, padding: 0, border: 0 }}>
                <legend style={{ ...labelStyle, marginBottom: 8 }}>Days of the week</legend>
                {WEEKDAYS.map((day) => (
                  <label key={day.id} style={{ display: 'flex', alignItems: 'center', gap: 7, color: 'var(--ink)', fontSize: '0.9rem' }}>
                    <input
                      type="checkbox"
                      checked={weeklyDays.includes(day.id)}
                      onChange={() => setWeeklyDays((current) => (
                        current.includes(day.id) ? current.filter((value) => value !== day.id) : [...current, day.id]
                      ))}
                    />
                    {day.label}
                  </label>
                ))}
              </fieldset>
              {weeklyDays.length === 0 && <span className="muted-copy">Choose at least one day to create slots.</span>}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 180px), 1fr))', gap: '1rem' }}>
                <label style={labelStyle}>Start date
                  <input type="date" min={minimumSlotDate} value={weeklyStartDate} onChange={(event) => setWeeklyStartDate(event.target.value)} required style={inputStyle} />
                </label>
                <label style={labelStyle}>Repeat for
                  <select value={weeklyWeeks} onChange={(event) => setWeeklyWeeks(event.target.value)} style={inputStyle}>
                    {Array.from({ length: 12 }, (_, index) => index + 1).map((weeks) => (
                      <option key={weeks} value={weeks}>{weeks} {weeks === 1 ? 'week' : 'weeks'}</option>
                    ))}
                  </select>
                </label>
                <label style={labelStyle}>From
                  <input type="time" value={weeklyStartTime} onChange={(event) => setWeeklyStartTime(event.target.value)} required style={inputStyle} />
                </label>
                <label style={labelStyle}>Until
                  <input type="time" value={weeklyEndTime} onChange={(event) => setWeeklyEndTime(event.target.value)} required style={inputStyle} />
                </label>
              </div>
              <button type="submit" disabled={addingWeekly || weeklyDays.length === 0} style={buttonStyle}>
                {addingWeekly ? 'Creating slots…' : 'Add weekly slots'}
              </button>
            </form>
            <details style={{ marginTop: '1rem' }}>
              <summary style={{ color: 'var(--muted)', cursor: 'pointer', fontSize: '0.9rem' }}>Add a single slot instead</summary>
              <form onSubmit={handleAddSlot} style={{ display: 'grid', gap: '1rem', marginTop: '1rem' }}>
                <label style={labelStyle}>Date
                  <input type="date" min={minimumSlotDate} value={slotDate} onChange={(event) => setSlotDate(event.target.value)} required style={inputStyle} />
                </label>
                <label style={labelStyle}>Start time
                  <input type="time" value={slotTime} onChange={(event) => setSlotTime(event.target.value)} required style={inputStyle} />
                </label>
                <button type="submit" disabled={addingSlot} style={buttonStyle}>{addingSlot ? 'Adding…' : 'Add one slot'}</button>
              </form>
            </details>
            <div className="therapist-availability">
              <h3>Your availability</h3>
              {loading ? <SkeletonList label="Loading slots" rows={2} /> : slots.length === 0 ? <p style={muted}>No slots added yet.</p> : (
                <div style={{ display: 'grid', gap: '0.6rem', maxHeight: 260, overflowY: 'auto' }}>
                  {slots.map((slot) => <div key={slot.id} className="therapist-availability-slot">
                    <Clock3 size={16} /> <span>{new Date(slot.starts_at).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</span><strong style={{ marginLeft: 'auto', textTransform: 'capitalize' }}>{slot.status}</strong>
                    {slot.status === 'open' && (
                      <button
                        type="button"
                        onClick={() => handleRemoveSlot(slot.id)}
                        aria-label="Remove availability slot"
                        title="Remove slot"
                        style={{ ...buttonStyle, display: 'inline-flex', alignItems: 'center', padding: '0.45rem', background: 'transparent', color: 'var(--terra, #a44)' }}
                      >
                        <Trash2 size={16} />
                      </button>
                    )}
                  </div>)}
                </div>
              )}
            </div>
          </section>

          <section className="panel therapist-dashboard-card">
            <h2 className="therapist-dashboard-section-title">Recent appointments</h2>
            {loading ? <SkeletonList label="Loading appointments" rows={3} /> : bookings.length === 0 ? <p style={muted}>No appointments yet.</p> : (
              <div className="therapist-appointments-scroll">
                <table className="therapist-appointments-table">
                  <thead>
                    <tr>
                      <th scope="col">Student</th>
                      <th scope="col">Date and time</th>
                      <th scope="col">Status</th>
                      <th scope="col">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {bookings.map((booking) => (
                      <tr key={booking.id}>
                        <td data-label="Student">
                          <span className="therapist-booking-student">{booking.student_alias}</span>
                          {booking.is_priority && <span className="therapist-priority-badge">Priority</span>}
                        </td>
                        <td className="therapist-booking-time" data-label="When">{new Date(booking.slot_time).toLocaleString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</td>
                        <td data-label="Status">
                          <span className={`therapist-booking-status${booking.status === 'requested' ? ' is-requested' : ''}`}>
                            {booking.status.replace(/_/g, ' ')}
                          </span>
                          {booking.payment_status === 'paid' && <span className="therapist-pay-badge is-paid">Paid · KES {booking.fee_kes_snapshot.toLocaleString()}</span>}
                          {booking.status === 'confirmed' && ['unpaid', 'processing'].includes(booking.payment_status) && <span className="therapist-pay-badge">Awaiting payment</span>}
                        </td>
                        <td data-label="Actions" className="therapist-booking-actions-cell">
                          <div className="therapist-booking-actions">
                            {booking.status === 'requested' && <>
                              <button type="button" onClick={() => handleStatusChange(booking.id, 'confirmed')} style={buttonStyle}>Confirm</button>
                              <button type="button" onClick={() => handleStatusChange(booking.id, 'declined')} style={{ ...buttonStyle, background: 'var(--terra-soft)', color: 'var(--ink)', border: '1px solid var(--terra)' }}>Decline</button>
                            </>}
                            {booking.status === 'confirmed' && <button type="button" onClick={() => handleStatusChange(booking.id, 'completed')} style={buttonStyle}>Mark completed</button>}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}

const labelStyle = { display: 'grid', gap: 6, color: 'var(--ink)', fontSize: '0.85rem', fontWeight: 600 };
const inputStyle = { boxSizing: 'border-box', width: '100%', padding: '0.75rem', borderRadius: 8, border: '1px solid var(--line)', color: 'var(--ink)', background: 'var(--card)', font: 'inherit' };
const buttonStyle = { background: 'var(--brand-green)', color: 'var(--on-brand-green, #fff)', border: 0, padding: '0.65rem 0.9rem', borderRadius: 8, cursor: 'pointer', fontWeight: 600 };
const muted = { color: 'var(--muted)', fontSize: '0.9rem' };

function StatCard({ title, value, icon }) {
  return (
    <div className="panel therapist-stat-card">
      <div className="therapist-stat-card-heading">{icon}{value}</div>
      <span>{title}</span>
    </div>
  );
}