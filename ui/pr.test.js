import { test } from "node:test";
import assert from "node:assert/strict";
import { parsePr } from "./pr.js";

const report = [
  "# SpecOracle PR check", "", "**Verdict:** FAIL", "", "Reason: `Regression`",
  "## Inputs", "- Head: `abc123`", "## B/H/X totals",
  "- `B` attempt 0: executed=3, passed=3, failed=0, error=0, skipped=0",
  "## Regressions", "- `tests/a.py::test_\\u003cage\\u003e`",
  "Replay argv: `[\"specoracle\", \"pr\", \"--repo\", \"a b\"]`",
  "## Not checked", "- `Skipped tests`", "## Limitations", "Selected tests only.",
].join("\r\n");

test("PR verdict, test IDs, attempts and replay survive CRLF and escaping", () => {
  const data = parsePr(report);
  assert.equal(data.status, "FAIL");
  assert.equal(data.rows[0].passed, "3");
  assert.equal(data.groups.get("Regressions")[0], "tests/a.py::test_<age>");
  assert.equal(data.replay[3], "a b");
});

test("never infer a verdict from arbitrary text or duplicate verdict lines", () => {
  assert.equal(parsePr(report.replace("FAIL", "unknown")), null);
  assert.equal(parsePr(report + "\n**Verdict:** PASS"), null);
  assert.equal(parsePr("text\n" + report), null);
});

test("completion and original assertion stay distinct from the verdict", () => {
  const source = report.replace("**Verdict:** FAIL", "**Status:** COMPLETE\n**Verdict:** WARN")
    .replace("## Regressions", "<details><summary>Runs</summary>\n## Base expectation changed (X only)")
    .replace("Replay argv:", "  - `assert 17 == 18`\n</details>\nReplay argv:");
  const data = parsePr(source);
  assert.equal(data.completion, "COMPLETE");
  assert.equal(data.status, "WARN");
  assert.deepEqual(data.groups.get("Base expectation changed (X only)"), ["tests/a.py::test_<age>\nassert 17 == 18"]);
  assert.equal(parsePr(report).completion, undefined);
  assert.equal(parsePr(source + "\n**Status:** INCOMPLETE").completion, undefined);
});
