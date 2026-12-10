// A Tunisian mergoum (flat-woven kilim) drawn on a weaving grid. Each cell is one woven "pick",
// so motifs come out stepped like the real thing. Pure and deterministic, so it renders on the
// server, needs no JavaScript and can be unit tested.

export const KILIM_COLS = 36;
export const KILIM_ROWS = 48;

export const KILIM_COLORS = {
  ground: '#1a3a2c', // forest-deep
  green: '#2f6a51',
  red: '#a4533a', // terracotta
  clay: '#c66b4e',
  gold: '#d6b77a',
  cream: '#f5f0e6',
} as const;

export type KilimColor = keyof typeof KILIM_COLORS;

/** Colour of one cell. The design is mirrored top/bottom and left/right, as kilims usually are. */
export function kilimCell(row: number, col: number): KilimColor {
  // Mirror vertically around the centre so the bands repeat above and below the medallion.
  const r = row < KILIM_ROWS / 2 ? row : KILIM_ROWS - 1 - row;
  const c = col;
  const cx = (KILIM_COLS - 1) / 2;
  // Bands are mirrored left/right too, so the cloth is balanced around its centre line.
  const m = Math.min(c, KILIM_COLS - 1 - c);

  // Outer bands, from the edge of the cloth inwards.
  if (r === 0) return 'ground';
  if (r === 1 || r === 2) return 'gold';
  if (r >= 4 && r <= 8) {
    // Zigzag (chevron) band: a stepped triangle wave.
    const period = 6;
    const phase = m % period;
    const peak = phase <= 3 ? phase : period - phase;
    const level = 8 - r;
    if (level === peak || level === peak + 1) return 'red';
    return 'ground';
  }
  if (r === 10 || r === 11) return m % 4 === 1 ? 'red' : 'cream';
  if (r === 12) return 'ground';

  // Central field: a large stepped diamond medallion with hooked ("crochet") corners.
  const cy = (KILIM_ROWS - 1) / 2;
  const dx = Math.abs(c - cx);
  const dy = Math.abs(row - cy);
  const d = dx + dy;
  if (d <= 1.5) return 'gold';
  if (d <= 3.5) return 'ground';
  if (d <= 5.5) return 'cream';
  if (d <= 7.5) return 'red';
  if (d <= 8.5) return 'gold';
  if (d <= 10.5) return 'red';
  // A small diamond chain continues the medallion's axis towards the selvedges.
  const chain = Math.abs(dx - 13) + dy;
  if (chain <= 0.5) return 'red';
  if (chain <= 1.5) return 'gold';

  // Half-diamonds cut by the selvedge on both sides.
  const edge = Math.min(c, KILIM_COLS - 1 - c);
  const ed = edge + dy;
  if (ed <= 2.5) return 'clay';
  if (ed <= 4.5) return 'green';

  // Small "eye" diamonds scattered in the field corners.
  const ex = Math.abs(dx - 11);
  const ey = Math.abs(dy - 7.5);
  if (ex + ey <= 0.5) return 'gold';
  if (ex + ey <= 1.5) return 'clay';

  return 'ground';
}

export interface KilimRun {
  row: number;
  col: number;
  span: number;
  color: KilimColor;
}

/** Collapses each row into runs of one colour: far fewer SVG nodes than one per cell. */
export function buildKilimRuns(): KilimRun[] {
  const runs: KilimRun[] = [];
  for (let row = 0; row < KILIM_ROWS; row += 1) {
    let start = 0;
    let color = kilimCell(row, 0);
    for (let col = 1; col <= KILIM_COLS; col += 1) {
      const next = col < KILIM_COLS ? kilimCell(row, col) : null;
      if (next !== color) {
        if (color !== 'ground') runs.push({ row, col: start, span: col - start, color });
        start = col;
        if (next) color = next;
      }
    }
  }
  return runs;
}
