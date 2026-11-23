"""The crawl plan the Python rent builds right now, per platform, from a COPY of the real database.

Run from backend/: .venv/Scripts/python.exe -X utf8 ../proof/make_plan.py <copy.db> ../proof/plan.json"""
import json
import os
import sqlite3
import sys
from pathlib import Path

src, copy, out = Path("data/rent.db"), Path(sys.argv[1]), Path(sys.argv[2])
with sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True) as s, sqlite3.connect(copy) as d:
    s.backup(d)

os.environ["RENT_DATABASE_URL"] = f"sqlite:///{copy.as_posix()}"
os.environ["DATABASE_URL"] = f"sqlite:///{copy.as_posix()}"

from rent.db import session_scope  # noqa: E402
from rent.connectors.leboncoin import places  # noqa: E402
from rent.connectors.pap import PapConnector  # noqa: E402
from rent.worker import build_queries  # noqa: E402

plan = {}
pap = PapConnector()
with session_scope() as db:
    for source in ("crous", "lokaviz", "leboncoin", "pap", "lacartedescolocs"):
        qs = []
        for q in build_queries(db, source):
            item = {"kind": q.kind, "city": q.city, "postal_codes": q.postal_codes,
                    "communes": [{k: c.get(k) for k in ("code", "name", "postal_codes", "center", "dep")} for c in q.communes],
                    "zones": [], "zones_count": len(q.zones), "bbox": q.bbox, "max_rent": q.max_rent,
                    "min_surface": q.min_surface, "override": dict(q.override)}
            if source == "leboncoin":
                item["override"]["locations"] = places(q)
            if source == "pap":
                cache = pap._load_places()
                # only the places PAP has: the others are asked again from the browser (evidence)
                item["override"]["pap_places"] = {c["code"]: cache[c["code"]] for c in q.communes if cache.get(c.get("code"))}
            qs.append(item)
        plan[source] = qs
out.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: [(q["kind"], q["max_rent"], len(q["postal_codes"]), [c["name"] for c in q["communes"]]) for q in v] for k, v in plan.items()}, ensure_ascii=False))
print(os.environ["DATABASE_URL"])
