export const statuses = new Set(["PASS", "WARN", "FAIL", "NOT CHECKED", "INCOMPLETE"]);
const entities = {
  "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"',
  "&#x27;": "'", "&#124;": "|", "&#96;": "`",
};

function fieldText(value) {
  return value.trim()
    .replace(/`([^`]+)`/g, "$1")
    .replace(/<code>(.*?)<\/code>/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/&(?:amp|lt|gt|quot|#x27|#124|#96);/g, (entity) => entities[entity]);
}

export function parseReport(markdown) {
  const lines = markdown.trimStart().split(/\r\n?|\n/);
  const title = lines.shift()?.trimEnd();
  const isScope = title === "# SpecOracle scope report";
  if (!isScope && title !== "# SpecOracle check report") return null;

  const sections = new Map();
  let section = "";
  let inTicket = false;
  let ticketBlockPending = false;
  let ticketBlankSeen = false;
  let inPre = false;
  let fence = "";

  for (const line of lines) {
    const marker = line.match(/^ {0,3}(`{3,}|~{3,})/);
    if (inPre) {
      if (line.includes("</pre>")) inPre = false;
      continue;
    }
    // Legacy reports without a bounded ticket block are ambiguous: ticket text
    // can contain headings, markup and evidence-shaped lines. Only accept the
    // exact blank-line/<pre> wrapper emitted by the current report writer.
    if (inTicket) {
      if (ticketBlockPending && !ticketBlankSeen && line === "") {
        ticketBlankSeen = true;
        continue;
      }
      if (ticketBlockPending && ticketBlankSeen && line.startsWith("<pre>")) {
        inTicket = false;
        ticketBlockPending = false;
        inPre = !line.includes("</pre>");
      }
      ticketBlockPending = false;
      continue;
    }
    if (fence) {
      if (marker && marker[1].startsWith(fence) && line.trim() === marker[1]) fence = "";
      continue;
    }
    if (marker) {
      fence = marker[1];
      continue;
    }
    if (!isScope && !section && line.startsWith("**Ticket:**")) {
      inTicket = true;
      ticketBlockPending = line === "**Ticket:**";
      ticketBlankSeen = false;
      continue;
    }
    if (line.startsWith("<pre>")) {
      inPre = !line.includes("</pre>");
      continue;
    }
    if (/^#{2,6} /.test(line)) {
      section = line.slice(line.indexOf(" ") + 1).trim();
      inTicket = false;
      continue;
    }
    const field = line.match(/^(?:- )?(?:\*\*([^:]+):\*\*|([^:]+):)\s*(.+)$/);
    if (!field) continue;
    const label = fieldText(field[1] ?? field[2]);
    if (!sections.has(section)) sections.set(section, new Map());
    const fields = sections.get(section);
    if (!fields.has(label)) fields.set(label, fieldText(field[3]));
  }

  const get = (sectionName, label) => sections.get(sectionName)?.get(label);
  const status = (label) => {
    const value = get("", label);
    return statuses.has(value) ? value : undefined;
  };
  const fields = (sectionName, labels) => labels.map((label) => [label, get(sectionName, label)]);

  if (isScope) {
    const counts = (sectionName) => [...(sections.get(sectionName) ?? [])]
      .filter(([, count]) => /^\d+$/.test(count))
      .map(([label, count]) => `${label} ${count}`).join(", ");
    return [
      ["Scope status", [
        ["Behavior status", status("Behavior status")],
        ["Inventory result", status("Inventory result")],
        ["Inventory status", get("", "Inventory status") === "COMPLETE" ? "COMPLETE" : status("Inventory status")],
      ]],
      ["Revisions", fields("Revisions", ["Requested base", "Requested head", "Resolved base",
        "Resolved head", "Merge base"])],
      ["Inventory", [
        ...fields("Revisions", ["Changed endpoints", "Inventory note"]),
        ["Category counts", counts("Category counts")],
        ["Disposition counts", counts("Disposition counts")],
      ]],
    ];
  }

  return [
    ["Check result", [
      ["Status", status("Status")],
      ["Target status", status("Target status")],
      ...fields("Completion", ["Checks complete", "Specification tests"]),
    ]],
    ["Revisions", [
      ...fields("", ["Checked revision", "Requested base", "Requested head", "PR base", "PR head", "PR merge base"]),
      ...fields("Provenance", ["Base revision"]),
    ]],
    ["Mutation results", fields("Mutation results", ["Baseline", "Score", "Killed", "Survived", "Errors", "Timeouts", "Unrun"])],
    ["Requirement coverage", fields("Requirement coverage", ["Coverage complete", "Clauses", "Clause states",
      "Executed target", "Executed targets", "Unmatched changed callables"])],
    ["PR-wide inventory", fields("PR-wide inventory", ["Inventory complete", "Changed endpoints",
      "Category counts", "Disposition counts", "Evidence counts", "Path coverage counts",
      "PR result reason", "Inventory failure"])],
  ];
}
