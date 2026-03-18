import React, { useState, useEffect } from 'react';
import { bankingAPI, fraudAPI } from '../services/api';
import { ShieldCheck, CheckCircle, XCircle } from 'lucide-react';
import { SkeletonTable } from '../components/LoadingSkeleton';

const PendingTransactionsPage = () => {
  const [transactions, setTransactions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(null);

  const fetchPending = async () => {
    try {
      const { data } = await bankingAPI.getTransactions({ status: 'pending' });
      setTransactions(data.results || data);
    } catch (err) {
      console.error('Pending txns error:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchPending(); }, []);

  const handleApprove = async (txnId) => {
    if (!window.confirm('Approve this transaction? Funds will be transferred.')) return;
    setActionLoading(txnId);
    try {
      await fraudAPI.approvePending(txnId);
      setTransactions(transactions.filter(t => t.id !== txnId));
    } catch (err) {
      console.error('Approve error:', err);
    } finally {
      setActionLoading(null);
    }
  };

  const handleReject = async (txnId) => {
    if (!window.confirm('Reject this transaction? It will be marked as failed.')) return;
    setActionLoading(txnId);
    try {
      await fraudAPI.rejectPending(txnId);
      setTransactions(transactions.filter(t => t.id !== txnId));
    } catch (err) {
      console.error('Reject error:', err);
    } finally {
      setActionLoading(null);
    }
  };

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><ShieldCheck size={24} /> Pending Transactions</h1>
        <span className={`badge ${transactions.length > 0 ? 'badge-pending' : 'badge-completed'}`}>
          {transactions.length} awaiting review
        </span>
      </div>

      <div className="card">
        {loading ? (
          <SkeletonTable rows={5} />
        ) : transactions.length === 0 ? (
          <div className="empty-state">
            <CheckCircle size={32} style={{ color: 'var(--accent-green)', marginBottom: 8 }} />
            <p>No pending transactions. All clear!</p>
          </div>
        ) : (
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Reference</th>
                  <th>From</th>
                  <th>To</th>
                  <th>Amount</th>
                  <th>Date</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {transactions.map((txn) => (
                  <tr key={txn.id}>
                    <td style={{ fontFamily: 'monospace', fontSize: 12 }}>{txn.reference}</td>
                    <td style={{ fontFamily: 'monospace', fontSize: 13 }}>
                      {txn.sender_account_number || '\u2014'}
                    </td>
                    <td style={{ fontFamily: 'monospace', fontSize: 13 }}>
                      {txn.receiver_account_number || '\u2014'}
                    </td>
                    <td style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                      {'\u00A3'}{parseFloat(txn.amount).toLocaleString('en-GB', { minimumFractionDigits: 2 })}
                    </td>
                    <td style={{ color: 'var(--text-muted)', fontSize: 13, whiteSpace: 'nowrap' }}>
                      {new Date(txn.created_at).toLocaleDateString('en-GB', {
                        day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
                      })}
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button
                          className="btn btn-success btn-sm"
                          onClick={() => handleApprove(txn.id)}
                          disabled={actionLoading === txn.id}
                        >
                          <CheckCircle size={14} /> Approve
                        </button>
                        <button
                          className="btn btn-danger btn-sm"
                          onClick={() => handleReject(txn.id)}
                          disabled={actionLoading === txn.id}
                        >
                          <XCircle size={14} /> Reject
                        </button>
                      </div>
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

export default PendingTransactionsPage;
