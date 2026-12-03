import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, Bike, Bot, ExternalLink, EyeOff, Footprints, Heart, HelpCircle, MapPin, Moon, Phone, Send, ShieldCheck, Sparkles, Star, TrainFront, Users } from "lucide-react";
import { api, Applicant, Commute, Listing, Match, Profile, RentControl } from "./api";
import { listingPoint, useNearestStations } from "./map/MiniMap";
import MiniMap from "./map/MiniMap";
import { useArrondissements } from "./map/data";
import { ago, Drawer, errMsg, euro, m2, Plaque, Roundel, SourceTag, useToast } from "./ui";

const TYPE_LABEL: Record<string, string> = {
  apartment: "Apartment", studio: "Studio", house: "House", room: "Room", coloc: "Flatshare",
  sublet: "Sublet", residence: "Residence", other: "Other",
};

function mainCommute(l: Listing): Commute | null {
  const entries = Object.values(l.commute || {}).filter((c) => c.minutes != null);
  if (!entries.length) return null;
  return entries.sort((a, b) => (b.weight - a.weight) || ((a.minutes ?? 0) - (b.minutes ?? 0)))[0];
}

// exact = a real public-transport journey from a real address; everything else is an estimate
const isExact = (c: Commute) => c.mode === "transit" && !c.approx && (c.via ?? "transit") === "transit";
const fmtCommute = (c: Commute) => `${isExact(c) ? "" : "≈"}${c.minutes} min`;
const VIA_LABEL: Record<string, string> = { transit: "public transport", bike: "by bike", walk: "on foot" };
const BAND_LABEL: Record<string, string> = { day: "by day", evening: "in the evening", night: "after the last metro" };
const hours = (min: number) => `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}`;

function ViaIcon({ c }: { c: Commute }) {
  return c.via === "bike" ? <Bike size={12} /> : c.via === "walk" ? <Footprints size={12} /> : <TrainFront size={12} />;
}

export function CommutePill({ l }: { l: Listing }) {
  const c = mainCommute(l);
  if (!c) return null;
  const cls = c.max_minutes && (c.minutes ?? 0) > c.max_minutes ? "pill-bad" : (c.minutes ?? 99) <= 25 ? "pill-ok" : (c.minutes ?? 0) > 45 ? "pill-warn" : "";
  const week = l.travel_week_minutes;
  return <span className={`pill ${cls}`} title={`${c.summary || `${c.km} km`}${week ? `. All your places: ${hours(week)} of travel a week` : ""}`}>
    <ViaIcon c={c} /> {fmtCommute(c)} · {c.name}{week && Object.keys(l.commute || {}).length > 1 ? ` · ${hours(week)}/week` : ""}</span>;
}

/** How the score was built: the three parts in the user's order, then adjustments and caps. */
function ScoreBreakdown({ m }: { m: Match }) {
  const b = m.breakdown;
  if (!b) return null;
  return (
    <div className="pillars">
      {b.pillars.map((p) => (
        <div key={p.key} className="pillar">
          <b>{p.label} <span className="faint small">{p.weight} %</span></b>
          <span className="bar"><i className={p.unknown ? "unknown" : ""} style={{ width: `${p.score}%` }} /></span>
          <span className="mono">{p.unknown ? "?" : p.score}</span>
          <span className="detail">{p.detail}</span>
        </div>
      ))}
      {(b.adjust.length > 0 || b.caps.length > 0) && (
        <div className="small muted">
          {b.pillars.length > 0 ? `Weighted: ${b.base}` : `Base: ${b.base}`}
          {b.adjust.map((a) => `, ${a.points > 0 ? "+" : ""}${a.points} ${a.text}`).join("")}
          {b.caps.map((c) => `, capped at ${c.cap}: ${c.text}`).join("")}. Score: <b>{b.final}</b>
        </div>
      )}
    </div>
  );
}

