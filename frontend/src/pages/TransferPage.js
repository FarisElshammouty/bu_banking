import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { bankingAPI } from '../services/api';
import { Send, ArrowRight } from 'lucide-react';

const TransferPage = () => {
  const [accounts, setAccounts] = useState([]);
  const [form, setForm] = useState({
    sender_account_id: '',
    receiver_account_number: '',
    receiver_sort_code: '',
    amount: '',
    description: '',
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const navigate = useNavigate();

  useEffect(() => {
    const fetchAccounts = async () => {
      try {
        const { data } = await bankingAPI.getAccounts();
        const accs = data.results || data;
        setAccounts(accs);
        if (accs.length > 0) {
          setForm((f) => ({ ...f, sender_account_id: accs[0].id }));
        }
      } catch (err) {
        console.error(err);
      }
    };
    fetchAccounts();
  }, []);

  const handleChange = (e) => {
    setForm({ ...form, [e.target.name]: e.target.value });
    setError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      await bankingAPI.transfer(form);
      setSuccess('Transfer completed successfully!');
      setTimeout(() => navigate('/transactions'), 2000);
    } catch (err) {
      const data = err.response?.data;
      if (typeof data === 'object') {
        const messages = Object.values(data).flat();
        setError(messages.join(' '));
      } else {
        setError('Transfer failed. Please try again.');
      }
    } finally {
      setLoading(false);
    }
  };

  const selectedAccount = accounts.find((a) => a.id === form.sender_account_id);

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><Send size={24} /> Transfer Funds</h1>
      </div>

      <div className="card" style={{ maxWidth: 560 }}>
        {error && <div className="alert alert-error">{error}</div>}
        {success && <div className="alert alert-success">{success}</div>}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>From Account</label>
            <select
              name="sender_account_id"
              value={form.sender_account_id}
              onChange={handleChange}
              required
              style={{ width: '100%', padding: '10px 14px', fontSize: 14 }}
            >
              {accounts.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.account_type.toUpperCase()} - {acc.account_number} ({'\u00A3'}{parseFloat(acc.balance).toFixed(2)})
                </option>
              ))}
            </select>
            {selectedAccount && (
              <div style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 4 }}>
                Available: {'\u00A3'}{parseFloat(selectedAccount.balance).toLocaleString('en-GB', { minimumFractionDigits: 2 })}
              </div>
            )}
          </div>

          <div style={{ textAlign: 'center', padding: '8px 0', color: 'var(--accent-cyan)' }}>
            <ArrowRight size={20} />
          </div>

          <div className="form-row">
            <div className="form-group">
              <label>Recipient Account Number</label>
              <input
                name="receiver_account_number"
                value={form.receiver_account_number}
                onChange={handleChange}
                placeholder="12345678"
                maxLength={8}
                required
              />
            </div>
            <div className="form-group">
              <label>Recipient Sort Code</label>
              <input
                name="receiver_sort_code"
                value={form.receiver_sort_code}
                onChange={handleChange}
                placeholder="12-34-56"
                maxLength={8}
                required
              />
            </div>
          </div>

          <div className="form-group">
            <label>Amount ({'\u00A3'})</label>
            <input
              name="amount"
              type="number"
              step="0.01"
              min="0.01"
              max="50000"
              value={form.amount}
              onChange={handleChange}
              placeholder="0.00"
              required
            />
          </div>

          <div className="form-group">
            <label>Description (optional)</label>
            <input
              name="description"
              value={form.description}
              onChange={handleChange}
              placeholder="e.g. Rent payment"
              maxLength={255}
            />
          </div>

          <button type="submit" className={`btn btn-primary${loading ? ' btn-loading' : ''}`} disabled={loading}>
            <Send size={16} /> {loading ? 'Processing' : 'Send Transfer'}
          </button>
        </form>
      </div>
    </div>
  );
};

export default TransferPage;
