from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.bot.texts import TICKET_CONFIRM_TEXT
from app.max_api.exceptions import MaxApiRequestError
from app.tickets.models import TicketDraft, TicketMedia
from app.tickets.service import format_admin_message, format_summary, send_ticket_to_admin


def test_format_summary_includes_media_count():
    draft = TicketDraft(
        topic="Техподдержка",
        description="Описание",
        contact="user@example.com",
        urgency="Срочно",
        media=[TicketMedia(token="t1"), TicketMedia(token="t2")],
    )
    text = format_summary(draft)
    assert "Техподдержка" in text
    assert "2 скриншота" in text
    assert "user@example.com" in text
    assert TICKET_CONFIRM_TEXT in text


def test_format_admin_message_contains_chat_id():
    draft = TicketDraft(
        topic="Разработка сайта",
        description="Нужен лендинг",
        contact="+79991234567",
        urgency="Обычная",
    )
    text = format_admin_message(draft, chat_id=777)
    assert "Chat ID: 777" in text
    assert "Разработка сайта" in text
    assert "До заявки общался" not in text


def test_format_admin_message_includes_llm_snippets():
    draft = TicketDraft(
        topic="VPS / Серверы",
        description="Нужен VPS",
        contact="a@b.c",
        urgency="Обычная",
    )
    text = format_admin_message(
        draft,
        chat_id=42,
        llm_user_snippets=["хочу настроить VPS", "а сколько примерно будет стоить?"],
    )
    assert "💬 До заявки общался с ботом:" in text
    assert "— хочу настроить VPS" in text
    assert "— а сколько примерно будет стоить?" in text


def test_format_admin_message_clips_long_snippets():
    draft = TicketDraft(
        topic="Другое",
        description="x",
        contact="a@b.c",
        urgency="Обычная",
    )
    long = "слово " * 80
    text = format_admin_message(draft, chat_id=1, llm_user_snippets=[long])
    assert "💬 До заявки общался с ботом:" in text
    assert "…" in text
    line = [ln for ln in text.splitlines() if ln.startswith("— ")][0]
    assert len(line) <= 230


async def test_send_ticket_to_admin_success():
    client = AsyncMock()
    draft = TicketDraft(
        topic="Другое",
        description="Задача",
        contact="a@b.c",
        urgency="Срочно",
        media=[TicketMedia(token="img-1")],
    )

    result = await send_ticket_to_admin(client, -100, draft, chat_id=42)

    assert result.text_sent is True
    assert result.media_sent == 1
    assert result.media_failed == 0
    client.send_channel_message.assert_awaited_once()
    client.forward_ticket_image.assert_awaited_once_with(-100, token="img-1")


async def test_send_ticket_to_admin_text_failure():
    client = AsyncMock()
    client.send_channel_message.side_effect = MaxApiRequestError("network")

    draft = TicketDraft(
        topic="Другое",
        description="Задача",
        contact="a@b.c",
        urgency="Срочно",
        media=[TicketMedia(token="img-1")],
    )

    result = await send_ticket_to_admin(client, -100, draft, chat_id=42)

    assert result.text_sent is False
    assert result.media_sent == 0
    assert result.media_failed == 1
    client.forward_ticket_image.assert_not_awaited()


async def test_send_ticket_to_admin_partial_media_failure():
    client = AsyncMock()
    client.forward_ticket_image.side_effect = MaxApiRequestError("media failed")

    draft = TicketDraft(
        topic="Другое",
        description="Задача",
        contact="a@b.c",
        urgency="Срочно",
        media=[TicketMedia(token="img-1"), TicketMedia(token="img-2")],
    )

    result = await send_ticket_to_admin(client, -100, draft, chat_id=42)

    assert result.text_sent is True
    assert result.media_sent == 0
    assert result.media_failed == 2


