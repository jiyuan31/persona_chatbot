/**
 * The photo album's tiles: each photo at its own shape, in columns, like an
 * album page rather than a grid of squares. Each tile goes into whichever
 * column is shortest so far, so the first photos run across the top and the
 * order still reads left to right, newest first (and the page keeps them in
 * that order for the keyboard and screen readers).
 */

/** Space between tiles, across and down (px); the same as the CSS gap. */
export const TILE_GAP = 14;

/** Shown no taller than 1.5 × its width, nor wider than 2 × its height. */
const TALLEST = 2 / 3;
const WIDEST = 2;

/**
 * The shape (width / height) a photo's tile shows it at. A very tall photo
 * would take a whole column and a panorama would be a thin strip, so those
 * are cut to these limits; the whole photo shows when it is opened. Without
 * a known size, square.
 */
export function tileRatio(width: number | null, height: number | null): number {
  if (!width || !height || width <= 0 || height <= 0) return 1;
  return Math.min(WIDEST, Math.max(TALLEST, width / height));
}

/**
 * How many columns fit in `width` px: tiles at least 11em wide (as the
 * album's grid was); on a narrow screen two at 7em rather than one long
 * strip; one only when two would make the photos too small to see. In the
 * album's em (20px at the usual text size), so larger text gives fewer,
 * larger tiles.
 */
export function albumColumns(width: number, em = 20): number {
  const fit = (min: number) => Math.floor((width + TILE_GAP) / (min * em + TILE_GAP));
  return Math.max(1, fit(11), Math.min(2, fit(7)));
}

export interface TilePlace {
  column: number;
  top: number;
}

/**
 * Where each tile goes, in order: the shortest column so far (the leftmost
 * when two are even), below what is already there.
 */
export function placeTiles(
  heights: number[],
  columns: number,
): { places: TilePlace[]; height: number } {
  const bottoms = Array<number>(Math.max(1, columns)).fill(0);
  const places = heights.map((h) => {
    let column = 0;
    for (let c = 1; c < bottoms.length; c++) {
      if (bottoms[c] < bottoms[column] - 0.5) column = c;
    }
    const top = bottoms[column];
    bottoms[column] = top + h + TILE_GAP;
    return { column, top };
  });
  const height = Math.max(0, ...bottoms.map((b) => (b > 0 ? b - TILE_GAP : 0)));
  return { places, height };
}
