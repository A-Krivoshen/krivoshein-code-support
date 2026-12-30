from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.bot.keyboards import (
    MENU_FAQ,
    MENU_MAIN,
    MENU_TICKET,
    TICKET_CONFIRM_SEND,
    TICKET_TOPIC_SUPPORT,
    TICKET_TOPIC_VPS,
    TICKET_TOPIC_WORDPRESS,
)
from app.bot.router import LLM_IDLE_FALLBACK_TEXT, BotRouter
from app.bot.states import TicketState
from app.bot.texts import LLM_RATE_LIMIT_TEXT, TICKET_HINT_TOPIC_TEXT
from app.llm.memory import ChatMemory
from app.llm.service import LlmReplyResult
from app.tickets.models import TicketDraft, TicketSession
from app.tickets.storage import TicketStorage


@pytest.fixture
def api_client():
    return AsyncMock()


@pytest.fixture
def router(api_client, storage):
    return BotRouter(api_client, storage)


async def test_handle_bot_started_sends_menu(router, api_client):
    await router.handle_update({"update_type": "bot_started", "chat_id": 10})

    api_client.send_message.assert_awaited()
    args = api_client.send_message.await_args
    assert args.args[0] == 10


async def test_start_ticket_flow_creates_session(router, storage, api_client):
    await router.handle_update(
        {
            "update_type": "message_callback",
            "chat_id": 11,
            "callback": {"payload": MENU_TICKET},
        }
    )

    session = await storage.get_session(11)
    assert session is not None
    assert session.state == TicketState.TICKET_TOPIC
    api_client.send_message.assert_awaited()


async def test_ticket_topic_callback_advances_state(router, storage, api_client):
    await storage.save_session(
        TicketSession(
            chat_id=12,
            state=TicketState.TICKET_TOPIC,
            draft=TicketDraft(),
        )
    )

    await router.handle_update(
        {
            "update_type": "message_callback",
            "chat_id": 12,
            "callback": {"payload": TICKET_TOPIC_WORDPRESS},
        }
    )

    session = await storage.get_session(12)
    assert session is not None
    assert session.state == TicketState.TICKET_DESCRIPTION
    assert session.draft.topic == "WordPress / Поддержка сайта"


async def test_legacy_topic_payload_still_works(router, storage, api_client):
    await storage.save_session(
        TicketSession(
            chat_id=14,
            state=TicketState.TICKET_TOPIC,
            draft=TicketDraft(),
        )
    )

    await router.handle_update(
        {
            "update_type": "message_callback",
            "chat_id": 14,
            "callback": {"payload": TICKET_TOPIC_SUPPORT},
        }
    )

    session = await storage.get_session(14)
    assert session is not None
    assert session.state == TicketState.TICKET_DESCRIPTION
    assert session.draft.topic == "WordPress / Поддержка сайта"


async def test_ticket_topic_free_text_sends_soft_hint(router, storage, api_client):
    await storage.save_session(
        TicketSession(
            chat_id=15,
            state=TicketState.TICKET_TOPIC,
            draft=TicketDraft(),
        )
    )

    await router.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 15,
            "message": {"body": {"text": "нужен VPS под WordPress"}},
        }
    )

    session = await storage.get_session(15)
    assert session is not None
    assert session.state == TicketState.TICKET_TOPIC
    args = api_client.send_message.await_args
    assert args.args[1] == TICKET_HINT_TOPIC_TEXT
    markup = args.kwargs.get("reply_markup")
    assert markup is not None
    payloads = {btn["payload"] for row in markup["payload"]["buttons"] for btn in row}
    assert TICKET_TOPIC_VPS in payloads
    assert TICKET_TOPIC_WORDPRESS in payloads


async def test_submit_ticket_without_admin_channel(router, storage, api_client, monkeypatch):
    monkeypatch.setattr("app.bot.router.settings.admin_channel_id", None)

    await storage.save_session(
        TicketSession(
            chat_id=13,
            state=TicketState.TICKET_CONFIRM,
            draft=TicketDraft(
                topic="Техподдержка",
                description="Проблема",
                contact="user@example.com",
                urgency="Обычная",
            ),
        )
    )

    await router.handle_update(
        {
            "update_type": "message_callback",
            "chat_id": 13,
            "callback": {"payload": TICKET_CONFIRM_SEND},
        }
    )

    session = await storage.get_session(13)
    assert session is not None
    assert session.state == TicketState.TICKET_CONFIRM
    assert "админ-канал" in api_client.send_message.await_args.args[1].lower()


