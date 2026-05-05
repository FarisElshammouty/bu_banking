import React, { useEffect, useState, useRef, useCallback } from 'react';
import { Building2, Activity } from 'lucide-react';
import { paymentCardsAPI } from '../services/api';

/**
 * TransactionFlow — animated SVG visualisation of money moving between
 * banks on the BU payment network.
 *
 * Polls /api/v1/payment-cards/inventory + /network/banks every 4s,
 * places banks around a circle, and animates a glowing dot along the
 * arc whenever a new transaction is observed (compared to the last
 * snapshot's balance). Pure SVG + CSS animations — no dependency on
 * D3 / canvas / WebGL.
 *
 * Designed for the admin Network Directory page. Visually striking,
 * substantively useful (you can SEE which banks are active right now).
 */

const POLL_MS = 4000;
const SIZE = 480;
const CENTER = SIZE / 2;
const RADIUS = 170;

const fmtGbp = (n) => new Intl.NumberFormat('en-GB', {
  style: 'currency', currency: 'GBP',
  minimumFractionDigits: 0, maximumFractionDigits: 0,
}).format(Number(n) || 0);

// Strip the redundant trailing " Bank" suffix from a name.
//   "Instructor Bank" → "Instructor"
//   "Team 7 Bank"     → "Team 7"
//   "Team 5 Bank App" → "Team 5 Bank App" (suffix isn't trailing, kept whole)
const stripBankSuffix = (raw) => {
  if (!raw) return '';
  return raw.replace(/\s*bank\s*$/i, '').trim();
};

// Short identifier rendered INSIDE the bank circle. We can't fit the
// full name in 44 px so we extract initials / numbers:
//   "Team 7 Bank"     → "T7"
//   "Team 5 Bank App" → "T5"
//   "Instructor Bank" → "IB"   (first letters of two words)
//   "Gregs Bank"      → "GB"
//   "Runtime Bank"    → "RB"
//   "Corporate Bank"  → "CB"
//   "Team1 Bank"      → "T1"   (digit pulled from the first word)
const bankInitials = (raw) => {
  if (!raw) return '';
  const stripped = stripBankSuffix(raw);
  // "Team N" pattern — preserve the team number.
  const teamMatch = stripped.match(/^team\s*(\d+)/i);
  if (teamMatch) return `T${teamMatch[1]}`;
  // Otherwise: first letter of each word, max 2 chars.
  const words = stripped.split(/\s+/).filter(Boolean);
  if (words.length >= 2) {
    return (words[0][0] + words[1][0]).toUpperCase();
  }
  // Single word — first 2 chars.
  return stripped.slice(0, 2).toUpperCase();
};

// Build deterministic positions around a circle for N banks
const positionFor = (i, total) => {
  const angle = (i / total) * 2 * Math.PI - Math.PI / 2;
  return {
    x: CENTER + RADIUS * Math.cos(angle),
    y: CENTER + RADIUS * Math.sin(angle),
  };
};

