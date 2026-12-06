"""Outcome of a page read through the research browser (plan r2, checkpoint B2).

``classify`` is a pure function: no network, no clock, no browser. Its inputs are the URL that was asked for, the URL the
page ended on (after redirects), the HTTP status when known, and the Playwright accessibility snapshot text of the page
(a YAML-like tree, not HTML). Its output is an ``Outcome`` of kind ``ok``, ``login_required``, ``blocked`` or ``failed``,
a short reason and a confidence in 0..1.

The rules are generic (no list of sites): a redirect to a login path or login host; a password field or a login button
on a form in a page with little other text; login-wall phrases in several languages; captcha, bot-check and access-denied
phrases on small pages; an empty or tiny page. A login link in the header of a normal article is not a login wall.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import unquote, urlsplit

OK = "ok"
LOGIN_REQUIRED = "login_required"
BLOCKED = "blocked"
FAILED = "failed"
Kind = Literal["ok", "login_required", "blocked", "failed"]

LOGIN_PROSE_MAX_WORDS = 80
SMALL_PAGE_WORDS = 150
MIN_TEXT_WORDS = 15
STATUS_UNAUTHORIZED = 401
STATUS_FORBIDDEN = 403
STATUS_TOO_MANY = 429
STATUS_ERROR = 400

CONFIDENCE_REDIRECT = 0.9
CONFIDENCE_PASSWORD = 0.95
CONFIDENCE_FORM_BUTTON = 0.85
CONFIDENCE_PHRASE = 0.7
CONFIDENCE_BLOCKED = 0.8
CONFIDENCE_STATUS = 0.8
CONFIDENCE_FAILED = 0.8
CONFIDENCE_OK = 0.9
CONFIDENCE_OK_NO_STATUS = 0.8

LOGIN_PATH_SEGMENTS = frozenset(
    {
        "login",
        "log-in",
        "log_in",
        "signin",
        "sign-in",
        "sign_in",
        "auth",
        "authenticate",
        "account",
        "accounts",
    }
)
LOGIN_HOST_LABELS = frozenset({"login", "signin", "sign-in", "auth", "accounts", "account"})

PASSWORD_NAME = re.compile(
    r"password|passwort|mot de passe|contraseña|contrasena|senha|parola|пароль|şifre|sifre|wachtwoord|密码|密碼|パスワード",
    re.IGNORECASE,
)
LOGIN_PHRASE = re.compile(
    r"log in|log into|log-in|login to|sign in|sign into|see more on|"
    r"anmelden|einloggen|melden sie sich an|connectez-vous|se connecter|inicia(?:r)? sesi[oó]n|"
    r"accedi|effettua l.accesso|fazer login|iniciar sess[aã]o|inloggen|aanmelden|"
    r"giri[sş] yap|oturum a[cç]|войти|войдите|zaloguj|ログイン|登录|登入",
    re.IGNORECASE,
)
BLOCKED_PHRASE = re.compile(
    r"captcha|unusual traffic|access denied|are you a robot|not a robot|verify you are human|"
    r"verify you're human|checking your browser|just a moment|request blocked|automated queries|"
    r"too many requests|zugriff verweigert|acceso denegado|accès refusé|erişim engellendi",
    re.IGNORECASE,
)

LINE = re.compile(
    r'^\s*-\s+([A-Za-z][\w-]*)(?:\s+"((?:[^"\\]|\\.)*)")?(?:\s+\[[^\]]*\])*\s*(?::\s*(.*))?$'
)
WORD = re.compile(r"\w+")
PROSE_ROLES = frozenset({"paragraph", "text", "heading", "strong", "emphasis", "blockquote"})
FORM_ROLES = frozenset({"textbox", "combobox", "searchbox", "spinbutton"})
BUTTON_ROLES = frozenset({"button"})


@dataclass(frozen=True)
class Outcome:
    kind: Kind
    reason: str
    confidence: float


@dataclass(frozen=True)
class _Tree:
    total_words: int
    prose_words: int
    text: str
    password_field: bool
    form_field: bool
    login_phrase: bool
    login_button: bool


def _words(value: str) -> int:
    return len(WORD.findall(value))


def _parse(text: str) -> _Tree:
    total = 0
    prose = 0
    pieces: list[str] = []
    password = False
    form = False
    phrase = False
    login_button = False
    for raw in text.splitlines():
        match = LINE.match(raw)
        if not match:
            continue
        role = match.group(1).lower()
        name = match.group(2) or ""
        payload = match.group(3) or ""
        shown = " ".join(part for part in (name, payload.strip().strip('"')) if part)
        count = _words(shown)
        total += count
        if not shown:
            continue
        pieces.append(shown)
        if role in PROSE_ROLES:
            prose += count
        if role in FORM_ROLES:
            form = True
            if PASSWORD_NAME.search(name):
                password = True
        if role in PROSE_ROLES or role in BUTTON_ROLES or role == "heading":
            if LOGIN_PHRASE.search(shown):
                phrase = True
                if role in BUTTON_ROLES:
                    login_button = True
    return _Tree(
        total_words=total,
        prose_words=prose,
        text=" ".join(pieces).lower(),
        password_field=password,
        form_field=form,
        login_phrase=phrase,
        login_button=login_button,
    )


def _is_login_url(url: str) -> bool:
    parts = urlsplit(url)
    host_label = (parts.hostname or "").split(".")[0].lower()
    if host_label in LOGIN_HOST_LABELS:
        return True
    segments = [unquote(segment).lower() for segment in parts.path.split("/")]
    return any(segment in LOGIN_PATH_SEGMENTS for segment in segments)


def classify(requested_url: str, final_url: str, status: int | None, text: str) -> Outcome:
    tree = _parse(text)
    small = tree.total_words < SMALL_PAGE_WORDS
    little_prose = tree.prose_words < LOGIN_PROSE_MAX_WORDS
    final = final_url or requested_url

    if _is_login_url(final) and not _is_login_url(requested_url):
        return Outcome(LOGIN_REQUIRED, "redirected_to_login", CONFIDENCE_REDIRECT)
    if status in (STATUS_FORBIDDEN, STATUS_TOO_MANY):
        return Outcome(BLOCKED, f"status_{status}", CONFIDENCE_STATUS)
    if small and BLOCKED_PHRASE.search(tree.text):
        return Outcome(BLOCKED, "blocked_phrase", CONFIDENCE_BLOCKED)
    if little_prose and tree.password_field:
        return Outcome(LOGIN_REQUIRED, "password_form", CONFIDENCE_PASSWORD)
    if little_prose and tree.form_field and tree.login_button:
        return Outcome(LOGIN_REQUIRED, "login_button_form", CONFIDENCE_FORM_BUTTON)
    if little_prose and tree.login_phrase:
        return Outcome(LOGIN_REQUIRED, "login_phrase", CONFIDENCE_PHRASE)
    if status == STATUS_UNAUTHORIZED:
        return Outcome(LOGIN_REQUIRED, "status_401", CONFIDENCE_STATUS)
    if status is not None and status >= STATUS_ERROR:
        return Outcome(FAILED, f"status_{status}", CONFIDENCE_FAILED)
    if tree.total_words < MIN_TEXT_WORDS:
        return Outcome(FAILED, "empty_text", CONFIDENCE_FAILED)
    confidence = CONFIDENCE_OK if status is not None else CONFIDENCE_OK_NO_STATUS
    return Outcome(OK, "content", confidence)
