import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { X } from "lucide-react";

export const SOURCE_LABEL: Record<string, string> = {
  crous: "Crous", lokaviz: "Lokaviz", leboncoin: "leboncoin", pap: "PAP", lacartedescolocs: "Carte des Colocs",
};
export const KIND_LABEL: Record<string, string> = {
  room_in_coloc: "Room in a flatshare", solo_apartment: "Flat for me", group_apartment: "Flat for a group",
  student_residence: "Student residence",
};
export const ALL_SOURCES = ["crous", "lokaviz", "leboncoin", "pap", "lacartedescolocs"];

export const euro = (n: number | null | undefined) => (n == null ? "-" : `${Math.round(n).toLocaleString("fr-FR")} €`);
export const m2 = (n: number | null | undefined) => (n == null ? "-" : `${Number.isInteger(n) ? n : n.toFixed(1)} m²`);

export function ago(iso: string | null | undefined): string {
  if (!iso) return "-";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 0) return until(iso);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

export function until(iso: string | null | undefined): string {
  if (!iso) return "-";
  const s = (new Date(iso).getTime() - Date.now()) / 1000;
  if (s <= 0) return "now";
  if (s < 60) return `in ${Math.ceil(s)} s`;
  if (s < 3600) return `in ${Math.ceil(s / 60)} min`;
  return `in ${Math.round(s / 3600)} h`;
}

export function arrondissement(pc: string | null): number | null {
  if (!pc || !/^75\d{3}$/.test(pc)) return null;
  const n = parseInt(pc.slice(2), 10);
  if (n === 116) return 16;
  return n >= 1 && n <= 20 ? n : null;
}

export function Plaque({ postal, city }: { postal: string | null; city?: string | null }) {
  const arr = arrondissement(postal);
  if (arr) {
    return (
      <span className="plaque" title={`Paris ${arr}e`}>
        <small>Arr<sup>t</sup></small>
        <b>{arr}<sup>{arr === 1 ? "er" : "e"}</sup></b>
      </span>
    );
  }
  return (
    <span className="plaque alt">
      <small>{postal || "—"}</small>
      <b style={{ fontSize: 13 }}>{(city || "").slice(0, 14) || "?"}</b>
    </span>
  );
}

export function Roundel({ score, size }: { score: number | null; size?: "lg" }) {
  const cls = score == null ? "s-lo" : score >= 70 ? "s-hi" : score >= 50 ? "s-mid" : "s-lo";
  return <span className={`roundel ${cls} ${size || ""}`} title="match score">{score ?? "–"}</span>;
}

export function SourceTag({ source }: { source: string }) {
  return <span className={`src-tag src-${source}`}>{SOURCE_LABEL[source] || source}</span>;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <em>{hint}</em>}
    </label>
  );
}

export function Seg<T extends string>({ value, options, onChange }: {
  value: T; options: { value: T; label: string; cls?: string }[]; onChange: (v: T) => void;
}) {
  return (
    <div className="seg">
      {options.map((o) => (
        <button key={o.value} type="button" className={value === o.value ? `on ${o.cls || ""}` : ""} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Chips({ values, options, onChange, labels }: {
  values: string[]; options: string[]; onChange: (v: string[]) => void; labels?: Record<string, string>;
}) {
  return (
    <div className="chips">
      {options.map((o) => {
        const on = values.includes(o);
        return (
          <button key={o} type="button" className={`chip ${on ? "on" : ""}`}
            onClick={() => onChange(on ? values.filter((v) => v !== o) : [...values, o])}>
            {labels?.[o] || o}
          </button>
        );
      })}
    </div>
  );
}

/** Comma-separated list input */
export function ListInput({ value, onChange, placeholder }: { value: string[]; onChange: (v: string[]) => void; placeholder?: string }) {
  const [text, setText] = useState(value.join(", "));
  useEffect(() => setText(value.join(", ")), [value.join("|")]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <input className="input" value={text} placeholder={placeholder}
      onChange={(e) => setText(e.target.value)}
      onBlur={() => onChange(text.split(",").map((s) => s.trim()).filter(Boolean))} />
  );
}

export function NumInput({ value, onChange, placeholder, step }: {
  value: number | null; onChange: (v: number | null) => void; placeholder?: string; step?: number;
}) {
  return (
    <input className="input mono" type="number" inputMode="decimal" step={step ?? 1} value={value ?? ""} placeholder={placeholder}
      onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />
  );
}

export function Drawer({ onClose, title, children, actions }: { onClose: () => void; title: ReactNode; children: ReactNode; actions?: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
  }, [onClose]);
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-head">
          <button className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close"><X size={18} /></button>
          <div className="grow" style={{ fontWeight: 700, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{title}</div>
          {actions}
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  );
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="empty card">
      {icon}
      <h3>{title}</h3>
      <div>{children}</div>
    </div>
  );
}

/* ---------------------------------------------------------------- toasts */
type Toast = { id: number; text: string; err?: boolean };
const ToastCtx = createContext<(text: string, err?: boolean) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((text: string, err = false) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text, err }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), err ? 7000 : 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts">
        {toasts.map((t) => <div key={t.id} className={`toast ${t.err ? "err" : ""}`}>{t.text}</div>)}
      </div>
    </ToastCtx.Provider>
  );
}

export const errMsg = (e: unknown) => (e instanceof Error ? e.message : String(e));
