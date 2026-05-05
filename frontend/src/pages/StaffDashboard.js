import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Link } from 'react-router-dom';
import {
  Users, Activity, ShieldAlert, Wifi, ArrowUpRight, ArrowDownLeft,
  TrendingUp, AlertTriangle, Clock, Building2, FileWarning,
  CreditCard, Send, Banknote, RotateCcw, CircleDot, Sparkles,
  Zap, Layers, Eye, RefreshCw,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import {
  bankingAPI, fraudAPI, paymentCardsAPI,
} from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import AnimatedNumber from '../components/AnimatedNumber';
import { formatGBP, moneyToPence } from '../utils/money';

/**
 * StaffDashboard — bank-operations control center for admin / teller /
 * compliance roles.
 *
 * Deliberately a different visual identity from the customer Dashboard:
 *
 *   • Customer dashboard = bento grid, big personal balance, smart
 *     insights. Reads as "your money".
 *   • Staff dashboard    = grid of operational KPIs, live feed of
 *     bank-wide activity, action surfaces. Reads as "your bank".
 *
 * Pulls from several APIs in parallel and re-polls every 20s so the
 * activity feed feels live without needing SSE wiring.
 */

const POLL_MS = 20000;
const TXN_ICON = {
  transfer: Send,
  deposit: ArrowDownLeft,
  withdrawal: Banknote,
  payment: Banknote,
  refund: RotateCcw,
  reversal: RotateCcw,
};
const iconFor = (type) => TXN_ICON[type] || CircleDot;

const fmtRelative = (iso) => {
  if (!iso) return '';
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
};

const StaffDashboard = () => {
  const { user, role } = useAuth();
  const [accounts, setAccounts] = useState([]);
  const [transactions, setTransactions] = useState([]);
  const [fraudData, setFraudData] = useState(null);
  const [networkData, setNetworkData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const fetchAll = useCallback(async ({ background = false } = {}) => {
    if (background) setRefreshing(true);
    try {
      // Parallel fetch — all four APIs are independent, no need to chain.
      // Each Promise wrapped in a catch so one slow/broken endpoint
      // doesn't blank the whole dashboard.
      const [accRes, txnRes, fraudRes, netRes] = await Promise.all([
        bankingAPI.getAccounts().catch(() => ({ data: [] })),
        bankingAPI.getTransactions({ page_size: 15 }).catch(() => ({ data: [] })),
        // Fraud dashboard is admin/compliance only — silently no-op for tellers
        (role === 'admin' || role === 'compliance')
          ? fraudAPI.getDashboard().catch(() => ({ data: null }))
          : Promise.resolve({ data: null }),
        // Payment-cards inventory is admin only
        role === 'admin'
          ? paymentCardsAPI.getCards().catch(() => ({ data: null }))
          : Promise.resolve({ data: null }),
      ]);
      setAccounts(accRes.data?.results || accRes.data || []);
      setTransactions(txnRes.data?.results || txnRes.data || []);
      setFraudData(fraudRes.data);
      setNetworkData(netRes.data);
      setError('');
    } catch (err) {
      setError('Failed to load dashboard data');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [role]);

  useEffect(() => {
    fetchAll();
    const id = setInterval(() => fetchAll({ background: true }), POLL_MS);
    return () => clearInterval(id);
  }, [fetchAll]);

  // ── Computed metrics ──
  const totalDeposits = useMemo(() => {
    const totalPence = accounts.reduce(
      (sum, a) => sum + moneyToPence(a.balance || '0'),
      0n,
    );
    return Number(totalPence) / 100;
  }, [accounts]);

  // Unique customer count (some users have multiple accounts)
  const customerCount = useMemo(() => {
    const owners = new Set(
      accounts.map((a) => a.owner?.id || a.owner).filter(Boolean),
    );
    return owners.size;
  }, [accounts]);

  // Today's activity
  const todayStats = useMemo(() => {
    const today = new Date().toDateString();
    const todays = transactions.filter((t) =>
      new Date(t.created_at).toDateString() === today
    );
    const value = todays.reduce(
      (s, t) => s + Number(t.amount || 0),
      0,
    );
    return { count: todays.length, value };
  }, [transactions]);

  // "Issues requiring attention" — combined fraud + pending count
  const openIssues = useMemo(() => {
    if (!fraudData) return 0;
    return (fraudData.open_alerts || 0) + (fraudData.pending_transactions || 0);
  }, [fraudData]);

  if (loading) return <SkeletonDashboard />;

  const greeting = () => {
    const hour = new Date().getHours();
    if (hour < 12) return 'Good morning';
    if (hour < 18) return 'Good afternoon';
    return 'Good evening';
  };

  const firstName = user?.first_name || user?.full_name?.split(' ')[0] || 'team';

  return (
    <div className="page-enter">
      {/* Header — identifies the role + provides a refresh affordance */}
      <div className="page-header">
        <div>
          <h1 className="display">
            {greeting()},{' '}
            <span style={{
              background: 'var(--grad-brand)',
              WebkitBackgroundClip: 'text',
              backgroundClip: 'text',
              color: 'transparent',
            }}>
              {firstName}
            </span>
          </h1>
          <p>
            <span style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '2px 10px',
              borderRadius: 999,
              background: 'rgba(0,212,255,0.12)',
              color: 'var(--accent-cyan)',
              fontSize: 11,
              textTransform: 'uppercase',
              letterSpacing: 1,
              fontWeight: 600,
              marginRight: 10,
            }}>
              {role} console
            </span>
            Bank-wide operations · live since you logged in
          </p>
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

      {error && (
        <div className="alert alert-error" style={{ marginBottom: 16 }}>
          <AlertTriangle size={16} /> {error}
        </div>
      )}

      {/* Top KPI strip — 4 columns, role-aware */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(4, 1fr)',
        gap: 16,
        marginBottom: 24,
      }}>
        <KpiTile
          label="Total Deposits"
          value={<AnimatedNumber value={totalDeposits} format={formatGBP} duration={1200} decimals={2} />}
          foot={`Across ${accounts.length} accounts`}
          icon={<Banknote size={16} />}
          color="var(--accent-cyan)"
        />
        <KpiTile
          label="Active Customers"
          value={<AnimatedNumber value={customerCount} duration={600} />}
          foot="With at least one account"
          icon={<Users size={16} />}
          color="var(--accent-green)"
        />
        <KpiTile
          label="Today's Activity"
          value={<AnimatedNumber value={todayStats.count} duration={500} />}
          foot={`${formatGBP(todayStats.value)} moved`}
          icon={<Activity size={16} />}
          color="var(--accent-purple)"
        />
        <KpiTile
          label="Needs Attention"
          value={<AnimatedNumber value={openIssues} duration={500} />}
          foot={
            (role === 'admin' || role === 'compliance')
              ? `${fraudData?.open_alerts || 0} alerts · ${fraudData?.pending_transactions || 0} pending`
              : 'Compliance & admin only'
          }
          icon={<ShieldAlert size={16} />}
          color={openIssues > 0 ? 'var(--accent-orange)' : 'var(--accent-muted)'}
          link={openIssues > 0 ? '/fraud' : null}
        />
      </div>

      {/* Two-column row: live transaction feed (wide) + admin actions (narrow) */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: '1.6fr 1fr',
        gap: 24,
        marginBottom: 24,
      }}>
        {/* Live transaction feed */}
        <div className="glass-card" style={{ padding: 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
            <div className="metric-label">
              <Zap size={13} style={{ color: 'var(--accent-cyan)' }} />
              Live Transaction Feed · Bank-Wide
            </div>
            <Link to="/transactions" className="btn btn-secondary" style={{ padding: '4px 10px', fontSize: 11 }}>
              View all →
            </Link>
          </div>
          {transactions.length === 0 ? (
            <div style={{ padding: 24, color: 'var(--text-muted)', textAlign: 'center' }}>
              No recent transactions.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {transactions.slice(0, 10).map((t) => {
                const Icon = iconFor(t.transaction_type);
                return (
                  <div key={t.id} style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 12,
                    padding: '10px 12px',
                    background: 'var(--glass-bg)',
                    borderRadius: 10,
                    border: '1px solid var(--glass-border)',
                  }}>
                    <span style={{
                      width: 30,
                      height: 30,
                      borderRadius: '50%',
                      background: 'rgba(0,212,255,0.1)',
                      color: 'var(--accent-cyan)',
                      display: 'inline-flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                    }}>
                      <Icon size={14} />
                    </span>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: 13, fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {t.description || `${t.transaction_type} ${t.reference}`}
                      </div>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                        {t.reference} · {fmtRelative(t.created_at)}
                      </div>
                    </div>
                    <span className="num" style={{ fontWeight: 600, fontSize: 14 }}>
                      {formatGBP(t.amount)}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Quick admin actions */}
        <div className="glass-card" style={{ padding: 20 }}>
          <div className="metric-label" style={{ marginBottom: 14 }}>
            <Sparkles size={13} style={{ color: 'var(--accent-purple)' }} />
            Quick Actions
          </div>
          {role === 'admin' && (
            <>
              <ActionRow to="/payment-cards" icon={Wifi} color="var(--accent-cyan)" label="Issue NFC card" />
              <ActionRow to="/network" icon={Building2} color="var(--accent-purple)" label="Network directory" />
              <ActionRow to="/admin" icon={Activity} color="var(--accent-green)" label="System health" />
              <ActionRow to="/fraud" icon={ShieldAlert} color="var(--accent-orange)" label="Fraud center" />
              <ActionRow to="/businesses" icon={Building2} color="var(--accent-pink)" label="Manage businesses" />
              <ActionRow to="/reports/top-spenders" icon={TrendingUp} color="var(--accent-cyan)" label="Top spenders report" />
            </>
          )}
          {role === 'compliance' && (
            <>
              <ActionRow to="/fraud" icon={ShieldAlert} color="var(--accent-orange)" label="Fraud center" />
              <ActionRow to="/fraud/alerts" icon={AlertTriangle} color="var(--accent-red)" label="Open alerts" />
              <ActionRow to="/fraud/pending" icon={Clock} color="var(--accent-purple)" label="Pending approvals" />
              <ActionRow to="/network" icon={Building2} color="var(--accent-cyan)" label="Network directory" />
              <ActionRow to="/transactions" icon={Activity} color="var(--accent-green)" label="All transactions" />
              <ActionRow to="/businesses" icon={FileWarning} color="var(--accent-pink)" label="Sanctioned check" />
            </>
          )}
          {role === 'teller' && (
            <>
              <ActionRow to="/accounts" icon={Users} color="var(--accent-cyan)" label="Customer accounts" />
              <ActionRow to="/transactions" icon={Activity} color="var(--accent-green)" label="Recent transactions" />
              <ActionRow to="/businesses" icon={Building2} color="var(--accent-purple)" label="Merchant directory" />
            </>
          )}
        </div>
      </div>

      {/* Bottom row: card-network + fraud snapshots, side-by-side */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: '1fr 1fr',
        gap: 24,
      }}>
        {/* Card network state — admin only */}
        {role === 'admin' && networkData && (
          <div className="glass-card" style={{ padding: 22 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
              <div className="metric-label">
                <CreditCard size={13} style={{ color: 'var(--accent-cyan)' }} />
                NFC Card Network
              </div>
              <Link to="/payment-cards" className="btn btn-secondary" style={{ padding: '4px 10px', fontSize: 11 }}>
                Manage →
              </Link>
            </div>
            <div style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(3, 1fr)',
              gap: 10,
              marginBottom: 14,
            }}>
              <SubMetric
                label="Issued"
                value={`${networkData.cards?.length || 0} / 10`}
                color="var(--accent-cyan)"
              />
              <SubMetric
                label="Spendable"
                value={formatGBP(networkData.current_spendable)}
                color="var(--accent-green)"
              />
              <SubMetric
                label="Budget"
                value={formatGBP(networkData.total_budget)}
                color="var(--accent-purple)"
              />
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              Cards drained: {networkData.cards?.filter((c) => Number(c.balance) <= 0).length || 0} ·
              Active: {networkData.cards?.filter((c) => Number(c.balance) > 0).length || 0}
            </div>
          </div>
        )}

        {/* Fraud snapshot — admin + compliance */}
        {(role === 'admin' || role === 'compliance') && fraudData && (
          <div className="glass-card" style={{ padding: 22 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
              <div className="metric-label">
                <ShieldAlert size={13} style={{ color: 'var(--accent-orange)' }} />
                Fraud Snapshot · Last 24h
              </div>
              <Link to="/fraud" className="btn btn-secondary" style={{ padding: '4px 10px', fontSize: 11 }}>
                Investigate →
              </Link>
            </div>
            <div style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(3, 1fr)',
              gap: 10,
              marginBottom: 14,
            }}>
              <SubMetric
                label="Open alerts"
                value={fraudData.open_alerts || 0}
                color={fraudData.open_alerts > 0 ? 'var(--accent-red)' : 'var(--accent-green)'}
              />
              <SubMetric
                label="Pending txns"
                value={fraudData.pending_transactions || 0}
                color={fraudData.pending_transactions > 0 ? 'var(--accent-orange)' : 'var(--accent-green)'}
              />
              <SubMetric
                label="Resolved 30d"
                value={fraudData.resolved_30d || 0}
                color="var(--accent-cyan)"
              />
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              Active rules: {fraudData.active_rules || 0} · Avg risk score 30d: {Math.round(fraudData.avg_risk_30d || 0)}/100
            </div>
          </div>
        )}

        {/* Teller-only fallback so the row isn't empty */}
        {role === 'teller' && (
          <div className="glass-card" style={{ padding: 22, gridColumn: '1 / -1' }}>
            <div className="metric-label" style={{ marginBottom: 14 }}>
              <Layers size={13} /> Customer Snapshot
            </div>
            <div style={{ fontSize: 13, color: 'var(--text-secondary)', lineHeight: 1.6 }}>
              {customerCount} customer{customerCount !== 1 ? 's' : ''} on file with{' '}
              <b className="num">{formatGBP(totalDeposits)}</b> in deposits.
              {' '}
              {todayStats.count > 0
                ? `${todayStats.count} transactions today moving ${formatGBP(todayStats.value)}.`
                : 'No transactions today yet.'}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

// ──────────────────────────────────────────────────────────────────────
// Small subcomponents
// ──────────────────────────────────────────────────────────────────────

const KpiTile = ({ label, value, foot, icon, color, link }) => {
  const inner = (
    <div className="glass-card" style={{
      padding: 18,
      borderTop: `2px solid ${color}`,
      cursor: link ? 'pointer' : 'default',
      transition: 'transform 0.18s ease',
      height: '100%',
    }}>
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        marginBottom: 6,
      }}>
        <span style={{
          fontSize: 11,
          color: 'var(--text-muted)',
          textTransform: 'uppercase',
          letterSpacing: 1,
          fontWeight: 600,
        }}>
          {label}
        </span>
        <span style={{ color }}>{icon}</span>
      </div>
      <div className="num" style={{
        fontFamily: 'var(--font-display)',
        fontSize: 28,
        fontWeight: 700,
        marginBottom: 4,
        color: 'var(--text-primary)',
      }}>
        {value}
      </div>
      <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
        {foot}
      </div>
    </div>
  );
  if (link) {
    return (
      <Link to={link} style={{ textDecoration: 'none' }}>
        {inner}
      </Link>
    );
  }
  return inner;
};

const ActionRow = ({ to, icon: Icon, color, label }) => (
  <Link to={to} className="quick-action">
    <Icon size={16} style={{ color }} /> {label}
  </Link>
);

const SubMetric = ({ label, value, color }) => (
  <div style={{
    padding: '10px 12px',
    background: 'rgba(255,255,255,0.04)',
    borderRadius: 10,
    border: '1px solid var(--glass-border)',
  }}>
    <div style={{
      fontSize: 10,
      color: 'var(--text-muted)',
      textTransform: 'uppercase',
      letterSpacing: 1,
      marginBottom: 4,
    }}>
      {label}
    </div>
    <div className="num" style={{
      fontSize: 18,
      fontWeight: 700,
      color: color || 'var(--text-primary)',
    }}>
      {value}
    </div>
  </div>
);

export default StaffDashboard;
