// Map core: base style, transport layers (metro/RER/tram/train/Vélib'), shared helpers.
import { LngLatBounds, Map as MlMap, Popup, setWorkerUrl } from "maplibre-gl";
import type { MapLayerMouseEvent } from "maplibre-gl";
// MapLibre 6 loads its web worker from a separate file; point it at the real file so it
// works both with Vite's dev pre-bundling and in the production build.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";

setWorkerUrl(workerUrl);

export const STYLE_LIGHT = "https://tiles.openfreemap.org/styles/positron";
export const STYLE_DARK = "https://tiles.openfreemap.org/styles/dark";
export const FONT = ["Noto Sans Regular"];
export const FONT_BOLD = ["Noto Sans Bold"];
export const PARIS_BOUNDS: [[number, number], [number, number]] = [[2.224, 48.815], [2.47, 48.902]];

export const isDark = () => window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;

export type LayerKey = "metro" | "rer" | "tram" | "train" | "velib" | "arrondissements" | "places";
export type LayerState = Record<LayerKey, boolean>;
export const DEFAULT_LAYERS: LayerState = { metro: true, rer: true, tram: false, train: false, velib: false, arrondissements: true, places: true };

const LAYERS_KEY = "rent.map.layers";
export function loadLayers(): LayerState {
  try { return { ...DEFAULT_LAYERS, ...JSON.parse(localStorage.getItem(LAYERS_KEY) || "{}") }; } catch { return DEFAULT_LAYERS; }
}
export function saveLayers(s: LayerState) { try { localStorage.setItem(LAYERS_KEY, JSON.stringify(s)); } catch { /* private mode */ } }

export function createMap(container: HTMLElement, opts: { bounds?: [[number, number], [number, number]]; interactive?: boolean } = {}) {
  const map = new MlMap({
    container,
    style: isDark() ? STYLE_DARK : STYLE_LIGHT,
    bounds: opts.bounds || PARIS_BOUNDS,
    fitBoundsOptions: { padding: 20 },
    attributionControl: { compact: true },
    dragRotate: false,
    pitchWithRotate: false,
    interactive: opts.interactive ?? true,
    fadeDuration: 150,
  });
  map.touchZoomRotate.disableRotation();
  readyMaps.set(map, false);
  map.on("load", () => { readyMaps.set(map, true); warmPalette(map); });
  return map;
}

/** Tint the basemap towards the app's paper palette (only if the layers exist). */
function warmPalette(map: MlMap) {
  if (isDark()) return;
  const set = (id: string, prop: string, value: string) => { if (map.getLayer(id)) try { map.setPaintProperty(id, prop as never, value as never); } catch { /* ignore */ } };
  set("background", "background-color", "#f4efe4");
  set("water", "fill-color", "#cfdbe6");
  set("park", "fill-color", "#e3e8d3");
}

export function firstSymbolLayer(map: MlMap): string | undefined {
  return map.getStyle().layers?.find((l) => l.type === "symbol")?.id;
}

// "load" fires once; isStyleLoaded() is false whenever tiles are still loading, so we keep our own flag.
const readyMaps = new WeakMap<MlMap, boolean>();

export function onReady(map: MlMap, fn: () => void) {
  if (readyMaps.get(map)) fn(); else map.once("load", fn);
}

// ---------------------------------------------------------------- transport layers

export function ensureTransit(map: MlMap, data: { lines: GeoJSON.FeatureCollection; stations: GeoJSON.FeatureCollection }) {
  if (map.getSource("transit-lines")) return;
  const before = firstSymbolLayer(map);
  map.addSource("transit-lines", { type: "geojson", data: data.lines });
  map.addSource("transit-stations", { type: "geojson", data: data.stations });
  map.addLayer({
    id: "transit-lines-casing", type: "line", source: "transit-lines",
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": isDark() ? "#0c1424" : "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 1.6, 13, 3.6, 16, 6], "line-opacity": 0.8 },
  }, before);
  map.addLayer({
    id: "transit-lines", type: "line", source: "transit-lines",
    layout: { "line-join": "round", "line-cap": "round" },
    paint: {
      "line-color": ["get", "color"],
      "line-width": ["interpolate", ["linear"], ["zoom"], 10, ["match", ["get", "mode"], "rer", 1.6, 0.9], 13, ["match", ["get", "mode"], "rer", 3, 2], 16, 4],
      "line-opacity": 0.9,
    },
  }, before);
  map.addLayer({
    id: "transit-stations", type: "circle", source: "transit-stations", minzoom: 11.5,
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 11.5, 1.8, 14, 4, 17, 6.5],
      "circle-color": isDark() ? "#152039" : "#ffffff",
      "circle-stroke-color": ["get", "color"],
      "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 11.5, 1, 15, 2.2],
    },
  });
  map.addLayer({
    id: "transit-labels", type: "symbol", source: "transit-stations", minzoom: 13.6,
    layout: {
      "text-field": ["format", ["get", "name"], {}, "\n", {}, ["get", "label"], { "font-scale": 0.85, "text-color": ["get", "color"] }],
      "text-font": FONT, "text-size": 11, "text-offset": [0, 0.9], "text-anchor": "top", "text-max-width": 9,
    },
    paint: { "text-color": isDark() ? "#e8e2d2" : "#24304d", "text-halo-color": isDark() ? "#0c1424" : "#ffffff", "text-halo-width": 1.4 },
  });
  const popup = new Popup({ closeButton: false, offset: 10, className: "map-tip" });
  map.on("mouseenter", "transit-stations", (e: MapLayerMouseEvent) => {
    map.getCanvas().style.cursor = "pointer";
    const p = e.features?.[0]?.properties as { name: string; mode: string; lines: string } | undefined;
    if (!p) return;
    const lines = (() => { try { return JSON.parse(p.lines) as string[]; } catch { return []; } })();
    popup.setLngLat(e.lngLat).setHTML(`<b>${escapeHtml(p.name)}</b><span>${p.mode.toUpperCase()} ${lines.map(escapeHtml).join(" · ")}</span>`).addTo(map);
  });
  map.on("mouseleave", "transit-stations", () => { map.getCanvas().style.cursor = ""; popup.remove(); });
}

