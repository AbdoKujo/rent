"""Applicants (you + roommates), documents, message templates — all per user."""

from __future__ import annotations

import hashlib
import mimetypes
import re
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ai
from ..apply import versions
from ..apply.applier import pick_applicants
from ..config import get_settings
from ..models import Applicant, Document, Listing, SearchProfile, Template, User
from ..schemas import (
    ApplicantIn, ApplicantOut, DocumentLinkIn, DocumentOut, DocumentPatch, TemplateIn, TemplateOut, TemplatePreviewIn,
    TemplateShortenIn,
)
from .deps import DB, USER, get_or_404, get_owned

router = APIRouter(tags=["dossier"])

MAX_DOCS = 60
MAX_TOTAL_MB = 150
MAX_APPLICANTS = 8
MAX_TEMPLATES = 30
ALLOWED_MIME = re.compile(r"^(application/pdf|image/(png|jpe?g|webp|heic)|text/plain|application/(msword|vnd\.openxmlformats.*|vnd\.oasis.*))$")


# ---------------------------------------------------------------- applicants
def _sync_legacy(a: Applicant) -> None:
    """Keep the old single-guarantor fields meaningful (first guarantor, total income)."""
    if a.guarantors:
        first = a.guarantors[0]["type"] if isinstance(a.guarantors[0], dict) else a.guarantors[0].type
        a.guarantor_type = {"parent": "parents"}.get(first, first)
        a.guarantor_income = sum(int((g.get("monthly_income") if isinstance(g, dict) else g.monthly_income) or 0)
                                 for g in a.guarantors) or None


@router.get("/applicants", response_model=list[ApplicantOut])
def list_applicants(user: User = USER, db: Session = DB):
    return db.scalars(select(Applicant).where(Applicant.user_id == user.id).order_by(Applicant.is_primary.desc(), Applicant.id)).all()


@router.post("/applicants", response_model=ApplicantOut)
def create_applicant(body: ApplicantIn, user: User = USER, db: Session = DB):
    count = db.scalar(select(func.count(Applicant.id)).where(Applicant.user_id == user.id)) or 0
    if count >= MAX_APPLICANTS:
        raise HTTPException(400, f"At most {MAX_APPLICANTS} people per account.")
    a = Applicant(**body.model_dump(), user_id=user.id)
    a.is_primary = count == 0
    _sync_legacy(a)
    db.add(a)
    db.commit()
    return a


@router.put("/applicants/{applicant_id}", response_model=ApplicantOut)
def update_applicant(applicant_id: int, body: ApplicantIn, user: User = USER, db: Session = DB):
    a = get_owned(db, Applicant, applicant_id, user)
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    _sync_legacy(a)
    if a.is_primary:
        for other in db.scalars(select(Applicant).where(Applicant.user_id == user.id, Applicant.id != a.id)):
            other.is_primary = False
    db.commit()
    return a


@router.delete("/applicants/{applicant_id}")
def delete_applicant(applicant_id: int, user: User = USER, db: Session = DB):
    db.delete(get_owned(db, Applicant, applicant_id, user))
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- documents
def _doc_path(d: Document) -> Path:
    """Files live in documents/<user_id>/. Old single-user files sit directly in documents/."""
    root = get_settings().documents_dir.resolve()
    path = (root / d.file_path).resolve()
    if root not in path.parents:
        raise HTTPException(400, "invalid document path")
    return path


def doc_out(d: Document) -> DocumentOut:
    out = DocumentOut.model_validate(d)
    out.has_file = bool(d.file_path)
    return out


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(user: User = USER, db: Session = DB):
    return [doc_out(d) for d in db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.id.desc()))]


@router.post("/documents/upload", response_model=DocumentOut)
async def upload_document(
    file: UploadFile = File(...), name: str = Form(""), kind: str = Form("other"),
    applicant_id: int | None = Form(None), sensitive: bool = Form(True), user: User = USER, db: Session = DB,
):
    s = get_settings()
    content = await file.read(s.max_upload_mb * 1024 * 1024 + 1)
    if len(content) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"file too large ({s.max_upload_mb} MB max)")
    count, used = db.execute(select(func.count(Document.id), func.coalesce(func.sum(Document.size), 0))
                             .where(Document.user_id == user.id)).one()
    if count >= MAX_DOCS or used + len(content) > MAX_TOTAL_MB * 1024 * 1024:
        raise HTTPException(400, f"Storage full ({MAX_DOCS} files / {MAX_TOTAL_MB} MB per account).")
    if applicant_id is not None:
        get_owned(db, Applicant, applicant_id, user)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", file.filename or "document")[-80:]
    mime = file.content_type or mimetypes.guess_type(safe)[0] or "application/octet-stream"
    if not ALLOWED_MIME.match(mime):
        raise HTTPException(400, "Only PDF, images, text or office documents.")
    digest = hashlib.sha256(content).hexdigest()
    folder = s.documents_dir / str(user.id)
    folder.mkdir(parents=True, exist_ok=True)
    rel = f"{user.id}/{digest[:12]}_{safe}"
    (s.documents_dir / rel).write_bytes(content)
    d = Document(user_id=user.id, name=(name or file.filename or safe)[:160], kind=kind[:32], applicant_id=applicant_id,
                 sensitive=sensitive, file_path=rel, sha256=digest, size=len(content), mime=mime)
    db.add(d)
    db.commit()
    return doc_out(d)