export function ListingCard({ l, onOpen, index, hot, onHover }: {
  l: Listing; onOpen: () => void; index: number; hot?: boolean; onHover?: (id: number | null) => void;
}) {
  const isNew = l.status === "new" && Date.now() - new Date(l.first_seen_at).getTime() < 3 * 3600_000;
  const perM2 = l.price && l.surface && !["room", "coloc"].includes(l.listing_type) ? l.price / l.surface : null;
  const rc = l.rent_control;
  return (
    <article className={`card lcard ${isNew ? "is-new" : ""} ${l.status === "hidden" ? "is-hidden" : ""} ${hot ? "hot" : ""}`}
      data-listing={l.id} style={{ animationDelay: `${Math.min(index, 12) * 35}ms` }} onClick={onOpen}
      onMouseEnter={onHover ? () => onHover(l.id) : undefined} onMouseLeave={onHover ? () => onHover(null) : undefined}>
      <div className="lphoto">
        {l.images[0] ? <img src={l.images[0]} alt="" loading="lazy" referrerPolicy="no-referrer" /> : <div className="noimg">no photo</div>}
        <span className="src"><SourceTag source={l.source} /></span>
        <Plaque postal={l.postal_code} city={l.city} />
      </div>
      <div className="lbody">
        <div className="lprice">
          <b>{euro(l.price)}</b>
          <span>{m2(l.surface)}{perM2 ? ` · ${perM2.toFixed(0)} €/m²` : ""}</span>
        </div>
        <div className="ltitle">{l.title}</div>
        <div className="lmeta">
          <span className="pill">{TYPE_LABEL[l.listing_type] || l.listing_type}</span>
          {l.furnished === true && <span className="pill">furnished</span>}
          {l.owner_type === "private" && <span className="pill pill-blue">private landlord</span>}
          {l.geo_precision === "area" && <span className="pill" title="The platform doesn't give the address">area only</span>}
          {l.scam_score >= 30 && <span className="pill pill-bad"><AlertTriangle size={12} /> scam {l.scam_score}</span>}
          {rc?.status === "over" && <span className="pill pill-warn">+{rc.over_by} € over cap</span>}
          {rc?.status === "ok" && <span className="pill pill-ok">rent cap ✓</span>}
          {l.application_status && <span className="pill pill-ok">{l.application_status}</span>}
          {l.verify && <span className="pill pill-blue" title="Something to check by hand. Never sent by itself: a draft at most."><HelpCircle size={12} /> to verify</span>}
          {l.nearly && <span className="pill pill-warn" title="Misses one of your requirements by a hair">nearly</span>}
          <CommutePill l={l} />
        </div>
        <div className="lfoot">
          <Roundel score={l.best_score} />
          <span className="small muted grow">seen {ago(l.first_seen_at)}{l.published_at ? ` · posted ${ago(l.published_at)}` : ""}</span>
          {l.status === "favorite" && <Heart size={15} fill="var(--signal)" color="var(--signal)" />}
        </div>
      </div>
    </article>
  );
}

function GuarantorCoverage({ price, applicants }: { price: number | null; applicants: Applicant[] }) {
  const people = applicants.flatMap((a) => (a.guarantors || []).filter((g) => !["visale", "garantme", "cautioneo", "unkle"].includes(g.type)));
  const companies = applicants.flatMap((a) => (a.guarantors || []).filter((g) => ["visale", "garantme", "cautioneo", "unkle"].includes(g.type)));
  if (!price || (!people.length && !companies.length)) return null;
  const income = people.reduce((s, g) => s + (g.monthly_income || 0), 0);
  const ratio = income / price;
  const ok = ratio >= 3 || companies.length > 0;
  return (
    <div className={`alert ${ok ? "alert-ok" : "alert-warn"}`}>
      <Users size={18} />
      <div>
        {income > 0 && <><b>Guarantors: {income.toLocaleString("fr-FR")} €/month = {ratio.toFixed(1)}× the rent</b>{ratio >= 3 ? " (most landlords ask for 3×)" : " (landlords usually ask for 3×)"}. </>}
        {companies.length > 0 && <span>{income > 0 ? "Plus " : ""}{companies.map((g) => g.type === "visale" ? "Visale" : g.type[0].toUpperCase() + g.type.slice(1)).join(", ")}{income > 0 ? "." : " covers you."}</span>}
      </div>
    </div>
  );
}

