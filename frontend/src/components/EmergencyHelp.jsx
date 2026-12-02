import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Phone, X } from 'lucide-react';
import { AuthContext } from '../context/AuthContext';
import './EmergencyHelp.css';

// Numbers shown in the sheet. 999 and 112 are Kenya's national emergency numbers; the other two are the
// support lines already listed on the Find Support page.
const EMERGENCY_NUMBERS = [
  { label: 'Emergency services', number: '999', href: 'tel:999', note: 'Police, ambulance and fire', primary: true },
  { label: 'Emergency (mobile)', number: '112', href: 'tel:112', note: 'Works from any phone', primary: true },
  { label: 'Kenya Red Cross', number: '1199', href: 'tel:1199', note: 'Free helpline' },
  { label: 'Befrienders Kenya', number: '+254 722 178 177', href: 'tel:+254722178177', note: 'Emotional support' },
];

// Emergency help for students, available on every signed-in page. On desktop it is a red pill pinned to the top
// right; on phones (compact) it is an icon in the top bar. Either one opens a sheet with one-tap call buttons.
export default function EmergencyHelp({ compact = false }) {
  const { user } = useContext(AuthContext);
  const [open, setOpen] = useState(false);
  const openerRef = useRef(null);
  const firstCallRef = useRef(null);

  const close = useCallback(() => {
    setOpen(false);
    openerRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return undefined;
    firstCallRef.current?.focus();
    const onKey = (event) => { if (event.key === 'Escape') close(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, close]);

  if (user?.role !== 'student') return null;

  return (
    <>
      {compact ? (
        <button
          ref={openerRef}
          type="button"
          className="mobile-icon-button emergency-icon-button"
          aria-label="Emergency help"
          title="Emergency help"
          aria-haspopup="dialog"
          onClick={() => setOpen(true)}
        >
          <Phone size={18} aria-hidden="true" />
        </button>
      ) : (
        <button ref={openerRef} type="button" className="emergency-pill" onClick={() => setOpen(true)} aria-haspopup="dialog">
          <Phone size={15} aria-hidden="true" />
          <span>Emergency</span>
        </button>
      )}

      {open && createPortal(
        <div className="emergency-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
          <section className="emergency-sheet" role="dialog" aria-modal="true" aria-labelledby="emergency-title">
            <button type="button" className="emergency-close" aria-label="Close" onClick={close}><X size={18} /></button>
            <h2 id="emergency-title">Need help right now?</h2>
            <p className="emergency-lead">If you may be in immediate danger, call emergency services now. Tap a number to call.</p>
            <ul className="emergency-list">
              {EMERGENCY_NUMBERS.map((item, index) => (
                <li key={item.number}>
                  <a
                    ref={index === 0 ? firstCallRef : undefined}
                    className={`emergency-call${item.primary ? ' is-primary' : ''}`}
                    href={item.href}
                  >
                    <Phone size={18} aria-hidden="true" />
                    <span className="emergency-call-text">
                      <strong>{item.label}</strong>
                      <small>{item.note}</small>
                    </span>
                    <span className="emergency-call-number">{item.number}</span>
                  </a>
                </li>
              ))}
            </ul>
            <p className="emergency-foot">BEGANI is not an emergency service. Calls go straight from your phone, not through the app.</p>
          </section>
        </div>,
        document.body,
      )}
    </>
  );
}
