import React from 'react';
import { useCountUp, useCountUpNumber } from '../hooks/useAnimations';

/**
 * AnimatedNumber — wraps any numeric value in a tweened count-up.
 *
 * Drop-in replacement for {value} or {fmt(value)} where the value
 * changes over time and you want a satisfying tick rather than a
 * jarring jump. Uses the rAF-based useCountUp hook so adds no new
 * animation infrastructure.
 *
 * Props
 *   value        the target number to animate to
 *   format       optional formatter (default: localized number string)
 *   duration     ms to animate over (default 900)
 *   decimals     decimal places to render during the in-flight tween
 *
 * When ``format`` is provided we feed it the **raw tweened Number**
 * — not a localized string — so formatters like formatGBP that
 * regex-parse their input don't choke on thousands separators.
 * When ``format`` is omitted we use the localized variant so the
 * default render still has nice "1,234" grouping.
 */
const AnimatedNumber = ({
  value,
  format,
  duration = 900,
  decimals = 0,
  className,
  style,
}) => {
  // Two hooks here so the choice between "raw number for piping into
  // a formatter" vs "ready-to-render localized string" is made at the
  // call site of AnimatedNumber rather than inside the hook layer.
  // React rule: hook calls must be unconditional, so we always run
  // both — the unused one is harmless.
  const localized = useCountUp(Number(value) || 0, duration, decimals);
  const raw = useCountUpNumber(Number(value) || 0, duration);
  const out = format ? format(raw) : localized;
  return <span className={className} style={style}>{out}</span>;
};

export default AnimatedNumber;
