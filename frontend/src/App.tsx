import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { Bell, FileUser, LayoutGrid, LogOut, MessagesSquare, PenLine, Puzzle, Radar, Send, Settings as Cog, Shield, SlidersHorizontal, Unplug, Zap } from "lucide-react";
import { api } from "./api";
import { useLogout, useMe } from "./auth";
import { ago } from "./ui";
import Admin from "./pages/Admin";
import Applications from "./pages/Applications";
import Dossier from "./pages/Dossier";
import Feed from "./pages/Feed";
import Messages from "./pages/Messages";
import Searches from "./pages/Searches";
import Settings from "./pages/Settings";
import Sources from "./pages/Sources";
import Templates from "./pages/Templates";

const NAV = [
  { to: "/", label: "Feed", icon: LayoutGrid, end: true },
  { to: "/applications", label: "Applications", icon: Send },
  { to: "/messages", label: "Messages", icon: MessagesSquare },
  { to: "/searches", label: "Searches", icon: SlidersHorizontal },
  { to: "/dossier", label: "Dossier", icon: FileUser },
  { to: "/templates", label: "Templates", icon: PenLine },
  { to: "/sources", label: "Sources", icon: Radar },
  { to: "/settings", label: "Settings", icon: Cog },
];

function Inbox() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const nav = useNavigate();
  const qc = useQueryClient();
  const count = useQuery({ queryKey: ["unread"], queryFn: api.unreadCount, refetchInterval: 10_000 });
  const notes = useQuery({ queryKey: ["notifications"], queryFn: () => api.notifications({ limit: 40 }), enabled: open });
  const readAll = useMutation({ mutationFn: api.markAllRead, onSuccess: () => { qc.invalidateQueries({ queryKey: ["unread"] }); qc.invalidateQueries({ queryKey: ["notifications"] }); } });
  const lastCount = useRef(0);

  useEffect(() => { // title badge + browser notification on new matches
    const n = count.data?.count ?? 0;
    document.title = n ? `(${n}) rent · Paris` : "rent · Paris";
    if (n > lastCount.current && lastCount.current !== 0 && "Notification" in window && Notification.permission === "granted") {
      new Notification("rent: new match", { body: `${n} unread` });
    }
    lastCount.current = n;
  }, [count.data?.count]);
  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <button className="btn btn-icon" aria-label="Notifications" onClick={() => {
        setOpen((v) => !v);
        if ("Notification" in window && Notification.permission === "default") Notification.requestPermission();
      }}>
        <Bell size={17} />
        {(count.data?.count ?? 0) > 0 && <span className="nav-count" style={{ position: "absolute", top: -6, right: -6, margin: 0 }}>{count.data!.count}</span>}
      </button>
      {open && (
        <div className="card inbox">
          <div className="row" style={{ padding: "10px 14px" }}><b className="grow">Inbox</b><button className="btn btn-ghost btn-sm" onClick={() => readAll.mutate()}>Mark all read</button></div>
          {notes.data?.length === 0 && <div className="faint small" style={{ padding: 14 }}>Nothing yet.</div>}
          {notes.data?.map((n) => (
            <div key={n.id} className={`notif ${n.read_at ? "" : "unread"}`} onClick={() => {
              api.markRead(n.id).then(() => qc.invalidateQueries({ queryKey: ["unread"] }));
              setOpen(false);
              if (n.listing_id) nav(`/?listing=${n.listing_id}`);
            }}>
              <div className="grow">
                <div style={{ fontWeight: 600, fontSize: 13.5 }}>{n.title}</div>
                <div className="small muted" style={{ whiteSpace: "pre-line" }}>{n.body}</div>
                <div className="tiny" style={{ marginTop: 3 }}>{ago(n.created_at)}</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** "You're logged out of Leboncoin": the extension noticed, applications there wait for you. */
function ConnectionBanner() {
  const status = useQuery({ queryKey: ["status"], queryFn: api.status, refetchInterval: 15_000 });
  const conns = useQuery({ queryKey: ["connections"], queryFn: api.connections, refetchInterval: 60_000, enabled: !!status.data?.extension.paired });
  const out = (conns.data || []).filter((c) => c.status === "logged_out");
  if (!out.length) return null;
  return (
    <div className="banner-bad" role="status">
      <Unplug size={17} />
      <span className="grow">Logged out of {out.map((c, i) => <span key={c.platform}>{i > 0 && ", "}<a href={c.login_url || c.homepage} target="_blank" rel="noreferrer">{c.label}</a></span>)}: log in again in this browser so your applications can go out.</span>
      <Link to="/settings#extension" className="small">Details</Link>
    </div>
  );
}

function UserChip() {
  const me = useMe();
  const logout = useLogout();
  if (me.local) return null;
  return (
    <div className="user-chip">
      <span className="avatar">{(me.display_name || me.email)[0].toUpperCase()}</span>
      <b className="grow" title={me.email}>{me.display_name || me.email}</b>
      <button className="btn btn-ghost btn-icon btn-sm" title="Log out" aria-label="Log out" onClick={() => logout()}><LogOut size={15} /></button>
    </div>
  );
}

function StatusStrip() {
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ["status"], queryFn: api.status, refetchInterval: 15_000 });
  const toggle = useMutation({
    mutationFn: (paused: boolean) => api.patchSettings({ sending_paused: paused }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["status"] }); qc.invalidateQueries({ queryKey: ["settings"] }); },
  });
  const s = status.data;
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: api.profiles, refetchInterval: 60_000 });
  const auto = (profiles.data || []).filter((p) => p.active && p.sources.some((src) => p.apply_modes[src] === "auto"));
  return (
    <div className="row" style={{ justifyContent: "flex-end", marginBottom: 10, gap: 8 }}>
      <Link to="/searches" className={`pill auto-pill ${auto.length ? "pill-go" : ""}`}
        title={auto.length ? `These searches send by themselves: ${auto.map((p) => p.name).join(", ")}` : "No search sends by itself"}>
        <Zap size={12} /> {auto.length ? `Auto on: ${auto.length} search${auto.length > 1 ? "es" : ""}` : "Auto off"}</Link>
      <div className="status-strip">
        <span className={`pill ${s?.worker_alive ? "pill-ok" : "pill-bad"}`}><span className={`dot ${s?.worker_alive ? "dot-pulse" : ""}`} /> {s?.worker_alive ? "watching" : "worker off"}</span>
        <span className={`pill ${s?.ai_configured ? "pill-blue" : ""}`}>AI {s?.ai_configured ? "on" : "off"}</span>
        {s && <span className="pill">{s.counts.listings_24h} new / 24 h</span>}
        {s && <Link to="/settings#extension" className={`pill ${s.extension.paired ? (s.extension.online ? "pill-ok" : "pill-warn") : ""}`} title="rent browser extension">
          <Puzzle size={12} /> {s.extension.paired ? (s.extension.online ? "browser ready" : "browser offline") : "no extension"}</Link>}
      </div>
      <button className={`kill ${s?.sending_paused ? "paused" : ""}`} onClick={() => s && toggle.mutate(!s.sending_paused)}
        title="Global kill switch for every automatic and manual send">
        <span className="dot" /> {s?.sending_paused ? "SENDING PAUSED" : "sending on"}
      </button>
      <Inbox />
    </div>
  );
}

