import React, { useState, useEffect } from 'react';
import { fraudAPI } from '../services/api';
import { Settings } from 'lucide-react';
import { SkeletonDashboard } from '../components/LoadingSkeleton';

const FraudRulesPage = () => {
  const [rules, setRules] = useState([]);
  const [loading, setLoading] = useState(true);
  const [expandedRule, setExpandedRule] = useState(null);
  const [localParams, setLocalParams] = useState({});
  const [saving, setSaving] = useState(false);

  const fetchRules = async () => {
    try {
      const { data } = await fraudAPI.getRules();
      setRules(data.results || data);
    } catch (err) {
      console.error('Fraud rules error:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchRules(); }, []);

  const handleToggle = async (rule) => {
    try {
      await fraudAPI.updateRule(rule.id, { is_active: !rule.is_active });
      setRules(rules.map(r => r.id === rule.id ? { ...r, is_active: !r.is_active } : r));
    } catch (err) {
      console.error('Toggle error:', err);
    }
  };

  const handleExpand = (rule) => {
    if (expandedRule === rule.id) {
      setExpandedRule(null);
    } else {
      setExpandedRule(rule.id);
      setLocalParams({ ...rule.parameters });
    }
  };

  const handleSaveParams = async (ruleId) => {
    setSaving(true);
    try {
      await fraudAPI.updateRule(ruleId, { parameters: localParams });
      setRules(rules.map(r => r.id === ruleId ? { ...r, parameters: { ...localParams } } : r));
      setExpandedRule(null);
    } catch (err) {
      console.error('Save params error:', err);
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <SkeletonDashboard />;

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><Settings size={24} /> Fraud Rules</h1>
        <span style={{ color: 'var(--text-muted)', fontSize: 14 }}>
          {rules.filter(r => r.is_active).length} of {rules.length} active
        </span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20 }}>
        {rules.map((rule) => (
          <div
            key={rule.id}
            className="glass-card"
            style={{
              borderLeft: `4px solid ${rule.rule_type === 'ml' ? 'var(--accent-purple)' : 'var(--accent-cyan)'}`,
              opacity: rule.is_active ? 1 : 0.6,
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 12 }}>
              <div>
                <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 4 }}>{rule.name}</h3>
                <span className={`badge badge-${rule.rule_type}`}>{rule.rule_type}</span>
              </div>
              <label className="rule-toggle">
                <input
                  type="checkbox"
                  checked={rule.is_active}
                  onChange={() => handleToggle(rule)}
                />
                <span className="slider" />
              </label>
            </div>

            <p style={{ color: 'var(--text-muted)', fontSize: 13, marginBottom: 12 }}>
              {rule.description}
            </p>

            <div style={{ display: 'flex', gap: 16, fontSize: 13 }}>
              <span style={{ color: 'var(--text-secondary)' }}>
                Risk: <strong style={{ color: 'var(--text-primary)' }}>{rule.risk_points}</strong>
              </span>
              <span style={{ color: 'var(--text-secondary)' }}>
                Priority: <strong style={{ color: 'var(--text-primary)' }}>{rule.priority}</strong>
              </span>
              <span className={`badge ${rule.is_blocking ? 'badge-blocking' : 'badge-nonblocking'}`}>
                {rule.is_blocking ? 'Blocking' : 'Non-blocking'}
              </span>
            </div>

            {/* Parameter Editing */}
            {Object.keys(rule.parameters).length > 0 && (
              <>
                <button
                  className="btn btn-secondary btn-sm"
                  style={{ marginTop: 12 }}
                  onClick={() => handleExpand(rule)}
                >
                  {expandedRule === rule.id ? 'Collapse' : 'Edit Parameters'}
                </button>

                {expandedRule === rule.id && (
                  <div className="rule-params">
                    {Object.entries(localParams).map(([key, value]) => (
                      <div className="form-group" key={key}>
                        <label style={{ color: 'var(--text-muted)' }}>{key}</label>
                        <input
                          value={value}
                          onChange={(e) => setLocalParams({ ...localParams, [key]: e.target.value })}
                        />
                      </div>
                    ))}
                    <button
                      className={`btn btn-primary btn-sm${saving ? ' btn-loading' : ''}`}
                      style={{ width: 'auto' }}
                      onClick={() => handleSaveParams(rule.id)}
                      disabled={saving}
                    >
                      {saving ? 'Saving' : 'Save Parameters'}
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};

export default FraudRulesPage;
