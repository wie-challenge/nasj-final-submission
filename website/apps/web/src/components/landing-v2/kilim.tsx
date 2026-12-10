import { buildKilimRuns, KILIM_COLORS, KILIM_COLS, KILIM_ROWS } from './kilim-pattern';

const CELL = 10;
const runs = buildKilimRuns();

/**
 * Server-rendered mergoum. `data-kilim-weave` wraps the woven rows so the hero can reveal them
 * from the bottom up, like cloth growing on a loom. The fine horizontal lines and the slight
 * per-row warp shadow make it read as textile rather than pixels.
 */
export function Kilim({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox={`0 0 ${KILIM_COLS * CELL} ${KILIM_ROWS * CELL}`}
      preserveAspectRatio="xMidYMid slice"
      role="img"
      aria-label="A Tunisian mergoum: a flat-woven kilim with a diamond medallion and zigzag bands"
      data-kilim
    >
      <defs>
        <pattern id="kilim-weft" width="4" height="3" patternUnits="userSpaceOnUse">
          <rect width="4" height="1" fill="#000" opacity="0.14" />
        </pattern>
        <pattern id="kilim-warp" width={CELL} height="6" patternUnits="userSpaceOnUse">
          <rect width="1" height="6" fill="#fff" opacity="0.05" />
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill={KILIM_COLORS.ground} />
      <g data-kilim-weave>
        {runs.map((run) => (
          <rect
            key={`${run.row}-${run.col}`}
            x={run.col * CELL}
            y={run.row * CELL}
            width={run.span * CELL}
            height={CELL}
            fill={KILIM_COLORS[run.color]}
          />
        ))}
      </g>
      <rect width="100%" height="100%" fill="url(#kilim-weft)" />
      <rect width="100%" height="100%" fill="url(#kilim-warp)" />
    </svg>
  );
}
