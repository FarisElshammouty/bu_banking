import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  CreditCard, Wifi, WifiOff, RefreshCw, AlertCircle, CheckCircle2,
  PlusCircle, Wallet, Layers, Sparkles, ExternalLink, Receipt,
  Radio, X, Loader2, User,
} from 'lucide-react';
import { paymentCardsAPI, userAPI, bankingAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import useMouseSpotlight from '../hooks/useMouseSpotlight';

/**
 * PaymentCardsPage — admin-only view of the bank's NFC card inventory.
 *
 * Two integrations under the hood:
 *
 *   1. The external BU payment network (Cloudflare-hosted) is the system
 *      of record for cards + balances. We proxy GETs through Django so
 *      the X-API-Key never reaches the browser.
 *
 *   2. The local NFC terminal daemon (loopback :47823) owns the USB
 *      reader. ChaseGuard's backend proxies the daemon's /readers,
 *      /program, and /charge endpoints, so the user never has to leave
 *      this page to register a new card or take a payment — they click
 *      a button here, the modal opens, they tap a tag, done.
 */

const POLL_MS = 20000;
const READER_POLL_MS = 6000;
const NETWORK_TERMINAL_GUIDE = 'https://paymentsystem-cards-cf.pages.dev/instructions/student';
const NETWORK_OVERVIEW = 'https://paymentsystem-cards-cf.pages.dev/overview';

const fmtGbp = (n) =>
  new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency: 'GBP',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(n) || 0);

// Format a 16-digit card number as 4-4-4-4 like a real PAN.
const fmtCardNumber = (raw) => {
  const s = String(raw || '');
  return s.replace(/(.{4})/g, '$1 ').trim();
};

// Pick the next sequential 16-digit card number not already issued by
// our bank. Cards are zero-padded sequence numbers (0000…01, 02, …).
const nextAccountNumber = (existing) => {
  const used = new Set((existing || []).map((c) => Number(c.card_number)));
  for (let i = 1; i <= 9999999999999999; i += 1) {
    if (!used.has(i)) return String(i).padStart(16, '0');
  }
  return '0000000000000001';
};

// Translate the payment network's response code into a friendly label.
// 00 = approved, 14 = unregistered card, 51 = insufficient funds.
const declineLabel = (code) => {
  switch (String(code)) {
    case '14': return 'Card not registered';
    case '51': return 'Insufficient balance';
    case '05': return 'Do not honour';
    default:   return code ? `Declined (${code})` : 'Declined';
  }
};

// ──────────────────────────────────────────────────────────────────────
// Reader status pill — small badge in the page header showing whether
// the local NFC daemon can see a reader. Polls quietly in the background.
// ──────────────────────────────────────────────────────────────────────
const ReaderStatusPill = ({ status, error, onRetry }) => {
  if (status === 'loading') {
    return (
      <span className="trend-pill" style={{ background: 'rgba(255,255,255,0.04)' }}>
        <Loader2 size={11} className="spin" /> Checking reader…
      </span>
    );
  }
  if (error) {
    return (
      <button
        onClick={onRetry}
        className="trend-pill"
        title={error}
        style={{
          background: 'rgba(255,71,87,0.12)',
          color: 'var(--accent-red)',
          borderColor: 'rgba(255,71,87,0.3)',
          cursor: 'pointer',
        }}
      >
        <WifiOff size={11} /> {error.includes('not running') ? 'Daemon offline' : 'Reader error'}
      </button>
    );
  }
  if (status?.readers?.length) {
    return (
      <span className="trend-pill up" title={status.readers.join(', ')}>
        <Radio size={11} /> {status.readers[status.selected ?? 0] || 'Reader ready'}
      </span>
    );
  }
  return (
    <span className="trend-pill" style={{ background: 'rgba(255,165,2,0.12)', color: 'var(--accent-orange)', borderColor: 'rgba(255,165,2,0.3)' }}>
      <WifiOff size={11} /> No reader
    </span>
  );
};