async def test_idle_free_text_uses_llm_when_enabled(api_client, storage, monkeypatch):
    monkeypatch.setattr("app.bot.router.settings.llm_enabled", True)
    llm_service = AsyncMock()
    llm_service.reply = AsyncMock(
        return_value=LlmReplyResult(text="Ответ про WordPress"),
    )
    router = BotRouter(api_client, storage, llm_service=llm_service)

    await router.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 20,
            "message": {"body": {"text": "Сколько стоит поддержка WordPress?"}},
        }
    )

    llm_service.reply.assert_awaited_once_with(
        "Сколько стоит поддержка WordPress?",
        chat_id=20,
    )
    api_client.send_message.assert_awaited()
    args = api_client.send_message.await_args
    assert args.args[0] == 20
    assert args.args[1] == "Ответ про WordPress"
    markup = args.kwargs.get("reply_markup") or (args.args[2] if len(args.args) > 2 else None)
    assert markup is not None
    buttons = markup["payload"]["buttons"]
    payloads = {btn["payload"] for row in buttons for btn in row}
    assert payloads == {MENU_TICKET, MENU_FAQ, MENU_MAIN}


async def test_idle_free_text_llm_none_uses_fallback(api_client, storage, monkeypatch):
    monkeypatch.setattr("app.bot.router.settings.llm_enabled", True)
    llm_service = AsyncMock()
    llm_service.reply = AsyncMock(return_value=LlmReplyResult(error=True))
    router = BotRouter(api_client, storage, llm_service=llm_service)

    await router.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 21,
            "message": {"body": {"text": "Привет, нужен VPS"}},
        }
    )

    llm_service.reply.assert_awaited_once()
    args = api_client.send_message.await_args
    assert args.args[1] == LLM_IDLE_FALLBACK_TEXT


async def test_idle_free_text_skips_llm_when_disabled(api_client, storage, monkeypatch):
    monkeypatch.setattr("app.bot.router.settings.llm_enabled", False)
    llm_service = AsyncMock()
    llm_service.reply = AsyncMock(return_value=LlmReplyResult(text="не должен вызваться"))
    router = BotRouter(api_client, storage, llm_service=llm_service)

    await router.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 22,
            "message": {"body": {"text": "Свободный вопрос"}},
        }
    )

    llm_service.reply.assert_not_awaited()
    api_client.send_message.assert_awaited()


async def test_idle_llm_rate_limited_message(api_client, storage, monkeypatch):
    monkeypatch.setattr("app.bot.router.settings.llm_enabled", True)
    llm_service = AsyncMock()
    llm_service.reply = AsyncMock(return_value=LlmReplyResult(rate_limited=True))
    router = BotRouter(api_client, storage, llm_service=llm_service)

    await router.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 23,
            "message": {"body": {"text": "ещё вопрос"}},
        }
    )

    args = api_client.send_message.await_args
    assert args.args[1] == LLM_RATE_LIMIT_TEXT


async def test_start_ticket_prefills_from_history(api_client, storage, db_connection, monkeypatch):
    monkeypatch.setattr("app.bot.router.settings.llm_history_ttl_hours", 24)
    memory = ChatMemory(db_connection)
    await memory.append_message(30, "user", "Нужно настроить VPS с nginx и docker")
    await memory.append_message(30, "assistant", "Могу помочь с VPS.")

    router = BotRouter(api_client, storage, chat_memory=memory)
    await router.handle_update(
        {
            "update_type": "message_callback",
            "chat_id": 30,
            "callback": {"payload": MENU_TICKET},
        }
    )

    session = await storage.get_session(30)
    assert session is not None
    assert session.state == TicketState.TICKET_DESCRIPTION
    assert session.draft.topic == "VPS / Серверы"
    assert "VPS" in session.draft.description or "nginx" in session.draft.description.lower()
    assert "VPS / Серверы" in api_client.send_message.await_args.args[1]


