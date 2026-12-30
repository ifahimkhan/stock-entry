import assert from "node:assert/strict";
import { test } from "node:test";
import { ASCENDING_VIEW, CHANNEL_ALL, HIDDEN_DETAIL_TABS, SMALL_CAP_MIN_PB, channelView, smallCapPbOk } from "../../web/channelviews.js";

const row = (over) => ({ ticker: "A.NS", channel: true, channel_type: "Horizontal", channel_zone: "Middle", cap_category: "Small", pb_ratio: 5, ...over });

test("a small cap needs a P/B of 4 or more", () => {
  assert.equal(SMALL_CAP_MIN_PB, 4);
  assert.equal(smallCapPbOk(row({ pb_ratio: 4 })), true);
  assert.equal(smallCapPbOk(row({ pb_ratio: 3.99 })), false);
  assert.equal(smallCapPbOk(row({ pb_ratio: null })), false);          // no P/B: not shown either
});

test("mid and large caps are not held to that P/B", () => {
  assert.equal(smallCapPbOk(row({ cap_category: "Mid", pb_ratio: 2.5 })), true);
  assert.equal(smallCapPbOk(row({ cap_category: "Large", pb_ratio: null })), true);
  assert.equal(smallCapPbOk(row({ cap_category: null, pb_ratio: 1 })), true);
});

test("every tab of the Parallel Channel section leaves out the small caps under 4", () => {
  const low = row({ pb_ratio: 3 });
  const horizontal = channelView("Horizontal");
  assert.equal(horizontal.filter(row({})), true);
  assert.equal(horizontal.filter(low), false);
  assert.equal(channelView("Descending").filter(row({ channel_type: "Descending", pb_ratio: 3 })), false);
  const rising = { ticker: "B.NS", ch2_channel: true, ch2_zone: "Middle", cap_category: "Small", pb_ratio: 3 };
  assert.equal(ASCENDING_VIEW.filter(rising), false);
  assert.equal(ASCENDING_VIEW.filter({ ...rising, pb_ratio: 6 }), true);
  const all = CHANNEL_ALL.rowsOf([row({}), low, rising, { ...rising, ticker: "C.NS", pb_ratio: 6 }]);
  assert.deepEqual(all.map((item) => item.ticker), ["A.NS", "C.NS"]);
  assert.equal(CHANNEL_ALL.filter(low), false);
});

test("a stock opened from a daily list has no Swings 2h tab", () => {
  for (const id of ["before", "before1d", "beforeall", "fired", "hhhl", "hhhl1d", "hhhlall", "dch", "dchentry", "dchall", "dchzone", "falltight", "falltightentry", "futureline", "futureentry", "mrizone", "mrizonespv", "mrizonepv", "mrizonewk", "mrizonewkspv", "mrizonewkpv", "mrizonedw", "mrizonedwspv", "mrizonedwpv"]) assert.deepEqual(HIDDEN_DETAIL_TABS[id], ["swings2h"]);
  assert.equal(HIDDEN_DETAIL_TABS.pullback, undefined);   // other lists keep it
});
