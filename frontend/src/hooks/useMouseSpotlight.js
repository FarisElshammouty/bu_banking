import { useEffect, useRef } from 'react';

/**
 * useMouseSpotlight — attaches mousemove listeners that write the cursor's
 * position (relative to the element, as a percentage) to CSS custom
 * properties `--mx` and `--my` on the target. A card can then render a
 * radial-gradient spotlight that follows the cursor:
 *
 *   .card { background: radial-gradient(circle at var(--mx) var(--my), ...) }
 *
 * The handler is rAF-throttled so we only write style vars once per
 * animation frame, regardless of how often mousemove fires (browsers
 * commonly fire it 500-1000× a second). This turns a potentially
 * layout-thrashing loop into a 60-Hz ceiling.
 *
 * Returns a ref to attach to the target element.
 */
export default function useMouseSpotlight() {
  const ref = useRef(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) {
      el.style.setProperty('--mx', '50%');
      el.style.setProperty('--my', '50%');
      return undefined;
    }

    let rafId = 0;
    let pendingX = 50;
    let pendingY = 50;
    let hasPending = false;

    const flush = () => {
      rafId = 0;
      if (!hasPending) return;
      hasPending = false;
      el.style.setProperty('--mx', `${pendingX}%`);
      el.style.setProperty('--my', `${pendingY}%`);
    };

    const handleMove = (e) => {
      const rect = el.getBoundingClientRect();
      pendingX = ((e.clientX - rect.left) / rect.width) * 100;
      pendingY = ((e.clientY - rect.top) / rect.height) * 100;
      hasPending = true;
      if (!rafId) rafId = requestAnimationFrame(flush);
    };
    const handleLeave = () => {
      if (rafId) cancelAnimationFrame(rafId);
      rafId = 0;
      hasPending = false;
      el.style.setProperty('--mx', '50%');
      el.style.setProperty('--my', '50%');
    };

    el.addEventListener('mousemove', handleMove, { passive: true });
    el.addEventListener('mouseleave', handleLeave, { passive: true });
    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      el.removeEventListener('mousemove', handleMove);
      el.removeEventListener('mouseleave', handleLeave);
    };
  }, []);

  return ref;
}
