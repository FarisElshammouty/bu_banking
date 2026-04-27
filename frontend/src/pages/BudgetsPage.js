import React, { useState, useEffect } from 'react';
import { analyticsAPI } from '../services/api';
import { Wallet, Plus, Trash2, AlertCircle } from 'lucide-react';
import { SkeletonDashboard } from '../components/LoadingSkeleton';
import { formatGBP, moneyToPence, penceToMoney, subtractMoney } from '../utils/money';

// Local alias kept for readability — the underlying helper sums in BigInt
// pence so we never accumulate float drift across many budgets.
const formatMoney = (v) => formatGBP(v);

const currentMonth = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
};

const BudgetsPage = () => {
  const [budgets, setBudgets] = useState([]);
  const [categories, setCategories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [month, setMonth] = useState(currentMonth());
  const [showModal, setShowModal] = useState(false);
  const [form, setForm] = useState({ category: '', amount: '' });
  const [saving, setSaving] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const [budgetsRes, categoriesRes] = await Promise.all([
        analyticsAPI.getBudgets({ month }),
        analyticsAPI.getCategories(),
      ]);
      setBudgets(budgetsRes.data.results || budgetsRes.data);
      setCategories(categoriesRes.data.results || categoriesRes.data);
    } catch (err) {
      setError('Failed to load budgets');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [month]); // eslint-disable-line

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      const payload = {
        category: form.category,
        amount: form.amount,
        month: `${month}-01`,
      };
      await analyticsAPI.createBudget(payload);
      setShowModal(false);
      setForm({ category: '', amount: '' });
      await load();
    } catch (err) {
      const msg = err.response?.data
        ? JSON.stringify(err.response.data)
        : 'Failed to save budget';
      setError(msg);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id) => {
    if (!window.confirm('Delete this budget?')) return;
    try {
      await analyticsAPI.deleteBudget(id);
      await load();
    } catch (err) {
      setError('Failed to delete budget');
    }
  };

  if (loading) return <SkeletonDashboard />;

  // Sum in pence (BigInt) — avoids the classic 0.1 + 0.2 = 0.30000000004
  // drift that creeps in once you have a dozen budgets all ending in .50.
  const totalBudgetPence = budgets.reduce(
    (s, b) => s + moneyToPence(b.amount || '0'), 0n,
  );
  const totalSpentPence = budgets.reduce(
    (s, b) => s + moneyToPence(b.spent || '0'), 0n,
  );
  const totalBudget = penceToMoney(totalBudgetPence);
  const totalSpent = penceToMoney(totalSpentPence);
  const remaining = totalSpentPence > totalBudgetPence
    ? '0.00'
    : subtractMoney(totalBudget, totalSpent);
  const overBudget = totalSpentPence > totalBudgetPence;

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><Wallet size={24} /> Monthly Budgets</h1>
        <button className="btn-primary" onClick={() => setShowModal(true)}>
          <Plus size={16} /> Add Budget
        </button>
      </div>

      {error && (
        <div className="alert-error" style={{ marginBottom: 16 }}>
          <AlertCircle size={16} /> {error}
        </div>
      )}

      {/* Summary cards */}
      <div className="stat-grid" style={{ marginBottom: 20 }}>
        <div className="glass-card stat-card">
          <div className="stat-label">Total Budgeted</div>
          <div className="stat-value">{formatMoney(totalBudget)}</div>
        </div>
        <div className="glass-card stat-card">
          <div className="stat-label">Total Spent</div>
          <div className="stat-value">{formatMoney(totalSpent)}</div>
        </div>
        <div className="glass-card stat-card">
          <div className="stat-label">Remaining</div>
          <div className="stat-value" style={{ color: overBudget ? '#E74C3C' : '#2ECC71' }}>
            {formatMoney(remaining)}
          </div>
        </div>
      </div>

      {/* Month selector */}
      <div className="glass-card" style={{ marginBottom: 20 }}>
        <div className="form-group" style={{ marginBottom: 0, maxWidth: 220 }}>
          <label>Month</label>
          <input
            type="month"
            value={month}
            onChange={(e) => setMonth(e.target.value)}
          />
        </div>
      </div>

      {/* Budget list */}
      {budgets.length === 0 ? (
        <div className="glass-card empty-state">
          <p>No budgets set for this month. Click "Add Budget" to create one.</p>
        </div>
      ) : (
        <div style={{ display: 'grid', gap: 12 }}>
          {budgets.map((b) => {
            const pct = b.progress_percent || 0;
            const barColor = pct >= 100 ? '#E74C3C' : pct >= 80 ? '#F39C12' : (b.category_color || '#2E86C1');
            return (
              <div key={b.id} className="glass-card" style={{ padding: 16 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <div>
                    <div style={{ fontSize: 14, fontWeight: 600, color: '#fff' }}>{b.category_name}</div>
                    <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.5)', marginTop: 2 }}>
                      {formatMoney(b.spent)} spent of {formatMoney(b.amount)}
                    </div>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <div style={{ fontSize: 18, fontWeight: 700, color: barColor }}>
                      {pct.toFixed(0)}%
                    </div>
                    <button className="btn-icon" onClick={() => handleDelete(b.id)}>
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
                <div style={{
                  width: '100%',
                  height: 8,
                  background: 'rgba(255,255,255,0.05)',
                  borderRadius: 4,
                  overflow: 'hidden',
                }}>
                  <div style={{
                    width: `${Math.min(100, pct)}%`,
                    height: '100%',
                    background: barColor,
                    borderRadius: 4,
                    transition: 'width 0.3s ease',
                  }} />
                </div>
                {pct >= 100 && (
                  <div style={{ marginTop: 8, fontSize: 12, color: '#E74C3C', display: 'flex', alignItems: 'center', gap: 4 }}>
                    <AlertCircle size={12} /> Budget exceeded
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Modal */}
      {showModal && (
        <div className="modal-overlay" onClick={() => setShowModal(false)}>
          <div className="modal-content glass-card" onClick={(e) => e.stopPropagation()}>
            <h2 style={{ marginBottom: 16 }}>Add Budget</h2>
            <form onSubmit={handleSubmit}>
              <div className="form-group">
                <label>Category</label>
                <select
                  value={form.category}
                  onChange={(e) => setForm({ ...form, category: e.target.value })}
                  required
                >
                  <option value="">-- Select category --</option>
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
              </div>
              <div className="form-group">
                <label>Monthly Limit (\u00A3)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={form.amount}
                  onChange={(e) => setForm({ ...form, amount: e.target.value })}
                  required
                />
              </div>
              <div className="form-group">
                <label>Month</label>
                <input type="month" value={month} disabled />
              </div>
              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 16 }}>
                <button type="button" className="btn-secondary" onClick={() => setShowModal(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn-primary" disabled={saving}>
                  {saving ? 'Saving...' : 'Create Budget'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default BudgetsPage;
