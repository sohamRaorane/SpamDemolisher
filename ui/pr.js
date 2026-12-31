import { statuses } from "./report-viewer.js";

function text(line) {
  return line.replace(/^- /, "").replace(/`([^`]+)`/g, (_, value) => {
    try { return JSON.parse('"' + value + '"'); }
    catch { return value; }
  });
}

export function parsePr(markdown) {
  const lines = markdown.trim().split(/\r?\n/);
  if (lines.shift() !== "# SpecOracle PR check") return null;
  const verdicts = lines.filter(line => line.startsWith("**Verdict:** "));
  const status = verdicts[0]?.slice(13);
  if (verdicts.length !== 1 || !statuses.has(status)) return null;
  const labels = lines.filter(line => line.startsWith("**Status:** "));
  const value = labels[0]?.slice("**Status:** ".length);
  const completion = labels.length === 1 && ["COMPLETE", "INCOMPLETE", "NOT CHECKED"].includes(value) ? value : undefined;
  const groups = new Map();
  const rows = [];
  let section, replay, reason, next;
  for (const line of lines) {
    if (/^<\/?details>/.test(line) || !line || line === "None recorded." || /^\*[^*]+\*$/.test(line)) continue;
    if (line.startsWith("## ")) {
      section = line.slice(3);
      groups.set(section, []);
    } else if (line.startsWith("Reason: ")) reason = text(line.slice(8));
    else if (line.startsWith("**Next step:** ")) next = text(line.slice(15));
    else if (line.startsWith("Replay argv: `") && line.endsWith("`")) {
      try {
        const args = JSON.parse(line.slice(14, -1));
        if (Array.isArray(args) && args.every(arg => typeof arg === "string") &&
            args[0] === "specoracle" && args[1] === "pr") replay = args;
      } catch { /* Keep malformed data in the original file only. */ }
    } else if (section) {
      const match = line.match(/^- `([BHX])` attempt (\d+): (.+)$/);
      if (match && section === "B/H/X totals") {
        const counts = Object.fromEntries(match[3].split(", ").map(pair => pair.split("=")));
        rows.push({ ...counts, side: match[1], attempt: match[2] });
      } else if (line.startsWith("  - ") && ["Regressions", "New test failures", "Base expectation changed (X only)"].includes(section) && groups.get(section).length) {
        const items = groups.get(section);
        items[items.length - 1] += "\n" + text(line.trim());
      } else if (section !== "B/H/X totals" || line.startsWith("  - ")) {
        groups.get(section).push(text(line.trim()));
      }
    }
  }
  return {status, completion, reason, next, rows, replay, groups};
}
