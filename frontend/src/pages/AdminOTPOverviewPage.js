import React, { useState, useEffect, useRef, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { adminAPI } from '../services/api';
import {
  KeyRound, ShieldOff, ShieldCheck, AlertTriangle, RefreshCw,
  User as UserIcon, Search, Copy, CheckCircle2, X,
} from 'lucide-react';

/**
 * AdminOTPOverviewPage — live OTP override console.
 *
 * Lists every user with 2FA enabled and shows their **current TOTP
 * code** alongside a 30-second countdown ring. The admin can:
 *
 *   • copy any code with one click
 *   • force-disable 2FA for any user (admin override — bypasses the
 *     standard password+code flow used for self-service disable)
 *
 * Polling cadence is 3 seconds — fast enough that the displayed code
 * is always within the active 30s TOTP window, slow enough not to be
 * wasteful. Between polls we tick a local clock for smooth countdown
 * visuals.
 *
 * Security caveat: this is a deliberate demo / live-support tool. Real
 * banks would never let staff see live OTPs. It exists for the expo
 * (so we can log in as a customer without their phone) and as a
 * recovery path (customer locked out of their authenticator).
 */

const POLL_MS = 3000;

const AdminOTPOverviewPage = () => {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('');
  const [confirmDisable, setConfirmDisable] = useState(null); // user object
  const [disabling, setDisabling] = useState(false);
  const [success, setSuccess] = useState('');
  const [copiedId, setCopiedId] = useState(null);

  // The server returns its own clock + how many seconds remain on the
  // current 30-second window. We snapshot both at fetch time and tick
  // a local clock to show a smooth countdown without re-fetching every
  // second.
  const [serverSnapshot, setServerSnapshot] = useState({
    serverEpoch: 0,
    period: 30,
    fetchedAt: 0,
  });
  // Tick — bumped every 1s purely to force re-render so the countdown
  // ring redraws. We don't read its value anywhere (intentional).
  // eslint-disable-next-line no-unused-vars
  const [tick, setTick] = useState(0);
  const lastWindowRef = useRef(0);

  const fetchOverview = useCallback(async () => {
    try {
      const { data } = await adminAPI.getOTPOverview();
      setUsers(data.users || []);
      setServerSnapshot({
        serverEpoch: data.server_epoch,
        period: data.period_seconds || 30,
        fetchedAt: Date.now(),
      });
      setError('');
    } catch (err) {
      console.error('OTP overview fetch failed:', err);
      setError(err.response?.data?.detail || 'Failed to load OTP overview.');
    } finally {
      setLoading(false);
    }
  }, []);

  // Initial load + polling loop
  useEffect(() => {
    fetchOverview();
    const id = setInterval(fetchOverview, POLL_MS);
    return () => clearInterval(id);
  }, [fetchOverview]);

  // 1-Hz tick for smooth countdown animation. Also forces an
  // immediate re-fetch the moment the TOTP window rolls over so we
  // don't display a stale code for the next 3-second poll window.
  useEffect(() => {
    const id = setInterval(() => {
      setTick((t) => t + 1);
      const { serverEpoch, period, fetchedAt } = serverSnapshot;
      if (!serverEpoch) return;
      const elapsed = (Date.now() - fetchedAt) / 1000;
      const liveEpoch = serverEpoch + elapsed;
      const currentWindow = Math.floor(liveEpoch / period);
      if (lastWindowRef.current && currentWindow !== lastWindowRef.current) {
        // Rolled over — refetch right away
        fetchOverview();
      }
      lastWindowRef.current = currentWindow;
    }, 1000);
    return () => clearInterval(id);
  }, [serverSnapshot, fetchOverview]);

  // Compute seconds remaining on the current 30s window, locally,
  // so the countdown doesn't visibly jump every poll.
  const getSecondsRemaining = () => {
    const { serverEpoch, period, fetchedAt } = serverSnapshot;
    if (!serverEpoch) return period;
    const elapsed = (Date.now() - fetchedAt) / 1000;
    const liveEpoch = serverEpoch + elapsed;
    return period - (liveEpoch % period);
  };

  const handleCopy = (userId, code) => {
    try {
      navigator.clipboard.writeText(code);
      setCopiedId(userId);
      setTimeout(() => setCopiedId(null), 1500);
    } catch (_) { /* ignore */ }
  };

  const handleDisable = async () => {
    if (!confirmDisable) return;
    setDisabling(true);
    try {
      await adminAPI.disableUserOTP(confirmDisable.user_id);
      setSuccess(`2FA disabled for ${confirmDisable.full_name}.`);
      setConfirmDisable(null);
      fetchOverview();
      setTimeout(() => setSuccess(''), 4000);
    } catch (err) {
      console.error('Disable OTP failed:', err);
      setError(err.response?.data?.detail || 'Failed to disable 2FA.');
    } finally {
      setDisabling(false);
    }
  };

  const filtered = users.filter((u) => {
    if (!filter.trim()) return true;
    const q = filter.toLowerCase();
    return (
      u.full_name?.toLowerCase().includes(q) ||
      u.email?.toLowerCase().includes(q) ||
      u.role?.toLowerCase().includes(q)
    );
  });

  const secondsLeft = getSecondsRemaining();
  const period = serverSnapshot.period || 30;
  const fillPct = (secondsLeft / period) * 100;
  // Colour the ring red when it's about to roll over so the admin
  // knows whether they have time to act on the visible code.
  const ringColour = secondsLeft <= 5 ? 'var(--accent-red)'
    : secondsLeft <= 10 ? 'var(--accent-orange)'
    : 'var(--accent-cyan)';

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><KeyRound size={24} /> OTP Override Console</h1>
        <button
          className="btn btn-secondary"
          onClick={fetchOverview}
          style={{ width: 'auto' }}
          title="Force refresh"
        >
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {/* Security caveat — this is the most important thing on the page. */}
      <div
        className="alert"
        style={{
          background: 'linear-gradient(135deg, rgba(255, 165, 2, 0.12), rgba(255, 71, 87, 0.08))',
          border: '1px solid rgba(255, 165, 2, 0.35)',
          color: 'var(--text-primary)',
          padding: '12px 16px',
          marginBottom: 18,
          display: 'flex',
          alignItems: 'flex-start',
          gap: 10,
        }}
      >
        <AlertTriangle size={20} style={{ color: 'var(--accent-orange)', flexShrink: 0, marginTop: 1 }} />
        <div style={{ fontSize: 13, lineHeight: 1.5 }}>
          <strong style={{ color: 'var(--accent-orange)' }}>Admin override — handle with care.</strong>{' '}
          This page exposes live 2FA codes for every enrolled user and lets
          you disable 2FA without their password. Every action here is
          recorded in the audit log and the affected user is notified.
        </div>
      </div>

      {success && (
        <div className="alert alert-success" style={{ marginBottom: 14 }}>
          <CheckCircle2 size={16} style={{ marginRight: 6 }} /> {success}
        </div>
      )}
      {error && !confirmDisable && (
        <div className="alert alert-danger" style={{ marginBottom: 14 }}>
          {error}
        </div>
      )}

      {/* Global countdown — single source of truth for "how long until
          all visible codes rotate". Every card shares this clock. */}
      <div
        className="card"
        style={{
          padding: '14px 18px',
          marginBottom: 18,
          display: 'flex',
          alignItems: 'center',
          gap: 16,
        }}
      >
        <div style={{ position: 'relative', width: 56, height: 56, flexShrink: 0 }}>
          <svg viewBox="0 0 56 56" style={{ width: '100%', height: '100%', transform: 'rotate(-90deg)' }}>
            <circle
              cx="28" cy="28" r="24"
              fill="none"
              stroke="rgba(255,255,255,0.08)"
              strokeWidth="4"
            />
            <circle
              cx="28" cy="28" r="24"
              fill="none"
              stroke={ringColour}
              strokeWidth="4"
              strokeDasharray={`${(fillPct / 100) * 150.8} 150.8`}
              style={{ transition: 'stroke-dasharray 1s linear, stroke 0.3s ease' }}
            />
          </svg>
          <div
            className="num"
            style={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 16,
              fontWeight: 700,
              color: ringColour,
              transition: 'color 0.3s ease',
            }}
          >
            {Math.ceil(secondsLeft)}
          </div>
        </div>
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--text-primary)' }}>
            All codes rotate together
          </div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
            New {period}-second window in {Math.ceil(secondsLeft)}s · {users.length} {users.length === 1 ? 'user' : 'users'} with 2FA enabled · polling every {POLL_MS / 1000}s
          </div>
        </div>
      </div>

      {/* Search */}
      <div className="card" style={{ padding: '10px 14px', marginBottom: 18 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <Search size={16} style={{ color: 'var(--text-muted)' }} />
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter by name, email, or role…"
            style={{
              flex: 1, background: 'transparent', border: 'none',
              color: 'var(--text-primary)', fontSize: 14, outline: 'none',
            }}
          />
          {filter && (
            <button
              className="btn btn-secondary"
              onClick={() => setFilter('')}
              style={{ padding: '4px 10px', fontSize: 12 }}
            >
              Clear
            </button>
          )}
        </div>
      </div>

      {/* User cards */}
      {loading ? (
        <div className="card empty-state"><p>Loading…</p></div>
      ) : filtered.length === 0 ? (
        <div className="card empty-state">
          {users.length === 0 ? (
            <>
              <ShieldCheck size={36} style={{ color: 'var(--text-muted)', marginBottom: 8 }} />
              <p>No users currently have 2FA enabled.</p>
              <p style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                Once a user enables 2FA from Security Settings, they'll appear here.
              </p>
            </>
          ) : (
            <p>No users match "{filter}".</p>
          )}
        </div>
      ) : (
        <div className="dashboard-grid">
          {filtered.map((u) => (
            <div
              key={u.user_id}
              className="account-card"
              style={{ position: 'relative' }}
            >
              {/* User header */}
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
                <span
                  style={{
                    width: 36, height: 36, borderRadius: '50%',
                    background: 'var(--grad-brand)', color: '#0f172a',
                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                    fontWeight: 700, fontSize: 13, flexShrink: 0,
                  }}
                >
                  {u.full_name.split(' ').slice(0, 2).map((p) => p[0]?.toUpperCase() || '').join('') || <UserIcon size={16} />}
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{
                    fontSize: 14, fontWeight: 600, color: 'var(--text-primary)',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                  }}>
                    {u.full_name}
                  </div>
                  <div style={{
                    fontSize: 11, color: 'var(--text-muted)',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                  }}>
                    {u.email}
                  </div>
                </div>
                <span
                  className={`badge badge-${u.role === 'admin' ? 'danger' : u.role === 'compliance' ? 'warning' : u.role === 'teller' ? 'info' : 'success'}`}
                  style={{ fontSize: 10, textTransform: 'uppercase', letterSpacing: 0.5 }}
                >
                  {u.role}
                </span>
              </div>

              {/* The code itself — the focal point of the card. */}
              <div
                style={{
                  background: 'rgba(0, 212, 255, 0.06)',
                  border: '1px solid rgba(0, 212, 255, 0.2)',
                  borderRadius: 'var(--radius)',
                  padding: '14px 12px',
                  textAlign: 'center',
                  marginBottom: 12,
                }}
              >
                <div style={{ fontSize: 10, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1.5, marginBottom: 4 }}>
                  Current code
                </div>
                <div
                  className="num"
                  style={{
                    fontSize: 32,
                    fontWeight: 700,
                    color: ringColour,
                    letterSpacing: 6,
                    transition: 'color 0.3s ease',
                  }}
                >
                  {u.current_otp?.replace(/(\d{3})(\d{3})/, '$1 $2') || '— — —'}
                </div>
                <button
                  className="btn"
                  onClick={() => handleCopy(u.user_id, u.current_otp)}
                  style={{
                    padding: '5px 10px', fontSize: 11, marginTop: 8,
                    background: 'rgba(0, 212, 255, 0.10)',
                    color: 'var(--accent-cyan)',
                    border: '1px solid rgba(0, 212, 255, 0.35)',
                    fontWeight: 600,
                  }}
                  title="Copy code to clipboard"
                >
                  {copiedId === u.user_id ? (
                    <><CheckCircle2 size={12} /> Copied</>
                  ) : (
                    <><Copy size={12} /> Copy</>
                  )}
                </button>
              </div>

              {/* Footer — status + actions */}
              <div style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                fontSize: 11,
                color: 'var(--text-muted)',
              }}>
                <span title={u.confirmed_at ? `Enabled ${new Date(u.confirmed_at).toLocaleString()}` : ''}>
                  {u.backup_codes_remaining} backup {u.backup_codes_remaining === 1 ? 'code' : 'codes'} left
                </span>
                <button
                  className="btn"
                  onClick={() => setConfirmDisable(u)}
                  style={{
                    padding: '5px 10px', fontSize: 11,
                    background: 'rgba(255, 71, 87, 0.10)',
                    color: 'var(--accent-red)',
                    border: '1px solid rgba(255, 71, 87, 0.35)',
                    fontWeight: 600,
                  }}
                  title="Force-disable 2FA for this user"
                >
                  <ShieldOff size={12} /> Disable
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Confirm modal — portalled to <body> so the fixed positioning
          centers on the viewport, not on a containing block created
          by an ancestor's backdrop-filter / contain rule. */}
      {confirmDisable && createPortal(
        <div
          style={{
            position: 'fixed', inset: 0, zIndex: 2000,
            background: 'rgba(4, 6, 18, 0.72)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            padding: 20,
          }}
          onClick={() => !disabling && setConfirmDisable(null)}
        >
          <div
            className="card"
            style={{
              maxWidth: 460, width: '100%',
              padding: 22, borderRadius: 16,
              border: '1px solid rgba(255, 71, 87, 0.35)',
              background: 'linear-gradient(180deg, rgba(20, 28, 56, 0.98), rgba(11, 11, 28, 0.98))',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
              <ShieldOff size={22} style={{ color: 'var(--accent-red)' }} />
              <h3 style={{ margin: 0, fontSize: 18, fontWeight: 700, flex: 1 }}>
                Disable 2FA for {confirmDisable.full_name}?
              </h3>
              <button
                onClick={() => !disabling && setConfirmDisable(null)}
                className="btn btn-secondary"
                style={{ width: 28, height: 28, padding: 0 }}
                aria-label="Cancel"
              >
                <X size={14} />
              </button>
            </div>
            <p style={{ color: 'var(--text-secondary)', fontSize: 13.5, lineHeight: 1.55, margin: '0 0 14px' }}>
              This will clear the user's TOTP secret and all remaining backup
              codes. They will be able to log in with just their password until
              they re-enable 2FA from Security Settings.
            </p>
            <p style={{ color: 'var(--text-muted)', fontSize: 12, margin: '0 0 18px' }}>
              The action is logged to the audit trail and the user will receive
              a security notification.
            </p>

            {error && (
              <div className="alert alert-danger" style={{ marginBottom: 14, fontSize: 13 }}>
                {error}
              </div>
            )}

            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <button
                className="btn btn-secondary"
                onClick={() => setConfirmDisable(null)}
                disabled={disabling}
                style={{ width: 'auto', padding: '8px 14px' }}
              >
                Cancel
              </button>
              <button
                className="btn"
                onClick={handleDisable}
                disabled={disabling}
                style={{
                  width: 'auto', padding: '8px 14px',
                  background: 'var(--grad-danger)',
                  color: '#fff',
                }}
              >
                <ShieldOff size={14} /> {disabling ? 'Disabling…' : 'Disable 2FA'}
              </button>
            </div>
          </div>
        </div>,
        document.body,
      )}
    </div>
  );
};

export default AdminOTPOverviewPage;
