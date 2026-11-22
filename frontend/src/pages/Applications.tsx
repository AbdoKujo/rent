import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { AlertTriangle, Bot, Copy, ExternalLink, FlaskConical, Hand, Home, Puzzle, Scissors, Send, X } from "lucide-react";
import { ListingBody } from "../listing";
import { api, Application, msgWeight } from "../api";
import { ago, Drawer, Empty, errMsg, euro, Field, m2, Plaque, SourceTag, useToast } from "../ui";

const LANES: { key: string; label: string; statuses: string[] }[] = [
  { key: "draft", label: "To send", statuses: ["draft", "approved", "queued", "in_progress", "needs_user"] },
  { key: "sent", label: "Sent", statuses: ["sent"] },
  { key: "replied", label: "Replied", statuses: ["replied"] },
  { key: "viewing", label: "Viewing", statuses: ["viewing"] },
  { key: "accepted", label: "Accepted 🎉", statuses: ["accepted"] },
];
const inFlightStatus = (s: string) => ["queued", "in_progress", "needs_user"].includes(s);

const SIDE = [
  { key: "attention", label: "Needs attention", statuses: ["uncertain", "failed"] },
  { key: "closed", label: "Closed", statuses: ["rejected", "withdrawn"] },
];

/** What your browser is doing with this application, in plain words, updated every few seconds. */
function InFlight({ app, online, onSettle, settling }: { app: Application; online: boolean | undefined; onSettle: (status: string) => void; settling: boolean }) {
  const [, tick] = useState(0);
  useEffect(() => { const t = setInterval(() => tick((n) => n + 1), 1000); return () => clearInterval(t); }, []);
  const since = (iso: string | null) => (iso ? Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000)) : 0);
  const fmt = (sec: number) => (sec < 60 ? `${sec} s` : `${Math.floor(sec / 60)} min ${String(sec % 60).padStart(2, "0")} s`);
  const what = app.dry_run ? "test run" : app.channel === "crous_booking" ? "booking" : "message";
  const quiet = since(app.claimed_at); // the extension refreshes claimed_at on every step
  const stuck = app.status === "in_progress" && quiet > 90;

  if (app.status === "queued") {
    const wait = since(app.queued_at);
    return (
      <div className="alert alert-info"><Puzzle size={18} /><div className="grow">
        <b>Waiting for your browser to pick it up</b> ({fmt(wait)}). The rent extension checks for work about once a minute while your browser is open.
        {online === false && <div style={{ marginTop: 4 }}><b>Your browser hasn't checked in recently:</b> is it closed, or the extension removed? (Firefox removes temporary add-ons when it closes.) <Link to="/settings#extension">Extension settings</Link></div>}
      </div></div>
    );
  }
  if (app.status === "needs_user") {
    return (
      <div className="alert alert-warn"><Hand size={18} /><div className="grow">
        <b>Your turn, in the tab your browser opened:</b> {app.progress || "solve the captcha or log in"}.
        <div style={{ marginTop: 4 }}>It continues by itself right after (it waits up to ~10 min).</div>
      </div></div>
    );
  }
  return (
    <div className={`alert ${stuck ? "alert-warn" : "alert-info"}`}>{stuck ? <AlertTriangle size={18} /> : <span className="spinner" />}<div className="grow">
      <b>Your browser is doing the {what}</b> · {fmt(since(app.history.filter((h) => h.status === "in_progress").slice(-1)[0]?.at || app.claimed_at))}
      <div style={{ marginTop: 4 }}>Last step: <b>{app.progress || "opening the listing"}</b> <span className="faint">({fmt(quiet)} ago)</span></div>
      {stuck && (
        <div className="stack" style={{ marginTop: 8, gap: 6 }}>
          <div>No news from your browser for {fmt(quiet)}. Look at the tab it opened. If it's closed or finished, tell rent what happened (otherwise it's marked <i>uncertain</i> after 20 min):</div>
          <div className="row" style={{ gap: 6 }}>
            {app.dry_run ? (
              <button className="btn btn-sm" disabled={settling} onClick={() => onSettle("draft")}>Stop the test run</button>
            ) : (
              <>
                <button className="btn btn-sm btn-go" disabled={settling} onClick={() => onSettle("sent")}>It was sent</button>
                <button className="btn btn-sm" disabled={settling} onClick={() => onSettle("draft")}>It wasn't sent (back to draft)</button>
              </>
            )}
          </div>
        </div>
      )}
    </div></div>
  );
}

