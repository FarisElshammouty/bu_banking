import React, { useState, useEffect } from 'react';
import { analyticsAPI, bankingAPI } from '../services/api';
import { Target, Plus, Trash2, AlertCircle, CheckCircle2, PlusCircle } from 'lucide-react';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import { formatGBP, moneyToPence, penceToMoney } from '../utils/money';

// Local alias kept for readability — under the hood we sum in BigInt
// pence so totals don't drift across many goals.
const formatMoney = (v) => formatGBP(v);

const ProgressRing = ({ percent, size = 100, strokeWidth = 8, color = '#00d4ff' }) => {
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (Math.min(100, percent) / 100) * circumference;
  return (
    <svg width={size} height={size} style={{ transform: 'rotate(-90deg)' }}>
      <circle
        cx={size / 2} cy={size / 2} r={radius}
        stroke="rgba(255,255,255,0.08)" strokeWidth={strokeWidth} fill="none"
      />
      <circle
        cx={size / 2} cy={size / 2} r={radius}
        stroke={color} strokeWidth={strokeWidth} fill="none"
        strokeDasharray={circumference}
        strokeDashoffset={offset}
        strokeLinecap="round"
        style={{ transition: 'stroke-dashoffset 0.5s ease' }}
      />
    </svg>
  );
};

