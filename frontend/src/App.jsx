import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import { Suspense, lazy, useContext } from 'react';
import { Analytics } from '@vercel/analytics/react';
import AuthProvider from './context/AuthProvider';
import { AuthContext } from './context/AuthContext';
import { ThemeProvider } from './context/ThemeContext';
import { PlayerProvider } from './components/AudioPlayer';
import DesktopThemeToggle from './components/DesktopThemeToggle';
import EmergencyHelp from './components/EmergencyHelp';

// Pages
import Login from './pages/Login';
const Register = lazy(() => import('./pages/Register'));
const OnboardingName = lazy(() => import('./pages/OnboardingName'));
const WelcomeScreen = lazy(() => import('./pages/WelcomeScreen'));
const Home = lazy(() => import('./pages/Home'));
const Tua = lazy(() => import('./pages/Tua'));
const FindSupport = lazy(() => import('./pages/FindSupport'));
const TherapistProfile = lazy(() => import('./pages/TherapistProfile'));
const TherapistDashboard = lazy(() => import('./pages/TherapistDashboard'));
const AdminDashboard = lazy(() => import('./pages/AdminDashboard'));
const AdminResources = lazy(() => import('./pages/AdminResources'));
const AdminActivities = lazy(() => import('./pages/AdminActivities'));
const AdminNoShows = lazy(() => import('./pages/AdminNoShows'));
const AdminUsers = lazy(() => import('./pages/AdminUsers'));
const AdminPayments = lazy(() => import('./pages/AdminPayments'));
const AdminReports = lazy(() => import('./pages/AdminReports'));
const Insights = lazy(() => import('./pages/Insights'));
const Earnings = lazy(() => import('./pages/Earnings'));
const Settings = lazy(() => import('./pages/Settings'));
const Resources = lazy(() => import('./pages/Resources'));
const Activities = lazy(() => import('./pages/Activities'));
const Wellbeing = lazy(() => import('./pages/Wellbeing'));
const Journal = lazy(() => import('./pages/Journal'));
const Calendar = lazy(() => import('./pages/Calendar'));
const Appointments = lazy(() => import('./pages/Appointments'));
const ChatInbox = lazy(() => import('./pages/ChatInbox'));
const ChatRoom = lazy(() => import('./pages/ChatRoom'));
const NotFound = lazy(() => import('./pages/NotFound'));
const LegalPage = lazy(() => import('./pages/LegalPage'));
const ForgotPassword = lazy(() => import('./pages/ForgotPassword'));
const VerifyEmail = lazy(() => import('./pages/VerifyEmail'));
const ResetPassword = lazy(() => import('./pages/ResetPassword'));
import { PageSkeleton } from './components/Skeleton';
import ErrorBoundary from './components/ErrorBoundary';
import RouteFocus from './components/RouteFocus';


const homeFor = (role) => (role === 'admin' ? '/admin-dashboard' : role === 'therapist' ? '/therapist-dashboard' : '/home');

// Sends signed-out visitors to /login and visitors with the wrong role to their own home page.
const ProtectedRoute = ({ children, allowedRoles, allowUser }) => {
  const { token, user, initializing } = useContext(AuthContext);
  if (!token) return <Navigate to="/login" replace />;
  if (initializing) return <PageSkeleton />;
  if (!user) return <Navigate to="/login" replace />;
  if (allowedRoles && !allowedRoles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />;
  if (allowUser && !allowUser(user)) return <Navigate to={homeFor(user.role)} replace />;
  return <><DesktopThemeToggle /><EmergencyHelp />{children}</>;
};

function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <Router>
          <PlayerProvider>
          <RouteFocus />
          <ErrorBoundary>
          <Suspense fallback={<PageSkeleton />}>
          <Routes>
          {/* PUBLIC ROUTES */}
          <Route path="/" element={<Login />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/terms" element={<LegalPage kind="terms" />} />
          <Route path="/privacy" element={<LegalPage kind="privacy" />} />

          {/* AUTHENTICATED ROUTES */}
          <Route path="/onboarding" element={<ProtectedRoute><OnboardingName /></ProtectedRoute>} />
          <Route path="/welcome" element={<ProtectedRoute><WelcomeScreen /></ProtectedRoute>} />
          <Route path="/home" element={<ProtectedRoute><Home /></ProtectedRoute>} />
          <Route path="/tua" element={<ProtectedRoute><Tua /></ProtectedRoute>} />
          <Route path="/support" element={<ProtectedRoute><FindSupport /></ProtectedRoute>} />
          <Route path="/therapist/:id" element={<ProtectedRoute><TherapistProfile /></ProtectedRoute>} />
          <Route path="/therapist-dashboard" element={<ProtectedRoute allowedRoles={['therapist']}><TherapistDashboard /></ProtectedRoute>} />
          <Route path="/admin-dashboard" element={<ProtectedRoute allowedRoles={['admin']}><AdminDashboard /></ProtectedRoute>} />
          <Route path="/admin-resources" element={<ProtectedRoute allowedRoles={['admin']}><AdminResources /></ProtectedRoute>} />
          <Route path="/admin-activities" element={<ProtectedRoute allowedRoles={['admin']}><AdminActivities /></ProtectedRoute>} />
          <Route path="/admin-no-shows" element={<ProtectedRoute allowedRoles={['admin']}><AdminNoShows /></ProtectedRoute>} />
          <Route path="/admin-payments" element={<ProtectedRoute allowedRoles={['admin']}><AdminPayments /></ProtectedRoute>} />
          <Route path="/admin-users" element={<ProtectedRoute allowedRoles={['admin']}><AdminUsers /></ProtectedRoute>} />
          <Route path="/admin-reports" element={<ProtectedRoute allowedRoles={['admin']}><AdminReports /></ProtectedRoute>} />
          <Route path="/insights" element={<ProtectedRoute allowedRoles={['therapist']}><Insights /></ProtectedRoute>} />
          <Route path="/earnings" element={<ProtectedRoute allowedRoles={['therapist']} allowUser={(user) => user.therapist_type !== 'school_counsellor'}><Earnings /></ProtectedRoute>} />
          <Route path="/settings" element={<ProtectedRoute><Settings /></ProtectedRoute>} />
          <Route path="/resources" element={<ProtectedRoute><Resources /></ProtectedRoute>} />
          <Route path="/activities" element={<ProtectedRoute><Activities /></ProtectedRoute>} />
          <Route path="/wellbeing" element={<ProtectedRoute><Wellbeing /></ProtectedRoute>} />
          <Route path="/journal" element={<ProtectedRoute allowedRoles={['student']}><Journal /></ProtectedRoute>} />
          <Route path="/appointments" element={<ProtectedRoute allowedRoles={['student']}><Appointments /></ProtectedRoute>} />
          <Route path="/calendar" element={<ProtectedRoute allowedRoles={['student']}><Calendar /></ProtectedRoute>} />
          <Route path="/chats" element={<ProtectedRoute><ChatInbox /></ProtectedRoute>} />
          <Route path="/therapist-chats" element={<ProtectedRoute><ChatInbox /></ProtectedRoute>} />
          <Route path="/chat/:id" element={<ProtectedRoute><ChatRoom /></ProtectedRoute>} />
          <Route path="*" element={<NotFound />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/verify-email" element={<VerifyEmail />} />
          <Route path="/reset-password/:uid/:token" element={<ResetPassword />} />


        </Routes>
          </Suspense>
          </ErrorBoundary>
          </PlayerProvider>
      </Router>
      <Analytics />
    </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