@router.post("/documents/link", response_model=DocumentOut)
def add_link(body: DocumentLinkIn, user: User = USER, db: Session = DB):
    if not re.match(r"^https?://", body.url):
        raise HTTPException(400, "Links must start with http:// or https://")
    if body.applicant_id is not None:
        get_owned(db, Applicant, body.applicant_id, user)
    d = Document(**body.model_dump(), user_id=user.id)
    db.add(d)
    db.commit()
    return doc_out(d)


@router.patch("/documents/{doc_id}", response_model=DocumentOut)
def patch_document(doc_id: int, body: DocumentPatch, user: User = USER, db: Session = DB):
    d = get_owned(db, Document, doc_id, user)
    data = body.model_dump(exclude_unset=True)
    if data.get("applicant_id") is not None:
        get_owned(db, Applicant, data["applicant_id"], user)
    for k, v in data.items():
        setattr(d, k, v)
    db.commit()
    return doc_out(d)


@router.get("/documents/{doc_id}/file")
def download_document(doc_id: int, user: User = USER, db: Session = DB):
    d = get_owned(db, Document, doc_id, user)
    if not d.file_path:
        raise HTTPException(404, "no file (link document)")
    path = _doc_path(d)
    if not path.exists():
        raise HTTPException(404, "file missing on disk")
    # always a download (never rendered inside the app's origin)
    return FileResponse(path, media_type=d.mime or "application/octet-stream", filename=d.name, content_disposition_type="attachment")


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: int, user: User = USER, db: Session = DB):
    d = get_owned(db, Document, doc_id, user)
    if d.file_path:
        _doc_path(d).unlink(missing_ok=True)
    db.delete(d)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- templates
@router.get("/templates", response_model=list[TemplateOut])
def list_templates(user: User = USER, db: Session = DB):
    stats = versions.version_stats(db, user.id)
    out = []
    for t in db.scalars(select(Template).where(Template.user_id == user.id).order_by(Template.id)):
        o = TemplateOut.model_validate(t)
        o.stats = stats.get(t.id, {})
        out.append(o)
    return out


@router.get("/templates/limits")
def template_limits(user: User = USER, db: Session = DB):
    """How long a message each platform's box takes (measured, or read on the page by your extension)."""
    limits = versions.platform_limits(db)
    return {"platforms": [{"name": c.name, "label": c.label, "limit": (limits.get(c.name) or {}).get("limit"),
                           "source": (limits.get(c.name) or {}).get("source")} for c in versions.messaging_platforms()]}


def _template_data(body: TemplateIn) -> dict:
    data = body.model_dump()
    data["body"] = data["body"].replace("\r\n", "\n")
    data["versions"] = versions.clean_versions(data.get("versions") or [])
    return data


@router.post("/templates", response_model=TemplateOut)
def create_template(body: TemplateIn, user: User = USER, db: Session = DB):
    if (db.scalar(select(func.count(Template.id)).where(Template.user_id == user.id)) or 0) >= MAX_TEMPLATES:
        raise HTTPException(400, f"At most {MAX_TEMPLATES} templates.")
    t = Template(**_template_data(body), user_id=user.id)
    db.add(t)
    db.commit()
    return t


@router.put("/templates/{template_id}", response_model=TemplateOut)
def update_template(template_id: int, body: TemplateIn, user: User = USER, db: Session = DB):
    t = get_owned(db, Template, template_id, user)
    before = {v["id"]: v["body"] for v in versions.template_versions(t)}
    for k, v in _template_data(body).items():
        setattr(t, k, v)
    db.flush()
    refresh_drafts(db, t, before)
    db.commit()
    return t


