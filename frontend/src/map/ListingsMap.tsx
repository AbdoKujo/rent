import { useEffect, useMemo, useRef } from "react";
import { GeoJSONSource, Marker, Popup } from "maplibre-gl";
import type { MapItem, Place } from "../api";
import { SOURCE_LABEL } from "../ui";
import { LayerPanel, useBaseMap, usePersistedLayers } from "./BaseMap";
import { boundsOf, escapeHtml, onReady } from "./core";

type Props = {
  items: MapItem[];
  hoveredId: number | null;
  onHover: (id: number | null) => void;
  selectedId: number | null;
  onSelect: (id: number | null) => void;
  onOpen: (id: number) => void;
  searchAsMove: boolean;
  onSearchAsMove: (v: boolean) => void;
  onBounds: (bbox: number[] | null) => void;
  fitKey: string;
  places?: Place[];
};

const scoreClass = (s: number | null) => (s == null ? "s-lo" : s >= 70 ? "s-hi" : s >= 50 ? "s-mid" : "s-lo");
const euro = (n: number | null) => (n == null ? "?" : `${Math.round(n).toLocaleString("fr-FR")} €`);
const arrLabel = (pc: string | null) => {
  if (!pc || !/^75\d{3}$/.test(pc)) return pc || "?";
  const n = pc === "75116" ? 16 : parseInt(pc.slice(2), 10);
  return `${n}${n === 1 ? "er" : "e"}`;
};

function el(tag: string, cls: string, html = "") {
  const e = document.createElement(tag);
  e.className = cls;
  e.innerHTML = html;
  return e;
}

