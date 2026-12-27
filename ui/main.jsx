import { useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { parseReport, statuses } from "./report-viewer.js";

const initialView = { message: "Choose a Markdown or text file from your device." };
const statusFields = new Set(["Status", "Target status", "Behavior status", "Inventory result", "Inventory status"]);
const revisionFields = new Set([
  "Checked revision", "Base revision", "Requested base", "Requested head",
  "PR base", "PR head", "PR merge base", "Resolved base", "Resolved head", "Merge base",
]);

function FieldValue({ label, value }) {
  if (!value) return <span className="missing">Not reported</span>;
  if (statusFields.has(label) && (statuses.has(value) || value === "COMPLETE")) {
    const tone = value.toLowerCase().replaceAll(" ", "-");
    return <span className={`status status--${tone}`}>{value}</span>;
  }
  return revisionFields.has(label) ? <code>{value}</code> : value;
}

function EvidenceCard({ heading, fields }) {
  return (
    <section className="card">
      <h2>{heading}</h2>
      <dl>
        {fields.map(([label, value]) => (
          <div className="field" key={label}>
            <dt>{label}</dt>
            <dd><FieldValue label={label} value={value} /></dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function App() {
  const [view, setView] = useState(initialView);
  const selection = useRef(0);

  async function openReport(event) {
    const input = event.currentTarget;
    const file = input.files[0];
    if (!file) return;
    input.value = "";
    const id = ++selection.current;
    setView({ message: `Reading ${file.name}…` });

    let markdown;
    try {
      markdown = await file.text();
    } catch {
      if (id === selection.current) {
        setView({ message: `Could not read ${file.name}.`, error: true });
      }
      return;
    }
    if (id !== selection.current) return;
    if (!markdown.trim()) {
      setView({ message: `${file.name} is empty.`, error: true });
      return;
    }

    const sections = parseReport(markdown);
    setView({
      id,
      markdown,
      sections,
      error: !sections,
      message: sections
        ? `Loaded ${file.name}.`
        : `${file.name} is unrecognized. Open Original Markdown below to read its text.`,
    });
  }

  return (
    <main className="workspace">
      <header className="masthead">
        <p className="brand">SpecOracle</p>
        <h1>Report viewer</h1>
        <p>Inspect the status and evidence in a saved check or scope report.</p>
      </header>

      <div className="file-panel">
        <label htmlFor="report-file">Report file</label>
        <input id="report-file" type="file" accept=".md,.markdown,.txt,text/markdown,text/plain"
          aria-describedby="load-status" onChange={openReport} />
        <p id="load-status" className={view.error ? "error" : undefined} role="status">{view.message}</p>
      </div>

      {view.sections && (
        <div className="evidence">
          {view.sections.map(([heading, fields]) => (
            <EvidenceCard key={heading} heading={heading} fields={fields} />
          ))}
        </div>
      )}

      {view.markdown && (
        <details className="original" key={view.id}>
          <summary>Original Markdown</summary>
          <pre tabIndex={0} aria-label="Original Markdown text">{view.markdown}</pre>
        </details>
      )}
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
