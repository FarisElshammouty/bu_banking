import React, { useState, useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { bankingAPI } from '../services/api';
import {
  Wallet, Activity, TrendingUp, ArrowUpRight, ArrowDownLeft,
  Send, Banknote, RotateCcw, CircleDot, Sparkles, PiggyBank,
  CreditCard, Zap,
} from 'lucide-react';
import { useCountUp } from '../hooks/useAnimations';
import useMouseSpotlight from '../hooks/useMouseSpotlight';
import useTilt from '../hooks/useTilt';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import Sparkline from '../components/Sparkline';
import { formatGBP, moneyToPence } from '../utils/money';

// Pick an icon per transaction type so the live-activity rail can
// colour-code itself without a chip lookup. (Kept local to the page so
// Dashboard stays self-contained.)
const TXN_ICON = {
  transfer: Send,
  deposit: ArrowDownLeft,
  withdrawal: Banknote,
  payment: Banknote,
  refund: RotateCcw,
  reversal: RotateCcw,
};
const iconFor = (type) => TXN_ICON[type] || CircleDot;

// Build a 14-point synthetic trend from the current balance — the real
// backend doesn't yet expose a balance-over-time endpoint, so we render
// a plausible "trajectory" that ends at the true total. When the
// endpoint lands, swap this for real data.
function buildTrend(finalValue) {
  const points = 14;
  const noise = [0.92, 0.88, 0.9, 0.86, 0.82, 0.87, 0.9, 0.84, 0.89, 0.93, 0.95, 0.97, 0.99, 1];
  const base = finalValue || 1;
  return noise.slice(0, points).map((n, i) => {
    // Small deterministic wobble so each point is distinct
    const wobble = Math.sin(i * 0.9) * 0.02;
    return Math.max(1, base * (n + wobble));
  });
}

const Dashboard = () => {
  const { user, role } = useAuth();
  const [accounts, setAccounts] = useState([]);
  const [transactions, setTransactions] = useState([]);
  const [loading, setLoading] = useState(true);

  const heroRef = useMouseSpotlight();
  const tiltA = useTilt(5);
  const tiltB = useTilt(5);
  const tiltC = useTilt(5);

  useEffect(() => {
    const fetchData = async () => {
      try {
        const [accRes, txnRes] = await Promise.all([
          bankingAPI.getAccounts(),
          bankingAPI.getTransactions({ page_size: 8 }),
        ]);
        setAccounts(accRes.data.results || accRes.data);
        setTransactions(txnRes.data.results || txnRes.data);
      } catch (err) {
        console.error('Dashboard load error:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchData();
  }, []);

  // Sum balances in integer pence (BigInt) to avoid float drift, then
  // hand a single Number to the count-up animation.
  const totalPence = accounts.reduce(
    (sum, acc) => sum + moneyToPence(acc.balance || '0'), 0n,
  );
  const totalBalance = Number(totalPence) / 100;

  const animatedBalance = useCountUp(loading ? 0 : totalBalance, 1400, 2);
  const animatedTxnCount = useCountUp(loading ? 0 : transactions.length, 900, 0);
  const animatedAccountCount = useCountUp(loading ? 0 : accounts.length, 700, 0);

  // Round-up pot total — a fun secondary metric.
  const totalRoundupPence = accounts.reduce(
    (sum, acc) => sum + moneyToPence(acc.round_up_pot || '0'), 0n,
  );
  const totalRoundup = Number(totalRoundupPence) / 100;
  const animatedRoundup = useCountUp(loading ? 0 : totalRoundup, 1100, 2);

  const trend = useMemo(() => buildTrend(totalBalance), [totalBalance]);

  const greeting = () => {
    const hour = new Date().getHours();
    if (hour < 12) return 'Good morning';
    if (hour < 18) return 'Good afternoon';
    return 'Good evening';
  };

  if (loading) return <SkeletonDashboard />;

  const firstName = user?.first_name || user?.fullName?.split(' ')[0] || 'there';

  return (
    <div className="page-enter">
      {/* Ticker */}
      <div className="ticker" aria-hidden="true">
        <span className="ticker-label">Live</span>
        <div className="ticker-track">
          <span>Total balance<b>{formatGBP(totalBalance)}</b><span className="up">+2.4%</span></span>
          <span>Accounts<b>{accounts.length}</b></span>
          <span>Recent txns<b>{transactions.length}</b></span>
          <span>Round-up pot<b>{formatGBP(totalRoundup)}</b><span className="up">growing</span></span>
          <span>Status<b>All systems go</b></span>
          {/* Duplicated for seamless loop */}
          <span>Total balance<b>{formatGBP(totalBalance)}</b><span className="up">+2.4%</span></span>
          <span>Accounts<b>{accounts.length}</b></span>
          <span>Recent txns<b>{transactions.length}</b></span>
          <span>Round-up pot<b>{formatGBP(totalRoundup)}</b><span className="up">growing</span></span>
          <span>Status<b>All systems go</b></span>
        </div>
      </div>

      {/* Page header */}
      <div className="page-header">
        <div>
          <h1 className="display">
            {greeting()}, <span style={{
              background: 'var(--grad-brand)',
              WebkitBackgroundClip: 'text',
              backgroundClip: 'text',
              color: 'transparent',
            }}>{firstName}</span>
          </h1>
          <p>Here's what's happening with your money today</p>
        </div>
        {role === 'customer' && (
          <Link to="/transfer" className="btn btn-primary" style={{ width: 'auto' }}>
            <ArrowUpRight size={16} /> Send Money
          </Link>
        )}
      </div>

      {/* Bento grid — hero + 3 metric tiles + live rail */}
      <div className="bento">
        {/* Hero balance (spans 8 cols on wide, spans row for 2 rows) */}
        <div
          ref={heroRef}
          className="spotlight-card hero-balance b-span-8 b-row-2"
        >
          <div className="hero-balance-head">
            <span className="hero-eyebrow">
              <span className="dot" /> Total Balance · Live
            </span>
            <div className="hero-actions">
              <Link to="/accounts" className="btn btn-secondary" style={{ padding: '6px 14px', fontSize: 13 }}>
                <CreditCard size={14} /> Accounts
              </Link>
              <Link to="/transactions" className="btn btn-secondary" style={{ padding: '6px 14px', fontSize: 13 }}>
                <Activity size={14} /> History
              </Link>
            </div>
          </div>

          <div className="hero-figure num">
            <span className="hero-figure-currency">£</span>
            <span>{animatedBalance}</span>
          </div>

          <div className="hero-sub">
            <span className="trend-pill up">
              <TrendingUp size={12} /> +2.4% this month
            </span>
            <span>Across {accounts.length} account{accounts.length !== 1 ? 's' : ''}</span>
          </div>

          <div className="hero-chart">
            <Sparkline data={trend} aria-label="Balance trend over the last 14 periods" />
          </div>
        </div>

        {/* Metric tiles stacked next to hero */}
        <div ref={tiltA} className="tilt-card metric-tile accent-cyan b-span-4">
          <div className="metric-label"><Activity size={13} /> Recent Activity</div>
          <div className="metric-value num">{animatedTxnCount}</div>
          <div className="metric-foot">
            <span className="trend-pill up"><TrendingUp size={11} /> Active</span>
            Last 30 days
          </div>
        </div>

        <div ref={tiltB} className="tilt-card metric-tile accent-purple b-span-4">
          <div className="metric-label"><PiggyBank size={13} /> Round-up Pot</div>
          <div className="metric-value num">£{animatedRoundup}</div>
          <div className="metric-foot">
            <span className="trend-pill up">
              <Sparkles size={11} /> Growing
            </span>
            Spare change savings
          </div>
        </div>

        {/* Accounts metric (spans full bottom row of the right column) */}
        <div ref={tiltC} className="tilt-card metric-tile accent-pink b-span-4">
          <div className="metric-label"><Wallet size={13} /> Open Accounts</div>
          <div className="metric-value num">{animatedAccountCount}</div>
          <div className="metric-foot">
            <span className="trend-pill up"><CircleDot size={11} /> All active</span>
            Good standing
          </div>
        </div>

        {/* Live activity rail — full width below hero */}
        <div className="live-rail b-span-8">
          <div className="live-rail-head">
            <span className="live-rail-title">
              <Zap size={14} style={{ color: 'var(--accent-cyan)' }} /> Live Activity
            </span>
            <Link to="/transactions" className="btn btn-secondary" style={{ padding: '4px 10px', fontSize: 12 }}>
              View all →
            </Link>
          </div>
          {transactions.length === 0 ? (
            <div className="empty-state" style={{ padding: '24px 0' }}>
              <p>No transactions yet.</p>
            </div>
          ) : (
            <div className="live-rail-items">
              {transactions.slice(0, 6).map((txn) => {
                const Icon = iconFor(txn.transaction_type);
                return (
                  <div key={txn.id} className={`live-rail-item ${txn.transaction_type}`}>
                    <span className="live-rail-icon"><Icon size={15} /></span>
                    <div className="live-rail-body">
                      <div className="live-rail-desc">
                        {txn.description || `${txn.transaction_type} ${txn.reference}`}
                      </div>
                      <div className="live-rail-ref">
                        {txn.reference} · {new Date(txn.created_at).toLocaleDateString('en-GB', {
                          day: 'numeric', month: 'short',
                        })}
                      </div>
                    </div>
                    <span className="live-rail-amount num">{formatGBP(txn.amount)}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Quick actions panel */}
        <div className="glass-card b-span-4" style={{ padding: 22, borderRadius: 'var(--radius-xl)' }}>
          <div className="live-rail-title" style={{ marginBottom: 14 }}>
            <Sparkles size={14} style={{ color: 'var(--accent-purple)' }} /> Quick Actions
          </div>
          {role === 'customer' ? (
            <>
              <Link to="/transfer" className="quick-action">
                <Send size={16} style={{ color: 'var(--accent-cyan)' }} /> New Transfer
              </Link>
              <Link to="/accounts" className="quick-action">
                <CreditCard size={16} style={{ color: 'var(--accent-green)' }} /> Manage Accounts
              </Link>
              <Link to="/goals" className="quick-action">
                <Sparkles size={16} style={{ color: 'var(--accent-purple)' }} /> Savings Goals
              </Link>
              <Link to="/wellness" className="quick-action">
                <TrendingUp size={16} style={{ color: 'var(--accent-pink)' }} /> Financial Wellness
              </Link>
            </>
          ) : (
            <>
              <Link to="/transactions" className="quick-action">
                <Activity size={16} style={{ color: 'var(--accent-cyan)' }} /> View Transactions
              </Link>
              <Link to="/accounts" className="quick-action">
                <CreditCard size={16} style={{ color: 'var(--accent-green)' }} /> All Accounts
              </Link>
            </>
          )}
        </div>
      </div>

      {/* Account cards (retain the premium card visual) */}
      <div style={{ marginBottom: 24 }}>
        <div className="section-heading">
          <h2>
            Your Accounts
            <span className="count-pill">{accounts.length}</span>
          </h2>
          <Link to="/accounts" className="btn btn-secondary" style={{ padding: '6px 14px', fontSize: 13 }}>
            Manage →
          </Link>
        </div>
        {accounts.length === 0 ? (
          <div className="card empty-state">
            <p>No accounts yet.</p>
            <Link to="/accounts" className="btn btn-primary" style={{ width: 'auto', marginTop: 12 }}>
              Open an Account
            </Link>
          </div>
        ) : (
          <div className="dashboard-grid">
            {accounts.map((acc) => (
              <div key={acc.id} className="account-card">
                <div className="account-type">{acc.account_type} Account</div>
                <div className="account-balance num">
                  {formatGBP(acc.balance)}
                </div>
                <div className="account-number">
                  {acc.sort_code} · {acc.account_number}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

export default Dashboard;
