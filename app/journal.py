"""Local demo telemetry. Store routing metadata only."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.schemas import GatewayRequest, GatewayResponse

DB = Path(os.getenv("NORTHBEAM_DB", str(Path(__file__).resolve().parents[1] / "requests.sqlite3")))
DAILY_BUDGET_CENTS = 500.0


def connect() -> sqlite3.Connection:
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS credentials (
        hash TEXT PRIMARY KEY, kind TEXT, name TEXT, expires REAL, id TEXT, created TEXT)""")
    db.execute(
        "CREATE TABLE IF NOT EXISTS routing (id INTEGER PRIMARY KEY, settings TEXT NOT NULL)"
    )
    db.execute("""CREATE TABLE IF NOT EXISTS requests (
        id TEXT PRIMARY KEY, at TEXT, project TEXT, task TEXT, model TEXT,
        region TEXT, reason TEXT, trace TEXT, cost REAL, latency INTEGER,
        hit INTEGER, fallback INTEGER, pii INTEGER)""")
    db.execute("CREATE INDEX IF NOT EXISTS requests_at ON requests(at)")
    db.execute("CREATE TABLE IF NOT EXISTS usage (id TEXT PRIMARY KEY, metrics TEXT NOT NULL)")
    return db


def cutoff(now: datetime) -> str:
    return (now - timedelta(days=29)).date().isoformat()


def record(payload: GatewayRequest, result: GatewayResponse) -> GatewayResponse:
    now = datetime.now(UTC)
    with closing(connect()) as db, db:
        db.execute("DELETE FROM requests WHERE at < ?", (cutoff(now),))
        db.execute(
            "INSERT INTO requests VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                result.request_id,
                now.isoformat(),
                payload.project,
                payload.task.value,
                result.model,
                result.provider_region,
                result.route_reason,
                json.dumps(result.trace),
                result.estimated_cost_cents,
                result.latency_ms,
                result.cache_hit,
                result.fallback_used,
                result.pii_detected,
            ),
        )
        db.execute("DELETE FROM usage WHERE id NOT IN (SELECT id FROM requests)")
        if result.usage:
            db.execute(
                "INSERT INTO usage VALUES (?,?)",
                (result.request_id, result.usage.model_dump_json()),
            )
        result.budget_remaining_cents = summary(db, now)["budget_remaining_cents"]
    return result


def summary(db: sqlite3.Connection, now: datetime) -> dict[str, float]:
    row = db.execute(
        """SELECT count(*), coalesce(sum(cost),0), avg(hit),
                        avg(fallback), sum(pii) FROM requests WHERE at >= ?""",
        (now.date().isoformat(),),
    ).fetchone()
    return dict(
        requests_today=row[0],
        cost_today_cents=round(row[1], 4),
        cache_hit_rate=row[2] or 0,
        fallback_rate=row[3] or 0,
        pii_redactions=row[4] or 0,
        budget_remaining_cents=round(max(0, DAILY_BUDGET_CENTS - row[1]), 4),
    )


def today() -> dict[str, int | float]:
    with closing(connect()) as db:
        return dict(summary(db, datetime.now(UTC)))


def recent() -> list[dict[str, object]]:
    with closing(connect()) as db:
        rows = db.execute(
            "SELECT requests.*, usage.metrics FROM requests LEFT JOIN usage USING(id) WHERE at >= ? ORDER BY at DESC, requests.rowid DESC",
            (cutoff(datetime.now(UTC)),),
        )
        results = []
        for row in rows:
            item = dict(row)
            metrics = item.pop("metrics")
            item["usage"] = json.loads(metrics) if metrics else None
            item["trace"] = json.loads(item["trace"])
            results.append(item)
        return results
