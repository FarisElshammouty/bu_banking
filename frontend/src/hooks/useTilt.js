import { useEffect, useRef } from 'react';

/**
 * useTilt — subtle 3D tilt toward the cursor. Writes CSS vars `--rx` and
 * `--ry` (rotation deg on X and Y axes) to the element so the card can
 * `transform: perspective(1000px) rotateX(var(--rx)) rotateY(var(--ry))`.
 *
 * Handler is rAF-throttled: mousemove can fire 1000× a second; we only
 * write style once per frame. Keeps CPU cost flat regardless of input
 * rate.
 *
 * @param {number} max - Max tilt in degrees. Default 6 — strong enough
 *                       to feel alive, gentle enough to not cause motion
 *                       discomfort.
 */
export default function useTilt(max = 6) {
  const ref = useRef(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) return undefined;

    let rafId = 0;
    let pendingRx = 0;
    let pendingRy = 0;
    let hasPending = false;

    const flush = () => {
      rafId = 0;
      if (!hasPending) return;
      hasPending = false;
      el.style.setProperty('--rx', `${pendingRx}deg`);
      el.style.setProperty('--ry', `${pendingRy}deg`);
    };

    const handleMove = (e) => {
      const rect = el.getBoundingClientRect();
      // Normalise cursor to [-1, 1] on each axis (centre = 0).
      const x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      const y = ((e.clientY - rect.top) / rect.height) * 2 - 1;
      pendingRy = x * max;
      pendingRx = -y * max;
      hasPending = true;
      if (!rafId) rafId = requestAnimationFrame(flush);
    };
    const handleLeave = () => {
      if (rafId) cancelAnimationFrame(rafId);
      rafId = 0;
      hasPending = false;
      el.style.setProperty('--rx', '0deg');
      el.style.setProperty('--ry', '0deg');
    };

    el.addEventListener('mousemove', handleMove, { passive: true });
    el.addEventListener('mouseleave', handleLeave, { passive: true });
    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      el.removeEventListener('mousemove', handleMove);
      el.removeEventListener('mouseleave', handleLeave);
    };
  }, [max]);

  return ref;
}
