import React, { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { bankingAPI } from '../services/api';
import { Send, ArrowRight } from 'lucide-react';
import { formatGBP } from '../utils/money';

// Generate a fresh opaque token for one transfer attempt. We use
// crypto.randomUUID where available (modern browsers) and fall back to
// a math-based UUID for older runtimes. The token's only requirement
// is that it's unique per logical transfer the user is trying to make
// — so we keep it stable across retries of the same submit, and rotate
// it on success / explicit reset.
const generateIdempotencyKey = () => {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  // RFC4122 v4-ish fallback — fine for idempotency tokens, NOT for
  // anything cryptographic.
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === 'x' ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
};

const TransferPage = () => {
  const [accounts, setAccounts] = useState([]);
  const [form, setForm] = useState({
    sender_account_id: '',
    receiver_account_number: '',
    receiver_sort_code: '',
    amount: '',
    description: '',
    otp: '',
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  // When the backend signals step_up_required the form swaps to a
  // dedicated OTP entry mode. The reason is shown so the customer
  // understands WHY this transfer is being challenged ("amount £700
  // exceeds £500" or "first-time recipient over £100").
  const [stepUp, setStepUp] = useState({ required: false, reason: '' });
  const navigate = useNavigate();

  // The idempotency key persists across retries of the same logical
  // transfer (user clicks "Send", network drops, user clicks again →
  // same key, server replays the cached response). We rotate it on
  // success so the next transfer is treated as a brand-new operation.
  const idempotencyKeyRef = useRef(generateIdempotencyKey());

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
      await bankingAPI.transfer(form, {
        idempotencyKey: idempotencyKeyRef.current,
      });
      setSuccess('Transfer completed successfully!');
      idempotencyKeyRef.current = generateIdempotencyKey();
      setStepUp({ required: false, reason: '' });
      setTimeout(() => navigate('/transactions'), 2000);
    } catch (err) {
      const data = err.response?.data;
      // Step-up auth signal: backend returned 400 with step_up_required
      // (high-amount or new-beneficiary transfer for a 2FA-enabled user).
      // Switch UI into OTP-prompt mode rather than treating it as a
      // generic error. The customer enters their TOTP code and submits
      // again with the same idempotency key.
      if (data && (data.step_up_required || data.otp)) {
        const requiresStepUp = data.step_up_required ||
          (Array.isArray(data.otp) && data.otp.some((m) => /two-factor|invalid two-factor/i.test(m)));
        if (requiresStepUp) {
          setStepUp({
            required: true,
            reason: data.reason || '',
          });
          // Show a focused prompt instead of the raw "otp required" message.
          if (Array.isArray(data.otp) && /invalid/i.test(data.otp[0] || '')) {
            setError('Invalid two-factor code — try again.');
          } else {
            setError('');
          }
          return;
        }
      }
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
                  {acc.account_type.toUpperCase()} - {acc.account_number} ({formatGBP(acc.balance)})
                </option>
              ))}
            </select>
            {selectedAccount && (
              <div style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 4 }}>
                Available: {formatGBP(selectedAccount.balance)}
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

          {/* Risk-based step-up: prompt for the user's TOTP code only
              when the backend has flagged this specific transfer as
              high-risk (large amount or new beneficiary >£100). The
              same form posts back; the OTP rides alongside the rest
              of the transfer payload. */}
          {stepUp.required && (
            <div className="form-group" style={{
              padding: 14,
              borderRadius: 10,
              background: 'rgba(255,165,2,0.08)',
              border: '1px solid rgba(255,165,2,0.3)',
              marginTop: 16,
            }}>
              <label style={{ color: 'var(--accent-orange)', fontWeight: 600 }}>
                ⚠ Two-factor code required
              </label>
              <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 4, marginBottom: 10 }}>
                We need a fresh authenticator code because{' '}
                {stepUp.reason || 'this transfer is high-risk'}. Open Microsoft
                Authenticator (or your TOTP app) and enter the 6-digit code.
              </div>
              <input
                name="otp"
                value={form.otp}
                onChange={handleChange}
                placeholder="123456"
                inputMode="numeric"
                pattern="[0-9]*"
                maxLength={8}
                autoFocus
                style={{
                  width: '100%', padding: '10px 14px',
                  fontFamily: 'var(--font-mono)', fontSize: 18, letterSpacing: 4,
                  textAlign: 'center',
                }}
              />
            </div>
          )}

          <button type="submit" className={`btn btn-primary${loading ? ' btn-loading' : ''}`} disabled={loading}>
            <Send size={16} />
            {loading
              ? 'Processing'
              : stepUp.required
                ? 'Verify code & send'
                : 'Send Transfer'}
          </button>
        </form>
      </div>
    </div>
  );
};

export default TransferPage;
