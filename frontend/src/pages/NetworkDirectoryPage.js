import React, { useState, useEffect, useCallback } from 'react';
import {
  Building2, RefreshCw, AlertCircle, ShieldCheck, ShieldAlert,
  CheckCircle2, ExternalLink, Sparkles,
} from 'lucide-react';
import { paymentCardsAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import AnimatedNumber from '../components/AnimatedNumber';
import TransactionFlow from '../components/TransactionFlow';

/**
 * NetworkDirectoryPage — admin's view of every bank on the BU payment
 * network. Pulled live from /api/banks (no auth required upstream),
 * surfaced here so compliance can spot blocked banks and admins can
 * eyeball the competitive landscape.
 *
 * Refresh strategy:
 *   • Every 4 s while the tab is visible — fast enough to catch a
 *     transaction the user just made on another tab.
 *   • Immediately on tab visibility / window focus changes, so when
 *     the user pays in /pay then switches to this tab, they see the
 *     new balances within a single render rather than waiting up to
 *     a poll interval.
 *   • The interval pauses while the tab is hidden so we don't hammer
 *     the upstream /api/banks for nothing.
 */

const POLL_MS = 4000;

const fmtGbp = (n) =>
  new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency: 'GBP',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(n) || 0);

const NetworkDirectoryPage = () => {
  const [banks, setBanks] = useState([]);
  const [ownBankId, setOwnBankId] = useState('');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const fetchBanks = useCallback(async ({ background = false } = {}) => {
    if (background) setRefreshing(true);
    try {
      // includeSelf so the admin can see + rank against their own bank
      const res = await paymentCardsAPI.getNetworkBanks({ includeSelf: true });
      setBanks(res.data?.banks || []);
      setOwnBankId(res.data?.own_bank_id || '');
      setError('');
    } catch (err) {
      // Background refreshes are best-effort — if a poll fails (rate
      // limit, transient blip, brief offline), keep showing the last
      // good data. Only surface the error on the initial load when
      // there's nothing to show.
      const isInitial = !background;
      const status = err.response?.status;
      // Always swallow 429 (throttled) silently — the next poll will
      // succeed; blanking the whole page over a 1-second backoff is
      // a worse UX than slightly stale data.
      if (isInitial && status !== 429) {
        setError(err.response?.data?.detail || 'Failed to load network directory');
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    fetchBanks();
    let id = setInterval(() => fetchBanks({ background: true }), POLL_MS);

    // Pause the timer while the tab is hidden, restart it on
    // re-show. Every visibility change / focus also fires an
    // immediate refetch — this is the bit that makes "make a
    // payment in /pay then come back here" feel instant.
    const refetchNow = () => fetchBanks({ background: true });
    const onVisibility = () => {
      if (document.visibilityState === 'visible') {
        refetchNow();
        clearInterval(id);
        id = setInterval(() => fetchBanks({ background: true }), POLL_MS);
      } else {
        clearInterval(id);
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('focus', refetchNow);

    return () => {
      clearInterval(id);
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('focus', refetchNow);
    };
  }, [fetchBanks]);

  if (loading) return <SkeletonDashboard />;
  if (error) {
    return (
      <div className="page-enter">
        <div className="alert alert-error" role="alert" style={{ display: 'flex', gap: 10 }}>
          <AlertCircle size={18} /> {error}
        </div>
      </div>
    );
  }

  const totalNetwork = banks.reduce((s, b) => s + Number(b.balance || 0), 0);
  const blockedCount = banks.filter((b) => b.blocked).length;
  const ownBank = banks.find((b) => b.is_self || b.id === ownBankId);

  return (
    <div className="page-enter">
      <div className="page-header">
        <div>
          <h1 className="display">
            Network <span style={{
              background: 'var(--grad-brand)',
              WebkitBackgroundClip: 'text',
              backgroundClip: 'text',
              color: 'transparent',
            }}>Directory</span>
          </h1>
          <p>Every team's bank on the BU payment network — live</p>
        </div>
        <button
          className="btn btn-secondary"
          style={{ width: 'auto' }}
          onClick={() => fetchBanks({ background: true })}
          disabled={refreshing}
        >
          <RefreshCw size={14} className={refreshing ? 'spin' : ''} />
          {refreshing ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      {/* Summary tiles */}
      <div className="stat-grid" style={{ marginBottom: 24 }}>
        <div className="glass-card">
          <div className="metric-label"><Building2 size={13} /> Banks online</div>
          <div className="metric-value num">
            <AnimatedNumber value={banks.length} duration={500} />
          </div>
          <div className="metric-foot">{banks.length - blockedCount} active · {blockedCount} blocked</div>
        </div>
        <div className="glass-card">
          <div className="metric-label"><Sparkles size={13} /> Total network value</div>
          <div className="metric-value num">
            <AnimatedNumber
              value={totalNetwork}
              format={fmtGbp}
              duration={1100}
              decimals={2}
            />
          </div>
          <div className="metric-foot">summed bank balances</div>
        </div>
        <div className="glass-card">
          <div className="metric-label"><ShieldCheck size={13} /> Your rank</div>
          <div className="metric-value num">
            #{1 + banks
              .filter((b) => Number(b.balance || 0) > Number(ownBank?.balance || 0))
              .length}
          </div>
          <div className="metric-foot">by bank balance</div>
        </div>
      </div>

      {/* Live network flow visualisation */}
      <div className="glass-card" style={{ padding: 22, marginBottom: 24 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
            <Sparkles size={12} style={{ verticalAlign: -1, marginRight: 6 }} />
            Live Transaction Flow
          </div>
          <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
            Pulses fire when bank balances change — green = receiving, purple = sending
          </div>
        </div>
        <TransactionFlow />
      </div>

      {/* Bank table */}
      <div className="section-heading">
        <h2>Banks <span className="count-pill">{banks.length}</span></h2>
      </div>
      <div className="glass-card" style={{ padding: 0, overflow: 'hidden' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{
              background: 'rgba(255,255,255,0.04)',
              fontSize: 11,
              textTransform: 'uppercase',
              letterSpacing: 1,
              color: 'var(--text-muted)',
            }}>
              <th style={{ textAlign: 'left', padding: '12px 18px' }}>Bank</th>
              <th style={{ textAlign: 'left', padding: '12px 18px' }}>UUID</th>
              <th style={{ textAlign: 'right', padding: '12px 18px' }}>Balance</th>
              <th style={{ textAlign: 'center', padding: '12px 18px' }}>Status</th>
            </tr>
          </thead>
          <tbody>
            {banks
              .slice()
              .sort((a, b) => Number(b.balance || 0) - Number(a.balance || 0))
              .map((b) => (
                <tr key={b.id} style={{
                  borderTop: '1px solid var(--glass-border)',
                  background: b.is_self ? 'rgba(0,212,255,0.06)' : undefined,
                }}>
                  <td style={{ padding: '14px 18px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                      <div style={{
                        width: 32, height: 32, borderRadius: 8,
                        background: b.is_self
                          ? 'rgba(0,212,255,0.18)'
                          : 'rgba(168,85,247,0.12)',
                        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                        color: b.is_self ? 'var(--accent-cyan)' : 'var(--accent-purple)',
                      }}>
                        <Building2 size={15} />
                      </div>
                      <div>
                        <div style={{ fontWeight: 500 }}>
                          {b.name}
                          {b.is_self && (
                            <span className="trend-pill up" style={{ marginLeft: 8, padding: '1px 6px', fontSize: 10 }}>
                              You
                            </span>
                          )}
                        </div>
                        {b.auto_approve && (
                          <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>auto-approve enabled</div>
                        )}
                      </div>
                    </div>
                  </td>
                  <td style={{
                    padding: '14px 18px',
                    fontFamily: 'var(--font-mono)',
                    fontSize: 11,
                    color: 'var(--text-muted)',
                  }}>
                    {b.id?.slice(0, 8)}…{b.id?.slice(-4)}
                  </td>
                  <td className="num" style={{ padding: '14px 18px', textAlign: 'right', fontWeight: 600 }}>
                    {fmtGbp(b.balance)}
                  </td>
                  <td style={{ padding: '14px 18px', textAlign: 'center' }}>
                    {b.blocked ? (
                      <span className="trend-pill" style={{
                        background: 'rgba(255,71,87,0.12)',
                        color: 'var(--accent-red)',
                        borderColor: 'rgba(255,71,87,0.3)',
                      }}>
                        <ShieldAlert size={11} /> Blocked
                      </span>
                    ) : (
                      <span className="trend-pill up">
                        <CheckCircle2 size={11} /> Online
                      </span>
                    )}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>

      <div style={{
        marginTop: 16, padding: 14,
        background: 'rgba(255,255,255,0.03)',
        borderRadius: 10,
        fontSize: 13, color: 'var(--text-secondary)',
        display: 'flex', gap: 10, alignItems: 'center',
      }}>
        <ExternalLink size={14} style={{ color: 'var(--text-muted)' }} />
        Data sourced live from <code style={{ fontSize: 12 }}>/api/banks</code> on the BU payment network.
        Refreshes every {POLL_MS / 1000} seconds, plus instantly when you switch back to this tab.
      </div>
    </div>
  );
};

export default NetworkDirectoryPage;
