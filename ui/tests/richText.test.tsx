import { expect, test } from "vitest";

import { highlight, type Line } from "@/lib/richText";

const kinds = (line: Line) => line.filter((p) => p.kind !== "text").map((p) => [p.kind, p.text.trim()]);

const SCENARIO = `@SC-93 @REQ-80
Scenario: A reject at the retry limit escalates the ticket
  Given project "Shop" is in Manual
  When the user rejects "TKT-1"
  # a comment`;

test("a scenario colors its tags, keyword and title, step words and quoted values apart", () => {
  const [tags, title, given, when, comment] = highlight(SCENARIO);
  expect(kinds(tags!)).toEqual([
    ["tag", "@SC-93"],
    ["tag", "@REQ-80"],
  ]);
  expect(kinds(title!)).toEqual([
    ["keyword", "Scenario:"],
    ["title", "A reject at the retry limit escalates the ticket"],
  ]);
  expect(kinds(given!)).toEqual([
    ["step", "Given"],
    ["quoted", '"Shop"'],
  ]);
  expect(kinds(when!)).toEqual([
    ["step", "When"],
    ["quoted", '"TKT-1"'],
  ]);
  expect(kinds(comment!)).toEqual([["comment", "# a comment"]]);
});

const PLAN = `---
ticket: TKT-201
---
# TKT-201 plan
- read \`src/cart.py\` for **total**
1. STEP-8 runs FT-201.1`;

test("markdown colors front-matter keys, headings, list markers, ids, code and bold; text is unchanged otherwise", () => {
  const [open, key, , heading, bullet, numbered] = highlight(PLAN);
  expect(kinds(open!)).toEqual([["comment", "---"]]);
  expect(kinds(key!)).toEqual([
    ["key", "ticket:"],
    ["id", "TKT-201"],
  ]);
  expect(kinds(heading!)).toEqual([
    ["heading", "#"],
    ["id", "TKT-201"],
    ["heading", "plan"],
  ]);
  expect(kinds(bullet!)).toEqual([
    ["marker", "-"],
    ["code", "src/cart.py"],
    ["strong", "total"],
  ]);
  expect(kinds(numbered!)).toEqual([
    ["marker", "1."],
    ["id", "STEP-8"],
    ["id", "FT-201.1"],
  ]);
});
