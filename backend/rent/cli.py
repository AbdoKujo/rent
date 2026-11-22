"""Command line: `uv run rent <command>`."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys


def main(argv: list[str] | None = None) -> None:
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    parser = argparse.ArgumentParser(prog="rent", description="Paris rental hunter")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("serve", help="run the API (+ worker unless --no-worker)")
    p.add_argument("--host")
    p.add_argument("--port", type=int)
    p.add_argument("--no-worker", action="store_true")
    p.add_argument("--reload", action="store_true")

    sub.add_parser("worker", help="run only the background worker")
    sub.add_parser("init", help="create the database and default data")

    p = sub.add_parser("poll", help="run one source once and print what it finds")
    p.add_argument("source")
    p.add_argument("--save", action="store_true", help="also ingest into the DB (matches, events)")

    p = sub.add_parser("import-url", help="import one listing from its URL")
    p.add_argument("url")

    p = sub.add_parser("create-admin", help="create an admin account (or make an existing one admin)")
    p.add_argument("email")
    p.add_argument("--password", help="asked interactively when omitted")

    sub.add_parser("sync-rent-control", help="download the latest Paris rent-control data")
    sub.add_parser("sync-geo", help="download map layers (arrondissements, communes, rail, Vélib')")
    sub.add_parser("sources", help="list connectors and their capabilities")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.cmd == "serve":
        import os

        import uvicorn

        from .config import get_settings

        if args.no_worker:
            os.environ["RENT_RUN_WORKER"] = "false"
            get_settings.cache_clear()
        s = get_settings()
        host, port = args.host or s.host, args.port or s.port
        if not _port_free(host, port):
            sys.exit(
                f"\n  Port {port} is already in use: rent is probably already running "
                f"(open http://{host}:{port}/docs to check).\n"
                f"  Stop the other one (close its terminal / Ctrl+C), or start on another port:\n"
                f"      uv run rent serve --port {port + 1}\n"
                f"  (then set the dashboard proxy in frontend/vite.config.ts to that port)\n"
            )
        uvicorn.run("rent.main:app", host=host, port=port, reload=args.reload)
        return

    from .db import init_db
    from .seed import seed

    init_db()
    seed()

    if args.cmd == "init":
        print("database ready")
    elif args.cmd == "worker":
        from .worker import run_forever

        asyncio.run(run_forever())
    elif args.cmd == "poll":
        asyncio.run(_poll(args.source, args.save))
    elif args.cmd == "import-url":
        from .worker import ingest_url

        print(asyncio.run(ingest_url(args.url)))
    elif args.cmd == "create-admin":
        _create_admin(args.email, args.password)
    elif args.cmd == "sync-rent-control":
        from .pipeline.rent_control import download

        print(download())
    elif args.cmd == "sync-geo":
        from .geo_data import sync_all

        print(sync_all())
    elif args.cmd == "sources":
        from .connectors import all_connectors

        for c in all_connectors():
            print(json.dumps(c.info(), ensure_ascii=False))


def _port_free(host: str, port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


async def _poll(source: str, save: bool) -> None:
    from .connectors import get_connector
    from .db import session_scope
    from .worker import build_queries, run_source

    if save:
        run = await run_source(source, "manual")
        print(f"ok={run.ok} found={run.found} new={run.new} matched={run.matched} error={run.error}")
        return
    with session_scope() as db:
        queries = build_queries(db, source)
    connector = get_connector(source)
    for q in queries:
        items = await connector.discover(q)
        print(f"--- query for profiles {q.profile_ids}: {len(items)} listings")
        for it in items[:15]:
            print(f"  [{it.source_id}] {it.price or '?'} € · {it.surface or '?'} m² · {it.postal_code or '?'} · {it.title[:70]}")
            print(f"     {it.url}")


def _create_admin(email: str, password: str | None) -> None:
    import getpass

    from sqlalchemy import select

    from .auth import hash_password, normalize_email, password_problem
    from .db import session_scope
    from .models import User
    from .seed import claim_orphans, seed_user

    try:
        email = normalize_email(email)
    except Exception as exc:  # noqa: BLE001 - HTTPException from the shared validator
        sys.exit(getattr(exc, "detail", str(exc)))
    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            user.is_admin, user.is_active = True, True
            print(f"{email} is now an admin")
            return
    password = password or getpass.getpass("Password: ")
    problem = password_problem(password, email)
    if problem:
        sys.exit(problem)
    with session_scope() as db:
        first = db.scalar(select(User.id).limit(1)) is None
        user = User(email=email, password_hash=hash_password(password), is_admin=True)
        db.add(user)
        db.flush()
        if first:  # the first account adopts what the single-user version created
            claim_orphans(db, user)
        seed_user(db, user)
    print(f"admin {email} created")


if __name__ == "__main__":
    main()
