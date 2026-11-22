import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Copy, Eye, Plus, Trash2, X, Zap } from "lucide-react";
import CriteriaEditor, { countCriteria } from "./CriteriaEditor";
import { api, ApiError, ApplyMode, Preferences, Profile, ProfileDraft, ProfilePreview, Sector } from "../api";
import AreaPicker, { AreaValue } from "../map/AreaPicker";
import { ALL_SOURCES, ago, Chips, Drawer, Empty, errMsg, euro, Field, KIND_LABEL, ListInput, m2, NumInput, Seg, SOURCE_LABEL, SourceTag, useToast } from "../ui";

type Draft = ProfileDraft;

/** A new search has no "on match" choice yet: it must be made before saving. */
const blank = (prefs?: Preferences): Draft => ({
  name: "New search", kind: "solo_apartment", active: true, city: "Paris", postal_codes: [], communes: [], zones: [], sectors: [], bbox: null,
  max_rent: prefs?.default_budget ?? 900, max_rent_per_person: null, min_surface: null, min_rooms: null, min_bedrooms: null, people_count: 1,
  furnished: "any", move_in_by: null, min_lease_months: null, include_keywords: [], exclude_keywords: [], criteria: {},
  sources: [...ALL_SOURCES], source_overrides: {}, notify_min_score: 45, apply_modes: {},
  daily_apply_limit: 20, auto_min_score: 60, template_id: null, applicant_ids: [],
});

const OVERRIDE_HINT: Record<string, string> = {
  pap: "Paste a PAP search URL to use your own filters",
  leboncoin: "Paste a Leboncoin search URL (all its filters are kept)",
  lokaviz: "Paste a Lokaviz search URL (for another city)",
  lacartedescolocs: "Paste a city page URL, e.g. /colocations/fr/ile-de-france/paris",
  crous: "",
};
const MODES: { value: ApplyMode; label: string; cls?: string }[] = [
  { value: "off", label: "Alert", cls: "off" }, { value: "assisted", label: "Draft" }, { value: "auto", label: "Auto", cls: "go" },
];
const arr = (pc: string) => `${pc === "75116" ? "16" : pc.slice(3).replace(/^0/, "")}e`;
const autoOn = (p: { apply_modes: Record<string, ApplyMode>; sources: string[]; active: boolean }) =>
  (p.active ? p.sources.filter((s) => p.apply_modes[s] === "auto") : []);

/** Named groups of the search's areas with their own budget. Everything else uses the search budget. */
function SectorsEditor({ p, budget, onChange, stats }: {
  p: Draft; budget: number | null; onChange: (s: Sector[]) => void; stats?: ProfilePreview["sectors"];
}) {
  const areas: { kind: "postal_codes" | "communes" | "zones"; key: string; label: string }[] = [
    ...p.postal_codes.map((c) => ({ kind: "postal_codes" as const, key: c, label: c.startsWith("75") ? arr(c) : c })),
    ...(p.communes || []).map((c) => ({ kind: "communes" as const, key: c.code, label: c.name })),
    ...(p.zones || []).map((z) => ({ kind: "zones" as const, key: z.name, label: z.name })),
  ];
  const upd = (i: number, patch: Partial<Sector>) => onChange(p.sectors.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const share = (name: string | null) => {
    const st = stats?.find((x) => x.name === name);
    return st && st.total ? `${st.under} of ${st.total} recent listings there are within it` : null;
  };
  if (!areas.length) return null;
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="row">
        <div className="tiny grow">Budgets by sector</div>
        <button type="button" className="btn btn-sm" onClick={() => onChange([...p.sectors, { name: `Sector ${p.sectors.length + 1}`, budget: budget || 900, postal_codes: [], communes: [], zones: [] }])}>
          <Plus size={14} /> Add a sector</button>
      </div>
      <div className="small faint">Every area uses the search budget ({budget ? euro(budget) : "not set"}){share(null) ? `: ${share(null)}` : ""}. Group areas in a sector to give them another one. An area in two sectors gets the higher budget.</div>
      {p.sectors.map((s, i) => (
        <div key={i} className="sector">
          <div className="row">
            <input className="input grow" style={{ minWidth: 120 }} aria-label="Sector name" value={s.name} onChange={(e) => upd(i, { name: e.target.value })} />
            <div style={{ width: 110 }}><NumInput value={s.budget} onChange={(v) => upd(i, { budget: v ?? 0 })} placeholder="€" /></div>
            <span className="small muted">€ / month</span>
            <button type="button" className="btn btn-ghost btn-icon btn-sm" aria-label="Remove sector" onClick={() => onChange(p.sectors.filter((_, j) => j !== i))}><X size={14} /></button>
          </div>
          <div className="row" style={{ gap: 6 }}>
            {areas.map((a) => {
              const on = s[a.kind].includes(a.key);
              return <button key={`${a.kind}:${a.key}`} type="button" className={`chip ${on ? "on" : ""}`}
                onClick={() => upd(i, { [a.kind]: on ? s[a.kind].filter((x) => x !== a.key) : [...s[a.kind], a.key] })}>{a.label}</button>;
            })}
          </div>
          {share(s.name) && <div className="small faint">{share(s.name)}.</div>}
          {!s.postal_codes.length && !s.communes.length && !s.zones.length && <div className="small" style={{ color: "var(--amber)" }}>Pick the areas of this sector.</div>}
        </div>
      ))}
    </div>
  );
}

