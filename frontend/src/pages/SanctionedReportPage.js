import React, { useState, useEffect } from 'react';
import { bankingAPI } from '../services/api';
import { FileWarning, AlertTriangle } from 'lucide-react';
import { SkeletonTable } from '../components/LoadingSkeleton';

const SanctionedReportPage = () => {
  const [transactions, setTransactions] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchReport = async () => {
      try {
        const { data } = await bankingAPI.getSanctionedReport();
        setTransactions(data.results || data);
      } catch (err) {
        console.error('Sanctioned report error:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchReport();
  }, []);

  if (loading) return <SkeletonTable />;

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><FileWarning size={24} /> Sanctioned Business Report</h1>
      </div>

      <div className="glass-card" style={{ marginBottom: 20, background: 'rgba(255,71,87,0.08)', border: '1px solid rgba(255,71,87,0.2)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: '#ff4757' }}>
          <AlertTriangle size={18} />
          <span style={{ fontSize: 14 }}>
            Transactions linked to sanctioned businesses — review required for compliance.
          </span>
        </div>
      </div>

      <div className="glass-card">
        {transactions.length === 0 ? (
          <div className="empty-state"><p>No transactions with sanctioned businesses found</p></div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Reference</th>
                <th>Business</th>
                <th>From</th>
                <th>Type</th>
                <th style={{ textAlign: 'right' }}>Amount</th>
                <th>Status</th>
                <th>Date</th>
              </tr>
            </thead>
            <tbody>
              {transactions.map(txn => (
                <tr key={txn.id}>
                  <td style={{ fontFamily: 'monospace', fontSize: 12 }}>{txn.reference}</td>
                  <td>
                    <span style={{ color: '#ff4757', fontWeight: 500 }}>
                      {txn.business_name || 'Unknown'}
                    </span>
                  </td>
                  <td>****{txn.sender_account_number?.slice(-4) || 'N/A'}</td>
                  <td>
                    <span className="badge">{txn.transaction_type}</span>
                  </td>
                  <td style={{ textAlign: 'right', fontWeight: 600 }}>
                    £{parseFloat(txn.amount).toLocaleString('en-GB', { minimumFractionDigits: 2 })}
                  </td>
                  <td>
                    <span className={`badge badge-${txn.status}`}>{txn.status}</span>
                  </td>
                  <td style={{ fontSize: 12, color: 'rgba(255,255,255,0.5)' }}>
                    {new Date(txn.created_at).toLocaleDateString('en-GB')}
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

export default SanctionedReportPage;
