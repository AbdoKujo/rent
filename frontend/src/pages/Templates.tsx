import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Eye, Plus, Scissors, Send, Trash2 } from "lucide-react";
import { api, msgWeight, PlatformLimit, TemplateDraft, TemplatePreview, TemplateVersion } from "../api";
import { Chips, errMsg, Field, KIND_LABEL, useToast } from "../ui";

const fmt = (n: number) => n.toLocaleString("en-US");

/** How a text counts on each site that limits messages: "fits PAP (997 / 1,000)", "too long for PAP (1,442 / 1,000)". */
function LengthNote({ text, platforms, limits }: { text: string; platforms: string[]; limits: PlatformLimit[] }) {
  const w = msgWeight(text);
  const relevant = limits.filter((l) => l.limit && (platforms.length === 0 || platforms.includes(l.name)));
  return (
    <div className="len-note small">
      <span className="mono">{fmt(w)}</span> characters
      {relevant.map((l) => (
        <span key={l.name} className={w > (l.limit || 0) ? "len-over" : "len-ok"}>
          {w > (l.limit || 0) ? `too long for ${l.label} (${fmt(w)} / ${fmt(l.limit!)})` : `fits ${l.label} (${fmt(w)} / ${fmt(l.limit!)})`}
        </span>
      ))}
      {/\{[a-z_]+\}/.test(text) && <span className="faint">placeholders change the final length: see the preview</span>}
    </div>
  );
}

function Stats({ s }: { s?: { sent: number; replies: number } }) {
  if (!s || !s.sent) return <span className="small faint">not sent yet</span>;
  return <span className="small faint">{s.sent} sent · {s.replies} {s.replies === 1 ? "reply" : "replies"}</span>;
}

/** Applications refused as too long (nothing was sent) that one of your versions fits now. */
function TooLongOffer() {
  const qc = useQueryClient();
  const toast = useToast();
  const offer = useQuery({ queryKey: ["too-long"], queryFn: api.tooLong });
  const send = useMutation({
    mutationFn: () => api.resendFitting((offer.data || []).map((o) => o.id)),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["too-long"] }); qc.invalidateQueries({ queryKey: ["applications"] }); toast(`${r.queued} sent to your browser`); },
    onError: (e) => toast(errMsg(e), true),
  });
  const items = offer.data || [];
  if (!items.length) return null;
  return (
    <div className="alert alert-warn"><Scissors size={18} /><div className="grow">
      <b>{items.length} application{items.length > 1 ? "s" : ""} refused as too long, and a version fits now.</b> Nothing reached them, so sending again is safe.
      <ul>{items.slice(0, 5).map((o) => <li key={o.id}>{o.platform_label}: {o.title.slice(0, 60)}, with your “{o.version}” version ({fmt(o.weight)} characters)</li>)}</ul>
      <button className="btn btn-sm btn-go" style={{ marginTop: 8 }} disabled={send.isPending} onClick={() => send.mutate()}><Send size={14} /> Send {items.length > 1 ? "them" : "it"}</button>
    </div></div>
  );
}

