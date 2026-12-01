import { useEffect, useState } from "react";
import { getPublicReport, type PublicReport as Report } from "../lib/api";
import Logo from "./Logo";
import { Chip, Skeleton, plural, type Tone } from "./ui";

const STATE: Record<string, { text: string; tone: Tone }> = {
  passing: { text: "Passing", tone: "ok" },
  attention: { text: "Needs attention", tone: "bad" },
  could_not_run: { text: "Could not run", tone: "warn" },
  running: { text: "Running", tone: "info" },
  no_runs: { text: "No runs yet", tone: "mute" },
};

function StateChip({ state }: { state: string }) {
  const s = STATE[state] ?? { text: state, tone: "mute" as Tone };
  return <Chip tone={s.tone}>{s.text}</Chip>;
}

/** A read-only page anyone can open. It shows test results only, never security details. */
export default function PublicReport({ owner, repo }: { owner: string; repo: string }) {
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setReport(null);
    setError(null);
    getPublicReport(owner, repo).then(setReport).catch((e: Error) => setError(e.message));
  }, [owner, repo]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>
            {owner}/{repo} {report && <StateChip state={report.state} />}
          </h1>
          <p className="muted">Public test report from PRSentinel</p>
        </div>
        <a href="#/home" className="muted small" style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Logo size={20} /> What is PRSentinel?
        </a>
      </div>
      {error && <div className="notice">{error}</div>}
      {!report && !error && <Skeleton lines={4} />}
      {report && (
        <>
          {report.runs.length === 0 ? (
            <p className="muted">No runs yet.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Result</th>
                    <th>Commit</th>
                    <th>Event</th>
                    <th>Functions checked</th>
                    <th>Tests that caught a change</th>
                    <th>Started</th>
                  </tr>
                </thead>
                <tbody>
                  {report.runs.map((r, i) => (
                    <tr key={`${r.sha}-${i}`}>
                      <td><StateChip state={r.state} /></td>
                      <td>
                        <a href={`https://github.com/${report.full_name}/commit/${r.sha}`} target="_blank" rel="noreferrer">
                          <code>{r.sha}</code>
                        </a>
                      </td>
                      <td>{r.event}</td>
                      <td>{r.counts ? `${r.counts.functions_tested} of ${plural(r.counts.functions, "function")}` : "-"}</td>
                      <td>{r.counts ? r.counts.catches : "-"}</td>
                      <td className="small">{new Date(r.started_at).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="small muted" style={{ marginTop: 16 }}>{report.note}</p>
        </>
      )}
    </div>
  );
}
