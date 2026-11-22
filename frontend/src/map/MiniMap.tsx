import { useEffect, useMemo } from "react";
import { Marker } from "maplibre-gl";
import type { Listing, Place } from "../api";
import { useBaseMap } from "./BaseMap";
import { DEFAULT_LAYERS, escapeHtml, firstSymbolLayer, haversineM, onReady } from "./core";
import { ArrProps, StationProps, useArrondissements, useTransit } from "./data";

const arrN = (pc: string | null) => (!pc ? null : pc === "75116" ? 16 : /^750\d\d$/.test(pc) ? parseInt(pc.slice(3), 10) : null);

export interface NearStation { name: string; mode: string; lines: string[]; color: string; meters: number; minutes: number }

/** Nearest metro/RER/tram/train stations, with walking time (~80 m/min, ×1.25 for real streets). */
export function useNearestStations(point: [number, number] | null, max = 5): NearStation[] {
  const transit = useTransit(!!point);
  return useMemo(() => {
    if (!point || !transit.data) return [];
    return transit.data.stations.features
      .map((f) => {
        const p = f.properties as unknown as StationProps;
        const meters = haversineM(point, (f.geometry as GeoJSON.Point).coordinates as [number, number]) * 1.25;
        return { name: p.name, mode: p.mode, lines: p.lines, color: p.color, meters, minutes: Math.max(1, Math.round(meters / 80)) };
      })
      .filter((s) => s.meters < 1500)
      .sort((a, b) => a.meters - b.meters)
      .filter((s, i, arr) => arr.findIndex((x) => x.name === s.name && x.mode === s.mode) === i)
      .slice(0, max);
  }, [point, transit.data, max]);
}

export function listingPoint(l: Listing, arr?: GeoJSON.FeatureCollection): [number, number] | null {
  if (l.lat != null && l.lon != null) return [l.lon, l.lat];
  const n = arrN(l.postal_code);
  const f = n ? arr?.features.find((x) => (x.properties as ArrProps).n === n) : undefined;
  if (f) { const b = (f.properties as ArrProps).bbox; return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]; }
  return null;
}

export default function MiniMap({ listing, places }: { listing: Listing; places?: Place[] }) {
  const arr = useArrondissements();
  const point = listingPoint(listing, arr.data);
  const precision = listing.geo_precision;
  const { ref, map, ready } = useBaseMap({
    layers: { ...DEFAULT_LAYERS, tram: true, arrondissements: false },
    bounds: point ? [[point[0] - 0.012, point[1] - 0.007], [point[0] + 0.012, point[1] + 0.007]] : undefined,
  });

  useEffect(() => {
    if (!map || !ready || !point) return;
    const markers: Marker[] = [];
    onReady(map, () => {
      const n = arrN(listing.postal_code);
      if (precision === "area" && n && arr.data && !map.getSource("mini-area")) {
        const f = arr.data.features.find((x) => (x.properties as ArrProps).n === n);
        if (f) {
          map.addSource("mini-area", { type: "geojson", data: f });
          map.addLayer({ id: "mini-area", type: "fill", source: "mini-area", paint: { "fill-color": "#1f3f86", "fill-opacity": 0.16 } }, firstSymbolLayer(map));
          map.addLayer({ id: "mini-area-line", type: "line", source: "mini-area", paint: { "line-color": "#1f3f86", "line-width": 2, "line-dasharray": [2, 1] } });
          const b = (f.properties as ArrProps).bbox;
          map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: 20, duration: 0 });
        }
      } else if (precision === "street" && !map.getSource("mini-circle")) {
        const ring: [number, number][] = Array.from({ length: 48 }, (_, i) => {
          const a = (i / 48) * Math.PI * 2;
          return [point[0] + (200 / 73000) * Math.cos(a), point[1] + (200 / 111000) * Math.sin(a)];
        });
        map.addSource("mini-circle", { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[...ring, ring[0]]] } } });
        map.addLayer({ id: "mini-circle", type: "fill", source: "mini-circle", paint: { "fill-color": "#1f3f86", "fill-opacity": 0.12 } });
        map.addLayer({ id: "mini-circle-line", type: "line", source: "mini-circle", paint: { "line-color": "#1f3f86", "line-width": 1.5, "line-dasharray": [2, 1] } });
      }
      if (precision !== "area") {
        const e = document.createElement("div");
        e.innerHTML = `<div class="pin s-mid">${listing.price ? `${Math.round(listing.price)} €` : "●"}</div>`;
        markers.push(new Marker({ element: e, anchor: "bottom" }).setLngLat(point).addTo(map));
      }
      (places || []).filter((p) => p.lat != null && p.lon != null).forEach((p) => {
        const e = document.createElement("div");
        e.className = "place-pin";
        e.innerHTML = `<span>★</span><b>${escapeHtml(p.name)}</b>`;
        markers.push(new Marker({ element: e, anchor: "bottom" }).setLngLat([p.lon!, p.lat!]).addTo(map));
      });
    });
    return () => markers.forEach((m) => m.remove());
  }, [map, ready, point?.[0], point?.[1], precision, arr.data, places]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!point) return null;
  return (
    <div className="map-shell mini">
      <div ref={ref} className="map-canvas" />
      <div className="mini-badge">{precision === "exact" ? "Exact address" : precision === "street" ? "Street known · ±200 m" : "Area only: address not given"}</div>
    </div>
  );
}
