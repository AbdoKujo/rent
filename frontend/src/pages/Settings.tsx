import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { BellRing, LogOut, Plus, Trash2 } from "lucide-react";
import { api, Channel } from "../api";
import { useLogout, useMe } from "../auth";
import { ago, errMsg, Field, NumInput, useToast } from "../ui";
import AIProviders from "./AIProviders";
import ExtensionPanel from "./ExtensionPanel";

const REPLY_CHECK: [number, string][] = [[15, "Every 15 min"], [30, "Every 30 min"], [60, "Every hour"], [180, "Every 3 hours"], [0, "Off"]];

const HINTS: Record<string, string> = {
  server: "default https://ntfy.sh", topic: "pick a long random name, then subscribe to it in the ntfy app",
  token: "only for protected topics", url: "Discord/Slack webhook or any URL", format: "json | discord | slack",
  host: "e.g. smtp.gmail.com", port: "587 (STARTTLS) or 465", to_addr: "where to receive alerts",
};

function ChannelRow({ c, kinds }: { c: Channel; kinds: Record<string, { label: string; fields: string[] }> }) {
  const [ch, setCh] = useState(c);
  const qc = useQueryClient();
  const toast = useToast();
  const inv = () => qc.invalidateQueries({ queryKey: ["channels"] });
  const save = useMutation({ mutationFn: () => { const { id, ...rest } = ch; return api.updateChannel(id, rest); }, onSuccess: () => { inv(); toast("Saved"); }, onError: (e) => toast(errMsg(e), true) });
  const test = useMutation({ mutationFn: () => api.testChannel(c.id), onSuccess: () => toast("Test sent"), onError: (e) => toast(errMsg(e), true) });
  const del = useMutation({ mutationFn: () => api.deleteChannel(c.id), onSuccess: inv });
  const fields = kinds[ch.kind]?.fields || [];
  return (
    <div className="card card-pad stack">
      <div className="row">
        <span className="pill pill-blue">{kinds[ch.kind]?.label || ch.kind}</span>
        <input className="input" style={{ maxWidth: 220 }} value={ch.name} onChange={(e) => setCh({ ...ch, name: e.target.value })} />
        <label className="check small"><input type="checkbox" checked={ch.enabled} onChange={(e) => setCh({ ...ch, enabled: e.target.checked })} /> enabled</label>
        <span className="grow" />
        <button className="btn btn-sm" onClick={() => test.mutate()}><BellRing size={14} /> Test</button>
        {ch.kind !== "inapp" && <button className="btn btn-ghost btn-sm btn-danger" onClick={() => del.mutate()}><Trash2 size={14} /></button>}
        <button className="btn btn-primary btn-sm" onClick={() => save.mutate()}>Save</button>
      </div>
      {fields.length > 0 && (
        <div className="grid-3">
          {fields.map((f) => (
            <Field key={f} label={f} hint={HINTS[f]}>
              <input className="input" type={/password|token/.test(f) ? "password" : "text"} value={ch.config[f] ?? ""} onChange={(e) => setCh({ ...ch, config: { ...ch.config, [f]: e.target.value } })} />
            </Field>
          ))}
        </div>
      )}
      <div className="grid-3">
        <Field label="Only from score" hint="0 = everything"><NumInput value={ch.min_score} onChange={(v) => setCh({ ...ch, min_score: v ?? 0 })} /></Field>
      </div>
    </div>
  );
}

function Mailbox({ value, error, onSave, onClear }: {
  value: { host: string; port: number | string; user: string; folder: string; password: string; smtp_host?: string } | undefined;
  error: string | null | undefined; onSave: (v: Record<string, unknown>) => void; onClear: () => void;
}) {
  const [f, setF] = useState({ host: "", port: "993", user: "", folder: "INBOX", password: "", smtp_host: "" });
  useEffect(() => { if (value) setF({ host: value.host || "", port: String(value.port || 993), user: value.user || "", folder: value.folder || "INBOX", password: value.password || "", smtp_host: value.smtp_host || "" }); }, [value]);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); onSave({ ...f, port: Number(f.port) || 993 }); }}>
      <div className="small muted">Optional. rent reads (never changes) the platforms' alert e-mails and the replies landlords send you. Gmail: use an <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">app password</a>.</div>
      <div className="grid-4">
        <Field label="IMAP server"><input className="input" placeholder="imap.gmail.com" value={f.host} onChange={set("host")} /></Field>
        <Field label="Port"><input className="input" inputMode="numeric" value={f.port} onChange={set("port")} /></Field>
        <Field label="Login"><input className="input" autoComplete="off" value={f.user} onChange={set("user")} /></Field>
        <Field label="App password"><input className="input" type="password" autoComplete="new-password" placeholder={value?.password ? "•••••• (saved)" : ""} value={f.password === "••••••" ? "" : f.password} onChange={set("password")} /></Field>
      </div>
      <Field label="Sending server (SMTP), to answer landlords by e-mail" hint="Leave empty: found automatically for Gmail, Outlook, Orange, Free, SFR, Yahoo… (same login)">
        <input className="input" placeholder="automatic" value={f.smtp_host} onChange={set("smtp_host")} /></Field>
      {error && <div className="alert alert-bad small"><div>{error}</div></div>}
      <div className="row"><button className="btn" disabled={!f.host || !f.user}>Save mailbox</button>{value?.host && <button type="button" className="btn btn-ghost btn-danger" onClick={onClear}>Remove</button>}</div>
    </form>
  );
}

