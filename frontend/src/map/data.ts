// Map data hooks (cached by React Query; the backend caches the open data on disk).
import { useQuery } from "@tanstack/react-query";

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`/api${path}`, { credentials: "same-origin", headers: { "X-Requested-With": "rent" } });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

export interface ArrProps { code: string; n: number; name: string; label: string; bbox: number[] }
export interface CommuneProps { code: string; name: string; dep: string; postal_codes: string[]; population: number | null; center: [number, number]; bbox: number[] }
export type TransitData = { lines: GeoJSON.FeatureCollection; stations: GeoJSON.FeatureCollection };
export interface StationProps { name: string; mode: string; lines: string[]; label: string; color: string }

const DAY = 24 * 3600_000;

export const useArrondissements = () =>
  useQuery({ queryKey: ["geo", "arr"], queryFn: () => getJson<GeoJSON.FeatureCollection>("/geo/arrondissements"), staleTime: DAY });

export const useCommunes = (dep: string, enabled = true) =>
  useQuery({ queryKey: ["geo", "communes", dep], queryFn: () => getJson<GeoJSON.FeatureCollection>(`/geo/communes?dep=${dep}`), staleTime: DAY, enabled });

export const useTransit = (enabled = true) =>
  useQuery({ queryKey: ["geo", "transit"], queryFn: () => getJson<TransitData>("/geo/transit"), staleTime: DAY, enabled });

export const useVelib = (enabled: boolean) =>
  useQuery({ queryKey: ["geo", "velib"], queryFn: () => getJson<GeoJSON.FeatureCollection>("/geo/velib"), enabled, refetchInterval: enabled ? 60_000 : false });

export const searchCommunes = (q: string) => getJson<CommuneProps[]>(`/geo/communes/search?q=${encodeURIComponent(q)}`);

export const DEPARTEMENTS = [
  { code: "92", name: "Hauts-de-Seine" }, { code: "93", name: "Seine-Saint-Denis" }, { code: "94", name: "Val-de-Marne" },
  { code: "78", name: "Yvelines" }, { code: "91", name: "Essonne" }, { code: "95", name: "Val-d'Oise" }, { code: "77", name: "Seine-et-Marne" },
];
