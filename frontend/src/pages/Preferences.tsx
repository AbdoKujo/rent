// "My preferences": set once, used by every search, never sent to a landlord.
// Facts (who I am, my places, how I move) and what matters (priorities, what I don't want, features).

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, MapPin, Pencil, Plus, Star, Trash2 } from "lucide-react";
import { api, Band, Identity, Place, PlaceInput, Preferences as Prefs, Travel } from "../api";
import { errMsg, Field, NumInput, Seg, useToast } from "../ui";
import { ExclusionList, FeaturePicker, PriorityOrder } from "./prefsUi";

const BANDS: { value: Band; label: string }[] = [
  { value: "day", label: "By day" }, { value: "evening", label: "Evening" }, { value: "night", label: "After the last metro" },
];
const BAND_TEXT: Record<Band, string> = { day: "by day", evening: "in the evening", night: "back after the last metro" };
const BLANK_PLACE: PlaceInput = { name: "", address: "", visits_per_week: 5, band: "day", favorite: false, max_minutes: null };

function PlaceForm({ value, onChange, onSubmit, pending, submit }: {
  value: PlaceInput; onChange: (v: PlaceInput) => void; onSubmit: () => void; pending: boolean; submit: string;
}) {
  const set = <K extends keyof PlaceInput>(k: K, v: PlaceInput[K]) => onChange({ ...value, [k]: v });
  return (
    <form className="stack" style={{ gap: 10 }} onSubmit={(e) => { e.preventDefault(); onSubmit(); }}>
      <div className="grid-3">
        <Field label="Name"><input className="input" placeholder="Fac" value={value.name} onChange={(e) => set("name", e.target.value)} /></Field>
        <Field label="Address"><input className="input" placeholder="17 rue de la Sorbonne, 75005 Paris" value={value.address} onChange={(e) => set("address", e.target.value)} /></Field>
        <Field label="Visits per week" hint="each visit counts as a return trip"><NumInput value={value.visits_per_week} step={0.5} onChange={(v) => set("visits_per_week", v && v > 0 ? v : 1)} /></Field>
      </div>
      <div className="row">
        <span className="small muted">When</span>
        <Seg value={value.band} onChange={(v) => set("band", v)} options={BANDS} />
        <label className="check small"><input type="checkbox" checked={value.favorite} onChange={(e) => onChange({ ...value, favorite: e.target.checked, max_minutes: e.target.checked ? value.max_minutes : null })} /> Favourite</label>
        {value.favorite && <><span className="small muted">Never more than</span><div style={{ width: 80 }}><NumInput value={value.max_minutes} onChange={(v) => set("max_minutes", v)} placeholder="min" /></div><span className="small muted">minutes (optional)</span></>}
        <span className="grow" />
        <button className="btn btn-primary btn-sm" disabled={!value.name || !value.address || pending}>{pending ? <span className="spinner" /> : <Plus size={14} />} {submit}</button>
      </div>
    </form>
  );
}

