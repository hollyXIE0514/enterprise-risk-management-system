"""运行指标：HTTP 请求计数、耗时、错误，以及业务计数。"""

from __future__ import annotations

import threading
import time

_LOCK = threading.Lock()
_STARTED = time.time()
_STATE = {"requests": 0, "errors": 0, "duration": 0.0, "routes": {}}


def route_of(path: str) -> str:
    parts = [p for p in path.strip("/").split("/") if p]
    if len(parts) >= 3 and parts[0] == "api" and parts[1] in ("relations", "tools"):
        return f"/api/{parts[1]}/{{id}}"
    return "/" + "/".join(parts) if parts else "/"


def record(path: str, status: int, duration: float) -> None:
    route = route_of(path)
    with _LOCK:
        _STATE["requests"] += 1
        _STATE["duration"] += duration
        if status >= 400:
            _STATE["errors"] += 1
        entry = _STATE["routes"].setdefault(route, {"count": 0, "errors": 0, "duration": 0.0})
        entry["count"] += 1
        entry["duration"] += duration
        if status >= 400:
            entry["errors"] += 1


def snapshot() -> dict:
    with _LOCK:
        requests = _STATE["requests"]
        errors = _STATE["errors"]
        duration = _STATE["duration"]
        routes = [
            {
                "route": route,
                "count": data["count"],
                "errors": data["errors"],
                "avgMs": round(data["duration"] / data["count"] * 1000, 2) if data["count"] else 0,
            }
            for route, data in sorted(_STATE["routes"].items())
        ]
    return {
        "uptimeSeconds": int(time.time() - _STARTED),
        "requests": requests,
        "errors": errors,
        "errorRate": round(errors / requests, 4) if requests else 0,
        "avgMs": round(duration / requests * 1000, 2) if requests else 0,
        "routes": routes,
    }


def business_counts(conn) -> dict:
    from . import service

    def count(sql: str, params=()):
        row = conn.execute(sql, params).fetchone()
        return int(row[0]) if row else 0

    return {
        "relations": count("SELECT COUNT(*) FROM hedge_relation"),
        "activeRelations": count("SELECT COUNT(*) FROM hedge_relation WHERE status IN ('active','warning','rebalancing')"),
        "pendingRelations": count("SELECT COUNT(*) FROM hedge_relation WHERE status = 'pending'"),
        "journalEntries": count("SELECT COUNT(*) FROM journal_entry"),
        "draftEntries": count("SELECT COUNT(*) FROM journal_entry WHERE status = 'draft'"),
        "alerts": len(service.bootstrap(conn)["alerts"]),
        "users": count("SELECT COUNT(*) FROM app_user WHERE active = 1"),
    }


def reset() -> None:
    with _LOCK:
        _STATE.update({"requests": 0, "errors": 0, "duration": 0.0, "routes": {}})
