import { useContext, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  BarChart,
  BookOpen,
  Calendar,
  CalendarDays,
  DollarSign,
  Heart,
  Home,
  Leaf,
  PenLine,
  LogOut,
  MessageSquare,
  Mountain,
  MoreHorizontal,
  Settings,
  Sparkles,
  X,
  Users,
  Wallet,
} from 'lucide-react';
import { AuthContext } from '../context/AuthContext';
import useSwipeNavigation from './useSwipeNavigation';
import useUnreadMessages from './useUnreadMessages';
import './MobileBottomNav.css';

const CHAT_PATHS = ['/chats', '/therapist-chats'];

const isChatPath = (pathname) => CHAT_PATHS.includes(pathname) || pathname.startsWith('/chat/');

// Every role gets at most four tabs plus "More", so the bar always fits a
// phone and nothing has to scroll sideways. Anything that does not earn a
// tab lives in the More sheet.
const NAV_BY_ROLE = {
  student: {
    tabs: [
      { label: 'Home', icon: Home, to: '/home' },
      { label: 'TUA', icon: Sparkles, to: '/tua' },
      { label: 'Messages', icon: MessageSquare, to: '/chats', match: isChatPath, unread: true },
      { label: 'Wellbeing', icon: Leaf, to: '/wellbeing' },
    ],
    more: [
      { label: 'Find support', icon: Heart, to: '/support' },
      { label: 'Calendar', icon: CalendarDays, to: '/calendar' },
      { label: 'Journal', icon: PenLine, to: '/journal' },
      { label: 'Activities', icon: Mountain, to: '/activities' },
      { label: 'Resources', icon: BookOpen, to: '/resources' },
      { label: 'Settings', icon: Settings, to: '/settings' },
    ],
  },
  therapist: {
    tabs: [
      { label: 'Bookings', icon: Calendar, to: '/therapist-dashboard' },
      { label: 'Chats', icon: MessageSquare, to: '/therapist-chats', match: isChatPath, unread: true },
      { label: 'Insights', icon: BarChart, to: '/insights' },
      // School counsellor sessions are free, so they have no earnings page.
      { label: 'Earnings', icon: DollarSign, to: '/earnings', hideFor: (user) => user?.therapist_type === 'school_counsellor' },
    ],
    more: [{ label: 'Settings', icon: Settings, to: '/settings' }],
  },
  admin: {
    tabs: [
      { label: 'Portal', icon: Home, to: '/admin-dashboard' },
      { label: 'Resources', icon: BookOpen, to: '/admin-resources' },
      { label: 'Activities', icon: Mountain, to: '/admin-activities' },
    ],
    more: [
      { label: 'Reports', icon: BarChart, to: '/admin-reports' },
      { label: 'Missed sessions', icon: Sparkles, to: '/admin-no-shows' },
      { label: 'Payments', icon: Wallet, to: '/admin-payments' },
      { label: 'Accounts', icon: Users, to: '/admin-users' },
      { label: 'Settings', icon: Settings, to: '/settings' },
    ],
  },
};

const isHere = (item, pathname) => (item.match ? item.match(pathname) : pathname === item.to);

export default function MobileBottomNav() {
  const { user, logout } = useContext(AuthContext);
  const location = useLocation();
  const navigate = useNavigate();
  const unread = useUnreadMessages();
  const moreButtonRef = useRef(null);
  const sheetRef = useRef(null);
  // The sheet is "open" only for the page it was opened on, so any navigation
  // (a link, the back button) closes it without an effect.
  const [openAt, setOpenAt] = useState(null);
  const open = openAt === location.key;

  const { tabs: allTabs, more } = NAV_BY_ROLE[user?.role] || NAV_BY_ROLE.student;
  const tabs = allTabs.filter((item) => !item.hideFor?.(user));
  const moreActive = more.some((item) => isHere(item, location.pathname));

  // Swiping steps through the tabs and then the pages in More, in the same order as the menu.
  const swipeItems = [...tabs, ...more];
  const swipePaths = swipeItems.map((item) => item.to);
  const swipeIndex = swipeItems.findIndex((item) => isHere(item, location.pathname));
  useSwipeNavigation({
    paths: swipePaths,
    currentIndex: swipeIndex,
    disabled: open,
    onNavigate: navigate,
  });

  const closeSheet = (returnFocus = true) => {
    setOpenAt(null);
    if (returnFocus) moreButtonRef.current?.focus();
  };

  useEffect(() => {
    if (!open) return undefined;
    sheetRef.current?.querySelector('a, button')?.focus();
    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        setOpenAt(null);
        moreButtonRef.current?.focus();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [open]);

  const handleLogout = () => {
    setOpenAt(null);
    logout();
    navigate('/login');
  };

  return (
    <>
      {open && (
        <>
          <div className="mobile-more-backdrop" onClick={() => closeSheet()} aria-hidden="true" />
          <section
            className="mobile-more-sheet"
            id="mobile-more-sheet"
            role="dialog"
            aria-modal="true"
            aria-label="More"
            ref={sheetRef}
          >
            <div className="mobile-more-header">
              <h2>More</h2>
              <button type="button" className="mobile-more-close" aria-label="Close menu" onClick={() => closeSheet()}>
                <X size={18} aria-hidden="true" />
              </button>
            </div>
            <ul className="mobile-more-list">
              {more.map((item) => {
                const Icon = item.icon;
                const active = isHere(item, location.pathname);
                return (
                  <li key={item.to}>
                    <Link
                      to={item.to}
                      className={`mobile-more-item${active ? ' is-active' : ''}`}
                      aria-current={active ? 'page' : undefined}
                    >
                      <span className="mobile-more-icon"><Icon size={19} aria-hidden="true" /></span>
                      {item.label}
                    </Link>
                  </li>
                );
              })}
              <li>
                <button type="button" className="mobile-more-item is-logout" onClick={handleLogout}>
                  <span className="mobile-more-icon"><LogOut size={19} aria-hidden="true" /></span>
                  Log out
                </button>
              </li>
            </ul>
          </section>
        </>
      )}

      <div className="mobile-bottom-nav-wrapper">
        <nav className="mobile-bottom-nav" aria-label="Main">
          {tabs.map((item) => {
            const Icon = item.icon;
            const active = isHere(item, location.pathname);
            return (
              <Link
                key={item.to}
                to={item.to}
                className={`mobile-nav-item${active && !open ? ' is-active' : ''}`}
                aria-current={active ? 'page' : undefined}
              >
                <span className="mobile-nav-icon">
                  <Icon size={21} aria-hidden="true" />
                  {item.unread && unread.total > 0 && <span className="mobile-nav-dot" aria-label={`${unread.total} unread`} role="img" />}
                </span>
                <span className="mobile-nav-label">{item.label}</span>
              </Link>
            );
          })}
          <button
            type="button"
            ref={moreButtonRef}
            className={`mobile-nav-item${open || moreActive ? ' is-active' : ''}`}
            aria-haspopup="dialog"
            aria-expanded={open}
            aria-controls="mobile-more-sheet"
            onClick={() => (open ? closeSheet(false) : setOpenAt(location.key))}
          >
            <span className="mobile-nav-icon"><MoreHorizontal size={21} aria-hidden="true" /></span>
            <span className="mobile-nav-label">More</span>
          </button>
        </nav>
      </div>
    </>
  );
}