export default function Templates() {
  const qc = useQueryClient();
  const toast = useToast();
  const templates = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const ph = useQuery({ queryKey: ["placeholders"], queryFn: api.placeholders });
  const limitsQ = useQuery({ queryKey: ["template-limits"], queryFn: api.templateLimits });
  const status = useQuery({ queryKey: ["status"], queryFn: api.status, refetchInterval: 15_000 });
  const listings = useQuery({ queryKey: ["listings", "for-preview"], queryFn: () => api.listings({ limit: 30, matched: "all" }) });
  const [selected, setSelected] = useState<number | null>(null);
  const [t, setT] = useState<TemplateDraft | null>(null);
  const [listingId, setListingId] = useState<number | "">("");
  const [preview, setPreview] = useState<TemplatePreview | null>(null);
  const [shortTo, setShortTo] = useState<number>(1000);
  const bodyRef = useRef<HTMLTextAreaElement>(null);
  const seeded = useRef<number | null>(null);
  const limits = limitsQ.data?.platforms || [];
  const known = limits.filter((l) => l.limit);
  const labels = Object.fromEntries(limits.map((l) => [l.name, l.label]));
  const current = templates.data?.find((x) => x.id === selected);

  useEffect(() => {
    if (selected == null && templates.data?.length) setSelected(templates.data[0].id);
  }, [templates.data, selected]);
  useEffect(() => { // filled once per template (a refetch never overwrites what you're typing)
    if (current && seeded.current !== current.id) {
      seeded.current = current.id;
      const { id, updated_at, stats, ...rest } = current; void id; void updated_at; void stats;
      setT({ ...rest, versions: rest.versions || [] });
      setPreview(null);
    }
  }, [current]);
  useEffect(() => { if (known.length) setShortTo(Math.min(...known.map((l) => l.limit!))); }, [limitsQ.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = useMutation({
    mutationFn: () => (selected ? api.updateTemplate(selected, t!) : api.createTemplate(t!)),
    onSuccess: (x) => {
      const { id, updated_at, stats, ...rest } = x; void id; void updated_at; void stats;
      setT(rest); seeded.current = x.id;
      qc.invalidateQueries({ queryKey: ["templates"] }); qc.invalidateQueries({ queryKey: ["too-long"] }); qc.invalidateQueries({ queryKey: ["applications"] });
      setSelected(x.id); toast("Template saved");
    },
    onError: (e) => toast(errMsg(e), true),
  });
  const create = useMutation({
    mutationFn: () => api.createTemplate({ name: "New template", kind: "any", language: "fr", subject: "", body: "Bonjour,\n\n", versions: [], ai_personalize: true }),
    onSuccess: (x) => { qc.invalidateQueries({ queryKey: ["templates"] }); setSelected(x.id); },
  });
  const del = useMutation({ mutationFn: () => api.deleteTemplate(selected!), onSuccess: () => { setSelected(null); seeded.current = null; qc.invalidateQueries({ queryKey: ["templates"] }); } });
  const prev = useMutation({
    mutationFn: (use_ai: boolean) => api.previewTemplate(selected!, { listing_id: Number(listingId), body: t!.body, versions: t!.versions, use_ai }),
    onSuccess: setPreview, onError: (e) => toast(errMsg(e), true),
  });
  const shorten = useMutation({
    mutationFn: () => api.shortenTemplate(selected!, t!.body, shortTo),
    onSuccess: (r) => {
      setT((cur) => cur && { ...cur, versions: [...cur.versions, { id: "", name: String(shortTo), body: r.text, platforms: [] }] });
      toast(r.warnings.length ? `New version added: ${r.warnings.join(" ")} Read it, then Save.` : "New version added: read it, change it if you like, then Save.", r.warnings.length > 0);
    },
    onError: (e) => toast(errMsg(e), true),
  });

  const insert = (name: string) => {
    const el = bodyRef.current;
    if (!el || !t) return;
    const s = el.selectionStart, e = el.selectionEnd, token = `{${name}}`;
    const body = t.body.slice(0, s) + token + t.body.slice(e);
    setT({ ...t, body });
    requestAnimationFrame(() => { el.focus(); el.setSelectionRange(s + token.length, s + token.length); });
  };
  const setVersion = (i: number, v: Partial<TemplateVersion>) => t && setT({ ...t, versions: t.versions.map((x, j) => (j === i ? { ...x, ...v } : x)) });
  const strictest = known.length ? known.reduce((a, b) => (a.limit! <= b.limit! ? a : b)) : null;

  return (
    <>
      <div className="page-head">
        <div><h1 className="page-title">Message templates</h1><p className="page-sub">The AI adapts them to each listing using only facts from your dossier. A line whose placeholder is empty is dropped. Shorter versions go to the sites that limit the message.</p></div>
        <div className="page-actions"><button className="btn" onClick={() => create.mutate()}><Plus size={15} /> New template</button></div>
      </div>
      <TooLongOffer />
      <div className="tpl-layout">
        <div className="card tpl-list">
          {templates.data?.map((x) => (
            <div key={x.id} className="list-item" style={{ cursor: "pointer", background: x.id === selected ? "var(--paper-2)" : undefined }} onClick={() => setSelected(x.id)}>
              <div className="grow"><div style={{ fontWeight: 600 }}>{x.name}</div>
                <div className="small faint">{KIND_LABEL[x.kind] || "any search"}{x.versions?.length ? ` · ${x.versions.length} shorter version${x.versions.length > 1 ? "s" : ""}` : ""}</div></div>
            </div>
          ))}
        </div>
        {t && (
          <div className="grow stack" style={{ minWidth: 0 }}>
            <div className="card card-pad stack">
              <div className="grid-3">
                <Field label="Name"><input className="input" value={t.name} onChange={(e) => setT({ ...t, name: e.target.value })} /></Field>
                <Field label="Used for">
                  <select className="select" value={t.kind} onChange={(e) => setT({ ...t, kind: e.target.value })}>
                    <option value="any">Any search</option>
                    {Object.entries(KIND_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                </Field>
                <Field label="Language">
                  <select className="select" value={t.language} onChange={(e) => setT({ ...t, language: e.target.value })}>
                    <option value="fr">Français</option><option value="en">English</option>
                  </select>
                </Field>
              </div>
              <Field label="Subject"><input className="input" value={t.subject} onChange={(e) => setT({ ...t, subject: e.target.value })} /></Field>
              <div className="field"><span>Body (the full version)</span>
                <textarea ref={bodyRef} className="textarea mono" style={{ fontSize: 12.5 }} rows={14} value={t.body} onChange={(e) => setT({ ...t, body: e.target.value })} />
                <div className="row" style={{ justifyContent: "space-between" }}><LengthNote text={t.body} platforms={[]} limits={limits} /><Stats s={current?.stats?.full} /></div>
              </div>
              <div className="chips">{ph.data?.placeholders.map((p) => <button key={p} type="button" className="chip" onClick={() => insert(p)}>{`{${p}}`}</button>)}</div>
              <div className="row">
                <label className="check"><input type="checkbox" checked={t.ai_personalize} onChange={(e) => setT({ ...t, ai_personalize: e.target.checked })} /> Personalise with AI for each listing</label>
                <span className="grow" />
                <button className="btn btn-ghost btn-danger" onClick={() => confirm("Delete template?") && del.mutate()}><Trash2 size={15} /></button>
                <button className="btn btn-primary" disabled={save.isPending} onClick={() => save.mutate()}>Save</button>
              </div>
            </div>

            <div className="card card-pad stack">
              <div className="row">
                <h3 className="section-title" style={{ margin: 0 }}>Shorter versions</h3>
                <span className="grow" />
                <button className="btn btn-sm" onClick={() => setT({ ...t, versions: [...t.versions, { id: "", name: "", body: t.body, platforms: [] }] })}><Plus size={14} /> Add a version</button>
              </div>
              <p className="small muted" style={{ margin: 0 }}>
                Some sites limit the message{strictest ? ` (${strictest.label} takes ${fmt(strictest.limit!)} characters)` : ""}. rent sends the full text whenever it fits,
                otherwise the longest version that fits; if none fits, nothing is sent and you're told. A version can be kept for some sites only.
                A line break counts as 2 characters, like the sites count it.
              </p>
              {status.data?.ai_configured && (
                <div className="row small">
                  <button className="btn btn-sm" disabled={shorten.isPending || !t.body.trim()} onClick={() => shorten.mutate()}>
                    {shorten.isPending ? <span className="spinner" /> : <Scissors size={14} />} Shorten with AI</button>
                  <span>to</span>
                  <input className="input" type="number" min={100} max={20000} step={50} value={shortTo} style={{ width: 96, height: 30 }}
                    onChange={(e) => setShortTo(Math.max(100, Number(e.target.value) || 100))} />
                  <span className="faint">characters. You read it and save it: nothing is used before.</span>
                </div>
              )}
              {t.versions.length === 0 && <div className="small faint">No shorter version: on a site whose box is too small, nothing is sent and rent tells you.</div>}
              {t.versions.map((v, i) => (
                <div key={v.id || `new-${i}`} className="version-card stack">
                  <div className="row">
                    <input className="input" style={{ maxWidth: 220 }} value={v.name} placeholder="Name, e.g. 1000" onChange={(e) => setVersion(i, { name: e.target.value })} />
                    <span className="grow" />
                    {v.id && <Stats s={current?.stats?.[v.id]} />}
                    <button className="btn btn-ghost btn-danger btn-sm" title="Remove this version" onClick={() => setT({ ...t, versions: t.versions.filter((_, j) => j !== i) })}><Trash2 size={14} /></button>
                  </div>
                  <div className="row small" style={{ gap: 6 }}>
                    <span className="faint">Use on</span>
                    <Chips values={v.platforms} options={limits.map((l) => l.name)} labels={labels} onChange={(p) => setVersion(i, { platforms: p })} />
                    <span className="faint">{v.platforms.length ? "only, and first there" : "any site (none ticked)"}</span>
                  </div>
                  <textarea className="textarea mono" style={{ fontSize: 12.5 }} rows={8} value={v.body} onChange={(e) => setVersion(i, { body: e.target.value })} />
                  <LengthNote text={v.body} platforms={v.platforms} limits={limits} />
                </div>
              ))}
              {t.versions.length > 0 && <div className="row"><span className="grow" /><button className="btn btn-primary" disabled={save.isPending} onClick={() => save.mutate()}>Save</button></div>}
            </div>

            <div className="card card-pad stack">
              <h3 className="section-title" style={{ margin: 0 }}>Preview on a real listing</h3>
              <div className="row">
                <select className="select grow" value={listingId} onChange={(e) => setListingId(e.target.value ? Number(e.target.value) : "")}>
                  <option value="">Pick a listing…</option>
                  {listings.data?.items.map((l) => <option key={l.id} value={l.id}>{l.source} · {l.price ? `${l.price} €` : "?"} · {l.title.slice(0, 60)}</option>)}
                </select>
                <button className="btn" disabled={!listingId || prev.isPending} onClick={() => prev.mutate(false)}><Eye size={15} /> Fill</button>
                <button className="btn" disabled={!listingId || prev.isPending} onClick={() => prev.mutate(true)}>{prev.isPending ? <span className="spinner" /> : <Bot size={15} />} AI version</button>
              </div>
              {preview && (
                <>
                  <div className="fit-table">
                    {preview.platforms.map((p) => (
                      <div key={p.platform} className="row small">
                        <b style={{ minWidth: 130 }}>{p.label}</b>
                        {p.version ? <span>{p.version === "full" ? "the full text" : `your “${p.name}” version`} · <span className="mono">{fmt(p.weight)}</span>{p.limit ? ` / ${fmt(p.limit)}` : ""}</span>
                          : <span className="len-over">nothing fits ({fmt(p.weight)} / {fmt(p.limit || 0)}): not sent</span>}
                      </div>
                    ))}
                  </div>
                  <div className="grid-2">
                    <div><div className="tiny">Template filled</div><div className="desc" style={{ marginTop: 6 }}>{preview.rendered}</div></div>
                    <div><div className="tiny">AI personalised</div><div className="desc" style={{ marginTop: 6 }}>{preview.ai || "-"}</div>
                      {preview.warnings.length > 0 && <div className="small" style={{ color: "var(--amber)", marginTop: 6 }}>{preview.warnings.join("; ")}</div>}</div>
                  </div>
                  {preview.versions.filter((v) => v.version !== "full").map((v) => (
                    <div key={v.version}><div className="tiny">“{v.name}” filled · {fmt(v.weight)} characters</div><div className="desc" style={{ marginTop: 6 }}>{v.text}</div></div>
                  ))}
                </>
              )}
            </div>
          </div>
        )}
      </div>
    </>
  );
}
