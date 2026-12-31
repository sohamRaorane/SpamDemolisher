import { useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { parseReport } from "./report-viewer.js";
import { parsePr } from "./pr.js";

const titles = {
  PASS: "No regression found in the tests that ran",
  FAIL: "A failure repeated on this change",
  WARN: "Review the differences before merging",
  INCOMPLETE: "The check could not finish",
  "NOT CHECKED": "This change was not evaluated",
};
const sides = { B: "Original code", H: "Proposed code", X: "Original tests on proposed code" };

function Evidence({ title, items, expanded }) {
  if (!items?.length) return null;
  return <details open={expanded}>
    <summary>{title} <small>{items.length}</small></summary>
    {items.slice(0, 500).map((item, i) => <div className="item" key={i}>{item}</div>)}
    {items.length > 500 && <p>Showing 500 entries. Open the original for the full list.</p>}
  </details>;
}

function Replay({ args }) {
  const [message, setMessage] = useState("");
  const [shell, setShell] = useState("PowerShell");
  const quote = arg => "'" + arg.replaceAll("'", shell === "PowerShell" ? "''" : "'\\''") + "'";
  const command = "specoracle pr " + args.slice(2).map(quote).join(" ");
  const safe = !/[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\u2018-\u201f]/.test(command);
  async function copy() {
    try { await navigator.clipboard.writeText(command); setMessage("Copied"); }
    catch { setMessage("Select the command and copy it manually."); }
  }
  return <section className="replay">
    <h2>Reproduce this check</h2>
    <p>Review the paths and trust flag before running a command from a report.</p>
    {safe ? <>
      <select aria-label="Shell" value={shell} onChange={e => { setShell(e.target.value); setMessage(""); }}>
        <option>PowerShell</option><option>Bash</option>
      </select>
      <button onClick={copy}>Copy command</button> <span role="status">{message}</span>
      <pre>{command}</pre>
    </> : <p>Special characters detected. Inspect the original arguments instead.</p>}
  </section>;
}

function Review({ data }) {
  const {status, reason, next, groups, rows, replay} = data;
  const evidence = [...groups].filter(([name]) => name !== "How to rerun");
  return <>
    <section className="verdict" data-status={status}>
      {data.completion && <p>Status <b>{data.completion}</b></p>}
      <strong>Verdict {status}</strong><h1>{titles[status]}</h1>
      <p>{reason}</p>{next && <p><b>Next step</b> · {next}</p>}
    </section>
    <div className="layout"><article>
      <h2>Findings</h2>
      {evidence.filter(([key]) => !["Inputs","Test summary","Changed paths","B/H/X totals","Limitations"].includes(key))
        .map(([title, items]) => <Evidence key={title} title={title} items={items}
          expanded={(title === "Warnings" && items.length <= 5) || ["Regressions","New test failures","Confirmed collection failure","Base expectation changed (X only)","Changed test files"].includes(title)} />)}
      {rows.length > 0 && <>
        <h2>Test runs</h2>
        <div className="scroll"><table>
          <thead><tr><th>Run</th><th>Ran</th><th>Passed</th><th>Failed</th><th>Errors</th><th>Skipped</th></tr></thead>
          <tbody>{rows.map((row,i) => <tr key={i}>
            <td>{sides[row.side]}{row.attempt !== "0" && " · repeat " + row.attempt}</td>
            {["executed","passed","failed","error","skipped"].map(key =>
              <td key={key} className={["failed","error"].includes(key) && +row[key] > 0 ? "bad" : ""}>{row[key] ?? "—"}</td>)}
          </tr>)}</tbody>
        </table></div>
        <p>For expected failures, unexpected passes and deselected tests, see the original report.</p>
      </>}
      {replay && <details><summary>Replay commands</summary><Replay args={replay}/></details>}
    </article><aside>
      <h2>Review scope</h2>
      <Evidence title="Changed files" items={groups.get("Changed paths")} />
      <Evidence title="Revisions and environment" items={groups.get("Inputs")} />
      <Evidence title="Runtime evidence" items={groups.get("B/H/X totals")} />
      <h2>What this covers</h2>
      {groups.get("Limitations")?.map((s,i) => <p key={i}>{s}</p>)}
    </aside></div>
  </>;
}

function App() {
  const [file, setFile] = useState(null);
  const [message, setMessage] = useState("");
  const [drag, setDrag] = useState(false);
  const picker = useRef(null);
  const version = useRef(0);
  async function open(input) {
    if (!input) return;
    const id = ++version.current;
    setFile(null);
    if (input.size > 16 * 1024 * 1024) return setMessage("This file exceeds the 16 MiB viewer limit.");
    setMessage("Reading report…");
    try {
      const source = await input.text();
      if (version.current !== id) return;
      if (!source.trim()) return setMessage("This report is empty.");
      const data = parsePr(source);
      const legacy = data ? null : parseReport(source);
      setFile({name: input.name, source, data, legacy, id});
      setMessage(data || legacy ? "" : "No supported summary found. Showing the original text.");
    } catch { if (id === version.current) setMessage("Could not read this file. Choose another report."); }
  }
  const browse = () => picker.current.click();
  return <div className={drag ? "app drag" : "app"}
    onDragOver={e => {e.preventDefault(); setDrag(true);}}
    onDragLeave={e => {if (!e.currentTarget.contains(e.relatedTarget)) setDrag(false);}}
    onDrop={e => {e.preventDefault(); setDrag(false); open(e.dataTransfer.files[0]);}}>
    <header><nav><b><span className="mark">S</span> SpecOracle</b><span>Report viewer</span>
      {file && <button onClick={browse}>Open another</button>}</nav></header>
    <input hidden type="file" ref={picker} accept=".md,.markdown,.txt" onChange={e => {open(e.target.files[0]); e.target.value="";}}/>
    <main>
      {message && <p role="status">{message}</p>}
      {!file ? <section className="welcome">
        <div className="art" aria-hidden="true">
          <svg viewBox="0 0 240 108" fill="none" stroke="currentColor" strokeWidth="3">
            <path d="M18 74H221M60 74C92 74 77 28 113 28H157C188 28 171 74 210 74"/>
            {[18,60,156,221].map(x => <circle key={x} cx={x} cy="74" r="7" fill="white"/>)}
            <circle cx="129" cy="28" r="20" fill="#dbf6bf"/><path d="m119 28 7 7 13-14"/>
          </svg>
        </div>
        <small>LOCAL REVIEW</small><h1>Read a pull request report</h1>
        <p>See which tests changed, inspect failures and replay the check.</p>
        <div className="drop"><button onClick={browse}>Choose report.md</button><p>or drop a Markdown or text file here</p></div>
        <p>Files stay in this tab. Nothing is uploaded.</p>
      </section> : <div key={file.id}>
        <div className="filename">{file.name}<button className="plain" onClick={() => {setFile(null); setMessage("");}}>Close</button></div>
        {file.data && <Review data={file.data}/>}
        {file.legacy?.map(([title,fields]) => <Evidence key={title} title={title} expanded
          items={fields.map(([label,value]) => label + " · " + (value || "Not reported"))}/>)}
        <details open={!file.data && !file.legacy}><summary>Original Markdown</summary><pre>{file.source}</pre></details>
      </div>}
    </main>
  </div>;
}

createRoot(document.getElementById("root")).render(<App/>);
