"""Tiny auto-migration: add new tables and new (nullable) columns on startup.

Good enough for additive changes in a personal app (new features = new columns).
For renames/drops, delete backend/data/rent.db or move to Alembic.
"""

from __future__ import annotations

import logging

from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Engine

from .db import Base

log = logging.getLogger(__name__)


def _default_sql(column, dialect: str) -> str:
    default = column.default
    if default is None or not getattr(default, "is_scalar", False):
        return ""
    value = default.arg
    if isinstance(value, bool):
        if dialect == "postgresql":
            return f" DEFAULT {'TRUE' if value else 'FALSE'}"
        return f" DEFAULT {1 if value else 0}"
    if isinstance(value, (int, float)):
        return f" DEFAULT {value}"
    if isinstance(value, str):
        return " DEFAULT '" + value.replace("'", "''") + "'"
    return ""


def upgrade(engine: Engine) -> list[str]:
    """Create missing tables, add missing columns. Returns what was changed."""
    Base.metadata.create_all(engine)  # new tables
    changes: list[str] = []
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                coltype = column.type.compile(dialect=engine.dialect)
                sql = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {coltype}{_default_sql(column, engine.dialect.name)}'
                conn.execute(text(sql))
                changes.append(f"{table.name}.{column.name}")
        # list/dict columns added later: existing rows must get [] / {} rather than NULL
        for table in Base.metadata.sorted_tables:
            for column in table.columns:
                empty = _empty_json(column)
                if empty is not None and not column.nullable:
                    value = "CAST(:v AS JSON)" if engine.dialect.name == "postgresql" else ":v"
                    conn.execute(text(f'UPDATE "{table.name}" SET "{column.name}" = {value} WHERE "{column.name}" IS NULL'), {"v": empty})
    for c in changes:
        log.info("migration: added column %s", c)
    return changes


def _empty_json(column) -> str | None:
    default = column.default
    if default is None or not getattr(default, "is_callable", False):
        return None
    fn = getattr(default.arg, "__wrapped__", default.arg)
    try:
        value = fn(None) if fn not in (list, dict) else fn()
    except TypeError:
        try:
            value = fn()
        except Exception:
            return None
    if isinstance(value, list):
        return "[]"
    if isinstance(value, dict):
        return "{}"
    return None


def backfill() -> None:
    """One-time data steps after a schema change (each one guarded by an AppSetting flag)."""
    from .db import session_scope
    from .models import AppSetting, Place, SearchProfile

    with session_scope() as db:
        if db.get(AppSetting, "backfill_prefs_v1") is None:
            # searches saved before preferences existed keep their own features (the block is "custom");
            # their exclusions are inherited: sublets are excluded by default from now on
            for p in db.scalars(select(SearchProfile)):
                c = dict(p.criteria or {})
                if "custom" not in c and c.get("features"):
                    p.criteria = {**c, "custom": ["features"]}
            # places: "daily" becomes 5 visits a week and a favourite, "weekly" one visit
            for place in db.scalars(select(Place)):
                place.visits_per_week = 5 if (place.weight or 1) > 1 else 1
                place.favorite = (place.weight or 1) > 1 or place.max_minutes is not None
            db.add(AppSetting(key="backfill_prefs_v1", value=True))
            log.info("migration: preferences backfill done")
        if db.get(AppSetting, "backfill_versions_v1") is None:
            # template versions: which version each existing message is (stats per version, "your text" never replaced)
            from .apply.versions import template_options
            from .models import Application

            n = 0
            for app in db.scalars(select(Application).where(Application.version == "", Application.template_id.is_not(None),
                                                            Application.channel == "platform_message")):
                match = next((o for o in template_options(db, app) if o["text"] == app.message), None)
                if match:
                    app.version = match["version"]
                    n += 1
            db.add(AppSetting(key="backfill_versions_v1", value=True))
            log.info("migration: %s application(s) matched to their template version", n)
        if db.get(AppSetting, "backfill_geo_v1") is None:
            # made-up streets for "Paris 8E (75008)" dropped, area-only listings placed at the station their text
            # names; journeys computed again and searches re-ranked silently (Auto never sends what it saw before)
            from .pipeline.process import rematch_user, repair_positions

            for user_id in sorted(repair_positions(db)):
                db.flush()
                rematch_user(db, user_id)
            db.add(AppSetting(key="backfill_geo_v1", value=True))
        if db.get(AppSetting, "backfill_duplicates_v1") is None:
            # 24/11: listings folded as "the same flat" on postcode, rent and surface alone, whose text says another
            # flat, are shown again, silently (no alert, never sent by Auto); their applications keep their own flat
            from .pipeline.process import repair_duplicates

            repair_duplicates(db)
            db.add(AppSetting(key="backfill_duplicates_v1", value=True))
