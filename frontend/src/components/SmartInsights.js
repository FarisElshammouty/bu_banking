import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  TrendingUp, TrendingDown, AlertTriangle, Lightbulb, Target,
  Sparkles, ArrowUpRight,
} from 'lucide-react';
import { analyticsAPI } from '../services/api';
import { formatGBP } from '../utils/money';

/**
 * SmartInsights — personal forecasting + anomaly detection widget.
 *
 * Three panels stacked in a single bento card:
 *   • Month-end spending forecast (linear projection from running total)
 *   • Recent transactions anomalous to THIS user's pattern (>2σ above
 *     their personal mean)
 *   • Budget recommendations derived from 3-month median per category
 *
 * Falls back gracefully when there isn't enough data — new accounts
 * see a friendly "we'll have more to say after a few transactions"
 * empty state rather than zeros.
 */
const SmartInsights = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    analyticsAPI.getInsights()
      .then((res) => { if (!cancelled) setData(res.data); })
      .catch(() => { if (!cancelled) setData(null); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  if (loading) {
    return (
      <div className="glass-card" style={{ padding: 22, minHeight: 260 }}>
        <div className="metric-label">
          <Sparkles size={13} /> Smart Insights
        </div>
        <div style={{ marginTop: 16, color: 'var(--text-muted)' }}>Analysing your spending…</div>
      </div>
    );
  }

  if (!data) return null;

  const f = data.forecast || {};
  const projected = Number(f.projected_end_of_month || 0);
  const lastMonth = Number(f.last_month_total || 0);
  const deltaPct = f.delta_vs_last_month_pct;
  const anomalies = data.anomalies || [];
  const recs = data.budget_recommendations || [];

  return (
    <div className="glass-card" style={{ padding: 22 }}>
      <div className="metric-label" style={{ marginBottom: 14 }}>
        <Sparkles size={13} style={{ color: 'var(--accent-purple)' }} /> Smart Insights
      </div>

      {/* Forecast tile */}
      <div style={{
        padding: '14px 16px',
        borderRadius: 12,
        background: 'linear-gradient(135deg, rgba(0,212,255,0.08), rgba(168,85,247,0.05))',
        border: '1px solid rgba(0,212,255,0.18)',
        marginBottom: 12,
      }}>
        <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 4 }}>
          Projected month-end spend
        </div>
        <div className="num" style={{ fontSize: 26, fontWeight: 700, color: 'var(--text-primary)' }}>
          {formatGBP(projected)}
        </div>
        <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 4 }}>
          {f.spent_so_far && (
            <>£{f.spent_so_far} spent in {f.days_elapsed} day{f.days_elapsed !== 1 ? 's' : ''}</>
          )}
          {deltaPct != null && (
            <span style={{
              marginLeft: 8,
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              color: deltaPct > 0 ? 'var(--accent-red)' : 'var(--accent-green)',
              fontWeight: 600,
            }}>
              {deltaPct > 0 ? <TrendingUp size={11} /> : <TrendingDown size={11} />}
              {Math.abs(deltaPct).toFixed(0)}% vs last month
            </span>
          )}
        </div>
      </div>

      {/* Anomalies — only render if any */}
      {anomalies.length > 0 && (
        <div style={{ marginBottom: 12 }}>
          <div style={{
            display: 'flex', alignItems: 'center', gap: 6,
            fontSize: 12, color: 'var(--accent-orange)',
            textTransform: 'uppercase', letterSpacing: 1, marginBottom: 8,
            fontWeight: 600,
          }}>
            <AlertTriangle size={12} /> Unusual for you
          </div>
          {anomalies.slice(0, 3).map((a) => (
            <div key={a.id} style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              padding: '8px 12px',
              background: 'rgba(255,165,2,0.06)',
              borderRadius: 8,
              marginBottom: 6,
              fontSize: 13,
            }}>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {a.description || a.reference}
                </div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                  {a.sigmas_above_normal}σ above your normal (£{a.your_typical} typical)
                </div>
              </div>
              <div className="num" style={{ fontWeight: 600, color: 'var(--accent-orange)' }}>
                {formatGBP(a.amount)}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Budget recommendations — only render if any */}
      {recs.length > 0 && (
        <div>
          <div style={{
            display: 'flex', alignItems: 'center', gap: 6,
            fontSize: 12, color: 'var(--accent-cyan)',
            textTransform: 'uppercase', letterSpacing: 1, marginBottom: 8,
            fontWeight: 600,
          }}>
            <Lightbulb size={12} /> Suggested budgets
          </div>
          {recs.slice(0, 3).map((r) => (
            <div key={r.category} style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              padding: '8px 12px',
              background: 'rgba(0,212,255,0.05)',
              borderRadius: 8,
              marginBottom: 6,
              fontSize: 13,
            }}>
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 500 }}>{r.category}</div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                  Median £{r.median_monthly_spend} over {r.months_of_data} months
                </div>
              </div>
              <div style={{
                display: 'flex', alignItems: 'center', gap: 6,
                color: 'var(--accent-cyan)', fontWeight: 600, fontSize: 13,
              }}>
                <Target size={12} /> £{r.suggested_budget}/mo
              </div>
            </div>
          ))}
          <Link
            to="/budgets"
            style={{
              display: 'inline-flex', alignItems: 'center', gap: 4,
              fontSize: 12, color: 'var(--accent-cyan)',
              textDecoration: 'none', marginTop: 6,
            }}
          >
            Set up budgets <ArrowUpRight size={12} />
          </Link>
        </div>
      )}

      {/* Empty state — neither anomalies nor recommendations yet */}
      {anomalies.length === 0 && recs.length === 0 && (
        <div style={{
          padding: 12, fontSize: 13, color: 'var(--text-muted)',
          textAlign: 'center', lineHeight: 1.5,
        }}>
          We'll surface unusual spending and budget suggestions here once
          you have a few months of activity.
        </div>
      )}
    </div>
  );
};

export default SmartInsights;
