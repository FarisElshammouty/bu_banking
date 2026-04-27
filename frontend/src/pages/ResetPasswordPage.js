import React, { useState, useEffect } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { authAPI } from '../services/api';
import { CheckCircle, AlertCircle } from 'lucide-react';

/**
 * Step 2 of the password reset flow. The user lands here from the
 * email link with `?token=...` in the URL. We:
 *
 *  1. Pull the token out of the query string (no localStorage — the
 *     token must die with the tab).
 *  2. Show two password fields with a confirmation match.
 *  3. POST to /auth/password/reset/confirm/. On success, redirect to
 *     /login with a success banner; on failure, show the error and
 *     let them request a new link.
 */
const ResetPasswordPage = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const token = searchParams.get('token') || '';

  const [pw1, setPw1] = useState('');
  const [pw2, setPw2] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);

  // If the user landed here without a token there's nothing to do.
  useEffect(() => {
    if (!token) setError('Missing reset token. Please request a new reset link.');
  }, [token]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    if (pw1 !== pw2) {
      setError('Passwords do not match.');
      return;
    }
    if (pw1.length < 10) {
      // Backend enforces too, but a friendlier client-side check
      // saves a round-trip and a confusing serializer error.
      setError('Password must be at least 10 characters long.');
      return;
    }

    setLoading(true);
    try {
      await authAPI.confirmPasswordReset({
        token,
        newPassword: pw1,
        newPasswordConfirm: pw2,
      });
      setSuccess(true);
      // Auto-redirect after a moment so the user sees the success state.
      setTimeout(() => navigate('/login', {
        state: { passwordResetSuccess: true },
      }), 1800);
    } catch (err) {
      const detail = err.response?.data?.detail
        || (err.response?.data?.new_password || []).join(' ')
        || 'Could not reset your password. The link may have expired.';
      setError(detail);
    } finally {
      setLoading(false);
    }
  };

  if (success) {
    return (
      <div className="auth-container">
        <div className="auth-card">
          <h1 style={{ color: 'var(--accent-green)' }}>
            <CheckCircle size={20} /> Password updated
          </h1>
          <p style={{ marginTop: 12, color: 'var(--text-muted)' }}>
            Redirecting you to login…
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-container">
      <div className="auth-card">
        <h1>Choose a new password</h1>
        <p style={{ marginTop: 8, color: 'var(--text-muted)', fontSize: 14 }}>
          At least 10 characters with upper, lower, digit, and special.
        </p>

        {error && (
          <div className="alert alert-error" style={{ marginTop: 12 }}>
            <AlertCircle size={14} /> {error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ marginTop: 16 }}>
          <div className="form-group">
            <label htmlFor="pw1">New password</label>
            <input
              id="pw1"
              type="password"
              value={pw1}
              onChange={(e) => setPw1(e.target.value)}
              required
              autoFocus
              autoComplete="new-password"
              disabled={!token}
            />
          </div>
          <div className="form-group">
            <label htmlFor="pw2">Confirm new password</label>
            <input
              id="pw2"
              type="password"
              value={pw2}
              onChange={(e) => setPw2(e.target.value)}
              required
              autoComplete="new-password"
              disabled={!token}
            />
          </div>

          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading || !token || !pw1 || !pw2}
            style={{ width: '100%' }}
          >
            {loading ? 'Updating…' : 'Set new password'}
          </button>
        </form>

        {!token && (
          <Link to="/forgot-password" style={{ marginTop: 16, display: 'block', textAlign: 'center', fontSize: 13 }}>
            Request a new reset link
          </Link>
        )}
      </div>
    </div>
  );
};

export default ResetPasswordPage;
