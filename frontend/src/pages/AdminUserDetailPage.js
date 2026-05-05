import React, { useState, useEffect, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { userAPI } from '../services/api';
import { useAuth } from '../context/AuthContext';
import {
  ArrowLeft, User as UserIcon, Save, KeyRound, ShieldOff, ShieldCheck,
  LogOut, Trash2, Activity, AlertTriangle, CheckCircle2, Copy, X,
  Mail, Calendar, MapPin, Phone, Lock, Eye, EyeOff,
} from 'lucide-react';
import { formatGBP } from '../utils/money';

/**
 * AdminUserDetailPage — single-user "manage account" workspace.
 *
 * Layout:
 *   • Top: profile summary card (avatar, name, role, status chips)
 *   • Left column: editable profile fields (saves via PATCH)
 *   • Right column: action buttons (reset password, force logout,
 *     activate/deactivate, delete, etc.)
 *   • Bottom: recent audit-log activity for this user
 *
 * Every destructive action goes through a confirm modal and the
 * affected user is auto-notified (handled server-side).
 *
 * Self-mutation is blocked by the backend; the UI greys out the
 * relevant controls when `targetUser.id === currentAdmin.id` so the
 * admin doesn't waste a click.
 */
const ROLES_EDITABLE = [
  { value: 'customer', label: 'Customer' },
  { value: 'teller', label: 'Teller' },
  { value: 'compliance', label: 'Compliance Officer' },
  { value: 'admin', label: 'Admin' },
];

const ROLE_BADGE = {
  admin: 'danger',
  compliance: 'warning',
  teller: 'info',
  customer: 'success',
};

const formatDateTime = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString();
};

