// Settings → Browser extension: pairing, your browsers, and whether you're logged in on each platform.

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, KeyRound, LogIn, Puzzle, RefreshCw, Trash2 } from "lucide-react";
import { api, ConnectionStatus, PlatformConnection } from "../api";
import { extCall, useExtensionHere } from "../extension";
import { ago, errMsg, SourceTag, useToast } from "../ui";

export const CONN_LABEL: Record<ConnectionStatus, [string, string]> = {
  connected: ["pill-ok", "logged in"],
  logged_out: ["pill-bad", "logged out"],
  captcha: ["pill-warn", "captcha"],
  blocked: ["pill-bad", "blocked"],
  error: ["pill-bad", "error"],
  unknown: ["", "not checked yet"],
};

function PairingCode({ oneClick }: { oneClick: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [code, setCode] = useState<{ code: string; until: number } | null>(null);
  const [left, setLeft] = useState(0);
  const get = useMutation({
    mutationFn: api.pairingCode,
    onSuccess: (r) => setCode({ code: r.code, until: Date.now() + r.expires_in * 1000 }),
    onError: (e) => toast(errMsg(e), true),
  });
  const connect = useMutation({
    mutationFn: async () => {
      const r = code ? await extCall("pair", { code: code.code }, 15_000) : { error: "no code" };
      if (r.error) throw new Error(r.error === "no-extension" ? "The extension didn't answer: reload this page." : r.error);
      return r;
    },
    onSuccess: () => {
      toast("This browser is connected ✓");
      setCode(null);
      const refresh = () => ["devices", "extHello", "status", "connections"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      refresh();
      setTimeout(refresh, 3000); // after the extension's first check-in
    },
    onError: (e) => toast(errMsg(e), true),
  });
  useEffect(() => {
    if (!code) return;
    const t = setInterval(() => { const s = Math.max(0, Math.round((code.until - Date.now()) / 1000)); setLeft(s); if (!s) setCode(null); }, 1000);
    return () => clearInterval(t);
  }, [code]);

  if (!code) return <button className="btn btn-primary" disabled={get.isPending} onClick={() => get.mutate()}><KeyRound size={15} /> Get a pairing code</button>;
  return (
    <div className="stack">
      <div className="row">
        <span className="pair-code" data-rent-pairing-code={code.code}>{code.code}</span>
        <span className="small faint">valid {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")} · works once</span>
      </div>
      {oneClick ? (
        <div><button className="btn btn-go" disabled={connect.isPending} onClick={() => connect.mutate()}>{connect.isPending ? <span className="spinner" /> : <Check size={15} />} Connect this browser</button></div>
      ) : (
        <div className="small muted">Now click the <b>rent</b> icon in your browser's toolbar (puzzle-piece menu): the address and this code fill themselves, click <b>Connect this browser</b>.</div>
      )}
    </div>
  );
}

function ConnectionCard({ c, canSave }: { c: PlatformConnection; canSave: boolean }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [cls, label] = CONN_LABEL[c.status] || CONN_LABEL.unknown;
  const save = useMutation({
    mutationFn: async (del: boolean) => {
      const r = await extCall(del ? "delete_credentials" : "save_credentials", { platform: c.platform, username: user.trim(), password: pass });
      if (r.error) throw new Error(r.error);
    },
    onSuccess: (_, del) => { setPass(""); setOpen(false); toast(del ? "Saved login removed from this browser" : "Saved in this browser's extension (not on the server)"); setTimeout(() => qc.invalidateQueries({ queryKey: ["connections"] }), 1500); },
    onError: (e) => toast(errMsg(e), true),
  });
  return (
    <div className={`conn ${c.status === "logged_out" ? "bad" : ""}`}>
      <div className="row"><SourceTag source={c.platform} /><span className="grow" /><span className={`pill ${cls}`}>{label}</span></div>
      <div className="small faint">{c.account_label ? `${c.account_label} · ` : ""}{c.last_checked_at ? `checked ${ago(c.last_checked_at)}` : "never checked"}{c.has_saved_login ? " · auto re-login on" : ""}</div>
      <div className="row">
        {c.login_url && <a className={`btn btn-sm ${c.status === "logged_out" ? "btn-primary" : ""}`} href={c.login_url} target="_blank" rel="noreferrer"><LogIn size={13} /> {c.status === "connected" ? "Open" : "Log in"}</a>}
        {canSave && <button className="btn btn-ghost btn-sm" onClick={() => setOpen(!open)}><KeyRound size={13} /> {c.has_saved_login ? "Saved login" : "Save login"}</button>}
      </div>
      {open && (
        <form className="stack" onSubmit={(e) => { e.preventDefault(); save.mutate(false); }}>
          <input className="input" placeholder="e-mail / login" autoComplete="username" value={user} onChange={(e) => setUser(e.target.value)} />
          <input className="input" type="password" placeholder="password" autoComplete="current-password" value={pass} onChange={(e) => setPass(e.target.value)} />
          <div className="row">
            <button className="btn btn-sm btn-primary" disabled={!user || !pass || save.isPending}>Save in this browser</button>
            {c.has_saved_login && <button type="button" className="btn btn-sm btn-ghost btn-danger" onClick={() => save.mutate(true)}>Remove</button>}
          </div>
          <div className="tiny" style={{ textTransform: "none", letterSpacing: 0 }}>Stays inside the extension of this browser. The rent server never receives it.</div>
        </form>
      )}
    </div>
  );
}

export default function ExtensionPanel() {
  const qc = useQueryClient();
  const toast = useToast();
  const here = useExtensionHere();
  const devices = useQuery({ queryKey: ["devices"], queryFn: api.devices, refetchInterval: 20_000 });
  const connections = useQuery({ queryKey: ["connections"], queryFn: api.connections, refetchInterval: 15_000 });
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const patch = useMutation({ mutationFn: (v: Record<string, unknown>) => api.patchSettings(v), onSuccess: () => qc.invalidateQueries({ queryKey: ["settings"] }) });
  const revoke = useMutation({ mutationFn: (id: number) => api.revokeDevice(id), onSuccess: () => { qc.invalidateQueries({ queryKey: ["devices"] }); qc.invalidateQueries({ queryKey: ["status"] }); } });
  const check = useMutation({
    mutationFn: async () => { await api.requestCheck(); if (here.data?.paired) await extCall("check_connections"); },
    onSuccess: () => toast("Checking your logins (a few background tabs open and close)…"),
    onError: (e) => toast(errMsg(e), true),
  });
  const list = devices.data || [];
  const paired = list.length > 0;
  const s = settings.data || {};
  const local = /^(localhost|127\.0\.0\.1)$/.test(window.location.hostname);
  const oneClick = !!here.data?.installed && !here.data?.paired && local;

  return (
    <div className="card card-pad stack" id="extension">
      <div className="row"><h3 className="section-title" style={{ margin: 0 }}><Puzzle size={17} /> Browser extension</h3><span className="grow" />
        {paired && <span className={`pill ${list.some((d) => d.online) ? "pill-ok" : "pill-warn"}`}>{list.some((d) => d.online) ? "online" : "browser closed?"}</span>}</div>
      <div className="small muted" style={{ marginTop: -6 }}>
        Applications are sent from <b>your own browser</b>, where you're already logged in to the platforms: no password on the server, no bot browser that loops on captchas.
        When a captcha or a login page shows up, the tab comes to the front and waits for you, then carries on.
      </div>

      {!paired && (
        <ol className="steps small">
          <li><b>Install the extension</b> (Chrome, Edge, Brave or Firefox). For now: Chrome → <span className="mono">chrome://extensions</span> → Developer mode → <i>Load unpacked</i> → pick the <span className="mono">extension</span> folder. Firefox → <span className="mono">about:debugging</span> → <i>Load Temporary Add-on</i> → <span className="mono">extension/manifest.json</span>.
            {here.data?.installed && <> <span className="pill pill-ok">installed in this browser ✓</span></>}</li>
          <li><b>Pair it</b> with your account:</li>
        </ol>
      )}
      {!paired && <PairingCode oneClick={oneClick} />}

      {paired && (
        <div className="stack" style={{ gap: 0 }}>
          {list.map((d) => (
            <div key={d.id} className="list-item" style={{ padding: "8px 0" }}>
              <span className={`dot ${d.online ? "dot-pulse" : ""}`} style={{ color: d.online ? "var(--metro)" : "var(--ink-3)" }} />
              <div className="grow"><b>{d.name}</b> <span className="small faint">v{d.meta.version || "?"} · paired {ago(d.created_at)} · seen {ago(d.last_used_at)}</span></div>
              <button className="btn btn-ghost btn-sm btn-danger" onClick={() => confirm(`Disconnect “${d.name}”? It won't be able to send anymore.`) && revoke.mutate(d.id)}><Trash2 size={14} /></button>
            </div>
          ))}
          <details className="small" style={{ marginTop: 6 }}><summary className="faint" style={{ cursor: "pointer" }}>Pair another browser</summary><div style={{ marginTop: 8 }}><PairingCode oneClick={oneClick} /></div></details>
        </div>
      )}

      {paired && (
        <div className="row">
          <label className="check small"><input type="checkbox" checked={s.ext_open_in_background !== false} onChange={(e) => patch.mutate({ ext_open_in_background: e.target.checked })} /> Open listings in background tabs</label>
          <label className="check small"><input type="checkbox" checked={!!s.ext_confirm_before_send} onChange={(e) => patch.mutate({ ext_confirm_before_send: e.target.checked })} /> Fill the form, but let me click Send myself</label>
        </div>
      )}

      <div className="row" style={{ marginTop: 4 }}>
        <h4 className="section-title" style={{ margin: 0, fontSize: 16 }}>Platform logins</h4><span className="grow" />
        <button className="btn btn-sm" disabled={!paired || check.isPending} onClick={() => check.mutate()}><RefreshCw size={13} /> Check now</button>
      </div>
      <div className="small muted" style={{ marginTop: -6 }}>
        Log in once in this browser like you normally do. The extension tells rent whether you're still logged in, and you get a notification when a platform logs you out
        {here.data?.paired ? <>. Optional: save a login in the extension so it can log you back in by itself.</> : "."}
      </div>
      <div className="conn-grid">
        {connections.data?.map((c) => <ConnectionCard key={c.platform} c={c} canSave={!!here.data?.paired} />)}
      </div>
    </div>
  );
}
