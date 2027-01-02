// Daily in Weekly: the stocks whose daily SPV / PV zone sits in an active weekly SPV or PV zone. The same rules as
// stock_entry/nested_zones.py, which replays this list for its win rate. Both read the zone fields of the scan
// (stock_entry/mri_zones.py): one daily and one weekly zone of each kind, the active one nearest to the price.

import { isNumber } from "./format.js";

export const NEAR_PCT = 1.8;      // same number as NEAR_PCT in stock_entry/mri_zones.py
export const MIN_OVERLAP = 0.8;   // same number as MIN_OVERLAP in stock_entry/nested_zones.py
const ROUNDING = 1e-9;            // so that exactly MIN_OVERLAP is not lost to floating point
const PERCENT = 100;
const PREFIX = { SPV: "spv_near_", PV: "pv_near_" };
const WEEKLY = "wk_";
// the fields of a daily zone in a scan row, each behind the prefix of its kind
const ZONE_KEYS = ["date", "sessions", "high", "low", "position", "distance_pct", "move", "noticed", "fake", "flag_count", "flags"];

/** The part (0 to 1) of the daily zone [low, high] that lies inside the weekly zone [floor, top]. */
export function overlapShare(low, high, floor, top) {
  if (high <= low) return floor <= low && low <= top ? 1 : 0;    // a candle without a range: in it or not
  return Math.max(0, Math.min(high, top) - Math.max(low, floor)) / (high - low);
}

/** The active weekly zone the daily zone of `kind` sits in, or null. Not near the daily zone: only a weekly zone
 *  the price is near to counts. When both weekly zones count, the narrower one is given. */
function weeklyZoneAround(row, kind) {
  const [low, high, distance] = ["low", "high", "distance_pct"].map((key) => row[`${PREFIX[kind]}${key}`]);
  if (![low, high, distance].every(isNumber)) return null;
  const around = Object.entries(PREFIX)
    .map(([weeklyKind, prefix]) => {
      const field = (key) => row[`${WEEKLY}${prefix}${key}`];
      return { kind: weeklyKind, low: field("low"), high: field("high"), distance: field("distance_pct"), date: field("date"), noticed: field("noticed") };
    })
    .filter((zone) => [zone.low, zone.high, zone.distance].every(isNumber) && Math.min(distance, zone.distance) <= NEAR_PCT)
    .map((zone) => ({ ...zone, overlap: overlapShare(low, high, zone.low, zone.high) }))
    .filter((zone) => zone.overlap + ROUNDING >= MIN_OVERLAP)
    .sort((a, b) => (a.high - a.low) - (b.high - b.low));
  return around[0] || null;
}

/**
 * The daily zone of `kinds` the list shows: of the ones that sit in a weekly zone, the nearest to the price (PV
 * when both are as near).
 * @param {object} row  a row of the scan
 * @param {("SPV"|"PV")[]} kinds
 * @returns {{kind: string, distance: number, around: object}|null} null when the stock is not listed
 */
export function nestedZone(row, kinds) {
  const found = kinds
    .map((kind) => ({ kind, distance: row[`${PREFIX[kind]}distance_pct`], around: weeklyZoneAround(row, kind) }))
    .filter((zone) => zone.around)
    .sort((a, b) => a.distance - b.distance || a.kind.localeCompare(b.kind));
  return found[0] || null;
}

/**
 * `row` as the list shows it, or null when it is not listed: the daily zone in the fields behind `prefix` ("zone_"
 * for all zones), its weekly zone in the wkin_ fields. Notice On of a stock that is near its weekly zone only is the
 * day it got near that one: the daily zone has no such day.
 */
export function nestedRow(row, kinds, prefix) {
  const zone = nestedZone(row, kinds);
  if (!zone) return null;
  const { around } = zone;
  const shown = Object.fromEntries(ZONE_KEYS.map((key) => [`${prefix}${key}`, row[`${PREFIX[zone.kind]}${key}`]]));
  const near = (kind) => isNumber(row[`${PREFIX[kind]}distance_pct`]) && row[`${PREFIX[kind]}distance_pct`] <= NEAR_PCT;
  return {
    ...row, ...shown, zone_kind: zone.kind, zone_both: near("SPV") && near("PV"),
    ...(zone.distance <= NEAR_PCT ? {} : { [`${prefix}noticed`]: around.noticed }),
    wkin_kind: around.kind, wkin_date: around.date, wkin_high: around.high, wkin_low: around.low,
    wkin_distance: around.distance, wkin_overlap: Math.round(around.overlap * PERCENT),
  };
}
