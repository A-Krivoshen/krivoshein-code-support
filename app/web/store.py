"""SQLite storage for web assistant sessions and chat history."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime, timedelta

import aiosqlite

logger = logging.getLogger(__name__)

WEB_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS web_sessions (
    session_id TEXT PRIMARY KEY,
    host TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS web_chat_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_web_chat_history_session
    ON web_chat_history (session_id, id);

CREATE TABLE IF NOT EXISTS web_rate_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rate_key TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'chat',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_web_rate_log_key
    ON web_rate_log (rate_key, kind, created_at);

CREATE TABLE IF NOT EXISTS web_leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL DEFAULT '',
    host TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    topic TEXT NOT NULL DEFAULT '',
    need TEXT NOT NULL DEFAULT '',
    budget TEXT NOT NULL DEFAULT '',
    urgency TEXT NOT NULL DEFAULT '',
    contact TEXT NOT NULL DEFAULT '',
    client_ip TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT '',
    extra_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_web_leads_created
    ON web_leads (created_at);

CREATE TABLE IF NOT EXISTS web_chat_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL DEFAULT '',
    host TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    latency_ms INTEGER NOT NULL DEFAULT 0,
    knowledge_chars INTEGER NOT NULL DEFAULT 0,
    flags_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_web_chat_metrics_created
    ON web_chat_metrics (created_at);
"""


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _isoformat(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


class WebStore:
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    async def init(self) -> None:
        await self._db.executescript(WEB_SCHEMA_SQL)
        await self._db.commit()

    async def touch_session(self, session_id: str, *, host: str, path: str) -> None:
        now = _isoformat(_utcnow())
        await self._db.execute(
            """
            INSERT INTO web_sessions (session_id, host, path, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                host = excluded.host,
                path = excluded.path,
                updated_at = excluded.updated_at
            """,
            (session_id, host or "", path or "", now, now),
        )
        await self._db.commit()

    async def append_message(self, session_id: str, role: str, content: str) -> None:
        text = (content or "").strip()
        if not text or role not in {"user", "assistant", "system"}:
            return
        await self._db.execute(
            """
            INSERT INTO web_chat_history (session_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, role, text, _isoformat(_utcnow())),
        )
        await self._db.commit()

    async def get_recent_messages(
        self,
        session_id: str,
        *,
        max_messages: int,
        ttl_hours: int,
    ) -> list[dict[str, str]]:
        if max_messages <= 0:
            return []
        cutoff = _isoformat(_utcnow() - timedelta(hours=ttl_hours))
        cursor = await self._db.execute(
            """
            SELECT role, content FROM web_chat_history
            WHERE session_id = ? AND created_at >= ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, cutoff, max_messages),
        )
        rows = await cursor.fetchall()
        await cursor.close()
        return [{"role": row[0], "content": row[1]} for row in reversed(rows)]

    async def trim_history(
        self,
        session_id: str,
        *,
        max_messages: int,
        ttl_hours: int,
    ) -> None:
        cutoff = _isoformat(_utcnow() - timedelta(hours=ttl_hours))
        await self._db.execute(
            "DELETE FROM web_chat_history WHERE session_id = ? AND created_at < ?",
            (session_id, cutoff),
        )
        if max_messages > 0:
            cursor = await self._db.execute(
                """
                SELECT id FROM web_chat_history
                WHERE session_id = ?
                ORDER BY id DESC
                """,
                (session_id,),
            )
            all_ids = [row[0] for row in await cursor.fetchall()]
            await cursor.close()
            old_ids = all_ids[max_messages:]
            if old_ids:
                placeholders = ",".join("?" * len(old_ids))
                await self._db.execute(
                    f"DELETE FROM web_chat_history WHERE id IN ({placeholders})",
                    old_ids,
                )
        await self._db.commit()

    async def is_rate_limited(
        self,
        rate_key: str,
        *,
        kind: str,
        limit: int | None = None,
        window_hours: float = 1.0,
        limit_per_hour: int | None = None,
    ) -> bool:
        """True if count of events for key/kind in the last window_hours >= limit."""
        cap = limit if limit is not None else limit_per_hour
        if cap is None or cap <= 0:
            return False
        hours = max(0.01, float(window_hours))
        since = _isoformat(_utcnow() - timedelta(hours=hours))
        cursor = await self._db.execute(
            """
            SELECT COUNT(*) FROM web_rate_log
            WHERE rate_key = ? AND kind = ? AND created_at >= ?
            """,
            (rate_key, kind, since),
        )
        row = await cursor.fetchone()
        await cursor.close()
        count = int(row[0]) if row else 0
        return count >= cap

    async def record_rate(self, rate_key: str, *, kind: str) -> None:
        # Chat, lead, and blog-rag limits live in process memory. Never write an IP.
        if _rate_key_has_ip(rate_key):
            logger.warning("web_rate_log: отказ записи ключа с IP")
            return
        await self._db.execute(
            "INSERT INTO web_rate_log (rate_key, kind, created_at) VALUES (?, ?, ?)",
            (rate_key, kind, _isoformat(_utcnow())),
        )
        await self._db.commit()

    async def purge_expired(
        self,
        *,
        ttl_hours: float = 24,
        clear_leads: bool = False,
    ) -> dict[str, int]:
        """Delete chat, session, and rate rows older than ttl_hours.

        When clear_leads is true, every web_leads row is removed (any age).
        """
        cutoff = _isoformat(_utcnow() - timedelta(hours=max(0.01, float(ttl_hours))))
        deleted: dict[str, int] = {}

        async def _run(name: str, sql: str, params: tuple[str, ...] = ()) -> None:
            cursor = await self._db.execute(sql, params)
            deleted[name] = int(cursor.rowcount or 0)
            await cursor.close()

        await _run(
            "web_chat_history",
            "DELETE FROM web_chat_history WHERE created_at < ?",
            (cutoff,),
        )
        await _run(
            "web_sessions",
            "DELETE FROM web_sessions WHERE updated_at < ?",
            (cutoff,),
        )
        await _run(
            "web_rate_log",
            "DELETE FROM web_rate_log WHERE created_at < ?",
            (cutoff,),
        )
        if clear_leads:
            await _run("web_leads", "DELETE FROM web_leads")
        await _run(
            "web_chat_metrics",
            "DELETE FROM web_chat_metrics WHERE created_at < ?",
            (cutoff,),
        )
        await _run(
            "web_rate_log_ip",
            """
            DELETE FROM web_rate_log
            WHERE lower(rate_key) LIKE 'ip:%'
               OR rate_key GLOB '[0-9]*[0-9].[0-9]*[0-9].[0-9]*[0-9].[0-9]*[0-9]'
            """,
        )
        await self._db.commit()
        logger.info("Web retention purge %s", deleted)
        return deleted

    async def record_chat_metric(
        self,
        *,
        session_id: str,
        host: str,
        provider: str,
        latency_ms: int,
        knowledge_chars: int,
        flags: list[str] | None = None,
    ) -> None:
        await self._db.execute(
            """
            INSERT INTO web_chat_metrics (
                session_id, host, provider, latency_ms, knowledge_chars, flags_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                host or "",
                provider or "unknown",
                max(0, int(latency_ms)),
                max(0, int(knowledge_chars)),
                json.dumps(flags or [], ensure_ascii=False),
                _isoformat(_utcnow()),
            ),
        )
        await self._db.commit()


def _rate_key_has_ip(rate_key: str) -> bool:
    key = (rate_key or "").strip().lower()
    if not key:
        return False
    if key.startswith("ip:"):
        return True
    return bool(re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", key))
