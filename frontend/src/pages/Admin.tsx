import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { AlertTriangle, Search, Shield } from "lucide-react";
import { api } from "../api";
import { useMe } from "../auth";
import { ago, errMsg, useToast } from "../ui";
import AIProviders from "./AIProviders";

function Stat({ label, value }: { label: string; value: number | undefined }) {
  return <div className="card card-pad"><div className="tiny">{label}</div><div className="mono" style={{ fontSize: 24, fontWeight: 700 }}>{value ?? "…"}</div></div>;
}

export default function Admin() {
  const me = useMe();
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const overview = useQuery({ queryKey: ["adminOverview"], queryFn: api.adminOverview, refetchInterval: 60_000 });
  const users = useQuery({ queryKey: ["adminUsers", q], queryFn: () => api.adminUsers(q) });
  const appSettings = useQuery({ queryKey: ["adminSettings"], queryFn: api.adminSettings });
  const patchUser = useMutation({
    mutationFn: ({ id, ...b }: { id: number; is_active?: boolean; is_admin?: boolean }) => api.adminPatchUser(id, b),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["adminUsers"] }), onError: (e) => toast(errMsg(e), true),
  });
  const patchSettings = useMutation({ mutationFn: api.adminPatchSettings, onSuccess: () => qc.invalidateQueries({ queryKey: ["adminSettings"] }) });
  const o = overview.data;

  return (
    <>
      <div className="page-head"><div><h1 className="page-title">Admin</h1><p className="page-sub">Users, shared AI keys, server health. Crawlers are on the <Link to="/sources">Sources</Link> page.</p></div></div>
      <div className="stack">
        {o?.problems?.length ? (
          <div className="alert alert-bad"><AlertTriangle size={18} /><div><b>Server configuration</b><ul>{o.problems.map((p) => <li key={p}>{p}</li>)}</ul></div></div>
        ) : null}
        <div className="grid-4">
          <Stat label="Users" value={o?.users} />
          <Stat label="Active · 7 days" value={o?.active_7d} />
          <Stat label="Active searches" value={o?.searches} />
          <Stat label="Sent · 7 days" value={o?.applications_sent_7d} />
        </div>

        <div className="card card-pad stack">
          <div className="row"><h3 className="section-title" style={{ margin: 0 }}>Users</h3><span className="faint small">{users.data?.total ?? ""}</span><span className="grow" />
            <div className="row" style={{ gap: 6 }}><Search size={15} className="faint" /><input className="input" style={{ width: 220 }} placeholder="search e-mail" value={q} onChange={(e) => setQ(e.target.value)} /></div></div>
          <div className="stack" style={{ gap: 0 }}>
            {users.data?.items.map((u) => (
              <div key={u.id} className="list-item" style={{ padding: "9px 0", opacity: u.is_active ? 1 : 0.55 }}>
                <span className="avatar">{(u.display_name || u.email)[0].toUpperCase()}</span>
                <div className="grow"><b>{u.email}</b>{u.is_admin && <> <span className="pill pill-blue"><Shield size={11} /> admin</span></>}{!u.is_active && <> <span className="pill pill-bad">disabled</span></>}
                  <div className="small faint">joined {ago(u.created_at)} · last login {ago(u.last_login_at)} · {u.searches} searches · {u.sent} sent</div></div>
                {u.id !== me.id && (
                  <>
                    <button className="btn btn-ghost btn-sm" onClick={() => patchUser.mutate({ id: u.id, is_admin: !u.is_admin })}>{u.is_admin ? "Remove admin" : "Make admin"}</button>
                    <button className={`btn btn-sm ${u.is_active ? "btn-danger" : ""}`} onClick={() => (!u.is_active || confirm(`Disable ${u.email}? They're logged out everywhere.`)) && patchUser.mutate({ id: u.id, is_active: !u.is_active })}>{u.is_active ? "Disable" : "Enable"}</button>
                  </>
                )}
              </div>
            ))}
          </div>
        </div>

        <div className="card card-pad stack">
          <h3 className="section-title" style={{ margin: 0 }}>AI policy</h3>
          <label className="check"><input type="checkbox" checked={!!appSettings.data?.ai_only_on_matches} onChange={(e) => patchSettings.mutate({ ai_only_on_matches: e.target.checked })} /> Analyse only listings that match at least one user's search (saves tokens)</label>
        </div>
        <AIProviders scope="app" />
      </div>
    </>
  );
}
