from __future__ import annotations

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import current_user, require_admin  # noqa: F401  (re-exported for routers)
from ..db import get_db
from ..models import User

DB = Depends(get_db)
USER = Depends(current_user)
ADMIN = Depends(require_admin)


def get_or_404(db: Session, model, obj_id):
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(404, f"{model.__name__} {obj_id} not found")
    return obj


def get_owned(db: Session, model, obj_id, user: User):
    """Fetch a row that must belong to `user`. Someone else's id answers 404 (not 403),
    so ids can't be probed."""
    obj = db.get(model, obj_id)
    if obj is None or getattr(obj, "user_id", None) != user.id:
        raise HTTPException(404, f"{model.__name__} {obj_id} not found")
    return obj
