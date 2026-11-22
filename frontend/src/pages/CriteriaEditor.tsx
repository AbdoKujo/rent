// What a search asks for, in two sections: "I want" (requirements and nice-to-haves) and
// "I don't want" (exclusions). Exclusions, features and the order of priorities come from
// "My preferences" unless the search customises the block.

import { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Criteria, Pillar, PrefBlock, Preferences } from "../api";
import { Field, ListInput, NumInput, Seg } from "../ui";
import { ExclusionList, FeaturePicker, PriorityOrder } from "./prefsUi";

const TYPES: [string, string][] = [
  ["studio", "Studio"], ["apartment", "Apartment"], ["house", "House"], ["room", "Room"], ["coloc", "Shared flat"],
  ["residence", "Student residence"], ["sublet", "Sublet"],
];
const AGES: [number | null, string][] = [[null, "Any"], [6, "6 h"], [24, "24 h"], [48, "2 days"], [168, "7 days"]];
const OWN_KEYS = new Set(["features", "exclude", "priorities", "custom", "gender"]);

export function countCriteria(c: Criteria | undefined): number {
  if (!c) return 0;
  const custom = c.custom || [];
  const plain = Object.entries(c).filter(([k, v]) => {
    if (OWN_KEYS.has(k)) return false;
    if (Array.isArray(v)) return v.length > 0;
    return v !== null && v !== undefined && v !== false && v !== "any" && v !== "";
  }).length;
  return plain + (custom.includes("features") ? Object.keys(c.features || {}).length : 0)
    + (custom.includes("exclude") ? Object.keys(c.exclude || {}).length : 0);
}

function Inherit({ block, custom, onToggle, children, title }: {
  block: PrefBlock; custom: PrefBlock[]; onToggle: (b: PrefBlock, own: boolean) => void; children: ReactNode; title: string;
}) {
  const own = custom.includes(block);
  return (
    <div className="crit-group">
      <div className="row">
        <div className="tiny grow">{title}</div>
        <Seg value={own ? "own" : "mine"} onChange={(v) => onToggle(block, v === "own")}
          options={[{ value: "mine", label: "My preferences" }, { value: "own", label: "Only this search" }]} />
      </div>
      {children}
      {!own && <div className="small faint">Follows <Link to="/dossier?tab=preferences">My preferences</Link>: change it there for every search, or choose “Only this search”.</div>}
    </div>
  );
}

