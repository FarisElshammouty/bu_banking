import React, { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { Shield, Mail, Lock, KeyRound, CheckCircle } from 'lucide-react';

const LoginPage = () => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [otp, setOtp] = useState('');
  const [otpStep, setOtpStep] = useState(false);
  const [localError, setLocalError] = useState('');
  const { login, loading, error } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  // Pulled from <Navigate state={...}> after a successful password reset.
  const passwordResetSuccess = location.state?.passwordResetSuccess;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLocalError('');
    try {
      await login(email, password, otpStep ? otp : undefined);
      navigate('/dashboard');
    } catch (err) {
      if (err.otpRequired) {
        setOtpStep(true);
        if (otpStep) {
          setLocalError(err.message);
        }
      } else {
        setLocalError(err.message || '');
      }
    }
  };

  const displayError = localError || error;

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-logo">
          <h1><Shield size={28} /> Chase<span>Guard</span></h1>
          <p>Intelligent Banking Platform</p>
        </div>

        {passwordResetSuccess && !displayError && (
          <div className="alert alert-success" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <CheckCircle size={14} />
            Password updated. Please sign in with your new password.
          </div>
        )}
        {displayError && <div className="alert alert-error">{displayError}</div>}

        <form onSubmit={handleSubmit}>
          {!otpStep && (
            <>
              <div className="form-group">
                <label><Mail size={14} /> Email Address</label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  required
                />
              </div>
              <div className="form-group">
                <label><Lock size={14} /> Password</label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  required
                />
              </div>
            </>
          )}

          {otpStep && (
            <div className="form-group">
              <label><KeyRound size={14} /> Authentication Code</label>
              <input
                type="text"
                value={otp}
                onChange={(e) => setOtp(e.target.value.replace(/\s+/g, ''))}
                placeholder="6-digit code from your authenticator"
                autoFocus
                required
                maxLength={16}
              />
              <small style={{ color: 'var(--text-secondary)', fontSize: 12 }}>
                Enter a code from your authenticator app or a backup code.
              </small>
            </div>
          )}

          <button
            type="submit"
            className={`btn btn-primary${loading ? ' btn-loading' : ''}`}
            disabled={loading}
          >
            {loading ? 'Signing in' : otpStep ? 'Verify & Sign In' : 'Sign In'}
          </button>

          {otpStep && (
            <button
              type="button"
              className="btn btn-secondary"
              style={{ marginTop: 8 }}
              onClick={() => { setOtpStep(false); setOtp(''); setLocalError(''); }}
            >
              Back
            </button>
          )}
        </form>

        <div className="auth-link" style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <span>Don't have an account? <Link to="/register">Register</Link></span>
          <Link to="/forgot-password">Forgot password?</Link>
        </div>
      </div>
    </div>
  );
};

export default LoginPage;
