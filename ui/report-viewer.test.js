import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { parseReport } from "./report-viewer.js";

function field(sections, heading, label) {
  return new Map(new Map(sections).get(heading)).get(label);
}

test("reads the verdict and evidence from the saved check report", () => {
  const markdown = readFileSync(new URL("../artifacts/t7-demo.md", import.meta.url), "utf8");
  const report = parseReport(markdown);
  assert.equal(field(report, "Check result", "Status"), "WARN");
  assert.equal(field(report, "Check result", "Specification tests"), "passed");
  assert.equal(field(report, "Revisions", "Checked revision"), "857fef0bb699b241b4902481b40c535eb97a3bd7");
  assert.equal(field(report, "Mutation results", "Killed"), "0");
  assert.equal(field(report, "Mutation results", "Survived"), "1");
  assert.equal(field(report, "Requirement coverage", "Coverage complete"), undefined);
});

test("preserves each reported verdict and leaves missing or unknown verdicts empty", () => {
  for (const status of ["PASS", "WARN", "FAIL", "NOT CHECKED", "INCOMPLETE"]) {
    const report = parseReport(`# SpecOracle check report\n**Status:** ${status}`);
    assert.equal(field(report, "Check result", "Status"), status);
    assert.equal(field(report, "Check result", "Target status"), undefined);
  }
  const malformed = parseReport("# SpecOracle check report\n**Status:** SUCCESS");
  assert.equal(field(malformed, "Check result", "Status"), undefined);
  assert.equal(parseReport("# Some other report\n**Status:** PASS"), null);
});

test("keeps scope behavior and inventory results distinct", () => {
  const report = parseReport([
    "# SpecOracle scope report",
    "**Behavior status:** `NOT CHECKED`",
    "**Inventory status:** `INCOMPLETE`",
    "**Inventory result:** `INCOMPLETE`",
    "## Revisions",
    "- Requested head: <code>topic</code>",
    "## Category counts",
    "- `documentation`: 2",
  ].join("\r\n"));
  assert.equal(field(report, "Scope status", "Behavior status"), "NOT CHECKED");
  assert.equal(field(report, "Scope status", "Inventory result"), "INCOMPLETE");
  assert.equal(field(report, "Revisions", "Requested head"), "topic");
  assert.equal(field(report, "Revisions", "Resolved head"), undefined);
  assert.equal(field(report, "Inventory", "Category counts"), "documentation 2");
});

test("ignores evidence-like lines in ticket and diagnostic blocks", () => {
  const report = parseReport([
    "# SpecOracle check report",
    "**Status:** INCOMPLETE",
    "**Ticket:**",
    "<pre>Ticket text",
    "## Completion",
    "Specification tests: **passed**",
    "</pre>",
    "## Completion",
    "Specification tests: **unknown**",
    "~~~text",
    "## Requirement coverage",
    "- Coverage complete: yes",
    "~~~",
    "## Requirement coverage",
    "- Coverage complete: no",
    "- Clauses: 0",
  ].join("\n"));
  assert.equal(field(report, "Check result", "Specification tests"), "unknown");
  assert.equal(field(report, "Requirement coverage", "Coverage complete"), "no");
  assert.equal(field(report, "Requirement coverage", "Clauses"), "0");
});
