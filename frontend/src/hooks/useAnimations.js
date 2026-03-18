import { useState, useEffect, useRef } from 'react';

export function useCountUp(targetValue, duration = 1000, decimals = 0) {
  const [value, setValue] = useState(0);
  const prevTarget = useRef(0);

  useEffect(() => {
    const target = Number(targetValue) || 0;
    const start = prevTarget.current;
    prevTarget.current = target;

    if (target === start) return;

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

  return value.toLocaleString('en-GB', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}
