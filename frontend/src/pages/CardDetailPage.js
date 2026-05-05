import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import {
  Wifi, RefreshCw, AlertCircle, CheckCircle2, Receipt,
  Edit2, ArrowLeft, MessageSquarePlus, ShieldAlert,
  Sparkles, BarChart3, X, Save,
} from 'lucide-react';
import {
  LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer,
  CartesianGrid,
} from 'recharts';
import { paymentCardsAPI, bankingAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';

/**
 * CardDetailPage — deep-dive on a single PaymentCard.
 *
 * Sections:
 *   • Hero with current balance + spent breakdown
 *   • Spending insights (top merchants + 14-day trend)
 *   • Switch funding account / rename modal
 *   • Charge feed with note + dispute inline actions
 *
 * Cardholder + admins can view; others get redirected to /my-cards.
 */

const fmtGbp = (n) =>
  new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency: 'GBP',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(n) || 0);

const fmtCardNumber = (raw) => String(raw || '').replace(/(.{4})/g, '$1 ').trim();

const fmtDate = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleString('en-GB', {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
  });
};

// ──────────────────────────────────────────────────────────────────────
// Edit-card modal (rename + switch funding)
// ──────────────────────────────────────────────────────────────────────
const EditCardModal = ({ open, card, onClose, onSaved }) => {
  const [accounts, setAccounts] = useState([]);
  const [nickname, setNickname] = useState('');
  const [accountId, setAccountId] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  useEffect(() => {
    if (!open || !card) return;
    setErr('');
    setNickname(card.nickname || '');
    setAccountId(card.linked_account?.id || '');
    // Orphan card (no cardholder): account list stays empty by design.
    // Editing nickname is still possible.
    if (!card.cardholder?.id) {
      setAccounts([]);
      return;
    }
    bankingAPI.getAccounts().then((res) => {
      const all = res.data?.results || res.data || [];
      const owned = all.filter(
        (a) => (a.owner?.id || a.owner) === card.cardholder.id,
      );
      setAccounts(owned);
    }).catch(() => setAccounts([]));
  }, [open, card]);

  if (!open || !card) return null;

  const submit = async () => {
    setBusy(true);
    setErr('');
    try {
      const body = {};
      if (nickname !== card.nickname) body.nickname = nickname;
      if (accountId && accountId !== card.linked_account?.id) {
        body.linkedAccountId = accountId;
      }
      if (Object.keys(body).length === 0) {
        onClose();
        return;
      }
      await paymentCardsAPI.updateCard(card.id, body);
      onSaved();
      onClose();
    } catch (e) {
      setErr(e.response?.data?.detail || 'Failed to update card');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-overlay" onClick={busy ? undefined : onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 460 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
          <h3 style={{ margin: 0 }}>
            <Edit2 size={18} style={{ verticalAlign: -3, marginRight: 8 }} />
            Edit card
          </h3>
          <button onClick={onClose} disabled={busy} className="btn btn-secondary"
            style={{ width: 32, height: 32, padding: 0 }} aria-label="Close"><X size={14} /></button>
        </div>

        <label style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
          Nickname
        </label>
        <input
          className="form-input"
          value={nickname}
          onChange={(e) => setNickname(e.target.value)}
          placeholder="e.g. Daily spend"
          style={{ marginBottom: 14 }}
          maxLength={64}
        />

        <label style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
          Funding account
        </label>
        <select
          className="form-input"
          value={accountId}
          onChange={(e) => setAccountId(e.target.value)}
          style={{ marginBottom: 18 }}
        >
          {accounts.length === 0 ? (
            <option>No active accounts</option>
          ) : accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.account_type} ····{a.account_number?.slice(-4)} · {fmtGbp(a.balance)}
            </option>
          ))}
        </select>

        {err && (
          <div className="alert alert-error" style={{ marginBottom: 12 }}>{err}</div>
        )}
        <button className="btn btn-primary" onClick={submit} disabled={busy} style={{ width: '100%' }}>
          <Save size={14} /> {busy ? 'Saving…' : 'Save changes'}
        </button>
      </div>
    </div>
  );
};

