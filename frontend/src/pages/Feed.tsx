import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Columns2, LayoutGrid, Link2, List, Map as MapIcon, RefreshCw, Search, SlidersHorizontal, X } from "lucide-react";
import { api } from "../api";
import FilterSheet from "../FilterSheet";
import { activeChips, apiParams, FeedFilters, fromParams, toParams } from "../filters";
import { ListingCard, ListingDetail } from "../listing";
import ListingsMap from "../map/ListingsMap";
import { Empty, errMsg, Seg, useToast } from "../ui";

type Mode = "grid" | "split" | "map";
const MODE_KEY = "rent.feed.mode";
const defaultMode = (): Mode => {
  try { const m = localStorage.getItem(MODE_KEY) as Mode | null; if (m) return m; } catch { /* ignore */ }
  return window.innerWidth >= 1200 ? "split" : "grid";
};

const PAGE = 150;
const MAX_CARDS = 1000; // the API's limit: past it, the filters narrow the list

const SORTS = [
  { value: "newest", label: "Newest first" }, { value: "score", label: "Best match" }, { value: "price", label: "Cheapest" },
  { value: "price_m2", label: "Cheapest per m²" }, { value: "surface", label: "Biggest" }, { value: "published", label: "Recently published" },
];

export default function Feed() {
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => fromParams(params), [params]);
  const setFilters = (patch: Partial<FeedFilters>) => setParams(toParams({ ...filters, ...patch }, params), { replace: true });
  const openId = params.get("listing") ? Number(params.get("listing")) : null;
  const openListing = (id: number | null) => {
    const sp = new URLSearchParams(params);
    if (id) sp.set("listing", String(id)); else sp.delete("listing");
    setParams(sp);
  };

  const [mode, setModeState] = useState<Mode>(defaultMode);
  const setMode = (m: Mode) => { setModeState(m); try { localStorage.setItem(MODE_KEY, m); } catch { /* ignore */ } };
  const [showFilters, setShowFilters] = useState(false);
  const [searchAsMove, setSearchAsMove] = useState(false);
  const [bbox, setBbox] = useState<number[] | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [q, setQ] = useState(filters.q);
  useEffect(() => { const t = setTimeout(() => q !== filters.q && setFilters({ q }), 350); return () => clearTimeout(t); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps
  const [importing, setImporting] = useState(false);
  const [url, setUrl] = useState("");
  const toast = useToast();
  const qc = useQueryClient();

  const profiles = useQuery({ queryKey: ["profiles"], queryFn: api.profiles });
  const places = useQuery({ queryKey: ["places"], queryFn: api.places });
  const listBbox = searchAsMove && mode !== "grid" ? bbox : null;
  // the page holds PAGE cards, then PAGE more on demand: never a silent cut (24/11: 538 matches, 150 shown, the rest
  // out of reach when sorted by score or price)
  const [limit, setLimit] = useState(PAGE);
  const listKey = JSON.stringify([filters, listBbox]);
  useEffect(() => setLimit(PAGE), [listKey]);
  const listings = useQuery({
    queryKey: ["listings", filters, listBbox, limit],
    queryFn: () => api.listings({ ...apiParams(filters, listBbox), sort: filters.sort, limit }),
    refetchInterval: 20_000, placeholderData: (prev) => prev,
  });
  const mapData = useQuery({
    queryKey: ["listings-map", filters],
    queryFn: () => api.listingsMap(apiParams(filters, null)),
    enabled: mode !== "grid", refetchInterval: 30_000, placeholderData: (prev) => prev,
  });
  const items = listings.data?.items || [];
  const total = listings.data?.total ?? 0;
  const chips = activeChips(filters);
  const fitKey = JSON.stringify({ ...filters, q: filters.q, sort: undefined });

  const importUrl = useMutation({
    mutationFn: () => api.importUrl(url),
    onSuccess: (l) => { toast("Imported"); setUrl(""); setImporting(false); qc.invalidateQueries({ queryKey: ["listings"] }); openListing(l.id); },
    onError: (e) => toast(errMsg(e), true),
  });

  // scroll the hovered/selected card into view when it was picked on the map
  useEffect(() => {
    if (selected == null || mode !== "split") return;
    document.querySelector(`[data-listing="${selected}"]`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [selected, mode]);

  const list = listings.isLoading ? (
    <div className="feed">{Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton" style={{ height: 330 }} />)}</div>
  ) : items.length === 0 ? (
    <Empty title={listBbox ? "Nothing in this part of the map" : "Nothing yet"}>
      {listBbox ? "Move or zoom out the map, or untick “Search as I move the map”."
        : filters.view === "nearly" ? "Nothing misses your searches by a hair right now (up to 5 % over budget, 1 m² short or 300 m outside your areas)."
        : filters.view === "passed" ? "No listing matches your searches with these filters. Try “Everything” or remove a filter."
          : "No listings with these filters."}
    </Empty>
  ) : (
    <>
      <div className={mode === "split" ? "feed feed-split" : "feed"}>
        {items.map((l, i) => (
          <ListingCard key={l.id} l={l} index={i} hot={l.id === hovered || l.id === selected}
            onHover={mode !== "grid" ? setHovered : undefined} onOpen={() => openListing(l.id)} />
        ))}
      </div>
      {total > items.length && (
        <div className="row" style={{ justifyContent: "center", margin: "18px 0" }}>
          {limit < MAX_CARDS
            ? <button className="btn" disabled={listings.isFetching} onClick={() => setLimit(Math.min(limit + PAGE, MAX_CARDS))}>
                {listings.isFetching ? <span className="spinner" /> : null} Show more ({items.length} of {total} shown)</button>
            : <span className="faint small">The first {items.length} of {total} are shown: narrow the filters to see the others.</span>}
        </div>
      )}
    </>
  );

  const map = (
    <ListingsMap items={mapData.data?.items || []} hoveredId={hovered} onHover={setHovered} selectedId={selected}
      onSelect={setSelected} onOpen={openListing} searchAsMove={searchAsMove} onSearchAsMove={setSearchAsMove}
      onBounds={setBbox} fitKey={fitKey} places={places.data} />
  );

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Live feed</h1>
          <p className="page-sub">
            {listings.data ? `${total} listing${total === 1 ? "" : "s"}${total > items.length ? `, ${items.length} shown` : ""}` : "…"}{listBbox ? " in this map area" : ""}
            {mode !== "grid" && mapData.data?.without_position ? ` · ${mapData.data.without_position} without location` : ""} · refreshes every 20 s
            {filters.view === "nearly" ? " · these miss one requirement by a hair: never alerted, never sent" : ""}
          </p>
        </div>
        <div className="page-actions">
          <button className="btn" onClick={() => setImporting((v) => !v)}><Link2 size={15} /> Import a URL</button>
          <div className="seg view-switch" role="tablist" aria-label="View">
            <button className={mode === "grid" ? "on" : ""} onClick={() => setMode("grid")} title="Grid"><LayoutGrid size={15} /></button>
            <button className={`hide-mobile ${mode === "split" ? "on" : ""}`} onClick={() => setMode("split")} title="List + map"><Columns2 size={15} /></button>
            <button className={mode === "map" ? "on" : ""} onClick={() => setMode("map")} title="Map"><MapIcon size={15} /></button>
          </div>
          <button className="btn btn-ghost btn-icon" title="Refresh" onClick={() => { listings.refetch(); mapData.refetch(); }}>
            {listings.isFetching ? <span className="spinner" /> : <RefreshCw size={16} />}</button>
        </div>
      </div>

      {importing && (
        <form className="card card-pad row" style={{ marginBottom: 16 }} onSubmit={(e) => { e.preventDefault(); importUrl.mutate(); }}>
          <input className="input grow" autoFocus placeholder="Paste a PAP / Leboncoin / Lokaviz / Crous / La Carte des Colocs listing URL" value={url} onChange={(e) => setUrl(e.target.value)} />
          <button className="btn btn-primary" disabled={!url || importUrl.isPending}>{importUrl.isPending ? <span className="spinner" /> : "Import"}</button>
        </form>
      )}

      <div className="toolbar">
        <select className="select" style={{ width: "auto" }} value={filters.profile_id ?? ""} onChange={(e) => setFilters({ profile_id: e.target.value ? Number(e.target.value) : null })}>
          <option value="">All searches</option>
          {profiles.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <Seg value={filters.view} onChange={(v) => setFilters({ view: v })} options={[{ value: "passed", label: "Matches" }, { value: "nearly", label: "Nearly" }, { value: "favorite", label: "Saved" }, { value: "all", label: "Everything" }]} />
        <select className="select" style={{ width: "auto" }} value={filters.sort} onChange={(e) => setFilters({ sort: e.target.value as FeedFilters["sort"] })}>
          {SORTS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
        <div className="search-box">
          <Search size={15} />
          <input placeholder="Search text, street, 75011, a listing link…" value={q} onChange={(e) => setQ(e.target.value)} />
          {q && <button onClick={() => setQ("")} aria-label="Clear"><X size={14} /></button>}
        </div>
        <button className={`btn ${chips.length ? "btn-primary" : ""}`} onClick={() => setShowFilters(true)}>
          <SlidersHorizontal size={15} /> Filters{chips.length ? <span className="count-badge">{chips.length}</span> : null}
        </button>
      </div>
      {chips.length > 0 && (
        <div className="active-chips">
          {chips.map((c) => <button key={c.key} className="chip on" onClick={() => setFilters(c.clear)}>{c.label} <X size={12} /></button>)}
          <button className="btn btn-ghost btn-sm" onClick={() => setParams(toParams({ ...fromParams(new URLSearchParams()), view: filters.view, sort: filters.sort, profile_id: filters.profile_id }, params))}>Clear filters</button>
        </div>
      )}

      {mode === "grid" && list}
      {mode === "split" && (
        <div className="split">
          <div className="split-list">{list}</div>
          <div className="split-map">{map}</div>
        </div>
      )}
      {mode === "map" && <div className="full-map">{map}</div>}

      <button className="mobile-view-fab" onClick={() => setMode(mode === "map" ? "grid" : "map")}>
        {mode === "map" ? <><List size={16} /> List</> : <><MapIcon size={16} /> Map</>}
      </button>

      {showFilters && <FilterSheet value={filters} hasPlaces={(places.data?.length || 0) > 0} onClose={() => setShowFilters(false)}
        onApply={(f) => setParams(toParams(f, params), { replace: true })} />}
      {openId && <ListingDetail id={openId} profiles={profiles.data || []} onClose={() => openListing(null)} />}
    </>
  );
}
