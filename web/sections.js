/** Sidebar sections: which lists sit together. A list is named by its chip text, the name the sidebar shows.
 *  To move a list, move its name; to rename a section, change `name`. A list named nowhere goes under "Other". */

export const OTHER_SECTION = "Other";

export const SECTIONS = Object.freeze([
  { name: "Swing entries", chips: ["TBC Zone Entry (3LL & 4LL)", "TBC Zone Entry Sequence", "TBC Zone Entry 5+LL (1D)", "LH breakout", "Liquidity Sweep (2h)"] },
  { name: "Ranges and channels", chips: ["TBC Strict (1D)", "Parallel Channel (1D)", "High Liquidity (1D)"] },
  { name: "Momentum and zones", chips: ["Future Line (1D)", "Pullback in Uptrend (1D)", "Positive Gap-Up", "Near PV / SPV Zone", "EMA Ribbon Crossover"] },
  { name: "Model and all stocks", chips: ["ML Prediction", "All"] },
]);

/**
 * @param {ReadonlyArray<{ chip: string }>} views lists to show, in their own order
 * @returns {Array<{ name: string, views: Array<{ chip: string }> }>} sections that have a list, in the order of SECTIONS
 */
export function groupBySection(views) {
  const sectionOf = new Map(SECTIONS.flatMap((section) => section.chips.map((chip) => [chip, section.name])));
  const nameOf = (view) => sectionOf.get(view.chip) || OTHER_SECTION;
  return [...SECTIONS.map((section) => section.name), OTHER_SECTION]
    .map((name) => ({ name, views: views.filter((view) => nameOf(view) === name) }))
    .filter((group) => group.views.length > 0);
}
