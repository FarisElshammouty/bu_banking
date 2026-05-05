import { useState, useEffect, useRef } from 'react';

/**
 * Tween a number from its current displayed value up to ``targetValue``.
 *
 * Bug history: a previous version stored ``prevTarget`` in a ref that
 * was updated unconditionally at the top of the effect, then early-
 * returned if ``target === prevTarget``. That broke under React 18
 * StrictMode in dev: every effect runs twice (mount + cleanup +
 * remount). The first run set prevTarget to the new target and started
 * the rAF; cleanup cancelled it; the second run saw target === prevTarget
 * and bailed without ever restarting the animation, leaving every
 * count-up stuck at 0 forever.
 *
 * The fix is to drive the animation off the **currently displayed
 * value**, not a "previous target" sentinel:
 *   • Mirror ``value`` into a ref so we can read it from inside the
 *     effect without taking a dependency on it (which would loop).
 *   • Each effect run animates from `valueRef.current` (where the
 *     number is RIGHT NOW) up to the new target. If StrictMode
 *     re-runs the effect, the first run was cancelled before it
 *     could move the value, so the second run animates the same
 *     0 → target it would have anyway.
 *   • Skip animation only if the displayed value is already at the
 *     target within rounding tolerance — never based on a sentinel
 *     that can desync under cleanup-rerun.
 */
export function useCountUp(targetValue, duration = 1000, decimals = 0) {
  const [value, setValue] = useState(0);
  const valueRef = useRef(0);
  // Keep the ref in sync with state every render so the effect
  // closure always reads the latest displayed value as its start
  // point — no stale closure, no missing dependency.
  valueRef.current = value;

  useEffect(() => {
    const target = Number(targetValue) || 0;
    const start = valueRef.current;

    // Already at the target (within sub-decimal precision) — no work.
    const epsilon = decimals > 0 ? 10 ** -(decimals + 2) : 0.5;
    if (Math.abs(target - start) < epsilon) {
      // Snap exactly so a tiny drift doesn't accumulate over re-runs.
      if (start !== target) setValue(target);
      return undefined;
    }

    let startTime = null;
    let rafId;
    const easeOut = (t) => t * (2 - t);

    const animate = (timestamp) => {
      if (!startTime) startTime = timestamp;
      const elapsed = timestamp - startTime;
      const progress = Math.min(elapsed / duration, 1);
      const easedProgress = easeOut(progress);
      const current = start + (target - start) * easedProgress;

      setValue(current);

      if (progress < 1) {
        rafId = requestAnimationFrame(animate);
      }
    };

    rafId = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(rafId);
  }, [targetValue, duration, decimals]);

  return value.toLocaleString('en-GB', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

/**
 * Variant that returns the raw tweened Number rather than a
 * localized string. Use this when you want to feed the value into a
 * custom formatter (e.g. formatGBP, which parses its input with a
 * regex that doesn't accept thousands separators) — passing the
 * raw number sidesteps the lossy string round-trip.
 */
export function useCountUpNumber(targetValue, duration = 1000) {
  const [value, setValue] = useState(0);
  const valueRef = useRef(0);
  valueRef.current = value;

  useEffect(() => {
    const target = Number(targetValue) || 0;
    const start = valueRef.current;
    if (Math.abs(target - start) < 0.001) {
      if (start !== target) setValue(target);
      return undefined;
    }

    let startTime = null;
    let rafId;
    const easeOut = (t) => t * (2 - t);

    const animate = (timestamp) => {
      if (!startTime) startTime = timestamp;
      const elapsed = timestamp - startTime;
      const progress = Math.min(elapsed / duration, 1);
      const easedProgress = easeOut(progress);
      const current = start + (target - start) * easedProgress;
      setValue(current);
      if (progress < 1) {
        rafId = requestAnimationFrame(animate);
      }
    };

    rafId = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(rafId);
  }, [targetValue, duration]);

  return value;
}
