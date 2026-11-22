import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, FlaskConical, KeyRound, Plus, RefreshCw, Sparkles, Trash2, Zap } from "lucide-react";
import { AIProvider, AIScope, api } from "../api";
import { ago, errMsg, Field, until, useToast } from "../ui";

const FREE_KINDS = ["groq", "gemini", "openrouter", "cerebras", "mistral", "ollama"];

function ModelSelect({ p, value, onChange }: { p: AIProvider; value: string; onChange: (v: string) => void }) {
  const ids = p.models.map((m) => m.id);
  return (
    <select className="select" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Auto{p.auto_model ? ` → ${p.auto_model}` : ""}</option>
      {value && !ids.includes(value) && <option value={value}>{value}</option>}
      {p.models.map((m) => (
        <option key={m.id} value={m.id}>{m.id}{m.free ? " · free" : ""}{m.json_schema === false ? " · no JSON mode" : ""}</option>
      ))}
    </select>
  );
}

function ProviderCard({ p, index, count, onMove, scope }: { p: AIProvider; index: number; count: number; onMove: (dir: -1 | 1) => void; scope: AIScope }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [draft, setDraft] = useState({ name: p.name, base_url: p.base_url, enabled: p.enabled, extract_model: p.extract_model, draft_model: p.draft_model });
  const [newKey, setNewKey] = useState("");
  useEffect(() => setDraft({ name: p.name, base_url: p.base_url, enabled: p.enabled, extract_model: p.extract_model, draft_model: p.draft_model }), [p]);
  const inv = () => { qc.invalidateQueries({ queryKey: ["aiProviders", scope] }); qc.invalidateQueries({ queryKey: ["status"] }); };
  const save = useMutation({
    mutationFn: (patch?: Partial<typeof draft>) => api.aiUpdate(p.id, { ...draft, ...patch, api_key: newKey || null }, scope),
    onSuccess: () => { inv(); setNewKey(""); toast("Saved"); }, onError: (e) => toast(errMsg(e), true),
  });
  const models = useMutation({ mutationFn: () => api.aiModels(p.id, scope), onSuccess: (x) => { inv(); toast(`${x.models.length} models`); }, onError: (e) => toast(errMsg(e), true) });
  const test = useMutation({
    mutationFn: () => api.aiTest(p.id, scope),
    onSuccess: (r) => { inv(); toast(`✓ ${r.model} answered in ${(r.ms / 1000).toFixed(1)} s`); },
    onError: (e) => { inv(); toast(errMsg(e), true); },
  });
  const reset = useMutation({ mutationFn: () => api.aiReset(p.id, scope), onSuccess: inv });
  const del = useMutation({ mutationFn: () => api.aiDelete(p.id, scope), onSuccess: inv });
  const custom = p.kind === "openai_compat" || p.kind === "ollama";

  return (
    <div className="card card-pad stack" style={{ opacity: draft.enabled ? 1 : 0.6 }}>
      <div className="row">
        <span className="roundel" style={{ width: 30, height: 30, fontSize: 12 }}>{index + 1}</span>
        <div className="grow">
          <div className="row" style={{ gap: 6 }}>
            <b>{p.name}</b>
            {FREE_KINDS.includes(p.kind) && <span className="pill pill-ok">free tier</span>}
            {p.cooling_until && <span className="pill pill-warn" title={p.last_error || ""}>cooling down · retry {until(p.cooling_until)}</span>}
            {!p.has_key && p.kind !== "ollama" && <span className="pill pill-bad">no key</span>}
          </div>
          <div className="small faint">{p.key_hint && <><KeyRound size={11} /> {p.key_hint} · </>}{p.calls} calls · {p.failures} failed · {(p.input_tokens + p.output_tokens).toLocaleString("fr-FR")} tokens{p.last_used_at ? ` · used ${ago(p.last_used_at)}` : ""}</div>
        </div>
        <button className="btn btn-ghost btn-icon btn-sm" disabled={index === 0} onClick={() => onMove(-1)} title="Try earlier"><ArrowUp size={15} /></button>
        <button className="btn btn-ghost btn-icon btn-sm" disabled={index === count - 1} onClick={() => onMove(1)} title="Try later"><ArrowDown size={15} /></button>
        <label className="check small"><input type="checkbox" checked={draft.enabled} onChange={(e) => { setDraft({ ...draft, enabled: e.target.checked }); save.mutate({ enabled: e.target.checked }); }} /> on</label>
      </div>
      <div className="grid-2">
        <Field label="Model for reading listings (many calls)" hint="Fast + cheap is fine"><ModelSelect p={p} value={draft.extract_model} onChange={(v) => setDraft({ ...draft, extract_model: v })} /></Field>
        <Field label="Model for writing messages (few calls)" hint="Pick the smartest one you have"><ModelSelect p={p} value={draft.draft_model} onChange={(v) => setDraft({ ...draft, draft_model: v })} /></Field>
        {custom && <Field label="Base URL" hint={p.default_base_url ? `default ${p.default_base_url}` : "…/v1"}><input className="input" value={draft.base_url} placeholder={p.default_base_url} onChange={(e) => setDraft({ ...draft, base_url: e.target.value })} /></Field>}
        <Field label="Replace API key"><input className="input" type="password" autoComplete="off" placeholder="leave empty to keep" value={newKey} onChange={(e) => setNewKey(e.target.value)} /></Field>
      </div>
      {p.last_error && <div className="alert alert-warn small"><div>{p.last_error.slice(0, 300)}</div></div>}
      <div className="row">
        <span className="small faint grow">{p.free}{p.signup && <> · <a href={p.signup} target="_blank" rel="noreferrer">get a key ↗</a></>}</span>
        {p.cooling_until && <button className="btn btn-ghost btn-sm" onClick={() => reset.mutate()}>Retry now</button>}
        <button className="btn btn-sm" disabled={models.isPending} onClick={() => models.mutate()}>{models.isPending ? <span className="spinner" /> : <RefreshCw size={13} />} Models</button>
        <button className="btn btn-sm" disabled={test.isPending} onClick={() => test.mutate()}>{test.isPending ? <span className="spinner" /> : <FlaskConical size={13} />} Test</button>
        <button className="btn btn-ghost btn-sm btn-danger" onClick={() => confirm(`Remove ${p.name}?`) && del.mutate()}><Trash2 size={14} /></button>
        <button className="btn btn-primary btn-sm" onClick={() => save.mutate(undefined)}>Save</button>
      </div>
    </div>
  );
}