function Places() {
  const qc = useQueryClient();
  const toast = useToast();
  const places = useQuery({ queryKey: ["places"], queryFn: api.places });
  const [form, setForm] = useState<PlaceInput>(BLANK_PLACE);
  const [editing, setEditing] = useState<{ id: number; value: PlaceInput } | null>(null);
  const inv = () => { qc.invalidateQueries({ queryKey: ["places"] }); qc.invalidateQueries({ queryKey: ["listings"] }); qc.invalidateQueries({ queryKey: ["listing"] }); };
  const add = useMutation({
    mutationFn: () => api.createPlace(form),
    onSuccess: (p) => { inv(); setForm(BLANK_PLACE); toast(`Found: ${p.resolved || p.address}`); },
    onError: (e) => toast(errMsg(e), true),
  });
  const upd = useMutation({
    mutationFn: () => api.updatePlace(editing!.id, editing!.value),
    onSuccess: () => { inv(); setEditing(null); toast("Place saved. Travel times are being computed again."); },
    onError: (e) => toast(errMsg(e), true),
  });
  const del = useMutation({ mutationFn: (id: number) => api.deletePlace(id), onSuccess: inv });
  const edit = (p: Place) => setEditing({ id: p.id, value: { name: p.name, address: p.address, visits_per_week: p.visits_per_week, band: p.band, favorite: p.favorite, max_minutes: p.max_minutes } });
  const full = (places.data?.length || 0) >= 6;
  return (
    <div className="card card-pad stack">
      <h3 className="section-title" style={{ margin: 0 }}><MapPin size={17} /> Places I go</h3>
      <div className="small muted" style={{ marginTop: -6 }}>School, work, a partner, a bar job you leave at 2 am. Every match gets its best journey to each, at the time you really travel, and the hours of travel a week. The more often you go, the more it weighs in the score. A favourite is shown first and can set a maximum.</div>
      {places.data?.map((p) => (editing?.id === p.id ? (
        <div key={p.id} className="sector"><PlaceForm value={editing.value} onChange={(v) => setEditing({ id: p.id, value: v })} onSubmit={() => upd.mutate()} pending={upd.isPending} submit="Save" />
          <div><button className="btn btn-ghost btn-sm" onClick={() => setEditing(null)}>Cancel</button></div></div>
      ) : (
        <div key={p.id} className="list-item">
          {p.favorite ? <Star size={17} fill="var(--amber)" color="var(--amber)" /> : <MapPin size={17} />}
          <div className="grow"><div style={{ fontWeight: 600 }}>{p.name}</div>
            <div className="small faint">{p.address} · {p.visits_per_week} time{p.visits_per_week === 1 ? "" : "s"} a week, {BAND_TEXT[p.band]}{p.max_minutes ? ` · never more than ${p.max_minutes} min` : ""}</div></div>
          <button className="btn btn-ghost btn-sm" aria-label="Edit" onClick={() => edit(p)}><Pencil size={14} /></button>
          <button className="btn btn-ghost btn-sm btn-danger" aria-label="Delete" onClick={() => del.mutate(p.id)}><Trash2 size={14} /></button>
        </div>
      )))}
      {full ? <div className="small faint">Six places at most.</div>
        : <PlaceForm value={form} onChange={setForm} onSubmit={() => add.mutate()} pending={add.isPending} submit="Add" />}
    </div>
  );
}

