import React, { useState, useEffect } from 'react';
import { bankingAPI } from '../services/api';
import { History, Filter, Download } from 'lucide-react';
import { SkeletonTable } from '../components/LoadingSkeleton';
import { formatGBP } from '../utils/money';

const TransactionsPage = () => {
  const [transactions, setTransactions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState({ status: '', transaction_type: '' });
  const [exporting, setExporting] = useState(false);

  const handleExportCSV = async () => {
    setExporting(true);
    try {
      const res = await bankingAPI.exportTransactionsCSV();
      // Trigger a browser download from the Blob. Extract filename from
      // Content-Disposition if the server provided one.
      const blob = new Blob([res.data], { type: 'text/csv;charset=utf-8' });
      const disposition = res.headers?.['content-disposition'] || '';
      const match = /filename="?([^";]+)"?/.exec(disposition);
      const filename = match ? match[1] : `transactions_${Date.now()}.csv`;
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error('CSV export failed', err);
    } finally {
      setExporting(false);
    }
  };

  const fetchTransactions = async () => {
    setLoading(true);
    try {
      const params = {};
      if (filter.status) params.status = filter.status;
      if (filter.transaction_type) params.transaction_type = filter.transaction_type;
      const { data } = await bankingAPI.getTransactions(params);
      setTransactions(data.results || data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchTransactions(); }, [filter]); // eslint-disable-line

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><History size={24} /> Transaction History</h1>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Filter size={14} style={{ color: 'var(--text-muted)' }} />
          <select value={filter.transaction_type} onChange={(e) => setFilter({ ...filter, transaction_type: e.target.value })}>
            <option value="">All Types</option>
            <option value="transfer">Transfers</option>
            <option value="deposit">Deposits</option>
            <option value="withdrawal">Withdrawals</option>
          </select>
          <select value={filter.status} onChange={(e) => setFilter({ ...filter, status: e.target.value })}>
            <option value="">All Statuses</option>
            <option value="completed">Completed</option>
            <option value="pending">Pending</option>
            <option value="failed">Failed</option>
            <option value="flagged">Flagged</option>
          </select>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleExportCSV}
            disabled={exporting}
            aria-label="Export transactions as CSV"
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
          >
            <Download size={14} />
            {exporting ? 'Exporting…' : 'Export CSV'}
          </button>
        </div>
      </div>

      <div className="card">
        {loading ? (
          <SkeletonTable rows={8} />
        ) : transactions.length === 0 ? (
          <div className="empty-state">
            <p>No transactions found</p>
          </div>
        ) : (
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Reference</th>
                  <th>Type</th>
                  <th>From</th>
                  <th>To</th>
                  <th>Amount</th>
                  <th>Status</th>
                  <th>Description</th>
                  <th>Date</th>
                </tr>
              </thead>
              <tbody>
                {transactions.map((txn) => (
                  <tr key={txn.id}>
                    <td style={{ fontFamily: 'monospace', fontSize: 12 }}>
                      {txn.reference}
                    </td>
                    <td style={{ textTransform: 'capitalize' }}>
                      {txn.transaction_type}
                    </td>
                    <td style={{ fontFamily: 'monospace', fontSize: 13 }}>
                      {txn.sender_account_number || '\u2014'}
                    </td>
                    <td style={{ fontFamily: 'monospace', fontSize: 13 }}>
                      {txn.receiver_account_number || '\u2014'}
                    </td>
                    <td style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                      {formatGBP(txn.amount)}
                    </td>
                    <td>
                      <span className={`badge badge-${txn.status}`}>
                        {txn.status}
                      </span>
                    </td>
                    <td style={{ maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {txn.description || '\u2014'}
                    </td>
                    <td style={{ color: 'var(--text-muted)', fontSize: 13, whiteSpace: 'nowrap' }}>
                      {new Date(txn.created_at).toLocaleDateString('en-GB', {
                        day: 'numeric', month: 'short', year: 'numeric',
                        hour: '2-digit', minute: '2-digit',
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

export default TransactionsPage;
