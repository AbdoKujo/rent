// Messages: only the conversations where the landlord / flatmates answered. Read the thread, answer by
// hand, with a quick reply, with an AI suggestion, or let auto-reply handle it until a visit is agreed.

import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowLeft, Bot, CalendarCheck, ExternalLink, Mail, MessagesSquare, Send, Sparkles, X } from "lucide-react";
import { api, Conversation, ConvMessage, msgWeight, ReplyPlan } from "../api";
import { ago, Empty, errMsg, euro, SOURCE_LABEL, SourceTag, useToast } from "../ui";

const STATUS_LABEL: Record<ConvMessage["status"], string> = {
  received: "", draft: "draft", queued: "waiting for your browser", sending: "sending…", sent: "", failed: "not sent",
};

function who(c: Conversation) {
  return c.counterpart || c.listing?.title || SOURCE_LABEL[c.platform] || c.platform;
}

function ConversationItem({ c, active, onOpen }: { c: Conversation; active: boolean; onOpen: () => void }) {
  return (
    <button className={`conv-item ${active ? "active" : ""} ${c.unread ? "unread" : ""}`} onClick={onOpen}>
      <span className="avatar">{who(c)[0]?.toUpperCase()}</span>
      <span className="grow" style={{ minWidth: 0 }}>
        <span className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
          <b className="conv-who">{who(c)}</b>
          <span className="tiny" style={{ marginLeft: "auto", whiteSpace: "nowrap" }}>{ago(c.last_message_at)}</span>
        </span>
        <span className="conv-sub">{c.counterpart && c.listing ? c.listing.title : SOURCE_LABEL[c.platform]}</span>
        <span className="conv-last">{c.last_direction === "out" ? "You: " : ""}{c.last_message || c.preview || "…"}</span>
        <span className="row" style={{ gap: 4, marginTop: 4 }}>
          <SourceTag source={c.platform} />
          {c.status === "visit" && <span className="pill pill-ok"><CalendarCheck size={11} /> visit</span>}
          {c.status === "closed" && <span className="pill">closed</span>}
          {c.auto_reply && <span className="pill pill-blue"><Bot size={11} /> auto</span>}
          {c.unread > 0 && <span className="nav-count" style={{ marginLeft: "auto" }}>{c.unread}</span>}
        </span>
      </span>
    </button>
  );
}

