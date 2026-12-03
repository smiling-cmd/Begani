import { useContext, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import axios from 'axios';
import { ArrowRight, LoaderCircle, Mail, MailCheck } from 'lucide-react';
import { AuthContext } from '../context/AuthContext';
import { API_BASE_URL } from '../api';
import AuthLayout, { AuthField } from '../components/AuthLayout';
import { homeAfterLogin } from '../utils/authRouting';

const COOLDOWN_SECONDS = 60;

export default function VerifyEmail() {
  const { login } = useContext(AuthContext);
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState(location.state?.email || '');
  const askEmail = !location.state?.email;
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState(location.state?.emailSent === false ? 'We could not send the email just now. Tap “Send a new code”.' : '');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(location.state?.email ? COOLDOWN_SECONDS : 0);
  const askedAtStart = useRef(false);

  useEffect(() => {
    if (secondsLeft <= 0) return undefined;
    const timer = setTimeout(() => setSecondsLeft((value) => value - 1), 1000);
    return () => clearTimeout(timer);
  }, [secondsLeft]);

  const requestCode = async (address) => {
    try {
      await axios.post(`${API_BASE_URL}/api/auth/resend-code/`, { email: address });
      setNotice(`If ${address} is waiting to be confirmed, a new code is on its way.`);
      setSecondsLeft(COOLDOWN_SECONDS);
    } catch (requestError) {
      setError(requestError.response?.status === 429
        ? 'Too many tries. Please wait a little while and try again.'
        : 'We could not send a code right now. Please try again.');
    }
  };

  useEffect(() => {
    // Arriving from the login page: the person never got to enter a code, so send a fresh one.
    if (location.state?.sendNow && location.state?.email && !askedAtStart.current) {
      askedAtStart.current = true;
      // oxlint-disable-next-line react/set-state-in-effect
      void requestCode(location.state.email);
    }
  }, [location.state]);

  const submit = async (value) => {
    if (isSubmitting) return;
    setError('');
    setIsSubmitting(true);
    try {
      const { data: tokens } = await axios.post(`${API_BASE_URL}/api/auth/verify-email/`, { email: email.trim(), code: value });
      const { data: profile } = await axios.get(`${API_BASE_URL}/api/auth/me/`, {
        headers: { Authorization: `Bearer ${tokens.access}` },
      });
      login(tokens.access, profile, tokens.refresh);
      navigate(profile.role === 'student' ? '/onboarding' : homeAfterLogin(profile), { replace: true });
    } catch (requestError) {
      setCode('');
      setError(requestError.response?.status === 429
        ? 'Too many tries. Please wait a little while and try again.'
        : requestError.response?.data?.detail || 'We could not check that code. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleChange = (event) => {
    const digits = event.target.value.replace(/\D/g, '').slice(0, 6);
    setCode(digits);
    setError('');
    if (digits.length === 6 && email.trim()) void submit(digits);
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    if (!email.trim()) { setError('Enter the email address you signed up with.'); return; }
    if (code.length !== 6) { setError('Enter the 6-digit code from your email.'); return; }
    void submit(code);
  };

  return (
    <AuthLayout align="center" label="Confirm your email" switchText="Wrong address?" switchLabel="Start again" switchTo="/register">
      <div className="auth-header-block">
        <h1 className="auth-card-title">Check your email</h1>
        <p className="auth-lede">
          <span className="auth-accent-pill" aria-hidden="true" />
          <span>{askEmail ? 'Enter your email and the 6-digit code we sent.' : <>We sent a 6-digit code to <b>{email}</b>. It lasts 10 minutes.</>}</span>
        </p>
      </div>

      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        {askEmail && (
          <AuthField
            label="Email address"
            icon={<Mail size={18} />}
            id="verify-email-address"
            type="email"
            autoComplete="email"
            inputMode="email"
            value={email}
            onChange={(event) => { setEmail(event.target.value); setError(''); }}
            placeholder="you@university.ac.ke"
            required
          />
        )}

        <AuthField
          label="Verification code"
          icon={<MailCheck size={18} />}
          id="verify-code"
          type="text"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]*"
          maxLength={6}
          value={code}
          onChange={handleChange}
          placeholder="123456"
          autoFocus={!askEmail}
          required
        />

        {notice && <p className="auth-message auth-message--notice" role="status">{notice}</p>}
        {error && <p className="auth-message auth-message--error" role="alert">{error}</p>}

        <button className="auth-submit" type="submit" disabled={isSubmitting} aria-busy={isSubmitting}>
          {isSubmitting ? (
            <>
              <span>Checking…</span>
              <LoaderCircle className="auth-spin" size={19} aria-hidden="true" />
            </>
          ) : (
            <>
              <ArrowRight size={18} aria-hidden="true" />
              <span>Confirm email</span>
            </>
          )}
        </button>
      </form>

      <p className="auth-foot">
        Did not get it? Check spam, or{' '}
        <button
          className="auth-inline-link"
          type="button"
          disabled={secondsLeft > 0 || !email.trim()}
          onClick={() => { setError(''); void requestCode(email.trim()); }}
        >
          {secondsLeft > 0 ? `send a new code in ${secondsLeft}s` : 'send a new code'}
        </button>
      </p>
      <p className="auth-foot">
        Back to <Link to="/login">Sign in</Link>
      </p>
    </AuthLayout>
  );
}