/** Before Auto is switched on (or widened): what it would have sent, and what is still in reach.
 *  Drawn on the page itself (a portal): inside the edit drawer, whose slide-in animation makes it the frame of
 *  "position: fixed" boxes, it opened at the top of the drawer, out of sight when you saved from lower down. */
function ArmDialog({ preview, isNew, widening, pending, onCancel, onConfirm }: {
  preview: ProfilePreview; isNew: boolean; widening: boolean; pending: boolean; onCancel: () => void; onConfirm: (ids: number[]) => void;
}) {
  const [ticked, setTicked] = useState<number[]>([]);
  const platforms = preview.auto.map((s) => SOURCE_LABEL[s]).join(", ");
  const line = (i: ProfilePreview["would_send"][number]) => (
    <><SourceTag source={i.source} /> <span className="grow">{i.title}</span> <span className="mono small">{euro(i.price)} · {m2(i.surface)}</span> <span className="small faint">{ago(i.first_seen_at)}</span></>
  );
  return createPortal(
    <div className="modal-back" onClick={onCancel}>
      <div className="card card-pad stack modal" role="dialog" aria-modal="true" aria-label="Confirm Auto" onClick={(e) => e.stopPropagation()}>
        <h3 className="section-title" style={{ margin: 0 }}><Zap size={17} /> {widening ? "Let Auto send more by itself?" : "Let this search send by itself?"}</h3>
        <div>{widening
          ? <>This change makes Auto on <b>{platforms}</b> cover more listings: each new one that matches gets your application without asking you, up to the daily limit.</>
          : <>Auto on <b>{platforms}</b>: every new listing that matches gets your application without asking you, up to the daily limit.</>}</div>
        <div className="alert alert-info"><Eye size={17} />
          <div>
            <b>{preview.would_send.length === 0 ? "In the last 7 days it would have sent nothing." : `In the last 7 days it would have sent to ${preview.would_send.length}${preview.would_send.length >= 60 ? "+" : ""} listing${preview.would_send.length > 1 ? "s" : ""}.`}</b>
            <div className="small">{preview.matches} matches in 14 days, {preview.verify} to verify (those become drafts, never sent by themselves), {preview.nearly} nearly.
              {!isNew && preview.added > 0 ? ` This change adds ${preview.added} recent listing${preview.added > 1 ? "s" : ""} to what Auto covers.` : ""}</div>
          </div>
        </div>
        {preview.would_send.length > 0 && (
          <div className="arm-list">{preview.would_send.slice(0, 12).map((i) => <div key={i.id} className="arm-row">{line(i)}</div>)}
            {preview.would_send.length > 12 && <div className="small faint">and {preview.would_send.length - 12} more</div>}</div>
        )}
        <div className="small"><b>Auto starts now.</b> Listings already seen are not contacted{preview.catch_up.length ? ", unless you tick them here:" : "."}</div>
        {preview.catch_up.length > 0 && (
          <div className="arm-list">
            {preview.catch_up.map((i) => (
              <label key={i.id} className="arm-row check">
                <input type="checkbox" checked={ticked.includes(i.id)} onChange={(e) => setTicked(e.target.checked ? [...ticked, i.id] : ticked.filter((x) => x !== i.id))} />
                {line(i)}
              </label>
            ))}
          </div>
        )}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button className="btn" onClick={onCancel}>Cancel</button>
          <button className="btn btn-go" disabled={pending} onClick={() => onConfirm(ticked)}>
            {pending ? <span className="spinner" /> : <Zap size={15} />} {widening ? "Save" : "Turn Auto on"}{ticked.length ? ` and contact ${ticked.length}` : ""}</button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

function Editor({ initial, id, armedAt, prefs, onClose, onOpen }: {
  initial: Draft; id: number | null; armedAt?: string | null; prefs: Preferences | undefined; onClose: () => void; onOpen: (p: Profile) => void;
}) {
  const [p, setP] = useState<Draft>(initial);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setP((x) => ({ ...x, [k]: v }));
  const qc = useQueryClient();
  const toast = useToast();
  const templates = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const applicants = useQuery({ queryKey: ["applicants"], queryFn: api.applicants });
  const [preview, setPreview] = useState<ProfilePreview | null>(null);
  const [arming, setArming] = useState<ProfilePreview | null>(null);
  const lastPreview = useRef<ProfilePreview | null>(null);
  const done = () => { qc.invalidateQueries({ queryKey: ["profiles"] }); qc.invalidateQueries({ queryKey: ["listings"] }); };
  const save = useMutation({
    mutationFn: (extra: { confirm_auto?: boolean; catch_up_ids?: number[] }) => (id ? api.updateProfile(id, { ...p, ...extra }) : api.createProfile({ ...p, ...extra })),
    onSuccess: () => { done(); toast("Search saved"); onClose(); },
    onError: (e, extra) => {
      // the server judged that Auto covers more than the check before saving saw: ask, never fail silently
      if (e instanceof ApiError && e.status === 409 && !extra.confirm_auto && lastPreview.current) { setArming(lastPreview.current); return; }
      toast(errMsg(e), true);
    },
  });
  const check = useMutation({
    mutationFn: () => api.previewProfile(p, id),
    onError: (e) => toast(errMsg(e), true),
  });
  const del = useMutation({ mutationFn: () => api.deleteProfile(id!), onSuccess: () => { done(); onClose(); } });
  const dup = useMutation({
    mutationFn: () => api.duplicateProfile(id!),
    onSuccess: (copy) => { done(); toast("Copy created. It sends nothing until you choose."); onOpen(copy); },
    onError: (e) => toast(errMsg(e), true),
  });
  const isColoc = p.kind === "room_in_coloc";
  const isGroup = p.kind === "group_apartment";
  const budget = isColoc ? p.max_rent_per_person ?? p.max_rent : p.max_rent;
  const [more, setMore] = useState(countCriteria(initial.criteria) > 0);
  const nCrit = countCriteria(p.criteria) + (p.min_lease_months ? 1 : 0) + p.exclude_keywords.length;
  const undecided = p.sources.filter((s) => !p.apply_modes[s]);
  const modes = new Set(p.sources.map((s) => p.apply_modes[s]));
  const main = modes.size === 1 ? [...modes][0] : undefined;
  const auto = autoOn(p);

  // Save: the server refuses Auto without a confirmation, so look first and ask when it is needed
  const trySave = async () => {
    if (undecided.length) { toast("Choose what this search does on a match: Alert, Draft or Auto.", true); return; }
    const pv = await check.mutateAsync().catch(() => null);
    if (!pv) return;
    setPreview(pv);
    lastPreview.current = pv;
    if (pv.needs_confirm) setArming(pv); else save.mutate({});
  };
  const busy = save.isPending || check.isPending;

  const onArea = (v: AreaValue) => {
    // a renamed zone keeps its sector; a new zone when the search has no budget asks for one
    let sectors = p.sectors;
    if (v.zones.length === p.zones.length) {
      const renamed = new Map(p.zones.map((z, i) => [z.name, v.zones[i].name]));
      sectors = sectors.map((s) => ({ ...s, zones: s.zones.map((n) => renamed.get(n) ?? n) }));
    } else if (v.zones.length > p.zones.length && !budget) {
      const zone = v.zones[v.zones.length - 1];
      const answer = Number(window.prompt(`Budget for “${zone.name}” (€ per month)? This search has no budget yet.`) || 0);
      if (answer > 0) sectors = [...sectors, { name: zone.name, budget: Math.round(answer), postal_codes: [], communes: [], zones: [zone.name] }];
    }
    setP((x) => ({ ...x, postal_codes: v.postal_codes, communes: v.communes, zones: v.zones, bbox: v.bbox, sectors }));
  };

  return (
    <Drawer onClose={onClose} title={id ? `Edit · ${initial.name}` : "New search"}
      actions={<button className="btn btn-primary btn-sm" disabled={busy} onClick={trySave}>{busy ? <span className="spinner" /> : "Save"}</button>}>
      <div className="grid-2">
        <Field label="Name"><input className="input" value={p.name} onChange={(e) => set("name", e.target.value)} /></Field>
        <Field label="Active" hint={p.active ? undefined : "paused: nothing is matched or sent, queued sends come back as drafts"}>
          <label className="check"><input type="checkbox" checked={p.active} onChange={(e) => set("active", e.target.checked)} /> watching</label></Field>
      </div>
      <Field label="What are you looking for?">
        <Seg value={p.kind} onChange={(v) => set("kind", v)} options={Object.entries(KIND_LABEL).map(([value, label]) => ({ value: value as Draft["kind"], label }))} />
      </Field>

      <div className="card card-pad stack">
        <div className="tiny">Budget & size: requirements, never traded</div>
        <div className="grid-3">
          {isColoc ? (
            <Field label="Max rent per person (€, CC)"><NumInput value={p.max_rent_per_person} onChange={(v) => set("max_rent_per_person", v)} /></Field>
          ) : (
            <Field label={isGroup ? "Max total rent (€, CC)" : "Max rent (€, charges incl.)"}><NumInput value={p.max_rent} onChange={(v) => set("max_rent", v)} /></Field>
          )}
          {!isColoc && <Field label="Min surface (m²)"><NumInput value={p.min_surface} onChange={(v) => set("min_surface", v)} /></Field>}
          {isGroup && <Field label="People"><NumInput value={p.people_count} onChange={(v) => set("people_count", v || 1)} /></Field>}
          {isGroup && <Field label="Min bedrooms"><NumInput value={p.min_bedrooms} onChange={(v) => set("min_bedrooms", v)} /></Field>}
          {!isColoc && !isGroup && <Field label="Min rooms"><NumInput value={p.min_rooms} onChange={(v) => set("min_rooms", v)} /></Field>}
          <Field label="Furnished"><Seg value={p.furnished} onChange={(v) => set("furnished", v)} options={[{ value: "any", label: "Any" }, { value: "yes", label: "Yes" }, { value: "no", label: "No" }]} /></Field>
          <Field label="Move in by"><input className="input" type="date" value={p.move_in_by || ""} onChange={(e) => set("move_in_by", e.target.value || null)} /></Field>
        </div>
        <div className="small faint">A listing up to 5 % over budget, 1 m² short or 300 m outside your areas is kept apart under “Nearly”: never alerted, never sent.</div>
      </div>

      <div className="card card-pad stack">
        <div className="tiny">Where: click arrondissements and cities, or draw your own zone</div>
        <AreaPicker value={{ postal_codes: p.postal_codes, communes: p.communes || [], zones: p.zones || [], bbox: p.bbox }} onChange={onArea} />
        {(p.communes || []).some((c) => !c.postal_codes.some((pc) => pc.startsWith("75"))) && (
          <div className="small faint">Outside Paris: Crous, Leboncoin and La Carte des Colocs search your cities directly. PAP and Lokaviz stay on Paris unless you paste one of their search URLs below.</div>
        )}
        <SectorsEditor p={p} budget={budget} onChange={(s) => set("sectors", s)} stats={preview?.sectors} />
      </div>

      <div className="card card-pad stack">
        <button type="button" className="row crit-toggle" onClick={() => setMore(!more)}>
          <span className="tiny grow" style={{ textAlign: "left" }}>I want, I don't want: money, type, lease, features, sublets, short stays…</span>
          {nCrit > 0 && <span className="pill pill-blue">{nCrit} set here</span>}
          <ChevronDown size={16} style={{ transform: more ? "rotate(180deg)" : "none", transition: "transform .15s" }} />
        </button>
        {!more && <div className="small faint">Leaves out: {Object.keys((p.criteria.custom || []).includes("exclude") ? p.criteria.exclude || {} : prefs?.exclude || {}).length || "no"} kind(s) of listings{(p.criteria.custom || []).includes("exclude") ? "" : " (My preferences)"}.</div>}
        {more && (
          <CriteriaEditor value={p.criteria || {}} onChange={(c) => set("criteria", c)} kind={p.kind} prefs={prefs}
            minLease={p.min_lease_months} onMinLease={(v) => set("min_lease_months", v)}
            excludeKeywords={p.exclude_keywords} onExcludeKeywords={(v) => set("exclude_keywords", v)} />
        )}
        <Field label="Nice if the text mentions" hint="comma separated, e.g. balcon, métro, calme: counts in the comfort score"><ListInput value={p.include_keywords} onChange={(v) => set("include_keywords", v)} /></Field>
      </div>

      <div className={`card card-pad stack ${undecided.length ? "needs-choice" : ""}`}>
        <div className="tiny">When a listing matches</div>
        <div className="row">
          <Seg value={(main || "") as ApplyMode} onChange={(v) => set("apply_modes", Object.fromEntries(p.sources.map((s) => [s, v])))} options={MODES} />
          <span className="small muted grow">{undecided.length ? "Choose one: this search does nothing until you do." : main ? "the same on every platform" : "set per platform below"}</span>
        </div>
        <div className="small faint"><b>Alert</b>: notify only. <b>Draft</b>: prepare a personalised message for you to approve. <b>Auto</b>: send by itself, for this search only, after you confirm. Auto never sends a listing marked “to verify” or under its score: those become drafts.</div>
        {auto.length > 0 && id && armedAt && <div className="small" style={{ color: "var(--metro)" }}><Zap size={12} /> Auto has been on since {new Date(armedAt).toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}: it covers listings that arrived after that.</div>}
        <Chips values={p.sources} options={ALL_SOURCES} labels={SOURCE_LABEL} onChange={(v) => set("sources", v)} />
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Platform</th><th>On match</th><th>Custom search URL</th></tr></thead>
            <tbody>
              {p.sources.map((s) => (
                <tr key={s}>
                  <td><SourceTag source={s} /></td>
                  <td><Seg value={(p.apply_modes[s] || "") as ApplyMode} onChange={(v) => set("apply_modes", { ...p.apply_modes, [s]: v })} options={MODES} /></td>
                  <td>{s !== "crous" ? (
                    <input className="input" placeholder={OVERRIDE_HINT[s]} value={p.source_overrides[s]?.url || p.source_overrides[s]?.path || ""}
                      onChange={(e) => set("source_overrides", { ...p.source_overrides, [s]: e.target.value ? { url: e.target.value } : {} })} />
                  ) : <span className="faint small">Paris bounding box</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="grid-4">
          <Field label="Notify from score" hint="0 to 100"><NumInput value={p.notify_min_score} onChange={(v) => set("notify_min_score", v ?? 0)} /></Field>
          <Field label="Auto from score" hint="below it: a draft"><NumInput value={p.auto_min_score} onChange={(v) => set("auto_min_score", Math.max(0, Math.min(100, v ?? 0)))} /></Field>
          <Field label="Max auto-sends / day"><NumInput value={p.daily_apply_limit} onChange={(v) => set("daily_apply_limit", v ?? 0)} /></Field>
          <Field label="Message template">
            <select className="select" value={p.template_id ?? ""} onChange={(e) => set("template_id", e.target.value ? Number(e.target.value) : null)}>
              <option value="">Automatic (by search type)</option>
              {templates.data?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </Field>
        </div>
        {(applicants.data?.length || 0) > 1 && (
          <Field label="Who applies" hint="for group searches pick everyone">
            <Chips values={p.applicant_ids.map(String)} options={(applicants.data || []).map((a) => String(a.id))}
              labels={Object.fromEntries((applicants.data || []).map((a) => [String(a.id), a.first_name || `#${a.id}`]))}
              onChange={(v) => set("applicant_ids", v.map(Number))} />
          </Field>
        )}
      </div>

      <div className="card card-pad stack">
        <div className="row">
          <div className="tiny grow">Check before saving</div>
          <button type="button" className="btn btn-sm" disabled={check.isPending} onClick={() => check.mutate(undefined, { onSuccess: setPreview })}>
            {check.isPending ? <span className="spinner" /> : <Eye size={14} />} Preview matches</button>
        </div>
        {preview ? (
          <div><b>{preview.matches} matches</b> in the last 14 days, {preview.verify} to verify, {preview.nearly} nearly.
            {preview.auto.length > 0 && <span className="small muted"> Auto would have sent to {preview.would_send.length}{preview.would_send.length >= 60 ? "+" : ""} in 7 days.</span>}</div>
        ) : <div className="small faint">See how many recent listings this search matches, and what its Auto would send, without saving anything.</div>}
      </div>

      {id && (
        <div className="row">
          <button className="btn" disabled={dup.isPending} onClick={() => dup.mutate()}><Copy size={15} /> Duplicate</button>
          <span className="small faint grow">The copy starts on Alert: it sends nothing until you choose.</span>
          <button className="btn btn-danger btn-ghost" onClick={() => confirm("Delete this search? What it queued and no browser took yet comes back as drafts. Sent applications and conversations stay.") && del.mutate()}><Trash2 size={15} /> Delete search</button>
        </div>
      )}
      {arming && <ArmDialog preview={arming} isNew={!id} widening={!!id && !!armedAt} pending={save.isPending} onCancel={() => setArming(null)}
        onConfirm={(ids) => save.mutate({ confirm_auto: true, catch_up_ids: ids })} />}
    </Drawer>
  );
}

export default function Searches() {
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: api.profiles });
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const prefs = settings.data?.preferences as Preferences | undefined;
  const [editing, setEditing] = useState<{ id: number | null; draft: Draft; armedAt?: string | null } | null>(null);
  const open = (p: Profile) => { const { id, stats, auto_armed_at, ...d } = p; void stats; setEditing({ id, draft: d, armedAt: auto_armed_at }); };
  return (
    <>
      <div className="page-head">
        <div><h1 className="page-title">Searches</h1><p className="page-sub">One per situation: a room in a coloc, a flat for you, a flat for the group. Each one decides by itself whether it sends.</p></div>
        <div className="page-actions"><button className="btn btn-primary" onClick={() => setEditing({ id: null, draft: blank(prefs) })}><Plus size={15} /> New search</button></div>
      </div>
      {profiles.data?.length === 0 && <Empty title="No search yet">Create your first search to start matching listings.</Empty>}
      <div className="sources">
        {profiles.data?.map((p) => {
          const on = (mode: string) => p.sources.filter((s) => p.apply_modes[s] === mode).map((s) => SOURCE_LABEL[s]);
          const auto = autoOn(p);
          const paris = p.postal_codes.filter((x) => x.startsWith("750") && x !== "75116");
          return (
            <article key={p.id} className="card card-pad lcard" style={{ cursor: "pointer" }} onClick={() => open(p)}>
              <div className="row">
                <span className={`pill ${p.active ? "pill-ok" : ""}`}><span className={`dot ${p.active ? "dot-pulse" : ""}`} /> {p.active ? "watching" : "paused"}</span>
                <span className="pill">{KIND_LABEL[p.kind]}</span>
                {auto.length > 0 && <span className="pill pill-go"><Zap size={12} /> Auto on</span>}
              </div>
              <h3 className="section-title" style={{ margin: "8px 0 2px" }}>{p.name}</h3>
              <div className="mono" style={{ fontSize: 18 }}>≤ {p.kind === "room_in_coloc" ? p.max_rent_per_person ?? p.max_rent : p.max_rent} €{p.min_surface ? ` · ≥ ${p.min_surface} m²` : ""}
                {(p.sectors || []).length > 0 && <span className="small faint"> · {p.sectors.map((s) => `${s.name} ${s.budget} €`).join(", ")}</span>}</div>
              <div className="small muted">{[
                paris.length ? paris.map((x) => x.slice(3).replace(/^0/, "")).join(", ") + "e" : "",
                (p.communes || []).length ? (p.communes || []).slice(0, 3).map((c) => c.name).join(", ") + ((p.communes || []).length > 3 ? ` +${(p.communes || []).length - 3}` : "") : "",
                (p.zones || []).length ? `${(p.zones || []).length} zone${(p.zones || []).length > 1 ? "s" : ""}` : "",
              ].filter(Boolean).join(" · ") || "all of Paris"}</div>
              <div className="small muted">{p.stats?.matches ?? 0} matches{p.stats?.verify ? ` · ${p.stats.verify} to verify` : ""}{p.stats?.nearly ? ` · ${p.stats.nearly} nearly` : ""}</div>
              <div className="row" style={{ gap: 4 }}>{p.sources.map((s) => <SourceTag key={s} source={s} />)}</div>
              <div className="small faint">{
                !p.active ? "Paused: sends nothing"
                  : auto.length ? `Sends by itself on ${auto.map((s) => SOURCE_LABEL[s]).join(", ")}, from score ${p.auto_min_score}, up to ${p.daily_apply_limit} a day`
                    : on("assisted").length ? `Prepares drafts on ${on("assisted").join(", ")}: sends nothing by itself` : "Alerts only: sends nothing"}</div>
            </article>
          );
        })}
      </div>
      {editing && <Editor key={editing.id ?? "new"} id={editing.id} initial={editing.draft} armedAt={editing.armedAt} prefs={prefs}
        onClose={() => setEditing(null)} onOpen={open} />}
    </>
  );
}
