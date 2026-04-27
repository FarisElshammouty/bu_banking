import React, { useState, useEffect } from 'react';
import { adminAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import {
  Users, Shield, CreditCard, Activity, AlertTriangle,
  CheckCircle2, KeyRound, Database, Clock, TrendingUp,
} from 'lucide-react';
import {
  LineChart, Line, AreaChart, Area, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, Legend,
} from 'recharts';

const POLL_INTERVAL_MS = 30000;

const fmtGbp = (n) =>
  new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency: 'GBP',
    maximumFractionDigits: 0,
  }).format(Number(n) || 0);

const fmtDate = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleDateString('en-GB', { month: 'short', day: 'numeric' });
};

const AdminDashboardPage = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [health, setHealth] = useState(null);

  useEffect(() => {
    let cancelled = false;

    const fetchAll = async () => {
      try {
        const [dash, hp] = await Promise.all([
          adminAPI.getDashboard(),
          adminAPI.getHealth(),
        ]);
        if (cancelled) return;
        setData(dash.data);
        setHealth(hp.data);
        setError('');
      } catch (err) {
        if (cancelled) return;
        const msg = err.response?.status === 403
          ? 'You need admin privileges to view this page.'
          : 'Failed to load dashboard.';
        setError(msg);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    fetchAll();
    const interval = setInterval(fetchAll, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  if (loading) return <SkeletonDashboard />;
  if (error) return <div className="alert alert-error" role="alert">{error}</div>;
  if (!data) return null;

  const activityData = (data.activity_30d || []).map((row) => ({
    date: fmtDate(row.date),
    count: row.count,
    volume: Number(row.volume),
    flagged: row.flagged,
  }));
  const alertsData = (data.alerts_curve_30d || []).map((row) => ({
    date: fmtDate(row.date),
    count: row.count,
  }));

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><Activity size={24} /> System Health</h1>
        <span
          className={`badge ${health?.status === 'ok' ? 'badge-live' : 'badge-error'}`}
          aria-label={`System status: ${health?.status}`}
        >
          {health?.status === 'ok' ? 'ALL SYSTEMS OPERATIONAL' : 'DEGRADED'}
        </span>
      </div>

      {/* ── KPI Tiles ── */}
      <div className="fraud-stat-grid">
        <div className="stat-card">
          <div className="stat-label"><Users size={14} /> Total Users</div>
          <div className="stat-value">{data.users.total}</div>
          <div className="stat-sub">
            {data.users.customers} customers · {data.users.staff} staff
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-label"><KeyRound size={14} /> 2FA Adoption</div>
          <div className="stat-value">
            {data.users.total
              ? Math.round((100 * data.users.two_fa_enabled) / data.users.total)
              : 0}%
          </div>
          <div className="stat-sub">
            {data.users.two_fa_enabled} of {data.users.total} accounts
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-label"><CreditCard size={14} /> Balance Held</div>
          <div className="stat-value">{fmtGbp(data.accounts.total_balance_held)}</div>
          <div className="stat-sub">
            across {data.accounts.active} active accounts
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-label"><TrendingUp size={14} /> Volume (24h)</div>
          <div className="stat-value">{fmtGbp(data.transactions.volume_24h)}</div>
          <div className="stat-sub">
            {data.transactions.count_24h} transactions
          </div>
        </div>
        <div className="stat-card red">
          <div className="stat-label"><AlertTriangle size={14} /> Open Fraud Alerts</div>
          <div className="stat-value" style={{ color: 'var(--accent-red)' }}>
            {data.fraud.open_alerts}
          </div>
          <div className="stat-sub">
            {data.fraud.alerts_24h} new in last 24h · FPR {data.fraud.false_positive_rate_30d}%
          </div>
        </div>
        <div className="stat-card orange">
          <div className="stat-label"><Shield size={14} /> Failed Logins (24h)</div>
          <div className="stat-value" style={{ color: 'var(--accent-orange)' }}>
            {data.audit.failed_logins_24h}
          </div>
          <div className="stat-sub">
            {data.audit.entries_24h} total audit entries
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-label"><Clock size={14} /> Pending Transactions</div>
          <div className="stat-value">{data.transactions.pending}</div>
          <div className="stat-sub">
            {data.transactions.flagged} currently flagged
          </div>
        </div>
        <div className="stat-card green">
          <div className="stat-label"><CheckCircle2 size={14} /> Verified Users</div>
          <div className="stat-value" style={{ color: 'var(--accent-green)' }}>
            {data.users.verified}
          </div>
          <div className="stat-sub">KYC-verified accounts</div>
        </div>
      </div>

      {/* ── Activity Chart ── */}
      <div className="glass-card" style={{ marginTop: 20 }}>
        <h2 style={{ fontSize: 16, fontWeight: 600, marginBottom: 20 }}>
          30-Day Transaction Activity
        </h2>
        <ResponsiveContainer width="100%" height={260}>
          <AreaChart data={activityData}>
            <defs>
              <linearGradient id="txnVolume" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--accent-cyan, #2E86C1)" stopOpacity={0.4} />
                <stop offset="100%" stopColor="var(--accent-cyan, #2E86C1)" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
            <XAxis dataKey="date" tick={{ fontSize: 11 }} />
            <YAxis tick={{ fontSize: 11 }} />
            <Tooltip
              contentStyle={{ background: 'var(--bg-card, #111)', border: '1px solid #333' }}
              formatter={(value, name) =>
                name === 'volume' ? fmtGbp(value) : value
              }
            />
            <Legend />
            <Area
              type="monotone"
              dataKey="volume"
              stroke="var(--accent-cyan, #2E86C1)"
              fillOpacity={1}
              fill="url(#txnVolume)"
              name="Volume (£)"
            />
            <Line
              type="monotone"
              dataKey="count"
              stroke="var(--accent-green, #27AE60)"
              name="Count"
              dot={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>

      {/* ── Alerts Curve + Risky Accounts ── */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20, marginTop: 20 }}>
        <div className="glass-card">
          <h2 style={{ fontSize: 16, fontWeight: 600, marginBottom: 20 }}>
            Fraud Alerts (30d)
          </h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={alertsData}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip
                contentStyle={{ background: 'var(--bg-card, #111)', border: '1px solid #333' }}
              />
              <Line
                type="monotone"
                dataKey="count"
                stroke="var(--accent-red, #E74C3C)"
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>

        <div className="glass-card">
          <h2 style={{ fontSize: 16, fontWeight: 600, marginBottom: 20 }}>
            Highest-Risk Accounts (30d)
          </h2>
          {data.top_risky_accounts.length === 0 ? (
            <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>
              No flagged accounts in the last 30 days.
            </div>
          ) : (
            <table style={{ width: '100%', fontSize: 13 }}>
              <thead>
                <tr style={{ textAlign: 'left', color: 'var(--text-muted)' }}>
                  <th>Account</th>
                  <th>Owner</th>
                  <th style={{ textAlign: 'right' }}>Alerts</th>
                  <th style={{ textAlign: 'right' }}>Avg&nbsp;Risk</th>
                </tr>
              </thead>
              <tbody>
                {data.top_risky_accounts.map((r) => (
                  <tr key={r.account_id}>
                    <td style={{ fontFamily: 'monospace' }}>****{r.account_number.slice(-4)}</td>
                    <td>{r.owner_email}</td>
                    <td style={{ textAlign: 'right' }}>{r.alert_count}</td>
                    <td style={{ textAlign: 'right', color: 'var(--accent-red, #E74C3C)' }}>
                      {r.avg_risk_score}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* ── Footer timestamp ── */}
      <div style={{ textAlign: 'right', fontSize: 12, color: 'var(--text-muted)', marginTop: 12 }}>
        <Database size={11} style={{ display: 'inline', verticalAlign: 'middle' }} />
        {' '}Live · refreshed every 30s · last update{' '}
        {data.generated_at ? new Date(data.generated_at).toLocaleTimeString() : '—'}
      </div>
    </div>
  );
};

export default AdminDashboardPage;
