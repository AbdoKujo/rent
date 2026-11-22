// Accounts: the login gate, login / register / forgot / reset screens, and useMe().
// In the local edition (RENT_MODE=local) /auth/me answers straight away: no screen at all.

import { createContext, FormEvent, ReactNode, useContext, useEffect, useState } from "react";
import { QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff } from "lucide-react";
import { api, ApiError, Me, onUnauthorized } from "./api";
import { errMsg } from "./ui";

const MeCtx = createContext<Me | null>(null);
export const useMe = () => useContext(MeCtx) as Me;

/** Switch account: drop every cached query of the previous one (but keep the "me" query the gate watches). */
function switchUser(qc: QueryClient, me: Me | null) {
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
  qc.setQueryData<Me | null>(["me"], me);
}

export function useLogout() {
  const qc = useQueryClient();
  return async () => {
    try { await api.logout(); } catch { /* already gone */ }
    switchUser(qc, null); // nothing of this account stays in memory
  };
}

export function AuthGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, retry: false, staleTime: 5 * 60_000, refetchOnWindowFocus: true });
  useEffect(() => { onUnauthorized(() => { switchUser(qc, null); }); }, [qc]);

  if (me.isPending) return <div className="auth-wrap"><span className="spinner" /></div>;
  const unauth = !me.data && (me.data === null || (me.error instanceof ApiError && me.error.status === 401));
  if (unauth) {
    return <AuthScreen onDone={(u) => switchUser(qc, u)} />;
  }
  if (!me.data) {
    return (
      <div className="auth-wrap">
        <div className="card card-pad stack auth-card">
          <b>Can't reach the rent server.</b>
          <div className="small muted">{errMsg(me.error)}</div>
          <button className="btn btn-primary" onClick={() => me.refetch()}>Try again</button>
        </div>
      </div>
    );
  }
  return <MeCtx.Provider value={me.data}>{children}</MeCtx.Provider>;
}

type Mode = "login" | "register" | "forgot" | "reset";

function PasswordInput({ value, onChange, autoComplete, placeholder }: {
  value: string; onChange: (v: string) => void; autoComplete: string; placeholder?: string;
}) {
  const [show, setShow] = useState(false);
  return (
    <div className="pw">
      <input className="input" type={show ? "text" : "password"} required minLength={autoComplete === "new-password" ? 10 : 1}
        autoComplete={autoComplete} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      <button type="button" className="btn btn-ghost btn-icon btn-sm" aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)}>
        {show ? <EyeOff size={15} /> : <Eye size={15} />}
      </button>
    </div>
  );
}

function AuthScreen({ onDone }: { onDone: (me: Me) => void }) {
  const config = useQuery({ queryKey: ["authConfig"], queryFn: api.authConfig, staleTime: Infinity });
  const resetToken = new URLSearchParams(window.location.search).get("token");
  const [mode, setMode] = useState<Mode>(window.location.pathname === "/reset" && resetToken ? "reset" : "login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);
  const cfg = config.data;

  const go = (m: Mode) => { setMode(m); setError(""); setInfo(""); };
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(""); setInfo("");
    try {
      if (mode === "login") onDone(await api.login(email, password));
      else if (mode === "register") onDone(await api.register(email, password, name));
      else if (mode === "forgot") { await api.forgot(email); setInfo("If an account exists for this e-mail, a reset link is on its way (valid 1 hour)."); }
      else if (mode === "reset" && resetToken) {
        const me = await api.reset(resetToken, password);
        window.history.replaceState(null, "", "/");
        onDone(me);
      }
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  }

  const title = { login: "Log in", register: "Create your account", forgot: "Forgot your password?", reset: "Choose a new password" }[mode];
  return (
    <div className="auth-wrap">
      <div className="auth-plaque" aria-hidden>
        <span className="auth-plaque-top">Paris · chasse au logement</span>
        <span className="auth-plaque-name">rent</span>
        <span className="auth-plaque-sub">Crous · Lokaviz · leboncoin · PAP · La Carte des Colocs</span>
      </div>
      <form className="card card-pad stack auth-card" onSubmit={submit}>
        <h1 className="auth-title">{title}</h1>
        {mode === "register" && <p className="small muted" style={{ margin: 0 }}>Your searches, dossier and applications are private to your account.</p>}
        {(mode === "login" || mode === "register" || mode === "forgot") && (
          <label className="field"><span>E-mail</span>
            <input className="input" type="email" required autoComplete="email" autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
        )}
        {mode === "register" && (
          <label className="field"><span>First name <em>(optional)</em></span>
            <input className="input" autoComplete="given-name" value={name} onChange={(e) => setName(e.target.value)} />
          </label>
        )}
        {mode !== "forgot" && (
          <label className="field"><span>{mode === "reset" ? "New password" : "Password"}</span>
            <PasswordInput value={password} onChange={setPassword} autoComplete={mode === "login" ? "current-password" : "new-password"}
              placeholder={mode === "login" ? "" : "10 characters or more"} />
          </label>
        )}
        {error && <div className="alert alert-bad small" role="alert"><div>{error}</div></div>}
        {info && <div className="alert alert-info small"><div>{info}</div></div>}
        <button className="btn btn-primary" disabled={busy}>{busy && <span className="spinner" />} {{ login: "Log in", register: "Create account", forgot: "Send reset link", reset: "Save and log in" }[mode]}</button>
        <div className="auth-links small">
          {mode === "login" && cfg?.allow_registration && <button type="button" className="linkish" onClick={() => go("register")}>Create an account</button>}
          {mode === "login" && cfg?.password_reset && <button type="button" className="linkish" onClick={() => go("forgot")}>Forgot password?</button>}
          {mode !== "login" && <button type="button" className="linkish" onClick={() => go("login")}>← Back to log in</button>}
        </div>
        {mode === "login" && cfg && !cfg.allow_registration && <div className="tiny faint">Registration is closed on this server: ask its admin for an account.</div>}
      </form>
    </div>
  );
}
