"""In-process purge of web chat rows (no external cron)."""

from __future__ import annotations

import asyncio
import logging

from app.web.store import WebStore

logger = logging.getLogger(__name__)

WEB_RETENTION_HOURS = 24
WEB_RETENTION_INTERVAL_SEC = 3600


async def purge_personal_data(store: WebStore, *, clear_leads: bool) -> dict[str, int]:
    """Drop chat, session, and rate rows older than 24 hours.

    clear_leads deletes every web_leads row, not only old ones. Startup and the
    hourly loop both pass True so contacts do not remain in sqlite.
    """
    return await store.purge_expired(
        ttl_hours=WEB_RETENTION_HOURS,
        clear_leads=clear_leads,
    )


async def retention_loop(
    store: WebStore,
    stop: asyncio.Event,
    *,
    interval_sec: float = WEB_RETENTION_INTERVAL_SEC,
) -> None:
    while True:
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_sec)
            return
        except TimeoutError:
            try:
                await purge_personal_data(store, clear_leads=True)
            except Exception:
                logger.exception("Web retention purge failed")
