import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { bankingAPI } from '../services/api';
import { Wallet, Activity, TrendingUp, ArrowUpRight } from 'lucide-react';
import { useCountUp } from '../hooks/useAnimations';
import { SkeletonDashboard } from '../components/LoadingSkeleton';

const Dashboard = () => {
  const { user, role } = useAuth();
  const [accounts, setAccounts] = useState([]);
  const [transactions, setTransactions] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchData = async () => {
      try {
        const [accRes, txnRes] = await Promise.all([
          bankingAPI.getAccounts(),
          bankingAPI.getTransactions({ page_size: 5 }),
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

  const totalBalance = accounts.reduce(
    (sum, acc) => sum + parseFloat(acc.balance || 0), 0
  );

  const animatedBalance = useCountUp(loading ? 0 : totalBalance, 1200, 2);
  const animatedTxnCount = useCountUp(loading ? 0 : transactions.length, 800, 0);

  const greeting = () => {
    const hour = new Date().getHours();
    if (hour < 12) return 'Good morning';
    if (hour < 18) return 'Good afternoon';
    return 'Good evening';
  };

  if (loading) return <SkeletonDashboard />;

  return (
    <div className="page-enter">
      <div className="page-header">
        <div>
          <h1>{greeting()}, {user?.first_name || user?.fullName?.split(' ')[0] || 'there'}</h1>
          <p style={{ color: 'var(--text-muted)', marginTop: 4 }}>
            Here's your banking overview
          </p>
        </div>
        {role === 'customer' && (
          <Link to="/transfer" className="btn btn-primary" style={{ width: 'auto' }}>
            <ArrowUpRight size={16} /> New Transfer
          </Link>
        )}
      </div>

      {/* Summary Cards */}
      <div className="dashboard-grid">
        <div className="stat-card">
          <div className="stat-label"><Wallet size={14} /> Total Balance</div>
          <div className="stat-value" style={{ color: 'var(--accent-cyan)' }}>
            £{animatedBalance}
          </div>
          <div className="stat-sub">{accounts.length} account{accounts.length !== 1 ? 's' : ''}</div>
        </div>

        <div className="stat-card green">
          <div className="stat-label"><Activity size={14} /> Recent Transactions</div>
          <div className="stat-value" style={{ color: 'var(--accent-green)' }}>{animatedTxnCount}</div>
          <div className="stat-sub">Last activity</div>
        </div>

        <div className="stat-card blue">
          <div className="stat-label"><TrendingUp size={14} /> Account Status</div>
          <div className="stat-value">Active</div>
          <div className="stat-sub">All accounts in good standing</div>
        </div>
      </div>

      {/* Account Cards */}
      <div style={{ marginBottom: 24 }}>
        <h2 style={{ fontSize: 18, fontWeight: 600, marginBottom: 16, color: 'var(--text-primary)' }}>Your Accounts</h2>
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
                <div className="account-balance">
                  £{parseFloat(acc.balance).toLocaleString('en-GB', { minimumFractionDigits: 2 })}
                </div>
                <div className="account-number">
                  {acc.sort_code} | {acc.account_number}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Recent Transactions */}
      <div className="card">
        <div className="card-header">
          <h2>Recent Transactions</h2>
          <Link to="/transactions" className="btn btn-secondary" style={{ padding: '6px 14px', fontSize: 13 }}>
            View All
          </Link>
        </div>
        {transactions.length === 0 ? (
          <div className="empty-state">
            <p>No transactions yet</p>
          </div>
        ) : (
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Reference</th>
                  <th>Type</th>
                  <th>Amount</th>
                  <th>Status</th>
                  <th>Date</th>
                </tr>
              </thead>
              <tbody>
                {transactions.map((txn) => (
                  <tr key={txn.id}>
                    <td style={{ fontFamily: 'monospace', fontSize: 13 }}>{txn.reference}</td>
                    <td style={{ textTransform: 'capitalize' }}>{txn.transaction_type}</td>
                    <td style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                      £{parseFloat(txn.amount).toLocaleString('en-GB', { minimumFractionDigits: 2 })}
                    </td>
                    <td>
                      <span className={`badge badge-${txn.status}`}>{txn.status}</span>
                    </td>
                    <td style={{ color: 'var(--text-muted)', fontSize: 13 }}>
                      {new Date(txn.created_at).toLocaleDateString('en-GB', {
                        day: 'numeric', month: 'short', year: 'numeric',
                      })}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

export default Dashboard;
