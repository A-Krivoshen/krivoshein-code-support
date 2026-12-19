from app.web.service import _looks_english


def test_russian_with_tech_terms():
    for t in ["WordPress и VPS", "Сайт на Flask", "VPS настройка", "nginx", "VPS", "Docker", "Telegram", "MAX"]:
        assert _looks_english(t) is False, t


def test_english_phrases():
    for t in ["Flask site", "WordPress development", "How much does a website cost?"]:
        assert _looks_english(t) is True, t
