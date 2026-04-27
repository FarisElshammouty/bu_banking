import React, { useEffect, useState } from 'react';
import { ShieldCheck, ShieldAlert, KeyRound, Copy, CheckCircle2, AlertTriangle } from 'lucide-react';
import { twoFactorAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';

const SecuritySettingsPage = () => {
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState(null);
  const [enrollment, setEnrollment] = useState(null); // { secret, qr_code, provisioning_uri }
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [backupCodes, setBackupCodes] = useState(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [working, setWorking] = useState(false);

  const loadStatus = async () => {
    setLoading(true);
    try {
      const { data } = await twoFactorAPI.status();
      setStatus(data);
    } catch (_) {
      setStatus({ totp_enabled: false });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadStatus();
  }, []);

  const handleEnroll = async () => {
    setError(''); setSuccess('');
    setWorking(true);
    try {
      const { data } = await twoFactorAPI.enroll();
      setEnrollment(data);
    } catch (e) {
      setError('Failed to start 2FA enrollment.');
    } finally {
      setWorking(false);
    }
  };

  const handleVerify = async (e) => {
    e.preventDefault();
    setError(''); setSuccess('');
    setWorking(true);
    try {
      const { data } = await twoFactorAPI.verify(code);
      setBackupCodes(data.backup_codes);
      setEnrollment(null);
      setCode('');
      setSuccess(data.message || '2FA enabled.');
      await loadStatus();
    } catch (e) {
      setError(e.response?.data?.detail || 'Verification failed.');
    } finally {
      setWorking(false);
    }
  };

  const handleDisable = async (e) => {
    e.preventDefault();
    setError(''); setSuccess('');
    setWorking(true);
    try {
      const { data } = await twoFactorAPI.disable(password, code);
      setSuccess(data.message || '2FA disabled.');
      setPassword(''); setCode('');
      await loadStatus();
    } catch (e) {
      setError(e.response?.data?.detail || 'Could not disable 2FA.');
    } finally {
      setWorking(false);
    }
  };

  const copyCodes = () => {
    if (!backupCodes) return;
    navigator.clipboard.writeText(backupCodes.join('\n'));
    setSuccess('Backup codes copied to clipboard.');
  };

  if (loading) return <SkeletonDashboard />;

  const enabled = status?.totp_enabled;

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <h1>
            <ShieldCheck size={22} style={{ verticalAlign: 'middle', marginRight: 8 }} />
            Security Settings
          </h1>
          <p className="page-subtitle">Protect your account with two-factor authentication.</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {success && <div className="alert alert-success">{success}</div>}

      <div className="card" style={{ padding: 24 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16 }}>
          {enabled
            ? <ShieldCheck size={28} color="#2ecc71" />
            : <ShieldAlert size={28} color="#f39c12" />}
          <div>
            <h2 style={{ margin: 0 }}>Two-Factor Authentication</h2>
            <div style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
              {enabled
                ? `Enabled. ${status?.backup_codes_remaining ?? 0} backup codes remaining.`
                : 'Off. Turn on 2FA to add an extra layer of protection.'}
            </div>
          </div>
        </div>

        {!enabled && !enrollment && (
          <button className="btn btn-primary" onClick={handleEnroll} disabled={working}>
            <KeyRound size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Enable 2FA
          </button>
        )}

        {!enabled && enrollment && (
          <div>
            <p style={{ fontSize: 14, color: 'var(--text-secondary)' }}>
              1. Scan this QR code with Google Authenticator, Authy, or 1Password.
            </p>
            <div style={{ textAlign: 'center', margin: '16px 0' }}>
              <img
                src={enrollment.qr_code}
                alt="TOTP QR"
                style={{ width: 200, height: 200, borderRadius: 8, background: '#fff', padding: 8 }}
              />
            </div>
            <div style={{ fontFamily: 'monospace', fontSize: 12, color: 'var(--text-secondary)', textAlign: 'center' }}>
              Or enter this secret manually: <strong>{enrollment.secret}</strong>
            </div>

            <form onSubmit={handleVerify} style={{ marginTop: 16 }}>
              <div className="form-group">
                <label>2. Enter the 6-digit code from your app</label>
                <input
                  type="text"
                  value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\s+/g, ''))}
                  maxLength={6}
                  placeholder="123456"
                  required
                />
              </div>
              <button type="submit" className="btn btn-primary" disabled={working}>
                <CheckCircle2 size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                Verify & Enable
              </button>
            </form>
          </div>
        )}

        {enabled && (
          <form onSubmit={handleDisable} style={{ marginTop: 16 }}>
            <p style={{ color: '#f39c12', fontSize: 13, display: 'flex', gap: 6 }}>
              <AlertTriangle size={14} /> Disabling 2FA weakens your account security.
            </p>
            <div className="form-group">
              <label>Current password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            <div className="form-group">
              <label>Current 6-digit code (or backup code)</label>
              <input
                type="text"
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\s+/g, ''))}
                required
              />
            </div>
            <button type="submit" className="btn btn-danger" disabled={working}>
              Disable 2FA
            </button>
          </form>
        )}
      </div>

      {backupCodes && (
        <div className="card" style={{ padding: 24, marginTop: 16, borderColor: '#f39c12' }}>
          <h2 style={{ marginTop: 0 }}>
            <AlertTriangle size={18} style={{ verticalAlign: 'middle', marginRight: 8, color: '#f39c12' }} />
            Save your backup codes
          </h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
            Store these somewhere safe. Each code can be used once to sign in if you lose access to your authenticator.
          </p>
          <div
            style={{
              background: 'rgba(0,0,0,0.3)',
              padding: 16,
              borderRadius: 8,
              fontFamily: 'monospace',
              fontSize: 14,
              display: 'grid',
              gridTemplateColumns: 'repeat(2, 1fr)',
              gap: 8,
              margin: '12px 0',
            }}
          >
            {backupCodes.map((c) => <div key={c}>{c}</div>)}
          </div>
          <button className="btn btn-secondary" onClick={copyCodes}>
            <Copy size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Copy all codes
          </button>
        </div>
      )}
    </div>
  );
};

export default SecuritySettingsPage;
