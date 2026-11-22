import { useEffect, useMemo, useRef, useState } from "react";
import { GeoJSONSource, Popup } from "maplibre-gl";
import type { MapLayerMouseEvent } from "maplibre-gl";
import { Eraser, Hand, MousePointerClick, PenLine, Search, X } from "lucide-react";
import { LayerPanel, useBaseMap, usePersistedLayers } from "./BaseMap";
import { boundsOf, firstSymbolLayer, FONT, FONT_BOLD, onReady, simplifyPath } from "./core";
import { ArrProps, CommuneProps, DEPARTEMENTS, searchCommunes, useArrondissements, useCommunes } from "./data";

export interface CommuneSel { code: string; name: string; postal_codes: string[]; center: [number, number]; bbox: number[]; dep?: string }
export interface Zone { name: string; ring: [number, number][] }
export interface AreaValue { postal_codes: string[]; communes: CommuneSel[]; zones: Zone[]; bbox: Record<string, number> | null }

const arrCodes = (n: number) => (n === 16 ? ["75016", "75116"] : [`750${String(n).padStart(2, "0")}`]);
const arrOfCode = (pc: string) => (pc === "75116" ? 16 : /^750\d\d$/.test(pc) ? parseInt(pc.slice(3), 10) : null);
const communeId = (code: string) => parseInt(code.replace("A", "0").replace("B", "1"), 10);

type Mode = "click" | "draw" | "pan";

function computeBbox(v: Omit<AreaValue, "bbox">, arr: GeoJSON.FeatureCollection | undefined): AreaValue["bbox"] {
  const boxes: number[][] = [];
  const arrNs = new Set(v.postal_codes.map(arrOfCode).filter(Boolean) as number[]);
  arr?.features.forEach((f) => { const p = f.properties as ArrProps; if (arrNs.has(p.n)) boxes.push(p.bbox); });
  v.communes.forEach((c) => c.bbox && boxes.push(c.bbox));
  v.zones.forEach((z) => { const xs = z.ring.map((p) => p[0]), ys = z.ring.map((p) => p[1]); boxes.push([Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]); });
  if (!boxes.length) return null;
  return { lon_min: Math.min(...boxes.map((b) => b[0])), lat_min: Math.min(...boxes.map((b) => b[1])), lon_max: Math.max(...boxes.map((b) => b[2])), lat_max: Math.max(...boxes.map((b) => b[3])) };
}