function Account() {
  const me = useMe();
  const toast = useToast();
  const qc = useQueryClient();
  const logout = useLogout();
  const [pw, setPw] = useState({ current: "", next: "" });
  const [del, setDel] = useState({ open: false, email: "", password: "" });
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: api.sessions });
  const change = useMutation({
    mutationFn: () => api.changePassword(pw.current, pw.next),
    onSuccess: () => { setPw({ current: "", next: "" }); toast("Password changed · your other sessions were logged out"); qc.invalidateQueries({ queryKey: ["sessions"] }); },
    onError: (e) => toast(errMsg(e), true),
  });
  const revoke = useMutation({ mutationFn: (id: number) => api.revokeSession(id), onSuccess: () => qc.invalidateQueries({ queryKey: ["sessions"] }) });
  const remove = useMutation({ mutationFn: () => api.deleteAccount(del.email, del.password), onSuccess: () => logout(), onError: (e) => toast(errMsg(e), true) });

  return (
    <div className="card card-pad stack">
      <div className="row"><h3 className="section-title" style={{ margin: 0 }}>Account</h3><span className="grow" />
        <button className="btn btn-sm" onClick={() => logout()}><LogOut size={14} /> Log out</button></div>
      <div className="small">{me.email}{me.is_admin && <> · <span className="pill pill-blue">admin</span></>} · since {new Date(me.created_at).toLocaleDateString("fr-FR")}</div>
      <form className="grid-3" onSubmit={(e) => { e.preventDefault(); change.mutate(); }}>
        <Field label="Current password"><input className="input" type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field>
        <Field label="New password" hint="10 characters or more"><input className="input" type="password" autoComplete="new-password" minLength={10} value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></Field>
        <Field label=" "><button className="btn" disabled={!pw.current || pw.next.length < 10 || change.isPending}>Change password</button></Field>
      </form>
      <div className="stack" style={{ gap: 0 }}>
        <span className="tiny">Where you're logged in</span>
        {sessions.data?.map((s) => (
          <div key={s.id} className="list-item" style={{ padding: "8px 0" }}>
            <div className="grow small"><b>{/Mobile|Android|iPhone/.test(s.user_agent) ? "Phone" : "Computer"}</b> <span className="faint">· {s.user_agent.slice(0, 70)} · {s.ip} · active {ago(s.last_seen_at)}</span></div>
            {s.current ? <span className="pill pill-ok">this browser</span> : <button className="btn btn-ghost btn-sm" onClick={() => revoke.mutate(s.id)}>Log out</button>}
          </div>
        ))}
      </div>
      <details open={del.open} onToggle={(e) => setDel({ ...del, open: (e.target as HTMLDetailsElement).open })}>
        <summary className="small faint" style={{ cursor: "pointer" }}>Delete my account</summary>
        <form className="stack" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); if (confirm("Delete your account and ALL your data (searches, dossier, documents, applications)? This can't be undone.")) remove.mutate(); }}>
          <div className="small muted">Everything personal is deleted: searches, dossier, uploaded documents, applications, notifications, API keys, paired browsers.</div>
          <div className="grid-3">
            <Field label="Your e-mail"><input className="input" value={del.email} onChange={(e) => setDel({ ...del, email: e.target.value })} /></Field>
            <Field label="Password"><input className="input" type="password" value={del.password} onChange={(e) => setDel({ ...del, password: e.target.value })} /></Field>
            <Field label=" "><button className="btn btn-danger" disabled={!del.email || !del.password}>Delete everything</button></Field>
          </div>
        </form>
      </details>
    </div>
  );
}

