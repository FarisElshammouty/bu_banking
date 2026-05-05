import React, { useState, useEffect } from 'react';
import { fraudAPI } from '../services/api';
import { Bell } from 'lucide-react';
import { SkeletonTable } from '../components/LoadingSkeleton';

const StatusDot = ({ status }) => (
  <span className={`status-dot ${status}`} />
);

const RiskBadge = ({ score }) => {
  const level = score >= 70 ? 'high' : score >= 40 ? 'medium' : 'low';
  return <span className={`risk-badge ${level}`}>{score}</span>;
};

const FraudAlertsPage = () => {
  const [alerts, setAlerts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filters, setFilters] = useState({ status: '' });
  const [selectedAlert, setSelectedAlert] = useState(null);
  const [resolveForm, setResolveForm] = useState({ status: 'resolved', resolution_notes: '' });
  const [resolving, setResolving] = useState(false);

  const fetchAlerts = async () => {
    setLoading(true);
    try {
      const params = {};
      if (filters.status) params.status = filters.status;
      const { data } = await fraudAPI.getAlerts(params);
      setAlerts(data.results || data);
    } catch (err) {
      console.error('Fraud alerts error:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchAlerts(); }, [filters]); // eslint-disable-line

  const handleResolve = async () => {
    if (!selectedAlert) return;
    setResolving(true);
    try {
      await fraudAPI.resolveAlert(selectedAlert.id, resolveForm);
      setSelectedAlert(null);
      setResolveForm({ status: 'resolved', resolution_notes: '' });
      fetchAlerts();
    } catch (err) {
      console.error('Resolve error:', err);
    } finally {
      setResolving(false);
    }
  };

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><Bell size={24} /> Fraud Alerts</h1>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select
            value={filters.status}
            onChange={(e) => setFilters({ ...filters, status: e.target.value })}
          >
            <option value="">All Statuses</option>
            <option value="open">Open</option>
            <option value="investigating">Investigating</option>
            <option value="resolved">Resolved</option>
            <option value="false_positive">False Positive</option>
          </select>
        </div>
      </div>

      <div className="card">
        {loading ? (
          <SkeletonTable rows={6} />
        ) : alerts.length === 0 ? (
          <div className="empty-state"><p>No fraud alerts found</p></div>
        ) : (
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Status</th>
                  <th>Transaction</th>
                  <th>Rule</th>
                  <th>Risk Score</th>
                  <th>Created</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {alerts.map((alert) => (
                  <React.Fragment key={alert.id}>
                    <tr>
                      <td>
                        <StatusDot status={alert.status} />
                        <span style={{ textTransform: 'capitalize' }}>{alert.status.replace('_', ' ')}</span>
                      </td>
                      <td style={{ fontFamily: 'monospace', fontSize: 12 }}>
                        {alert.transaction_detail?.reference || '\u2014'}
                      </td>
                      <td>{alert.rule_name || 'Combined Score'}</td>
                      <td><RiskBadge score={alert.score_contribution} /></td>
                      <td style={{ color: 'var(--text-muted)', fontSize: 13, whiteSpace: 'nowrap' }}>
                        {new Date(alert.created_at).toLocaleDateString('en-GB', {
                          day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
                        })}
                      </td>
                      <td>
                        {alert.status !== 'resolved' && alert.status !== 'false_positive' && (
                          <button
                            className="btn btn-secondary btn-sm"
                            onClick={() => setSelectedAlert(alert)}
                          >
                            Resolve
                          </button>
                        )}
                      </td>
                    </tr>
                    {/* Per-alert explanation row \u2014 compliance gets to
                        see WHY each score happened, not just the number.
                        Renders as an indented sub-row beneath the alert. */}
                    {alert.explanation && alert.explanation.length > 0 && (
                      <tr>
                        <td colSpan={6} style={{
                          padding: '10px 14px 14px 38px',
                          background: 'rgba(255,255,255,0.02)',
                          borderBottom: '1px solid var(--glass-border)',
                        }}>
                          <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
                            Why this scored
                          </div>
                          {alert.explanation.map((e, i) => (
                            <div key={i} style={{
                              fontSize: 13, color: 'var(--text-secondary)',
                              marginBottom: 4, display: 'flex', gap: 8,
                              alignItems: 'flex-start',
                            }}>
                              <span style={{
                                color: 'var(--accent-orange)',
                                fontFamily: 'var(--font-mono)',
                                fontSize: 11, fontWeight: 600,
                                whiteSpace: 'nowrap',
                                paddingTop: 2,
                              }}>
                                +{e.contribution}
                              </span>
                              <span>
                                <b>{e.factor}</b>: {e.detail}
                              </span>
                            </div>
                          ))}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Resolve Modal */}
      {selectedAlert && (
        <div className="modal-overlay" onClick={() => setSelectedAlert(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h3>Resolve Alert</h3>
            <p style={{ color: 'var(--text-muted)', marginBottom: 16, fontSize: 14 }}>
              Transaction: <span style={{ fontFamily: 'monospace', color: 'var(--text-secondary)' }}>
                {selectedAlert.transaction_detail?.reference}
              </span>
              <br />
              Rule: <span style={{ color: 'var(--text-secondary)' }}>{selectedAlert.rule_name || 'Combined Score'}</span>
            </p>
            <div className="form-group">
              <label>Resolution Status</label>
              <select
                value={resolveForm.status}
                onChange={(e) => setResolveForm({ ...resolveForm, status: e.target.value })}
                style={{ width: '100%', padding: '10px 14px' }}
              >
                <option value="resolved">Resolved</option>
                <option value="false_positive">False Positive</option>
              </select>
            </div>
            <div className="form-group">
              <label>Resolution Notes</label>
              <textarea
                value={resolveForm.resolution_notes}
                onChange={(e) => setResolveForm({ ...resolveForm, resolution_notes: e.target.value })}
                placeholder="Describe the resolution..."
                rows={4}
                style={{
                  width: '100%', padding: '10px 14px',
                  background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.1)',
                  borderRadius: 8, color: 'var(--text-primary)', fontSize: 14,
                  fontFamily: 'inherit', resize: 'vertical',
                }}
              />
            </div>
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <button className="btn btn-secondary" onClick={() => setSelectedAlert(null)}>
                Cancel
              </button>
              <button
                className={`btn btn-primary${resolving ? ' btn-loading' : ''}`}
                style={{ width: 'auto' }}
                onClick={handleResolve}
                disabled={resolving}
              >
                {resolving ? 'Submitting' : 'Submit Resolution'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default FraudAlertsPage;