function ListingTab({ id }: { id: number }) {
  const listing = useQuery({ queryKey: ["listing", id], queryFn: () => api.listing(id) });
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: api.profiles });
  if (!listing.data) return <div className="skeleton" style={{ height: 320 }} />;
  return <ListingBody l={listing.data} profiles={profiles.data || []} inApplication />;
}

function Detail({ app, onClose, tab, onTab }: { app: Application; onClose: () => void; tab: "application" | "listing"; onTab: (t: "application" | "listing") => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [message, setMessage] = useState(app.message);
  const [subject, setSubject] = useState(app.subject);
  const [notes, setNotes] = useState(app.notes);
  useEffect(() => { setMessage(app.message); setSubject(app.subject); }, [app.message, app.subject]);
  const l = app.listing;
  const done = (a: Application) => { qc.setQueryData(["applications"], (old: Application[] | undefined) => old?.map((x) => (x.id === a.id ? a : x))); qc.invalidateQueries({ queryKey: ["applications"] }); qc.invalidateQueries({ queryKey: ["listings"] }); };
  const saveM = useMutation({ mutationFn: () => api.patchApplication(app.id, { message, subject, notes }), onSuccess: (a) => { done(a); toast("Saved"); } });
  const status = useMutation({ mutationFn: (s: string) => api.patchApplication(app.id, { status: s, notes }), onSuccess: done });
  const regen = useMutation({ mutationFn: () => api.regenerate(app.id), onSuccess: (a) => { done(a); toast("New AI draft"); }, onError: (e) => toast(errMsg(e), true) });
  const check = useQuery({ queryKey: ["check", app.id, app.status], queryFn: () => api.checkApplication(app.id), refetchInterval: inFlightStatus(app.status) ? 15_000 : false });
  const send = useMutation({
    mutationFn: async (dry: boolean) => { if (message !== app.message || subject !== app.subject) await api.patchApplication(app.id, { message, subject }); return api.sendApplication(app.id, dry); },
    onSuccess: (a, dry) => { done(a); toast(dry ? "Test queued: your browser fills the form without sending" : "Queued: your browser sends it within ~30 s"); },
    onError: (e) => toast(errMsg(e), true),
  });
  const cancel = useMutation({ mutationFn: () => api.cancelApplication(app.id), onSuccess: (a) => { done(a); toast("Cancelled"); }, onError: (e) => toast(errMsg(e), true) });
  const editable = ["draft", "approved", "failed"].includes(app.status);
  const isCrous = app.channel === "crous_booking";
  const inFlight = ["queued", "in_progress", "needs_user"].includes(app.status);
  // the template's versions for this listing, and what fits the platform's box
  const vers = useQuery({ queryKey: ["app-versions", app.id, app.version, app.message], queryFn: () => api.applicationVersions(app.id), enabled: !isCrous });
  const useV = useMutation({ mutationFn: (v: string) => api.useVersion(app.id, v), onSuccess: (a) => { done(a); toast("Version changed"); }, onError: (e) => toast(errMsg(e), true) });
  const resend = useMutation({
    mutationFn: () => api.resendShort(app.id),
    onSuccess: (a) => { done(a); toast("Queued with the shorter version: your browser sends it within ~30 s"); },
    onError: (e) => toast(errMsg(e), true),
  });
  const limit = app.length?.limit ?? null;
  const w = msgWeight(message);
  const over = limit != null && w > limit;
  const fmt = (n: number) => n.toLocaleString("en-US");
  const site = app.length?.platform_label || l?.source || "the site";
  const currentName = vers.data?.options.find((o) => o.current)?.name;
  const refusedTooLong = (app.status === "uncertain" && app.length?.over) || (app.status === "failed" && app.result?.too_long);

  return (
    <Drawer onClose={onClose} title={l?.title || `Application #${app.id}`}
      actions={l && <a className="btn btn-sm" href={l.url} target="_blank" rel="noreferrer"><ExternalLink size={14} /> Listing</a>}>
      {l && (
        <div className="row app-head" onClick={() => onTab("listing")} title="See the listing">
          {l.images?.[0] ? <img className="app-thumb" src={l.images[0]} alt="" referrerPolicy="no-referrer" /> : <Plaque postal={l.postal_code} city={l.city} />}
          <div className="grow" style={{ minWidth: 0 }}>
            <div className="row" style={{ gap: 6 }}><SourceTag source={l.source} /><span className="mono">{euro(l.price)}</span>
              <span className="small faint">{[l.surface ? m2(l.surface) : "", l.rooms ? `${l.rooms} p.` : "", l.furnished == null ? "" : l.furnished ? "furnished" : "unfurnished", l.postal_code || l.city || ""].filter(Boolean).join(" · ")}</span></div>
            <div className="faint small">{app.mode} · created {ago(app.created_at)}{app.sent_at ? ` · sent ${ago(app.sent_at)}` : ""}</div>
          </div>
          <span className="pill pill-blue">{app.status}</span>
        </div>
      )}
      {l && (
        <div className="seg drawer-tabs">
          <button className={tab === "application" ? "on" : ""} onClick={() => onTab("application")}><Send size={13} /> Application</button>
          <button className={tab === "listing" ? "on" : ""} onClick={() => onTab("listing")}><Home size={13} /> Listing details</button>
        </div>
      )}
      {tab === "listing" && l ? <ListingTab id={l.id} /> : <>
      {refusedTooLong ? (
        <div className="alert alert-warn"><Scissors size={18} /><div className="grow">
          {app.status === "uncertain"
            ? <><b>{site} probably refused it: too long ({fmt(app.length!.weight)} / {fmt(limit || 0)} characters).</b> Its box takes {fmt(limit || 0)} characters and answers “Ce message est trop long”, so nothing reached them.</>
            : <><b>Not sent: too long for {site}.</b> {app.error}</>}
          {app.fitting_version ? (
            <div className="row" style={{ marginTop: 8 }}>
              <button className="btn btn-sm btn-go" disabled={resend.isPending || !check.data?.extension_paired}
                onClick={() => confirm(`Send your “${app.fitting_version}” version of this message to ${site} now? rent first checks that you haven't already contacted them.`) && resend.mutate()}>
                {resend.isPending ? <span className="spinner" /> : <Send size={14} />} Send the “{app.fitting_version}” version</button>
            </div>
          ) : <div style={{ marginTop: 6 }}>No version of your template fits yet: <Link to="/templates">add a shorter one in Templates</Link>, then send it from here.</div>}
        </div></div>
      ) : app.status === "uncertain" ? (
        <div className="alert alert-warn"><AlertTriangle size={18} /><div><b>Unknown whether it was sent.</b> {app.error} Check your messages on the platform, then mark it as Sent or Failed. It will not be retried automatically, so no double message.</div></div>
      ) : app.status === "failed" && app.error ? <div className="alert alert-bad"><AlertTriangle size={18} /><div>{app.error}</div></div> : null}
      {inFlight && <InFlight app={app} online={check.data?.extension_online} settling={status.isPending} onSettle={(s) => status.mutate(s)} />}
      {app.status === "queued" && <div><button className="btn btn-sm" disabled={cancel.isPending} onClick={() => cancel.mutate()}><X size={14} /> Cancel</button></div>}
      {app.ai_warnings.length > 0 && <div className="alert alert-info"><Bot size={18} /><div>Missing facts (dropped from the message): {app.ai_warnings.join("; ")}. Fill them on the <b>Dossier</b> page.</div></div>}

      {isCrous ? (
        <div className="alert alert-info"><div><b>Crous booking.</b> No message: your browser opens the room, clicks “Réserver”, confirms and stops at the payment step, then alerts you to finish paying immediately. Be logged in to Crous (MesServices.etudiant) in that browser.</div></div>
      ) : (
        <>
          <Field label="Subject"><input className="input" value={subject} disabled={!editable} onChange={(e) => setSubject(e.target.value)} /></Field>
          <div className="field">
            <span>Message{currentName && app.version !== "edited" ? ` · ${currentName === "Full" ? "full version" : `your “${currentName}” version`}` : ""}{app.ai_generated ? " · AI personalised" : ""}</span>
            <textarea className="textarea" rows={13} value={message} disabled={!editable} onChange={(e) => setMessage(e.target.value)} />
            <div className="len-note small">
              <span className={over ? "len-over" : limit != null ? "len-ok" : ""}>
                {limit != null ? `${fmt(w)} / ${fmt(limit)} characters on ${site}` : `${fmt(w)} characters`}</span>
              {over && <span className="len-over">too long: {vers.data?.best && editable ? "pick a version below, or shorten it" : "shorten it"}</span>}
              {limit != null && <span className="faint">a line break counts 2</span>}
              {app.version === "edited" && <span className="faint">your own text: never replaced by a template version</span>}
            </div>
          </div>
          {editable && vers.data && vers.data.options.length > 1 && (
            <div className="version-switch small">
              <span className="faint">Version:</span>
              {vers.data.options.map((o) => (
                <button key={o.version} type="button" className={`chip ${o.current ? "on" : ""}`} disabled={useV.isPending || o.current}
                  title={o.fits ? `${fmt(o.weight)} characters` : `Too long for ${site} (${fmt(o.weight)} / ${fmt(limit || 0)})`}
                  onClick={() => (message === app.message || confirm("Replace the text you're editing with this version?")) && useV.mutate(o.version)}>
                  {o.name === "Full" ? "Full" : o.name} · {fmt(o.weight)}{!o.fits ? " · too long" : ""}</button>
              ))}
            </div>
          )}
          {app.result?.note && <div className="small faint">{app.result.note}</div>}
          <div className="row">
            {editable && <button className="btn" onClick={() => saveM.mutate()}>Save</button>}
            {editable && <button className="btn" disabled={regen.isPending} onClick={() => regen.mutate()}>{regen.isPending ? <span className="spinner" /> : <Bot size={15} />} Rewrite with AI</button>}
            <button className="btn btn-ghost" onClick={() => { navigator.clipboard.writeText(message); toast("Copied: paste it on the platform"); }}><Copy size={15} /> Copy</button>
          </div>
        </>
      )}

      {app.documents_shared.length > 0 && (
        <div className="small"><span className="tiny">Shared with this message</span>
          <div className="row" style={{ marginTop: 4 }}>{app.documents_shared.map((d, i) => <span key={i} className="pill pill-ok">{d.name}</span>)}</div></div>
      )}

      {editable && (
        <div className="card card-pad stack">
          {check.data && !check.data.extension_paired && (
            <div className="alert alert-warn small"><Puzzle size={16} /><div>Sending happens in <b>your</b> browser through the rent extension (your logins, you solve captchas). <Link to="/settings#extension">Connect it in Settings</Link>, or copy the message and send it yourself.</div></div>
          )}
          <div className="row">
            <button className="btn btn-go" disabled={send.isPending || !check.data?.extension_paired} onClick={() => confirm(isCrous ? "Book this Crous room from your browser now?" : "Send this message from your browser now?") && send.mutate(false)}>
              {send.isPending ? <span className="spinner" /> : <Send size={15} />} {isCrous ? "Book via my browser" : "Send via my browser"}</button>
            <button className="btn" disabled={send.isPending || !check.data?.extension_paired} onClick={() => send.mutate(true)} title="Opens the page and fills the form, without sending"><FlaskConical size={15} /> Test run</button>
            <button className="btn btn-ghost" onClick={() => status.mutate("sent")}>I sent it myself</button>
          </div>
          <div className="small faint">Auto mode would {check.data?.allowed ? <b style={{ color: "var(--metro)" }}>send this</b> : <>hold this: <b>{check.data?.reason}</b></>}. A test run opens the listing in your browser and fills the form without sending.</div>
        </div>
      )}

      <Field label="Track it">
        <div className="row" style={{ gap: 6 }}>
          {["sent", "replied", "viewing", "accepted", "rejected", "withdrawn", "failed"].map((s) => (
            <button key={s} className={`chip ${app.status === s ? "on" : ""}`}
              onClick={() => (!inFlight || confirm("Your browser is still working on it. Set the status by hand anyway?")) && status.mutate(s)}>{s}</button>
          ))}
        </div>
      </Field>
      <Field label="Notes (visit time, contact, what they asked…)">
        <textarea className="textarea" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== app.notes && saveM.mutate()} />
      </Field>

      {app.result?.detail && <div className="small muted"><span className="tiny">Last attempt</span><div>{app.result.detail}</div></div>}
      <div className="stack"><span className="tiny">History</span>
        {app.history.slice().reverse().map((h, i) => (
          <div key={i} className="row small"><span className="pill">{h.status}</span><span className="faint">{new Date(h.at).toLocaleString("fr-FR")}</span><span className="muted">{h.note}</span></div>
        ))}</div>
      </>}
    </Drawer>
  );
}

