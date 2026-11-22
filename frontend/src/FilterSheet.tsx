import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { RotateCcw, X } from "lucide-react";
import { api } from "./api";
import { apiParams, DEFAULT_FILTERS, FeedFilters, FRESH, OWNER_LABELS, PRECISION_LABELS, TYPE_LABELS } from "./filters";
import { ALL_SOURCES, Chips, NumInput, Seg, SOURCE_LABEL } from "./ui";

const ARRS = Array.from({ length: 20 }, (_, i) => i + 1);
const pcOf = (n: number) => `750${String(n).padStart(2, "0")}`;
const PRICE_PRESETS = [500, 700, 900, 1200, 1600];
const SURFACE_PRESETS = [9, 15, 20, 30, 45];

function Section({ title, children, hint }: { title: string; children: React.ReactNode; hint?: string }) {
  return (
    <section className="fsec">
      <div className="fsec-head"><h4>{title}</h4>{hint && <span className="faint small">{hint}</span>}</div>
      {children}
    </section>
  );
}

export default function FilterSheet({ value, onApply, onClose, hasPlaces }: {
  value: FeedFilters; onApply: (f: FeedFilters) => void; onClose: () => void; hasPlaces: boolean;
}) {
  const [f, setF] = useState<FeedFilters>(value);
  const set = <K extends keyof FeedFilters>(k: K, v: FeedFilters[K]) => setF((x) => ({ ...x, [k]: v }));
  const [debounced, setDebounced] = useState(f);
  useEffect(() => { const t = setTimeout(() => setDebounced(f), 250); return () => clearTimeout(t); }, [f]);
  const count = useQuery({ queryKey: ["filter-count", debounced], queryFn: () => api.listings({ ...apiParams(debounced, null), limit: 1 }), placeholderData: (x) => x });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const toggleArr = (n: number) => {
    const codes = n === 16 ? ["75016", "75116"] : [pcOf(n)];
    const on = codes.some((c) => f.postal_codes.includes(c));
    set("postal_codes", on ? f.postal_codes.filter((c) => !codes.includes(c)) : [...f.postal_codes, ...codes]);
  };

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="filter-sheet" role="dialog" aria-label="Filters">
        <header>
          <button className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close"><X size={18} /></button>
          <h3>Filters</h3>
          <button className="btn btn-ghost btn-sm" onClick={() => setF({ ...DEFAULT_FILTERS, view: f.view, sort: f.sort, profile_id: f.profile_id })}><RotateCcw size={14} /> Reset</button>
        </header>
        <div className="filter-body">
          <Section title="Budget" hint="per month, charges included">
            <div className="range-row">
              <NumInput value={f.min_price} onChange={(v) => set("min_price", v)} placeholder="min €" />
              <span className="faint">→</span>
              <NumInput value={f.max_price} onChange={(v) => set("max_price", v)} placeholder="max €" />
            </div>
            <div className="chips">{PRICE_PRESETS.map((p) => <button key={p} className={`chip ${f.max_price === p ? "on" : ""}`} onClick={() => set("max_price", f.max_price === p ? null : p)}>≤ {p} €</button>)}</div>
          </Section>

          <Section title="Size">
            <div className="range-row">
              <NumInput value={f.min_surface} onChange={(v) => set("min_surface", v)} placeholder="min m²" />
              <span className="faint">→</span>
              <NumInput value={f.max_surface} onChange={(v) => set("max_surface", v)} placeholder="max m²" />
            </div>
            <div className="chips">{SURFACE_PRESETS.map((p) => <button key={p} className={`chip ${f.min_surface === p ? "on" : ""}`} onClick={() => set("min_surface", f.min_surface === p ? null : p)}>≥ {p} m²</button>)}</div>
            <div className="frow"><span className="small muted">Rooms</span>
              <div className="seg">{[null, 1, 2, 3, 4, 5].map((n) => <button key={String(n)} className={f.min_rooms === n ? "on" : ""} onClick={() => set("min_rooms", n)}>{n == null ? "Any" : n === 5 ? "5+" : `${n}+`}</button>)}</div></div>
            <div className="frow"><span className="small muted">Bedrooms</span>
              <div className="seg">{[null, 1, 2, 3, 4].map((n) => <button key={String(n)} className={f.min_bedrooms === n ? "on" : ""} onClick={() => set("min_bedrooms", n)}>{n == null ? "Any" : `${n}+`}</button>)}</div></div>
          </Section>

          <Section title="Type of place">
            <Chips values={f.types} options={Object.keys(TYPE_LABELS)} labels={TYPE_LABELS} onChange={(v) => set("types", v)} />
            <div className="frow"><span className="small muted">Furnished</span>
              <Seg value={f.furnished || "any"} onChange={(v) => set("furnished", v === "any" ? "" : (v as "yes" | "no"))} options={[{ value: "any", label: "Any" }, { value: "yes", label: "Furnished" }, { value: "no", label: "Unfurnished" }]} /></div>
          </Section>

          <Section title="Where" hint="or draw it on the map in Searches">
            <div className="arr-grid">
              {ARRS.map((n) => {
                const on = f.postal_codes.includes(pcOf(n)) || (n === 16 && f.postal_codes.includes("75116"));
                return (
                  <button key={n} className={`plaque ${on ? "" : "alt off"}`} onClick={() => toggleArr(n)}>
                    <small>Arr<sup>t</sup></small><b>{n}<sup>{n === 1 ? "er" : "e"}</sup></b>
                  </button>
                );
              })}
            </div>
            <div className="frow"><span className="small muted">Location precision</span>
              <Chips values={f.precision} options={Object.keys(PRECISION_LABELS)} labels={PRECISION_LABELS} onChange={(v) => set("precision", v)} /></div>
          </Section>

          {hasPlaces && (
            <Section title="Commute" hint="to your most frequent place">
              <div className="chips">{[15, 20, 30, 40, 50].map((m) => <button key={m} className={`chip ${f.max_commute === m ? "on" : ""}`} onClick={() => set("max_commute", f.max_commute === m ? null : m)}>≤ {m} min</button>)}</div>
            </Section>
          )}

          <Section title="Freshness & availability">
            <div className="chips">
              <button className={`chip ${!f.published_hours ? "on" : ""}`} onClick={() => set("published_hours", null)}>Any time</button>
              {FRESH.map((x) => <button key={x.h} className={`chip ${f.published_hours === x.h ? "on" : ""}`} onClick={() => set("published_hours", x.h)}>Last {x.label}</button>)}
            </div>
            <div className="frow"><span className="small muted">Available by</span>
              <input className="input" type="date" style={{ maxWidth: 180 }} value={f.available_by} onChange={(e) => set("available_by", e.target.value)} /></div>
          </Section>

          <Section title="Landlord & platform">
            <Chips values={f.owner} options={Object.keys(OWNER_LABELS)} labels={OWNER_LABELS} onChange={(v) => set("owner", v)} />
            <Chips values={f.sources} options={ALL_SOURCES} labels={SOURCE_LABEL} onChange={(v) => set("sources", v)} />
          </Section>

          <Section title="Quality & safety">
            <div className="frow"><span className="small muted">Energy (DPE) at most</span>
              <div className="seg dpe">{["", "A", "B", "C", "D", "E", "F", "G"].map((d) => <button key={d} className={`${f.dpe_max === d ? "on" : ""} dpe-${d || "any"}`} onClick={() => set("dpe_max", d)}>{d || "Any"}</button>)}</div></div>
            <div className="frow"><span className="small muted">Rent control</span>
              <Seg value={f.rent_cap || "any"} onChange={(v) => set("rent_cap", v === "any" ? "" : (v as "ok" | "not_over"))} options={[{ value: "any", label: "Any" }, { value: "not_over", label: "Hide over cap" }, { value: "ok", label: "Only within cap" }]} /></div>
            <label className="check"><input type="checkbox" checked={f.max_scam != null} onChange={(e) => set("max_scam", e.target.checked ? 29 : null)} /> Hide listings with scam signals</label>
          </Section>

          <Section title="More">
            <label className="check"><input type="checkbox" checked={f.has_photos} onChange={(e) => set("has_photos", e.target.checked)} /> With photos</label>
            <label className="check"><input type="checkbox" checked={f.has_phone} onChange={(e) => set("has_phone", e.target.checked)} /> With a phone number (call right away)</label>
            <div className="frow"><span className="small muted">Application</span>
              <Seg value={f.with_application || "any"} onChange={(v) => set("with_application", v === "any" ? "" : (v as "yes" | "no"))} options={[{ value: "any", label: "Any" }, { value: "no", label: "Not applied" }, { value: "yes", label: "Applied" }]} /></div>
          </Section>
        </div>
        <footer>
          <button className="btn btn-ghost" onClick={() => setF({ ...DEFAULT_FILTERS, view: f.view, sort: f.sort, profile_id: f.profile_id })}>Clear all</button>
          <button className="btn btn-primary grow" onClick={() => { onApply(f); onClose(); }}>
            {count.isFetching && !count.data ? <span className="spinner" /> : `Show ${count.data?.total ?? "…"} listings`}
          </button>
        </footer>
      </aside>
    </>
  );
}