function Bubble({ m, onCancel }: { m: ConvMessage; onCancel: () => void }) {
  const when = m.sent_at || m.created_at;
  return (
    <div className={`bubble-row ${m.direction}`}>
      <div className={`bubble ${m.direction} ${m.status}`}>
        <div className="bubble-text">{m.body}</div>
        <div className="bubble-meta">
          {m.auto ? <span title="sent by auto-reply"><Bot size={11} /> auto</span> : m.ai_generated ? <span title="written with AI"><Sparkles size={11} /> AI</span> : null}
          {m.source === "email" && <span><Mail size={11} /> e-mail</span>}
          <span>{STATUS_LABEL[m.status] || new Date(when).toLocaleString("fr-FR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</span>
          {(m.status === "queued" || m.status === "failed") && <button className="linkish" onClick={onCancel}>{m.status === "failed" ? "remove" : "cancel"}</button>}
        </div>
        {m.error && <div className="bubble-error">{m.error}</div>}
      </div>
    </div>
  );
}

function Thread({ id, onBack }: { id: number; onBack: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const detail = useQuery({
    queryKey: ["conversation", id], queryFn: () => api.conversation(id),
    refetchInterval: (q) => (q.state.data?.conversation.pending ? 4000 : 15_000),
  });
  const [text, setText] = useState("");
  const [fromAi, setFromAi] = useState(false);
  const [plan, setPlan] = useState<ReplyPlan | null>(null);
  const [markVisit, setMarkVisit] = useState(true);
  const endRef = useRef<HTMLDivElement>(null);
  const d = detail.data;
  const c = d?.conversation;
  const inv = () => { qc.invalidateQueries({ queryKey: ["conversation", id] }); qc.invalidateQueries({ queryKey: ["conversations"] }); qc.invalidateQueries({ queryKey: ["convUnread"] }); };

  useEffect(() => { setText(""); setPlan(null); setFromAi(false); }, [id]);
  useEffect(() => { if (d?.draft && !text) { setText(d.draft); setFromAi(true); } }, [d?.draft]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (c && c.unread > 0) api.readConversation(id).then(() => { qc.invalidateQueries({ queryKey: ["conversations"] }); qc.invalidateQueries({ queryKey: ["convUnread"] }); });
  }, [c?.unread, id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [d?.messages.length]);

  const send = useMutation({
    mutationFn: async () => {
      const m = await api.sendReply(id, text, fromAi);
      if (plan?.visit_agreed && plan.visit_text && markVisit) await api.patchConversation(id, { visit_text: plan.visit_text, visit_at: plan.visit_at });
      return m;
    },
    onSuccess: () => { setText(""); setPlan(null); setFromAi(false); inv(); toast(c?.channel === "email" ? "Sending from your mailbox…" : "Queued: your browser sends it within a minute"); },
    onError: (e) => toast(errMsg(e), true),
  });
  const suggest = useMutation({
    mutationFn: () => api.suggestReply(id),
    onSuccess: (p) => { setPlan(p); if (p.reply) { setText(p.reply); setFromAi(true); } else toast(p.handover_reason || "Nothing to answer right now"); },
    onError: (e) => toast(errMsg(e), true),
  });
  const patch = useMutation({ mutationFn: (b: Parameters<typeof api.patchConversation>[1]) => api.patchConversation(id, b), onSuccess: inv, onError: (e) => toast(errMsg(e), true) });
  const cancel = useMutation({ mutationFn: (mid: number) => api.cancelReply(id, mid), onSuccess: inv });
  const limits = useQuery({ queryKey: ["template-limits"], queryFn: api.templateLimits });

  if (!d || !c) return <div className="thread"><div className="faint" style={{ padding: 20 }}>{detail.isError ? errMsg(detail.error) : "Loading…"}</div></div>;
  const l = c.listing;
  const noThread = c.channel === "platform" && !c.url;
  // the site's reply box takes so many characters (learned by your extension): never sent cut, never refused
  const boxLimit = c.channel === "platform" ? limits.data?.platforms.find((p) => p.name === c.platform)?.limit ?? null : null;
  const replyWeight = msgWeight(text);
  const tooLong = boxLimit != null && replyWeight > boxLimit;
  const waitingSync = c.preview && !d.messages.some((m) => m.direction === "in");

  return (
    <div className="thread">
      <div className="thread-head">
        <button className="btn btn-ghost btn-icon btn-sm only-mobile" onClick={onBack} aria-label="Back"><ArrowLeft size={16} /></button>
        {l?.image ? <img className="thread-thumb" src={l.image} alt="" /> : <span className="avatar">{who(c)[0]?.toUpperCase()}</span>}
        <div className="grow" style={{ minWidth: 0 }}>
          <b className="conv-who">{who(c)}</b>
          <div className="small faint" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {l ? <>{l.title} · {euro(l.price)}{l.surface ? ` · ${l.surface} m²` : ""}</> : SOURCE_LABEL[c.platform]}
          </div>
        </div>
        {l && <Link className="btn btn-ghost btn-sm" to={`/?listing=${l.id}`}>Listing</Link>}
        {c.url && <a className="btn btn-sm" href={c.url} target="_blank" rel="noreferrer"><ExternalLink size={13} /> {SOURCE_LABEL[c.platform]}</a>}
      </div>

      <div className="thread-bar">
        <label className="check small" title="Answers by itself (with AI) until a visit is agreed; hands over to you on anything unusual">
          <input type="checkbox" checked={c.auto_reply} disabled={c.status !== "open"} onChange={(e) => patch.mutate({ auto_reply: e.target.checked })} />
          <Bot size={14} /> Auto-reply until a visit
        </label>
        {c.auto_reply && <span className="small faint">{c.auto_replies} sent automatically · stops at a visit, a refusal, a scam sign or a question only you can answer</span>}
        <span className="grow" />
        {c.status === "open" && <button className="btn btn-ghost btn-sm" onClick={() => { const t = prompt("Visit: date, time, place?", plan?.visit_text || ""); if (t) patch.mutate({ visit_text: t }); }}><CalendarCheck size={13} /> Visit scheduled</button>}
        {c.status !== "closed" ? <button className="btn btn-ghost btn-sm" onClick={() => patch.mutate({ status: "closed" })}><X size={13} /> Close</button>
          : <button className="btn btn-ghost btn-sm" onClick={() => patch.mutate({ status: "open" })}>Reopen</button>}
      </div>

      {c.status === "visit" && <div className="alert alert-ok" style={{ margin: "10px 14px 0" }}><CalendarCheck size={18} /><div><b>Visit:</b> {c.visit?.text || "scheduled"}{c.visit?.at ? ` (${new Date(c.visit.at).toLocaleString("fr-FR")})` : ""}</div></div>}

      <div className="thread-body">
        {waitingSync && (
          <div className="alert alert-info small"><Mail size={16} /><div><b>New message</b> (from the platform's e-mail): “{c.preview.slice(0, 220)}”.
            Your browser extension is reading the full conversation{c.url ? "" : " (it first looks for it in your inbox on the site)"}.</div></div>
        )}
        {d.messages.map((m) => <Bubble key={m.id} m={m} onCancel={() => cancel.mutate(m.id)} />)}
        <div ref={endRef} />
      </div>

      <div className="composer">
        {noThread && <div className="alert alert-warn small"><div>rent doesn't know this conversation's page on {SOURCE_LABEL[c.platform]} yet. Open it once on the site (with the extension on), or answer there directly.</div></div>}
        {plan && (plan.handover || plan.visit_agreed) && (
          <div className={`alert small ${plan.handover ? "alert-warn" : "alert-ok"}`}><div>
            {plan.handover && <><b>Check this one yourself:</b> {plan.handover_reason}</>}
            {plan.visit_agreed && plan.visit_text && <label className="check small" style={{ marginTop: 4 }}><input type="checkbox" checked={markVisit} onChange={(e) => setMarkVisit(e.target.checked)} /> When sent, mark the visit: <b>{plan.visit_text}</b></label>}
          </div></div>
        )}
        <div className="row quick-row" style={{ gap: 6 }}>
          {d.quick_replies.map((q) => <button key={q.label} className="chip" onClick={() => { setText(q.body); setFromAi(false); setPlan(null); }}>{q.label}</button>)}
        </div>
        <textarea className="textarea" rows={4} placeholder={c.channel === "email" ? `Answer by e-mail to ${c.counterpart || "them"}…` : `Write your answer…`}
          value={text} onChange={(e) => { setText(e.target.value); }} />
        {boxLimit != null && text && (
          <div className="len-note small"><span className={tooLong ? "len-over" : "len-ok"}>
            {replyWeight.toLocaleString("en-US")} / {boxLimit.toLocaleString("en-US")} characters on {SOURCE_LABEL[c.platform]}{tooLong ? ": too long, shorten it" : ""}</span></div>
        )}
        <div className="row">
          <button className="btn" disabled={suggest.isPending || !d.ai_available} title={d.ai_available ? "Write an answer with AI from the conversation and your Dossier" : "Add an AI provider in Settings to get suggestions"}
            onClick={() => suggest.mutate()}>{suggest.isPending ? <span className="spinner" /> : <Sparkles size={14} />} Suggest with AI</button>
          {!d.ai_available && <Link className="small" to="/settings">add an AI key</Link>}
          <span className="grow" />
          {fromAi && <span className="small faint"><Sparkles size={11} /> AI draft: check it</span>}
          <button className="btn btn-primary" disabled={!text.trim() || send.isPending || noThread || tooLong} onClick={() => send.mutate()}>
            {send.isPending ? <span className="spinner" /> : <Send size={14} />} Send</button>
        </div>
        <div className="tiny composer-note" style={{ textTransform: "none", letterSpacing: 0 }}>
          {c.channel === "email" ? "Sent from your own mailbox (Settings → Your mailbox)." : `Sent from your browser, in your ${SOURCE_LABEL[c.platform]} conversation.`}
        </div>
      </div>
    </div>
  );
}

export default function Messages() {
  const [params, setParams] = useSearchParams();
  const [all, setAll] = useState(false);
  const openId = params.get("c") ? Number(params.get("c")) : null;
  const list = useQuery({ queryKey: ["conversations", all], queryFn: () => api.conversations(all), refetchInterval: 15_000 });
  const items = list.data || [];
  const unread = useMemo(() => items.reduce((n, c) => n + c.unread, 0), [items]);
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const checkingOff = settings.data?.reply_check_minutes === 0;

  return (
    <>
      <div className="page-head">
        <div><h1 className="page-title">Messages</h1>
          <p className="page-sub">Only the conversations where they answered{unread ? ` · ${unread} unread` : ""}.
            {checkingOff && <> Reply checking is off: only the conversations you open on the sites are read (<Link to="/settings">Settings</Link>).</>}</p></div>
        <div className="page-actions">
          <div className="seg"><button className={!all ? "on" : ""} onClick={() => setAll(false)}>Answered</button><button className={all ? "on" : ""} onClick={() => setAll(true)}>All sent</button></div>
        </div>
      </div>
      {items.length === 0 && !list.isLoading ? (
        <Empty title={all ? "No conversation yet" : "No answer yet"} icon={<MessagesSquare size={28} />}>
          {all ? "Each application you send opens a conversation here." : "When a landlord or flatmates answer one of your applications (on the site or by e-mail), the conversation shows up here."}
        </Empty>
      ) : (
        <div className={`messages ${openId ? "has-open" : ""}`}>
          <div className="conv-list card">
            {items.map((c) => <ConversationItem key={c.id} c={c} active={c.id === openId} onOpen={() => setParams({ c: String(c.id) })} />)}
          </div>
          {openId ? <Thread id={openId} onBack={() => setParams({})} />
            : <div className="thread thread-empty only-desktop"><MessagesSquare size={28} /><span className="faint">Pick a conversation</span></div>}
        </div>
      )}
    </>
  );
}
