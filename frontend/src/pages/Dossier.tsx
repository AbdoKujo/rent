import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { FileText, Link2, Lock, Plus, Trash2, Unlock, Upload, UserPlus } from "lucide-react";
import Preferences from "./Preferences";
import { api, Applicant, documentUrl, Guarantor } from "../api";
import { errMsg, Field, NumInput, Seg, useToast } from "../ui";

const DOC_KINDS = ["id", "student_card", "school_certificate", "payslip", "work_contract", "tax_notice", "guarantor", "visale", "link", "other"];

const BLANK_GUARANTOR: Guarantor = { type: "parent", name: "", relation: "", situation: "", monthly_income: null, dossierfacile_url: "" };
const G_TYPES: { value: Guarantor["type"]; label: string; person: boolean }[] = [
  { value: "parent", label: "Parent", person: true }, { value: "family", label: "Family", person: true },
  { value: "friend", label: "Friend", person: true }, { value: "employer", label: "Employer", person: true },
  { value: "visale", label: "Visale (free, <30)", person: false }, { value: "garantme", label: "Garantme", person: false },
  { value: "cautioneo", label: "Cautioneo", person: false }, { value: "unkle", label: "Unkle", person: false },
  { value: "other", label: "Other", person: true },
];

function Guarantors({ value, onChange }: { value: Guarantor[]; onChange: (g: Guarantor[]) => void }) {
  const total = value.filter((g) => G_TYPES.find((t) => t.value === g.type)?.person).reduce((s, g) => s + (g.monthly_income || 0), 0);
  const upd = (i: number, patch: Partial<Guarantor>) => onChange(value.map((g, j) => (j === i ? { ...g, ...patch } : g)));
  return (
    <div className="guarantors">
      <div className="row">
        <span className="tiny grow">Guarantors{value.length ? ` · ${value.length}` : ""}{total ? ` · ${total.toLocaleString("fr-FR")} €/month together` : ""}</span>
        <button type="button" className="btn btn-sm" onClick={() => onChange([...value, { ...BLANK_GUARANTOR }])}><Plus size={14} /> Add a guarantor</button>
      </div>
      {value.length === 0 && <div className="small faint">No guarantor yet. Under 30? Visale is free and accepted by most landlords: visale.fr</div>}
      {value.map((g, i) => {
        const person = G_TYPES.find((t) => t.value === g.type)?.person;
        return (
          <div key={i} className="guarantor-card">
            <select className="select" value={g.type} onChange={(e) => upd(i, { type: e.target.value as Guarantor["type"] })}>
              {G_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </select>
            {person ? (
              <>
                <input className="input" placeholder="who (ma mère, mon oncle…)" value={g.relation} onChange={(e) => upd(i, { relation: e.target.value })} />
                <input className="input" placeholder="situation (CDI, fonctionnaire, retraité…)" value={g.situation} onChange={(e) => upd(i, { situation: e.target.value })} />
                <NumInput value={g.monthly_income} onChange={(v) => upd(i, { monthly_income: v })} placeholder="net income €/month" />
              </>
            ) : <span className="small faint grow">{g.type === "visale" ? "Free State guarantee from Action Logement: put your Visa certificate in DossierFacile." : "Paid guarantee company."}</span>}
            <button type="button" className="btn btn-ghost btn-icon btn-sm btn-danger" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label="Remove"><Trash2 size={14} /></button>
          </div>
        );
      })}
    </div>
  );
}

function Person({ a }: { a: Applicant }) {
  const withList = (x: Applicant): Applicant => ({
    ...x,
    guarantors: x.guarantors?.length ? x.guarantors
      : x.guarantor_type && x.guarantor_type !== "none"
        ? [{ ...BLANK_GUARANTOR, type: x.guarantor_type === "parents" ? "parent" : (x.guarantor_type as Guarantor["type"]), relation: x.guarantor_type === "parents" ? "mes parents" : "", monthly_income: x.guarantor_income }]
        : [],
  });
  const [p, setP] = useState(() => withList(a));
  useEffect(() => setP(withList(a)), [a]);
  const qc = useQueryClient();
  const toast = useToast();
  const set = <K extends keyof Applicant>(k: K, v: Applicant[K]) => setP((x) => ({ ...x, [k]: v }));
  const save = useMutation({ mutationFn: () => api.updateApplicant(a.id, p), onSuccess: () => { qc.invalidateQueries({ queryKey: ["applicants"] }); toast("Saved"); }, onError: (e) => toast(errMsg(e), true) });
  const del = useMutation({ mutationFn: () => api.deleteApplicant(a.id), onSuccess: () => qc.invalidateQueries({ queryKey: ["applicants"] }) });
  return (
    <div className="card card-pad stack">
      <div className="row">
        <h3 className="section-title" style={{ margin: 0 }}>{p.first_name || "You"} {p.is_primary && <span className="pill pill-blue">main applicant</span>}</h3>
        <span className="grow" />
        {!p.is_primary && <button className="btn btn-ghost btn-sm btn-danger" onClick={() => confirm("Remove this person?") && del.mutate()}><Trash2 size={14} /></button>}
        <button className="btn btn-primary btn-sm" onClick={() => save.mutate()}>Save</button>
      </div>
      <Field label="DossierFacile link" hint="The safest way to share your documents: verified by the State and watermarked. Create it on dossierfacile.logement.gouv.fr">
        <input className="input" placeholder="https://locataire.dossierfacile.logement.gouv.fr/file/…" value={p.dossierfacile_url} onChange={(e) => set("dossierfacile_url", e.target.value)} />
      </Field>
      <div className="grid-4">
        <Field label="First name"><input className="input" value={p.first_name} onChange={(e) => set("first_name", e.target.value)} /></Field>
        <Field label="Last name"><input className="input" value={p.last_name} onChange={(e) => set("last_name", e.target.value)} /></Field>
        <Field label="Age"><NumInput value={p.age} onChange={(v) => set("age", v)} /></Field>
        <Field label="Phone"><input className="input" value={p.phone} onChange={(e) => set("phone", e.target.value)} /></Field>
        <Field label="E-mail"><input className="input" value={p.email} onChange={(e) => set("email", e.target.value)} /></Field>
        <Field label="Situation">
          <select className="select" value={p.situation} onChange={(e) => set("situation", e.target.value)}>
            {["student", "intern", "apprentice", "phd", "employee", "freelance"].map((s) => <option key={s}>{s}</option>)}
          </select>
        </Field>
        <Field label="School / employer"><input className="input" value={p.school_or_employer} onChange={(e) => set("school_or_employer", e.target.value)} /></Field>
        <Field label="Program / job"><input className="input" value={p.program_or_job} onChange={(e) => set("program_or_job", e.target.value)} /></Field>
        <Field label="Monthly income (€)" hint="leave empty if none"><NumInput value={p.monthly_income} onChange={(v) => set("monthly_income", v)} /></Field>
        <Field label="Smoker"><Seg value={p.smoker == null ? "?" : p.smoker ? "y" : "n"} onChange={(v) => set("smoker", v === "?" ? null : v === "y")} options={[{ value: "n", label: "No" }, { value: "y", label: "Yes" }, { value: "?", label: "—" }]} /></Field>
      </div>
      <Guarantors value={p.guarantors} onChange={(g) => set("guarantors", g)} />
      <Field label="About you (the AI can use this, and only this)" hint="Hobbies, rhythm, what makes you a good flatmate/tenant. Nothing here is invented or added by the AI.">
        <textarea className="textarea" rows={4} value={p.about} onChange={(e) => set("about", e.target.value)} />
      </Field>
    </div>
  );
}

export default function Dossier() {
  const qc = useQueryClient();
  const toast = useToast();
  const applicants = useQuery({ queryKey: ["applicants"], queryFn: api.applicants });
  const docs = useQuery({ queryKey: ["documents"], queryFn: api.documents });
  const fileRef = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState("other");
  const [link, setLink] = useState({ name: "", url: "" });
  const inv = () => qc.invalidateQueries({ queryKey: ["documents"] });
  const addPerson = useMutation({ mutationFn: () => api.createApplicant({ first_name: "", situation: "student", guarantor_type: "visale" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["applicants"] }) });
  const upload = useMutation({
    mutationFn: (f: File) => { const fd = new FormData(); fd.append("file", f); fd.append("kind", kind); fd.append("sensitive", "true"); return api.uploadDocument(fd); },
    onSuccess: () => { inv(); toast("Uploaded (kept private, never sent automatically)"); }, onError: (e) => toast(errMsg(e), true),
  });
  const addLink = useMutation({ mutationFn: () => api.addLink({ ...link, sensitive: false }), onSuccess: () => { inv(); setLink({ name: "", url: "" }); } });
  const toggle = useMutation({ mutationFn: (d: { id: number; sensitive: boolean }) => api.patchDocument(d.id, { sensitive: d.sensitive }), onSuccess: inv });
  const del = useMutation({ mutationFn: (id: number) => api.deleteDocument(id), onSuccess: inv });

  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "preferences" ? "preferences" : "dossier";

  return (
    <>
      <div className="page-head">
        <div><h1 className="page-title">Dossier</h1><p className="page-sub">{tab === "dossier"
          ? "Who you are, as landlords and flatmates will read it. Only these facts end up in messages."
          : "What you look for and how you live. It ranks listings for you and is never sent to anyone."}</p></div>
        <div className="page-actions">
          <Seg value={tab} onChange={(v) => setParams(v === "preferences" ? { tab: "preferences" } : {}, { replace: true })}
            options={[{ value: "dossier", label: "My dossier" }, { value: "preferences", label: "My preferences" }]} />
          {tab === "dossier" && <button className="btn" onClick={() => addPerson.mutate()}><UserPlus size={15} /> Add a roommate</button>}
        </div>
      </div>
      {tab === "preferences" ? <Preferences /> : (
      <div className="stack">
        {applicants.data?.map((a) => <Person key={a.id} a={a} />)}

        <div className="card card-pad stack">
          <div className="row"><h3 className="section-title" style={{ margin: 0 }}>Documents</h3><span className="grow" />
            <select className="select" style={{ width: "auto" }} value={kind} onChange={(e) => setKind(e.target.value)}>{DOC_KINDS.map((k) => <option key={k}>{k}</option>)}</select>
            <input ref={fileRef} type="file" hidden onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])} />
            <button className="btn" onClick={() => fileRef.current?.click()}>{upload.isPending ? <span className="spinner" /> : <Upload size={15} />} Upload</button>
          </div>
          <div className="alert alert-info small"><Lock size={16} /><div>Files are <b>private</b> by default (🔒): they are never attached automatically. Only items marked shareable (🔓), like your DossierFacile link, go out with messages. Every message records exactly what it shared.</div></div>
          <form className="row" onSubmit={(e) => { e.preventDefault(); addLink.mutate(); }}>
            <input className="input" style={{ maxWidth: 200 }} placeholder="Link name" value={link.name} onChange={(e) => setLink({ ...link, name: e.target.value })} />
            <input className="input grow" placeholder="https://…" value={link.url} onChange={(e) => setLink({ ...link, url: e.target.value })} />
            <button className="btn" disabled={!link.name || !link.url}><Link2 size={15} /> Add link</button>
          </form>
          {docs.data?.map((d) => (
            <div key={d.id} className="list-item">
              {d.has_file ? <FileText size={18} /> : <Link2 size={18} />}
              <div className="grow">
                <div style={{ fontWeight: 600 }}>{d.has_file ? <a href={documentUrl(d.id)} target="_blank" rel="noreferrer">{d.name}</a> : <a href={d.url || "#"} target="_blank" rel="noreferrer">{d.name}</a>}</div>
                <div className="small faint">{d.kind}{d.size ? ` · ${(d.size / 1024).toFixed(0)} KB` : ""}{d.sha256 ? ` · ${d.sha256.slice(0, 10)}` : ""}</div>
              </div>
              <button className={`btn btn-sm ${d.sensitive ? "" : "btn-go"}`} onClick={() => toggle.mutate({ id: d.id, sensitive: !d.sensitive })}>
                {d.sensitive ? <><Lock size={13} /> private</> : <><Unlock size={13} /> shareable</>}</button>
              <button className="btn btn-ghost btn-sm btn-danger" onClick={() => confirm("Delete?") && del.mutate(d.id)}><Trash2 size={14} /></button>
            </div>
          ))}
          {docs.data?.length === 0 && <div className="faint small"><Plus size={13} /> No documents yet.</div>}
        </div>
      </div>
      )}
    </>
  );
}