// ──────────────────────────────────────────────────────────────────────
// Issue-card modal — attach a card to a customer. Pre-loads the user
// list and bank-accounts list, lets the operator pick cardholder +
// account, debits the chosen account, programs the tag, and books a
// "Card load" Transaction in the main ledger.
// ──────────────────────────────────────────────────────────────────────
const IssueCardModal = ({ open, onClose, onSuccess, headroom }) => {
  const [users, setUsers] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [cardholderId, setCardholderId] = useState('');
  const [accountId, setAccountId] = useState('');
  const [amount, setAmount] = useState(10);
  const [nickname, setNickname] = useState('');
  const [phase, setPhase] = useState('idle');   // idle | tapping | done | error
  const [errMsg, setErrMsg] = useState('');
  const [errRecoverable, setErrRecoverable] = useState(true);
  const [loadingPicker, setLoadingPicker] = useState(false);

  // Pre-fetch users + accounts when the modal opens. Both are admin-
  // visible (the listUsers endpoint is admin-only; getAccounts returns
  // every account when called by an admin).
  useEffect(() => {
    if (!open) return;
    setPhase('idle');
    setErrMsg('');
    setNickname('');
    setAmount(Math.min(10, Math.max(0.01, headroom)));
    setLoadingPicker(true);
    Promise.all([userAPI.listUsers(), bankingAPI.getAccounts()])
      .then(([uRes, aRes]) => {
        const allUsers = uRes.data?.results || uRes.data || [];
        const allAccounts = aRes.data?.results || aRes.data || [];
        // Only customers can hold cards (staff don't have personal accounts here)
        const customers = allUsers.filter(
          (u) => u.role === 'customer' || u.role === 'CUSTOMER',
        );
        setUsers(customers);
        setAccounts(allAccounts);
        if (customers.length) setCardholderId(customers[0].id);
      })
      .catch(() => {
        setUsers([]);
        setAccounts([]);
      })
      .finally(() => setLoadingPicker(false));
  }, [open, headroom]);

  // Filter accounts to ones owned by the selected cardholder. Auto-pick
  // the first match so the operator doesn't have to.
  const cardholderAccounts = useMemo(() => {
    if (!cardholderId) return [];
    return accounts.filter(
      (a) => (a.owner?.id || a.owner) === cardholderId
        && (a.status === 'active' || !a.status),
    );
  }, [accounts, cardholderId]);

  useEffect(() => {
    if (cardholderAccounts.length && !cardholderAccounts.find((a) => a.id === accountId)) {
      setAccountId(cardholderAccounts[0].id);
    } else if (!cardholderAccounts.length) {
      setAccountId('');
    }
  }, [cardholderAccounts, accountId]);

  if (!open) return null;

  const selectedAccount = cardholderAccounts.find((a) => a.id === accountId);
  const accountBalance = Number(selectedAccount?.balance ?? 0);
  const cantAfford = accountBalance < Number(amount || 0);
  const insufficientHeadroom = headroom < 0.01;

  const submit = async () => {
    setPhase('tapping');
    setErrMsg('');
    try {
      await paymentCardsAPI.issueCard({
        cardholderId,
        linkedAccountId: accountId,
        amount: Number(amount),
        nickname,
      });
      setPhase('done');
      setTimeout(() => {
        onSuccess();
        onClose();
      }, 1800);
    } catch (err) {
      const data = err.response?.data;
      const recoverable = data?.recoverable !== false;
      const msg = data?.detail || data?.upstream?.error || err.message || 'Failed to issue card';
      setErrMsg(typeof msg === 'string' ? msg : JSON.stringify(msg));
      setErrRecoverable(recoverable);
      setPhase('error');
    }
  };

  const tapping = phase === 'tapping';
  const done = phase === 'done';

  return (
    <div className="modal-overlay" onClick={tapping ? undefined : onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 480 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
          <h3 style={{ margin: 0 }}>
            <PlusCircle size={18} style={{ verticalAlign: -3, marginRight: 8 }} />
            Issue card to customer
          </h3>
          <button
            onClick={onClose}
            disabled={tapping}
            className="btn btn-secondary"
            style={{ width: 32, height: 32, padding: 0 }}
            aria-label="Close"
          >
            <X size={14} />
          </button>
        </div>

        {insufficientHeadroom && phase === 'idle' && (
          <div className="alert alert-error" style={{ marginBottom: 14 }}>
            Bank budget is fully issued. Reset existing cards before issuing more.
          </div>
        )}

        {phase === 'idle' && !insufficientHeadroom && (
          <>
            <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 14 }}>
              The chosen amount is debited from the customer's account at issuance and
              loaded onto a fresh NFC tag. Subsequent merchant taps drain the card —
              not the bank account.
            </div>

            {loadingPicker ? (
              <div style={{ padding: '12px 0', color: 'var(--text-muted)', fontSize: 13 }}>
                <Loader2 size={12} className="spin" /> Loading customers…
              </div>
            ) : (
              <>
                <label htmlFor="ic-cardholder" style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
                  Cardholder
                </label>
                <select
                  id="ic-cardholder"
                  className="form-input"
                  value={cardholderId}
                  onChange={(e) => setCardholderId(e.target.value)}
                  style={{ marginTop: 6, marginBottom: 14 }}
                  disabled={!users.length}
                >
                  {users.length === 0 ? (
                    <option>No customers found</option>
                  ) : users.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.full_name || `${u.first_name || ''} ${u.last_name || ''}`.trim() || u.email}
                      {' · '}{u.email}
                    </option>
                  ))}
                </select>

                <label htmlFor="ic-account" style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
                  Funding account
                </label>
                <select
                  id="ic-account"
                  className="form-input"
                  value={accountId}
                  onChange={(e) => setAccountId(e.target.value)}
                  style={{ marginTop: 6, marginBottom: 14 }}
                  disabled={!cardholderAccounts.length}
                >
                  {cardholderAccounts.length === 0 ? (
                    <option>This customer has no active accounts</option>
                  ) : cardholderAccounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.account_type} ····{a.account_number?.slice(-4)} · {fmtGbp(a.balance)}
                    </option>
                  ))}
                </select>

                <label htmlFor="ic-amount" style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
                  Card balance (£0.01–£{Math.min(10, headroom).toFixed(2)})
                </label>
                <input
                  id="ic-amount"
                  type="number"
                  min="0.01"
                  max={Math.min(10, headroom)}
                  step="0.5"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  className="form-input"
                  style={{ marginTop: 6, marginBottom: 14 }}
                />

                <label htmlFor="ic-nickname" style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
                  Nickname (optional)
                </label>
                <input
                  id="ic-nickname"
                  type="text"
                  value={nickname}
                  onChange={(e) => setNickname(e.target.value)}
                  placeholder="Daily spend"
                  className="form-input"
                  style={{ marginTop: 6, marginBottom: 18 }}
                  maxLength={64}
                />

                {cantAfford && selectedAccount && (
                  <div className="alert alert-error" style={{ marginBottom: 12 }}>
                    Account balance {fmtGbp(accountBalance)} is below the requested {fmtGbp(amount)}.
                  </div>
                )}

                <button
                  className="btn btn-primary"
                  onClick={submit}
                  style={{ width: '100%' }}
                  disabled={
                    !cardholderId || !accountId || cantAfford
                    || !amount || Number(amount) <= 0
                    || Number(amount) > Math.min(10, headroom)
                  }
                >
                  <Wifi size={14} /> Debit {fmtGbp(amount || 0)} + tap a blank card
                </button>
              </>
            )}
          </>
        )}

        {tapping && (
          <div style={{ textAlign: 'center', padding: '18px 0' }}>
            <div style={{
              width: 80, height: 80, borderRadius: '50%',
              border: '3px solid rgba(0,212,255,0.25)',
              borderTopColor: 'var(--accent-cyan)',
              margin: '0 auto 16px',
              animation: 'spin 0.8s linear infinite',
            }} />
            <div style={{ fontFamily: 'var(--font-display)', fontSize: 18, marginBottom: 6 }}>
              Tap a blank NFC card
            </div>
            <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
              ~30 s window · debiting {fmtGbp(amount)} from account
            </div>
          </div>
        )}

        {done && (
          <div style={{ textAlign: 'center', padding: '18px 0' }}>
            <div style={{
              width: 56, height: 56, borderRadius: '50%',
              background: 'rgba(0,255,136,0.15)',
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
              color: 'var(--accent-green)',
              marginBottom: 12,
            }}>
              <CheckCircle2 size={28} />
            </div>
            <div style={{ fontFamily: 'var(--font-display)', fontSize: 18, marginBottom: 4 }}>
              Card issued
            </div>
            <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
              {fmtGbp(amount)} loaded · linked to{' '}
              {users.find((u) => u.id === cardholderId)?.full_name || 'cardholder'}
            </div>
          </div>
        )}

        {phase === 'error' && (
          <>
            <div className="alert alert-error" style={{ marginBottom: 14, display: 'flex', gap: 10, alignItems: 'flex-start' }}>
              <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <div>{errMsg}</div>
                {!errRecoverable && (
                  <div style={{ fontSize: 12, marginTop: 6, color: 'var(--text-muted)' }}>
                    The card may exist on the network without a local link. Contact the
                    instructor to reset it before re-trying.
                  </div>
                )}
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn btn-secondary" onClick={onClose} style={{ flex: 1 }}>Close</button>
              {errRecoverable && (
                <button className="btn btn-primary" onClick={submit} style={{ flex: 1 }}>Try again</button>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};

// ──────────────────────────────────────────────────────────────────────
// Charge modal — take a payment. Tap a programmed card, network checks
// balance, returns APPROVED or a decline reason.
// ──────────────────────────────────────────────────────────────────────
const ChargeModal = ({ open, onClose, onSuccess }) => {
  const [amount, setAmount] = useState('1.00');
  const [phase, setPhase] = useState('idle');
  const [result, setResult] = useState(null);
  const [errMsg, setErrMsg] = useState('');

  useEffect(() => {
    if (open) {
      setPhase('idle');
      setResult(null);
      setErrMsg('');
      setAmount('1.00');
    }
  }, [open]);

  if (!open) return null;

  const submit = async () => {
    setPhase('tapping');
    setErrMsg('');
    try {
      const res = await paymentCardsAPI.chargeCard({ amount: Number(amount) });
      const r = res.data?.result || {};
      // Network sometimes returns 200 with a non-00 code, so guard here.
      if (r.response_code && r.response_code !== '00') {
        setErrMsg(declineLabel(r.response_code));
        setPhase('error');
        return;
      }
      setResult({ ...res.data, ...r });
      setPhase('done');
      setTimeout(() => { onSuccess(); onClose(); }, 2200);
    } catch (err) {
      const data = err.response?.data;
      const upstream = data?.upstream;
      const code = upstream?.result?.response_code;
      const msg = code
        ? declineLabel(code)
        : upstream?.error || data?.detail || err.message || 'Charge failed';
      setErrMsg(typeof msg === 'string' ? msg : JSON.stringify(msg));
      setPhase('error');
    }
  };

  const tapping = phase === 'tapping';
  const done = phase === 'done';

  return (
    <div className="modal-overlay" onClick={tapping ? undefined : onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 420 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
          <h3 style={{ margin: 0 }}>
            <Receipt size={18} style={{ verticalAlign: -3, marginRight: 8 }} />
            Take a payment
          </h3>
          <button
            onClick={onClose}
            disabled={tapping}
            className="btn btn-secondary"
            style={{ width: 32, height: 32, padding: 0 }}
            aria-label="Close"
          >
            <X size={14} />
          </button>
        </div>

        {phase === 'idle' && (
          <>
            <label htmlFor="charge-amount" style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
              Amount (£)
            </label>
            <input
              id="charge-amount"
              type="number"
              min="0.01"
              step="0.5"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              className="form-input"
              style={{ marginTop: 6, marginBottom: 18, fontSize: 24, textAlign: 'center', fontFamily: 'var(--font-mono)' }}
              autoFocus
            />
            <button
              className="btn btn-primary"
              onClick={submit}
              style={{ width: '100%' }}
              disabled={!amount || Number(amount) <= 0}
            >
              <Wifi size={14} /> Tap card to charge {fmtGbp(amount)}
            </button>
          </>
        )}

        {tapping && (
          <div style={{ textAlign: 'center', padding: '18px 0' }}>
            <div style={{
              width: 80, height: 80, borderRadius: '50%',
              border: '3px solid rgba(168,85,247,0.25)',
              borderTopColor: 'var(--accent-purple)',
              margin: '0 auto 16px',
              animation: 'spin 0.8s linear infinite',
            }} />
            <div style={{ fontFamily: 'var(--font-display)', fontSize: 18, marginBottom: 6 }}>
              Tap a programmed card
            </div>
            <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
              {fmtGbp(amount)} · waiting for tap (~30 s)
            </div>
          </div>
        )}

        {done && (
          <div style={{ textAlign: 'center', padding: '14px 0' }}>
            <div style={{
              width: 56, height: 56, borderRadius: '50%',
              background: 'rgba(0,255,136,0.15)',
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
              color: 'var(--accent-green)',
              marginBottom: 12,
            }}>
              <CheckCircle2 size={28} />
            </div>
            <div style={{ fontFamily: 'var(--font-display)', fontSize: 22, fontWeight: 700, color: 'var(--accent-green)' }}>
              APPROVED · {fmtGbp(amount)}
            </div>
            {result?.authorization_code && (
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 6 }}>
                auth {result.authorization_code} · tx {result.id?.slice?.(0, 8) || ''}
              </div>
            )}
          </div>
        )}

        {phase === 'error' && (
          <>
            <div className="alert alert-error" style={{ marginBottom: 14, display: 'flex', gap: 10, alignItems: 'flex-start' }}>
              <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{errMsg}</span>
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn btn-secondary" onClick={onClose} style={{ flex: 1 }}>Close</button>
              <button className="btn btn-primary" onClick={submit} style={{ flex: 1 }}>Try again</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
};

// ──────────────────────────────────────────────────────────────────────
// Link-card modal — assign an already-programmed card to a customer.
// No NFC tap needed. Used to map our 10 pre-programmed cards onto the
// 10 customer accounts.
// ──────────────────────────────────────────────────────────────────────
const LinkCardModal = ({ card, onClose, onSuccess }) => {
  const [users, setUsers] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [cardholderId, setCardholderId] = useState('');
  const [accountId, setAccountId] = useState('');
  const [nickname, setNickname] = useState('');
  const [phase, setPhase] = useState('idle'); // idle | working | done | error
  const [errMsg, setErrMsg] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!card) return;
    setPhase('idle');
    setErrMsg('');
    setNickname('');
    setLoading(true);
    Promise.all([userAPI.listUsers(), bankingAPI.getAccounts()])
      .then(([uRes, aRes]) => {
        const allUsers = uRes.data?.results || uRes.data || [];
        const allAccounts = aRes.data?.results || aRes.data || [];
        const customers = allUsers.filter(
          (u) => u.role === 'customer' || u.role === 'CUSTOMER',
        );
        setUsers(customers);
        setAccounts(allAccounts);
        if (customers.length) setCardholderId(customers[0].id);
      })
      .catch(() => { setUsers([]); setAccounts([]); })
      .finally(() => setLoading(false));
  }, [card]);

  const cardholderAccounts = useMemo(() => {
    if (!cardholderId) return [];
    return accounts.filter(
      (a) => (a.owner?.id || a.owner) === cardholderId
        && (a.status === 'active' || !a.status),
    );
  }, [accounts, cardholderId]);

  useEffect(() => {
    if (cardholderAccounts.length && !cardholderAccounts.find((a) => a.id === accountId)) {
      setAccountId(cardholderAccounts[0].id);
    } else if (!cardholderAccounts.length) {
      setAccountId('');
    }
  }, [cardholderAccounts, accountId]);

  if (!card) return null;

  const submit = async () => {
    setPhase('working');
    setErrMsg('');
    try {
      await paymentCardsAPI.linkCard(card.id, {
        cardholderId,
        linkedAccountId: accountId,
        nickname,
      });
      setPhase('done');
      setTimeout(() => { onSuccess(); onClose(); }, 1200);
    } catch (err) {
      setErrMsg(err.response?.data?.detail || err.message || 'Failed to link');
      setPhase('error');
    }
  };

  return (
    <div className="modal-overlay" onClick={phase === 'working' ? undefined : onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 460 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
          <h3 style={{ margin: 0 }}>
            <User size={18} style={{ verticalAlign: -3, marginRight: 8 }} />
            Link card to customer
          </h3>
          <button
            onClick={onClose}
            disabled={phase === 'working'}
            className="btn btn-secondary"
            style={{ width: 32, height: 32, padding: 0 }}
            aria-label="Close"
          >
            <X size={14} />
          </button>
        </div>

        <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 14 }}>
          Card <code>{fmtCardNumber(card.card_number)}</code>{' '}
          (£{card.starting_balance} loaded). No NFC tap needed — this just records who owns it.
        </div>

        {phase === 'idle' && (loading ? (
          <div style={{ padding: '12px 0', color: 'var(--text-muted)', fontSize: 13 }}>
            <Loader2 size={12} className="spin" /> Loading customers…
          </div>
        ) : (
          <>
            <label style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
              Cardholder
            </label>
            <select
              className="form-input"
              value={cardholderId}
              onChange={(e) => setCardholderId(e.target.value)}
              style={{ marginTop: 6, marginBottom: 14 }}
              disabled={!users.length}
            >
              {users.length === 0 ? (
                <option>No customers found</option>
              ) : users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.full_name || `${u.first_name || ''} ${u.last_name || ''}`.trim() || u.email}
                  {' · '}{u.email}
                </option>
              ))}
            </select>

            <label style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
              Funding account
            </label>
            <select
              className="form-input"
              value={accountId}
              onChange={(e) => setAccountId(e.target.value)}
              style={{ marginTop: 6, marginBottom: 14 }}
              disabled={!cardholderAccounts.length}
            >
              {cardholderAccounts.length === 0 ? (
                <option>No active accounts</option>
              ) : cardholderAccounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.account_type} ····{a.account_number?.slice(-4)} · {fmtGbp(a.balance)}
                </option>
              ))}
            </select>

            <label style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
              Nickname (optional)
            </label>
            <input
              type="text"
              value={nickname}
              onChange={(e) => setNickname(e.target.value)}
              placeholder="e.g. Daily spend"
              className="form-input"
              style={{ marginTop: 6, marginBottom: 18 }}
              maxLength={64}
            />

            <button
              className="btn btn-primary"
              onClick={submit}
              style={{ width: '100%' }}
              disabled={!cardholderId || !accountId}
            >
              <CheckCircle2 size={14} /> Link to customer
            </button>
          </>
        ))}

        {phase === 'working' && (
          <div style={{ padding: '14px 0', textAlign: 'center', color: 'var(--text-muted)' }}>
            <Loader2 size={20} className="spin" /> Linking…
          </div>
        )}

        {phase === 'done' && (
          <div style={{ padding: '14px 0', textAlign: 'center', color: 'var(--accent-green)' }}>
            <CheckCircle2 size={28} /> Linked.
          </div>
        )}

        {phase === 'error' && (
          <>
            <div className="alert alert-error" style={{ marginBottom: 14, display: 'flex', gap: 10 }}>
              <AlertCircle size={16} /> <span>{errMsg}</span>
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn btn-secondary" onClick={onClose} style={{ flex: 1 }}>Close</button>
              <button className="btn btn-primary" onClick={submit} style={{ flex: 1 }}>Try again</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
};

// Tiny confirm dialog for unlink — no form, just confirm + go.
const UnlinkConfirm = ({ card, onClose, onSuccess }) => {
  const [working, setWorking] = useState(false);
  const [errMsg, setErrMsg] = useState('');
  if (!card) return null;
  const submit = async () => {
    setWorking(true);
    setErrMsg('');
    try {
      await paymentCardsAPI.unlinkCard(card.id);
      onSuccess();
      onClose();
    } catch (err) {
      setErrMsg(err.response?.data?.detail || 'Failed to unlink');
      setWorking(false);
    }
  };
  return (
    <div className="modal-overlay" onClick={working ? undefined : onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 380 }}>
        <h3 style={{ margin: '0 0 12px' }}>Unlink card?</h3>
        <p style={{ color: 'var(--text-secondary)', fontSize: 14, lineHeight: 1.5 }}>
          Remove <b>{card.cardholder?.name}</b> as the owner of card{' '}
          <code>····{card.card_number?.slice(-4)}</code>. The card stays on the network with
          its current balance — the customer just stops being the registered owner.
        </p>
        {errMsg && (
          <div className="alert alert-error" style={{ margin: '10px 0' }}>{errMsg}</div>
        )}
        <div style={{ display: 'flex', gap: 8, marginTop: 14 }}>
          <button className="btn btn-secondary" onClick={onClose} disabled={working} style={{ flex: 1 }}>Cancel</button>
          <button className="btn btn-primary" onClick={submit} disabled={working} style={{ flex: 1 }}>
            {working ? 'Unlinking…' : 'Unlink'}
          </button>
        </div>
      </div>
    </div>
  );
};


