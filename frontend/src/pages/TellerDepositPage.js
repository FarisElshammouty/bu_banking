import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { bankingAPI } from '../services/api';
import {
  Banknote, Search, User as UserIcon, ArrowRight, CheckCircle2,
  X, History, AlertTriangle, RefreshCw,
} from 'lucide-react';
import { formatGBP, moneyToPence } from '../utils/money';

/**
 * TellerDepositPage — over-the-counter deposit terminal.
 *
 * Workflow mirrors what a real bank teller does at a branch:
 *
 *   1. Customer hands over cash + their account info
 *   2. Teller searches for the account by name / email / account number
 *   3. Teller picks the right account from the matches and verifies the
 *      customer's name + current balance with them aloud
 *   4. Teller types the amount + an optional description (e.g. "Cash
 *      deposit, branch 003")
 *   5. Click Process Deposit — the customer's balance goes up, an
 *      audit log entry is written, and a DEPOSIT_RECEIVED notification
 *      fires to the customer's account so they see it on their app
 *
 * The recent-deposits log at the bottom shows this teller's last few
 * actions on the page so they can spot a typo before the next customer
 * walks up.
 */

const RECENT_LIMIT = 8;

const TellerDepositPage = () => {
  const [allAccounts, setAllAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState(null);
  const [amount, setAmount] = useState('');
  const [description, setDescription] = useState('Cash deposit at branch');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [recent, setRecent] = useState([]);
  // Brief receipt panel that pops up after a successful deposit so the
  // teller can confirm with the customer before clearing the form.
  const [receipt, setReceipt] = useState(null);
  const amountRef = useRef(null);

  const fetchAccounts = useCallback(async () => {
    try {
      const { data } = await bankingAPI.getAccounts();
      const list = data.results || data;
      setAllAccounts(Array.isArray(list) ? list : []);
      setError('');
    } catch (err) {
      console.error('Account fetch failed:', err);
      setError(err.response?.data?.detail || 'Failed to load accounts.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchAccounts(); }, [fetchAccounts]);

  // Fuzzy filter by name, email, account number, sort code. Empty
  // search shows the recent activity list instead of all 20+ accounts
  // so the page isn't a wall of text on landing.
  const matches = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return [];
    return allAccounts.filter((a) =>
      (a.owner_name || '').toLowerCase().includes(q)
      || (a.account_number || '').includes(q)
      || (a.sort_code || '').includes(q)
    ).slice(0, 8);
  }, [allAccounts, search]);

  const selected = useMemo(
    () => allAccounts.find((a) => a.id === selectedId) || null,
    [allAccounts, selectedId],
  );

  // When the teller clicks an account, jump focus to the amount field
  // so they can type immediately without reaching for the mouse again.
  useEffect(() => {
    if (selected && amountRef.current) {
      amountRef.current.focus();
    }
  }, [selected]);

  const reset = () => {
    setSelectedId(null);
    setAmount('');
    setDescription('Cash deposit at branch');
    setError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!selected) return;
    const num = Number(amount);
    if (!Number.isFinite(num) || num <= 0) {
      setError('Enter an amount greater than zero.');
      return;
    }
    if (moneyToPence(amount) <= 0n) {
      setError('Enter a valid amount.');
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      const { data } = await bankingAPI.deposit({
        account_id: selected.id,
        amount: num,
        description: description.trim() || 'Cash deposit',
      });
      // Build the recent-activity entry from the response + locally-
      // known customer info so the log reads cleanly even if the
      // server response shape changes later.
      const entry = {
        id: data.id || `local-${Date.now()}`,
        reference: data.reference,
        ownerName: selected.owner_name,
        accountNumber: selected.account_number,
        amount: num,
        newBalance: Number(selected.total_balance || selected.balance || 0) + num,
        description: description.trim() || 'Cash deposit',
        ts: new Date(),
      };
      setRecent((r) => [entry, ...r].slice(0, RECENT_LIMIT));
      setReceipt(entry);
      reset();
      // Refresh balances so the next deposit on the same customer
      // shows the fresh number.
      fetchAccounts();
    } catch (err) {
      console.error('Deposit failed:', err);
      const detail = err.response?.data;
      setError(
        detail?.detail
        || detail?.account_id?.[0]
        || detail?.amount?.[0]
        || 'Deposit failed.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><Banknote size={24} /> Process Deposit</h1>
        <button
          className="btn btn-secondary"
          style={{ width: 'auto' }}
          onClick={fetchAccounts}
          title="Refresh account list"
        >
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      <p style={{ color: 'var(--text-muted)', marginBottom: 18, fontSize: 13.5 }}>
        Search for a customer, pick the account they want to top up, type the
        amount you took at the counter, and process. The customer is notified
        and the deposit is logged in the audit trail under your name.
      </p>

      {error && (
        <div className="alert alert-danger" style={{ marginBottom: 14, display: 'flex', alignItems: 'flex-start', gap: 8 }}>
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} /> {error}
        </div>
      )}

      {receipt && (
        <div
          className="card"
          style={{
            padding: 18, marginBottom: 18,
            background: 'linear-gradient(135deg, rgba(0,255,136,0.10), rgba(0,212,255,0.06))',
            border: '1px solid rgba(0,255,136,0.40)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <CheckCircle2 size={22} style={{ color: 'var(--accent-green)' }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--accent-green)', textTransform: 'uppercase', letterSpacing: 1 }}>
                Deposit processed
              </div>
              <div style={{ fontSize: 14, marginTop: 2 }}>
                <span className="num" style={{ fontWeight: 700, color: 'white' }}>{formatGBP(receipt.amount)}</span>
                {' '}credited to{' '}
                <span style={{ fontWeight: 600 }}>{receipt.ownerName}</span>
                {' '}· acc ····{receipt.accountNumber.slice(-4)}
                {' · ref '}<span className="num" style={{ color: 'var(--text-muted)' }}>{receipt.reference}</span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
                New balance: <span className="num" style={{ color: 'var(--accent-cyan)' }}>{formatGBP(receipt.newBalance)}</span>
              </div>
            </div>
            <button
              onClick={() => setReceipt(null)}
              className="btn btn-secondary"
              style={{ width: 28, height: 28, padding: 0 }}
              aria-label="Dismiss"
            >
              <X size={14} />
            </button>
          </div>
        </div>
      )}

      {/* Two-step flow: search/select on top, amount form below.
          Keeps the teller's eye in one column — no head-swivelling. */}

      {/* ── Step 1: pick an account ── */}
      <div className="card" style={{ padding: 18, marginBottom: 14 }}>
        <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 10 }}>
          Step 1 — find the customer
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
          <Search size={16} style={{ color: 'var(--text-muted)' }} />
          <input
            type="text"
            value={search}
            onChange={(e) => { setSearch(e.target.value); setSelectedId(null); }}
            placeholder="Customer name, account number, or sort code…"
            autoFocus
            style={{
              flex: 1, background: 'transparent', border: 'none',
              color: 'var(--text-primary)', fontSize: 15, outline: 'none',
              padding: '4px 0',
            }}
          />
          {search && (
            <button
              className="btn btn-secondary"
              onClick={() => { setSearch(''); setSelectedId(null); }}
              style={{ padding: '4px 10px', fontSize: 12 }}
            >
              Clear
            </button>
          )}
        </div>

        {loading ? (
          <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>Loading accounts…</p>
        ) : !search ? (
          <p style={{ color: 'var(--text-muted)', fontSize: 13, marginTop: 4 }}>
            Type at least one character to start searching. {allAccounts.length} customer accounts on record.
          </p>
        ) : matches.length === 0 ? (
          <p style={{ color: 'var(--text-muted)', fontSize: 13, marginTop: 4 }}>
            No accounts match "{search}".
          </p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {matches.map((a) => {
              const isSelected = a.id === selectedId;
              const initials = (a.owner_name || '?')
                .split(' ').slice(0, 2)
                .map((p) => p[0]?.toUpperCase() || '').join('') || '?';
              return (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => setSelectedId(a.id)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 12,
                    padding: '10px 12px', borderRadius: 10,
                    background: isSelected ? 'rgba(0, 212, 255, 0.10)' : 'rgba(255, 255, 255, 0.03)',
                    border: `1px solid ${isSelected ? 'rgba(0, 212, 255, 0.45)' : 'var(--glass-border)'}`,
                    color: 'var(--text-primary)',
                    cursor: 'pointer',
                    transition: 'all 0.15s ease',
                    textAlign: 'left',
                  }}
                >
                  <span style={{
                    width: 32, height: 32, borderRadius: '50%',
                    background: 'var(--grad-brand)', color: '#0f172a',
                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                    fontWeight: 700, fontSize: 12, flexShrink: 0,
                  }}>
                    {initials}
                  </span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 14, fontWeight: 600 }}>
                      {a.owner_name || '—'}
                    </div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                      {a.sort_code} · {a.account_number} · {a.account_type}
                    </div>
                  </div>
                  <div className="num" style={{ fontSize: 13, color: 'var(--accent-cyan)', fontWeight: 600 }}>
                    {formatGBP(a.total_balance || a.balance)}
                  </div>
                  {isSelected && <CheckCircle2 size={16} style={{ color: 'var(--accent-cyan)' }} />}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* ── Step 2: amount form ── */}
      <form
        onSubmit={handleSubmit}
        className="card"
        style={{
          padding: 18, marginBottom: 18,
          opacity: selected ? 1 : 0.4,
          pointerEvents: selected ? 'auto' : 'none',
          transition: 'opacity 0.18s ease',
        }}
      >
        <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 10 }}>
          Step 2 — enter deposit details
        </div>

        {selected ? (
          <div style={{
            padding: '8px 12px', marginBottom: 14,
            background: 'rgba(0, 212, 255, 0.06)',
            border: '1px solid rgba(0, 212, 255, 0.20)',
            borderRadius: 10,
            fontSize: 13,
          }}>
            Depositing into <strong>{selected.owner_name}</strong>'s {selected.account_type} account
            {' '}<span style={{ color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
              ({selected.account_number})
            </span>
            {' · current balance '}
            <span className="num" style={{ color: 'var(--accent-cyan)' }}>
              {formatGBP(selected.total_balance || selected.balance)}
            </span>
          </div>
        ) : (
          <p style={{ color: 'var(--text-muted)', fontSize: 13, marginBottom: 12 }}>
            Pick an account above to enable this form.
          </p>
        )}

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 2fr', gap: 12 }}>
          <div>
            <label style={{ display: 'block', fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.8, marginBottom: 6 }}>
              Amount (GBP)
            </label>
            <div style={{ position: 'relative' }}>
              <span style={{
                position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)',
                color: 'var(--text-muted)', fontSize: 16, fontFamily: 'var(--font-mono)',
              }}>£</span>
              <input
                ref={amountRef}
                type="number"
                step="0.01"
                min="0.01"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                placeholder="0.00"
                style={{
                  width: '100%', padding: '10px 12px 10px 24px',
                  background: 'rgba(255,255,255,0.04)',
                  border: '1px solid var(--glass-border)',
                  borderRadius: 8,
                  color: 'var(--text-primary)',
                  fontSize: 18, fontWeight: 600,
                  fontFamily: 'var(--font-mono)',
                  outline: 'none',
                }}
              />
            </div>
          </div>
          <div>
            <label style={{ display: 'block', fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.8, marginBottom: 6 }}>
              Description
            </label>
            <input
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={255}
              style={{
                width: '100%', padding: '10px 12px',
                background: 'rgba(255,255,255,0.04)',
                border: '1px solid var(--glass-border)',
                borderRadius: 8,
                color: 'var(--text-primary)',
                fontSize: 14,
                outline: 'none',
              }}
            />
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, marginTop: 14, justifyContent: 'flex-end' }}>
          <button
            type="button"
            onClick={reset}
            className="btn btn-secondary"
            style={{ width: 'auto', padding: '8px 14px', fontSize: 13 }}
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting || !selected || !amount}
            className="btn btn-primary"
            style={{ width: 'auto', padding: '8px 18px', fontSize: 13 }}
          >
            <Banknote size={14} />
            {submitting ? 'Processing…' : 'Process deposit'}
            <ArrowRight size={14} />
          </button>
        </div>
      </form>

      {/* ── Recent deposits by this teller ── */}
      {recent.length > 0 && (
        <div className="card" style={{ padding: 18 }}>
          <div style={{
            fontSize: 11, color: 'var(--text-muted)',
            textTransform: 'uppercase', letterSpacing: 1, marginBottom: 12,
            display: 'flex', alignItems: 'center', gap: 6,
          }}>
            <History size={12} /> Today's deposits — {recent.length}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {recent.map((r) => (
              <div
                key={r.id}
                style={{
                  display: 'flex', alignItems: 'center', gap: 12,
                  padding: '8px 12px',
                  background: 'rgba(255,255,255,0.02)',
                  borderRadius: 8,
                  fontSize: 13,
                }}
              >
                <UserIcon size={14} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <span style={{ fontWeight: 600 }}>{r.ownerName}</span>
                  {' '}<span style={{ color: 'var(--text-muted)', fontSize: 12 }}>
                    ····{r.accountNumber.slice(-4)} · {r.description}
                  </span>
                </div>
                <span className="num" style={{ color: 'var(--accent-green)', fontWeight: 600 }}>
                  +{formatGBP(r.amount)}
                </span>
                <span className="num" style={{ color: 'var(--text-muted)', fontSize: 11 }}>
                  {r.ts.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

export default TellerDepositPage;
