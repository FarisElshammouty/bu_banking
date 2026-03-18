import React, { useState, useEffect } from 'react';
import { bankingAPI } from '../services/api';
import { BarChart3, Trophy } from 'lucide-react';
import { SkeletonTable } from '../components/LoadingSkeleton';

const TopSpendersPage = () => {
  const [spenders, setSpenders] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchSpenders = async () => {
      try {
        const { data } = await bankingAPI.getTopSpenders();
        setSpenders(data);
      } catch (err) {
        console.error('Top spenders error:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchSpenders();
  }, []);

  if (loading) return <SkeletonTable />;

  const getMedalColor = (i) => {
    if (i === 0) return '#ffd700';
    if (i === 1) return '#c0c0c0';
    if (i === 2) return '#cd7f32';
    return 'rgba(255,255,255,0.3)';
  };

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><BarChart3 size={24} /> Top 10 Spenders</h1>
      </div>

      <div className="glass-card">
        {spenders.length === 0 ? (
          <div className="empty-state"><p>No spending data available</p></div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th style={{ width: 60 }}>Rank</th>
                <th>Account Holder</th>
                <th>Account Number</th>
                <th style={{ textAlign: 'right' }}>Total Spent</th>
              </tr>
            </thead>
            <tbody>
              {spenders.map((s, i) => (
                <tr key={s.account_id}>
                  <td>
                    <div style={{
                      display: 'flex', alignItems: 'center', gap: 6,
                      color: getMedalColor(i), fontWeight: i < 3 ? 700 : 400,
                    }}>
                      {i < 3 && <Trophy size={14} />}
                      #{i + 1}
                    </div>
                  </td>
                  <td style={{ fontWeight: 500 }}>{s.owner_name}</td>
                  <td>****{s.account_number.slice(-4)}</td>
                  <td style={{ textAlign: 'right', fontWeight: 600, color: '#00d4ff' }}>
                    £{parseFloat(s.total_spent).toLocaleString('en-GB', { minimumFractionDigits: 2 })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};

export default TopSpendersPage;