const SavingsGoalsPage = () => {
  const [goals, setGoals] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showModal, setShowModal] = useState(false);
  const [showContribute, setShowContribute] = useState(null);
  const [contributeAmount, setContributeAmount] = useState('');
  const [contributeSource, setContributeSource] = useState('');
  const [contributeError, setContributeError] = useState('');
  const [form, setForm] = useState({
    name: '',
    target_amount: '',
    target_date: '',
    linked_account: '',
    icon: 'target',
  });
  const [saving, setSaving] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const [goalsRes, accountsRes] = await Promise.all([
        analyticsAPI.getGoals(),
        bankingAPI.getAccounts(),
      ]);
      setGoals(goalsRes.data.results || goalsRes.data);
      setAccounts(accountsRes.data.results || accountsRes.data);
    } catch (err) {
      setError('Failed to load savings goals');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      const payload = { ...form };
      if (!payload.target_date) delete payload.target_date;
      if (!payload.linked_account) delete payload.linked_account;
      await analyticsAPI.createGoal(payload);
      setShowModal(false);
      setForm({ name: '', target_amount: '', target_date: '', linked_account: '', icon: 'target' });
      await load();
    } catch (err) {
      const msg = err.response?.data
        ? JSON.stringify(err.response.data)
        : 'Failed to save goal';
      setError(msg);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id) => {
    if (!window.confirm('Delete this savings goal?')) return;
    try {
      await analyticsAPI.deleteGoal(id);
      await load();
    } catch (err) {
      setError('Failed to delete goal');
    }
  };

  const handleContribute = async (e) => {
    e.preventDefault();
    if (!contributeAmount) return;
    setContributeError('');
    try {
      await analyticsAPI.contributeGoal(
        showContribute,
        contributeAmount,
        contributeSource || null,
      );
      setShowContribute(null);
      setContributeAmount('');
      setContributeSource('');
      await load();
    } catch (err) {
      // Surface the backend's specific message ("Insufficient funds",
      // "Pick an account...") instead of the old generic "Failed".
      const data = err.response?.data;
      const msg = data?.amount?.[0]
        || data?.source_account_id?.[0]
        || data?.detail
        || 'Failed to contribute to goal';
      setContributeError(msg);
    }
  };

  if (loading) return <SkeletonDashboard />;

  // Sum in pence (BigInt) for exact-cent totals across all goals.
  const totalSaved = penceToMoney(
    goals.reduce((s, g) => s + moneyToPence(g.current_amount || '0'), 0n),
  );
  const totalTarget = penceToMoney(
    goals.reduce((s, g) => s + moneyToPence(g.target_amount || '0'), 0n),
  );
  const activeCount = goals.filter((g) => g.status === 'active').length;
  const completedCount = goals.filter((g) => g.status === 'completed').length;

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><Target size={24} /> Savings Goals</h1>
        <button className="btn-primary" onClick={() => setShowModal(true)}>
          <Plus size={16} /> New Goal
        </button>
      </div>

      {error && (
        <div className="alert-error" style={{ marginBottom: 16 }}>
          <AlertCircle size={16} /> {error}
        </div>
      )}

      <div className="stat-grid" style={{ marginBottom: 20 }}>
        <div className="glass-card stat-card">
          <div className="stat-label">Total Saved</div>
          <div className="stat-value">{formatMoney(totalSaved)}</div>
        </div>
        <div className="glass-card stat-card">
          <div className="stat-label">Total Target</div>
          <div className="stat-value">{formatMoney(totalTarget)}</div>
        </div>
        <div className="glass-card stat-card">
          <div className="stat-label">Active Goals</div>
          <div className="stat-value">{activeCount}</div>
        </div>
        <div className="glass-card stat-card">
          <div className="stat-label">Completed</div>
          <div className="stat-value" style={{ color: '#2ECC71' }}>{completedCount}</div>
        </div>
      </div>

      {goals.length === 0 ? (
        <div className="glass-card empty-state">
          <p>No savings goals yet. Click "New Goal" to start saving for something.</p>
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: 16 }}>
          {goals.map((g) => {
            const pct = g.progress_percent || 0;
            const isDone = g.is_complete;
            const color = isDone ? '#2ECC71' : '#00d4ff';
            return (
              <div key={g.id} className="glass-card" style={{ padding: 20 }}>
                <div style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
                  <div style={{ position: 'relative' }}>
                    <ProgressRing percent={pct} color={color} />
                    <div style={{
                      position: 'absolute', top: 0, left: 0, width: '100%', height: '100%',
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      fontWeight: 700, fontSize: 16, color: '#fff',
                    }}>
                      {pct.toFixed(0)}%
                    </div>
                  </div>
                  <div style={{ flex: 1 }}>
                    <div style={{ fontWeight: 600, fontSize: 16, color: '#fff', display: 'flex', alignItems: 'center', gap: 6 }}>
                      {g.name}
                      {isDone && <CheckCircle2 size={16} color="#2ECC71" />}
                    </div>
                    <div style={{ fontSize: 14, color: 'rgba(255,255,255,0.6)', marginTop: 4 }}>
                      {formatMoney(g.current_amount)} / {formatMoney(g.target_amount)}
                    </div>
                    {g.target_date && (
                      <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.4)', marginTop: 2 }}>
                        Target: {new Date(g.target_date).toLocaleDateString('en-GB')}
                      </div>
                    )}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 8, marginTop: 16 }}>
                  <button
                    className="btn-secondary"
                    style={{ flex: 1 }}
                    onClick={() => {
                      setShowContribute(g.id);
                      setContributeAmount('');
                      // Seed the source picker with the goal's linked
                      // account if it has one — most users will just
                      // confirm and submit. Otherwise leave blank and
                      // the dropdown shows "-- pick one --".
                      setContributeSource(g.linked_account || '');
                      setContributeError('');
                    }}
                    disabled={isDone}
                  >
                    <PlusCircle size={14} /> Contribute
                  </button>
                  <button className="btn-icon" onClick={() => handleDelete(g.id)}>
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Contribute modal */}
      {showContribute && (
        <div className="modal-overlay" onClick={() => setShowContribute(null)}>
          <div className="modal-content glass-card" onClick={(e) => e.stopPropagation()}>
            <h2 style={{ marginBottom: 16 }}>Contribute to Goal</h2>
            <form onSubmit={handleContribute}>
              <div className="form-group">
                <label>From account</label>
                <select
                  value={contributeSource}
                  onChange={(e) => setContributeSource(e.target.value)}
                  required
                >
                  <option value="">— pick an account —</option>
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {(a.account_type || '').toUpperCase()} ····{a.account_number.slice(-4)} ({formatMoney(a.balance)})
                    </option>
                  ))}
                </select>
              </div>
              <div className="form-group">
                <label>Amount (£)</label>
                <input
                  type="number" step="0.01" min="0.01"
                  value={contributeAmount}
                  onChange={(e) => setContributeAmount(e.target.value)}
                  required autoFocus
                />
                <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.5)', marginTop: 6 }}>
                  This amount will be debited from the chosen account and
                  credited to the goal.
                </div>
              </div>

              {contributeError && (
                <div className="alert alert-danger" style={{ marginBottom: 14, fontSize: 13 }}>
                  {contributeError}
                </div>
              )}

              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
                <button type="button" className="btn-secondary" onClick={() => setShowContribute(null)}>
                  Cancel
                </button>
                <button type="submit" className="btn-primary">Contribute</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Create goal modal */}
      {showModal && (
        <div className="modal-overlay" onClick={() => setShowModal(false)}>
          <div className="modal-content glass-card" onClick={(e) => e.stopPropagation()}>
            <h2 style={{ marginBottom: 16 }}>Create Savings Goal</h2>
            <form onSubmit={handleSubmit}>
              <div className="form-group">
                <label>Goal Name</label>
                <input
                  type="text"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder="e.g. Holiday fund"
                  required
                />
              </div>
              <div className="form-group">
                <label>Target Amount (£)</label>
                <input
                  type="number" step="0.01" min="0.01"
                  value={form.target_amount}
                  onChange={(e) => setForm({ ...form, target_amount: e.target.value })}
                  required
                />
              </div>
              <div className="form-group">
                <label>Target Date (optional)</label>
                <input
                  type="date"
                  value={form.target_date}
                  onChange={(e) => setForm({ ...form, target_date: e.target.value })}
                />
              </div>
              <div className="form-group">
                <label>Link to Account (optional)</label>
                <select
                  value={form.linked_account}
                  onChange={(e) => setForm({ ...form, linked_account: e.target.value })}
                >
                  <option value="">-- None --</option>
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {(a.account_type || '').toUpperCase()} ····{a.account_number.slice(-4)} ({formatMoney(a.balance)})
                    </option>
                  ))}
                </select>
              </div>
              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 16 }}>
                <button type="button" className="btn-secondary" onClick={() => setShowModal(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn-primary" disabled={saving}>
                  {saving ? 'Saving...' : 'Create Goal'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default SavingsGoalsPage;
