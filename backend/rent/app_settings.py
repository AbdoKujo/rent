"""Runtime settings stored in the database.

* user settings: each person's preferences (kill switch, quiet hours, their PRIM key,
  their mailbox...), edited in the app.
* app settings: a few global values (worker heartbeat, AI policy), admin-only.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AppSetting, UserSetting

USER_DEFAULTS: dict[str, Any] = {
    "sending_paused": False,  # global kill switch: nothing is sent, drafts keep being prepared
    "auto_apply_max_scam_score": 40,
    "auto_apply_scam_check": True,  # auto mode skips listings that look like scams
    "auto_apply_requires_ai": True,  # auto mode waits for the AI reading (only if an AI provider is set)
    "auto_apply_catchup_hours": 6,  # contact Auto matches of the last N hours that couldn't go out yet (0 = off)
    "quiet_hours": None,  # {"start": "23:00", "end": "07:30"}
    "prim_api_key": "",  # encrypted; own Île-de-France Mobilités key for real commute times
    "prim_error": None,
    "imap": None,  # encrypted JSON {"host","port","user","password","folder"}
    "imap_last_uid": 0,
    "imap_error": None,
    "imap_checked_at": None,
    "ext_open_in_background": True,  # extension opens apply tabs without stealing focus
    "ext_confirm_before_send": False,  # extension fills the form but lets YOU click send
    "ext_check_requested": None,  # dashboard asked the extension to re-check logins
    "ext_sync_requested": None,  # a "new message" e-mail arrived: re-read the platform threads now
    "ext_inbox_checked": {},  # {platform: iso} last time the extension looked for unknown threads
    # how often the extension re-reads your conversations and platform inboxes in background tabs (0 = never);
    # a thread you open yourself is still read, e-mail replies still arrive through your mailbox
    "reply_check_minutes": 30,
    "visit_availability": "",  # e.g. "en semaine après 18h, le week-end toute la journée"
    "auto_reply_default": False,  # new conversations start with auto-reply on
    "auto_reply_max": 4,  # auto-replies per conversation before handing over to you
    # who you are (never sent to anyone): only used to skip listings reserved for someone else
    "identity": {"gender": "any", "status": "any", "age": None},
    # how you move: best journey per place is picked among the modes you accept
    "travel": {"bike": False, "bike_night": True, "walk_max": 25},
    # what every search inherits unless it says otherwise (see pipeline/prefs.py)
    "preferences": {"priorities": ["price", "travel", "comfort"], "exclude": {"sublet": True}, "features": {},
                    "default_budget": None},
}
SECRET_USER_SETTINGS = {"prim_api_key", "imap"}
EDITABLE_USER_SETTINGS = {
    "sending_paused", "auto_apply_max_scam_score", "auto_apply_scam_check", "auto_apply_requires_ai", "auto_apply_catchup_hours", "quiet_hours", "visit_availability", "auto_reply_default", "auto_reply_max",
    "prim_api_key", "imap", "ext_open_in_background", "ext_confirm_before_send", "reply_check_minutes",
    "identity", "travel", "preferences",
}
REPLY_CHECK_CHOICES = (0, 15, 30, 60, 180)  # minutes; 0 = off

APP_DEFAULTS: dict[str, Any] = {
    "ai_only_on_matches": True,  # analyse only listings that match at least one search (saves tokens)
}


def get_user_setting(db: Session, user_id: int, key: str) -> Any:
    row = db.scalar(select(UserSetting).where(UserSetting.user_id == user_id, UserSetting.key == key))
    return USER_DEFAULTS.get(key) if row is None else row.value


def set_user_setting(db: Session, user_id: int, key: str, value: Any) -> None:
    row = db.scalar(select(UserSetting).where(UserSetting.user_id == user_id, UserSetting.key == key))
    if row is None:
        db.add(UserSetting(user_id=user_id, key=key, value=value))
    else:
        row.value = value


def all_user_settings(db: Session, user_id: int) -> dict[str, Any]:
    values = dict(USER_DEFAULTS)
    for row in db.scalars(select(UserSetting).where(UserSetting.user_id == user_id)):
        values[row.key] = row.value
    return values


def get_setting(db: Session, key: str) -> Any:
    row = db.get(AppSetting, key)
    return APP_DEFAULTS.get(key) if row is None else row.value


def set_setting(db: Session, key: str, value: Any) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value


def all_settings(db: Session) -> dict[str, Any]:
    values = dict(APP_DEFAULTS)
    for row in db.scalars(select(AppSetting)):
        values[row.key] = row.value
    return values
