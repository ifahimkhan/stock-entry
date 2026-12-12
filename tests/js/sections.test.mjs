// Run with: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import { OTHER_SECTION, SECTIONS, groupBySection } from "../../web/sections.js";
import { LIST_VIEWS } from "../../web/views.js";

const view = (chip, id = chip) => ({ id, chip });

test("lists are grouped under their section, in the order of SECTIONS", () => {
  const [first, second] = SECTIONS;
  const views = [view(second.chips[0]), view(first.chips[1]), view(first.chips[0])];
  const groups = groupBySection(views);
  assert.deepEqual(groups.map((group) => group.name), [first.name, second.name]);
  // inside a section the lists keep the order they were given in
  assert.deepEqual(groups[0].views.map((item) => item.chip), [first.chips[1], first.chips[0]]);
});

test("a section without lists is left out", () => {
  const groups = groupBySection([view(SECTIONS[1].chips[0])]);
  assert.deepEqual(groups.map((group) => group.name), [SECTIONS[1].name]);
});

test("a list no section names goes last, under Other", () => {
  const groups = groupBySection([view("Brand new list"), view(SECTIONS[0].chips[0])]);
  assert.deepEqual(groups.map((group) => group.name), [SECTIONS[0].name, OTHER_SECTION]);
  assert.deepEqual(groups[1].views.map((item) => item.chip), ["Brand new list"]);
});

test("the input is not changed", () => {
  const views = Object.freeze([Object.freeze(view(SECTIONS[0].chips[0]))]);
  assert.doesNotThrow(() => groupBySection(views));
});

test("every list of the page has a section, and no list is named twice", () => {
  const named = SECTIONS.flatMap((section) => section.chips);
  assert.equal(new Set(named).size, named.length);
  const missing = [...new Set(LIST_VIEWS.map((item) => item.chip))].filter((chip) => !named.includes(chip));
  assert.deepEqual(missing, []);
});
