import React, { useState, useEffect } from 'react';
import { bankingAPI } from '../services/api';
import { TrendingUp } from 'lucide-react';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer
} from 'recharts';

const SpendingTrendsPage = () => {
  const [accounts, setAccounts] = useState([]);
  const [selectedAccount, setSelectedAccount] = useState('');
  const [months, setMonths] = useState(6);
  const [trends, setTrends] = useState([]);
  const [loading, setLoading] = useState(true);
  const [trendsLoading, setTrendsLoading] = useState(false);

  useEffect(() => {
    const fetchAccounts = async () => {
      try {
        const { data } = await bankingAPI.getAccounts();
        const accs = data.results || data;
        setAccounts(accs);
        if (accs.length > 0) setSelectedAccount(accs[0].id);
      } catch (err) {
        console.error('Accounts error:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchAccounts();
  }, []);

  useEffect(() => {
    if (!selectedAccount) return;
    const fetchTrends = async () => {
      setTrendsLoading(true);
      try {
        const { data } = await bankingAPI.getSpendingTrends(selectedAccount, months);
        setTrends(data.trends || []);
      } catch (err) {
        console.error('Trends error:', err);
      } finally {
        setTrendsLoading(false);
      }
    };
    fetchTrends();
  }, [selectedAccount, months]);

  if (loading) return <SkeletonDashboard />;

  const chartData = trends.map(t => ({
    month: t.month,
    total: parseFloat(t.total),
  }));

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><TrendingUp size={24} /> Spending Trends</h1>
      </div>

      <div className="glass-card" style={{ marginBottom: 20 }}>
        <div style={{ display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap' }}>
          <div className="form-group" style={{ marginBottom: 0, flex: 1, minWidth: 200 }}>
            <label>Account</label>
            <select
              value={selectedAccount}
              onChange={(e) => setSelectedAccount(e.target.value)}
            >
              {accounts.map(acc => (
                <option key={acc.id} value={acc.id}>
                  {acc.account_type.toUpperCase()} ****{acc.account_number.slice(-4)}
                </option>
              ))}
            </select>
          </div>
          <div className="form-group" style={{ marginBottom: 0, minWidth: 120 }}>
            <label>Months</label>
            <select value={months} onChange={(e) => setMonths(Number(e.target.value))}>
              {[3, 6, 12, 24].map(m => (
                <option key={m} value={m}>{m} months</option>
              ))}
            </select>
          </div>
        </div>
      </div>

      <div className="glass-card">
        <h2 style={{ fontSize: 16, fontWeight: 600, marginBottom: 20 }}>
          Monthly Spending
        </h2>
        {trendsLoading ? (
          <div className="empty-state"><p>Loading trends...</p></div>
        ) : chartData.length === 0 ? (
          <div className="empty-state"><p>No spending data for this period</p></div>
        ) : (
          <ResponsiveContainer width="100%" height={350}>
            <BarChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
              <XAxis
                dataKey="month"
                tick={{ fill: 'rgba(255,255,255,0.4)', fontSize: 12 }}
                axisLine={{ stroke: 'rgba(255,255,255,0.1)' }}
              />
              <YAxis
                tick={{ fill: 'rgba(255,255,255,0.4)' }}
                axisLine={{ stroke: 'rgba(255,255,255,0.1)' }}
                tickFormatter={(v) => `\u00A3${v.toLocaleString()}`}
              />
              <Tooltip
                contentStyle={{
                  background: 'rgba(15,15,35,0.95)',
                  border: '1px solid rgba(255,255,255,0.1)',
                  borderRadius: 8,
                  color: '#e2e8f0',
                }}
                formatter={(value) => [`\u00A3${value.toLocaleString('en-GB', { minimumFractionDigits: 2 })}`, 'Spent']}
              />
              <Bar dataKey="total" fill="#00d4ff" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
};

export default SpendingTrendsPage;
