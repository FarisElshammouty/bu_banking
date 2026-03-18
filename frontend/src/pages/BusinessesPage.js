import React, { useState, useEffect } from 'react';
import { businessAPI } from '../services/api';
import { Building2, Plus, Edit2, Trash2, ShieldAlert, X } from 'lucide-react';
import { SkeletonDashboard } from '../components/LoadingSkeleton';

const BusinessesPage = () => {
  const [businesses, setBusinesses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState({ name: '', category: '', sanctioned: false });
  const [error, setError] = useState('');
  const [filterSanctioned, setFilterSanctioned] = useState('');

  const fetchBusinesses = async () => {
    try {
      const params = {};
      if (filterSanctioned !== '') params.sanctioned = filterSanctioned;
      const { data } = await businessAPI.list(params);
      setBusinesses(data.results || data);
    } catch (err) {
      console.error('Business list error:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchBusinesses(); }, [filterSanctioned]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    try {
      if (editingId) {
        await businessAPI.update(editingId, form);
      } else {
        await businessAPI.create(form);
      }
      setShowForm(false);
      setEditingId(null);
      setForm({ name: '', category: '', sanctioned: false });
      fetchBusinesses();
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to save business');
    }
  };

  const handleEdit = (biz) => {
    setForm({ name: biz.name, category: biz.category, sanctioned: biz.sanctioned });
    setEditingId(biz.id);
    setShowForm(true);
  };

  const handleDelete = async (id) => {
    if (!window.confirm('Delete this business?')) return;
    try {
      await businessAPI.delete(id);
      fetchBusinesses();
    } catch (err) {
      console.error('Delete error:', err);
    }
  };

  if (loading) return <SkeletonDashboard />;

  return (
    <div className="page-enter">
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h1><Building2 size={24} /> Businesses</h1>
        <button className="btn btn-primary" onClick={() => { setShowForm(true); setEditingId(null); setForm({ name: '', category: '', sanctioned: false }); }}>
          <Plus size={16} /> Add Business
        </button>
      </div>

      <div className="glass-card" style={{ marginBottom: 20 }}>
        <div className="form-group" style={{ marginBottom: 0, maxWidth: 200 }}>
          <label>Filter</label>
          <select value={filterSanctioned} onChange={(e) => setFilterSanctioned(e.target.value)}>
            <option value="">All Businesses</option>
            <option value="true">Sanctioned</option>
            <option value="false">Not Sanctioned</option>
          </select>
        </div>
      </div>

      {showForm && (
        <div className="modal-overlay" onClick={() => setShowForm(false)}>
          <div className="glass-card" style={{ maxWidth: 500, margin: 'auto', position: 'relative' }} onClick={e => e.stopPropagation()}>
            <button className="btn" style={{ position: 'absolute', top: 12, right: 12 }} onClick={() => setShowForm(false)}>
              <X size={18} />
            </button>
            <h2 style={{ fontSize: 18, fontWeight: 600, marginBottom: 20 }}>
              {editingId ? 'Edit Business' : 'Add Business'}
            </h2>
            {error && <div className="alert alert-danger">{error}</div>}
            <form onSubmit={handleSubmit}>
              <div className="form-group">
                <label>Business Name</label>
                <input type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
              </div>
              <div className="form-group">
                <label>Category</label>
                <input type="text" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} required placeholder="e.g. Retail, Finance, Technology" />
              </div>
              <div className="form-group" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <input type="checkbox" id="sanctioned" checked={form.sanctioned} onChange={(e) => setForm({ ...form, sanctioned: e.target.checked })} style={{ width: 'auto' }} />
                <label htmlFor="sanctioned" style={{ margin: 0, color: form.sanctioned ? '#ff4757' : 'inherit' }}>
                  Sanctioned
                </label>
              </div>
              <button type="submit" className="btn btn-primary" style={{ width: '100%' }}>
                {editingId ? 'Update' : 'Create'} Business
              </button>
            </form>
          </div>
        </div>
      )}

      <div className="glass-card">
        {businesses.length === 0 ? (
          <div className="empty-state"><p>No businesses found</p></div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Category</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {businesses.map(biz => (
                <tr key={biz.id}>
                  <td style={{ fontWeight: 500 }}>{biz.name}</td>
                  <td>
                    <span className="badge">{biz.category}</span>
                  </td>
                  <td>
                    {biz.sanctioned ? (
                      <span className="risk-badge" style={{ background: 'rgba(255,71,87,0.2)', color: '#ff4757' }}>
                        <ShieldAlert size={12} /> SANCTIONED
                      </span>
                    ) : (
                      <span className="risk-badge" style={{ background: 'rgba(0,255,136,0.15)', color: '#00ff88' }}>
                        Active
                      </span>
                    )}
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button className="btn" onClick={() => handleEdit(biz)} title="Edit">
                        <Edit2 size={14} />
                      </button>
                      <button className="btn" onClick={() => handleDelete(biz.id)} title="Delete" style={{ color: '#ff4757' }}>
                        <Trash2 size={14} />
                      </button>
                    </div>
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

export default BusinessesPage;
