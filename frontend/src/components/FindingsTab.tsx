import { useCallback, useEffect, useState } from "react";
import {
  DISMISS_REASON_TEXT,
  dismissFinding,
  getRepoFindings,
  reopenFinding,
  type DismissReason,
  type FindingState,
  type Repo,
  type RepoFindings,
} from "../lib/api";
import { SEVERITY_PLAIN } from "../lib/plain";
import { openRunPage } from "../lib/route";
import { Chip, Skeleton, Tabs, type Tone } from "./ui";

type Filter = "open" | "fixed" | "dismissed";

const SEVERITY_TONE: Record<string, Tone> = { high: "bad", medium: "warn", low: "mute", unknown: "mute" };

function Row({ item, onChanged, repoName }: { item: FindingState; onChanged: () => void; repoName: string }) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState<DismissReason>("false_alarm");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      setAsking(false);
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="issue">
      <div className="row" style={{ alignItems: "flex-start" }}>
        <div>
          <Chip tone={SEVERITY_TONE[item.severity] ?? "mute"}>{SEVERITY_PLAIN[item.severity] ?? item.severity}</Chip>{" "}
          <strong>{item.message}</strong>
          <div className="muted small">
            {item.file ? (
              <a
                href={`https://github.com/${repoName}/blob/${item.last_seen_sha}/${item.file}${item.line ? `#L${item.line}` : ""}`}
                target="_blank"
                rel="noreferrer"
              >
                <code>
                  {item.file}
                  {item.line ? `:${item.line}` : ""}
                </code>
              </a>
            ) : (
              "No file"
            )}{" "}
            · {item.tool} {item.rule_id} · first seen <code>{item.first_seen_sha}</code>
            {item.state === "fixed" && item.fixed_sha && (
              <>
                {" "}
                · fixed in <code>{item.fixed_sha}</code>
              </>
            )}
          </div>
          {item.state === "dismissed" && (
            <div className="muted small">
              Dismissed: {item.dismiss_reason ? DISMISS_REASON_TEXT[item.dismiss_reason] : "no reason"}
              {item.dismiss_note ? ` - ${item.dismiss_note}` : ""}
            </div>
          )}
        </div>
        <div className="chips" style={{ marginLeft: "auto" }}>
          {item.run_id && <button onClick={() => openRunPage(item.run_id!)}>Open run</button>}
          {item.state === "open" && !asking && <button onClick={() => setAsking(true)}>Dismiss</button>}
          {item.state === "dismissed" && (
            <button disabled={busy} onClick={() => run(() => reopenFinding(item.id))}>
              Reopen
            </button>
          )}
        </div>
      </div>
      {asking && (
        <div style={{ marginTop: 8 }}>
          <p className="muted small">Why are you dismissing this? It will stop counting as new and stay listed under Dismissed.</p>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <select value={reason} onChange={(e) => setReason(e.target.value as DismissReason)}>
              {(Object.keys(DISMISS_REASON_TEXT) as DismissReason[]).map((r) => (
                <option key={r} value={r}>
                  {DISMISS_REASON_TEXT[r]}
                </option>
              ))}
            </select>
            <input
              placeholder="Optional note (200 characters)"
              maxLength={200}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              style={{ flex: 1, minWidth: 180 }}
            />
            <button disabled={busy} onClick={() => run(() => dismissFinding(item.id, reason, note))}>
              Dismiss finding
            </button>
            <button onClick={() => setAsking(false)}>Cancel</button>
          </div>
        </div>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}

export default function FindingsTab({ repo }: { repo: Repo }) {
  const [filter, setFilter] = useState<Filter>("open");
  const [data, setData] = useState<RepoFindings | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await getRepoFindings(repo.id, filter));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [repo.id, filter]);

  useEffect(() => {
    setData(null);
    void load();
  }, [load]);

  const counts = data?.counts;
  return (
    <div>
      <Tabs
        tabs={[
          { id: "open" as const, label: `Open${counts ? ` (${counts.open})` : ""}` },
          { id: "fixed" as const, label: `Fixed${counts ? ` (${counts.fixed})` : ""}` },
          { id: "dismissed" as const, label: `Dismissed${counts ? ` (${counts.dismissed})` : ""}` },
        ]}
        active={filter}
        onChange={setFilter}
      />
      {error && <p className="error">{error}</p>}
      {!data && !error && <Skeleton lines={3} />}
      {data && data.findings.length === 0 && (
        <p className="muted small">
          {filter === "open" && "No open findings. Findings appear here after a run with the security scanners."}
          {filter === "fixed" && "Nothing marked fixed yet. A finding counts as fixed when a later push to the main branch no longer has it."}
          {filter === "dismissed" && "You have not dismissed any findings."}
        </p>
      )}
      {data?.findings.map((f) => (
        <Row key={f.id} item={f} repoName={repo.full_name} onChanged={load} />
      ))}
      {data && <p className="muted small">{data.note}</p>}
    </div>
  );
}
