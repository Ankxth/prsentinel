import { useEffect, useState } from "react";
import {
  API_URL,
  getRepoSettings,
  getRepoUsage,
  saveRepoSettings,
  type Repo,
  type RepoSettings,
  type RepoUsage,
} from "../lib/api";
import { reportLink } from "../lib/route";
import { Skeleton } from "./ui";

const RUN_ON_TEXT: Record<RepoSettings["run_on"], string> = {
  both: "Pull requests and pushes",
  pull_request: "Pull requests only",
  push: "Pushes only",
};

function Meter({ label, used, limit }: { label: string; used: number; limit: number }) {
  const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  return (
    <div style={{ marginBottom: 8 }}>
      <div className="small">
        {label}: {used.toLocaleString()} of {limit.toLocaleString()} tokens ({pct}%)
      </div>
      <progress value={used} max={limit || 1} style={{ width: "100%" }} />
    </div>
  );
}

export default function SettingsTab({ repo }: { repo: Repo }) {
  const [saved, setSaved] = useState<RepoSettings | null>(null);
  const [paths, setPaths] = useState("");
  const [runOn, setRunOn] = useState<RepoSettings["run_on"]>("both");
  const [skipDrafts, setSkipDrafts] = useState(false);
  const [isPublic, setIsPublic] = useState(false);
  const [usage, setUsage] = useState<RepoUsage | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [owner, name] = repo.full_name.split("/");

  function fill(s: RepoSettings) {
    setSaved(s);
    setPaths(s.ignored_paths.join("\n"));
    setRunOn(s.run_on);
    setSkipDrafts(s.skip_drafts);
    setIsPublic(s.public_report);
  }

  useEffect(() => {
    getRepoSettings(repo.id).then(fill).catch((e) => setError((e as Error).message));
    getRepoUsage(repo.id).then(setUsage).catch(() => setUsage(null));
  }, [repo.id]);

  async function save() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const list = paths
        .split("\n")
        .map((p) => p.trim())
        .filter(Boolean);
      fill(await saveRepoSettings(repo.id, { ignored_paths: list, run_on: runOn, skip_drafts: skipDrafts, public_report: isPublic }));
      setMessage("Saved.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const snippet = `[![PRSentinel](${API_URL}/badge/${owner}/${name}.svg)](${reportLink(owner, name)})`;
  async function copy() {
    try {
      await navigator.clipboard.writeText(snippet);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  if (!saved && !error) return <Skeleton lines={4} />;

  return (
    <div>
      <h3>When to run</h3>
      <select value={runOn} onChange={(e) => setRunOn(e.target.value as RepoSettings["run_on"])}>
        {(Object.keys(RUN_ON_TEXT) as RepoSettings["run_on"][]).map((k) => (
          <option key={k} value={k}>
            {RUN_ON_TEXT[k]}
          </option>
        ))}
      </select>
      <label className="check" style={{ marginTop: 8 }}>
        <input type="checkbox" checked={skipDrafts} onChange={(e) => setSkipDrafts(e.target.checked)} />
        <span>Skip draft pull requests. A skipped run posts no comment.</span>
      </label>

      <h3>Ignored paths</h3>
      <p className="muted small">
        One per line, relative to the repository: a folder (<code>docs/</code>) or a pattern (<code>*.md</code>,{" "}
        <code>tests/*.py</code>). Changes in these paths get no generated tests and no security findings. At most 20.
      </p>
      <textarea
        rows={4}
        value={paths}
        onChange={(e) => setPaths(e.target.value)}
        style={{ width: "100%", fontFamily: "monospace" }}
        placeholder={"docs/\nvendor/\n*.md"}
      />

      <h3>Sharing</h3>
      <label className="check">
        <input type="checkbox" checked={isPublic} onChange={(e) => setIsPublic(e.target.checked)} />
        <span>
          Share a public report and badge. Anyone with the link sees test results and counts. Security findings, test code
          and failure details are never shown.
        </span>
      </label>
      {saved?.public_report && (
        <>
          <p className="muted small">
            Public page: <a href={reportLink(owner, name)}>{reportLink(owner, name)}</a>
          </p>
          <pre className="code">{snippet}</pre>
          <button onClick={copy}>{copied ? "Copied" : "Copy README badge"}</button>
        </>
      )}

      <div className="row" style={{ marginTop: 16, gap: 8 }}>
        <button disabled={busy} onClick={save}>
          Save settings
        </button>
        {message && <span className="muted small">{message}</span>}
      </div>
      {error && <p className="error">{error}</p>}

      <h3>AI usage today</h3>
      {usage ? (
        <>
          <Meter label="This repository" {...usage.tokens_today.repo} />
          <Meter label="Your account" {...usage.tokens_today.account} />
          <p className="muted small">{usage.note}</p>
        </>
      ) : (
        <p className="muted small">Usage is not available right now.</p>
      )}
    </div>
  );
}
