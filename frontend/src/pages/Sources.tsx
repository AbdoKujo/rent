import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { api, Source } from "../api";
import { useMe } from "../auth";
import { ago, errMsg, SourceTag, until, useToast } from "../ui";

const INTERVALS = [60, 120, 180, 300, 600, 900, 1800, 3600];
const fmtInt = (s: number) => (s < 60 ? `${s}s` : s < 3600 ? `${s / 60} min` : `${s / 3600} h`);

/** What the last failure means for the person, in plain words (the raw error stays below it). */
function failureText(s: Source): string | null {
  switch (s.last_error_kind) {
    case "offline": return "No internet on this computer. rent tries again every minute, then reads as far back as needed to catch up on what was published meanwhile.";
    case "blocked": return `${s.label} refused rent's check (anti-bot). rent tries again ${until(s.next_run_at)} by itself: checking sooner makes the block last longer.`;
    case "network": return `${s.label} did not answer in time. rent tries again ${until(s.next_run_at)}.`;
    default: return null;
  }
}

function SourceCard({ s, median }: { s: Source; median?: number | null }) {
  const admin = useMe().is_admin;
  const qc = useQueryClient();
  const toast = useToast();
  const inv = () => qc.invalidateQueries({ queryKey: ["sources"] });
  const patch = useMutation({ mutationFn: (b: { enabled?: boolean; interval_seconds?: number }) => api.patchSource(s.name, b), onSuccess: inv });
  const run = useMutation({ mutationFn: () => api.runSource(s.name), onSuccess: () => { inv(); toast(`${s.label}: checking now`); }, onError: (e) => toast(errMsg(e), true) });
  const runs = s.recent_runs.slice().reverse();
  const maxFound = Math.max(1, ...runs.map((r) => r.found));
  const refused = s.last_error_kind === "blocked" && s.consecutive_failures > 0 && !!s.next_run_at && new Date(s.next_run_at).getTime() > Date.now();
  const explained = s.last_error ? failureText(s) : null;
  return (
    <article className="card card-pad stack">
      <div className="row">
        <SourceTag source={s.name} />
        <span className={`health ${s.health}`}><span className={`dot ${s.health === "ok" ? "dot-pulse" : ""}`} />{s.health}</span>
        <span className="grow" />
        {admin ? <label className="check small"><input type="checkbox" checked={s.enabled} onChange={(e) => patch.mutate({ enabled: e.target.checked })} /> on</label>
          : <span className="small faint">{s.enabled ? "on" : "off"}</span>}
      </div>
      <div><h3 className="section-title" style={{ margin: 0 }}>{s.label}</h3><div className="small muted">{s.notes}</div></div>
      <div className="row small" style={{ gap: 4 }}>{s.capabilities.map((c) => <span key={c} className="pill">{c}</span>)}</div>
      <div className="grid-2 small">
        <div><span className="tiny">Last success</span><div>{ago(s.last_success_at)}</div></div>
        <div><span className="tiny">Next check</span><div>{s.run_requested ? "requested…" : until(s.next_run_at)}</div></div>
        <div><span className="tiny">Listings · 24 h</span><div className="mono">{s.listings_total} · +{s.listings_24h}</div></div>
        <div><span className="tiny">Detection delay</span><div className="mono">{median != null ? `${median} min` : "-"}</div></div>
      </div>
      <div className="spark" title="last runs: bar = listings found, red = error">
        {runs.map((r, i) => <span key={i} className={r.ok ? "" : "err"} style={{ height: `${Math.max(10, (r.found / maxFound) * 100)}%` }} title={`${new Date(r.at).toLocaleTimeString()} · ${r.ok ? `${r.found} found, ${r.new} new` : r.error}`} />)}
      </div>
      {s.last_error && (
        <div className={`alert small ${s.last_error_kind === "offline" ? "alert-warn" : "alert-bad"}`}>
          <div>
            <b>{s.last_error_kind}</b> · {s.consecutive_failures} failure(s) in a row
            {explained && <div>{explained}</div>}
            <div className="faint">{s.last_error.slice(0, 260)}</div>
          </div>
        </div>
      )}
      {s.coverage && (
        <div className="alert alert-bad small">
          <div>
            <b>Only part of Paris</b> · {s.label}'s last checks brought listings from {s.coverage.seen.length} of the {s.coverage.asked.length} arrondissements your searches ask for
            {s.coverage.seen.length > 0 && <> ({s.coverage.seen.map((pc) => `${Number(pc.slice(-2))}e`).join(", ")})</>}.
            <div>Listings elsewhere are being missed: rent's search on this platform needs fixing.</div>
          </div>
        </div>
      )}
      {s.email_only_7d > 0 &&<div className="alert alert-warn small"><div>{s.email_only_7d} listing(s) this week arrived by e-mail before the poller saw them: consider a shorter interval or check your search URL.</div></div>}
      {admin ? (
        <div className="row">
          <select className="select" style={{ width: "auto" }} value={s.interval_seconds} onChange={(e) => patch.mutate({ interval_seconds: Number(e.target.value) })}>
            {INTERVALS.map((i) => <option key={i} value={i}>every {fmtInt(i)}</option>)}
          </select>
          <span className="grow" />
          <button className="btn" disabled={run.isPending || s.run_requested || refused} title={refused ? `${s.label} is refusing rent: it is tried again ${until(s.next_run_at)}` : undefined} onClick={() => run.mutate()}><Play size={14} /> Check now</button>
        </div>
      ) : <div className="small faint">Checked every {fmtInt(s.interval_seconds)} for everyone.</div>}
    </article>
  );
}

export default function Sources() {
  const sources = useQuery({ queryKey: ["sources"], queryFn: api.sources, refetchInterval: 5000 });
  const stats = useQuery({ queryKey: ["stats"], queryFn: api.stats, refetchInterval: 60_000 });
  return (
    <>
      <div className="page-head">
        <div><h1 className="page-title">Sources</h1><p className="page-sub">Each platform is checked once for everybody, then every new listing is matched against each person's searches. “No new listings” and “broken” are never confused.</p></div>
      </div>
      <div className="sources">
        {sources.data?.map((s) => <SourceCard key={s.name} s={s} median={stats.data?.sources[s.name]?.median_detection_min} />)}
      </div>
    </>
  );
}
