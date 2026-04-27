import React, { useEffect, useState } from 'react';
import { CalendarClock, Plus, Pause, Play, Trash2, Repeat, Calendar } from 'lucide-react';
import { scheduledPaymentAPI, bankingAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';

const formatMoney = (v) =>
  `\u00A3${Number(v || 0).toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const statusColor = (s) => {
  switch (s) {
    case 'active': return '#2ecc71';
    case 'paused': return '#f39c12';
    case 'completed': return 'var(--accent-cyan)';
    case 'cancelled': return 'var(--text-secondary)';
    case 'failed': return '#e74c3c';
    default: return 'var(--text-secondary)';
  }
};

const ScheduledPaymentsPage = () => {
  const [payments, setPayments] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    sender_account: '',
    receiver_account_number: '',
    receiver_sort_code: '',
    nickname: '',
    amount: '',
    description: '',
    frequency: 'monthly',
    start_date: new Date().toISOString().slice(0, 10),
    end_date: '',
  });

  const load = async () => {
    setLoading(true);
    try {
      const [pRes, aRes] = await Promise.all([
        scheduledPaymentAPI.list(),
        bankingAPI.getAccounts(),
      ]);
      setPayments(pRes.data.results || pRes.data);
      setAccounts(aRes.data.results || aRes.data);
    } catch (e) {
      setError('Failed to load scheduled payments.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(''); setSaving(true);
    try {
      const payload = { ...form };
      if (!payload.end_date) delete payload.end_date;
      await scheduledPaymentAPI.create(payload);
      setShowModal(false);
      setForm({ ...form, receiver_account_number: '', receiver_sort_code: '', nickname: '', amount: '', description: '' });
      await load();
    } catch (e) {
      const data = e.response?.data;
      const msg = typeof data === 'object'
        ? Object.entries(data).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(' ') : v}`).join(' ')
        : 'Could not create payment.';
      setError(msg);
    } finally {
      setSaving(false);
    }
  };

  const handlePause = async (id) => {
    await scheduledPaymentAPI.pause(id);
    await load();
  };
  const handleResume = async (id) => {
    await scheduledPaymentAPI.resume(id);
    await load();
  };
  const handleCancel = async (id) => {
    if (!window.confirm('Cancel this scheduled payment?')) return;
    await scheduledPaymentAPI.cancel(id);
    await load();
  };

  if (loading) return <SkeletonDashboard />;

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <h1>
            <CalendarClock size={22} style={{ verticalAlign: 'middle', marginRight: 8 }} />
            Scheduled Payments
          </h1>
          <p className="page-subtitle">Automate recurring transfers — rent, utilities, subscriptions.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowModal(true)}>
          <Plus size={14} style={{ verticalAlign: 'middle', marginRight: 4 }} />
          New Scheduled Payment
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {payments.length === 0 ? (
        <div className="card" style={{ padding: 48, textAlign: 'center' }}>
          <CalendarClock size={36} style={{ opacity: 0.4 }} />
          <p style={{ color: 'var(--text-secondary)', marginTop: 12 }}>
            No scheduled payments yet. Click "New Scheduled Payment" to set one up.
          </p>
        </div>
      ) : (
        <div className="card-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))', gap: 16 }}>
          {payments.map((p) => (
            <div key={p.id} className="card" style={{ padding: 20 }}>
              <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between' }}>
                <div>
                  <h3 style={{ margin: 0 }}>{p.nickname || 'Scheduled Payment'}</h3>
                  <div style={{ color: 'var(--text-secondary)', fontSize: 13, marginTop: 4 }}>
                    To ****{p.receiver_account_number.slice(-4)} · {p.receiver_sort_code}
                  </div>
                </div>
                <span style={{
                  background: `${statusColor(p.status)}22`,
                  color: statusColor(p.status),
                  padding: '4px 10px',
                  borderRadius: 12,
                  fontSize: 11,
                  fontWeight: 600,
                  textTransform: 'uppercase',
                }}>
                  {p.status_display}
                </span>
              </div>

              <div style={{ fontSize: 24, fontWeight: 700, margin: '16px 0 4px' }}>
                {formatMoney(p.amount)}
              </div>

              <div style={{ fontSize: 13, color: 'var(--text-secondary)', display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                <span><Repeat size={12} style={{ verticalAlign: 'middle' }} /> {p.frequency_display}</span>
                <span><Calendar size={12} style={{ verticalAlign: 'middle' }} /> Next: {p.next_run_date}</span>
              </div>

              {p.description && (
                <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 8, fontStyle: 'italic' }}>
                  {p.description}
                </div>
              )}

              <div style={{ marginTop: 12, fontSize: 11, color: 'var(--text-muted)' }}>
                {p.runs_completed} sent · {p.runs_failed} failed
              </div>

              <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
                {p.status === 'active' && (
                  <button className="btn btn-secondary btn-sm" onClick={() => handlePause(p.id)}>
                    <Pause size={12} style={{ verticalAlign: 'middle' }} /> Pause
                  </button>
                )}
                {p.status === 'paused' && (
                  <button className="btn btn-secondary btn-sm" onClick={() => handleResume(p.id)}>
                    <Play size={12} style={{ verticalAlign: 'middle' }} /> Resume
                  </button>
                )}
                {!['cancelled', 'completed'].includes(p.status) && (
                  <button className="btn btn-danger btn-sm" onClick={() => handleCancel(p.id)}>
                    <Trash2 size={12} style={{ verticalAlign: 'middle' }} /> Cancel
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {showModal && (
        <div className="modal-overlay" onClick={() => setShowModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h2>New Scheduled Payment</h2>
              <button className="modal-close" onClick={() => setShowModal(false)}>×</button>
            </div>
            <form onSubmit={handleSubmit}>
              <div className="form-group">
                <label>From account</label>
                <select
                  value={form.sender_account}
                  onChange={(e) => setForm({ ...form, sender_account: e.target.value })}
                  required
                >
                  <option value="">Select account</option>
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.account_type} ****{a.account_number.slice(-4)} — {formatMoney(a.balance)}
                    </option>
                  ))}
                </select>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <div className="form-group">
                  <label>Recipient account number</label>
                  <input
                    type="text"
                    value={form.receiver_account_number}
                    onChange={(e) => setForm({ ...form, receiver_account_number: e.target.value })}
                    maxLength={8}
                    required
                  />
                </div>
                <div className="form-group">
                  <label>Sort code</label>
                  <input
                    type="text"
                    value={form.receiver_sort_code}
                    onChange={(e) => setForm({ ...form, receiver_sort_code: e.target.value })}
                    placeholder="XX-XX-XX"
                    maxLength={8}
                    required
                  />
                </div>
              </div>
              <div className="form-group">
                <label>Nickname (optional)</label>
                <input
                  type="text"
                  value={form.nickname}
                  onChange={(e) => setForm({ ...form, nickname: e.target.value })}
                  placeholder="e.g. Rent, Netflix, Gym"
                />
              </div>
              <div className="form-group">
                <label>Amount (GBP)</label>
                <input
                  type="number"
                  step="0.01"
                  value={form.amount}
                  onChange={(e) => setForm({ ...form, amount: e.target.value })}
                  required
                />
              </div>
              <div className="form-group">
                <label>Frequency</label>
                <select
                  value={form.frequency}
                  onChange={(e) => setForm({ ...form, frequency: e.target.value })}
                >
                  <option value="one_off">One-off</option>
                  <option value="weekly">Weekly</option>
                  <option value="biweekly">Every 2 weeks</option>
                  <option value="monthly">Monthly</option>
                </select>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <div className="form-group">
                  <label>Start date</label>
                  <input
                    type="date"
                    value={form.start_date}
                    onChange={(e) => setForm({ ...form, start_date: e.target.value })}
                    required
                  />
                </div>
                <div className="form-group">
                  <label>End date (optional)</label>
                  <input
                    type="date"
                    value={form.end_date}
                    onChange={(e) => setForm({ ...form, end_date: e.target.value })}
                  />
                </div>
              </div>
              <div className="form-group">
                <label>Reference / memo</label>
                <input
                  type="text"
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  maxLength={255}
                />
              </div>
              <button type="submit" className="btn btn-primary" disabled={saving}>
                {saving ? 'Scheduling…' : 'Schedule payment'}
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default ScheduledPaymentsPage;