function RentGauge({ rc }: { rc: RentControl }) {
  // map €/m² onto the bar: [0.6*min .. 1.3*max]
  const lo = rc.min_m2 * 0.6, hi = rc.max_m2[1] * 1.3;
  const pos = (v: number) => `${Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100))}%`;
  const status = {
    ok: ["alert-ok", "Within Paris rent control"],
    maybe_over: ["alert-warn", "At or slightly above the legal cap"],
    over: ["alert-bad", `About ${rc.over_by} € / month above the legal cap`],
    suspiciously_low: ["alert-bad", "Suspiciously cheap for this area: classic scam pattern"],
  }[rc.status];
  return (
    <div className="card card-pad">
      <div className="row"><h3 className="section-title" style={{ margin: 0 }}>Rent control</h3>
        <span className="faint small">{rc.quartier ? `quartier ${rc.quartier}` : `Paris ${rc.arrondissement}e`} · {rc.year}</span></div>
      <div className="gauge">
        <span className="lbl" style={{ left: pos(rc.min_m2) }}>min {rc.min_m2}</span>
        <span className="lbl" style={{ left: pos(rc.max_m2[1]) }}>max {rc.max_m2[1]}</span>
        <span className="needle" style={{ left: pos(rc.rent_m2) }} title={`${rc.rent_m2} €/m²`} />
      </div>
      <div className={`alert ${status[0]}`} style={{ marginTop: 6 }}>
        <ShieldCheck size={18} />
        <div>
          <b>{status[1]}</b>
          <div className="small">Rent excl. charges ≈ <span className="mono">{rc.rent_excl_charges} €</span> (<span className="mono">{rc.rent_m2} €/m²</span>) ·
            legal max ≈ <span className="mono">{rc.legal_max_rent_excl_charges} €</span> for {rc.rooms_used} room(s){rc.epoch ? `, built ${rc.epoch}` : ""}.</div>
          {rc.assumptions.length > 0 && <div className="small" style={{ opacity: .8 }}>Assumptions: {rc.assumptions.join("; ")}.</div>}
          {rc.status === "over" && <div className="small" style={{ opacity: .85 }}>A "complément de loyer" is only legal for exceptional features. You can challenge it with the commission de conciliation.</div>}
        </div>
      </div>
    </div>
  );
}

/** The feed's listing view, as a drawer. */
export function ListingDetail({ id, onClose, profiles }: { id: number; onClose: () => void; profiles: Profile[] }) {
  const { data: l } = useQuery({ queryKey: ["listing", id], queryFn: () => api.listing(id) });
  if (!l) return <Drawer onClose={onClose} title="…"><div className="skeleton" style={{ height: 300 }} /></Drawer>;
  return (
    <Drawer onClose={onClose} title={l.title}
      actions={<a className="btn btn-sm" href={l.url} target="_blank" rel="noreferrer"><ExternalLink size={14} /> Open</a>}>
      <ListingBody l={l} profiles={profiles} onHidden={onClose} />
    </Drawer>
  );
}

/** Everything about a listing (photos, facts, map, commute, rent control, AI read, why it matches, description).
 *  Used by the feed drawer and inside an application. */