export default function App() {
  const me = useMe();
  const apps = useQuery({ queryKey: ["applications"], queryFn: () => api.applications(), refetchInterval: 30_000 });
  const todo = apps.data?.filter((a) => ["draft", "uncertain", "needs_user"].includes(a.status)).length || 0;
  const unreadMessages = useQuery({ queryKey: ["convUnread"], queryFn: api.conversationUnread, refetchInterval: 20_000 }).data?.count || 0;
  const badge = (to: string) => (to === "/applications" ? todo : to === "/messages" ? unreadMessages : 0);
  const nav = me.is_admin && !me.local ? [...NAV, { to: "/admin", label: "Admin", icon: Shield, end: false }] : NAV;
  return (
    <div className="app">
      <nav className="rail">
        <div className="brand">
          <div className="brand-mark">r</div>
          <div><div className="brand-name">rent</div><div className="brand-sub">Paris · chasse</div></div>
        </div>
        {nav.map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <Icon size={17} /> {label}
            {badge(to) > 0 && <span className="nav-count">{badge(to)}</span>}
          </NavLink>
        ))}
        <div className="rail-foot">
          <UserChip />
          <span>Watching Crous · Lokaviz · leboncoin · PAP · La Carte des Colocs</span>
          {me.local && <a href="/api/docs" target="_blank" rel="noreferrer">API docs ↗</a>}
        </div>
      </nav>
      <main className="main">
        <StatusStrip />
        <ConnectionBanner />
        <Routes>
          <Route path="/" element={<Feed />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/messages" element={<Messages />} />
          <Route path="/searches" element={<Searches />} />
          <Route path="/dossier" element={<Dossier />} />
          <Route path="/templates" element={<Templates />} />
          <Route path="/sources" element={<Sources />} />
          <Route path="/settings" element={<Settings />} />
          {me.is_admin && <Route path="/admin" element={<Admin />} />}
          <Route path="/reset" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <nav className="tabbar">
        {NAV.filter((n) => !["/templates", "/sources"].includes(n.to)).map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} className={({ isActive }) => (isActive ? "active" : "")}>
            <Icon size={19} /> {label === "Applications" ? "Apply" : label}
            {badge(to) > 0 && <span className="nav-count">{badge(to)}</span>}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