// ──────────────────────────────────────────────────────────────────────
// Main page
// ──────────────────────────────────────────────────────────────────────
const PaymentCardsPage = () => {
  const [bank, setBank] = useState(null);
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);

  // Reader status — separate state, polled on its own cadence.
  const [readerStatus, setReaderStatus] = useState('loading');
  const [readerError, setReaderError] = useState('');

  // Modals.
  const [programOpen, setProgramOpen] = useState(false);
  // Link/unlink targets — when non-null, the corresponding modal opens
  // with that card preselected. Stores the local PaymentCard payload.
  const [linkTarget, setLinkTarget] = useState(null);
  const [unlinkTarget, setUnlinkTarget] = useState(null);

  const heroRef = useMouseSpotlight();

  const fetchAll = useCallback(async ({ background = false } = {}) => {
    if (background) setRefreshing(true);
    try {
      // Inventory replaces the old bank+cards combo: it returns the
      // bank-level summary AND each card joined with local cardholder
      // info in a single round-trip. Cleaner + lets us render "owned by
      // Alice" badges without a second query.
      const [bankRes, invRes] = await Promise.all([
        paymentCardsAPI.getBank(),
        paymentCardsAPI.getInventory(),
      ]);
      setBank(bankRes.data);
      setSummary(invRes.data);
      setError('');
    } catch (err) {
      const status = err.response?.status;
      const upstreamMsg = err.response?.data?.upstream?.error;
      let msg;
      if (status === 403) {
        msg = 'You need admin privileges to manage payment cards.';
      } else if (status === 502 || status === 503) {
        msg = 'Payment network is unreachable. Try again in a moment.';
      } else if (upstreamMsg) {
        msg = `Network error: ${upstreamMsg}`;
      } else {
        msg = 'Failed to load card inventory.';
      }
      setError(msg);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  const fetchReader = useCallback(async () => {
    try {
      const res = await paymentCardsAPI.getReader();
      setReaderStatus(res.data);
      setReaderError('');
    } catch (err) {
      const data = err.response?.data;
      setReaderStatus(null);
      setReaderError(data?.detail || 'Reader unavailable');
    }
  }, []);

  useEffect(() => {
    fetchAll();
    fetchReader();
    const idCards = setInterval(() => fetchAll({ background: true }), POLL_MS);
    const idReader = setInterval(fetchReader, READER_POLL_MS);
    return () => {
      clearInterval(idCards);
      clearInterval(idReader);
    };
  }, [fetchAll, fetchReader]);

  const cards = useMemo(
    () => (Array.isArray(summary?.cards) ? summary.cards : []),
    [summary],
  );
  const nextCardNumber = useMemo(() => nextAccountNumber(cards), [cards]);
  const remaining = Number(summary?.remaining_to_issue || 0);
  const readerOk = readerStatus && typeof readerStatus === 'object' && readerStatus.readers?.length > 0;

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

  const totalBudget = Number(summary?.total_budget || 0);
  const issued = Number(summary?.issued || 0);
  const spendable = Number(summary?.current_spendable || 0);
  const spentDown = issued - spendable;
  const issuedPct = totalBudget > 0 ? (issued / totalBudget) * 100 : 0;

  return (
    <div className="page-enter">
      {/* Page header */}
      <div className="page-header">
        <div>
          <h1 className="display">
            Payment{' '}
            <span style={{
              background: 'var(--grad-brand)',
              WebkitBackgroundClip: 'text',
              backgroundClip: 'text',
              color: 'transparent',
            }}>
              Cards
            </span>
          </h1>
          <p>NFC tap-to-pay cards issued by your bank on the payment network</p>
          <div style={{ marginTop: 8 }}>
            <ReaderStatusPill
              status={readerStatus}
              error={readerError}
              onRetry={fetchReader}
            />
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            className="btn btn-primary"
            style={{ width: 'auto' }}
            onClick={() => setProgramOpen(true)}
            disabled={!readerOk || remaining < 0.01}
            title={!readerOk ? 'NFC reader not detected' : remaining < 0.01 ? 'Bank budget fully issued' : 'Register + write a new card'}
          >
            <PlusCircle size={14} /> Issue card
          </button>
          <button
            className="btn btn-secondary"
            style={{ width: 'auto' }}
            onClick={() => fetchAll({ background: true })}
            disabled={refreshing}
          >
            <RefreshCw size={14} className={refreshing ? 'spin' : ''} />
            {refreshing ? 'Refreshing…' : 'Refresh'}
          </button>
          <a
            href={NETWORK_OVERVIEW}
            target="_blank"
            rel="noreferrer"
            className="btn btn-secondary"
            style={{ width: 'auto' }}
          >
            <ExternalLink size={14} /> Network view
          </a>
        </div>
      </div>

      {/* Hero summary */}
      <div ref={heroRef} className="spotlight-card" style={{ marginBottom: 24 }}>
        <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
          <div>
            <span className="hero-eyebrow">
              <span className="dot" /> {bank?.name || 'Bank'} · Network ID
              {' '}
              <code style={{ fontSize: 11, opacity: 0.6 }}>{bank?.id?.slice(0, 8)}…</code>
            </span>
            <div className="hero-figure num" style={{ marginTop: 14 }}>
              <span className="hero-figure-currency">£</span>
              <span>{spendable.toFixed(2)}</span>
            </div>
            <div className="hero-sub">
              <span className="trend-pill up">
                <Wallet size={12} /> Live spendable across {cards.length} card{cards.length !== 1 ? 's' : ''}
              </span>
              <span>Bank balance on network: {fmtGbp(bank?.balance)}</span>
            </div>
          </div>
          <div style={{ minWidth: 240, flex: '0 0 auto' }}>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 8 }}>
              Budget Issued
            </div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 6 }}>
              <span className="num" style={{ fontSize: 28, fontWeight: 700 }}>
                {fmtGbp(issued)}
              </span>
              <span style={{ color: 'var(--text-muted)', fontSize: 13 }}>
                of {fmtGbp(totalBudget)}
              </span>
            </div>
            <div style={{
              height: 8,
              background: 'rgba(255,255,255,0.06)',
              borderRadius: 4,
              marginTop: 10,
              overflow: 'hidden',
            }}>
              <div style={{
                width: `${Math.min(100, issuedPct)}%`,
                height: '100%',
                background: 'var(--grad-brand)',
                transition: 'width 0.4s ease',
              }} />
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6, fontSize: 12, color: 'var(--text-muted)' }}>
              <span>{fmtGbp(remaining)} headroom</span>
              <span>{issuedPct.toFixed(0)}% used</span>
            </div>
          </div>
        </div>
      </div>

      {/* Stats row */}
      <div className="stat-grid" style={{ marginBottom: 24 }}>
        <div className="glass-card">
          <div className="metric-label"><Layers size={13} /> Cards Issued</div>
          <div className="metric-value num">{cards.length}</div>
          <div className="metric-foot">of 10 plastic tags · max £10 each</div>
        </div>
        <div className="glass-card">
          <div className="metric-label"><Wifi size={13} /> Already Spent</div>
          <div className="metric-value num">{fmtGbp(spentDown)}</div>
          <div className="metric-foot">across all charges so far</div>
        </div>
        <div className="glass-card">
          <div className="metric-label"><Sparkles size={13} /> Headroom</div>
          <div className="metric-value num">{fmtGbp(remaining)}</div>
          <div className="metric-foot">left to issue on new cards</div>
        </div>
      </div>

      {/* Card inventory */}
      <div className="section-heading">
        <h2>
          Card Inventory
          <span className="count-pill">{cards.length}</span>
        </h2>
      </div>

      {cards.length === 0 ? (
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
              <h3 style={{ margin: 0, fontFamily: 'var(--font-display)' }}>No cards issued yet</h3>
              <p style={{ margin: '4px 0 0', color: 'var(--text-secondary)', fontSize: 14 }}>
                You have {fmtGbp(totalBudget)} of network budget to allocate across up to 10 cards.
              </p>
            </div>
          </div>

          <p style={{ color: 'var(--text-secondary)', lineHeight: 1.6, marginBottom: 14 }}>
            Plug in your USB NFC reader and click <b>Issue card</b> above. Pick a customer and a
            funding account, set an amount, and tap a blank tag — the customer's account is
            debited and the card is linked to them.
          </p>

          <div style={{ display: 'flex', gap: 8 }}>
            <button
              className="btn btn-primary"
              style={{ width: 'auto' }}
              onClick={() => setProgramOpen(true)}
              disabled={!readerOk}
            >
              <PlusCircle size={14} /> Issue your first card
            </button>
            <a
              href={NETWORK_TERMINAL_GUIDE}
              target="_blank"
              rel="noreferrer"
              className="btn btn-secondary"
              style={{ width: 'auto' }}
            >
              <ExternalLink size={14} /> Read the spec
            </a>
          </div>
        </div>
      ) : (
        <div className="dashboard-grid">
          {cards.map((card) => {
            const start = Number(card.starting_balance || 0);
            const balance = Number(card.balance || 0);
            const usedPct = start > 0 ? ((start - balance) / start) * 100 : 0;
            const exhausted = balance <= 0;
            const local = card.local;
            const cardholder = local?.cardholder;
            return (
              <div key={card.card_number} className="account-card">
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                  <div className="account-type">
                    <CreditCard size={13} /> NFC Card
                  </div>
                  {exhausted ? (
                    <span className="trend-pill" style={{ background: 'rgba(255,71,87,0.12)', color: 'var(--accent-red)', borderColor: 'rgba(255,71,87,0.3)' }}>
                      <AlertCircle size={11} /> Exhausted
                    </span>
                  ) : (
                    <span className="trend-pill up">
                      <CheckCircle2 size={11} /> Active
                    </span>
                  )}
                </div>

                {/* Cardholder badge — the headline owner info */}
                <div style={{
                  marginBottom: 12,
                  padding: '8px 10px',
                  borderRadius: 8,
                  background: cardholder
                    ? 'rgba(0,212,255,0.08)'
                    : 'rgba(255,255,255,0.03)',
                  border: cardholder
                    ? '1px solid rgba(0,212,255,0.2)'
                    : '1px dashed var(--glass-border)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  fontSize: 13,
                }}>
                  <User size={13} style={{ color: cardholder ? 'var(--accent-cyan)' : 'var(--text-muted)' }} />
                  <span style={{ flex: 1, color: cardholder ? 'var(--text-primary)' : 'var(--text-muted)' }}>
                    {cardholder ? cardholder.name : 'Unlinked'}
                  </span>
                  {cardholder && local?.linked_account?.account_number && (
                    <span style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                      ····{local.linked_account.account_number.slice(-4)}
                    </span>
                  )}
                </div>

                <div className="account-balance num" style={{ marginBottom: 4 }}>
                  {fmtGbp(balance)}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
                  of {fmtGbp(start)} loaded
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

                <div className="account-number" style={{ letterSpacing: 1.5, marginBottom: 12 }}>
                  {fmtCardNumber(card.card_number)}
                </div>

                {/* Link / Unlink action */}
                {cardholder ? (
                  <button
                    type="button"
                    onClick={() => setUnlinkTarget(local)}
                    className="btn btn-secondary"
                    style={{ width: '100%', padding: '6px 10px', fontSize: 12 }}
                  >
                    Unlink
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => setLinkTarget(local)}
                    disabled={!local}
                    className="btn btn-primary"
                    style={{ width: '100%', padding: '6px 10px', fontSize: 12 }}
                    title={!local ? 'Card not yet imported — try refresh' : 'Assign to a customer'}
                  >
                    <User size={12} /> Link to customer
                  </button>
                )}
              </div>
            );
          })}

          {cards.length < 10 && (
            <button
              type="button"
              className="card"
              onClick={() => setProgramOpen(true)}
              disabled={!readerOk || remaining < 0.01}
              style={{
                padding: 26,
                border: '1px dashed var(--glass-border)',
                background: 'rgba(255,255,255,0.02)',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                alignItems: 'center',
                textAlign: 'center',
                minHeight: 180,
                cursor: readerOk && remaining >= 0.01 ? 'pointer' : 'not-allowed',
                opacity: readerOk && remaining >= 0.01 ? 1 : 0.5,
              }}
            >
              <div style={{
                width: 44, height: 44, borderRadius: 12,
                background: 'rgba(168,85,247,0.12)',
                display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                color: 'var(--accent-purple)',
                marginBottom: 10,
              }}>
                <PlusCircle size={20} />
              </div>
              <div style={{ fontFamily: 'var(--font-display)', fontWeight: 600, marginBottom: 4 }}>
                Issue another card
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                {fmtGbp(remaining)} of budget left
              </div>
            </button>
          )}
        </div>
      )}

      {/* Modals */}
      <IssueCardModal
        open={programOpen}
        onClose={() => setProgramOpen(false)}
        onSuccess={() => fetchAll({ background: true })}
        headroom={remaining}
      />
      <LinkCardModal
        card={linkTarget}
        onClose={() => setLinkTarget(null)}
        onSuccess={() => fetchAll({ background: true })}
      />
      <UnlinkConfirm
        card={unlinkTarget}
        onClose={() => setUnlinkTarget(null)}
        onSuccess={() => fetchAll({ background: true })}
      />
    </div>
  );
};

export default PaymentCardsPage;
