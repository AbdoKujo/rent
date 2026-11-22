"""Answer a landlord / flatmates, with one goal: get a visit. Used for suggestions and for auto-replies."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from .client import structured
from .draft import applicant_facts

SYSTEM = """You help a tenant in France answer the landlord (or the flatmates) of a flat they applied for.
The goal of the conversation is to get a VISIT, then stop.

Rules:
- Write in the language of the conversation (usually French), short (2 to 6 sentences), polite, "vous".
  Sign with the applicant's first name. No emojis. No subject line.
- Use ONLY the facts in <applicant>. Never invent income, dates, documents, guarantors or anything else.
  If they ask something the facts don't answer, write the best reply you can WITHOUT inventing, and set
  handover=true with the question in handover_reason.
- Visits: if they propose a time that fits <availability>, accept it clearly and ask for the exact address if
  it isn't given -> visit_agreed=true. If it doesn't fit, propose 2-3 slots from <availability>. If they ask
  when you're free, answer with <availability>. When no availability is given, ask for their slots.
- Documents: if they ask for the file/dossier, give the DossierFacile link from <applicant> when there is one,
  otherwise say you can send it right away (handover=true so the human sends it).
- SAFETY: if they ask for money, a deposit, a transfer, Western Union, a "reservation fee", copies of ID before
  any visit, or say they're abroad and will send the keys: intent=scam_suspected, handover=true, reply="".
- If they say the flat is taken / they chose someone else: intent=rejection, reply = one short thank-you line.
- If the last message is ours (nothing new from them), intent=other, reply="".
- visit_text: the agreed or proposed visit in plain words with date, time and place when known (e.g.
  "samedi 15 novembre à 14h, 12 rue X"). visit_at: ISO 8601 local time (Europe/Paris) when a precise time is known.
"""


class ReplyPlan(BaseModel):
    intent: Literal["visit_proposed", "visit_confirmed", "asks_availability", "asks_documents", "asks_question",
                    "rejection", "scam_suspected", "other"]
    reply: str = Field(description="the message to send, or empty")
    visit_agreed: bool = Field(description="true when a precise visit time is agreed by both sides with this reply")
    visit_text: str = Field(description="the visit in plain words, or empty")
    visit_at: str | None = Field(description="ISO 8601 local datetime of the visit, or null")
    handover: bool = Field(description="true when the human must read this and decide")
    handover_reason: str = Field(description="why the human must step in, or empty")


def _fmt(messages: list[Any], limit: int = 30) -> str:
    lines = []
    for m in messages[-limit:]:
        who = "TENANT (us)" if m.direction == "out" else "LANDLORD (them)"
        when = m.sent_at.astimezone(ZoneInfo("Europe/Paris")).strftime("%a %d %b %H:%M") if m.sent_at else ""
        lines.append(f"[{who} {when}]\n{m.body[:3000]}")
    return "\n\n".join(lines)


async def plan_reply(*, listing: Any | None, applicants: list[Any], messages: list[Any], availability: str,
                     user_id: int | None, max_chars: int | None = None) -> ReplyPlan:
    """max_chars: the platform's message box limit (each line break counts 2), when it has one."""
    now = datetime.now(ZoneInfo("Europe/Paris"))
    user = "\n".join([
        f"Now: {now:%A %d %B %Y %H:%M} (Europe/Paris)",
        *([f"Hard limit: the reply box takes at most {max_chars} characters, each line break counting 2."] if max_chars else []),
        "<availability>", availability or "(not given)", "</availability>",
        "<applicant>", applicant_facts(applicants), "</applicant>",
        "<listing>",
        f"title: {getattr(listing, 'title', '')}", f"price: {getattr(listing, 'price', '')}",
        f"area: {getattr(listing, 'address', None) or getattr(listing, 'postal_code', '')}",
        f"platform: {getattr(listing, 'source', '')}",
        "</listing>",
        "<conversation oldest first>", _fmt(messages), "</conversation>",
        "Plan the tenant's next message following the rules.",
    ])
    return await structured(task="draft", system=SYSTEM, user=user, output=ReplyPlan, effort="medium", max_tokens=4000,
                            user_id=user_id)
