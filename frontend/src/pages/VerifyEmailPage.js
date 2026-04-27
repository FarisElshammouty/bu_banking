import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { authAPI } from '../services/api';
import { CheckCircle, AlertCircle, Loader2 } from 'lucide-react';

/**
 * Landing page for the verification email link. The token is in the
 * URL query string; we POST it on mount and show one of three states:
 * loading, success, or failure (with a CTA to request a new link if
 * the user is signed in).
 */
const VerifyEmailPage = () => {
  const [searchParams] = useSearchParams();
  const token = searchParams.get('token') || '';

  const [state, setState] = useState('loading'); // loading | success | error
  const [message, setMessage] = useState('');

  useEffect(() => {
    let cancelled = false;
    const run = async () => {
      if (!token) {
        if (!cancelled) {
          setState('error');
          setMessage('Missing verification token.');
        }
        return;
      }
      try {
        await authAPI.confirmEmailVerification(token);
        if (!cancelled) setState('success');
      } catch (err) {
        if (!cancelled) {
          setState('error');
          setMessage(
            err.response?.data?.detail
            || 'This verification link is invalid or has expired.',
          );
        }
      }
    };
    run();
    return () => { cancelled = true; };
  }, [token]);

  return (
    <div className="auth-container">
      <div className="auth-card" style={{ textAlign: 'center' }}>
        {state === 'loading' && (
          <>
            <Loader2 size={28} className="spinner" />
            <h1 style={{ marginTop: 12 }}>Verifying your email…</h1>
          </>
        )}
        {state === 'success' && (
          <>
            <CheckCircle size={28} style={{ color: 'var(--accent-green)' }} />
            <h1 style={{ marginTop: 12 }}>Email verified</h1>
            <p style={{ marginTop: 8, color: 'var(--text-muted)' }}>
              Thanks — your account is now fully activated.
            </p>
            <Link to="/dashboard" className="btn btn-primary" style={{ marginTop: 16 }}>
              Go to dashboard
            </Link>
          </>
        )}
        {state === 'error' && (
          <>
            <AlertCircle size={28} style={{ color: '#E74C3C' }} />
            <h1 style={{ marginTop: 12 }}>Verification failed</h1>
            <p style={{ marginTop: 8, color: 'var(--text-muted)' }}>{message}</p>
            <Link to="/dashboard" className="btn btn-secondary" style={{ marginTop: 16 }}>
              Go to dashboard
            </Link>
          </>
        )}
      </div>
    </div>
  );
};

export default VerifyEmailPage;
