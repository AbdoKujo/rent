"""Expected outputs of the Python parsers on the saved platform pages, for the TypeScript port's tests.

Run from backend/: .venv/Scripts/python.exe -X utf8 ../engine/test/make_expected.py ../engine/test/expected"""
import json
import sys
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path

from lbc.model import Ad

from rent.connectors.crous import parse_item
from rent.connectors.lacartedescolocs import parse_result
from rent.connectors.leboncoin import parse_ad
from rent.connectors.lokaviz import parse_search as lokaviz_search
from rent.connectors.pap import parse_detail, parse_search as pap_search, total_of

FIX = Path("tests/fixtures")
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)


def plain(d):
    d = asdict(d)
    d.pop("raw", None)
    for k, v in list(d.items()):
        if isinstance(v, datetime):
            d[k] = v.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        elif isinstance(v, date):
            d[k] = v.isoformat()
    return d


def dump(name, items):
    (out / f"{name}.json").write_text(json.dumps([plain(i) for i in items], ensure_ascii=False, indent=1), encoding="utf-8")
    print(name, len(items))


crous = json.loads((FIX / "crous_search.json").read_text(encoding="utf-8"))["results"]["items"]
dump("crous", [parse_item(i, 48) for i in crous])
dump("crous_coloc", [parse_item(i, 48, "room_in_coloc") for i in crous])
pap_html = (FIX / "pap_search.html").read_text(encoding="utf-8")
dump("pap_search", pap_search(pap_html))
print("pap total", total_of(pap_html))
dump("pap_detail", [parse_detail((FIX / "pap_detail.html").read_text(encoding="utf-8"),
                                 "https://www.pap.fr/annonces/appartement-paris-17e-75017-r465202016")])
dump("lokaviz", lokaviz_search((FIX / "lokaviz_search.html").read_text(encoding="utf-8")))
body = json.loads((FIX / "lcdc_list_results.json").read_text(encoding="utf-8"))
dump("lcdc", [parse_result(i) for i in json.loads(body["results"]) + json.loads(body.get("featured") or "[]")
              if i.get("relative_url") and i.get("id") is not None])
dump("lbc", [parse_ad(Ad._build(json.loads((FIX / f).read_text(encoding="utf-8")), None))
             for f in ("lbc_apartment.json", "lbc_coloc.json")])
