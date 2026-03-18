import React from 'react';

export const SkeletonCard = () => (
  <div className="glass-card" style={{ padding: 20 }}>
    <div className="skeleton skeleton-text" style={{ width: '40%' }} />
    <div className="skeleton skeleton-title" />
    <div className="skeleton skeleton-text" style={{ width: '60%' }} />
  </div>
);

export const SkeletonTable = ({ rows = 5 }) => (
  <div className="glass-card">
    <div className="skeleton skeleton-title" style={{ width: '30%', marginBottom: 24 }} />
    {Array.from({ length: rows }).map((_, i) => (
      <div key={i} className="skeleton skeleton-text" style={{ width: `${80 - i * 5}%`, marginBottom: 12 }} />
    ))}
  </div>
);

export const SkeletonDashboard = () => (
  <div className="page-enter">
    <div className="skeleton skeleton-title" style={{ width: '35%', marginBottom: 24 }} />
    <div className="dashboard-grid">
      {[1, 2, 3].map(i => <SkeletonCard key={i} />)}
    </div>
    <SkeletonTable />
  </div>
);