/** scope "mine": your own keys (tried first for you). scope "app": the operator's keys shared by everyone (admins). */
export default function AIProviders({ scope = "mine", shared = [] }: { scope?: AIScope; shared?: string[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const providers = useQuery({ queryKey: ["aiProviders", scope], queryFn: () => api.aiProviders(scope), refetchInterval: 20_000 });
  const catalog = useQuery({ queryKey: ["aiCatalog"], queryFn: api.aiCatalog });
  const [key, setKey] = useState("");
  const [kind, setKind] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [detected, setDetected] = useState<string | null>(null);

  useEffect(() => {
    if (key.length < 6) { setDetected(null); return; }
    const t = setTimeout(() => api.aiDetect(key).then((r) => setDetected(r.kind)).catch(() => setDetected(null)), 250);
    return () => clearTimeout(t);
  }, [key]);

  const inv = () => { qc.invalidateQueries({ queryKey: ["aiProviders", scope] }); qc.invalidateQueries({ queryKey: ["status"] }); };
  const add = useMutation({
    mutationFn: () => api.aiCreate({ kind: kind || detected, api_key: key, base_url: baseUrl }, scope),
    onSuccess: (p) => { inv(); setKey(""); setKind(""); setBaseUrl(""); toast(`${p.name} added · ${p.models.length} models found`); },
    onError: (e) => toast(errMsg(e), true),
  });
  const reorder = useMutation({ mutationFn: (ids: number[]) => api.aiReorder(ids, scope), onSuccess: inv });
  const list = providers.data || [];
  const move = (i: number, dir: -1 | 1) => {
    const ids = list.map((p) => p.id);
    [ids[i], ids[i + dir]] = [ids[i + dir], ids[i]];
    reorder.mutate(ids);
  };
  const effectiveKind = kind || detected || "";
  const needsUrl = effectiveKind === "openai_compat";
  const needsKey = effectiveKind !== "ollama";

  return (
    <div className="stack">
      <div className="row"><h3 className="section-title" style={{ margin: 0 }}><Sparkles size={17} /> {scope === "app" ? "Shared AI providers (everyone)" : "Your AI providers"}</h3></div>
      <div className="small muted" style={{ marginTop: -6 }}>
        {scope === "app"
          ? <>Used to analyse every listing (once, for all users) and for the messages of users without their own key. Keys stay on the server, encrypted.</>
          : <>Optional: your own keys write <b>your</b> messages first (then the shared ones{shared.length ? <>: {shared.join(" → ")}</> : ""}). Keys are encrypted on the server and never shown again.</>}
        {" "}Tried in this order; when one is rate-limited (free tiers are) the next one answers.
        A good free setup: <b>Groq</b> or <b>Cerebras</b> first (fast), <b>Gemini</b> next, <b>OpenRouter :free</b> last. Put <b>Grok</b> where you like.
      </div>

      <form className="card card-pad stack" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
        <div className="grid-3">
          <Field label="API key" hint={detected ? `Looks like ${catalog.data?.[detected]?.label}` : "xai-… (Grok), gsk_… (Groq), AIza… (Gemini), sk-or-… (OpenRouter), csk-… (Cerebras)"}>
            <input className="input" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder="paste a key" />
          </Field>
          <Field label="Provider">
            <select className="select" value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">{detected ? `Auto: ${catalog.data?.[detected]?.label}` : "Detect from key…"}</option>
              {Object.entries(catalog.data || {}).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
            </select>
          </Field>
          {(needsUrl || effectiveKind === "ollama") ? (
            <Field label="Base URL"><input className="input" value={baseUrl} placeholder={catalog.data?.[effectiveKind]?.base_url || "http://host:port/v1"} onChange={(e) => setBaseUrl(e.target.value)} /></Field>
          ) : <Field label=" "><button className="btn btn-primary" disabled={add.isPending || (needsKey && !key) || !effectiveKind}>{add.isPending ? <span className="spinner" /> : <Plus size={15} />} Add provider</button></Field>}
        </div>
        {(needsUrl || effectiveKind === "ollama") && <div><button className="btn btn-primary" disabled={add.isPending || (needsUrl && !baseUrl)}><Plus size={15} /> Add provider</button></div>}
        <div className="row small" style={{ gap: 6 }}>
          <span className="faint">Free keys:</span>
          {["groq", "gemini", "openrouter", "cerebras", "mistral", "xai"].map((k) => catalog.data?.[k] && (
            <a key={k} className="pill" href={catalog.data[k].signup} target="_blank" rel="noreferrer" title={catalog.data[k].free}><Zap size={11} /> {catalog.data[k].label}</a>
          ))}
        </div>
      </form>

      {list.length === 0 && scope === "app" && <div className="alert alert-info"><Sparkles size={16} /><div>No shared provider yet: listing analysis is off for everyone. Everything else works.</div></div>}
      {list.map((p, i) => <ProviderCard key={p.id} p={p} index={i} count={list.length} scope={scope} onMove={(d) => move(i, d)} />)}
    </div>
  );
}
