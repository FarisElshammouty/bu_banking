import React, { useState, useEffect } from 'react';
import { analyticsAPI } from '../services/api';
import { Heart, Wallet, Target, TrendingUp, AlertCircle } from 'lucide-react';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import {
  PieChart, Pie, Cell, ResponsiveContainer, Tooltip, Legend,
} from 'recharts';

const formatMoney = (v) =>
  `\u00A3${Number(v || 0).toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const WellnessPage = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const load = async () => {
      try {
        const res = await analyticsAPI.getWellness();
        setData(res.data);
      } catch (err) {
        setError('Failed to load wellness summary');
      } finally {
        setLoading(false);
      }
    };
    load();
  }, []);

  if (loading) return <SkeletonDashboard />;
  if (error) return (
    <div className="glass-card empty-state"><p>{error}</p></div>
  );
  if (!data) return null;

  const categoryChartData = (data.category_breakdown || [])
    .filter((c) => parseFloat(c.amount) > 0)
    .map((c) => ({
      name: c.name,
      value: parseFloat(c.amount),
      color: c.color,
    }));

  const uncategorised = parseFloat(data.uncategorised_spending || 0);
  if (uncategorised > 0) {
    categoryChartData.push({
      name: 'Uncategorised',
      value: uncategorised,
      color: '#95A5A6',
    });
  }

  const savings = data.savings_summary || {};
  const savingsPct = parseFloat(savings.total_target || 0) > 0
    ? (parseFloat(savings.total_saved) / parseFloat(savings.total_target)) * 100
    : 0;

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><Heart size={24} /> Financial Wellness</h1>
      </div>

      {/* Summary row */}
      <div className="stat-grid" style={{ marginBottom: 20 }}>
        <div className="glass-card stat-card">
          <div className="stat-label">Spent This Month</div>
          <div className="stat-value">{formatMoney(data.total_spent_this_month)}</div>
        </div>
        <div className="glass-card stat-card">
          <div className="stat-label">Active Budgets</div>
          <div className="stat-value">{(data.budgets || []).length}</div>
        </div>
        <div className="glass-card stat-card">
          <div className="stat-label">Total Saved</div>
          <div className="stat-value">{formatMoney(savings.total_saved)}</div>
        </div>
        <div className="glass-card stat-card">
          <div className="stat-label">Active Goals</div>
          <div className="stat-value">{savings.active_goals || 0}</div>
        </div>
      </div>

      {/* Two-column layout */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20, marginBottom: 20 }}>
        {/* Category breakdown */}
        <div className="glass-card">
          <h2 style={{ fontSize: 16, fontWeight: 600, marginBottom: 16, display: 'flex', alignItems: 'center', gap: 8 }}>
            <TrendingUp size={16} /> Spending by Category
          </h2>
          {categoryChartData.length === 0 ? (
            <div className="empty-state"><p>No spending recorded this month</p></div>
          ) : (
            <ResponsiveContainer width="100%" height={280}>
              <PieChart>
                <Pie
                  data={categoryChartData}
                  dataKey="value"
                  nameKey="name"
                  cx="50%" cy="50%"
                  innerRadius={60}
                  outerRadius={100}
                  paddingAngle={2}
                >
                  {categoryChartData.map((entry, idx) => (
                    <Cell key={idx} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    background: 'rgba(15,15,35,0.95)',
                    border: '1px solid rgba(0, 212, 255, 0.25)',
                    borderRadius: 8,
                    boxShadow: '0 12px 32px rgba(0,0,0,0.5)',
                    padding: '8px 12px',
                  }}
                  // contentStyle.color only sets the wrapper colour;
                  // Recharts uses separate styles for the item rows
                  // and the label above them. Without these explicit
                  // overrides each row falls back to a near-black
                  // default that's invisible on our dark surface.
                  itemStyle={{ color: '#e2e8f0', fontSize: 13 }}
                  labelStyle={{ color: 'var(--accent-cyan)', fontWeight: 600, marginBottom: 4 }}
                  formatter={(v) => formatMoney(v)}
                />
                <Legend
                  wrapperStyle={{ fontSize: 12 }}
                  // Same story for legend items — wrap each one in a
                  // span with explicit colour so it isn't legible by
                  // accident only on certain backgrounds.
                  formatter={(value) => (
                    <span style={{ color: '#e2e8f0' }}>{value}</span>
                  )}
                />
              </PieChart>
            </ResponsiveContainer>
          )}
        </div>

        {/* Savings overview */}
        <div className="glass-card">
          <h2 style={{ fontSize: 16, fontWeight: 600, marginBottom: 16, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Target size={16} /> Savings Progress
          </h2>
          <div style={{ textAlign: 'center', padding: '20px 0' }}>
            <div style={{ fontSize: 36, fontWeight: 700, color: '#00d4ff' }}>
              {savingsPct.toFixed(0)}%
            </div>
            <div style={{ fontSize: 14, color: 'rgba(255,255,255,0.6)', marginTop: 4 }}>
              of combined goals
            </div>
            <div style={{ marginTop: 20, height: 10, background: 'rgba(255,255,255,0.05)', borderRadius: 5, overflow: 'hidden' }}>
              <div style={{
                width: `${Math.min(100, savingsPct)}%`,
                height: '100%',
                background: 'linear-gradient(90deg, #00d4ff, #2ECC71)',
                transition: 'width 0.5s ease',
              }} />
            </div>
            <div style={{ marginTop: 12, fontSize: 14, color: 'rgba(255,255,255,0.7)' }}>
              {formatMoney(savings.total_saved)} / {formatMoney(savings.total_target)}
            </div>
            <div style={{ marginTop: 16, display: 'flex', justifyContent: 'space-around' }}>
              <div>
                <div style={{ fontSize: 20, fontWeight: 700, color: '#fff' }}>{savings.active_goals || 0}</div>
                <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.5)' }}>Active</div>
              </div>
              <div>
                <div style={{ fontSize: 20, fontWeight: 700, color: '#2ECC71' }}>{savings.completed_goals || 0}</div>
                <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.5)' }}>Completed</div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Budgets */}
      <div className="glass-card">
        <h2 style={{ fontSize: 16, fontWeight: 600, marginBottom: 16, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Wallet size={16} /> This Month's Budgets
        </h2>
        {(data.budgets || []).length === 0 ? (
          <div className="empty-state"><p>No budgets set for this month.</p></div>
        ) : (
          <div style={{ display: 'grid', gap: 10 }}>
            {data.budgets.map((b) => {
              const pct = b.progress_percent || 0;
              const color = pct >= 100 ? '#E74C3C' : pct >= 80 ? '#F39C12' : (b.category_color || '#2E86C1');
              return (
                <div key={b.id} style={{ padding: 10 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                    <span style={{ fontSize: 13, color: '#fff' }}>{b.category_name}</span>
                    <span style={{ fontSize: 13, color: 'rgba(255,255,255,0.6)' }}>
                      {formatMoney(b.spent)} / {formatMoney(b.amount)}
                    </span>
                  </div>
                  <div style={{ height: 6, background: 'rgba(255,255,255,0.05)', borderRadius: 3, overflow: 'hidden' }}>
                    <div style={{
                      width: `${Math.min(100, pct)}%`,
                      height: '100%',
                      background: color,
                      transition: 'width 0.3s ease',
                    }} />
                  </div>
                  {pct >= 100 && (
                    <div style={{ marginTop: 4, fontSize: 11, color: '#E74C3C', display: 'flex', alignItems: 'center', gap: 4 }}>
                      <AlertCircle size={10} /> Over budget
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};

export default WellnessPage;
