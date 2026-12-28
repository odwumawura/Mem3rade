"""Shared bootstrap for the Vercel Python functions (ASGI).

Exposes make_app(kind): builds one ASGI `app` per api/*.py endpoint.
Imports the project's src/ + dashboard/ via sys.path so the whole bot code
runs inside the serverless function. DB is Turso when TURSO_* env vars are
set (set them in the Vercel project settings), else local SQLite (dev only).
"""
from __future__ import annotations

import json as _json
import os
import sys
import time
import traceback
from urllib.parse import parse_qs

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from dashboard.server import PAGE, json_payload  # noqa: E402
from src.config import load_config  # noqa: E402
from src.db import get_conn, get_risk, set_risk  # noqa: E402
from src.log import logger  # noqa: E402


def _headers(scope) -> dict:
    return {k.decode().lower(): v.decode()
            for k, v in scope.get("headers") or []}


def _handle(kind: str, scope, qs: dict, body: bytes):
    cfg = load_config()

    if kind == "dashboard":
        return 200, "text/html; charset=utf-8", PAGE

    if kind == "cron-run":
        secret = cfg.secrets.get("CRON_SECRET", "")
        provided = (qs.get("secret") or [""])[0] or _headers(scope).get("x-cron-secret", "")
        if not secret or provided != secret:
            return 403, "application/json", _json.dumps(
                {"ok": False, "error": "bad or missing cron secret"})
        conn = get_conn()
        # single-flight lock so overlapping 1-min pings never double-buy
        if get_risk(conn, "cycle_lock_until", 0.0) > time.time():
            return 200, "application/json", _json.dumps(
                {"ok": True, "skipped": True,
                 "reason": "a cycle is already running"})
        try:
            set_risk(conn, "cycle_lock_until", time.time() + 90)
            cap = int(os.environ.get("BOT_MAX_CANDIDATES", "20"))
            cfg.override({"discovery": {"max_candidates_per_scan": cap}})
            from src.engine import Engine
            engine = Engine(cfg)
            result = engine.run_cycle()
            llm = engine.llm.breaker_status()
            return 200, "application/json", _json.dumps({
                "ok": True, **result,
                "llm": {"state": llm["state"], "calls_today": llm["calls_today"],
                        "budget": llm["budget"]},
                "open_positions": result["open_positions"],
                "ts": time.time(),
            })
        except Exception as e:
            logger.exception("cron-run cycle failed")
            return 500, "application/json", _json.dumps(
                {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]})
        finally:
            try:
                set_risk(get_conn(), "cycle_lock_until", time.time() - 1)
            except Exception:
                pass

    if kind.startswith("data:"):
        conn = get_conn()
        try:
            return 200, "application/json", _json.dumps(
                json_payload(conn, kind.split(":", 1)[1], qs), default=str)
        finally:
            conn.close()

    return 404, "application/json", _json.dumps({"ok": False, "error": "not found"})


def make_app(kind: str):
    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        body = b""
        while True:
            msg = await receive()
            if msg["type"] == "http.request":
                body += msg.get("body", b"")
                if not msg.get("more_body"):
                    break
        try:
            qs = parse_qs(scope.get("query_string", b"").decode())
            status, ctype, payload = _handle(kind, scope, qs, body)
        except Exception as e:
            traceback.print_exc()
            status, ctype = 500, "application/json"
            payload = _json.dumps({"ok": False,
                                   "error": f"{type(e).__name__}: {e}"[:300]})
        raw = payload if isinstance(payload, bytes) else payload.encode()
        headers = [
            (b"content-type", ctype.encode()),
            (b"cache-control", b"no-store"),
            (b"content-length", str(len(raw)).encode()),
        ]
        await send({"type": "http.response.start", "status": status,
                    "headers": headers})
        await send({"type": "http.response.body", "body": raw})

    return app
