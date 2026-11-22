"""Map layers for the dashboard: arrondissements, communes, rail network, Vélib'."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from .. import geo_data

router = APIRouter(prefix="/geo", tags=["map"])
CACHE = {"Cache-Control": "public, max-age=86400"}


async def _run(fn, *args):
    try:
        return await asyncio.to_thread(fn, *args)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # first download failed (offline?)
        raise HTTPException(503, f"map data unavailable: {exc}") from exc


@router.get("/arrondissements")
async def arrondissements():
    return JSONResponse(await _run(geo_data.arrondissements), headers=CACHE)


@router.get("/departements")
def departements():
    return [{"code": c, "name": n} for c, n in geo_data.DEP_NAMES.items()]


@router.get("/communes")
async def communes(dep: str = Query(..., description="département code, e.g. 92")):
    return JSONResponse(await _run(geo_data.communes, dep), headers=CACHE)


@router.get("/communes/search")
async def search_communes(q: str, limit: int = 12):
    return await _run(geo_data.search_communes, q, limit)


@router.get("/transit")
async def transit():
    """Metro, RER, tram and Transilien lines (official colours) + stations."""
    return JSONResponse(await _run(geo_data.transit), headers=CACHE)


@router.get("/velib")
async def velib():
    """Vélib' stations with live bikes / e-bikes / free docks (refreshed every minute)."""
    return JSONResponse(await _run(geo_data.velib), headers={"Cache-Control": "public, max-age=60"})