const TransactionFlow = () => {
  const [banks, setBanks] = useState([]);
  const [pulses, setPulses] = useState([]);
  const lastBalancesRef = useRef({});
  // Mirror of `banks` so the event-listener closure (defined once,
  // outside the React render cycle) can resolve bank IDs to names
  // for notification banners without going stale.
  const banksRef = useRef([]);
  banksRef.current = banks;

  // Helper that pushes pulses into state and schedules their cleanup.
  // Used by both the polling delta-detector and the server event
  // listener. Defined outside useEffect so the event listeners can
  // reuse it without re-binding on every render.
  const firePulses = useCallback((newPulses) => {
    if (!newPulses.length) return;
    setPulses((p) => [...p, ...newPulses].slice(-12));
    setTimeout(() => {
      setPulses((p) => p.filter((x) => !newPulses.find((n) => n.id === x.id)));
    }, 3500);
  }, []);


  useEffect(() => {
    let cancelled = false;
    const fetchOnce = async () => {
      try {
        const res = await paymentCardsAPI.getNetworkBanks({ includeSelf: true });
        if (cancelled) return;
        const next = res.data?.banks || [];
        // Detect balance deltas (proxy for "transaction landed").
        // Without a from/to pair, we can only show a self-loop on the
        // affected bank (a brief flash). The server-broadcast events
        // are the source of truth for full sender→receiver pulses;
        // this fallback exists for changes the server couldn't see
        // (e.g. another team paying us — we only learn via the
        // upstream balance refresh).
        const prev = lastBalancesRef.current;
        const newPulses = [];
        for (const b of next) {
          const prevBal = prev[b.id];
          if (prevBal != null && Math.abs(prevBal - Number(b.balance)) > 0.001) {
            // Self-loop pulse — fromBankId === toBankId means
            // "balance changed but we don't know who the other
            // party was". The render path treats this as a flash
            // on the bank node only.
            newPulses.push({
              id: `delta-${b.id}-${Date.now()}`,
              fromBankId: b.id,
              toBankId: b.id,
              amountLabel: null,
            });
          }
          prev[b.id] = Number(b.balance);
        }
        lastBalancesRef.current = prev;
        setBanks(next);
        firePulses(newPulses);
      } catch (_) { /* network blip — try again next tick */ }
    };
    fetchOnce();
    const id = setInterval(fetchOnce, POLL_MS);
    return () => { cancelled = true; clearInterval(id); };
  }, [firePulses]);

  // Server-broadcast pulse — the source of truth for "show a pulse
  // now". Every successful payment is recorded in an in-memory ring
  // buffer on the Django side; we poll /recent-events/ at 1 Hz with
  // a server-clock cursor so we get exactly-once delivery (the
  // server timestamp avoids client-clock drift). This is what makes
  // the real-time pulse work across browser-context boundaries
  // (incognito vs regular, two machines, etc.) where neither
  // BroadcastChannel nor localStorage can reach.
  //
  // Same-tab window event + BroadcastChannel are kept too as a
  // best-effort instant path: when both /pay and /network are in the
  // same browser context, the broadcast fires in the same tick as the
  // network response, which is faster than the 1-second poll.
  useEffect(() => {
    const sinceRef = { current: 0 };

    const seen = new Set();
    const dispatch = (detail) => {
      if (!detail) return;
      const {
        fromBankId, from_bank_id, toBankId, to_bank_id,
        id, ts, ts_ms, amount,
      } = detail;
      const fromId = fromBankId || from_bank_id || null;
      const toId = toBankId || to_bank_id || null;
      const stamp = ts_ms || ts || Date.now();
      const eventId = id || stamp;
      // De-dupe — same eventId arriving via multiple channels (server
      // poll + BroadcastChannel + window event) shouldn't fire twice.
      if (seen.has(eventId)) return;
      seen.add(eventId);
      if (seen.size > 200) {
        const first = seen.values().next().value;
        seen.delete(first);
      }

      // ONE pulse per payment — dot flies directly from sender's
      // position to receiver's position, not through the centre hub.
      // Gives the visceral "money jumping between banks" effect.
      // The amount rides along so the floating label can show it.
      const amt = amount != null && Number.isFinite(Number(amount))
        ? new Intl.NumberFormat('en-GB', {
            style: 'currency', currency: 'GBP',
          }).format(Number(amount))
        : null;
      firePulses([{
        id: `pulse-${eventId}`,
        fromBankId: fromId,
        toBankId: toId,
        amountLabel: amt,
      }]);
    };

    // ── Server-broadcast poll (our own PayView's local ring buffer) ──
    // Fires for payments we initiate. Cross-tab reliable.
    let cancelled = false;
    const fetchEvents = async () => {
      try {
        const { data } = await paymentCardsAPI.getRecentEvents(sinceRef.current);
        if (cancelled) return;
        if (typeof data?.server_now_ms === 'number') {
          sinceRef.current = data.server_now_ms;
        }
        for (const ev of data?.events || []) {
          if (ev.type === 'payment') dispatch(ev);
        }
      } catch (_) { /* network blip, retry next tick */ }
    };
    fetchEvents();
    const eventPoll = setInterval(fetchEvents, 1000);

    // ── Network-wide feed (proxied /api/recent-events) ──
    // This is what makes OTHER teams' payments visible. Each
    // upstream event has explicit issuing/acquiring bank IDs so we
    // can render a sender→receiver coin flight directly — no
    // delta inference, no guessing. We skip events whose sender is
    // OUR bank because the local ring buffer above already pulsed
    // them; replaying via the network feed would double-fire.
    //
    // Bootstrap behaviour: on the first poll the cursor is 0, which
    // would normally make the upstream return its entire 100-event
    // history (and we'd replay every payment ever). Instead we
    // discard the first response's events and just record the
    // cursor; subsequent polls dispatch only NEW events.
    const networkCursorRef = { current: 0 };
    const bootstrappedNetworkRef = { current: false };
    const fetchNetworkEvents = async () => {
      try {
        const { data } = await paymentCardsAPI.getNetworkEvents(networkCursorRef.current);
        if (cancelled) return;
        if (typeof data?.cursor === 'number') {
          networkCursorRef.current = data.cursor;
        }
        // Throw away the first batch — it's history, not "live".
        if (!bootstrappedNetworkRef.current) {
          bootstrappedNetworkRef.current = true;
          return;
        }
        const ownBankId = banksRef.current.find((b) => b.is_self)?.id;
        for (const ev of data?.events || []) {
          if (ev.type !== 'payment') continue;
          // Suppress duplicates of OUR outgoing — local broadcast
          // already pulsed them at sub-second latency.
          if (ownBankId && ev.from_bank_id === ownBankId) continue;
          dispatch({
            ...ev,
            // Network event ids are small integers; prefix for the
            // dedupe set so they can't collide with our internal
            // 12-hex ids or millisecond timestamps.
            id: `net-${ev.id}`,
          });
        }
      } catch (_) { /* network blip, retry next tick */ }
    };
    fetchNetworkEvents();
    const networkPoll = setInterval(fetchNetworkEvents, 2000);

    // ── Best-effort same-context paths (faster when they apply) ──
    const onWindow = (e) => dispatch(e.detail);
    window.addEventListener('chaseguard:network-payment', onWindow);

    let channel = null;
    try {
      channel = new BroadcastChannel('chaseguard-network');
      channel.onmessage = (e) => {
        if (e.data?.type === 'payment') dispatch(e.data);
      };
    } catch (_) { /* unsupported, ignore */ }

    return () => {
      cancelled = true;
      clearInterval(eventPoll);
      clearInterval(networkPoll);
      window.removeEventListener('chaseguard:network-payment', onWindow);
      if (channel) channel.close();
    };
  }, [firePulses]);

  if (banks.length === 0) {
    return (
      <div style={{
        height: SIZE, display: 'flex',
        alignItems: 'center', justifyContent: 'center',
        color: 'var(--text-muted)',
      }}>
        Loading network…
      </div>
    );
  }

  return (
    <div style={{
      position: 'relative',
      width: '100%',
      maxWidth: SIZE,
      margin: '0 auto',
      aspectRatio: '1 / 1',
    }}>
      <svg
        viewBox={`0 0 ${SIZE} ${SIZE}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
      >
        <defs>
          <radialGradient id="flow-center-glow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="rgba(0,212,255,0.5)" />
            <stop offset="60%" stopColor="rgba(0,212,255,0.05)" />
            <stop offset="100%" stopColor="rgba(0,212,255,0)" />
          </radialGradient>
          {/* Spokes used to use a gradient stroke (cyan → purple),
              but with the default `objectBoundingBox` units a
              perfectly-vertical line has a zero-width bounding box
              and the gradient collapses (Instructor at 12 o'clock
              rendered with no visible stroke). Switching to a solid
              cyan fixes that without needing per-line gradients. */}
          {/* Glow filter — wraps the pulse dot in a bright halo so
              it's impossible to miss against the dark background. */}
          <filter id="pulse-glow" x="-100%" y="-100%" width="300%" height="300%">
            <feGaussianBlur stdDeviation="6" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        {/* Centre glow — represents the network hub */}
        <circle cx={CENTER} cy={CENTER} r={70}
          fill="url(#flow-center-glow)" />
        <circle cx={CENTER} cy={CENTER} r={32}
          fill="rgba(0,212,255,0.15)"
          stroke="rgba(0,212,255,0.6)"
          strokeWidth="1.5" />
        <text x={CENTER} y={CENTER + 4}
          textAnchor="middle"
          fontSize="10"
          fontFamily="var(--font-display)"
          fontWeight="600"
          fill="rgba(255,255,255,0.7)">
          NETWORK
        </text>

        {/* Spokes from centre to each bank — solid cyan stroke
            (see comment on `flow-line` gradient above for why). */}
        {banks.map((b, i) => {
          const pos = positionFor(i, banks.length);
          return (
            <line
              key={`spoke-${b.id}`}
              x1={CENTER} y1={CENTER}
              x2={pos.x} y2={pos.y}
              stroke="rgba(0, 212, 255, 0.35)"
              strokeWidth="1.2"
              opacity={b.blocked ? 0.25 : 1}
            />
          );
        })}

        {/* Pulse animations — a glowing coin flies directly from
            the sender's bank to the receiver's bank with a comet
            trail behind it. Implemented as a CSS transform on a
            <g> wrapper (rock-solid in every browser) instead of
            SMIL <animate> tags (fragile + being deprecated). The
            <g> contains the dot at local (0,0); CSS animates the
            translate() to fly it across the diagram. */}
        {pulses.map((p) => {
          const fromIdx = banks.findIndex((b) => b.id === p.fromBankId);
          const toIdx = banks.findIndex((b) => b.id === p.toBankId);
          if (fromIdx < 0 || toIdx < 0) return null;
          // Self-loop (delta-detector fallback when we don't know
          // the counter-party): just show a brief on-node flash via
          // the bank-node halo path; skip the moving dot.
          if (fromIdx === toIdx) return null;

          const from = positionFor(fromIdx, banks.length);
          const to = positionFor(toIdx, banks.length);
          const dx = to.x - from.x;
          const dy = to.y - from.y;
          const dist = Math.sqrt(dx * dx + dy * dy);
          // Inset endpoints by the node radius so the dot starts at
          // the edge of the sender circle and lands on the edge of
          // the receiver circle, not behind their text.
          const NODE_R = 24;
          const startX = from.x + (dx * NODE_R) / dist;
          const startY = from.y + (dy * NODE_R) / dist;
          const endX = to.x - (dx * NODE_R) / dist;
          const endY = to.y - (dy * NODE_R) / dist;
          // Long-distance flights take fractionally longer so the
          // visual "speed" feels constant regardless of which two
          // banks are involved. Clamped to a sensible range.
          const dur = Math.max(1.4, Math.min(2.6, dist / 180));
          const colour = '#00ff88';
          // CSS variables drive the keyframe animation defined in
          // App.css — passing positions in via inline style keeps
          // the per-pulse calculation here in JS, where it belongs.
          const styleVars = {
            '--tx-from-x': `${startX}px`,
            '--tx-from-y': `${startY}px`,
            '--tx-to-x': `${endX}px`,
            '--tx-to-y': `${endY}px`,
            '--tx-dur': `${dur}s`,
          };
          return (
            <g key={p.id} className="tx-pulse" style={styleVars}>
              {/* Trail — a wider semi-transparent halo for a comet feel */}
              <circle r="22" fill={colour} opacity="0.4" />
              {/* Bright core dot */}
              <circle r="12" fill={colour} stroke="white" strokeWidth="2.5" />
              {/* Floating amount label — only rendered when we know
                  the amount (server-broadcast events provide it; the
                  local delta-detector fallback doesn't). */}
              {p.amountLabel && (
                <>
                  <rect x="-30" y="-32" width="60" height="20" rx="10"
                    fill="rgba(0,255,136,0.95)" stroke="white" strokeWidth="1.5" />
                  <text x="0" y="-18" textAnchor="middle"
                    fontSize="12" fontWeight="700" fill="#0a1f0a"
                    pointerEvents="none">
                    {p.amountLabel}
                  </text>
                </>
              )}
            </g>
          );
        })}

        {/* Bank nodes — also flash bright when a pulse touches them */}
        {banks.map((b, i) => {
          const pos = positionFor(i, banks.length);
          const isSelf = b.is_self;
          // Flash this node if any active pulse names it as sender
          // or receiver. Sender flashes purple (money leaving),
          // receiver flashes green (money arriving). For a self-loop
          // (delta-detector fallback), default to green.
          const asReceiver = pulses.find((p) => p.toBankId === b.id);
          const asSender = pulses.find((p) => p.fromBankId === b.id && p.toBankId !== b.id);
          const flashColour = asReceiver ? '#00ff88'
            : asSender ? '#c084fc'
            : null;
          return (
            <g key={`node-${b.id}`} transform={`translate(${pos.x}, ${pos.y})`}>
              {flashColour && (
                <circle
                  r="22"
                  fill="none"
                  stroke={flashColour}
                  strokeWidth="3"
                  opacity="0.9"
                  filter="url(#pulse-glow)"
                >
                  <animate attributeName="r" values="22;42;22" dur="2.6s" fill="freeze" />
                  <animate attributeName="opacity" values="0.9;0" dur="2.6s" fill="freeze" />
                  <animate attributeName="strokeWidth" values="3;1" dur="2.6s" fill="freeze" />
                </circle>
              )}
              <circle
                r="22"
                fill={isSelf ? 'rgba(0,212,255,0.2)' : 'rgba(168,85,247,0.15)'}
                stroke={
                  b.blocked
                    ? 'rgba(255,71,87,0.7)'
                    : isSelf
                      ? 'rgba(0,212,255,0.8)'
                      : 'rgba(168,85,247,0.5)'
                }
                strokeWidth={isSelf ? '2' : '1'}
              />
              {/* Inside-circle initials — a 1-2 letter at-a-glance
                  marker. Full bank name renders BELOW the circle
                  where there's room to breathe without truncation. */}
              <text
                textAnchor="middle"
                fontSize="11"
                fontWeight="700"
                fill="white"
                y="4"
                pointerEvents="none"
                fontFamily="var(--font-display)"
              >
                {bankInitials(b.name)}
              </text>
              {/* Full bank name — sits below the circle, can be
                  any length. Strip trailing "Bank" for compactness
                  but keep the rest verbatim (so "Instructor",
                  "Corporate", "Team 7" are all readable). */}
              <text
                textAnchor="middle"
                fontSize="10"
                fontWeight="600"
                fill="white"
                y="38"
                pointerEvents="none"
              >
                {stripBankSuffix(b.name)}
              </text>
              <text
                textAnchor="middle"
                fontSize="9"
                fill="rgba(255,255,255,0.55)"
                y="52"
                fontFamily="var(--font-mono)"
              >
                {fmtGbp(b.balance)}
              </text>
            </g>
          );
        })}
      </svg>

      {/* Legend */}
      <div style={{
        display: 'flex', justifyContent: 'center', gap: 18,
        marginTop: 12, fontSize: 11, color: 'var(--text-muted)',
      }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <span style={{
            width: 10, height: 10, borderRadius: '50%',
            background: '#00ff88', boxShadow: '0 0 6px #00ff88',
          }} />
          Sender → receiver flight (with amount label)
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <Activity size={10} />
          Live · refreshes every {POLL_MS / 1000}s
        </span>
      </div>
    </div>
  );
};

export default TransactionFlow;