export default function Settings() {
  const qc = useQueryClient();
  const toast = useToast();
  const me = useMe();
  const { hash } = useLocation();
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const status = useQuery({ queryKey: ["status"], queryFn: api.status });
  const channels = useQuery({ queryKey: ["channels"], queryFn: api.channels });
  const kinds = useQuery({ queryKey: ["channelKinds"], queryFn: api.channelKinds });
  const [prim, setPrim] = useState("");
  const patch = useMutation({
    mutationFn: (v: Record<string, unknown>) => api.patchSettings(v),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["status"] }); },
    onError: (e) => toast(errMsg(e), true),
  });
  const add = useMutation({
    mutationFn: (kind: Channel["kind"]) => api.createChannel({ kind, name: kind === "ntfy" ? "Phone (ntfy)" : kind, enabled: true, config: {}, profile_ids: [], min_score: 0, event_types: [] }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["channels"] }), onError: (e) => toast(errMsg(e), true),
  });
  useEffect(() => { if (hash) setTimeout(() => document.querySelector(hash)?.scrollIntoView({ behavior: "smooth" }), 300); }, [hash]);
  const s = settings.data || {};
  const st = status.data;
  const qh = s.quiet_hours || {};

  return (
    <>
      <div className="page-head"><div><h1 className="page-title">Settings</h1><p className="page-sub">Your browser extension, safety rails, notifications, your own keys.</p></div></div>
      <div className="stack">
        <ExtensionPanel />

        <div className="card card-pad stack">
          <h3 className="section-title" style={{ margin: 0 }}>Sending safety</h3>
          <label className="check"><input type="checkbox" checked={!!s.sending_paused} onChange={(e) => patch.mutate({ sending_paused: e.target.checked })} /> <b>Pause ALL sending</b> (kill switch: nothing leaves, drafts keep being prepared)</label>
          <div className="small muted">Auto-apply = searches set to <b>Auto</b> on a platform (Searches page): every new matching listing is sent from your browser without asking you. These checks run first; switch off the ones you don't want.</div>
          <label className="check"><input type="checkbox" checked={s.auto_apply_scam_check !== false} onChange={(e) => patch.mutate({ auto_apply_scam_check: e.target.checked })} /> Skip listings that look like scams (scam score at or above the limit below)</label>
          <label className="check"><input type="checkbox" checked={!!s.auto_apply_requires_ai} onChange={(e) => patch.mutate({ auto_apply_requires_ai: e.target.checked })} /> Wait for the AI reading of the listing before sending (only when an AI provider is set; up to a few minutes)</label>
          <div className="grid-3">
            <Field label="Catch-up window (hours)" hint="When you resume sending or switch a search to Auto, matches of the last N hours you haven't contacted yet are sent. 0 = off">
              <NumInput value={s.auto_apply_catchup_hours ?? 6} onChange={(v) => v != null && v >= 0 && patch.mutate({ auto_apply_catchup_hours: v })} /></Field>
            {s.auto_apply_scam_check !== false && <Field label="Scam score limit" hint="0–100; listings at or above it are never auto-sent"><NumInput value={s.auto_apply_max_scam_score ?? 40} onChange={(v) => v != null && patch.mutate({ auto_apply_max_scam_score: v })} /></Field>}
            <Field label="Quiet hours: from" hint="push notifications wait, the inbox doesn't"><input className="input" type="time" value={qh.start || ""} onChange={(e) => patch.mutate({ quiet_hours: { ...qh, start: e.target.value } })} /></Field>
            <Field label="Quiet hours: until"><input className="input" type="time" value={qh.end || ""} onChange={(e) => patch.mutate({ quiet_hours: { ...qh, end: e.target.value } })} /></Field>
          </div>
        </div>

        <div className="card card-pad stack">
          <h3 className="section-title" style={{ margin: 0 }}>Replies & visits</h3>
          <div className="small muted">Used by quick replies, AI suggestions and auto-reply (Messages page) to propose visit times.</div>
          <Field label="When can you visit?" hint="In your words, e.g. « en semaine après 18h, le samedi toute la journée »">
            <input className="input" defaultValue={s.visit_availability || ""} key={s.visit_availability || "empty"}
              onBlur={(e) => e.target.value !== (s.visit_availability || "") && patch.mutate({ visit_availability: e.target.value }, { onSuccess: () => toast("Availability saved") })} /></Field>
          <label className="check"><input type="checkbox" checked={!!s.auto_reply_default} onChange={(e) => patch.mutate({ auto_reply_default: e.target.checked })} /> Turn auto-reply on for new conversations (needs an AI provider)</label>
          <div className="grid-3">
            <Field label="Auto-replies per conversation" hint="then it hands over to you"><NumInput value={s.auto_reply_max ?? 4} onChange={(v) => v != null && v >= 1 && patch.mutate({ auto_reply_max: v })} /></Field>
            <Field label="Check for replies" hint="The extension re-reads your Leboncoin and La Carte des Colocs conversations in background tabs. Off: only the ones you open yourself are read. E-mail replies (PAP, Lokaviz) always arrive.">
              <select className="select" value={s.reply_check_minutes ?? 30} onChange={(e) => patch.mutate({ reply_check_minutes: Number(e.target.value) }, { onSuccess: () => toast(Number(e.target.value) ? "Reply checking saved" : "Reply checking off") })}>
                {REPLY_CHECK.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
              </select></Field>
          </div>
        </div>

        <div className="row"><h3 className="section-title" style={{ margin: 0 }}>Notifications</h3><span className="grow" />
          <button className="btn btn-sm" onClick={() => add.mutate("ntfy")}><Plus size={14} /> ntfy (phone push)</button>
          <button className="btn btn-sm" onClick={() => add.mutate("webhook")}><Plus size={14} /> Webhook / Discord</button>
          <button className="btn btn-sm" onClick={() => add.mutate("email")}><Plus size={14} /> E-mail</button>
        </div>
        <div className="small muted" style={{ marginTop: -6 }}>Fastest free option for your phone: install the <b>ntfy</b> app, subscribe to a long random topic name, add an ntfy channel with that topic. You're also notified here when a platform logs you out.</div>
        {kinds.data && channels.data?.map((c) => <ChannelRow key={c.id} c={c} kinds={kinds.data} />)}

        <AIProviders scope="mine" shared={st?.ai_chain || []} />

        <div className="card card-pad stack">
          <h3 className="section-title" style={{ margin: 0 }}>Integrations</h3>
          <div className="grid-2 small">
            <div><span className="tiny">AI for your messages</span><div>{st?.ai_configured ? <span className="pill pill-ok">{st.ai_chain.join(" → ")}</span> : <span className="pill pill-warn">off: add a key above{me.is_admin ? " or a shared one (Admin)" : ""}</span>}</div></div>
            <div><span className="tiny">E-mail alerts & replies</span><div>{st?.imap_configured ? (st.imap_error ? <span className="pill pill-bad">{st.imap_error}</span> : <span className="pill pill-ok">reading your mailbox</span>) : <span className="pill">off</span>}</div></div>
            <div><span className="tiny">Commute times</span><div>{st?.prim_configured ? (st.prim_error ? <span className="pill pill-bad">PRIM: {st.prim_error}</span> : <span className="pill pill-ok">real public transport (PRIM)</span>) : <span className="pill">estimates only: add a PRIM key below</span>}</div></div>
            <div><span className="tiny">Rent-control data</span><div>{st?.rent_control_year ? <span className="pill pill-ok">Paris {st.rent_control_year}</span> : <span className="pill pill-warn">missing on the server</span>}</div></div>
          </div>
          <Field label="Île-de-France Mobilités PRIM key" hint="Free at prim.iledefrance-mobilites.fr (create an account → API key). Real metro/RER/bus times to your places.">
            <div className="row"><input className="input grow" type="password" autoComplete="off" placeholder={s.prim_api_key ? "•••••• (saved)" : "paste your PRIM API key"} value={prim} onChange={(e) => setPrim(e.target.value)} />
              <button className="btn" disabled={!prim} onClick={() => patch.mutate({ prim_api_key: prim }, { onSuccess: () => { setPrim(""); toast("PRIM key saved (encrypted)"); } })}>Save</button>
              {s.prim_api_key && <button className="btn btn-ghost btn-danger" onClick={() => patch.mutate({ prim_api_key: "" })}>Remove</button>}</div>
          </Field>
          <h4 className="section-title" style={{ margin: "6px 0 0", fontSize: 16 }}>Your mailbox</h4>
          <Mailbox value={s.imap} error={st?.imap_error} onSave={(v) => patch.mutate({ imap: v }, { onSuccess: () => toast("Mailbox saved (encrypted): first check within 5 min") })} onClear={() => patch.mutate({ imap: "" })} />
        </div>

        {!me.local && <Account />}
      </div>
    </>
  );
}