export default function ListingsMap(p: Props) {
  const [layers, toggle] = usePersistedLayers();
  const { ref, map, ready, loading } = useBaseMap({ layers });
  const pins = useRef(new Map<string, { marker: Marker; inner: HTMLElement }>());
  const areas = useRef(new Map<string, Marker>());
  const placeMarkers = useRef<Marker[]>([]);
  const popup = useRef<Popup | null>(null);
  const shellRef = useRef<HTMLDivElement>(null);
  const cb = useRef(p);
  cb.current = p;
  const byId = useMemo(() => new Map(p.items.map((i) => [i.id, i])), [p.items]);
  const byIdRef = useRef(byId);
  byIdRef.current = byId;

  // ------------------------------------------------------------ data -> sources
  useEffect(() => {
    if (!map || !ready) return;
    onReady(map, () => {
      const points: GeoJSON.FeatureCollection = {
        type: "FeatureCollection",
        features: p.items.filter((i) => i.precision !== "area").map((i) => ({
          type: "Feature", geometry: { type: "Point", coordinates: [i.lon, i.lat] },
          properties: { id: i.id, price: i.price ?? 99999, score: i.score ?? -1, approx: i.precision === "street" ? 1 : 0 },
        })),
      };
      const src = map.getSource("listings") as GeoJSONSource | undefined;
      if (src) src.setData(points);
      else {
        map.addSource("listings", {
          type: "geojson", data: points, cluster: true, clusterRadius: 46, clusterMaxZoom: 15,
          clusterProperties: { min_price: ["min", ["get", "price"]], best: ["max", ["get", "score"]] },
        });
        map.addLayer({ id: "listings-anchor", type: "circle", source: "listings", paint: { "circle-radius": 1, "circle-opacity": 0 } });
        map.addSource("halo", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        map.addLayer({
          id: "halo", type: "circle", source: "halo",
          paint: { "circle-radius": 26, "circle-color": "#f2c230", "circle-opacity": 0.28, "circle-stroke-color": "#f2c230", "circle-stroke-width": 2 },
        });
        map.on("render", schedule);
        const zoomClass = () => shellRef.current?.classList.toggle("zoomed-out", map.getZoom() < 12.2);
        map.on("zoomend", zoomClass);
        zoomClass();
        map.on("moveend", (e) => {
          if (!(e as { originalEvent?: unknown }).originalEvent || !cb.current.searchAsMove) return;
          clearTimeout(boundsTimer.current);
          boundsTimer.current = window.setTimeout(() => {
            const b = map.getBounds();
            cb.current.onBounds([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]);
          }, 350);
        });
      }
      drawAreas();
      schedule();
    });
  }, [map, ready, p.items]); // eslint-disable-line react-hooks/exhaustive-deps
  const boundsTimer = useRef<number>();

  // ------------------------------------------------------------ HTML markers for points & clusters
  const frame = useRef(0);
  function schedule() {
    if (frame.current) return;
    frame.current = requestAnimationFrame(() => { frame.current = 0; updatePins(); });
  }

  function updatePins() {
    if (!map || !map.getSource("listings") || !map.isSourceLoaded("listings")) return;
    const seen = new Set<string>();
    for (const f of map.querySourceFeatures("listings")) {
      const props = f.properties as Record<string, number>;
      const coords = (f.geometry as GeoJSON.Point).coordinates as [number, number];
      const key = props.cluster ? `c${props.cluster_id}` : `l${props.id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      let entry = pins.current.get(key);
      if (!entry) {
        const wrap = el("div", "pin-wrap");
        let inner: HTMLElement;
        if (props.cluster) {
          inner = el("div", `pin cluster ${scoreClass(props.best >= 0 ? props.best : null)}`,
            `<b>${props.point_count}</b><span>from ${euro(props.min_price >= 99999 ? null : props.min_price)}</span>`);
          wrap.addEventListener("click", (e) => {
            e.stopPropagation();
            (map.getSource("listings") as GeoJSONSource).getClusterExpansionZoom(props.cluster_id)
              .then((z) => map.easeTo({ center: coords, zoom: Math.min(z + 0.3, 17), duration: 550 }));
          });
        } else {
          const item = byIdRef.current.get(props.id);
          inner = el("div", `pin ${scoreClass(item?.score ?? null)} ${props.approx ? "approx" : ""} ${item?.status === "seen" ? "seen" : ""}`,
            `${euro(item?.price ?? null)}${item?.status === "favorite" ? "<i>♥</i>" : ""}`);
          if (props.approx) inner.title = "Street known, not the exact number (±200 m)";
          wrap.addEventListener("mouseenter", () => cb.current.onHover(props.id));
          wrap.addEventListener("mouseleave", () => cb.current.onHover(null));
          wrap.addEventListener("click", (e) => { e.stopPropagation(); cb.current.onSelect(props.id); });
        }
        wrap.appendChild(inner);
        const marker = new Marker({ element: wrap, anchor: "bottom" }).setLngLat(coords).addTo(map);
        entry = { marker, inner };
        pins.current.set(key, entry);
      }
      if (!props.cluster) entry.inner.classList.toggle("hot", props.id === cb.current.hoveredId || props.id === cb.current.selectedId);
    }
    for (const [key, entry] of pins.current) {
      if (!seen.has(key)) { entry.marker.remove(); pins.current.delete(key); }
    }
  }

  // items changed: cached point markers may show stale prices -> rebuild them
  useEffect(() => {
    for (const entry of pins.current.values()) entry.marker.remove();
    pins.current.clear();
  }, [p.items]);

  // ------------------------------------------------------------ area bubbles (address unknown)
  function drawAreas() {
    if (!map) return;
    for (const m of areas.current.values()) m.remove();
    areas.current.clear();
    const groups = new Map<string, MapItem[]>();
    for (const i of p.items.filter((x) => x.precision === "area")) {
      const key = i.area || `${i.lon.toFixed(3)},${i.lat.toFixed(3)}`;
      groups.set(key, [...(groups.get(key) || []), i]);
    }
    for (const [key, list] of groups) {
      const lon = list.reduce((s, i) => s + i.lon, 0) / list.length;
      const lat = list.reduce((s, i) => s + i.lat, 0) / list.length;
      const label = /^75\d{3}$/.test(key) ? arrLabel(key) : (list[0].city || key);
      const best = Math.max(...list.map((i) => i.score ?? -1));
      const wrap = el("div", "area-wrap");
      const bubble = el("div", `area-bubble ${scoreClass(best >= 0 ? best : null)}`,
        `<b>${list.length}</b><span>${escapeHtml(label)}</span>`);
      bubble.title = `${list.length} listing(s) somewhere in ${label}: exact address not given`;
      wrap.appendChild(bubble);
      const arrN = /^75\d{3}$/.test(key) ? (key === "75116" ? 16 : parseInt(key.slice(2), 10)) : null;
      wrap.addEventListener("mouseenter", () => { if (arrN && map.getSource("arr")) map.setFeatureState({ source: "arr", id: arrN }, { hot: true }); });
      wrap.addEventListener("mouseleave", () => { if (arrN && map.getSource("arr")) map.setFeatureState({ source: "arr", id: arrN }, { hot: false }); });
      wrap.addEventListener("click", (e) => {
        e.stopPropagation();
        popup.current?.remove();
        const box = el("div", "map-list");
        box.appendChild(el("div", "map-list-head", `<b>${list.length}</b> in ${escapeHtml(label)} <span>address not given</span>`));
        list.slice(0, 8).forEach((i) => {
          const row = el("button", "map-list-row", `${i.image ? `<img src="${escapeHtml(i.image)}" referrerpolicy="no-referrer">` : "<div class='noimg'></div>"}
            <div><b>${euro(i.price)}</b> · ${i.surface ? `${i.surface} m²` : ""}<div class="t">${escapeHtml(i.title)}</div></div>`);
          row.addEventListener("click", () => cb.current.onOpen(i.id));
          row.addEventListener("mouseenter", () => cb.current.onHover(i.id));
          box.appendChild(row);
        });
        popup.current = new Popup({ offset: 22, maxWidth: "320px", className: "map-popup" }).setLngLat([lon, lat]).setDOMContent(box).addTo(map);
      });
      areas.current.set(key, new Marker({ element: wrap, anchor: "center" }).setLngLat([lon, lat]).addTo(map));
    }
  }

  // ------------------------------------------------------------ hover halo (works even inside clusters)
  useEffect(() => {
    if (!map || !ready) return;
    const src = map.getSource("halo") as GeoJSONSource | undefined;
    const item = p.hoveredId != null ? byId.get(p.hoveredId) : undefined;
    src?.setData({ type: "FeatureCollection", features: item ? [{ type: "Feature", geometry: { type: "Point", coordinates: [item.lon, item.lat] }, properties: {} }] : [] });
    for (const [key, entry] of pins.current) {
      if (key.startsWith("l")) entry.inner.classList.toggle("hot", Number(key.slice(1)) === p.hoveredId || Number(key.slice(1)) === p.selectedId);
    }
  }, [map, ready, p.hoveredId, p.selectedId, byId]);

  // ------------------------------------------------------------ selected: mini card popup
  useEffect(() => {
    if (!map || !ready) return;
    popup.current?.remove();
    const item = p.selectedId != null ? byId.get(p.selectedId) : undefined;
    if (!item) return;
    const card = el("div", "map-card", `
      ${item.image ? `<img src="${escapeHtml(item.image)}" referrerpolicy="no-referrer" alt="">` : ""}
      <div class="map-card-body">
        <div class="row"><span class="src-tag src-${item.source}">${escapeHtml(SOURCE_LABEL[item.source] || item.source)}</span>
          <span class="roundel ${scoreClass(item.score)}" style="width:28px;height:28px;font-size:11px;margin-left:auto">${item.score ?? "–"}</span></div>
        <div class="price">${euro(item.price)} <span>${item.surface ? `${item.surface} m²` : ""}${item.price && item.surface ? ` · ${Math.round(item.price / item.surface)} €/m²` : ""}</span></div>
        <div class="t">${escapeHtml(item.title)}</div>
        ${item.commute ? `<div class="c">${item.commute.mode === "transit" ? "" : "≈"}${item.commute.minutes} min to ${escapeHtml(item.commute.name)}</div>` : ""}
        ${item.precision !== "exact" ? `<div class="c">${item.precision === "street" ? "Street known (±200 m)" : "Area only"}</div>` : ""}
      </div>`);
    const open = el("button", "btn btn-primary btn-sm", "Open listing");
    open.addEventListener("click", () => cb.current.onOpen(item.id));
    card.querySelector(".map-card-body")!.appendChild(open);
    const pop = new Popup({ offset: 30, maxWidth: "300px", className: "map-popup", focusAfterOpen: false })
      .setLngLat([item.lon, item.lat]).setDOMContent(card).addTo(map);
    pop.on("close", () => { if (cb.current.selectedId === item.id) cb.current.onSelect(null); });
    popup.current = pop;
    if (!map.getBounds().contains([item.lon, item.lat])) map.easeTo({ center: [item.lon, item.lat], duration: 500 });
  }, [map, ready, p.selectedId]); // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------ fit to results
  useEffect(() => {
    if (!map || !ready || p.searchAsMove || !p.items.length) return;
    const b = boundsOf(p.items.map((i) => [i.lon, i.lat]));
    if (b) map.fitBounds(b, { padding: { top: 70, bottom: 50, left: 50, right: 50 }, maxZoom: 15, duration: 700 });
  }, [map, ready, p.fitKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------ my places
  useEffect(() => {
    if (!map || !ready) return;
    placeMarkers.current.forEach((m) => m.remove());
    placeMarkers.current = layers.places ? (p.places || []).filter((pl) => pl.lat != null && pl.lon != null).map((pl) => {
      const e = el("div", "place-pin", `<span>★</span><b>${escapeHtml(pl.name)}</b>`);
      return new Marker({ element: e, anchor: "bottom" }).setLngLat([pl.lon!, pl.lat!]).addTo(map);
    }) : [];
  }, [map, ready, p.places, layers.places]);

  useEffect(() => () => { pins.current.forEach((e) => e.marker.remove()); areas.current.forEach((m) => m.remove()); }, []);

  return (
    <div className="map-shell" ref={shellRef}>
      <div ref={ref} className="map-canvas" onClick={() => p.selectedId && p.onSelect(null)} />
      <label className="map-chip search-move">
        <input type="checkbox" checked={p.searchAsMove} onChange={(e) => { p.onSearchAsMove(e.target.checked); if (!e.target.checked) p.onBounds(null); else if (map) { const b = map.getBounds(); p.onBounds([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]); } }} />
        Search as I move the map
      </label>
      <LayerPanel layers={layers} onToggle={toggle} loading={loading} extra={
        <button className={`layer-row ${layers.places ? "on" : ""}`} onClick={() => toggle("places")}>
          <span className="layer-dot" style={{ background: "#f2c230" }} />★<span className="grow">My places</span><span className="switch" aria-hidden />
        </button>} />
      <div className="map-legend">
        <span><i className="lg s-hi" />great match</span><span><i className="lg s-mid" />good</span>
        <span><i className="lg dashed" />±200 m</span><span><i className="lg area" />area only</span>
      </div>
    </div>
  );
}
