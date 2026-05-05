import React, { useState, useEffect, useMemo } from 'react';
import { bankingAPI } from '../services/api';
import { CreditCard, Plus, PiggyBank, ToggleLeft, ToggleRight, ArrowDownToLine, FileDown, Search, Users } from 'lucide-react';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import { formatGBP, moneyToPence } from '../utils/money';
import { useAuth } from '../context/AuthContext';

/**
 * AccountsPage — bank-account browser.
 *
 * Renders two distinct experiences depending on role:
 *
 *   • Customer  → "your accounts" — flat grid of cards with personal
 *                 actions (open account, toggle round-up, reclaim,
 *                 download statement).
 *
 *   • Staff     → "all customer accounts" — grouped by owner with a
 *     (admin /    customer-name search filter, owner shown as a card
 *      teller /   header, customer-only actions hidden because they
 *      compliance) would mutate someone else's account in confusing
 *                 ways (e.g. clicking "Open Account" as an admin
 *                 currently opens an admin account, which makes no
 *                 sense in this context).
 *
 * The serializer already exposes ``owner_name`` so this is a pure
 * client-side reshape.
 */
const AccountsPage = () => {
  const { isStaff } = useAuth();
  const [accounts, setAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [accountType, setAccountType] = useState('current');
  const [success, setSuccess] = useState('');
  const [filter, setFilter] = useState('');

  const fetchAccounts = async () => {
    try {
      const { data } = await bankingAPI.getAccounts();
      setAccounts(data.results || data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchAccounts(); }, []);

  const handleCreate = async () => {
    setCreating(true);
    try {
      await bankingAPI.createAccount({ account_type: accountType });
      setSuccess(`${accountType.charAt(0).toUpperCase() + accountType.slice(1)} account created successfully!`);
      fetchAccounts();
      setTimeout(() => setSuccess(''), 3000);
    } catch (err) {
      console.error(err);
    } finally {
      setCreating(false);
    }
  };

  const handleToggleRoundUp = async (accountId) => {
    try {
      await bankingAPI.toggleRoundUp(accountId);
      fetchAccounts();
    } catch (err) {
      console.error('Toggle round-up error:', err);
    }
  };

  const handleReclaimRoundUp = async (accountId) => {
    if (!window.confirm('Reclaim all round-up savings back to your main balance?')) return;
    try {
      await bankingAPI.reclaimRoundUp(accountId);
      setSuccess('Round-up savings reclaimed successfully!');
      fetchAccounts();
      setTimeout(() => setSuccess(''), 3000);
    } catch (err) {
      console.error('Reclaim error:', err);
    }
  };

  const handleDownloadStatement = async (accountId) => {
    try {
      const today = new Date();
      const year = today.getFullYear();
      const month = today.getMonth() + 1;
      // Use the shared axios client so the request interceptor adds
      // the in-memory access token. The earlier bare `fetch()` here
      // tried to read from localStorage, which we never write to —
      // every call ended up unauthenticated and 401'd silently.
      const { data: blob } = await bankingAPI.downloadStatement(accountId, year, month);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `ChaseGuard-Statement-${year}-${String(month).padStart(2, '0')}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error('Statement download failed:', err);
      const status = err?.response?.status;
      if (status === 404) setSuccess('No statement found for this month.');
      else setSuccess('Statement download failed. Check the console for details.');
      setTimeout(() => setSuccess(''), 4000);
    }
  };

  // Group accounts by owner for staff view; build a flat (filtered)
  // list for customer view. Memoised so the grouping doesn't run on
  // every keystroke in unrelated state.
  const { groupedByOwner, ownerCount, totalShown } = useMemo(() => {
    if (!isStaff) {
      return { groupedByOwner: null, ownerCount: 0, totalShown: accounts.length };
    }
    const q = filter.trim().toLowerCase();
    const matches = accounts.filter((a) => {
      if (!q) return true;
      const name = (a.owner_name || '').toLowerCase();
      const acct = (a.account_number || '').toLowerCase();
      return name.includes(q) || acct.includes(q);
    });
    const groups = new Map();
    matches.forEach((a) => {
      const key = a.owner || 'unknown';
      const label = a.owner_name || 'Unknown owner';
      if (!groups.has(key)) groups.set(key, { ownerName: label, accounts: [] });
      groups.get(key).accounts.push(a);
    });
    // Sort owners alphabetically; sort each owner's accounts by type
    // then balance so the "primary" current account leads.
    const sorted = Array.from(groups.entries())
      .sort(([, a], [, b]) => a.ownerName.localeCompare(b.ownerName))
      .map(([id, g]) => ({
        ownerId: id,
        ownerName: g.ownerName,
        accounts: g.accounts.slice().sort((a, b) => {
          if (a.account_type !== b.account_type) {
            return a.account_type === 'current' ? -1 : 1;
          }
          return Number(b.total_balance || b.balance || 0) - Number(a.total_balance || a.balance || 0);
        }),
      }));
    return {
      groupedByOwner: sorted,
      ownerCount: sorted.length,
      totalShown: matches.length,
    };
  }, [accounts, filter, isStaff]);

  if (loading) return <SkeletonDashboard />;

  // ── Single account-card renderer used by both staff + customer views ──
  const renderAccountCard = (acc) => (
    <div key={acc.id} className="account-card">
      <div className="account-type">{acc.account_type} Account</div>
      <div className="account-balance">
        {formatGBP(acc.total_balance || acc.balance)}
      </div>
      {acc.card_balance != null && (
        <div style={{
          fontSize: 12,
          color: 'var(--text-muted)',
          marginTop: 6,
          display: 'flex',
          gap: 10,
          flexWrap: 'wrap',
        }}>
          <span>Bank: <span className="num" style={{ color: 'var(--text-secondary)' }}>{formatGBP(acc.balance)}</span></span>
          <span>Card ····{acc.linked_card_number?.slice(-4)}: <span className="num" style={{ color: 'var(--accent-purple)' }}>{formatGBP(acc.card_balance)}</span></span>
        </div>
      )}
      <div className="account-number" style={{ marginTop: 8 }}>
        Sort: {acc.sort_code} | Acc: {acc.account_number}
      </div>
      <div style={{ marginTop: 12, fontSize: 12, color: 'var(--text-muted)' }}>
        {acc.currency} | {acc.status}
      </div>
      {/* Round-Up Section — customers only. Toggling another user's
          round-up settings would be confusing for staff. */}
      {!isStaff && (
        <div style={{
          marginTop: 12, paddingTop: 12,
          borderTop: '1px solid rgba(255,255,255,0.08)',
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          flexWrap: 'wrap', gap: 8,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
            <PiggyBank size={14} style={{ color: '#a855f7' }} />
            <span style={{ color: 'rgba(255,255,255,0.6)' }}>Round-Up Pot:</span>
            <span style={{ fontWeight: 600, color: '#a855f7' }}>
              {formatGBP(acc.round_up_pot || 0)}
            </span>
          </div>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <button
              className="btn"
              onClick={() => handleToggleRoundUp(acc.id)}
              title={acc.round_up_enabled ? 'Disable round-up' : 'Enable round-up'}
              style={{
                padding: '5px 10px', fontSize: 11,
                background: acc.round_up_enabled ? 'rgba(0, 255, 136, 0.10)' : 'rgba(255, 255, 255, 0.05)',
                color: acc.round_up_enabled ? '#00ff88' : 'rgba(255,255,255,0.55)',
                border: `1px solid ${acc.round_up_enabled ? 'rgba(0, 255, 136, 0.35)' : 'var(--glass-border)'}`,
                fontWeight: 600,
              }}
            >
              {acc.round_up_enabled ? <ToggleRight size={16} /> : <ToggleLeft size={16} />}
              <span style={{ marginLeft: 4 }}>{acc.round_up_enabled ? 'On' : 'Off'}</span>
            </button>
            {moneyToPence(acc.round_up_pot || 0) > 0n && (
              <button
                className="btn"
                onClick={() => handleReclaimRoundUp(acc.id)}
                title="Reclaim round-up savings"
                style={{
                  padding: '5px 10px', fontSize: 11,
                  background: 'rgba(255, 165, 2, 0.10)',
                  color: '#ffa502',
                  border: '1px solid rgba(255, 165, 2, 0.35)',
                  fontWeight: 600,
                }}
              >
                <ArrowDownToLine size={14} /> Reclaim
              </button>
            )}
            <button
              className="btn"
              onClick={() => handleDownloadStatement(acc.id)}
              title="Download PDF statement for this month"
              style={{
                padding: '5px 10px', fontSize: 11,
                background: 'rgba(0, 212, 255, 0.10)',
                color: 'var(--accent-cyan)',
                border: '1px solid rgba(0, 212, 255, 0.35)',
                fontWeight: 600,
              }}
            >
              <FileDown size={14} /> Statement
            </button>
          </div>
        </div>
      )}
      {/* Staff: show only the (read-only) statement download. */}
      {isStaff && (
        <div style={{
          marginTop: 12, paddingTop: 12,
          borderTop: '1px solid rgba(255,255,255,0.08)',
          display: 'flex', justifyContent: 'flex-end',
        }}>
          <button
            className="btn"
            onClick={() => handleDownloadStatement(acc.id)}
            title="Download PDF statement for this month"
            style={{
              padding: '6px 12px', fontSize: 12,
              background: 'rgba(0, 212, 255, 0.10)',
              color: 'var(--accent-cyan)',
              border: '1px solid rgba(0, 212, 255, 0.35)',
              fontWeight: 600,
            }}
          >
            <FileDown size={14} /> Statement
          </button>
        </div>
      )}
    </div>
  );

  // ── Staff view ──
  if (isStaff) {
    return (
      <div className="page-enter">
        <div className="page-header">
          <h1><CreditCard size={24} /> All Customer Accounts</h1>
          <div style={{
            display: 'flex', alignItems: 'center', gap: 14,
            color: 'var(--text-muted)', fontSize: 13,
          }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <Users size={14} /> {ownerCount} {ownerCount === 1 ? 'customer' : 'customers'}
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <CreditCard size={14} /> {totalShown} {totalShown === 1 ? 'account' : 'accounts'}
            </span>
          </div>
        </div>

        {success && <div className="alert alert-success">{success}</div>}

        {/* Customer search */}
        <div className="card" style={{ padding: '10px 14px', marginBottom: 18 }}>
          <div style={{
            display: 'flex', alignItems: 'center', gap: 10,
          }}>
            <Search size={16} style={{ color: 'var(--text-muted)' }} />
            <input
              type="text"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Filter by customer name or account number…"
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

        {groupedByOwner.length === 0 ? (
          <div className="card empty-state">
            <p>{filter ? `No accounts match "${filter}".` : 'No customer accounts yet.'}</p>
          </div>
        ) : (
          groupedByOwner.map((group) => {
            const totalDeposits = group.accounts.reduce(
              (sum, a) => sum + Number(a.total_balance || a.balance || 0),
              0,
            );
            return (
              <section key={group.ownerId} style={{ marginBottom: 28 }}>
                {/* Owner header — makes ownership unambiguous */}
                <div style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                  padding: '10px 14px', marginBottom: 12,
                  background: 'linear-gradient(135deg, rgba(0, 212, 255, 0.08), rgba(168, 85, 247, 0.06))',
                  border: '1px solid rgba(0, 212, 255, 0.18)',
                  borderRadius: 'var(--radius)',
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span style={{
                      width: 32, height: 32, borderRadius: '50%',
                      background: 'var(--grad-brand)', color: '#0f172a',
                      display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                      fontWeight: 700, fontSize: 13,
                    }}>
                      {group.ownerName.split(' ').slice(0, 2).map((p) => p[0]?.toUpperCase() || '').join('') || '?'}
                    </span>
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 15, color: 'var(--text-primary)' }}>
                        {group.ownerName}
                      </div>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                        {group.accounts.length} {group.accounts.length === 1 ? 'account' : 'accounts'}
                      </div>
                    </div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>
                      Total deposits
                    </div>
                    <div className="num" style={{ fontSize: 16, fontWeight: 700, color: 'var(--accent-cyan)' }}>
                      {formatGBP(totalDeposits)}
                    </div>
                  </div>
                </div>
                <div className="dashboard-grid">
                  {group.accounts.map(renderAccountCard)}
                </div>
              </section>
            );
          })
        )}
      </div>
    );
  }

  // ── Customer view (unchanged behaviour) ──
  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><CreditCard size={24} /> Bank Accounts</h1>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select value={accountType} onChange={(e) => setAccountType(e.target.value)}>
            <option value="current">Current Account</option>
            <option value="savings">Savings Account</option>
          </select>
          <button className="btn btn-primary" style={{ width: 'auto' }} onClick={handleCreate} disabled={creating}>
            <Plus size={16} /> {creating ? 'Creating...' : 'Open Account'}
          </button>
        </div>
      </div>

      {success && <div className="alert alert-success">{success}</div>}

      {accounts.length === 0 ? (
        <div className="card empty-state">
          <p>No accounts yet. Open your first account above.</p>
        </div>
      ) : (
        <div className="dashboard-grid">
          {accounts.map(renderAccountCard)}
        </div>
      )}
    </div>
  );
};

export default AccountsPage;
