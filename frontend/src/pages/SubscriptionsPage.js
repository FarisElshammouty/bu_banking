import React, { useEffect, useState, useCallback } from 'react';
import {
  Repeat, AlertCircle, RefreshCw, Sparkles, Zap, AlertTriangle,
  TrendingDown, Calendar,
} from 'lucide-react';
import { analyticsAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import { formatGBP } from '../utils/money';

/**
 * Translate a numeric average-period (days between charges) into the
 * cadence label a human would actually use. Buckets are deliberately
 * generous so a slightly-jittery real-world subscription (a Netflix
 * billing job that runs Tuesday morning vs Thursday morning across
 * months) still reads as "monthly" instead of "every 31 days".
 *
 *   ≤ 8.5 days   → "weekly"          (7-day cycle)
 *   8.5–18 days  → "fortnightly"     (14-day cycle)
 *   18–45 days   → "monthly"         (~30-day cycle)
 *   45–75 days   → "every ~2 months"
 *   75–110 days  → "quarterly"       (~90-day cycle)
 *   110–200 days → "every few months"
 *   > 200 days   → "yearly"          (~365-day cycle)
 *
 * Falls back to "every Nd" only for ranges that don't map to any
 * common cadence (rare in practice — most subscriptions hit one of
 * the named buckets cleanly).
 */
const cadenceLabel = (days) => {
  const d = Number(days);
  if (!Number.isFinite(d) || d <= 0) return 'irregular';
  if (d <= 8.5) return 'weekly';
  if (d <= 18) return 'fortnightly';
  if (d <= 45) return 'monthly';
  if (d <= 75) return 'every ~2 months';
  if (d <= 110) return 'quarterly';
  if (d <= 200) return 'every few months';
  if (d <= 400) return 'yearly';
  return `every ${Math.round(d)} days`;
};

/**
 * SubscriptionsPage — auto-detected recurring charges.
 *
 * Backend clusters transactions by (merchant, amount) and surfaces
 * any cluster that's been charged at roughly monthly intervals at
 * least 3 times. We render two sections:
 *
 *   • Active subscriptions (charged in last 60 days)
 *   • Dormant subscriptions (no charge in 60+ days — likely cancellable)
 *
 * The dormant section is the value-add: zombie subscriptions are the
 * #1 thing customers find when they look at this kind of report.
 */

const SubscriptionsPage = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);

  const fetchAll = useCallback(async ({ background = false } = {}) => {
    if (background) setRefreshing(true);
    try {
      const res = await analyticsAPI.getSubscriptions();
      setData(res.data);
      setError('');
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to load subscriptions');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  if (loading) return <SkeletonDashboard />;
  if (error) {
    return (
      <div className="page-enter">
        <div className="alert alert-error" style={{ display: 'flex', gap: 10 }}>
          <AlertCircle size={18} /> {error}
        </div>
      </div>
    );
  }

  const subs = data?.subscriptions || [];
  const active = subs.filter((s) => !s.dormant);
  const dormant = subs.filter((s) => s.dormant);

  const monthlyActive = active.reduce((s, x) => s + Number(x.monthly_cost), 0);
  const annualActive = monthlyActive * 12;
  const dormantAnnual = dormant.reduce((s, x) => s + Number(x.annual_cost), 0);

  return (
    <div className="page-enter">
      <div className="page-header">
        <div>
          <h1 className="display">
            Recurring{' '}
            <span style={{
              background: 'var(--grad-brand)',
              WebkitBackgroundClip: 'text',
              backgroundClip: 'text',
              color: 'transparent',
            }}>
              Subscriptions
            </span>
          </h1>
          <p>Auto-detected from your transaction history</p>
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

      <div className="stat-grid" style={{ marginBottom: 24 }}>
        <div className="glass-card">
          <div className="metric-label"><Repeat size={13} /> Active subscriptions</div>
          <div className="metric-value num">{active.length}</div>
          <div className="metric-foot">{formatGBP(monthlyActive)}/mo · {formatGBP(annualActive)}/yr</div>
        </div>
        <div className="glass-card">
          <div className="metric-label"><AlertTriangle size={13} /> Dormant subscriptions</div>
          <div className="metric-value num">{dormant.length}</div>
          <div className="metric-foot">
            {dormant.length > 0
              ? `Wasting up to ${formatGBP(dormantAnnual)}/yr`
              : 'None — nicely managed'}
          </div>
        </div>
        <div className="glass-card">
          <div className="metric-label"><Calendar size={13} /> Annual commitment</div>
          <div className="metric-value num">{formatGBP(annualActive)}</div>
          <div className="metric-foot">if all active subs continue</div>
        </div>
      </div>

      {/* Dormant first — those need attention */}
      {dormant.length > 0 && (
        <>
          <div className="section-heading">
            <h2>
              Dormant — review these
              <span className="count-pill">{dormant.length}</span>
            </h2>
          </div>
          <div className="glass-card" style={{ padding: 0, overflow: 'hidden', marginBottom: 24 }}>
            {dormant.map((s) => (
              <SubscriptionRow key={s.merchant + s.amount} sub={s} dormant />
            ))}
          </div>
        </>
      )}

      <div className="section-heading">
        <h2>
          Active subscriptions
          <span className="count-pill">{active.length}</span>
        </h2>
      </div>
      {active.length === 0 ? (
        <div className="card empty-state" style={{ padding: 32 }}>
          <Sparkles size={20} style={{ color: 'var(--accent-cyan)', marginBottom: 8 }} />
          <h3 style={{ margin: 0, fontFamily: 'var(--font-display)' }}>No subscriptions detected</h3>
          <p style={{ color: 'var(--text-secondary)', marginTop: 8 }}>
            We look for charges that recur at roughly monthly intervals.
            Once a few months of activity has built up we'll surface
            anything we spot here.
          </p>
        </div>
      ) : (
        <div className="glass-card" style={{ padding: 0, overflow: 'hidden' }}>
          {active.map((s) => (
            <SubscriptionRow key={s.merchant + s.amount} sub={s} />
          ))}
        </div>
      )}
    </div>
  );
};

const SubscriptionRow = ({ sub, dormant = false }) => {
  const lastCharge = new Date(sub.last_charge_at);
  return (
    <div style={{
      display: 'flex',
      alignItems: 'center',
      gap: 14,
      padding: '14px 18px',
      borderTop: '1px solid var(--glass-border)',
      background: dormant ? 'rgba(255,165,2,0.04)' : undefined,
    }}>
      <div style={{
        width: 38, height: 38, borderRadius: 10,
        background: dormant ? 'rgba(255,165,2,0.15)' : 'rgba(168,85,247,0.12)',
        color: dormant ? 'var(--accent-orange)' : 'var(--accent-purple)',
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        flexShrink: 0,
      }}>
        {dormant ? <AlertTriangle size={16} /> : <Zap size={16} />}
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontWeight: 500, fontSize: 14 }}>
          {sub.merchant}
          {dormant && (
            <span className="trend-pill" style={{
              marginLeft: 8, fontSize: 10, padding: '1px 6px',
              background: 'rgba(255,165,2,0.15)',
              color: 'var(--accent-orange)',
              borderColor: 'rgba(255,165,2,0.3)',
            }}>
              <TrendingDown size={9} /> {sub.days_since_last_charge}d dormant
            </span>
          )}
        </div>
        <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
          {sub.occurrences} charges · {cadenceLabel(sub.avg_period_days)} · last on{' '}
          {lastCharge.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}
        </div>
      </div>
      <div style={{ textAlign: 'right' }}>
        <div className="num" style={{ fontWeight: 700, fontSize: 15 }}>
          {formatGBP(sub.monthly_cost)}
          <span style={{ fontSize: 10, color: 'var(--text-muted)', marginLeft: 4 }}>/mo</span>
        </div>
        <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
          {formatGBP(sub.annual_cost)}/yr
        </div>
      </div>
    </div>
  );
};

export default SubscriptionsPage;