def test_web_widget_has_messenger_links_and_no_lead_form():
    from pathlib import Path

    text = (
        Path(__file__).resolve().parents[1] / "app/web/static/krv-assistant.js"
    ).read_text(encoding="utf-8")
    assert "Написать в MAX" in text
    assert "https://krivoshein.site/max/" in text
    assert "https://t.me/DrSlon" in text
    assert 'rel = "noopener noreferrer"' in text or 'rel="noopener noreferrer"' in text
    assert (
        "Вопросы обрабатывает GigaChat (Сбер), переписка удаляется через сутки. "
        in text
    )
    assert ">Политика<" in text or 'el("a", null, "Политика")' in text
    assert "politika-v-otnoshenii-obrabotki-personalnyh-dannyh/" in text
    assert "<form" not in text
    assert 'name="contact"' not in text
    assert 'name="need"' not in text
    assert 'api("/lead"' not in text
    assert "showLeadForm" not in text


def test_knowledge_chips_do_not_open_a_lead_form():
    from app.web.knowledge import DEFAULT_PROFILE, SITE_PROFILES

    profiles = list(SITE_PROFILES.values()) + [DEFAULT_PROFILE]
    for profile in profiles:
        replies = profile["quick_replies"]
        assert "Оставить заявку" not in replies
        assert "Leave a lead" not in replies


async def test_chat_does_not_store_ip_or_offer_lead(db_connection):
    from app.config import Settings
    from app.web.knowledge import profile_for_host
    from app.web.rate_limit import get_rate_limiter
    from app.web.service import WebAssistantService
    from app.web.store import WebStore

    get_rate_limiter().reset()
    store = WebStore(db_connection)
    await store.init()
    cfg = Settings(
        MAX_BOT_TOKEN="test-token",
        WEBHOOK_SECRET="test_secret_12345",
        LLM_ENABLED=False,
        WEB_RATE_LIMIT_PER_HOUR=2,
        WEB_RATE_LIMIT_EXTERNAL_PER_HOUR=0,
    )

    class _NoLlm:
        async def aclose(self) -> None:
            return None

    svc = WebAssistantService(store, llm_client=_NoLlm(), config=cfg)
    ip = "203.0.113.10"
    session_id = "ab" * 16
    for _ in range(2):
        result = await svc.chat(
            session_id=session_id,
            host="krivoshein.site",
            path="/",
            message="хочу оставить заявку",
            client_ip=ip,
            origin="https://krivoshein.site",
        )
        assert result["suggest_lead"] is False
        assert "Оставить заявку" not in result["quick_replies"]
        assert "https://krivoshein.site/max/" in result["reply"]
    blocked = await svc.chat(
        session_id=session_id,
        host="krivoshein.site",
        path="/",
        message="ещё заявка",
        client_ip=ip,
        origin="https://krivoshein.site",
    )
    assert "Слишком много сообщений" in blocked["reply"]
    assert not hasattr(svc, "create_lead")
    quick = profile_for_host("krivoshein.site")["quick_replies"]
    assert "Оставить заявку" not in quick

    cursor = await db_connection.execute("SELECT rate_key FROM web_rate_log")
    assert await cursor.fetchall() == []
    cursor = await db_connection.execute("SELECT COUNT(*) FROM web_leads")
    assert (await cursor.fetchone())[0] == 0
    dumped: list[str] = []
    for table in ("web_sessions", "web_chat_history", "web_rate_log", "web_leads"):
        cursor = await db_connection.execute(f"SELECT * FROM {table}")
        dumped.append(repr(await cursor.fetchall()))
    assert ip not in "\n".join(dumped)

    source = (
        __import__("pathlib").Path(__file__).resolve().parents[1] / "app/web/service.py"
    ).read_text(encoding="utf-8")
    assert "def create_lead" not in source
    assert "save_lead" not in source
    assert "IP: {client_ip}" not in source
    assert 'f"ip:{client_ip}"' not in source


