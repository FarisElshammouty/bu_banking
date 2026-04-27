import React, { useState, useEffect } from 'react';
import { bankingAPI } from '../services/api';
import { CreditCard, Plus, PiggyBank, ToggleLeft, ToggleRight, ArrowDownToLine, FileDown } from 'lucide-react';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import { formatGBP, moneyToPence } from '../utils/money';

const AccountsPage = () => {
  const [accounts, setAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [accountType, setAccountType] = useState('current');
  const [success, setSuccess] = useState('');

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
      const tokens = JSON.parse(localStorage.getItem('tokens') || '{}');
      const API_BASE = process.env.REACT_APP_API_URL || 'http://localhost:8000/api/v1';
      const today = new Date();
      const year = today.getFullYear();
      const month = today.getMonth() + 1;
      const res = await fetch(
        `${API_BASE}/accounts/${accountId}/statement/?year=${year}&month=${month}`,
        { headers: { Authorization: `Bearer ${tokens.access}` } }
      );
      if (!res.ok) throw new Error('Failed to download statement');
      const blob = await res.blob();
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
    }
  };

  if (loading) return <SkeletonDashboard />;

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
          {accounts.map((acc) => (
            <div key={acc.id} className="account-card">
              <div className="account-type">{acc.account_type} Account</div>
              <div className="account-balance">
                {formatGBP(acc.balance)}
              </div>
              <div className="account-number">
                Sort: {acc.sort_code} | Acc: {acc.account_number}
              </div>
              <div style={{ marginTop: 12, fontSize: 12, color: 'var(--text-muted)' }}>
                {acc.currency} | {acc.status}
              </div>
              {/* Round-Up Section */}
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
                    style={{ padding: '4px 8px', fontSize: 11, color: acc.round_up_enabled ? '#00ff88' : 'rgba(255,255,255,0.4)' }}
                  >
                    {acc.round_up_enabled ? <ToggleRight size={16} /> : <ToggleLeft size={16} />}
                    <span style={{ marginLeft: 4 }}>{acc.round_up_enabled ? 'On' : 'Off'}</span>
                  </button>
                  {moneyToPence(acc.round_up_pot || 0) > 0n && (
                    <button
                      className="btn"
                      onClick={() => handleReclaimRoundUp(acc.id)}
                      title="Reclaim round-up savings"
                      style={{ padding: '4px 8px', fontSize: 11, color: '#ffa502' }}
                    >
                      <ArrowDownToLine size={14} /> Reclaim
                    </button>
                  )}
                  <button
                    className="btn"
                    onClick={() => handleDownloadStatement(acc.id)}
                    title="Download PDF statement for this month"
                    style={{ padding: '4px 8px', fontSize: 11, color: 'var(--accent-cyan)' }}
                  >
                    <FileDown size={14} /> Statement
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default AccountsPage;
