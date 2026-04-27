import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { authAPI } from '../services/api';
import { Mail, ArrowLeft } from 'lucide-react';

/**
 * Step 1 of the password reset flow: ask the user for their email.
 *
 * The backend always returns 202 (regardless of whether the email
 * matches a real account) to prevent account enumeration. We mirror
 * that here in the UI — the success message is identical for known
 * and unknown emails.
 */
const ForgotPasswordPage = () => {
  const [email, setEmail] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      await authAPI.requestPasswordReset(email);
      setSubmitted(true);
    } catch (err) {
      // Even on a network error we want a friendly message — the
      // server never returns a 4xx for this endpoint, so anything
      // here means something genuinely went wrong.
      setError('Could not reach the server. Please try again in a moment.');
    } finally {
      setLoading(false);
    }
  };

  if (submitted) {
    return (
      <div className="auth-container">
        <div className="auth-card">
          <h1><Mail size={20} /> Check your inbox</h1>
          <p style={{ marginTop: 12, color: 'var(--text-muted)', lineHeight: 1.6 }}>
            If <strong>{email}</strong> is registered with ChaseGuard, a
            password reset link is on its way. The link expires in 1 hour.
          </p>
          <p style={{ marginTop: 12, color: 'var(--text-muted)', fontSize: 13 }}>
            Didn't get it? Check spam, or try requesting again in a minute.
          </p>
          <Link to="/login" className="btn btn-secondary" style={{ marginTop: 16 }}>
            <ArrowLeft size={14} /> Back to login
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-container">
      <div className="auth-card">
        <h1>Reset your password</h1>
        <p style={{ marginTop: 8, color: 'var(--text-muted)', fontSize: 14 }}>
          Enter the email address on your account and we'll send you a
          link to choose a new password.
        </p>

        {error && <div className="alert alert-error" style={{ marginTop: 12 }}>{error}</div>}

        <form onSubmit={handleSubmit} style={{ marginTop: 16 }}>
          <div className="form-group">
            <label htmlFor="email">Email address</label>
            <input
              id="email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              autoFocus
              autoComplete="email"
            />
          </div>

          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading || !email}
            style={{ width: '100%' }}
          >
            {loading ? 'Sending…' : 'Send reset link'}
          </button>
        </form>

        <Link to="/login" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, marginTop: 16, fontSize: 13, color: 'var(--text-muted)' }}>
          <ArrowLeft size={14} /> Back to login
        </Link>
      </div>
    </div>
  );
};

export default ForgotPasswordPage;