def refresh_drafts(db: Session, t: Template, before: dict[str, str]) -> int:
    """Your drafts follow the template: a version you changed gets its new text, and the ones too long for their
    platform take the version that fits now. A text you edited yourself is never touched."""
    from ..models import Application

    limits = versions.platform_limits(db)
    changed = 0
    apps = db.scalars(select(Application).where(Application.user_id == t.user_id, Application.template_id == t.id,
                                                Application.status.in_(("draft", "approved")),
                                                Application.channel == "platform_message",
                                                Application.version != versions.EDITED)).all()
    for app in apps:
        listing = db.get(Listing, app.listing_id)
        if listing is None:
            continue
        old = app.message
        # an AI text stays as it is (only replaced below when it doesn't fit); a version that changed follows
        if app.version in before and not app.ai_generated and before[app.version] != (
                next((v["body"] for v in versions.template_versions(t) if v["id"] == app.version), None)):
            opts = versions.template_options(db, app)
            now = next((o for o in opts if o["version"] == app.version), None)
            if now is not None:
                app.message = now["text"]
            else:  # that version was deleted: from the full text, the best fit again
                full = next((o for o in opts if o["version"] == versions.FULL), None)
                if full is not None:
                    app.message, app.version = full["text"], versions.FULL
                versions.apply_best(db, app, listing.source, limits, keep_current=False)
        versions.apply_best(db, app, listing.source, limits)  # still too long: the version that fits now
        changed += app.message != old
    return changed


@router.delete("/templates/{template_id}")
def delete_template(template_id: int, user: User = USER, db: Session = DB):
    db.delete(get_owned(db, Template, template_id, user))
    db.commit()
    return {"ok": True}


PLACEHOLDERS = [
    "first_name", "last_name", "full_name", "names", "age", "situation", "situation_fr", "guarantor_fr",
    "guarantors_income", "school_or_employer", "program_or_job", "income", "guarantor", "dossierfacile_url",
    "phone", "email", "people_count", "listing_title", "listing_price", "listing_surface", "listing_area", "listing_url",
]


@router.get("/templates/placeholders")
def placeholders(user: User = USER):
    """Placeholders usable in templates as {name}. A line whose value is missing is dropped."""
    return {"placeholders": PLACEHOLDERS}


@router.post("/templates/{template_id}/preview")
async def preview_template(template_id: int, body: TemplatePreviewIn, user: User = USER, db: Session = DB):
    t = get_owned(db, Template, template_id, user)
    listing = get_or_404(db, Listing, body.listing_id)
    profile = get_owned(db, SearchProfile, body.profile_id, user) if body.profile_id else None
    applicants = pick_applicants(db, user.id, profile)
    template_body = body.body if body.body is not None else t.body
    values = ai.template_vars(listing, applicants, profile)
    result = {"rendered": ai.render_template(template_body, values), "ai": None, "warnings": []}
    if body.use_ai:
        try:
            d = await ai.draft_message(listing=listing, applicants=applicants, template_body=template_body,
                                       profile=profile, language=t.language, user_id=user.id,
                                       max_chars=versions.platform_limit(db, listing.source))
            result["ai"] = d.message
            result["warnings"] = d.missing_facts
        except ai.AIUnavailable as exc:
            result["warnings"] = [str(exc)]
    # every version filled for this listing, and which one each platform would get (unsaved edits included)
    draft = Template(body=template_body, versions=versions.clean_versions(body.versions) if body.versions is not None else t.versions)
    options = versions.fill(draft, values)
    limits = versions.platform_limits(db)
    result["versions"] = [{"version": o["version"], "name": o["name"], "weight": o["weight"], "text": o["text"]} for o in options]
    result["platforms"] = []
    for c in versions.messaging_platforms():
        limit = versions.platform_limit(db, c.name, limits)
        pick = versions.best_fit(options, c.name, limit)
        result["platforms"].append({"platform": c.name, "label": c.label, "limit": limit,
                                    "version": pick["version"] if pick else None, "name": pick["name"] if pick else None,
                                    "weight": pick["weight"] if pick else min((o["weight"] for o in options), default=0)})
    return result


@router.post("/templates/{template_id}/shorten")
async def shorten_template(template_id: int, body: TemplateShortenIn, user: User = USER, db: Session = DB):
    """A shorter version written by the AI, for you to read, change and save (nothing is saved or sent)."""
    t = get_owned(db, Template, template_id, user)
    try:
        text, warnings = await ai.shorten_template(body=body.body, limit=body.limit, language=t.language, user_id=user.id)
    except ai.AIUnavailable as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"text": text, "weight": versions.weight(text), "warnings": warnings}