def test_webhook_auth_logs_still_include_client_ip():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "app/webhook.py").read_text(
        encoding="utf-8"
    )
    assert "Webhook: отклонён, client_ip=%s, reason=missing_secret" in text
    assert "Webhook: отклонён, client_ip=%s, reason=invalid_secret" in text
    assert "purge_personal_data" in text
    assert "retention_loop" in text


def test_widget_source_replaces_lead_form_with_links():
    from pathlib import Path

    text = (
        Path(__file__).resolve().parents[1] / "app/web/static/krv-assistant.js"
    ).read_text(encoding="utf-8")
    assert 'linkOut("https://krivoshein.site/max/", "Написать в MAX")' in text
    assert 'linkOut("https://t.me/DrSlon", "Telegram")' in text
    assert "function openChat(" in text
    assert "setHandoff(ui, null)" in text
    assert "target = \"_blank\"" in text
    assert "noopener noreferrer" in text
    assert "<form" not in text
    assert "create_lead" not in text
    router_src = (Path(__file__).resolve().parents[1] / "app/web/router.py").read_text(
        encoding="utf-8"
    )
    assert 'f"ip:{' not in router_src
    assert "create_lead" not in router_src
    assert "status_code=410" in router_src


async def test_lead_endpoint_gone_does_not_store_contact(db_connection):
    import httpx
    from fastapi import FastAPI

    from app.web.router import router as web_router
    from app.web.store import WebStore

    store = WebStore(db_connection)
    await store.init()
    app = FastAPI()
    app.include_router(web_router)
    app.state.web_store = store
    payload = {
        "session_id": "ab" * 16,
        "host": "krivoshein.site",
        "topic": "Боты",
        "need": "сделать бота",
        "contact": "user@example.com",
    }
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        empty = await client.post("/api/v1/lead")
        filled = await client.post("/api/v1/lead", json=payload)
    assert empty.status_code == 410
    assert filled.status_code == 410
    assert "user@example.com" not in filled.text
    cursor = await db_connection.execute("SELECT COUNT(*) FROM web_leads")
    assert (await cursor.fetchone())[0] == 0
    cursor = await db_connection.execute("SELECT COUNT(*) FROM web_rate_log")
    assert (await cursor.fetchone())[0] == 0


async def test_blog_rag_rate_limit_stays_in_memory(db_connection, monkeypatch):
    import httpx
    from fastapi import FastAPI

    from app.config import settings
    from app.web.rate_limit import get_rate_limiter
    from app.web.router import router as web_router
    from app.web.store import WebStore

    get_rate_limiter().reset()
    monkeypatch.setattr(settings, "blog_rag_rate_limit_per_hour", 1)
    monkeypatch.setattr(settings, "blog_rag_rate_limit_per_day", 10)
    store = WebStore(db_connection)
    await store.init()

    class _Rag:
        stats = {"ready": True, "posts": 1, "chunks": 1}

        async def ask(self, message: str) -> dict:
            return {
                "answer": "ok",
                "sources": [],
                "provider": "none",
                "demo_note": "",
                "stats": {},
            }

    app = FastAPI()
    app.include_router(web_router)
    app.state.web_store = store
    app.state.blog_rag = _Rag()
    transport = httpx.ASGITransport(app=app)
    headers = {"X-Forwarded-For": "203.0.113.77"}
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = await client.post(
            "/api/v1/blog-rag/ask",
            json={"message": "что на блоге"},
            headers=headers,
        )
        second = await client.post(
            "/api/v1/blog-rag/ask",
            json={"message": "ещё вопрос"},
            headers=headers,
        )
    assert first.status_code == 200
    assert second.status_code == 429
    cursor = await db_connection.execute("SELECT rate_key FROM web_rate_log")
    assert await cursor.fetchall() == []
    dumped: list[str] = []
    for table in ("web_sessions", "web_chat_history", "web_rate_log", "web_leads"):
        cursor = await db_connection.execute(f"SELECT * FROM {table}")
        dumped.append(repr(await cursor.fetchall()))
    assert "203.0.113.77" not in "\n".join(dumped)