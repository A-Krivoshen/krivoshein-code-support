"""Single source of truth for krivoshein.site services, prices, partners, and reply sanitization."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass(frozen=True)
class PartnerService:
    name: str
    url: str
    category: str
    summary_ru: str
    summary_en: str
    aliases: tuple[str, ...] = ()


HANDOFF_CANONICAL: dict[str, str] = {
    "telegram_url": "https://t.me/DrSlon",
    "telegram_label": "Telegram @DrSlon",
    "max_url": "https://krivoshein.site/max/",
    "max_label": "MAX",
    "contacts_url": "https://krivoshein.site/contacts/",
    "contacts_label": "Контакты",
    "price_url": "https://krivoshein.site/ceny/",
}

ALLOWED_LINK_HOSTS: frozenset[str] = frozenset(
    {
        "krivoshein.site",
        "bots.krivoshein.site",
        "vps.krivoshein.site",
        "wordpress.krivoshein.site",
        "direct.krivoshein.site",
        "landing.krivoshein.site",
        "flask.krivoshein.site",
        "ai-ready.krivoshein.site",
        "support.krivoshein.site",
        "t.me",
        "max.ru",
        "drslon.ru",
        "domaintools.site",
    }
)

PARTNERS: tuple[PartnerService, ...] = (
    PartnerService(
        name="Beget",
        url="https://krivoshein.site/beget",
        category="VPS и хостинг (РФ)",
        summary_ru="VPS и виртуальный хостинг в РФ, удобная панель и стабильная работа для WordPress и сайтов",
        summary_en="Russian VPS and shared hosting with a clean control panel, great for WordPress and web apps",
        aliases=("Beget", "Бегет"),
    ),
    PartnerService(
        name="FirstVDS",
        url="https://krivoshein.site/firstvds",
        category="VPS и хостинг (РФ)",
        summary_ru="надёжные VPS/VDS в РФ с понятными тарифами для сайтов, Docker и ботов",
        summary_en="reliable Russian VPS/VDS with clear pricing for websites, Docker, and bots",
        aliases=("FirstVDS",),
    ),
    PartnerService(
        name="Selectel",
        url="https://krivoshein.site/selectel",
        category="Облако и VPS (РФ)",
        summary_ru="облачные серверы и инфраструктура в РФ для проектов с ростом и масштабированием",
        summary_en="cloud servers and infrastructure in Russia for growing projects",
        aliases=("Selectel Cloud", "Selectel", "Селектел"),
    ),
    PartnerService(
        name="AVA Hosting",
        url="https://krivoshein.site/ava",
        category="Зарубежный VPS и хостинг",
        summary_ru="зарубежные VPS и хостинг для проектов вне РФ",
        summary_en="international VPS and hosting outside Russia",
        aliases=("AVA Hosting",),
    ),
    PartnerService(
        name="ClouDNS",
        url="https://krivoshein.site/cloudns",
        category="DNS",
        summary_ru="управляемый DNS и отказоустойчивая маршрутизация",
        summary_en="managed DNS and failover routing",
        aliases=("ClouDNS",),
    ),
)

UNAPPROVED_HOSTING_RE = re.compile(
    r"\b(digital\s*ocean|vultr|scalestack|linode|hetzner|aws|amazon\s*web\s*services|"
    r"google\s*cloud|azure|timeweb|reg\.ru|timeweb\s*cloud|hostinger|bluehost)\b",
    re.I,
)


def build_canonical_knowledge_text() -> str:
    """Authoritative RU knowledge block (zero em-dashes, no cybertools.cc)."""
    partner_lines = [
        f"- [{p.name}]({p.url}) ({p.category}): {p.summary_ru}"
        for p in PARTNERS
    ]
    return "\n".join(
        [
            "### Канонический каталог услуг и цен (krivoshein.site/ceny/)",
            "ИП Кривошеин Алексей Сергеевич (Dr.Slon). Базовая ставка: 2 000 ₽/час. Первичная консультация бесплатно.",
            "Все цены ниже - ориентиры «от», финальная смета фиксируется после уточнения задачи:",
            "- Диагностика сайта: от 5 000 ₽",
            "- Ремонт и доработка сайта: от 10 000 ₽",
            "- Доработка WordPress: от 5 000 ₽",
            "- ACF и кастомные блоки WordPress: от 15 000 ₽",
            "- Техподдержка WordPress: от 20 000 ₽/мес (https://wordpress.krivoshein.site/)",
            "- Статический лендинг: от 25 000 ₽ (https://landing.krivoshein.site/)",
            "- Статический лендинг с SEO: от 45 000 ₽ (https://landing.krivoshein.site/)",
            "- Лендинг на WordPress: от 50 000 ₽ (https://wordpress.krivoshein.site/)",
            "- Небольшой сайт на Flask (Python): от 50 000 ₽ (https://flask.krivoshein.site/)",
            "- Корпоративный сайт: от 90 000 ₽",
            "- Сайт со сложной логикой: от 180 000 ₽",
            "- Настройка VPS / Linux (Nginx, Docker, SSL, firewall, бэкапы): от 10 000 ₽ (https://vps.krivoshein.site/). Сам сервер оплачивается отдельно у провайдера.",
            "- Яндекс.Директ: консультация от 2 000 ₽/час, аудит от 10 000 ₽, настройка от 20 000 ₽, ведение от 25 000 ₽/мес (https://direct.krivoshein.site/)",
            "- Боты MAX и Telegram: простой бот от 40 000 ₽, с таблицами/сайтом/CRM от 70 000 ₽, сопровождение от 5 000 ₽/мес (https://bots.krivoshein.site/)",
            "- AI-ready (подготовка сайта к нейропоиску и агентам): Start от 10 000 ₽, Pro от 20 000 ₽, Bot-ready от 30 000 ₽ (https://ai-ready.krivoshein.site/)",
            "- Полный прайс-лист: [Прайс-лист](https://krivoshein.site/ceny/)",
            "",
            "### Партнёры (проверенные хостинги, VPS и DNS - используй ТОЛЬКО этот список и давай кликабельные Markdown-ссылки)",
            *partner_lines,
            "",
            "### Контакты и как оставить заявку",
            "На странице контактов нет веб-формы. Для заявки и обсуждения задачи направляй напрямую в мессенджеры:",
            "- MAX: [MAX](https://krivoshein.site/max/)",
            "- Telegram: [@DrSlon](https://t.me/DrSlon)",
            "- Контакты и реквизиты: [Контакты](https://krivoshein.site/contacts/), телефон +7 (963) 664-16-15, почта aleksey@krivoshein.site",
        ]
    )


def is_allowed_url(url: str) -> bool:
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False
    scheme = (parsed.scheme or "").lower()
    if scheme in {"mailto", "tel"}:
        return True
    if scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host in ALLOWED_LINK_HOSTS:
        return True
    return host.endswith(".krivoshein.site")


_MD_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_BARE_URL_RE = re.compile(r"https?://[^\s<>()]+", re.I)
_AFFILIATE_TAG_RE = re.compile(
    r"\s*\((?:affiliate\s+link|партн[её]рская\s+ссылка|реферальная\s+ссылка|рефка)\)",
    re.I,
)
_LEGACY_PRICE_RE = re.compile(r"https?://(?:www\.)?krivoshein\.site/prays-list/?", re.I)
_LEGACY_PARTNERS_RE = re.compile(r"https?://(?:www\.)?krivoshein\.site/partnery/?", re.I)
_HEADING_RE = re.compile(r"(?m)^\s*#{1,6}\s+")
_BOLD_RE = re.compile(r"\*\*([^*\n]+)\*\*")


def _replace_em_dashes_preserving_urls(text: str) -> tuple[str, bool]:
    """Replace all U+2014 (em-dash) outside URLs cleanly."""
    if "\u2014" not in text:
        return text, False

    placeholders: list[str] = []

    def _stash(match: re.Match[str]) -> str:
        idx = len(placeholders)
        placeholders.append(match.group(0))
        return f"\x00URL{idx}\x00"

    masked = _BARE_URL_RE.sub(_stash, text)
    # Leading list item em-dash -> hyphen bullet
    masked = re.sub(r"(?m)^(\s*)\u2014\s+", r"\1- ", masked)
    # Spaced em-dash -> spaced hyphen
    masked = re.sub(r"\s*\u2014\s*", " - ", masked)
    # Collapse double spaces introduced near punctuation
    masked = re.sub(r" {2,}", " ", masked)

    for idx, original in enumerate(placeholders):
        masked = masked.replace(f"\x00URL{idx}\x00", original)

    return masked, True


def _autolink_partners(text: str) -> tuple[str, bool]:
    """Turn bare mentions of approved partners into Markdown links [Name](url)."""
    changed = False
    placeholders: list[str] = []

    def _stash(match: re.Match[str]) -> str:
        idx = len(placeholders)
        placeholders.append(match.group(0))
        return f"\x00LNK{idx}\x00"

    # Protect existing Markdown links and bare URLs
    masked = _MD_LINK_RE.sub(_stash, text)
    masked = _BARE_URL_RE.sub(_stash, masked)

    for partner in PARTNERS:
        # Sort longest alias first so "Selectel Cloud" matches before "Selectel"
        aliases = sorted(partner.aliases or (partner.name,), key=len, reverse=True)
        pattern = re.compile(
            r"(?<!\w)(" + "|".join(re.escape(a) for a in aliases) + r")(?!\w)",
            re.I,
        )

        def _link_once(m: re.Match[str], p: PartnerService = partner) -> str:
            nonlocal changed
            changed = True
            idx = len(placeholders)
            placeholders.append(f"[{m.group(1)}]({p.url})")
            return f"\x00LNK{idx}\x00"

        masked = pattern.sub(_link_once, masked, count=1)

    for idx, original in enumerate(placeholders):
        masked = masked.replace(f"\x00LNK{idx}\x00", original)

    return masked, changed


def sanitize_reply(text: str) -> tuple[str, list[str]]:
    """Enforce output hygiene on every assistant reply before returning to client."""
    flags: list[str] = []
    out = (text or "").strip()
    if not out:
        return "", flags

    # 1. Strip markdown headings and raw bold markers
    new_out = _HEADING_RE.sub("", out)
    new_out = _BOLD_RE.sub(r"\1", new_out)
    if new_out != out:
        flags.append("stripped_headings")
        out = new_out

    # 2. Strip affiliate / referral labels
    new_out = _AFFILIATE_TAG_RE.sub("", out)
    if new_out != out:
        flags.append("stripped_affiliate_tag")
        out = new_out

    # 3. Rewrite legacy URLs
    new_out = _LEGACY_PRICE_RE.sub("https://krivoshein.site/ceny/", out)
    if new_out != out:
        flags.append("rewrote_price_url")
        out = new_out

    new_out = _LEGACY_PARTNERS_RE.sub("https://krivoshein.site/ceny/", out)
    if new_out != out:
        flags.append("rewrote_partners_url")
        out = new_out

    # 4. Remove all em-dashes (U+2014)
    out, had_em = _replace_em_dashes_preserving_urls(out)
    if had_em:
        flags.append("replaced_em_dash")

    # 5. Remove unallowed domains from Markdown links (keep label as plain text)
    def _filter_md_link(m: re.Match[str]) -> str:
        label, url = m.group(1), m.group(2)
        if is_allowed_url(url):
            return m.group(0)
        flags.append("stripped_untrusted_link")
        return label

    out = _MD_LINK_RE.sub(_filter_md_link, out)

    # 6. Auto-link approved partner mentions if not already linked
    out, linked = _autolink_partners(out)
    if linked:
        flags.append("autolinked_partners")

    return out.strip(), flags


def build_hosting_reply(*, en: bool = False) -> str:
    if en:
        return (
            "Proven VPS and hosting options:\n"
            "- [Beget](https://krivoshein.site/beget): Russian VPS and shared hosting with a clean control panel, great for WordPress and web apps\n"
            "- [FirstVDS](https://krivoshein.site/firstvds): reliable Russian VPS/VDS with clear pricing for sites, Docker, and bots\n"
            "- [Selectel](https://krivoshein.site/selectel): cloud servers in Russia for scalable projects\n"
            "- [AVA Hosting](https://krivoshein.site/ava): international VPS outside Russia\n\n"
            "Turnkey VPS setup starts from 10,000 ₽ (server rental is paid directly to the provider). "
            "Need help choosing a plan? Message [MAX](https://krivoshein.site/max/) or [@DrSlon](https://t.me/DrSlon)."
        )
    return (
        "Из проверенных вариантов VPS и хостинга:\n"
        "- [Beget](https://krivoshein.site/beget): VPS и хостинг в РФ с удобной панелью, хорошо подходит для WordPress и сайтов\n"
        "- [FirstVDS](https://krivoshein.site/firstvds): стабильные VPS/VDS в РФ для сайтов, Docker и ботов\n"
        "- [Selectel](https://krivoshein.site/selectel): облачные серверы в РФ, если нужен запас под масштабирование\n"
        "- [AVA Hosting](https://krivoshein.site/ava): зарубежные VPS для проектов вне РФ\n\n"
        "Настройка VPS под ключ стоит от 10 000 ₽ (аренда сервера оплачивается отдельно у провайдера). "
        "Если нужно подобрать тариф под задачу, напишите в [MAX](https://krivoshein.site/max/) или [@DrSlon](https://t.me/DrSlon)."
    )