export function ListingBody({ l, profiles, inApplication = false, onHidden }: {
  l: Listing; profiles: Profile[]; inApplication?: boolean; onHidden?: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const id = l.id;
  const places = useQuery({ queryKey: ["places"], queryFn: api.places });
  const applicants = useQuery({ queryKey: ["applicants"], queryFn: api.applicants });
  const arr = useArrondissements();
  const point = l ? listingPoint(l, arr.data) : null;
  const stations = useNearestStations(point && l?.geo_precision !== "area" ? point : null);
  const refresh = (updated?: Listing) => {
    if (updated) qc.setQueryData(["listing", id], updated);
    qc.invalidateQueries({ queryKey: ["listings"] });
  };
  const patch = useMutation({ mutationFn: (s: Listing["status"]) => api.patchListing(id, { status: s }), onSuccess: refresh });
  const analyze = useMutation({ mutationFn: () => api.analyze(id), onSuccess: (x) => { refresh(x); toast("AI analysis done"); }, onError: (e) => toast(errMsg(e), true) });
  const draft = useMutation({
    mutationFn: () => api.createApplication(id),
    onSuccess: (app) => { qc.invalidateQueries({ queryKey: ["applications"] }); nav(`/applications?open=${app.id}`); },
    onError: (e) => toast(errMsg(e), true),
  });

  const ai = l.ai && !l.ai.error ? l.ai : null;
  const profileName = (pid: number) => profiles.find((p) => p.id === pid)?.name || `search #${pid}`;
  const facts: [string, string][] = [
    ["Price", euro(l.price)], ["Charges", l.charges != null ? euro(l.charges) : l.charges_included ? "included" : "?"],
    ["Surface", m2(l.surface)], ["Rooms", l.rooms != null ? `${l.rooms}${l.bedrooms ? ` · ${l.bedrooms} bd` : ""}` : "?"],
    ["Furnished", l.furnished == null ? "?" : l.furnished ? "yes" : "no"], ["Deposit", l.deposit != null ? euro(l.deposit) : "?"],
    ["Available", l.available_from ? new Date(l.available_from).toLocaleDateString("fr-FR") : "?"],
    ["DPE", l.dpe || "?"], ["Owner", l.owner_type || "?"],
  ];
  if (l.housemates != null) facts.push(["Housemates", String(l.housemates)]);
  if (l.extra?.booking_fee) facts.push(["Crous fee", euro(l.extra.booking_fee)]);

  return (
    <>
      {l.images.length > 0 && (
        <div className="gallery">{l.images.map((src) => <img key={src} src={src} alt="" referrerPolicy="no-referrer" />)}</div>
      )}

      <div className="row" style={{ alignItems: "flex-start" }}>
        <Plaque postal={l.postal_code} city={l.city} />
        <div className="grow">
          <div className="row"><SourceTag source={l.source} /><span className="faint small">{l.address}</span></div>
          <div style={{ fontFamily: "var(--font-mono)", fontSize: 28, letterSpacing: "-.04em", marginTop: 4 }}>{euro(l.price)}<span className="faint" style={{ fontSize: 14 }}> /month</span></div>
          <div className="faint small">seen {ago(l.first_seen_at)} via {l.seen_via.join(" + ")}{l.published_at ? ` · posted ${ago(l.published_at)}` : ""}
            {l.price_history.length > 0 && <> · was {l.price_history.map((p) => euro(p.price)).join(" → ")}</>}</div>
        </div>
        <Roundel score={l.best_score} size="lg" />
      </div>

      <div className="row">
        {inApplication ? <a className="btn" href={l.url} target="_blank" rel="noreferrer"><ExternalLink size={15} /> Open on {l.source}</a>
          : l.application_id
          ? <button className="btn btn-go" onClick={() => nav(`/applications?open=${l.application_id}`)}><Send size={15} /> Application: {l.application_status}</button>
          : <button className="btn btn-primary" disabled={draft.isPending} onClick={() => draft.mutate()}>
              {draft.isPending ? <span className="spinner" /> : <Send size={15} />} {l.source === "crous" ? "Prepare booking" : "Prepare application"}</button>}
        {l.phone && <a className="btn" href={`tel:${l.phone}`}><Phone size={15} /> {l.phone}</a>}
        <button className="btn" onClick={() => patch.mutate(l.status === "favorite" ? "seen" : "favorite")}>
          <Heart size={15} fill={l.status === "favorite" ? "var(--signal)" : "none"} color={l.status === "favorite" ? "var(--signal)" : "currentColor"} /> {l.status === "favorite" ? "Saved" : "Save"}</button>
        <button className="btn btn-ghost" onClick={() => { patch.mutate(l.status === "hidden" ? "seen" : "hidden"); if (l.status !== "hidden") onHidden?.(); }}>
          <EyeOff size={15} /> {l.status === "hidden" ? "Unhide" : "Hide"}</button>
      </div>

      {(l.maybe_same || []).length > 0 && (
        <div className="alert alert-warn"><AlertTriangle size={18} />
          <div><b>Maybe the same flat as another listing</b>: same area, rent and size, but the texts don't tell.
            <ul>{l.maybe_same.map((t) => (
              <li key={t.id}><a href={t.url} target="_blank" rel="noreferrer">{t.source}: {t.title}</a>
                {t.application_status && !["draft", "approved", "failed"].includes(t.application_status)
                  ? <> · you applied ({t.application_status}): Auto won't send this one by itself</> : null}</li>))}</ul></div>
        </div>
      )}

      {l.scam_score >= 30 && (
        <div className="alert alert-bad"><AlertTriangle size={18} />
          <div><b>Scam risk {l.scam_score}/100</b><ul>{l.scam_reasons.map((r) => <li key={r}>{r}</li>)}</ul>
            <div className="small">Never pay or send ID scans before visiting. Use your DossierFacile link: it's watermarked.</div></div>
        </div>
      )}

      <div className="facts">{facts.map(([k, v]) => <div className="fact" key={k}><span className="tiny">{k}</span><b>{v}</b></div>)}</div>

      <GuarantorCoverage price={l.price} applicants={applicants.data || []} />

      <div className="card card-pad stack" style={{ gap: 10 }}>
        <div className="row"><h3 className="section-title" style={{ margin: 0 }}><MapPin size={16} /> Location</h3>
          <span className="faint small grow">{l.address || l.postal_code}</span></div>
        <MiniMap listing={l} places={places.data} />
        {stations.length > 0 && (
          <div className="stations">
            {stations.map((s) => (
              <div key={`${s.name}-${s.mode}`} className="station-row">
                <span className="line-badges">{s.lines.slice(0, 4).map((ln) => <i key={ln} className={`line-badge m-${s.mode}`} style={{ background: s.color }}>{s.mode === "rer" ? ln : s.mode === "tram" ? `T${ln}` : ln}</i>)}</span>
                <b className="grow">{s.name}</b>
                <span className="mono small">{l.geo_precision === "street" ? "≈" : ""}{s.minutes} min walk</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {l.commute && Object.keys(l.commute).length > 0 && (
        <div className="card card-pad">
          <div className="row" style={{ marginBottom: 8 }}>
            <h3 className="section-title" style={{ margin: 0 }}><TrainFront size={16} /> Travel to your places</h3>
            <span className="grow" />
            {l.travel_week_minutes != null && <span className="pill pill-blue">{hours(l.travel_week_minutes)} a week</span>}
          </div>
          <div className="stack" style={{ gap: 10 }}>
            {Object.entries(l.commute).sort(([, a], [, b]) => (b.weight - a.weight) || ((b.visits ?? 1) - (a.visits ?? 1))).map(([id, c]) => {
              const over = c.max_minutes != null && (c.minutes ?? 0) > c.max_minutes;
              const via = c.via ?? "transit";
              const others = ([["transit", c.transit_minutes], ["bike", c.bike_minutes], ["walk", c.walk_minutes]] as [string, number | null | undefined][])
                .filter(([k, v]) => k !== via && v != null && v <= 90);
              return (
                <div key={id}>
                  <div className="row">
                    <b style={{ minWidth: 90 }}>{c.favorite && <Star size={13} fill="var(--amber)" color="var(--amber)" />} {c.name}</b>
                    <span className="mono" style={{ fontSize: 17, color: over ? "var(--signal)" : undefined }}><ViaIcon c={c} /> {c.minutes != null ? fmtCommute(c) : "?"}</span>
                    <span className="small faint grow">
                      {via === "transit" ? (c.mode === "transit" ? (c.summary || "public transport") : "public transport, estimated from the distance") : VIA_LABEL[via]}
                      {c.transfers != null && via === "transit" ? `, ${c.transfers} change${c.transfers > 1 ? "s" : ""}` : ""} · {c.km} km
                    </span>
                    {c.band && c.band !== "day" && <span className="pill"><Moon size={12} /> {BAND_LABEL[c.band]}</span>}
                    {c.max_minutes != null && <span className={`pill ${over ? "pill-bad" : "pill-ok"}`}>max {c.max_minutes}</span>}
                  </div>
                  <div className="trip-alt">
                    {c.visits != null ? `${c.visits} time${c.visits === 1 ? "" : "s"} a week` : ""}
                    {others.length > 0 && ` · otherwise ${others.map(([k, v]) => `${VIA_LABEL[k]} ${k === "transit" && c.mode === "transit" && !c.approx ? "" : "≈"}${v} min`).join(", ")}`}
                    {c.approx ? " · from the centre of the area: the platform doesn't give the address" : ""}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {l.rent_control && <RentGauge rc={l.rent_control} />}

      <div className="card card-pad">
        <div className="row" style={{ marginBottom: 8 }}>
          <h3 className="section-title" style={{ margin: 0 }}><Sparkles size={16} /> AI read</h3>
          <span className="faint small grow">{l.ai_status}{l.ai_provider ? ` · by ${l.ai_provider}` : ""}</span>
          <button className="btn btn-sm" disabled={analyze.isPending} onClick={() => analyze.mutate()}>
            {analyze.isPending ? <span className="spinner" /> : <Bot size={14} />} {ai ? "Re-analyse" : "Analyse"}</button>
        </div>
        {ai ? (
          <div className="stack">
            <div>{ai.summary_en}</div>
            <div className="row small">
              {ai.lease_type && ai.lease_type !== "unknown" && <span className="pill">{String(ai.lease_type).replace(/_/g, " ")}</span>}
              {ai.visale_accepted === true && <span className="pill pill-ok">Visale OK</span>}
              {ai.students_accepted === false && <span className="pill pill-bad">no students</span>}
              {ai.guarantor_required && <span className="pill pill-warn">guarantor required</span>}
              {ai.income_multiple_required && <span className="pill pill-warn">income ×{ai.income_multiple_required}</span>}
            </div>
            {ai.highlights?.length > 0 && <div className="reasons">{ai.highlights.map((h: string) => <div key={h} className="reason k-plus"><i>+</i>{h}</div>)}</div>}
            {ai.concerns?.length > 0 && <div className="reasons">{ai.concerns.map((h: string) => <div key={h} className="reason k-minus"><i>−</i>{h}</div>)}</div>}
            {ai.forbidden_requests?.length > 0 && <div className="alert alert-warn"><AlertTriangle size={16} /><div>Asks for documents a landlord can't legally request: {ai.forbidden_requests.join(", ")}</div></div>}
          </div>
        ) : <div className="faint small">{l.ai?.error || "Not analysed yet. Runs automatically on new matching listings once an AI provider is added in Settings (Grok, Groq, Gemini…)."}</div>}
      </div>

      {l.matches.length > 0 && (
        <div className="card card-pad">
          <h3 className="section-title">Why this score</h3>
          <div className="stack">
            {l.matches.map((m) => (
              <div key={m.profile_id}>
                <div className="row" style={{ marginBottom: 4 }}><Roundel score={m.passed ? m.score : null} /><b>{profileName(m.profile_id)}</b>
                  {!m.passed && <span className={`pill ${m.near ? "pill-warn" : "pill-bad"}`}>{m.near ? "nearly: misses one thing by a hair" : "doesn't fit"}</span>}
                  {m.passed && m.verify && <span className="pill pill-blue"><HelpCircle size={12} /> to verify: never sent by itself</span>}</div>
                {m.passed && <ScoreBreakdown m={m} />}
                <div className="reasons">{m.reasons.map((r, i) => (
                  <div key={i} className={`reason k-${r.kind === "+" ? "plus" : r.kind === "-" ? "minus" : r.kind === "x" ? "x" : r.kind === "?" ? "q" : "dot"}`}>
                    <i>{r.kind === "x" ? "✕" : r.kind === "·" ? "·" : r.kind}</i>{r.text}</div>))}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {l.description && <div className="card card-pad"><h3 className="section-title">Description</h3><div className="desc">{l.description}</div></div>}
    </>
  );
}
