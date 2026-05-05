import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { fraudAPI } from '../services/api';
import { useCountUp } from '../hooks/useAnimations';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import {
  ShieldAlert, AlertTriangle, Search, Clock, CheckCircle,
  Bell, Settings, ArrowRight
} from 'lucide-react';
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer
} from 'recharts';

const FraudDashboardPage = () => {
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchStats = async () => {
      try {
        const { data } = await fraudAPI.getDashboard();
        setStats(data);
      } catch (err) {
        console.error('Fraud dashboard error:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchStats();
  }, []);

  const openAlerts = useCountUp(stats?.open_alerts || 0, 800, 0);
  const investigating = useCountUp(stats?.investigating_alerts || 0, 800, 0);
  const pendingTxns = useCountUp(stats?.pending_transactions || 0, 800, 0);
  const resolvedCount = useCountUp(stats?.resolved_alerts || 0, 800, 0);

  if (loading) return <SkeletonDashboard />;

  const chartData = (stats?.alerts_by_rule || []).map(item => ({
    name: item.rule__name || 'Unknown',
    count: item.count,
  }));

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><ShieldAlert size={24} /> Fraud Detection Centre</h1>
        <span className="badge badge-live">LIVE</span>
      </div>

      {/* Stat Cards */}
      <div className="fraud-stat-grid">
        <div className="stat-card red">
          <div className="stat-label"><AlertTriangle size={14} /> Open Alerts</div>
          <div className="stat-value" style={{ color: 'var(--accent-red)' }}>{openAlerts}</div>
          <div className="stat-sub">Require attention</div>
        </div>
        <div className="stat-card orange">
          <div className="stat-label"><Search size={14} /> Investigating</div>
          <div className="stat-value" style={{ color: 'var(--accent-orange)' }}>{investigating}</div>
          <div className="stat-sub">Under review</div>
        </div>
        <div className="stat-card">
          <div className="stat-label"><Clock size={14} /> Pending Txns</div>
          <div className="stat-value" style={{ color: 'var(--accent-cyan)' }}>{pendingTxns}</div>
          <div className="stat-sub">Awaiting approval</div>
        </div>
        <div className="stat-card green">
          <div className="stat-label"><CheckCircle size={14} /> Resolved</div>
          <div className="stat-value" style={{ color: 'var(--accent-green)' }}>{resolvedCount}</div>
          <div className="stat-sub">Total resolved</div>
        </div>
      </div>

      {/* Two Column Layout */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20 }}>
        {/* Chart */}
        <div className="glass-card">
          <h2 style={{ fontSize: 16, fontWeight: 600, marginBottom: 20 }}>Alerts by Rule</h2>
          {chartData.length > 0 ? (
            <ResponsiveContainer width="100%" height={280}>
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                <XAxis
                  dataKey="name"
                  tick={{ fill: 'rgba(255,255,255,0.4)', fontSize: 11 }}
                  axisLine={{ stroke: 'rgba(255,255,255,0.1)' }}
                />
                <YAxis
                  tick={{ fill: 'rgba(255,255,255,0.4)' }}
                  axisLine={{ stroke: 'rgba(255,255,255,0.1)' }}
                  allowDecimals={false}
                />
                <Tooltip
                  contentStyle={{
                    background: 'rgba(15,15,35,0.95)',
                    border: '1px solid rgba(255,255,255,0.1)',
                    borderRadius: 8,
                    color: '#e2e8f0',
                  }}
                />
                <Bar dataKey="count" fill="#00d4ff" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <div className="empty-state"><p>No alert data yet</p></div>
          )}
        </div>

        {/* Quick Actions */}
        <div className="glass-card">
          <h2 style={{ fontSize: 16, fontWeight: 600, marginBottom: 20 }}>Quick Actions</h2>
          <Link to="/fraud/alerts" className="quick-action">
            <Bell size={20} style={{ color: 'var(--accent-red)' }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 600 }}>Fraud Alerts</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Review and resolve alerts</div>
            </div>
            <ArrowRight size={16} style={{ color: 'var(--text-muted)' }} />
          </Link>
          <Link to="/fraud/rules" className="quick-action">
            <Settings size={20} style={{ color: 'var(--accent-cyan)' }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 600 }}>Detection Rules</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Configure fraud rules</div>
            </div>
            <ArrowRight size={16} style={{ color: 'var(--text-muted)' }} />
          </Link>
          <Link to="/fraud/pending" className="quick-action">
            <Clock size={20} style={{ color: 'var(--accent-orange)' }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 600 }}>Pending Transactions</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Approve or reject held transactions</div>
            </div>
            <ArrowRight size={16} style={{ color: 'var(--text-muted)' }} />
          </Link>
        </div>
      </div>
    </div>
  );
};

export default FraudDashboardPage;
