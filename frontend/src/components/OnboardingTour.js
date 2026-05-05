import React, { useEffect, useState, useCallback, useLayoutEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { ChevronRight, ChevronLeft, X, Sparkles } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

/**
 * OnboardingTour — interactive spotlight walkthrough.
 *
 * For each step that names a `target` (CSS selector), the component:
 *   • Locates the target element in the DOM
 *   • Scrolls it into view
 *   • Renders a four-segment overlay around its bounding rect, dimming
 *     the rest of the screen and leaving the target itself fully lit
 *   • Anchors a callout box adjacent to the target (placement = top /
 *     bottom / left / right) with a triangular arrow pointing AT the
 *     element so the user knows exactly what's being talked about
 *
 * Steps without a target render as a centred modal — used for welcome
 * + closing slides where there's no specific element to highlight.
 *
 * Recomputes on window resize / scroll so the callout follows the
 * target if layout shifts under it.
 *
 * Storage key bumped to v2 to re-trigger the tour for users who
 * dismissed the previous (centred-modal) version.
 */

const STORAGE_KEY = 'cg_tour_seen_v2';

// ── Per-role tour scripts ──
//
// Each step:
//   title       headline
//   body        one-paragraph explanation (markdown bold supported)
//   target?     CSS selector — element to spotlight
//   placement?  'top' | 'bottom' | 'left' | 'right' (default 'right')
//
// When target is omitted the step renders as a centred modal.
const TOURS = {
  customer: [
    {
      title: 'Welcome to ChaseGuard 👋',
      body: "30-second tour. We'll walk you through the things you'll use most. Click **Next** at each stop, or **Skip** to dismiss.",
    },
    {
      target: '.sidebar-nav',
      placement: 'right',
      title: 'Your sidebar',
      body: 'All navigation lives here. Sections are grouped — **Banking**, **Wellness**, **Account**. We\'ll point out the highlights next.',
    },
    {
      target: '[data-tour="nav-pay"]',
      placement: 'right',
      title: 'Pay anyone on the network',
      body: 'Send money to **any team\'s bank** by tapping your NFC card. The destination dropdown lists every bank live, including the Instructor Bank with sub-team routing.',
    },
    {
      target: '[data-tour="nav-my-cards"]',
      placement: 'right',
      title: 'Your NFC cards',
      body: 'Live tap-to-pay activity feed, balance per card, and one-click drill-in. Hover a card to see the 3-D tilt animation.',
    },
    {
      target: '[data-tour="notification-bell"]',
      placement: 'right',
      title: 'Notification bell',
      body: 'Charges, security alerts, budget warnings, payment receipts — everything important shows up here in real time.',
    },
    {
      target: '[data-tour="chatbot-fab"]',
      placement: 'left',
      title: 'AI assistant',
      body: 'Ask anything in plain English: *"what\'s my balance?"*, *"how do I send money to Team 4?"*, *"show my recent transactions"*. Powered by Llama 3.1 running locally on this machine — no API key, no cloud calls.',
    },
    {
      title: 'You\'re all set ✨',
      body: 'Press **⌘K** anywhere to jump to any page. Click the chat bubble for help. Have fun!',
    },
  ],
  admin: [
    {
      title: 'Welcome, Admin 🛠',
      body: 'Quick tour of what\'s available to you that customers don\'t see. 30 seconds.',
    },
    {
      target: '[data-tour="nav-payment-cards"]',
      placement: 'right',
      title: 'Payment Cards admin',
      body: 'Issue new NFC cards to customers, link existing tags to bank accounts, take test payments via the local NFC reader.',
    },
    {
      target: '[data-tour="nav-network"]',
      placement: 'right',
      title: 'Network Directory',
      body: 'Live view of every bank on the BU payment network with an animated transaction-flow visualisation. Pulses fire as money moves.',
    },
    {
      target: '[data-tour="nav-admin"]',
      placement: 'right',
      title: 'System Health',
      body: '30-day activity charts, system status, manage users + roles. Polls every 30 seconds.',
    },
    {
      target: '[data-tour="nav-fraud"]',
      placement: 'right',
      title: 'Fraud Centre',
      body: 'Open alerts, the rules engine, pending high-risk transactions. Each alert ships with **per-feature explanations** — defensible to compliance + regulators.',
    },
    {
      target: '[data-tour="chatbot-fab"]',
      placement: 'left',
      title: 'AI assistant',
      body: 'Ask the local Llama 3.1 anything: bank-wide stats, navigation help, system explanations.',
    },
    {
      title: 'Get going',
      body: 'Press **⌘K** to jump to any page instantly. Have fun managing the bank.',
    },
  ],
  compliance: [
    {
      title: 'Compliance tour 🛡',
      body: 'Here\'s your investigation toolkit. 30 seconds.',
    },
    {
      target: '[data-tour="nav-fraud"]',
      placement: 'right',
      title: 'Fraud Centre',
      body: 'Open alerts, rules engine, pending transactions. Each alert breaks down per-feature contributions so you can defend the verdict.',
    },
    {
      target: '[data-tour="nav-fraud-alerts"]',
      placement: 'right',
      title: 'Alerts queue',
      body: 'All open alerts, filterable by status. Click to see why each fired and resolve / escalate.',
    },
    {
      target: '[data-tour="nav-network"]',
      placement: 'right',
      title: 'Network Directory',
      body: 'Spot blocked banks across the network and rank teams by activity.',
    },
    {
      title: 'Ready to investigate',
      body: 'Press **⌘K** anywhere to jump straight to a feature.',
    },
  ],
  teller: [
    {
      title: 'Teller tour 💼',
      body: 'Quick look at what you\'ll use day-to-day.',
    },
    {
      target: '[data-tour="nav-accounts"]',
      placement: 'right',
      title: 'Customer accounts',
      body: 'Look up any customer\'s accounts, see balances, process deposits on their behalf.',
    },
    {
      target: '[data-tour="nav-businesses"]',
      placement: 'right',
      title: 'Businesses',
      body: 'Manage merchant records, flag sanctioned businesses for compliance.',
    },
    {
      title: 'Done',
      body: 'Press **⌘K** anywhere for fast navigation.',
    },
  ],
};

// ── Geometry helpers ──
const PAD = 8;          // padding around target inside the spotlight cutout
const ARROW = 10;       // arrow size in px
const GAP = 18;         // gap between target and callout

const renderRich = (text) => {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((p, i) => {
    if (p.startsWith('**') && p.endsWith('**')) {
      return <b key={i}>{p.slice(2, -2)}</b>;
    }
    return <span key={i}>{p}</span>;
  });
};

// Compute callout coordinates given the target's bounding rect.
const computeCalloutPosition = (rect, placement, calloutW = 360, calloutH = 180) => {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  let top = 0, left = 0, arrowSide = 'left', arrowOffset = '50%';

  switch (placement) {
    case 'left':
      left = rect.left - calloutW - GAP;
      top = rect.top + rect.height / 2 - calloutH / 2;
      arrowSide = 'right';
      break;
    case 'top':
      top = rect.top - calloutH - GAP;
      left = rect.left + rect.width / 2 - calloutW / 2;
      arrowSide = 'bottom';
      break;
    case 'bottom':
      top = rect.bottom + GAP;
      left = rect.left + rect.width / 2 - calloutW / 2;
      arrowSide = 'top';
      break;
    case 'right':
    default:
      left = rect.right + GAP;
      top = rect.top + rect.height / 2 - calloutH / 2;
      arrowSide = 'left';
      break;
  }

  // Clamp to viewport so the callout never sits half off-screen
  const margin = 12;
  if (left < margin) left = margin;
  if (left + calloutW > vw - margin) left = vw - calloutW - margin;
  if (top < margin) top = margin;
  if (top + calloutH > vh - margin) top = vh - calloutH - margin;

  // Recompute the arrow offset so it still points at the target's centre
  // even after we clamped the callout into view.
  if (arrowSide === 'left' || arrowSide === 'right') {
    const targetCenterY = rect.top + rect.height / 2;
    const off = targetCenterY - top;
    arrowOffset = `${Math.max(ARROW * 2, Math.min(calloutH - ARROW * 2, off))}px`;
  } else {
    const targetCenterX = rect.left + rect.width / 2;
    const off = targetCenterX - left;
    arrowOffset = `${Math.max(ARROW * 2, Math.min(calloutW - ARROW * 2, off))}px`;
  }

  return { top, left, arrowSide, arrowOffset };
};

const OnboardingTour = () => {
  const { user, role, isAuthenticated } = useAuth();
  const [step, setStep] = useState(0);
  const [open, setOpen] = useState(false);
  const [targetRect, setTargetRect] = useState(null);
  const calloutRef = useRef(null);

  const userKey = user?.id ? `${STORAGE_KEY}:${user.id}` : null;

  // Auto-show on first authenticated render, gated by per-user
  // localStorage. Tiny delay so the page has time to settle (sidebar
  // animations, data fetches) before we try to locate targets.
  useEffect(() => {
    if (!isAuthenticated || !userKey) return;
    try {
      const seen = localStorage.getItem(userKey);
      if (!seen) {
        const t = setTimeout(() => setOpen(true), 700);
        return () => clearTimeout(t);
      }
    } catch (_) { /* ignore */ }
  }, [isAuthenticated, userKey]);

  const tour = TOURS[role] || TOURS.customer;
  const current = tour[step];
  const isLast = step === tour.length - 1;

  // Locate the target element + recompute its bounding rect on:
  //   - step change
  //   - window resize
  //   - window scroll (in case the target is in a scrollable container)
  // We use useLayoutEffect to read layout synchronously after DOM
  // updates so the callout position never lags behind by a frame.
  useLayoutEffect(() => {
    if (!open || !current?.target) {
      setTargetRect(null);
      return undefined;
    }

    const update = () => {
      const el = document.querySelector(current.target);
      if (!el) {
        setTargetRect(null);
        return;
      }
      // Scroll the target into view if it's off-screen — gentle, non-jumpy.
      const rect = el.getBoundingClientRect();
      const offscreen =
        rect.bottom < 0 ||
        rect.top > window.innerHeight ||
        rect.right < 0 ||
        rect.left > window.innerWidth;
      if (offscreen) {
        el.scrollIntoView({ block: 'center', behavior: 'smooth' });
      }
      setTargetRect(el.getBoundingClientRect());
    };

    update();
    window.addEventListener('resize', update);
    window.addEventListener('scroll', update, true);
    // Re-measure after a tick in case the target's parent animates in
    const t = setTimeout(update, 220);
    return () => {
      window.removeEventListener('resize', update);
      window.removeEventListener('scroll', update, true);
      clearTimeout(t);
    };
  }, [open, step, current?.target]);

  const dismiss = useCallback(() => {
    setOpen(false);
    setStep(0);
    if (userKey) {
      try { localStorage.setItem(userKey, '1'); } catch (_) { /* ignore */ }
    }
  }, [userKey]);

  if (!isAuthenticated || !open || !current) return null;

  // Centred-modal mode (no target)
  if (!current.target || !targetRect) {
    return createPortal(
      <>
        <div
          className="tour-overlay-full"
          onClick={dismiss}
          aria-hidden="true"
        />
        <div className="tour-callout tour-callout-centred">
          <TourBody
            current={current}
            step={step}
            total={tour.length}
            isLast={isLast}
            onPrev={() => setStep((s) => Math.max(0, s - 1))}
            onNext={() => setStep((s) => s + 1)}
            onJump={(i) => setStep(i)}
            onDismiss={dismiss}
          />
        </div>
      </>,
      document.body,
    );
  }

  // Spotlight-mode (target highlighted, callout adjacent)
  const placement = current.placement || 'right';
  const cw = 380;
  const ch = 200;
  const { top: cTop, left: cLeft, arrowSide, arrowOffset } =
    computeCalloutPosition(targetRect, placement, cw, ch);

  // Spotlight cutout coords (target plus padding)
  const sx = targetRect.left - PAD;
  const sy = targetRect.top - PAD;
  const sw = targetRect.width + PAD * 2;
  const sh = targetRect.height + PAD * 2;

  return createPortal(
    <>
      {/* Four overlay panels surrounding the target rect — leaves the
          target fully lit while dimming everything else. clip-path
          would be cleaner but breaks pointer events; this is reliable. */}
      <div className="tour-overlay" style={{ top: 0, left: 0, right: 0, height: Math.max(0, sy) }} />
      <div className="tour-overlay" style={{ top: sy + sh, left: 0, right: 0, bottom: 0 }} />
      <div className="tour-overlay" style={{ top: sy, left: 0, width: Math.max(0, sx), height: sh }} />
      <div className="tour-overlay" style={{ top: sy, left: sx + sw, right: 0, height: sh }} />

      {/* Target outline — pulsing ring that frames the lit element */}
      <div
        className="tour-spotlight-ring"
        style={{ top: sy, left: sx, width: sw, height: sh }}
        aria-hidden="true"
      />

      {/* Callout */}
      <div
        ref={calloutRef}
        className={`tour-callout tour-callout-${arrowSide}`}
        style={{ top: cTop, left: cLeft, width: cw }}
      >
        <span className="tour-arrow" style={{ [arrowSide === 'top' || arrowSide === 'bottom' ? 'left' : 'top']: arrowOffset }} />
        <TourBody
          current={current}
          step={step}
          total={tour.length}
          isLast={isLast}
          onPrev={() => setStep((s) => Math.max(0, s - 1))}
          onNext={() => setStep((s) => s + 1)}
          onJump={(i) => setStep(i)}
          onDismiss={dismiss}
        />
      </div>
    </>,
    document.body,
  );
};

const TourBody = ({ current, step, total, isLast, onPrev, onNext, onJump, onDismiss }) => (
  <>
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
      <div style={{
        display: 'inline-flex', alignItems: 'center', gap: 6,
        color: 'var(--accent-cyan)', fontSize: 11,
        textTransform: 'uppercase', letterSpacing: 1, fontWeight: 600,
      }}>
        <Sparkles size={11} />
        Step {step + 1} of {total}
      </div>
      <button
        onClick={onDismiss}
        className="btn btn-secondary"
        style={{ width: 26, height: 26, padding: 0 }}
        aria-label="Dismiss tour"
      >
        <X size={12} />
      </button>
    </div>
    <h3 style={{
      margin: '0 0 8px',
      fontFamily: 'var(--font-display)',
      fontSize: 18,
      fontWeight: 700,
    }}>
      {current.title}
    </h3>
    <p style={{
      margin: 0,
      color: 'var(--text-secondary)',
      lineHeight: 1.55,
      fontSize: 13.5,
    }}>
      {renderRich(current.body)}
    </p>
    {/* Progress dots */}
    <div style={{
      display: 'flex', gap: 6, justifyContent: 'center',
      margin: '14px 0 12px',
    }}>
      {Array.from({ length: total }).map((_, i) => (
        <div
          key={i}
          onClick={() => onJump(i)}
          style={{
            width: i === step ? 22 : 7,
            height: 7,
            borderRadius: 4,
            background: i === step ? 'var(--accent-cyan)' : 'rgba(255,255,255,0.2)',
            cursor: 'pointer',
            transition: 'all 0.3s ease',
          }}
        />
      ))}
    </div>
    <div style={{ display: 'flex', gap: 6 }}>
      {step > 0 && (
        <button onClick={onPrev} className="btn btn-secondary" style={{ flex: 1, padding: '6px 10px', fontSize: 12 }}>
          <ChevronLeft size={12} /> Back
        </button>
      )}
      {!isLast ? (
        <button onClick={onNext} className="btn btn-primary" style={{ flex: 2, padding: '6px 10px', fontSize: 12 }}>
          Next <ChevronRight size={12} />
        </button>
      ) : (
        <button onClick={onDismiss} className="btn btn-primary" style={{ flex: 2, padding: '6px 10px', fontSize: 12 }}>
          Get started <Sparkles size={12} />
        </button>
      )}
    </div>
    <button
      onClick={onDismiss}
      style={{
        background: 'none', border: 'none',
        color: 'var(--text-muted)', cursor: 'pointer',
        fontSize: 11, marginTop: 8,
        width: '100%', textAlign: 'center',
      }}
    >
      Skip the tour
    </button>
  </>
);

export default OnboardingTour;