export default function AreaPicker({ value, onChange }: { value: AreaValue; onChange: (v: AreaValue) => void }) {
  const [layers, toggleLayer] = usePersistedLayers();
  const { ref, map, ready, loading } = useBaseMap({ layers: { ...layers, arrondissements: false }, nav: true });
  const arr = useArrondissements();
  const [mode, setMode] = useState<Mode>("click");
  const [deps, setDeps] = useState<string[]>(() => Array.from(new Set(["92", "93", "94", ...value.communes.map((c) => c.dep || c.code.slice(0, 2))])));
  const communeQueries = DEPARTEMENTS.map((d) => ({ dep: d.code, q: useCommunes(d.code, deps.includes(d.code)) })); // eslint-disable-line react-hooks/rules-of-hooks
  const [tip, setTip] = useState<{ x: number; y: number; text: string; sub: string } | null>(null);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<{ kind: "arr" | "commune"; label: string; sub: string; arr?: ArrProps; commune?: CommuneProps }[]>([]);
  const [drawing, setDrawing] = useState<[number, number][]>([]);
  const valueRef = useRef(value);
  valueRef.current = value;
  const arrRef = useRef(arr.data);
  arrRef.current = arr.data;

  const emit = (v: Omit<AreaValue, "bbox">) => onChange({ ...v, bbox: computeBbox(v, arrRef.current) });

  const toggleArr = (n: number) => {
    const v = valueRef.current;
    const codes = arrCodes(n);
    const on = codes.some((c) => v.postal_codes.includes(c));
    emit({ ...v, postal_codes: on ? v.postal_codes.filter((c) => !codes.includes(c)) : [...v.postal_codes, ...codes] });
  };
  const toggleCommune = (c: CommuneProps) => {
    const v = valueRef.current;
    const on = v.communes.some((x) => x.code === c.code);
    emit({ ...v, communes: on ? v.communes.filter((x) => x.code !== c.code)
      : [...v.communes, { code: c.code, name: c.name, postal_codes: c.postal_codes, center: c.center, bbox: c.bbox, dep: c.dep }] });
  };

  // ------------------------------------------------------------ layers
  useEffect(() => {
    if (!map || !ready || !arr.data) return;
    onReady(map, () => {
      if (map.getSource("pick-arr")) return;
      const before = firstSymbolLayer(map);
      map.addSource("pick-arr", { type: "geojson", data: arr.data! });
      map.addLayer({ id: "pick-arr-fill", type: "fill", source: "pick-arr", paint: {
        "fill-color": "#1f3f86",
        "fill-opacity": ["case", ["boolean", ["feature-state", "sel"], false], ["case", ["boolean", ["feature-state", "hot"], false], 0.5, 0.38], ["boolean", ["feature-state", "hot"], false], 0.14, 0.02],
      } }, before);
      map.addLayer({ id: "pick-arr-line", type: "line", source: "pick-arr", paint: {
        "line-color": "#1f3f86", "line-width": ["case", ["boolean", ["feature-state", "sel"], false], 2.2, 0.9], "line-opacity": 0.7 } }, before);
      map.addLayer({ id: "pick-arr-label", type: "symbol", source: "pick-arr", layout: {
        "text-field": ["get", "name"], "text-font": FONT_BOLD, "text-size": ["interpolate", ["linear"], ["zoom"], 10, 11, 13, 17], "text-allow-overlap": false },
        paint: { "text-color": "#1f3f86", "text-halo-color": "#ffffff", "text-halo-width": 1.5 } });
      map.addSource("zones", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addLayer({ id: "zones-fill", type: "fill", source: "zones", paint: { "fill-color": "#e0a21b", "fill-opacity": 0.22 } });
      map.addLayer({ id: "zones-line", type: "line", source: "zones", paint: { "line-color": "#c27c00", "line-width": 2.2, "line-dasharray": [2, 1.2] } });
      map.addLayer({ id: "zones-label", type: "symbol", source: "zones", layout: { "text-field": ["get", "name"], "text-font": FONT_BOLD, "text-size": 12 },
        paint: { "text-color": "#8a5a00", "text-halo-color": "#ffffff", "text-halo-width": 1.5 } });

      const hover = (src: string, layer: string, label: (p: Record<string, unknown>) => [string, string]) => {
        let hot: number | null = null;
        map.on("mousemove", layer, (e: MapLayerMouseEvent) => {
          const f = e.features?.[0];
          if (!f || f.id == null) return;
          if (hot !== null && hot !== f.id) map.setFeatureState({ source: src, id: hot }, { hot: false });
          hot = f.id as number;
          map.setFeatureState({ source: src, id: hot }, { hot: true });
          map.getCanvas().style.cursor = "pointer";
          const [text, sub] = label(f.properties as Record<string, unknown>);
          setTip({ x: e.point.x, y: e.point.y, text, sub });
        });
        map.on("mouseleave", layer, () => {
          if (hot !== null) map.setFeatureState({ source: src, id: hot }, { hot: false });
          hot = null;
          map.getCanvas().style.cursor = "";
          setTip(null);
        });
      };
      hover("pick-arr", "pick-arr-fill", (p) => [`Paris ${p.name}`, String(p.label || "")]);
      map.on("click", "pick-arr-fill", (e: MapLayerMouseEvent) => {
        if (modeRef.current !== "click") return;
        const p = e.features?.[0]?.properties as ArrProps | undefined;
        if (p) toggleArr(p.n);
      });
      map.on("click", "zones-fill", (e: MapLayerMouseEvent) => {
        if (modeRef.current !== "click") return;
        const idx = (e.features?.[0]?.properties as { idx: number } | undefined)?.idx;
        if (idx == null) return;
        const box = document.createElement("div");
        box.className = "map-zone-pop";
        box.innerHTML = `<b>${valueRef.current.zones[idx]?.name || "Zone"}</b>`;
        const btn = document.createElement("button");
        btn.className = "btn btn-sm btn-danger";
        btn.textContent = "Remove zone";
        btn.onclick = () => { pop.remove(); const v = valueRef.current; emit({ ...v, zones: v.zones.filter((_, i) => i !== idx) }); };
        box.appendChild(btn);
        const pop = new Popup({ className: "map-popup", offset: 6 }).setLngLat(e.lngLat).setDOMContent(box).addTo(map);
        e.originalEvent.stopPropagation();
      });
      syncState();
    });
  }, [map, ready, arr.data]); // eslint-disable-line react-hooks/exhaustive-deps

  // communes per département
  const communeData = communeQueries.map((c) => c.q.data);
  useEffect(() => {
    if (!map || !ready) return;
    onReady(map, () => {
      communeQueries.forEach(({ dep, q: query }) => {
        const src = `pick-com-${dep}`;
        const visible = deps.includes(dep);
        if (!query.data) return;
        if (!map.getSource(src)) {
          const before = map.getLayer("pick-arr-fill") ? "pick-arr-fill" : firstSymbolLayer(map);
          map.addSource(src, { type: "geojson", data: query.data });
          map.addLayer({ id: `${src}-fill`, type: "fill", source: src, paint: {
            "fill-color": "#0e7a4d",
            "fill-opacity": ["case", ["boolean", ["feature-state", "sel"], false], ["case", ["boolean", ["feature-state", "hot"], false], 0.5, 0.36], ["boolean", ["feature-state", "hot"], false], 0.14, 0.02],
          } }, before);
          map.addLayer({ id: `${src}-line`, type: "line", source: src, paint: {
            "line-color": "#0e7a4d", "line-width": ["case", ["boolean", ["feature-state", "sel"], false], 1.8, 0.5], "line-opacity": 0.6 } }, before);
          map.addLayer({ id: `${src}-label`, type: "symbol", source: src, minzoom: 10.6, layout: {
            "text-field": ["get", "name"], "text-font": FONT, "text-size": 11 },
            paint: { "text-color": "#0b5a39", "text-halo-color": "#ffffff", "text-halo-width": 1.3 } });
          let hot: number | null = null;
          map.on("mousemove", `${src}-fill`, (e: MapLayerMouseEvent) => {
            const f = e.features?.[0];
            if (!f || f.id == null) return;
            if (hot !== null && hot !== f.id) map.setFeatureState({ source: src, id: hot }, { hot: false });
            hot = f.id as number;
            map.setFeatureState({ source: src, id: hot }, { hot: true });
            map.getCanvas().style.cursor = "pointer";
            const p = f.properties as unknown as { name: string; postal_codes: string };
            const pcs = (() => { try { return (JSON.parse(p.postal_codes) as string[]).join(", "); } catch { return ""; } })();
            setTip({ x: e.point.x, y: e.point.y, text: p.name, sub: pcs });
          });
          map.on("mouseleave", `${src}-fill`, () => { if (hot !== null) map.setFeatureState({ source: src, id: hot }, { hot: false }); hot = null; map.getCanvas().style.cursor = ""; setTip(null); });
          map.on("click", `${src}-fill`, (e: MapLayerMouseEvent) => {
            if (modeRef.current !== "click") return;
            const raw = e.features?.[0]?.properties as Record<string, string> | undefined;
            if (!raw) return;
            const parse = <T,>(s: string): T => (typeof s === "string" ? JSON.parse(s) : s) as T;
            toggleCommune({ code: raw.code, name: raw.name, dep: raw.dep, postal_codes: parse<string[]>(raw.postal_codes),
              center: parse<[number, number]>(raw.center), bbox: parse<number[]>(raw.bbox), population: null });
          });
        }
        for (const suffix of ["fill", "line", "label"]) map.setLayoutProperty(`${src}-${suffix}`, "visibility", visible ? "visible" : "none");
      });
      syncState();
    });
  }, [map, ready, deps.join(","), ...communeData]); // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------ selection -> feature state
  const modeRef = useRef<Mode>(mode);
  modeRef.current = mode;
  function syncState() {
    if (!map) return;
    const v = valueRef.current;
    if (map.getSource("pick-arr")) {
      for (let n = 1; n <= 20; n++) map.setFeatureState({ source: "pick-arr", id: n }, { sel: arrCodes(n).some((c) => v.postal_codes.includes(c)) });
    }
    const selected = new Set(v.communes.map((c) => c.code));
    communeQueries.forEach(({ dep, q: query }) => {
      const src = `pick-com-${dep}`;
      if (!map.getSource(src) || !query.data) return;
      query.data.features.forEach((f) => {
        const code = (f.properties as CommuneProps).code;
        map.setFeatureState({ source: src, id: communeId(code) }, { sel: selected.has(code) });
      });
    });
    const zones = map.getSource("zones") as GeoJSONSource | undefined;
    zones?.setData({ type: "FeatureCollection", features: v.zones.map((z, idx) => ({
      type: "Feature", geometry: { type: "Polygon", coordinates: [[...z.ring, z.ring[0]]] }, properties: { name: z.name, idx } })) });
  }
  useEffect(() => { if (map && ready) syncState(); }, [value, map, ready]); // eslint-disable-line react-hooks/exhaustive-deps

  // fit to the current selection once
  const fitted = useRef(false);
  useEffect(() => {
    if (!map || !ready || fitted.current || !arr.data) return;
    fitted.current = true;
    const b = value.bbox;
    if (b) map.fitBounds([[b.lon_min, b.lat_min], [b.lon_max, b.lat_max]], { padding: 40, duration: 0, maxZoom: 13 });
  }, [map, ready, arr.data]); // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------ freehand drawing (lasso)
  useEffect(() => {
    if (!map) return;
    if (mode === "draw") { map.dragPan.disable(); map.getCanvas().style.cursor = "crosshair"; }
    else { map.dragPan.enable(); map.getCanvas().style.cursor = ""; }
  }, [map, mode]);
  const drawingRef = useRef<[number, number][]>([]);
  const onPointerDown = (e: React.PointerEvent) => {
    if (mode !== "draw") return;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    drawingRef.current = [[e.clientX - r.left, e.clientY - r.top]];
    setDrawing(drawingRef.current);
  };
  const onPointerMove = (e: React.PointerEvent) => {
    if (mode !== "draw" || !drawingRef.current.length) return;
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    const next = simplifyPath([...drawingRef.current, [e.clientX - r.left, e.clientY - r.top]], 4);
    drawingRef.current = next;
    setDrawing(next);
  };
  const onPointerUp = () => {
    if (mode !== "draw" || !map) return;
    const pts = simplifyPath(drawingRef.current, 9);
    drawingRef.current = [];
    setDrawing([]);
    if (pts.length < 4) return;
    const ring = pts.map(([x, y]) => { const ll = map.unproject([x, y]); return [Number(ll.lng.toFixed(5)), Number(ll.lat.toFixed(5))] as [number, number]; });
    const v = valueRef.current;
    emit({ ...v, zones: [...v.zones, { name: `Zone ${v.zones.length + 1}`, ring }] });
    setMode("click");
  };

  // ------------------------------------------------------------ search (arrondissement number/name or commune)
  useEffect(() => {
    const term = q.trim().toLowerCase();
    if (term.length < 1) { setResults([]); return; }
    const t = setTimeout(async () => {
      const arrHits = (arr.data?.features || []).map((f) => f.properties as ArrProps)
        .filter((p) => String(p.n) === term.replace(/(er|e|ème)$/, "") || p.label?.toLowerCase().includes(term) || p.code.startsWith(term))
        .map((p) => ({ kind: "arr" as const, label: `Paris ${p.name}`, sub: p.label, arr: p }));
      let communeHits: { kind: "commune"; label: string; sub: string; commune: CommuneProps }[] = [];
      if (term.length >= 2 && !/^\d{1,2}(er|e)?$/.test(term)) {
        try { communeHits = (await searchCommunes(term)).map((c) => ({ kind: "commune", label: c.name, sub: `${c.postal_codes.slice(0, 3).join(", ")} · ${c.dep}`, commune: c })); } catch { /* offline */ }
      }
      setResults([...arrHits.slice(0, 4), ...communeHits].slice(0, 9));
    }, 180);
    return () => clearTimeout(t);
  }, [q, arr.data]);

  const pick = (r: (typeof results)[number]) => {
    if (r.arr) { toggleArr(r.arr.n); map?.fitBounds([[r.arr.bbox[0], r.arr.bbox[1]], [r.arr.bbox[2], r.arr.bbox[3]]], { padding: 80, duration: 700, maxZoom: 14 }); }
    if (r.commune) {
      if (!deps.includes(r.commune.dep)) setDeps((d) => [...d, r.commune!.dep]);
      toggleCommune(r.commune);
      map?.fitBounds([[r.commune.bbox[0], r.commune.bbox[1]], [r.commune.bbox[2], r.commune.bbox[3]]], { padding: 80, duration: 700, maxZoom: 13.5 });
    }
    setQ(""); setResults([]);
  };

  const selectedArrs = useMemo(() => Array.from(new Set(value.postal_codes.map(arrOfCode).filter(Boolean) as number[])).sort((a, b) => a - b), [value.postal_codes]);
  const selectAllParis = () => { const v = valueRef.current; emit({ ...v, postal_codes: Array.from(new Set([...v.postal_codes, ...Array.from({ length: 20 }, (_, i) => arrCodes(i + 1)).flat()])) }); };
  const clearAll = () => emit({ postal_codes: [], communes: [], zones: [] });
  const fitSelection = () => {
    const pts: [number, number][] = [];
    const b = value.bbox;
    if (b) { pts.push([b.lon_min, b.lat_min], [b.lon_max, b.lat_max]); }
    const bounds = boundsOf(pts);
    if (bounds && map) map.fitBounds(bounds, { padding: 50, duration: 700, maxZoom: 14 });
  };
  const empty = !value.postal_codes.length && !value.communes.length && !value.zones.length;

  return (
    <div className="area-picker">
      <div className="area-toolbar">
        <div className="seg">
          <button type="button" className={mode === "click" ? "on" : ""} onClick={() => setMode("click")} title="Click areas to add/remove"><MousePointerClick size={14} /> Select</button>
          <button type="button" className={mode === "draw" ? "on go" : ""} onClick={() => setMode(mode === "draw" ? "click" : "draw")} title="Draw a zone with your mouse or finger"><PenLine size={14} /> Draw a zone</button>
          <button type="button" className={mode === "pan" ? "on" : ""} onClick={() => setMode("pan")} title="Just move the map"><Hand size={14} /></button>
        </div>
        <div className="area-search">
          <Search size={15} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="11e, Bastille, Boulogne, 94300…" onKeyDown={(e) => { if (e.key === "Enter" && results[0]) { e.preventDefault(); pick(results[0]); } }} />
          {results.length > 0 && (
            <div className="area-results">
              {results.map((r, i) => (
                <button type="button" key={i} onClick={() => pick(r)}>
                  <span className={`kind ${r.kind}`}>{r.kind === "arr" ? "Paris" : "Ville"}</span><b>{r.label}</b><span className="faint">{r.sub}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
      <div className="area-deps">
        <span className="tiny">Show cities in</span>
        {DEPARTEMENTS.map((d) => (
          <button type="button" key={d.code} className={`chip ${deps.includes(d.code) ? "on" : ""}`} title={d.name}
            onClick={() => setDeps((x) => (x.includes(d.code) ? x.filter((c) => c !== d.code) : [...x, d.code]))}>
            {d.code}{communeQueries.find((c) => c.dep === d.code)?.q.isFetching ? " …" : ""}
          </button>
        ))}
      </div>
      <div className="map-shell picker">
        <div ref={ref} className="map-canvas" />
        {mode === "draw" && (
          <div className="draw-overlay" onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}>
            <svg width="100%" height="100%">
              {drawing.length > 1 && <polygon points={drawing.map((p) => p.join(",")).join(" ")} className="lasso" />}
            </svg>
            {!drawing.length && <div className="draw-hint"><PenLine size={15} /> Press and draw around the area you want, then release</div>}
          </div>
        )}
        {tip && mode !== "draw" && (
          <div className="map-hover-tip" style={{ left: tip.x + 14, top: tip.y + 14 }}><b>{tip.text}</b>{tip.sub && <span>{tip.sub}</span>}</div>
        )}
        <LayerPanel layers={layers} onToggle={toggleLayer} loading={loading} />
        <div className="area-quick">
          <button type="button" className="map-chip" onClick={selectAllParis}>All Paris</button>
          {!empty && <button type="button" className="map-chip" onClick={fitSelection}>Zoom to selection</button>}
          {!empty && <button type="button" className="map-chip" onClick={clearAll}><Eraser size={13} /> Clear</button>}
        </div>
      </div>
      <div className="area-summary">
        {empty && <span className="faint small">Nothing selected = everywhere the platforms search (Paris by default). Click arrondissements or cities, or draw a zone.</span>}
        {selectedArrs.map((n) => (
          <button type="button" key={n} className="plaque plaque-chip" onClick={() => toggleArr(n)} title="Remove">
            <small>Arr<sup>t</sup></small><b>{n}<sup>{n === 1 ? "er" : "e"}</sup></b><X size={11} className="x" />
          </button>
        ))}
        {value.communes.map((c) => (
          <button type="button" key={c.code} className="chip on commune-chip" onClick={() => toggleCommune({ ...c, dep: c.dep || c.code.slice(0, 2), population: null })}>
            {c.name} <X size={12} />
          </button>
        ))}
        {value.zones.map((z, i) => (
          <span key={i} className="chip zone-chip">
            <input value={z.name} onChange={(e) => emit({ ...value, zones: value.zones.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })} />
            <button type="button" onClick={() => emit({ ...value, zones: value.zones.filter((_, j) => j !== i) })}><X size={12} /></button>
          </span>
        ))}
      </div>
    </div>
  );
}
