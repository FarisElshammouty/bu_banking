import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Link } from 'react-router-dom';
import {
  CreditCard, RefreshCw, AlertCircle, CheckCircle2, Wallet,
  Receipt, ExternalLink, Sparkles, Wifi,
} from 'lucide-react';
import { paymentCardsAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';

/**
 * MyCardsPage — customer-facing view of their NFC payment cards.
 *
 * Shows every card the bank has issued in their name, the amount that
 * was originally loaded, and the live merchant-charge feed for each.
 * The card's *current* balance lives on the network — we fetch it here
 * by joining the customer's cards with the public per-card balance
 * lookup (no auth required for that endpoint).
 *
 * Design contract: this page never needs admin role. The /my-cards/
 * endpoint is auth-only (any authenticated user can call it; results
 * are scoped to the caller).
 */

const POLL_MS = 30000;

const fmtGbp = (n) =>
  new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency: 'GBP',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(n) || 0);

const fmtCardNumber = (raw) => {
  const s = String(raw || '');
  return s.replace(/(.{4})/g, '$1 ').trim();
};

const fmtDate = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleString('en-GB', {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
  });
};

const MyCardsPage = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);

  const fetchAll = useCallback(async ({ background = false } = {}) => {
    if (background) setRefreshing(true);
    try {
      const res = await paymentCardsAPI.getMyCards();
      setData(res.data);
      setError('');
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to load your cards');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    fetchAll();
    const id = setInterval(() => fetchAll({ background: true }), POLL_MS);
    return () => clearInterval(id);
  }, [fetchAll]);

  const cards = useMemo(() => data?.cards || [], [data]);

  // Source-of-truth precedence for the displayed balance:
  //
  //   1. ``network_balance`` — the live figure from the BU payment
  //      network, cached on the PaymentCard row by the periodic sync
  //      task. This is what the network itself thinks the card is
  //      worth right now.
  //
  //   2. Fall back to ``starting - sum(local charges)`` if the cached
  //      figure is missing (rare — only when sync has never run).
  //
  // The previous version only ever did (2), which fell apart for two
  // reasons: charges are capped to the last 20 per card on the API,
  // and the local charge feed lags behind the network by up to 60 s.
  // A card with 24 lifetime taps would only see 20 of them locally,
  // so the computed "spent" was always low and the displayed balance
  // always too high.
  const cardsWithBalance = useMemo(() => {
    return cards.map((c) => {
      const start = Number(c.starting_balance);
      const networkBal = c.network_balance != null ? Number(c.network_balance) : null;
      const localSpent = (c.charges || []).reduce(
        (s, ch) => s + Number(ch.amount || 0),
        0,
      );
      const balance = networkBal != null
        ? Math.max(0, networkBal)
        : Math.max(0, start - localSpent);
      // Derive "spent" from the live balance so it stays consistent
      // with what the user sees on the card hero.
      const spent = Math.max(0, start - balance);
      return { ...c, balance, spent };
    });
  }, [cards]);

  const totalBalance = useMemo(
    () => cardsWithBalance.reduce((s, c) => s + c.balance, 0),
    [cardsWithBalance],
  );
  const totalSpent = useMemo(
    () => cardsWithBalance.reduce((s, c) => s + c.spent, 0),
    [cardsWithBalance],
  );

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

  return (
    <div className="page-enter">
      {/* Page header */}
      <div className="page-header">
        <div>
          <h1 className="display">
            My{' '}
            <span style={{
              background: 'var(--grad-brand)',
              WebkitBackgroundClip: 'text',
              backgroundClip: 'text',
              color: 'transparent',
            }}>
              Cards
            </span>
          </h1>
          <p>Tap-to-pay cards your bank has issued in your name</p>
        </div>
        <button
          className="btn btn-secondary"
          style={{ width: 'auto' }}
          onClick={() => fetchAll({ background: true })}
          disabled={refreshing}
        >
          <RefreshCw size={14} className={refreshing ? 'spin' : ''} />
          {refreshing ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      {/* Top summary tiles */}
      {cardsWithBalance.length > 0 && (
        <div className="stat-grid" style={{ marginBottom: 24 }}>
          <div className="glass-card">
            <div className="metric-label"><Wallet size={13} /> Available to spend</div>
            <div className="metric-value num">{fmtGbp(totalBalance)}</div>
            <div className="metric-foot">across {cardsWithBalance.length} card{cardsWithBalance.length !== 1 ? 's' : ''}</div>
          </div>
          <div className="glass-card">
            <div className="metric-label"><Receipt size={13} /> Spent so far</div>
            <div className="metric-value num">{fmtGbp(totalSpent)}</div>
            <div className="metric-foot">since each card was loaded</div>
          </div>
          <div className="glass-card">
            <div className="metric-label"><Sparkles size={13} /> Total loaded</div>
            <div className="metric-value num">{fmtGbp(data?.total_loaded || 0)}</div>
            <div className="metric-foot">amount debited from your accounts</div>
          </div>
        </div>
      )}

      {/* Empty state */}
      {cardsWithBalance.length === 0 ? (
        <div className="card empty-state" style={{ padding: 32, textAlign: 'left' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12 }}>
            <div style={{
              width: 44, height: 44, borderRadius: 12,
              background: 'rgba(0,212,255,0.12)',
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
              color: 'var(--accent-cyan)',
            }}>
              <CreditCard size={20} />
            </div>
            <div>
              <h3 style={{ margin: 0, fontFamily: 'var(--font-display)' }}>You don't have any cards yet</h3>
              <p style={{ margin: '4px 0 0', color: 'var(--text-secondary)', fontSize: 14 }}>
                Visit the bank and ask a teller or admin to issue you a tap-to-pay card.
              </p>
            </div>
          </div>
          <p style={{ color: 'var(--text-secondary)', lineHeight: 1.6 }}>
            Cards are prepaid: the amount is debited from your account when issued. You can
            tap them at any merchant on the payment network to spend the loaded balance.
          </p>
          <Link to="/dashboard" className="btn btn-secondary" style={{ width: 'auto', marginTop: 12 }}>
            Back to dashboard
          </Link>
        </div>
      ) : (
        <>
          {/* Card grid */}
          <div className="section-heading">
            <h2>
              Your cards
              <span className="count-pill">{cardsWithBalance.length}</span>
            </h2>
          </div>
          <div className="dashboard-grid" style={{ marginBottom: 28 }}>
            {cardsWithBalance.map((card) => {
              const start = Number(card.starting_balance);
              const usedPct = start > 0 ? ((start - card.balance) / start) * 100 : 0;
              const exhausted = card.balance <= 0.001;
              return (
                <Link
                  key={card.id}
                  to={`/my-cards/${card.id}`}
                  className="account-card card-3d"
                  style={{
                    display: 'block', textDecoration: 'none', color: 'inherit',
                    position: 'relative', overflow: 'hidden',
                  }}
                >
                  {/* Diagonal shine that sweeps on hover — mimics light
                      catching a real plastic card. Pointer-events: none
                      so it doesn't intercept clicks. */}
                  <div className="card-3d-shine" aria-hidden="true" />
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                    <div className="account-type">
                      <Wifi size={13} /> NFC Card
                    </div>
                    {exhausted ? (
                      <span className="trend-pill" style={{
                        background: 'rgba(255,71,87,0.12)',
                        color: 'var(--accent-red)',
                        borderColor: 'rgba(255,71,87,0.3)',
                      }}>
                        <AlertCircle size={11} /> Spent
                      </span>
                    ) : (
                      <span className="trend-pill up">
                        <CheckCircle2 size={11} /> {card.status === 'active' ? 'Active' : card.status}
                      </span>
                    )}
                  </div>

                  {card.nickname && (
                    <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 6 }}>
                      {card.nickname}
                    </div>
                  )}

                  <div className="account-balance num" style={{ marginBottom: 4 }}>
                    {fmtGbp(card.balance)}
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
                    of {fmtGbp(start)} loaded · {fmtGbp(card.spent)} spent
                  </div>

                  <div style={{
                    height: 6,
                    background: 'rgba(255,255,255,0.06)',
                    borderRadius: 3,
                    overflow: 'hidden',
                    marginBottom: 12,
                  }}>
                    <div style={{
                      width: `${Math.min(100, usedPct)}%`,
                      height: '100%',
                      background: exhausted ? 'var(--grad-danger)' : 'var(--grad-brand)',
                      transition: 'width 0.4s ease',
                    }} />
                  </div>

                  <div className="account-number" style={{ letterSpacing: 1.5 }}>
                    {fmtCardNumber(card.card_number)}
                  </div>

                  {card.linked_account?.account_number && (
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>
                      Funded from ····{card.linked_account.account_number.slice(-4)}
                    </div>
                  )}
                </Link>
              );
            })}
          </div>

          {/* Combined activity feed */}
          <div className="section-heading">
            <h2>Recent tap-to-pay activity</h2>
          </div>
          <div className="glass-card" style={{ padding: 0, overflow: 'hidden' }}>
            {(() => {
              const all = cardsWithBalance.flatMap((c) =>
                (c.charges || []).map((ch) => ({
                  ...ch,
                  card_last4: c.card_number.slice(-4),
                  card_nickname: c.nickname,
                })),
              ).sort((a, b) => {
                const da = new Date(a.occurred_at || 0).getTime();
                const db = new Date(b.occurred_at || 0).getTime();
                return db - da;
              });
              if (all.length === 0) {
                return (
                  <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-muted)' }}>
                    No charges yet — tap a card at a merchant to see activity here.
                  </div>
                );
              }
              return (
                <div>
                  {all.slice(0, 30).map((ch) => (
                    <div
                      key={ch.id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 14,
                        padding: '14px 18px',
                        borderBottom: '1px solid var(--glass-border)',
                      }}
                    >
                      <div style={{
                        width: 36, height: 36, borderRadius: '50%',
                        background: 'rgba(168,85,247,0.12)',
                        color: 'var(--accent-purple)',
                        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                        flexShrink: 0,
                      }}>
                        <Receipt size={15} />
                      </div>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontWeight: 500 }}>
                          {ch.merchant_id || 'Merchant'}
                          {ch.card_nickname ? ` · ${ch.card_nickname}` : ''}
                        </div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                          ····{ch.card_last4} · {fmtDate(ch.occurred_at)}
                          {ch.auth_code ? ` · auth ${ch.auth_code}` : ''}
                        </div>
                      </div>
                      <div className="num" style={{ fontWeight: 600, color: 'var(--accent-red)' }}>
                        −{fmtGbp(ch.amount)}
                      </div>
                    </div>
                  ))}
                </div>
              );
            })()}
          </div>
        </>
      )}
    </div>
  );
};

export default MyCardsPage;