async def test_retention_purges_old_rows_and_all_leads(db_connection):
    import asyncio
    from datetime import UTC, datetime, timedelta

    from app.web.retention import purge_personal_data, retention_loop
    from app.web.store import WebStore

    store = WebStore(db_connection)
    await store.init()
    old = (datetime.now(UTC) - timedelta(hours=30)).isoformat()
    fresh = datetime.now(UTC).isoformat()
    await db_connection.execute(
        """
        INSERT INTO web_sessions (session_id, host, path, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("old-session", "krivoshein.site", "/", old, old),
    )
    await db_connection.execute(
        """
        INSERT INTO web_sessions (session_id, host, path, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("new-session", "krivoshein.site", "/", fresh, fresh),
    )
    await db_connection.execute(
        """
        INSERT INTO web_chat_history (session_id, role, content, created_at)
        VALUES (?, ?, ?, ?)
        """,
        ("new-session", "user", "старое", old),
    )
    await db_connection.execute(
        """
        INSERT INTO web_chat_history (session_id, role, content, created_at)
        VALUES (?, ?, ?, ?)
        """,
        ("new-session", "user", "свежее", fresh),
    )
    await db_connection.execute(
        "INSERT INTO web_rate_log (rate_key, kind, created_at) VALUES (?, ?, ?)",
        ("ip:203.0.113.5", "chat", old),
    )
    await db_connection.execute(
        "INSERT INTO web_rate_log (rate_key, kind, created_at) VALUES (?, ?, ?)",
        ("sess:new-session", "chat", fresh),
    )
    await db_connection.execute(
        """
        INSERT INTO web_leads (
            session_id, host, path, topic, need, budget, urgency, contact,
            client_ip, user_agent, extra_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "new-session",
            "krivoshein.site",
            "/",
            "тема",
            "задача",
            "",
            "Обычная",
            "user@example.com",
            "203.0.113.9",
            "",
            "{}",
            fresh,
        ),
    )
    await db_connection.commit()

    await purge_personal_data(store, clear_leads=True)

    cursor = await db_connection.execute("SELECT session_id FROM web_sessions")
    assert [row[0] for row in await cursor.fetchall()] == ["new-session"]
    cursor = await db_connection.execute("SELECT content FROM web_chat_history")
    assert [row[0] for row in await cursor.fetchall()] == ["свежее"]
    cursor = await db_connection.execute("SELECT rate_key FROM web_rate_log")
    assert [row[0] for row in await cursor.fetchall()] == ["sess:new-session"]
    cursor = await db_connection.execute("SELECT COUNT(*) FROM web_leads")
    assert (await cursor.fetchone())[0] == 0

    await db_connection.execute(
        """
        INSERT INTO web_leads (
            session_id, host, path, topic, need, budget, urgency, contact,
            client_ip, user_agent, extra_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "new-session",
            "h",
            "/",
            "тема",
            "задача",
            "",
            "Обычная",
            "fresh@example.com",
            "203.0.113.8",
            "",
            "{}",
            fresh,
        ),
    )
    await db_connection.commit()
    stop = asyncio.Event()
    task = asyncio.create_task(retention_loop(store, stop, interval_sec=0.05))
    left = 1
    for _ in range(40):
        cursor = await db_connection.execute("SELECT COUNT(*) FROM web_leads")
        left = int((await cursor.fetchone())[0])
        if left == 0:
            break
        await asyncio.sleep(0.05)
    stop.set()
    await task
    assert left == 0


async def test_rate_log_refuses_ip_key(db_connection):
    from app.web.store import WebStore

    store = WebStore(db_connection)
    await store.init()
    await store.record_rate("ip:203.0.113.4", kind="chat")
    await store.record_rate("203.0.113.4", kind="chat")
    await store.record_rate("sess:abc", kind="chat")
    cursor = await db_connection.execute("SELECT rate_key FROM web_rate_log")
    assert [row[0] for row in await cursor.fetchall()] == ["sess:abc"]