export function ensureVelib(map: MlMap, data: GeoJSON.FeatureCollection) {
  const src = map.getSource("velib") as unknown as { setData?: (d: GeoJSON.FeatureCollection) => void } | undefined;
  if (src?.setData) { src.setData(data); return; }
  map.addSource("velib", { type: "geojson", data });
  map.addLayer({
    id: "velib", type: "circle", source: "velib", minzoom: 12,
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 12, 2.2, 15, 5, 17, 9],
      "circle-color": ["case", ["==", ["coalesce", ["get", "bikes"], 1], 0], "#b9c2bf", "#2a9d8f"],
      "circle-stroke-color": "#ffffff", "circle-stroke-width": 1, "circle-opacity": 0.9,
    },
  });
  map.addLayer({
    id: "velib-count", type: "symbol", source: "velib", minzoom: 15.2,
    layout: { "text-field": ["to-string", ["coalesce", ["get", "bikes"], ""]], "text-font": FONT_BOLD, "text-size": 9, "text-allow-overlap": true },
    paint: { "text-color": "#ffffff" },
  });
  const popup = new Popup({ closeButton: false, offset: 8, className: "map-tip" });
  map.on("mouseenter", "velib", (e: MapLayerMouseEvent) => {
    map.getCanvas().style.cursor = "pointer";
    const p = e.features?.[0]?.properties as { name: string; bikes?: number; ebikes?: number; docks?: number } | undefined;
    if (!p) return;
    const live = p.bikes != null ? `${p.bikes} bikes${p.ebikes ? ` (${p.ebikes} e-bikes)` : ""} · ${p.docks ?? "?"} free docks` : "live status unavailable";
    popup.setLngLat(e.lngLat).setHTML(`<b>Vélib' · ${escapeHtml(p.name)}</b><span>${live}</span>`).addTo(map);
  });
  map.on("mouseleave", "velib", () => { map.getCanvas().style.cursor = ""; popup.remove(); });
}

export function ensureArrondissements(map: MlMap, data: GeoJSON.FeatureCollection, opts: { labels?: boolean } = {}) {
  if (map.getSource("arr")) return;
  const before = firstSymbolLayer(map);
  map.addSource("arr", { type: "geojson", data, promoteId: "n" });
  map.addLayer({
    id: "arr-fill", type: "fill", source: "arr",
    paint: { "fill-color": "#1f3f86", "fill-opacity": ["case", ["boolean", ["feature-state", "hot"], false], 0.14, 0] },
  }, before);
  map.addLayer({
    id: "arr-line", type: "line", source: "arr",
    paint: { "line-color": "#1f3f86", "line-opacity": 0.35, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.6, 14, 1.4], "line-dasharray": [3, 2] },
  }, before);
  if (opts.labels) {
    map.addLayer({
      id: "arr-label", type: "symbol", source: "arr", maxzoom: 14,
      layout: { "text-field": ["get", "name"], "text-font": FONT_BOLD, "text-size": ["interpolate", ["linear"], ["zoom"], 10, 10, 13, 15] },
      paint: { "text-color": "#1f3f86", "text-opacity": 0.45, "text-halo-color": "#ffffff", "text-halo-width": 1 },
    });
  }
}

export function applyLayerVisibility(map: MlMap, s: LayerState) {
  const vis = (id: string, on: boolean) => { if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none"); };
  const modes = (["metro", "rer", "tram", "train"] as const).filter((m) => s[m]);
  const modeFilter = ["in", ["get", "mode"], ["literal", modes]] as never;
  for (const id of ["transit-lines-casing", "transit-lines", "transit-stations", "transit-labels"]) {
    if (map.getLayer(id)) { map.setFilter(id, modeFilter); vis(id, modes.length > 0); }
  }
  vis("velib", s.velib); vis("velib-count", s.velib);
  vis("arr-line", s.arrondissements); vis("arr-label", s.arrondissements);
}

// ---------------------------------------------------------------- helpers

export function escapeHtml(s: string) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
}

export function boundsOf(points: [number, number][]): LngLatBounds | null {
  if (!points.length) return null;
  const b = new LngLatBounds(points[0], points[0]);
  points.forEach((p) => b.extend(p));
  return b;
}

export function haversineM(a: [number, number], b: [number, number]) {
  const R = 6371000, rad = Math.PI / 180;
  const dLat = (b[1] - a[1]) * rad, dLon = (b[0] - a[0]) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * rad) * Math.cos(b[1] * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

/** Simplify a hand-drawn path (screen-space distance) to keep zones light. */
export function simplifyPath(points: [number, number][], minStep: number): [number, number][] {
  const out: [number, number][] = [];
  for (const p of points) {
    const last = out[out.length - 1];
    if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) >= minStep) out.push(p);
  }
  return out;
}
