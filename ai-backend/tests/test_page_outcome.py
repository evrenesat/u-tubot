from __future__ import annotations

from pathlib import Path

import pytest

from utubot.page_outcome import BLOCKED, FAILED, LOGIN_REQUIRED, OK, Outcome, classify

FIXTURES = Path(__file__).parent / "fixtures" / "page_outcome"
ARTICLE_URL = "https://news.example.com/story/harbour-ferry"
WALL_URL = "https://social.example.com/"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_social_login_wall_needs_login():
    out = classify(WALL_URL, WALL_URL, 200, _read("social_login_wall.yaml"))
    assert out.kind == LOGIN_REQUIRED
    assert out.reason == "password_form"
    assert out.confidence >= 0.9


def test_photo_login_wall_needs_login():
    out = classify(
        "https://photo.example.com/",
        "https://photo.example.com/",
        200,
        _read("photo_login_wall.yaml"),
    )
    assert out.kind == LOGIN_REQUIRED
    assert out.reason == "password_form"


def test_news_article_with_header_sign_in_link_is_ok():
    out = classify(ARTICLE_URL, ARTICLE_URL, 200, _read("news_article_login_link.yaml"))
    assert out == Outcome(OK, "content", out.confidence)
    assert out.kind == OK


def test_captcha_page_is_blocked():
    out = classify(WALL_URL, WALL_URL, 200, _read("captcha_page.yaml"))
    assert out.kind == BLOCKED
    assert out.reason == "blocked_phrase"


def test_empty_page_is_failed():
    out = classify(ARTICLE_URL, ARTICLE_URL, 200, _read("empty_page.yaml"))
    assert out.kind == FAILED
    assert out.reason == "empty_text"


def test_redirect_to_login_path_is_login_required():
    article = _read("news_article_login_link.yaml")
    out = classify(ARTICLE_URL, "https://news.example.com/account/signin?next=/story", 200, article)
    assert out.kind == LOGIN_REQUIRED
    assert out.reason == "redirected_to_login"


def test_redirect_to_login_host_is_login_required():
    out = classify(
        ARTICLE_URL, "https://login.example.net/start", 200, _read("news_article_login_link.yaml")
    )
    assert out.kind == LOGIN_REQUIRED


def test_login_requested_directly_is_not_a_redirect():
    article = _read("news_article_login_link.yaml")
    out = classify("https://news.example.com/login", "https://news.example.com/login", 200, article)
    assert out.reason != "redirected_to_login"


def test_status_401_is_login_required_and_403_or_429_blocked():
    text = _read("news_article_login_link.yaml")
    assert classify(ARTICLE_URL, ARTICLE_URL, 401, text).kind == LOGIN_REQUIRED
    assert classify(ARTICLE_URL, ARTICLE_URL, 403, text).kind == BLOCKED
    assert classify(ARTICLE_URL, ARTICLE_URL, 429, text).kind == BLOCKED


def test_server_error_status_is_failed():
    out = classify(ARTICLE_URL, ARTICLE_URL, 500, _read("news_article_login_link.yaml"))
    assert out.kind == FAILED
    assert out.reason == "status_500"


def test_no_status_still_classifies_content():
    out = classify(ARTICLE_URL, ARTICLE_URL, None, _read("news_article_login_link.yaml"))
    assert out.kind == OK


@pytest.mark.parametrize(
    "phrase",
    [
        "Anmelden, um weiterzulesen",
        "Connectez-vous pour continuer",
        "Inicia sesión para ver más",
        "Войдите, чтобы продолжить",
        "Giriş yap ve devam et",
    ],
)
def test_login_wall_phrases_in_several_languages(phrase):
    text = f'- main:\n  - heading "{phrase}" [level=1]\n  - button "{phrase}"\n'
    out = classify(WALL_URL, WALL_URL, 200, text)
    assert out.kind == LOGIN_REQUIRED
    assert out.reason == "login_phrase"


def test_login_phrase_in_long_article_is_not_a_wall():
    body = "\n".join(
        f"  - paragraph: Sentence number {i} tells a long story about the harbour and the council vote."
        for i in range(12)
    )
    text = f"- main:\n{body}\n  - paragraph: Sign in to comment on this article.\n"
    assert classify(ARTICLE_URL, ARTICLE_URL, 200, text).kind == OK


def test_password_field_in_long_article_is_not_a_wall():
    body = "\n".join(
        f"  - paragraph: Sentence number {i} tells a long story about the harbour and the council vote."
        for i in range(12)
    )
    text = f'- main:\n{body}\n  - textbox "Password"\n'
    assert classify(ARTICLE_URL, ARTICLE_URL, 200, text).kind == OK


def test_captcha_phrase_in_long_page_is_not_blocked():
    body = "\n".join(
        f"  - paragraph: Sentence number {i} says the word captcha as part of a review of anti bot tools."
        for i in range(12)
    )
    out = classify(ARTICLE_URL, ARTICLE_URL, 200, f"- main:\n{body}\n")
    assert out.kind == OK


def test_tiny_text_is_failed():
    out = classify(ARTICLE_URL, ARTICLE_URL, 200, "- main:\n  - paragraph: Hello there.\n")
    assert out.kind == FAILED


def test_empty_input_is_failed():
    assert classify(ARTICLE_URL, ARTICLE_URL, 200, "").kind == FAILED


def test_article_fixtures_never_login_required():
    article = _read("news_article_login_link.yaml")
    for url in (ARTICLE_URL, "https://news.example.com/world/story-2", "https://news.example.com/"):
        assert classify(url, url, 200, article).kind == OK