export default function CriteriaEditor({ value, onChange, kind, minLease, onMinLease, prefs, excludeKeywords, onExcludeKeywords }: {
  value: Criteria; onChange: (c: Criteria) => void; kind: string; minLease: number | null; onMinLease: (v: number | null) => void;
  prefs: Preferences | undefined; excludeKeywords: string[]; onExcludeKeywords: (v: string[]) => void;
}) {
  const c = value || {};
  const set = <K extends keyof Criteria>(k: K, v: Criteria[K]) => onChange({ ...c, [k]: v });
  const shared = kind === "room_in_coloc" || kind === "group_apartment";
  const custom = c.custom || [];
  const own = (b: PrefBlock) => custom.includes(b);
  const feats = own("features") ? c.features || {} : prefs?.features || {};
  const excl = own("exclude") ? c.exclude || {} : prefs?.exclude || {};
  const order: Pillar[] = (own("priorities") ? c.priorities : prefs?.priorities) || ["price", "travel", "comfort"];
  // switching a block to "only this search" starts from what the preferences say today
  const toggle = (b: PrefBlock, mine: boolean) => {
    const next: Criteria = { ...c, custom: mine ? [...custom, b] : custom.filter((x) => x !== b) };
    if (b === "features") next.features = mine ? { ...(prefs?.features || {}) } : {};
    if (b === "exclude") next.exclude = mine ? { ...(prefs?.exclude || {}) } : {};
    if (b === "priorities") next.priorities = mine ? [...order] : null;
    onChange(next);
  };

  return (
    <div className="stack">
      <div className="want-head want">I want</div>

      <div className="crit-group" style={{ borderTop: 0, paddingTop: 0 }}>
        <div className="tiny">Money</div>
        <div className="grid-3">
          <Field label="Min rent (€)" hint="skip suspiciously cheap ones"><NumInput value={c.min_rent ?? null} onChange={(v) => set("min_rent", v)} /></Field>
          <Field label="Max charges (€ / month)"><NumInput value={c.max_charges ?? null} onChange={(v) => set("max_charges", v)} /></Field>
          <Field label="Max deposit (€)"><NumInput value={c.max_deposit ?? null} onChange={(v) => set("max_deposit", v)} /></Field>
        </div>
        <div className="row">
          <label className="check small"><input type="checkbox" checked={!!c.charges_included} onChange={(e) => set("charges_included", e.target.checked)} /> Charges included only</label>
          <label className="check small"><input type="checkbox" checked={!!c.no_agency_fees} onChange={(e) => set("no_agency_fees", e.target.checked)} /> No agency fees</label>
          <span className="small muted">Landlord</span>
          <Seg value={c.landlord || "any"} onChange={(v) => set("landlord", v)} options={[{ value: "any", label: "Any" }, { value: "private", label: "Private" }, { value: "agency", label: "Agency" }]} />
        </div>
      </div>

      <div className="crit-group">
        <div className="tiny">Type & size</div>
        <div className="row" style={{ gap: 6 }}>
          {TYPES.map(([k, label]) => {
            const on = (c.types || []).includes(k);
            return <button key={k} type="button" className={`chip ${on ? "on" : ""}`}
              onClick={() => set("types", on ? (c.types || []).filter((t) => t !== k) : [...(c.types || []), k])}>{label}</button>;
          })}
          {!(c.types || []).length && <span className="small faint">all types that fit the search</span>}
        </div>
        <div className="grid-4">
          <Field label="Max surface (m²)"><NumInput value={c.max_surface ?? null} onChange={(v) => set("max_surface", v)} /></Field>
          <Field label="Max rooms"><NumInput value={c.max_rooms ?? null} onChange={(v) => set("max_rooms", v)} /></Field>
          <Field label="Min floor" hint="1 = not on the ground floor"><NumInput value={c.min_floor ?? null} onChange={(v) => set("min_floor", v)} /></Field>
          <Field label="Max floor"><NumInput value={c.max_floor ?? null} onChange={(v) => set("max_floor", v)} /></Field>
        </div>
        {shared && <div className="grid-4"><Field label="Max flatmates"><NumInput value={c.max_housemates ?? null} onChange={(v) => set("max_housemates", v)} /></Field></div>}
      </div>

      <div className="crit-group">
        <div className="tiny">Dates & lease</div>
        <div className="grid-3">
          <Field label="Must be available by" hint="strict: later ones are skipped"><input className="input" type="date" value={c.available_by || ""} onChange={(e) => set("available_by", e.target.value || null)} /></Field>
          <Field label="Lease" hint="long = no bail mobilité / seasonal"><Seg value={c.lease || "any"} onChange={(v) => set("lease", v)} options={[{ value: "any", label: "Any" }, { value: "long", label: "Long" }, { value: "short", label: "Short" }]} /></Field>
        </div>
      </div>

      <div className="crit-group">
        <div className="tiny">Quality & trust</div>
        <div className="row">
          <span className="small muted">Worst energy class (DPE)</span>
          <Seg value={c.max_dpe || ""} onChange={(v) => set("max_dpe", v || null)}
            options={[{ value: "", label: "Any" }, ...["A", "B", "C", "D", "E", "F"].map((l) => ({ value: l, label: l }))]} />
        </div>
        <div className="row">
          <span className="small muted">Posted within</span>
          <Seg value={String(c.max_age_hours ?? "")} onChange={(v) => set("max_age_hours", v ? Number(v) : null)}
            options={AGES.map(([h, label]) => ({ value: h == null ? "" : String(h), label }))} />
        </div>
        <div className="row">
          <label className="check small"><input type="checkbox" checked={!!c.within_rent_cap} onChange={(e) => set("within_rent_cap", e.target.checked)} /> Within the legal rent cap only</label>
          <label className="check small"><input type="checkbox" checked={!!c.require_photos} onChange={(e) => set("require_photos", e.target.checked)} /> With photos only</label>
          <span className="small muted">Max scam score</span>
          <div style={{ width: 90 }}><NumInput value={c.max_scam_score ?? null} onChange={(v) => set("max_scam_score", v)} placeholder="any" /></div>
        </div>
      </div>

      <Inherit block="features" custom={custom} onToggle={toggle} title="Features (read in the listing text)">
        <div className="row"><span className="feat must small">must have</span><span className="feat nice small">nice to have</span></div>
        <FeaturePicker mode="want" value={feats} disabled={!own("features")} onChange={(f) => set("features", f)} />
        <div className="small faint">Must have: a listing that says “pas de balcon” is skipped. One that doesn't mention it is kept and marked “to verify”, and is never sent by itself. Nice to have counts in the comfort score.</div>
      </Inherit>

      <Inherit block="priorities" custom={custom} onToggle={toggle} title="What matters most for the score">
        <PriorityOrder value={order} disabled={!own("priorities")} onChange={(v) => set("priorities", v)} />
      </Inherit>

      <div className="want-head dont">I don't want</div>

      <Inherit block="exclude" custom={custom} onToggle={toggle} title="Kinds of listings to leave out">
        <ExclusionList value={excl} disabled={!own("exclude")} onChange={(v) => set("exclude", v)} />
        <div className="small faint">Confirmed: hidden. Only a hint (dates for a few weeks, “pendant mon stage”): kept, marked “to verify”, never sent by itself. No information never hides a listing.</div>
      </Inherit>

      <div className="crit-group">
        <div className="tiny">For this search</div>
        <div className="grid-3">
          <Field label="Minimum stay (months)" hint="used by “Short stays”, 6 when empty"><NumInput value={minLease} onChange={onMinLease} /></Field>
          <Field label="Skip if the text mentions" hint="e.g. parking, rez-de-chaussée"><ListInput value={excludeKeywords} onChange={onExcludeKeywords} /></Field>
        </div>
        <div className="row"><span className="feat avoid small">avoid</span><span className="small faint">skipped when the listing mentions it{own("features") ? "" : " (follows My preferences)"}</span></div>
        <FeaturePicker mode="avoid" value={feats} disabled={!own("features")} onChange={(f) => set("features", f)} />
      </div>
    </div>
  );
}
