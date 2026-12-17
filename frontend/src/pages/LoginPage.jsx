import { useEffect, useId, useRef, useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { AlertCircle, Eye, EyeOff, Lock, ShieldCheck } from 'lucide-react';
import SentioMark from '../assets/SentioMark.jsx';
import { useAuth } from '../hooks/useAuth.js';
import { formatApiError } from '../utils/errors.js';
import './LoginPage.css';

const DEMO_ACCOUNTS = [
  {
    id: 'coordinator',
    roleLabel: 'Wellbeing Coordinator (Full access)',
    username: (import.meta.env?.VITE_DEMO_COORDINATOR_USERNAME || '').trim(),
    password: import.meta.env?.VITE_DEMO_COORDINATOR_PASSWORD || '',
  },
  {
    id: 'reviewer',
    roleLabel: 'Event Reviewer (Read-only)',
    username: (import.meta.env?.VITE_DEMO_REVIEWER_USERNAME || '').trim(),
    password: import.meta.env?.VITE_DEMO_REVIEWER_PASSWORD || '',
  },
].filter((acc) => acc.username && acc.password);

export default function LoginPage() {
  const { isAuthenticated, status, login, sessionNotice, clearSessionNotice } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [touched, setTouched] = useState({ username: false, password: false });
  const [submitted, setSubmitted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [demoSigningInId, setDemoSigningInId] = useState(null);
  const [serverError, setServerError] = useState('');

  const usernameId = useId();
  const passwordId = useId();
  const usernameErrId = useId();
  const passwordErrId = useId();
  const usernameRef = useRef(null);
  const passwordRef = useRef(null);

  const destination = location.state?.from?.pathname || '/overview';

  useEffect(() => {
    if (status === 'unauthenticated') {
      usernameRef.current?.focus();
    }
  }, [status]);

  if (isAuthenticated) {
    return <Navigate to={destination} replace />;
  }

  const trimmedUsername = username.trim();
  const usernameInvalid =
    (touched.username || submitted) && trimmedUsername.length < 2;
  const passwordInvalid =
    (touched.password || submitted) && password.length === 0;

  const handleSubmit = async (event) => {
    event.preventDefault();
    setSubmitted(true);
    setServerError('');
    clearSessionNotice();

    if (trimmedUsername.length < 2) {
      usernameRef.current?.focus();
      return;
    }
    if (password.length === 0) {
      passwordRef.current?.focus();
      return;
    }

    setSubmitting(true);
    try {
      await login({ username: trimmedUsername, password });
      navigate(destination, { replace: true });
    } catch (err) {
      setServerError(formatApiError(err, 'Unable to sign in. Please check your credentials.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemoLogin = async (acc) => {
    setServerError('');
    clearSessionNotice();
    setSubmitted(false);
    setTouched({ username: false, password: false });
    setSubmitting(true);
    setDemoSigningInId(acc.id);
    try {
      await login({ username: acc.username, password: acc.password });
      navigate(destination, { replace: true });
    } catch (err) {
      setServerError(formatApiError(err, 'Unable to sign in with prototype account.'));
    } finally {
      setSubmitting(false);
      setDemoSigningInId(null);
    }
  };

  return (
    <main className="login-page">
      <section className="card login-card" aria-labelledby="login-heading">
        <div className="login-header">
          <div className="login-brand">
            <SentioMark size={34} />
            <div>
              <h1 id="login-heading" className="login-title">
                Sentio
              </h1>
              <p className="login-tagline">Recognize earlier. Respond better.</p>
            </div>
          </div>
          <p className="login-subtitle">
            University Wellbeing Coordinator Sign-In
          </p>
        </div>

        {sessionNotice && !serverError && (
          <div className="login-alert login-alert-notice" role="status" aria-live="polite">
            <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <span>{sessionNotice}</span>
          </div>
        )}

        {serverError && (
          <div className="login-alert login-alert-error" role="alert">
            <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <span>{serverError}</span>
          </div>
        )}

        <form className="login-form" onSubmit={handleSubmit} noValidate>
          <div className="form-field">
            <label htmlFor={usernameId} className="form-label">
              Username
            </label>
            <input
              ref={usernameRef}
              id={usernameId}
              name="username"
              type="text"
              className="form-input"
              autoComplete="username"
              spellCheck="false"
              autoCapitalize="none"
              enterKeyHint="next"
              required
              minLength={2}
              value={username}
              onChange={(e) => {
                setUsername(e.target.value);
                if (serverError) setServerError('');
              }}
              onBlur={() => setTouched((prev) => ({ ...prev, username: true }))}
              aria-invalid={usernameInvalid ? 'true' : 'false'}
              aria-describedby={usernameInvalid ? usernameErrId : undefined}
              disabled={submitting}
            />
            {usernameInvalid && (
              <p id={usernameErrId} className="field-error">
                Enter your coordinator username (at least 2 characters).
              </p>
            )}
          </div>

          <div className="form-field">
            <label htmlFor={passwordId} className="form-label">
              Password
            </label>
            <div className="input-wrapper">
              <input
                ref={passwordRef}
                id={passwordId}
                name="password"
                type={showPassword ? 'text' : 'password'}
                className="form-input form-input-password"
                autoComplete="current-password"
                enterKeyHint="done"
                required
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (serverError) setServerError('');
                }}
                onBlur={() => setTouched((prev) => ({ ...prev, password: true }))}
                aria-invalid={passwordInvalid ? 'true' : 'false'}
                aria-describedby={passwordInvalid ? passwordErrId : undefined}
                disabled={submitting}
              />
              <button
                type="button"
                className="password-toggle"
                aria-pressed={showPassword}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                onClick={() => setShowPassword((prev) => !prev)}
                disabled={submitting}
              >
                {showPassword ? (
                  <EyeOff size={16} aria-hidden="true" />
                ) : (
                  <Eye size={16} aria-hidden="true" />
                )}
              </button>
            </div>
            {passwordInvalid && (
              <p id={passwordErrId} className="field-error">
                Enter your password to sign in.
              </p>
            )}
          </div>

          <button type="submit" className="btn btn-primary login-submit" disabled={submitting}>
            <Lock size={15} aria-hidden="true" />
            <span>{submitting ? 'Signing in…' : 'Sign In'}</span>
          </button>
        </form>

        {DEMO_ACCOUNTS.length > 0 && (
          <div className="demo-credentials-box" aria-label="Prototype demo access">
            <div className="demo-credentials-header">Prototype demo access</div>
            <div className="demo-credentials-list">
              {DEMO_ACCOUNTS.map((acc) => {
                const isThisLoading = submitting && demoSigningInId === acc.id;
                return (
                  <div key={acc.id} className="demo-credential-row">
                    <div className="demo-credential-info">
                      <span className="demo-credential-role">{acc.roleLabel}</span>
                      <span className="demo-credential-values">
                        Username: <code>{acc.username}</code>
                      </span>
                    </div>
                    <button
                      type="button"
                      className="btn btn-secondary demo-fill-btn"
                      disabled={submitting}
                      onClick={() => handleDemoLogin(acc)}
                    >
                      {isThisLoading ? 'Signing in…' : 'Use'}
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        <div className="login-footer">
          <span className="badge badge-amber">
            <ShieldCheck size={13} aria-hidden="true" />
            Sandbox environment · Synthetic data
          </span>
          <span className="login-footer-note">Coordinator access only</span>
        </div>
      </section>
    </main>
  );
}
