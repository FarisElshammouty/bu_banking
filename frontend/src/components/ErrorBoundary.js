import React from 'react';

/**
 * Top-level error boundary.
 *
 * Catches render-phase exceptions anywhere below it in the React tree
 * and shows a recoverable fallback instead of a blank white page. The
 * fallback surfaces:
 *
 *   - The most recent X-Request-ID we've seen on the wire (set by
 *     api.js's response interceptor on every response).
 *   - A "Try again" button that resets the boundary so the user can
 *     stay in their session — handy when only one view crashed.
 *   - A "Reload" button as the nuclear option.
 *
 * In development we also dump the stack to the console so engineers
 * see the full trace; production hides it.
 *
 * NB: error boundaries do NOT catch errors in event handlers, async
 * code, or SSR. We accept that — async failures already surface via
 * axios interceptors, and we'd rather not over-trap and hide bugs.
 */
class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null, requestId: '' };
    this._handleReset = this._handleReset.bind(this);
    this._handleReload = this._handleReload.bind(this);
  }

  static getDerivedStateFromError(error) {
    let requestId = '';
    try {
      requestId = window.__lastRequestId || '';
    } catch (e) {
      requestId = '';
    }
    return { hasError: true, error, requestId };
  }

  componentDidCatch(error, info) {
    // eslint-disable-next-line no-console
    console.error('ErrorBoundary caught:', error, info?.componentStack);
  }

  _handleReset() {
    this.setState({ hasError: false, error: null, requestId: '' });
  }

  _handleReload() {
    window.location.reload();
  }

  render() {
    if (!this.state.hasError) return this.props.children;

    const isDev = process.env.NODE_ENV !== 'production';
    return (
      <div role="alert" aria-live="assertive" style={styles.wrap}>
        <div style={styles.card}>
          <h1 style={styles.title}>Something went wrong</h1>
          <p style={styles.body}>
            An unexpected error occurred while rendering this page.
            Your account and balances are safe — this is a UI fault,
            not a transaction failure.
          </p>
          {this.state.requestId && (
            <p style={styles.body}>
              If you contact support, share this reference:{' '}
              <code
                style={styles.refCode}
                aria-label={`Reference ${this.state.requestId}`}
              >
                {this.state.requestId}
              </code>
            </p>
          )}
          <div style={styles.actions}>
            <button
              type="button"
              onClick={this._handleReset}
              style={styles.btnPrimary}
            >
              Try again
            </button>
            <button
              type="button"
              onClick={this._handleReload}
              style={styles.btnGhost}
            >
              Reload page
            </button>
          </div>
          {isDev && this.state.error && (
            <details style={styles.devDetails}>
              <summary>Developer details (dev only)</summary>
              <pre style={styles.devPre}>
                {String(this.state.error?.stack || this.state.error)}
              </pre>
            </details>
          )}
        </div>
      </div>
    );
  }
}

const styles = {
  wrap: {
    minHeight: '60vh',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    padding: 24,
  },
  card: {
    maxWidth: 540,
    width: '100%',
    background: 'var(--glass-bg, rgba(255,255,255,0.05))',
    border: '1px solid var(--accent-red, #ff4757)',
    borderRadius: 12,
    padding: 32,
    boxShadow: '0 6px 28px rgba(255,71,87,0.15)',
  },
  title: { margin: '0 0 12px', fontSize: 22, color: 'var(--accent-red, #ff4757)' },
  body: { lineHeight: 1.6, color: 'var(--text-secondary, #aaa)' },
  refCode: {
    background: 'rgba(0,0,0,0.3)',
    padding: '2px 6px',
    borderRadius: 4,
    fontFamily: 'monospace',
    fontSize: 13,
  },
  actions: { display: 'flex', gap: 12, marginTop: 20, flexWrap: 'wrap' },
  btnPrimary: {
    padding: '10px 18px',
    background: 'var(--accent-cyan, #00d4ff)',
    color: '#05101b',
    border: 'none',
    borderRadius: 6,
    fontWeight: 700,
    cursor: 'pointer',
  },
  btnGhost: {
    padding: '10px 18px',
    background: 'transparent',
    color: 'var(--text-primary, #fff)',
    border: '1px solid rgba(255,255,255,0.2)',
    borderRadius: 6,
    cursor: 'pointer',
  },
  devDetails: { marginTop: 20, color: 'var(--text-muted, #888)', fontSize: 13 },
  devPre: {
    whiteSpace: 'pre-wrap',
    wordBreak: 'break-word',
    background: 'rgba(0,0,0,0.4)',
    padding: 12,
    borderRadius: 6,
    fontSize: 12,
    overflow: 'auto',
    maxHeight: 240,
  },
};

export default ErrorBoundary;
