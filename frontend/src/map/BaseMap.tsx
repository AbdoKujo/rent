import { useEffect, useRef, useState } from "react";
import { Map as MlMap, NavigationControl } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { Bike, Layers, MapPinned, TramFront, TrainFront, TrainTrack } from "lucide-react";
import {
  applyLayerVisibility, createMap, ensureArrondissements, ensureTransit, ensureVelib, LayerKey, LayerState, loadLayers,
  onReady, saveLayers,
} from "./core";
import { useArrondissements, useTransit, useVelib } from "./data";

/** Creates a MapLibre map in `ref` and keeps the transport layers in sync with `layers`. */
export function useBaseMap(opts: { layers: LayerState; arrLabels?: boolean; bounds?: [[number, number], [number, number]]; nav?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<MlMap | null>(null);
  const [ready, setReady] = useState(false);
  const { layers } = opts;
  const wantTransit = layers.metro || layers.rer || layers.tram || layers.train;
  const transit = useTransit(wantTransit);
  const velib = useVelib(layers.velib);
  const arr = useArrondissements();

  useEffect(() => {
    if (!ref.current) return;
    const m = createMap(ref.current, { bounds: opts.bounds });
    if (opts.nav !== false) m.addControl(new NavigationControl({ showCompass: false }), "bottom-right");
    m.on("load", () => setReady(true));
    setMap(m);
    const ro = new ResizeObserver(() => m.resize());
    ro.observe(ref.current);
    return () => { ro.disconnect(); m.remove(); setMap(null); setReady(false); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (map && ready && arr.data) onReady(map, () => { ensureArrondissements(map, arr.data!, { labels: opts.arrLabels }); applyLayerVisibility(map, layers); }); },
    [map, ready, arr.data]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (map && ready && transit.data) onReady(map, () => { ensureTransit(map, transit.data!); applyLayerVisibility(map, layers); }); },
    [map, ready, transit.data]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (map && ready && velib.data) onReady(map, () => { ensureVelib(map, velib.data!); applyLayerVisibility(map, layers); }); },
    [map, ready, velib.data]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (map && ready) applyLayerVisibility(map, layers); }, [map, ready, layers]);

  return { ref, map, ready, loading: (wantTransit && transit.isLoading) || (layers.velib && velib.isLoading) };
}

export function usePersistedLayers(): [LayerState, (k: LayerKey) => void] {
  const [layers, setLayers] = useState<LayerState>(loadLayers);
  const toggle = (k: LayerKey) => setLayers((s) => { const n = { ...s, [k]: !s[k] }; saveLayers(n); return n; });
  return [layers, toggle];
}

const ITEMS: { key: LayerKey; label: string; icon: JSX.Element; dot: string }[] = [
  { key: "metro", label: "Metro", icon: <TrainFront size={15} />, dot: "#ffcd00" },
  { key: "rer", label: "RER", icon: <TrainTrack size={15} />, dot: "#e3051c" },
  { key: "tram", label: "Tram", icon: <TramFront size={15} />, dot: "#0064b0" },
  { key: "train", label: "Transilien", icon: <TrainTrack size={15} />, dot: "#8d5e2a" },
  { key: "velib", label: "Vélib'", icon: <Bike size={15} />, dot: "#2a9d8f" },
  { key: "arrondissements", label: "Arrondissements", icon: <MapPinned size={15} />, dot: "#1f3f86" },
];

export function LayerPanel({ layers, onToggle, loading, extra }: { layers: LayerState; onToggle: (k: LayerKey) => void; loading?: boolean; extra?: JSX.Element }) {
  const [open, setOpen] = useState(false);
  const on = ITEMS.filter((i) => layers[i.key]).length;
  return (
    <div className={`map-layers ${open ? "open" : ""}`}>
      <button className="map-fab" onClick={() => setOpen((v) => !v)} title="Layers" aria-expanded={open}>
        {loading ? <span className="spinner" /> : <Layers size={17} />}<span className="map-fab-n">{on}</span>
      </button>
      {open && (
        <div className="map-layers-panel">
          <div className="tiny" style={{ marginBottom: 6 }}>Show on map</div>
          {ITEMS.map((i) => (
            <button key={i.key} className={`layer-row ${layers[i.key] ? "on" : ""}`} onClick={() => onToggle(i.key)}>
              <span className="layer-dot" style={{ background: i.dot }} />{i.icon}<span className="grow">{i.label}</span>
              <span className="switch" aria-hidden />
            </button>
          ))}
          {extra}
        </div>
      )}
    </div>
  );
}