function AppCard({ a, onOpen }: { a: Application; onOpen: () => void }) {
  const l = a.listing;
  return (
    <div className="card app-card" onClick={onOpen}>
      <div className="row">{l && <SourceTag source={l.source} />}<span className="mono small">{euro(l?.price)}</span><span className="faint small grow" style={{ textAlign: "right" }}>{ago(a.updated_at)}</span></div>
      <div style={{ fontWeight: 600, fontSize: 13.5, lineHeight: 1.3 }}>{l?.title || `#${a.listing_id}`}</div>
      <div className="row small">
        <span className={`pill ${a.status === "failed" ? "pill-bad" : a.status === "uncertain" || a.status === "needs_user" ? "pill-warn" : ["queued", "in_progress"].includes(a.status) ? "pill-blue" : ""}`}>
          {a.status === "needs_user" ? "your turn" : a.status === "in_progress" ? (a.dry_run ? "testing…" : "sending…") : a.status === "queued" ? "queued" : a.status}</span>
        {a.mode === "auto" && <span className="pill pill-ok">auto</span>}
        {((a.status === "uncertain" && a.length?.over) || (a.status === "failed" && a.result?.too_long)) && <span className="pill pill-warn">too long</span>}
        {a.notes && <span className="faint" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 140 }}>{a.notes}</span>}
      </div>
    </div>
  );
}

