// Pieces shared by "My preferences" (Dossier) and the search editor: what I don't want,
// features to require / like / avoid, and the order of the three parts of the score.

import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp } from "lucide-react";
import { api, FeatureWish, Pillar } from "../api";

export const PILLAR_HINT: Record<Pillar, string> = {
  price: "how far under your budget",
  travel: "time to the places you go, by how often you go",
  comfort: "surface, nice-to-haves found, energy class",
};
const WEIGHTS = [50, 33, 17];
const EXCLUSION_HINT: Record<string, string> = {
  sublet: "the platform says so, or the text does",
  short_stay: "shorter than the minimum stay",
  other_profile: "girls only, boys only, students refused, students only: uses “Who I am”",
  host_room: "chez l'habitant, intergenerational",
  services: "rent against babysitting, presence, housework",
  coliving: "coliving, apart-hotels, hostels",
  wanted_ad: "people looking for a flat, not offering one",
};

export const useOptions = () => useQuery({ queryKey: ["profileOptions"], queryFn: api.profileOptions, staleTime: Infinity });
export const useFeatures = () => useQuery({ queryKey: ["features"], queryFn: api.profileFeatures, staleTime: Infinity });

export function ExclusionList({ value, onChange, disabled }: {
  value: Record<string, boolean>; onChange: (v: Record<string, boolean>) => void; disabled?: boolean;
}) {
  const options = useOptions();
  return (
    <div className="excl-list">
      {options.data?.exclusions.map((x) => (
        <label key={x.key} className={`check excl ${disabled ? "is-disabled" : ""}`}>
          <input type="checkbox" disabled={disabled} checked={!!value[x.key]} onChange={(e) => {
            const next = { ...value };
            if (e.target.checked) next[x.key] = true; else delete next[x.key];
            onChange(next);
          }} />
          <span><b>{x.label}</b><em>{EXCLUSION_HINT[x.key]}</em></span>
        </label>
      ))}
    </div>
  );
}

/** mode "want": click cycles none, must have, nice to have. mode "avoid": click toggles avoid. */
export function FeaturePicker({ value, onChange, mode, disabled }: {
  value: Record<string, FeatureWish>; onChange: (v: Record<string, FeatureWish>) => void; mode: "want" | "avoid"; disabled?: boolean;
}) {
  const features = useFeatures();
  const click = (key: string) => {
    const cur = value[key];
    const next = { ...value };
    if (mode === "avoid") {
      if (cur === "avoid") delete next[key]; else next[key] = "avoid";
    } else if (cur === "must") next[key] = "nice";
    else if (cur === "nice") delete next[key];
    else next[key] = "must";
    onChange(next);
  };
  const shown = (features.data || []).filter((f) => (mode === "avoid" ? value[f.key] !== "must" && value[f.key] !== "nice" : value[f.key] !== "avoid"));
  return (
    <div className="row" style={{ gap: 6 }}>
      {shown.map((f) => {
        const state = mode === "avoid" ? (value[f.key] === "avoid" ? "avoid" : "") : (value[f.key] || "");
        return <button key={f.key} type="button" disabled={disabled} className={`feat ${state}`} onClick={() => click(f.key)}
          title={mode === "avoid" ? "Click: skip listings that mention it" : "Click: must have, then nice to have, then don't care"}>{f.label}</button>;
      })}
    </div>
  );
}

export function PriorityOrder({ value, onChange, disabled }: { value: Pillar[]; onChange: (v: Pillar[]) => void; disabled?: boolean }) {
  const options = useOptions();
  const label = (k: Pillar) => options.data?.pillars.find((p) => p.key === k)?.label || k;
  const all: Pillar[] = ["price", "travel", "comfort"];
  const order = [...value.filter((p) => all.includes(p)), ...all.filter((p) => !value.includes(p))];
  const move = (i: number, d: number) => {
    const next = [...order];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    onChange(next);
  };
  return (
    <div className="prio">
      {order.map((k, i) => (
        <div key={k} className="prio-row">
          <span className="prio-rank">{i + 1}</span>
          <div className="grow"><b>{label(k)}</b><div className="small faint">{PILLAR_HINT[k]}</div></div>
          <span className="mono small">{WEIGHTS[i]} %</span>
          <button type="button" className="btn btn-ghost btn-icon btn-sm" disabled={disabled || i === 0} aria-label="Move up" onClick={() => move(i, -1)}><ArrowUp size={14} /></button>
          <button type="button" className="btn btn-ghost btn-icon btn-sm" disabled={disabled || i === order.length - 1} aria-label="Move down" onClick={() => move(i, 1)}><ArrowDown size={14} /></button>
        </div>
      ))}
    </div>
  );
}