export default function Preferences() {
  const qc = useQueryClient();
  const toast = useToast();
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const status = useQuery({ queryKey: ["status"], queryFn: api.status });
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: api.profiles });
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [travel, setTravel] = useState<Travel | null>(null);
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [dirty, setDirty] = useState(false);
  useEffect(() => { // filled once from the server, never re-seeded on a refetch
    if (settings.data && !identity) {
      setIdentity(settings.data.identity); setTravel(settings.data.travel); setPrefs(settings.data.preferences);
    }
  }, [settings.data, identity]);
  const save = useMutation({
    mutationFn: () => api.patchSettings({ identity, travel, preferences: prefs }),
    onSuccess: (out) => {
      setDirty(false);
      ["settings", "listings", "listing", "profiles"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      toast(out.rearmed?.length
        ? `Saved. ${out.rearmed.join(", ")}: Auto now covers more listings, so it starts again from now. Nothing already seen is sent.`
        : "Saved. Your matches are ranked again, nothing is sent.");
    },
    onError: (e) => toast(errMsg(e), true),
  });
  if (!identity || !travel || !prefs) return <div className="skeleton" style={{ height: 300 }} />;
  const touch = <T,>(setter: (v: T) => void) => (v: T) => { setter(v); setDirty(true); };
  const setI = touch<Identity>(setIdentity), setT = touch<Travel>(setTravel), setP = touch<Prefs>(setPrefs);
  const followers = (profiles.data || []).filter((p) => p.active && Object.values(p.apply_modes).includes("auto") && !(p.criteria.custom || []).includes("exclude"));
  const trySave = () => {
    const before: Record<string, boolean> = settings.data?.preferences?.exclude || {};
    const dropped = Object.keys(before).filter((k) => !prefs.exclude[k]);
    if (dropped.length && followers.length && !confirm(
      `${followers.map((p) => p.name).join(", ")} send${followers.length > 1 ? "" : "s"} by itself and follows these preferences. `
      + "It will now also match listings you were leaving out. Nothing already seen is sent, only what arrives from now. Continue?")) return;
    save.mutate();
  };

  return (
    <div className="stack">
      <div className="alert alert-info small"><Lock size={16} /><div><b>Never sent to anyone.</b> These preferences only choose and rank listings for you. Every search follows them unless it says otherwise. Changing them ranks your matches again without any alert and without sending anything.</div></div>

      <div className="card card-pad stack">
        <h3 className="section-title" style={{ margin: 0 }}>Who I am</h3>
        <div className="small muted" style={{ marginTop: -6 }}>Only used to leave out listings reserved for someone else (“filles uniquement”, “jeunes actifs uniquement”).</div>
        <div className="grid-3">
          <Field label="I am"><Seg value={identity.gender} onChange={(v) => setI({ ...identity, gender: v })} options={[{ value: "any", label: "Not said" }, { value: "female", label: "A woman" }, { value: "male", label: "A man" }]} /></Field>
          <Field label="Situation"><Seg value={identity.status} onChange={(v) => setI({ ...identity, status: v })} options={[{ value: "any", label: "Not said" }, { value: "student", label: "Student" }, { value: "employee", label: "Working" }]} /></Field>
          <Field label="Age"><NumInput value={identity.age} onChange={(v) => setI({ ...identity, age: v })} /></Field>
        </div>
      </div>

      <Places />

      <div className="card card-pad stack">
        <h3 className="section-title" style={{ margin: 0 }}>How I move</h3>
        <div className="row">
          <label className="check"><input type="checkbox" checked={travel.bike} onChange={(e) => setT({ ...travel, bike: e.target.checked })} /> I cycle (my bike or Vélib)</label>
          {travel.bike && <label className="check"><input type="checkbox" checked={travel.bike_night} onChange={(e) => setT({ ...travel, bike_night: e.target.checked })} /> also at night</label>}
          <span className="small muted">I walk up to</span>
          <div style={{ width: 80 }}><NumInput value={travel.walk_max} onChange={(v) => setT({ ...travel, walk_max: v ?? 0 })} /></div>
          <span className="small muted">minutes</span>
        </div>
        <div className="small faint">For each place rent keeps the fastest journey among the ways you accept: public transport, bike, on foot.
          {status.data && !status.data.prim_configured ? " Public transport times are estimates (≈) until you add a free Île-de-France Mobilités key in Settings; bike and walking times don't need one." : " Public transport uses real timetables, night buses included."}</div>
      </div>

      <div className="card card-pad stack">
        <h3 className="section-title" style={{ margin: 0 }}>What matters most</h3>
        <div className="small muted" style={{ marginTop: -6 }}>The match score is made of three parts. Put them in your order: the first counts for half. Requirements (budget, areas, what you don't want) are never traded for points.</div>
        <PriorityOrder value={prefs.priorities} onChange={(v) => setP({ ...prefs, priorities: v })} />
      </div>

      <div className="card card-pad stack">
        <h3 className="section-title" style={{ margin: 0 }}>I don't want</h3>
        <ExclusionList value={prefs.exclude} onChange={(v) => setP({ ...prefs, exclude: v })} />
        <div className="small faint">Confirmed: hidden. Only a hint: kept, marked “to verify”, never sent by itself. No information never hides a listing.</div>
        <div className="row"><span className="feat avoid small">avoid</span><span className="small faint">skipped when the listing mentions it</span></div>
        <FeaturePicker mode="avoid" value={prefs.features} onChange={(v) => setP({ ...prefs, features: v })} />
      </div>

      <div className="card card-pad stack">
        <h3 className="section-title" style={{ margin: 0 }}>I want</h3>
        <div className="row"><span className="feat must small">must have</span><span className="feat nice small">nice to have</span><span className="small faint">click once or twice</span></div>
        <FeaturePicker mode="want" value={prefs.features} onChange={(v) => setP({ ...prefs, features: v })} />
        <div className="grid-3">
          <Field label="Usual budget (€ / month)" hint="prefilled in a new search, then the search owns it"><NumInput value={prefs.default_budget} onChange={(v) => setP({ ...prefs, default_budget: v })} /></Field>
        </div>
      </div>

      <div className="save-bar">
        <span className="small muted grow">{dirty ? "Unsaved changes" : "Everything is saved"}</span>
        <button className="btn btn-primary" disabled={!dirty || save.isPending} onClick={trySave}>{save.isPending ? <span className="spinner" /> : "Save preferences"}</button>
      </div>
    </div>
  );
}
