import React, { useMemo } from 'react';

/**
 * Sparkline — tiny SVG chart for a single series. Fits any container via
 * preserveAspectRatio='none'. The caller provides the raw data array;
 * this component handles scaling, path generation, and the soft fill
 * underneath the line.
 *
 * Kept dependency-free (no recharts / d3) so it renders instantly in the
 * dashboard hero without a chart-library bundle cost.
 */
const Sparkline = ({
  data = [],
  width = 320,
  height = 72,
  stroke = 'url(#sparkGrad)',
  fill = 'url(#sparkFill)',
  strokeWidth = 2,
  'aria-label': ariaLabel = 'Balance trend',
}) => {
  const { linePath, areaPath, dot } = useMemo(() => {
    if (!data.length) return { linePath: '', areaPath: '', dot: null };

    const min = Math.min(...data);
    const max = Math.max(...data);
    // A constant range prevents divide-by-zero when all points equal.
    const range = max - min || 1;
    const stepX = width / Math.max(data.length - 1, 1);

    const points = data.map((v, i) => {
      const x = i * stepX;
      // Invert Y so larger values sit higher on screen. Pad 8% top/bottom
      // so the stroke never clips against the SVG edge.
      const y = height - ((v - min) / range) * (height * 0.84) - height * 0.08;
      return [x, y];
    });

    const line = points
      .map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(2)},${y.toFixed(2)}`)
      .join(' ');
    const area = `${line} L${width.toFixed(2)},${height} L0,${height} Z`;
    const [lx, ly] = points[points.length - 1];

    return { linePath: line, areaPath: area, dot: { x: lx, y: ly } };
  }, [data, width, height]);

  return (
    <svg
      className="sparkline"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      role="img"
      aria-label={ariaLabel}
    >
      <defs>
        <linearGradient id="sparkGrad" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor="#00d4ff" />
          <stop offset="50%" stopColor="#7c3aed" />
          <stop offset="100%" stopColor="#ec4899" />
        </linearGradient>
        <linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="rgba(0, 212, 255, 0.35)" />
          <stop offset="100%" stopColor="rgba(0, 212, 255, 0)" />
        </linearGradient>
      </defs>
      {areaPath && <path d={areaPath} fill={fill} />}
      {linePath && (
        <path
          d={linePath}
          fill="none"
          stroke={stroke}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
          vectorEffect="non-scaling-stroke"
        />
      )}
      {dot && (
        <>
          <circle cx={dot.x} cy={dot.y} r="5" fill="rgba(236, 72, 153, 0.25)" />
          <circle cx={dot.x} cy={dot.y} r="2.5" fill="#ec4899" />
        </>
      )}
    </svg>
  );
};

export default Sparkline;