export default function Applications() {
  const [params, setParams] = useSearchParams();
  const openId = params.get("open") ? Number(params.get("open")) : null;
  const apps = useQuery({
    queryKey: ["applications"], queryFn: () => api.applications(),
    // faster while your browser is working on one
    refetchInterval: (q) => (q.state.data?.some((a) => ["queued", "in_progress", "needs_user"].includes(a.status)) ? 3000 : 15_000),
  });
  const all = apps.data || [];
  const open = all.find((a) => a.id === openId);
  const lane = (statuses: string[]) => all.filter((a) => statuses.includes(a.status));

  return (
    <>
      <div className="page-head">
        <div><h1 className="page-title">Applications</h1><p className="page-sub">{all.length} total · {lane(["sent", "replied", "viewing", "accepted"]).length} sent · {lane(["viewing"]).length} viewings</p></div>
      </div>
      {all.length === 0 && !apps.isLoading ? (
        <Empty title="No application yet">Open a listing in the feed and click “Prepare application”, or set a search to Draft/Auto mode.</Empty>
      ) : (
        <>
          <div className="metro-line" />
          <div className="board">
            {LANES.map((ln) => (
              <section key={ln.key}>
                <div className="lane-head"><span className="station" />{ln.label}<span className="n">{lane(ln.statuses).length}</span></div>
                {lane(ln.statuses).map((a) => <AppCard key={a.id} a={a} onOpen={() => setParams({ open: String(a.id) })} />)}
              </section>
            ))}
          </div>
          <div className="board" style={{ marginTop: 26 }}>
            {SIDE.map((ln) => lane(ln.statuses).length > 0 && (
              <section key={ln.key}>
                <div className="lane-head"><span className="station" style={{ borderColor: ln.key === "attention" ? "var(--amber)" : "var(--ink-3)" }} />{ln.label}<span className="n">{lane(ln.statuses).length}</span></div>
                {lane(ln.statuses).map((a) => <AppCard key={a.id} a={a} onOpen={() => setParams({ open: String(a.id) })} />)}
              </section>
            ))}
          </div>
        </>
      )}
      {open && <Detail key={open.id} app={open} onClose={() => setParams({})}
        tab={params.get("tab") === "listing" ? "listing" : "application"}
        onTab={(t) => setParams(t === "listing" ? { open: String(open.id), tab: "listing" } : { open: String(open.id) })} />}
    </>
  );
}