// ──────────────────────────────────────────────────────────────────────
// Note + dispute inline editors for a single charge row
// ──────────────────────────────────────────────────────────────────────
const ChargeRow = ({ charge, onChanged }) => {
  const [editingNote, setEditingNote] = useState(false);
  const [noteDraft, setNoteDraft] = useState(charge.note || '');
  const [disputing, setDisputing] = useState(false);
  const [disputeReason, setDisputeReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  const saveNote = async () => {
    setBusy(true); setErr('');
    try {
      await paymentCardsAPI.annotateCharge(charge.id, noteDraft.trim());
      setEditingNote(false);
      onChanged();
    } catch (e) {
      setErr(e.response?.data?.detail || 'Failed');
    } finally { setBusy(false); }
  };

  const submitDispute = async () => {
    setBusy(true); setErr('');
    try {
      await paymentCardsAPI.disputeCharge(charge.id, disputeReason.trim());
      setDisputing(false);
      onChanged();
    } catch (e) {
      setErr(e.response?.data?.detail || 'Failed');
    } finally { setBusy(false); }
  };

  const isDisputed = charge.is_disputed;
  const disputeStatus = charge.dispute_status;

  return (
    <div style={{
      padding: '14px 18px',
      borderTop: '1px solid var(--glass-border)',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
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
          <div style={{ fontWeight: 500, display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {charge.merchant_id || 'Merchant'}
            {isDisputed && (
              <span className="trend-pill" style={{
                background: disputeStatus === 'open'
                  ? 'rgba(255,165,2,0.12)'
                  : disputeStatus === 'resolved_refunded'
                    ? 'rgba(0,255,136,0.12)'
                    : 'rgba(255,71,87,0.12)',
                color: disputeStatus === 'open'
                  ? 'var(--accent-orange)'
                  : disputeStatus === 'resolved_refunded'
                    ? 'var(--accent-green)'
                    : 'var(--accent-red)',
                fontSize: 10,
                padding: '1px 6px',
              }}>
                <ShieldAlert size={10} />
                {disputeStatus === 'open' ? 'Disputed' :
                  disputeStatus === 'resolved_refunded' ? 'Refunded' : 'Dispute rejected'}
              </span>
            )}
          </div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            {fmtDate(charge.occurred_at)}
            {charge.auth_code && ` · auth ${charge.auth_code}`}
          </div>
        </div>
        <div className="num" style={{ fontWeight: 600, color: 'var(--accent-red)' }}>
          −{fmtGbp(charge.amount)}
        </div>
      </div>

      {/* Note display / editor */}
      {!editingNote && charge.note && (
        <div style={{
          marginTop: 8, marginLeft: 50,
          padding: '6px 10px',
          borderRadius: 6,
          background: 'rgba(255,255,255,0.04)',
          fontSize: 13, fontStyle: 'italic', color: 'var(--text-secondary)',
        }}>
          “{charge.note}”
        </div>
      )}
      {editingNote && (
        <div style={{ marginTop: 10, marginLeft: 50, display: 'flex', gap: 6 }}>
          <input
            className="form-input"
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            placeholder="Add a note…"
            maxLength={200}
            style={{ flex: 1 }}
            autoFocus
          />
          <button className="btn btn-primary" onClick={saveNote} disabled={busy} style={{ padding: '6px 10px', fontSize: 12 }}>
            Save
          </button>
          <button className="btn btn-secondary" onClick={() => setEditingNote(false)} style={{ padding: '6px 10px', fontSize: 12 }}>
            Cancel
          </button>
        </div>
      )}

      {/* Dispute reason capture */}
      {disputing && (
        <div style={{ marginTop: 10, marginLeft: 50 }}>
          <textarea
            className="form-input"
            value={disputeReason}
            onChange={(e) => setDisputeReason(e.target.value)}
            placeholder="Tell compliance why you're disputing this charge…"
            maxLength={200}
            style={{ width: '100%', minHeight: 70 }}
            autoFocus
          />
          <div style={{ display: 'flex', gap: 6, marginTop: 8 }}>
            <button className="btn btn-primary" onClick={submitDispute} disabled={busy} style={{ padding: '6px 10px', fontSize: 12 }}>
              Submit dispute
            </button>
            <button className="btn btn-secondary" onClick={() => setDisputing(false)} style={{ padding: '6px 10px', fontSize: 12 }}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Inline action row — only when not editing */}
      {!editingNote && !disputing && (
        <div style={{ marginTop: 8, marginLeft: 50, display: 'flex', gap: 6 }}>
          <button
            type="button"
            onClick={() => { setNoteDraft(charge.note || ''); setEditingNote(true); }}
            className="btn btn-secondary"
            style={{ padding: '4px 10px', fontSize: 11 }}
          >
            <MessageSquarePlus size={11} /> {charge.note ? 'Edit note' : 'Add note'}
          </button>
          {!isDisputed && (
            <button
              type="button"
              onClick={() => setDisputing(true)}
              className="btn btn-secondary"
              style={{ padding: '4px 10px', fontSize: 11, color: 'var(--accent-orange)' }}
            >
              <ShieldAlert size={11} /> Dispute
            </button>
          )}
        </div>
      )}

      {err && <div style={{ color: 'var(--accent-red)', fontSize: 12, marginTop: 6 }}>{err}</div>}
    </div>
  );
};

// ──────────────────────────────────────────────────────────────────────
// Main page
// ──────────────────────────────────────────────────────────────────────
const CardDetailPage = () => {
  const { cardId } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState(false);

  const fetchAll = useCallback(async () => {
    try {
      const res = await paymentCardsAPI.getCardDetail(cardId);
      setData(res.data);
      setError('');
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to load card');
    } finally {
      setLoading(false);
    }
  }, [cardId]);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  const summary = useMemo(() => {
    if (!data?.card) return null;
    const { card, charges, insights } = data;
    const start = Number(card.starting_balance || 0);
    // Prefer the live network balance (cached on the PaymentCard via
    // sync) over a locally-computed sum-of-charges. Even when the
    // local charge feed is complete, refunds and disputes can desync
    // it from the upstream truth — and the upstream is what actually
    // gets charged on the next tap. See MyCardsPage for the full
    // rationale; both pages now agree on the source of truth.
    const networkBal = card.network_balance != null ? Number(card.network_balance) : null;
    const localSpent = (charges || [])
      .filter((c) => c.dispute_status !== 'resolved_refunded')
      .reduce((s, c) => s + Number(c.amount || 0), 0);
    const balance = networkBal != null
      ? Math.max(0, networkBal)
      : Math.max(0, start - localSpent);
    const spent = Math.max(0, start - balance);
    return { start, spent, balance, count: insights?.charge_count || 0 };
  }, [data]);

  if (loading) return <SkeletonDashboard />;
  if (error || !data?.card) {
    // Defensive: if the API returns 404 or somehow yields data without
    // a card object, fall back to the error UI rather than crashing on
    // the destructure below.
    return (
      <div className="page-enter">
        <div className="alert alert-error" role="alert" style={{ display: 'flex', gap: 10 }}>
          <AlertCircle size={18} /> {error || 'Card not found'}
        </div>
        <Link to="/my-cards" className="btn btn-secondary" style={{ width: 'auto', marginTop: 12 }}>
          <ArrowLeft size={14} /> Back to My Cards
        </Link>
      </div>
    );
  }

  const { card, charges = [], insights } = data;
  const trendData = (insights?.daily_spend || []).map((d) => ({
    date: d.date.slice(5),  // MM-DD
    total: Number(d.total),
  }));

  return (
    <div className="page-enter">
      <div className="page-header">
        <div>
          <button
            onClick={() => navigate(-1)}
            className="btn btn-secondary"
            style={{
              width: 'auto', padding: '4px 10px', fontSize: 12, marginBottom: 10,
            }}
          >
            <ArrowLeft size={12} /> Back
          </button>
          <h1 className="display">
            Card{' '}
            <span style={{
              background: 'var(--grad-brand)',
              WebkitBackgroundClip: 'text',
              backgroundClip: 'text',
              color: 'transparent',
              fontFamily: 'var(--font-mono)',
            }}>····{card.last4}</span>
          </h1>
          <p style={{ color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
            {fmtCardNumber(card.card_number)}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            className="btn btn-secondary"
            style={{ width: 'auto' }}
            onClick={fetchAll}
          ><RefreshCw size={14} /> Refresh</button>
          <button
            className="btn btn-primary"
            style={{ width: 'auto' }}
            onClick={() => setEditing(true)}
          ><Edit2 size={14} /> Edit</button>
        </div>
      </div>

      {/* Hero */}
      <div className="spotlight-card" style={{ marginBottom: 24 }}>
        <div style={{
          display: 'grid',
          gridTemplateColumns: '1fr auto',
          gap: 18,
          alignItems: 'flex-start',
        }}>
          <div>
            <span className="hero-eyebrow">
              <span className="dot" /> {card.nickname || 'NFC Payment Card'}
            </span>
            <div className="hero-figure num" style={{ marginTop: 14 }}>
              <span className="hero-figure-currency">£</span>
              <span>{summary.balance.toFixed(2)}</span>
            </div>
            <div className="hero-sub">
              <span className="trend-pill up">
                <Wifi size={12} /> {fmtGbp(summary.spent)} spent · {summary.count} taps
              </span>
              <span>of {fmtGbp(summary.start)} loaded</span>
            </div>
            {card.linked_account && (
              <div style={{ marginTop: 10, fontSize: 13, color: 'var(--text-secondary)' }}>
                Funded from <b>{card.linked_account.account_type}</b>{' '}
                ····{card.linked_account.account_number?.slice(-4)}
              </div>
            )}
          </div>
          <div style={{ minWidth: 160, textAlign: 'right' }}>
            <div style={{
              fontSize: 11, color: 'var(--text-muted)',
              textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6,
            }}>
              Status
            </div>
            <span className="trend-pill up">
              <CheckCircle2 size={11} /> {card.status || 'active'}
            </span>
          </div>
        </div>
      </div>

      {/* Insights row */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 360px)',
        gap: 24,
        marginBottom: 24,
      }}>
        {/* 14-day trend */}
        <div className="glass-card" style={{ padding: 20 }}>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 14 }}>
            <BarChart3 size={12} style={{ verticalAlign: -1, marginRight: 6 }} />
            14-day spend trend
          </div>
          <div style={{ height: 180 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={trendData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="date" />
                <YAxis />
                <Tooltip
                  contentStyle={{
                    background: 'rgba(15,15,35,0.95)',
                    border: '1px solid var(--glass-border)',
                    borderRadius: 8,
                  }}
                  formatter={(v) => fmtGbp(v)}
                />
                <Line type="monotone" dataKey="total" stroke="#a855f7" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Top merchants */}
        <div className="glass-card" style={{ padding: 20 }}>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 14 }}>
            <Sparkles size={12} style={{ verticalAlign: -1, marginRight: 6 }} />
            Top merchants
          </div>
          {(insights?.top_merchants || []).length === 0 ? (
            <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>No charges yet.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {insights.top_merchants.slice(0, 6).map((m) => (
                <div key={m.merchant} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                  <span style={{ color: 'var(--text-secondary)', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {m.merchant} <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>×{m.count}</span>
                  </span>
                  <span className="num" style={{ fontWeight: 600 }}>{fmtGbp(m.total)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Charge feed */}
      <div className="section-heading">
        <h2>Activity <span className="count-pill">{charges.length}</span></h2>
      </div>
      <div className="glass-card" style={{ padding: 0, overflow: 'hidden' }}>
        {charges.length === 0 ? (
          <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-muted)' }}>
            No charges yet — pay a merchant or use the Pay page to send money.
          </div>
        ) : (
          charges.map((c) => (
            <ChargeRow key={c.id} charge={c} onChanged={fetchAll} />
          ))
        )}
      </div>

      <EditCardModal
        open={editing}
        card={card}
        onClose={() => setEditing(false)}
        onSaved={fetchAll}
      />
    </div>
  );
};

export default CardDetailPage;
