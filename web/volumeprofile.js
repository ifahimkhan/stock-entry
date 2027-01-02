// Volume profile beside a price chart: one horizontal bar per price row, growing left from the right edge, and a
// line at the POC (the row with the most volume). The numbers come from stock_entry/volume_profile.py.

import { formatPrice } from "./format.js";

const PROFILE_SHARE = 0.28;   // of the plot width, kept free right of the latest bar
const TAG_HEIGHT = 16;        // the POC price on the price axis; two tags closer than this are pushed apart
const TAG_WIDTH = 50;
const TAG_GAP = 4;            // px between a tag and the plot
const VOLUME = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

export const formatVolume = (volume) => VOLUME.format(volume);

/** Empty bar slots to keep after the latest bar so the profile takes PROFILE_SHARE of the plot; 0 without a profile. */
export const profileSlots = (profiles, bars) => (profiles && profiles.length ? Math.ceil((bars * PROFILE_SHARE) / (1 - PROFILE_SHARE)) : 0);

/**
 * Where everything goes, in chart pixels.
 * @param {Array<{ part: string, poc: number, rows: Array<{ low: number, high: number, volume: number }> }>} profiles
 * @param {{ y: (price: number) => number }} scales
 * @param {{ left: number, right: number }} area the room of the rows; the largest row of all the profiles fills it, so
 *        the two profiles of a split chart can be compared
 */
export function profileLayout(profiles, scales, area) {
  const top = Math.max(0, ...profiles.flatMap((profile) => profile.rows.map((row) => row.volume)));
  if (!top) return [];
  const lines = profiles.map((profile) => scales.y(profile.poc));
  return profiles.map((profile, index) => {
    const other = lines.find((_, at) => at !== index);
    const crowded = other === undefined ? 0 : Math.max(0, TAG_HEIGHT - Math.abs(lines[index] - other)) / 2;
    const below = lines[index] > other || (lines[index] === other && index > 0);
    return {
      part: profile.part,
      poc: { price: profile.poc, y: lines[index], tagY: lines[index] + (below ? crowded : -crowded) },
      rows: profile.rows.filter((row) => row.volume > 0).map((row) => {
        const width = (row.volume / top) * (area.right - area.left);
        const y = scales.y(row.high);
        return { ...row, x: area.right - width, y, width, height: scales.y(row.low) - y };
      }),
    };
  });
}

/** Draws the profiles in the empty slots right of the latest bar. `svg` makes an SVG element (chart.js). */
export function drawProfiles(root, svg, profiles, scales, bars, left) {
  if (!profiles || !profiles.length) return;
  const right = left + scales.plotWidth;
  const area = { left: left + (bars + 1) * scales.slot, right };
  for (const { part, poc, rows } of profileLayout(profiles, scales, area)) {
    for (const row of rows) {
      const bar = svg("rect", { x: row.x, y: row.y, width: row.width, height: row.height, class: `vp-row${part === "before" ? " is-before" : ""}` });
      const title = svg("title");
      title.textContent = `${formatPrice(row.low)} to ${formatPrice(row.high)}: volume ${formatVolume(row.volume)}`;
      bar.append(title);
      root.append(bar);
    }
    root.append(svg("line", { x1: left, x2: right, y1: poc.y, y2: poc.y, class: "vp-poc" }));
    const label = svg("text", { x: left - TAG_GAP - TAG_WIDTH / 2, y: poc.tagY + 4, "text-anchor": "middle", class: "vp-poc-label" });
    label.textContent = formatPrice(poc.price).replace(/\.00$/, "");
    root.append(svg("rect", { x: left - TAG_GAP - TAG_WIDTH, y: poc.tagY - TAG_HEIGHT / 2, width: TAG_WIDTH, height: TAG_HEIGHT, rx: 2, class: "vp-poc-tag" }), label);
  }
}

/** "The future, at 25,371.00, is 1.00 points above the POC (25,370.00)." The latest profile counts. */
export function pocReading(data) {
  const price = data.bars[data.bars.length - 1].Close;
  const { poc } = data.profiles[data.profiles.length - 1];
  const distance = price - poc;
  const place = distance === 0 ? "at" : `${formatPrice(Math.abs(distance))} points ${distance > 0 ? "above" : "below"}`;
  return `The future, at ${formatPrice(price)}, is ${place} the POC (${formatPrice(poc)}).`;
}