const AdminUserDetailPage = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user: me } = useAuth();

  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [form, setForm] = useState({});
  const [activity, setActivity] = useState([]);

  // Action-specific UI state
  const [confirmAction, setConfirmAction] = useState(null); // 'reset-set' | 'reset-email' | 'force-logout' | 'delete' | 'toggle-active'
  const [actionBusy, setActionBusy] = useState(false);
  const [revealedPassword, setRevealedPassword] = useState(null);
  const [showPassword, setShowPassword] = useState(false);

  const isSelf = me?.id === id;

  const loadUser = useCallback(async () => {
    try {
      const { data } = await userAPI.getUser(id);
      setUser(data);
      // Seed form from server data — only the editable fields.
      setForm({
        first_name: data.first_name || '',
        last_name: data.last_name || '',
        username: data.username || '',
        phone_number: data.phone_number || '',
        date_of_birth: data.date_of_birth || '',
        address_line_1: data.address_line_1 || '',
        address_line_2: data.address_line_2 || '',
        city: data.city || '',
        postcode: data.postcode || '',
        role: data.role,
        is_active: data.is_active,
        is_verified: data.is_verified,
      });
      setError('');
    } catch (err) {
      console.error('Load user failed:', err);
      setError(err.response?.data?.detail || 'Failed to load user.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  const loadActivity = useCallback(async () => {
    try {
      const { data } = await userAPI.getUserActivity(id, 20);
      setActivity(data.entries || []);
    } catch (err) {
      console.error('Activity fetch failed:', err);
    }
  }, [id]);

  useEffect(() => {
    loadUser();
    loadActivity();
  }, [loadUser, loadActivity]);

  const flashSuccess = (msg) => {
    setSuccess(msg);
    setTimeout(() => setSuccess(''), 4500);
  };

  const handleFieldChange = (field, value) => {
    setForm((f) => ({ ...f, [field]: value }));
  };

  const handleSaveProfile = async () => {
    setSaving(true);
    setError('');
    try {
      // Date can be empty string — DRF would 400; coerce to null.
      const payload = { ...form };
      if (!payload.date_of_birth) delete payload.date_of_birth;
      await userAPI.updateUser(id, payload);
      flashSuccess('Profile saved.');
      loadUser();
    } catch (err) {
      const detail = err.response?.data;
      const msg = typeof detail === 'string' ? detail
        : detail?.detail || JSON.stringify(detail);
      setError(msg || 'Failed to save.');
    } finally {
      setSaving(false);
    }
  };

  // ── Action handlers ──

  const runResetPassword = async (mode) => {
    setActionBusy(true);
    setError('');
    try {
      const { data } = await userAPI.resetUserPassword(id, mode);
      if (mode === 'set' && data.new_password) {
        setRevealedPassword(data.new_password);
      } else {
        flashSuccess(data.message || 'Reset link sent.');
      }
      setConfirmAction(null);
      loadUser();
      loadActivity();
    } catch (err) {
      setError(err.response?.data?.detail || 'Password reset failed.');
    } finally {
      setActionBusy(false);
    }
  };

  const runForceLogout = async () => {
    setActionBusy(true);
    setError('');
    try {
      const { data } = await userAPI.forceLogoutUser(id);
      flashSuccess(data.message || 'Sessions evicted.');
      setConfirmAction(null);
      loadUser();
      loadActivity();
    } catch (err) {
      setError(err.response?.data?.detail || 'Force-logout failed.');
    } finally {
      setActionBusy(false);
    }
  };

  const runToggleActive = async () => {
    setActionBusy(true);
    setError('');
    try {
      await userAPI.updateUser(id, { is_active: !user.is_active });
      flashSuccess(user.is_active ? 'Account disabled.' : 'Account re-enabled.');
      setConfirmAction(null);
      loadUser();
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to toggle status.');
    } finally {
      setActionBusy(false);
    }
  };

  const runDelete = async () => {
    setActionBusy(true);
    setError('');
    try {
      await userAPI.deleteUser(id);
      navigate('/admin/users', {
        state: { flash: `Deleted ${user.email}.` },
      });
    } catch (err) {
      const detail = err.response?.data;
      setError(detail?.detail || JSON.stringify(detail) || 'Delete failed.');
      setActionBusy(false);
    }
  };

  const copyPassword = () => {
    try {
      navigator.clipboard.writeText(revealedPassword);
      flashSuccess('Password copied to clipboard.');
    } catch (_) { /* ignore */ }
  };

  if (loading) return <div className="card empty-state"><p>Loading…</p></div>;
  if (!user) return <div className="card empty-state"><p>{error || 'User not found.'}</p></div>;

  const initials = (user.full_name || user.email)
    .split(' ').slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || '').join('') || '?';

  return (
    <div className="page-enter">
      {/* Back link */}
      <button
        onClick={() => navigate('/admin/users')}
        className="btn btn-secondary"
        style={{ width: 'auto', padding: '6px 12px', fontSize: 12, marginBottom: 14 }}
      >
        <ArrowLeft size={14} /> All users
      </button>

      {/* Header / summary */}
      <div
        className="card"
        style={{
          padding: 22,
          marginBottom: 18,
          background: 'linear-gradient(135deg, rgba(0, 212, 255, 0.06), rgba(168, 85, 247, 0.04))',
          border: '1px solid rgba(0, 212, 255, 0.18)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
          <span
            style={{
              width: 64, height: 64, borderRadius: '50%',
              background: 'var(--grad-brand)', color: '#0f172a',
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
              fontWeight: 700, fontSize: 22, flexShrink: 0,
            }}
          >
            {initials}
          </span>
          <div style={{ flex: 1, minWidth: 200 }}>
            <h1 style={{ margin: 0, fontSize: 22, fontWeight: 700 }}>
              {user.full_name || '—'}
            </h1>
            <div style={{ color: 'var(--text-muted)', fontSize: 13, marginTop: 4 }}>
              {user.email} · joined {formatDateTime(user.created_at)}
            </div>
            <div style={{ display: 'flex', gap: 6, marginTop: 8, flexWrap: 'wrap' }}>
              <span className={`badge badge-${ROLE_BADGE[user.role] || 'info'}`} style={{ textTransform: 'uppercase', letterSpacing: 0.5, fontSize: 10 }}>
                {user.role_display || user.role}
              </span>
              {!user.is_active && (
                <span className="badge badge-danger" style={{ fontSize: 10 }}>DISABLED</span>
              )}
              {user.is_verified ? (
                <span className="badge badge-success" style={{ fontSize: 10 }}>VERIFIED</span>
              ) : (
                <span className="badge badge-warning" style={{ fontSize: 10 }}>UNVERIFIED</span>
              )}
              {user.totp_enabled && (
                <span className="badge" style={{ background: 'rgba(0, 212, 255, 0.15)', color: 'var(--accent-cyan)', fontSize: 10 }}>
                  2FA ENABLED
                </span>
              )}
              {isSelf && (
                <span className="badge badge-info" style={{ fontSize: 10 }}>THIS IS YOU</span>
              )}
            </div>
          </div>
          {/* Quick stats */}
          <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap' }}>
            <Stat label="Bank accounts" value={user.bank_accounts_count ?? 0} />
            <Stat label="Total balance" value={formatGBP(user.total_balance || 0)} />
            <Stat label="Active sessions" value={user.active_sessions ?? '—'} />
            <Stat label="Last login" value={formatDateTime(user.last_login)} />
          </div>
        </div>
      </div>

      {success && (
        <div className="alert alert-success" style={{ marginBottom: 14 }}>
          <CheckCircle2 size={16} style={{ marginRight: 6 }} /> {success}
        </div>
      )}
      {error && !confirmAction && (
        <div className="alert alert-danger" style={{ marginBottom: 14 }}>
          {error}
        </div>
      )}

      {/* Revealed password — shown ONCE, big and copyable */}
      {revealedPassword && (
        <div
          className="card"
          style={{
            padding: 20, marginBottom: 18,
            background: 'linear-gradient(135deg, rgba(255, 165, 2, 0.10), rgba(0, 212, 255, 0.06))',
            border: '1px solid rgba(255, 165, 2, 0.35)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
            <KeyRound size={18} style={{ color: 'var(--accent-orange)' }} />
            <strong style={{ color: 'var(--accent-orange)' }}>New password (shown once)</strong>
            <button
              onClick={() => setRevealedPassword(null)}
              className="btn btn-secondary"
              style={{ marginLeft: 'auto', width: 28, height: 28, padding: 0 }}
              aria-label="Dismiss"
            >
              <X size={14} />
            </button>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <code
              className="num"
              style={{
                fontSize: 18, padding: '8px 14px',
                background: 'rgba(0,0,0,0.4)', borderRadius: 8,
                color: 'var(--accent-cyan)', letterSpacing: 1,
                userSelect: 'all',
                filter: showPassword ? 'none' : 'blur(6px)',
                transition: 'filter 0.18s ease',
              }}
            >
              {revealedPassword}
            </code>
            <button onClick={() => setShowPassword((s) => !s)} className="btn btn-secondary" style={{ width: 'auto', padding: '6px 10px', fontSize: 12 }}>
              {showPassword ? <EyeOff size={14} /> : <Eye size={14} />}
              {showPassword ? 'Hide' : 'Reveal'}
            </button>
            <button onClick={copyPassword} className="btn" style={{ width: 'auto', padding: '6px 10px', fontSize: 12, color: 'var(--accent-cyan)' }}>
              <Copy size={14} /> Copy
            </button>
          </div>
          <p style={{ marginTop: 10, fontSize: 12, color: 'var(--text-muted)' }}>
            This password will not be shown again. Pass it to the user securely
            (in person or over the phone) and ask them to change it on next login.
            All their sessions have already been signed out.
          </p>
        </div>
      )}

      {/* Two-column layout */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'minmax(0, 2fr) minmax(280px, 1fr)',
        gap: 18,
        alignItems: 'start',
      }}>
        {/* ── Profile editor ── */}
        <div className="card" style={{ padding: 20 }}>
          <h3 style={{ margin: '0 0 14px', fontSize: 16, fontWeight: 700, display: 'flex', alignItems: 'center', gap: 8 }}>
            <UserIcon size={16} /> Profile & permissions
          </h3>

          <FieldRow label="Email">
            <input
              type="email"
              value={user.email}
              disabled
              style={inputStyle({ disabled: true })}
            />
            <FieldHelp>Email is the login identifier and cannot be changed via this form.</FieldHelp>
          </FieldRow>

          <FieldRow label="Username">
            <input
              type="text"
              value={form.username}
              onChange={(e) => handleFieldChange('username', e.target.value)}
              style={inputStyle()}
            />
          </FieldRow>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <FieldRow label="First name">
              <input
                type="text"
                value={form.first_name}
                onChange={(e) => handleFieldChange('first_name', e.target.value)}
                style={inputStyle()}
              />
            </FieldRow>
            <FieldRow label="Last name">
              <input
                type="text"
                value={form.last_name}
                onChange={(e) => handleFieldChange('last_name', e.target.value)}
                style={inputStyle()}
              />
            </FieldRow>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <FieldRow label="Phone">
              <input
                type="tel"
                value={form.phone_number}
                onChange={(e) => handleFieldChange('phone_number', e.target.value)}
                placeholder="+44 7700 900000"
                style={inputStyle()}
              />
            </FieldRow>
            <FieldRow label="Date of birth">
              <input
                type="date"
                value={form.date_of_birth || ''}
                onChange={(e) => handleFieldChange('date_of_birth', e.target.value)}
                style={inputStyle()}
              />
            </FieldRow>
          </div>

          <FieldRow label="Address line 1">
            <input
              type="text"
              value={form.address_line_1}
              onChange={(e) => handleFieldChange('address_line_1', e.target.value)}
              style={inputStyle()}
            />
          </FieldRow>

          <FieldRow label="Address line 2">
            <input
              type="text"
              value={form.address_line_2}
              onChange={(e) => handleFieldChange('address_line_2', e.target.value)}
              style={inputStyle()}
            />
          </FieldRow>

          <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 12 }}>
            <FieldRow label="City">
              <input
                type="text"
                value={form.city}
                onChange={(e) => handleFieldChange('city', e.target.value)}
                style={inputStyle()}
              />
            </FieldRow>
            <FieldRow label="Postcode">
              <input
                type="text"
                value={form.postcode}
                onChange={(e) => handleFieldChange('postcode', e.target.value)}
                style={inputStyle()}
              />
            </FieldRow>
          </div>

          <hr style={{ margin: '16px 0', border: 'none', borderTop: '1px solid var(--glass-border)' }} />

          <FieldRow label="Role">
            <select
              value={form.role}
              onChange={(e) => handleFieldChange('role', e.target.value)}
              disabled={isSelf}
              style={inputStyle({ disabled: isSelf })}
            >
              {ROLES_EDITABLE.map((r) => (
                <option key={r.value} value={r.value}>{r.label}</option>
              ))}
            </select>
            {isSelf && <FieldHelp>You cannot change your own role.</FieldHelp>}
          </FieldRow>

          <div style={{ display: 'flex', gap: 16, marginTop: 8, flexWrap: 'wrap' }}>
            <label style={checkboxLabel}>
              <input
                type="checkbox"
                checked={form.is_verified}
                onChange={(e) => handleFieldChange('is_verified', e.target.checked)}
              />
              Email verified
            </label>
            <label style={checkboxLabel}>
              <input
                type="checkbox"
                checked={form.is_active}
                onChange={(e) => handleFieldChange('is_active', e.target.checked)}
                disabled={isSelf}
              />
              Account active {isSelf && <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>(can't disable self)</span>}
            </label>
          </div>

          <button
            onClick={handleSaveProfile}
            disabled={saving}
            className="btn btn-primary"
            style={{ width: 'auto', marginTop: 18, padding: '8px 16px' }}
          >
            <Save size={14} /> {saving ? 'Saving…' : 'Save changes'}
          </button>
        </div>

        {/* ── Action panel ── */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <ActionCard
            icon={<Lock size={16} />}
            title="Login credentials"
            body="Passwords are hashed with bcrypt and cannot be retrieved. Use one of the actions below to reset."
          >
            <ActionButton
              icon={<KeyRound size={14} />}
              label="Set new password"
              variant="primary"
              disabled={isSelf}
              onClick={() => setConfirmAction('reset-set')}
            />
            <ActionButton
              icon={<Mail size={14} />}
              label="Email reset link"
              disabled={isSelf}
              onClick={() => setConfirmAction('reset-email')}
            />
          </ActionCard>

          <ActionCard
            icon={<ShieldCheck size={16} />}
            title="Two-factor authentication"
            body={user.totp_enabled
              ? `Enabled · ${user.backup_codes_remaining} backup ${user.backup_codes_remaining === 1 ? 'code' : 'codes'} left.`
              : 'Not enabled. Ask the user to enrol from Security Settings.'}
          >
            {user.totp_enabled && (
              <Link
                to="/admin/otp"
                className="btn"
                style={{
                  padding: '7px 10px', fontSize: 12,
                  background: 'rgba(0, 212, 255, 0.08)',
                  color: 'var(--accent-cyan)',
                  border: '1px solid rgba(0, 212, 255, 0.35)',
                  borderRadius: 8,
                  textDecoration: 'none',
                  justifyContent: 'flex-start',
                  fontWeight: 600,
                }}
              >
                <ShieldOff size={14} /> Open OTP override console
              </Link>
            )}
          </ActionCard>

          <ActionCard
            icon={<LogOut size={16} />}
            title="Sessions"
            body={`${user.active_sessions ?? 0} active refresh ${user.active_sessions === 1 ? 'token' : 'tokens'}.`}
          >
            <ActionButton
              icon={<LogOut size={14} />}
              label="Force logout all"
              disabled={isSelf || (user.active_sessions ?? 0) === 0}
              onClick={() => setConfirmAction('force-logout')}
            />
          </ActionCard>

          <ActionCard
            icon={<AlertTriangle size={16} />}
            title="Danger zone"
            body="Disabling stops the user from logging in but preserves their data. Deleting is permanent and cascades to bank accounts and transactions."
            danger
          >
            <ActionButton
              icon={user.is_active ? <ShieldOff size={14} /> : <ShieldCheck size={14} />}
              label={user.is_active ? 'Disable account' : 'Re-enable account'}
              disabled={isSelf}
              onClick={() => setConfirmAction('toggle-active')}
            />
            <ActionButton
              icon={<Trash2 size={14} />}
              label="Delete permanently"
              variant="danger"
              disabled={isSelf}
              onClick={() => setConfirmAction('delete')}
            />
          </ActionCard>
        </div>
      </div>

      {/* ── Recent activity ── */}
      <div className="card" style={{ padding: 20, marginTop: 18 }}>
        <h3 style={{ margin: '0 0 14px', fontSize: 16, fontWeight: 700, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Activity size={16} /> Recent activity
          <span style={{ marginLeft: 'auto', fontSize: 12, fontWeight: 400, color: 'var(--text-muted)' }}>
            Last {activity.length} entries
          </span>
        </h3>
        {activity.length === 0 ? (
          <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>No recent activity.</p>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="table" style={{ marginBottom: 0 }}>
              <thead>
                <tr>
                  <th>When</th>
                  <th>Action</th>
                  <th>Resource</th>
                  <th>Method</th>
                  <th style={{ textAlign: 'right' }}>Status</th>
                  <th>IP</th>
                </tr>
              </thead>
              <tbody>
                {activity.map((e) => (
                  <tr key={e.id}>
                    <td style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                      {formatDateTime(e.timestamp)}
                    </td>
                    <td>
                      <span className="badge badge-info" style={{ fontSize: 10, textTransform: 'uppercase' }}>
                        {e.action}
                      </span>
                    </td>
                    <td style={{ fontSize: 12, fontFamily: 'var(--font-mono)' }}>{e.resource}</td>
                    <td style={{ fontSize: 12, color: 'var(--text-muted)' }}>{e.http_method}</td>
                    <td style={{ textAlign: 'right' }}>
                      <span style={{
                        color: e.status_code >= 400 ? 'var(--accent-red)'
                          : e.status_code >= 300 ? 'var(--accent-orange)'
                          : 'var(--accent-green)',
                        fontWeight: 600, fontSize: 12,
                      }}>
                        {e.status_code || '—'}
                      </span>
                    </td>
                    <td style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                      {e.ip_address || '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* ── Confirm modals ── */}
      {confirmAction && (
        <ConfirmModal
          action={confirmAction}
          user={user}
          busy={actionBusy}
          error={error}
          onCancel={() => { setConfirmAction(null); setError(''); }}
          onConfirm={() => {
            if (confirmAction === 'reset-set') runResetPassword('set');
            else if (confirmAction === 'reset-email') runResetPassword('email');
            else if (confirmAction === 'force-logout') runForceLogout();
            else if (confirmAction === 'toggle-active') runToggleActive();
            else if (confirmAction === 'delete') runDelete();
          }}
        />
      )}
    </div>
  );
};

// ── Sub-components ──

const Stat = ({ label, value }) => (
  <div style={{ minWidth: 90 }}>
    <div style={{ fontSize: 10, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
      {label}
    </div>
    <div className="num" style={{ fontSize: 16, fontWeight: 700, color: 'var(--text-primary)', marginTop: 2 }}>
      {value}
    </div>
  </div>
);

const FieldRow = ({ label, children }) => (
  <div style={{ marginBottom: 12 }}>
    <label style={{
      display: 'block', fontSize: 11, color: 'var(--text-muted)',
      textTransform: 'uppercase', letterSpacing: 0.8, marginBottom: 4,
    }}>
      {label}
    </label>
    {children}
  </div>
);

const FieldHelp = ({ children }) => (
  <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>
    {children}
  </div>
);

const inputStyle = ({ disabled = false } = {}) => ({
  width: '100%',
  padding: '8px 10px',
  background: disabled ? 'rgba(255,255,255,0.02)' : 'rgba(255,255,255,0.04)',
  border: '1px solid var(--glass-border)',
  borderRadius: 8,
  color: disabled ? 'var(--text-muted)' : 'var(--text-primary)',
  fontSize: 13.5,
  outline: 'none',
  fontFamily: 'inherit',
});

const checkboxLabel = {
  display: 'inline-flex', alignItems: 'center', gap: 6,
  fontSize: 13, color: 'var(--text-secondary)',
  cursor: 'pointer',
};

const ActionCard = ({ icon, title, body, children, danger = false }) => (
  <div
    className="card"
    style={{
      padding: 14,
      border: danger ? '1px solid rgba(255, 71, 87, 0.25)' : undefined,
    }}
  >
    <div style={{
      display: 'flex', alignItems: 'center', gap: 8,
      fontSize: 13, fontWeight: 600,
      color: danger ? 'var(--accent-red)' : 'var(--text-primary)',
      marginBottom: 6,
    }}>
      {icon} {title}
    </div>
    <p style={{ margin: '0 0 10px', fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.5 }}>
      {body}
    </p>
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {children}
    </div>
  </div>
);

const ActionButton = ({ icon, label, onClick, disabled, variant }) => {
  const colour = variant === 'danger' ? 'var(--accent-red)'
    : variant === 'primary' ? 'var(--accent-cyan)'
    : 'var(--text-primary)';
  // Dark translucent fill — the base `.btn` class deliberately leaves
  // background unset (variants like `.btn-primary`/`.btn-secondary`
  // own that), so without a background here the browser defaults to
  // light gray on top of our dark UI and the coloured text disappears.
  const bg = disabled ? 'rgba(255,255,255,0.02)'
    : variant === 'danger' ? 'rgba(255, 71, 87, 0.08)'
    : variant === 'primary' ? 'rgba(0, 212, 255, 0.08)'
    : 'rgba(255, 255, 255, 0.05)';
  const borderColor = disabled ? 'var(--glass-border)'
    : variant === 'danger' ? 'rgba(255, 71, 87, 0.35)'
    : variant === 'primary' ? 'rgba(0, 212, 255, 0.35)'
    : 'var(--glass-border)';
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="btn"
      style={{
        padding: '7px 10px', fontSize: 12,
        background: bg,
        color: disabled ? 'var(--text-muted)' : colour,
        border: `1px solid ${borderColor}`,
        opacity: disabled ? 0.55 : 1,
        cursor: disabled ? 'not-allowed' : 'pointer',
        justifyContent: 'flex-start',
        fontWeight: 600,
      }}
    >
      {icon} {label}
    </button>
  );
};

const ConfirmModal = ({ action, user, busy, error, onCancel, onConfirm }) => {
  const config = {
    'reset-set': {
      icon: <KeyRound size={22} style={{ color: 'var(--accent-cyan)' }} />,
      title: 'Generate new password',
      body: `This generates a strong random password for ${user.full_name || user.email}, hashes it, and signs them out of all sessions. You'll see the new password ONCE — make sure you can communicate it to the user securely.`,
      cta: 'Generate password',
      danger: false,
    },
    'reset-email': {
      icon: <Mail size={22} style={{ color: 'var(--accent-cyan)' }} />,
      title: 'Send password-reset email',
      body: `We'll email a 1-hour reset link to ${user.email}. The user clicks it and sets their own new password — same flow as the self-service "Forgot password" link on the login page.`,
      cta: 'Send reset email',
      danger: false,
    },
    'force-logout': {
      icon: <LogOut size={22} style={{ color: 'var(--accent-orange)' }} />,
      title: 'Force-logout all sessions',
      body: `Blacklists every refresh token for ${user.full_name || user.email}. They'll be signed out within 30 minutes (the access-token TTL) on every device.`,
      cta: 'Force logout',
      danger: false,
    },
    'toggle-active': {
      icon: user.is_active ? <ShieldOff size={22} style={{ color: 'var(--accent-orange)' }} /> : <ShieldCheck size={22} style={{ color: 'var(--accent-green)' }} />,
      title: user.is_active ? 'Disable account?' : 'Re-enable account?',
      body: user.is_active
        ? `${user.full_name || user.email} will no longer be able to log in. Their data is preserved. You can re-enable later.`
        : `${user.full_name || user.email} will regain login access immediately.`,
      cta: user.is_active ? 'Disable account' : 'Re-enable account',
      danger: user.is_active,
    },
    delete: {
      icon: <Trash2 size={22} style={{ color: 'var(--accent-red)' }} />,
      title: 'Permanently delete account?',
      body: `This action CANNOT be undone. Deleting ${user.full_name || user.email} cascades to: ${user.bank_accounts_count} bank account(s), all their transactions, notifications, and audit log entries owned by them. Consider disabling the account instead — same access result, fully reversible.`,
      cta: 'Delete forever',
      danger: true,
    },
  }[action];

  if (!config) return null;

  // Render via portal so the modal is a child of <body>, not nested
  // inside the page tree. Several ancestors here use `backdrop-filter`
  // and `contain: layout paint`, both of which create a containing
  // block for `position: fixed` descendants — so without the portal
  // the modal centers on the *page* rather than the viewport, and
  // scrolls with it.
  return createPortal(
    <div
      style={{
        position: 'fixed', inset: 0, zIndex: 2000,
        background: 'rgba(4, 6, 18, 0.72)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        padding: 20,
      }}
      onClick={() => !busy && onCancel()}
    >
      <div
        className="card"
        style={{
          maxWidth: 500, width: '100%', padding: 22, borderRadius: 16,
          border: config.danger ? '1px solid rgba(255, 71, 87, 0.35)' : '1px solid var(--glass-border)',
          background: 'linear-gradient(180deg, rgba(20, 28, 56, 0.98), rgba(11, 11, 28, 0.98))',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
          {config.icon}
          <h3 style={{ margin: 0, fontSize: 18, fontWeight: 700, flex: 1 }}>
            {config.title}
          </h3>
          <button
            onClick={onCancel}
            disabled={busy}
            className="btn btn-secondary"
            style={{ width: 28, height: 28, padding: 0 }}
            aria-label="Cancel"
          >
            <X size={14} />
          </button>
        </div>
        <p style={{ color: 'var(--text-secondary)', fontSize: 13.5, lineHeight: 1.55, margin: '0 0 16px' }}>
          {config.body}
        </p>

        {error && (
          <div className="alert alert-danger" style={{ marginBottom: 14, fontSize: 13 }}>
            {error}
          </div>
        )}

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button
            onClick={onCancel}
            disabled={busy}
            className="btn btn-secondary"
            style={{ width: 'auto', padding: '8px 14px' }}
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            disabled={busy}
            className="btn"
            style={{
              width: 'auto', padding: '8px 14px',
              background: config.danger ? 'var(--grad-danger)' : 'var(--grad-brand)',
              color: '#fff',
            }}
          >
            {busy ? 'Working…' : config.cta}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
};

export default AdminUserDetailPage;
