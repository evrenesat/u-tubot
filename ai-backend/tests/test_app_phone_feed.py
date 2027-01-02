from __future__ import annotations

import json

import httpx

VALID = {
    "package": "dev.utubot.phone",
    "versionCode": 11,
    "versionName": "0.3.8",
    "file": "utubot-phone-0.3.8.apk",
    "sha256": "ab" * 32,
    "size": 31316901,
}


def anon(env):
    return httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")


def publish(env, tmp_path, doc) -> None:
    app_dir = tmp_path / "app"
    app_dir.mkdir(exist_ok=True)
    env.cfg.server.app_dir = str(app_dir)
    text = doc if isinstance(doc, str) else json.dumps(doc)
    (app_dir / "phone.json").write_text(text, encoding="utf-8")


async def test_valid_feed_is_served_without_auth(env, tmp_path):
    publish(env, tmp_path, VALID)
    r = await anon(env).get("/app/phone.json")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.headers["cache-control"] == "no-cache"
    assert r.json() == VALID


async def test_missing_feed_is_404(env, tmp_path):
    env.cfg.server.app_dir = str(tmp_path / "empty")
    r = await anon(env).get("/app/phone.json")
    assert r.status_code == 404
    assert r.json() == {"error": "not found"}


async def test_malformed_feed_is_404(env, tmp_path):
    publish(env, tmp_path, "{not json")
    assert (await anon(env).get("/app/phone.json")).status_code == 404


async def test_wrong_package_is_404(env, tmp_path):
    publish(env, tmp_path, {**VALID, "package": "dev.example.other"})
    assert (await anon(env).get("/app/phone.json")).status_code == 404


async def test_invalid_fields_are_404(env, tmp_path):
    bad = [
        {**VALID, "versionCode": 0},
        {**VALID, "versionCode": "11"},
        {**VALID, "versionCode": True},
        {**VALID, "size": 0},
        {**VALID, "size": 1.5},
        {**VALID, "sha256": "ab" * 31},
        {**VALID, "sha256": "AB" * 32},
        {**VALID, "file": "../../tubeai.sqlite"},
        {**VALID, "file": "utubot-phone-0.3.8.apk/../../x"},
        {**VALID, "file": "/etc/passwd.apk"},
        {**VALID, "file": "x.apk\n"},
        {k: v for k, v in VALID.items() if k != "sha256"},
        {k: v for k, v in VALID.items() if k != "versionName"},
        {**VALID, "versionName": ""},
        {**VALID, "versionName": "   "},
        {**VALID, "versionName": 11},
        {**VALID, "versionName": "x" * 65},
        ["not", "an", "object"],
    ]
    for doc in bad:
        publish(env, tmp_path, doc)
        r = await anon(env).get("/app/phone.json")
        assert r.status_code == 404, doc
        assert r.json() == {"error": "not found"}, doc


async def test_path_like_file_name_is_refused_even_if_apk_named(env, tmp_path):
    publish(env, tmp_path, {**VALID, "file": "sub/utubot-phone-0.3.8.apk"})
    assert (await anon(env).get("/app/phone.json")).status_code == 404


async def test_changelog_notes_are_served(env, tmp_path):
    publish(env, tmp_path, {**VALID, "changelog": ["Wake word fixed", "Update row added"]})
    r = await anon(env).get("/app/phone.json")
    assert r.status_code == 200
    assert r.json() == {**VALID, "changelog": ["Wake word fixed", "Update row added"]}


async def test_changelog_is_cleaned(env, tmp_path):
    long = "x" * 500
    publish(
        env,
        tmp_path,
        {
            **VALID,
            "changelog": [
                7,
                "",
                "   ",
                f"  {long}  ",
                *[f"note {i}" for i in range(12)],
            ],
        },
    )
    r = await anon(env).get("/app/phone.json")
    assert r.status_code == 200
    notes = r.json()["changelog"]
    assert all(isinstance(note, str) and note == note.strip() for note in notes)
    assert all(len(note) <= 200 for note in notes)
    assert len(notes) <= 8
    assert notes[0] == long[:200]
    assert notes[1:] == [f"note {i}" for i in range(7)]


async def test_changelog_that_is_not_a_list_is_dropped(env, tmp_path):
    for changelog in ("one string", {"a": 1}, 5, None, []):
        publish(env, tmp_path, {**VALID, "changelog": changelog})
        r = await anon(env).get("/app/phone.json")
        assert r.status_code == 200, changelog
        assert "changelog" not in r.json(), changelog


async def test_notes_and_title_are_served_when_plain_and_within_limits(env, tmp_path):
    notes = "New: films row\nFixed: cut picker"
    publish(env, tmp_path, {**VALID, "notes": notes, "notes_title": "0.3.8 changes"})
    r = await anon(env).get("/app/phone.json")
    assert r.status_code == 200
    assert r.json() == {**VALID, "notes": notes, "notes_title": "0.3.8 changes"}


async def test_notes_are_optional(env, tmp_path):
    publish(env, tmp_path, VALID)
    assert (await anon(env).get("/app/phone.json")).json() == VALID


async def test_oversized_or_non_text_notes_are_left_out_and_the_feed_still_serves(env, tmp_path):
    publish(
        env,
        tmp_path,
        {**VALID, "notes": "x" * 2001, "notes_title": ["not", "text"]},
    )
    r = await anon(env).get("/app/phone.json")
    assert r.status_code == 200
    assert r.json() == VALID
    publish(env, tmp_path, {**VALID, "notes": "x" * 2000, "notes_title": "t" * 121})
    r = await anon(env).get("/app/phone.json")
    assert r.json() == {**VALID, "notes": "x" * 2000}


async def test_phone_changelog_lists_newest_first_and_keeps_the_notes(env, tmp_path):
    publish(env, tmp_path, {**VALID, "notes": "New: a", "notes_title": "Older"})
    assert (await anon(env).get("/app/phone.json")).status_code == 200
    publish(
        env,
        tmp_path,
        {
            **VALID,
            "versionCode": 12,
            "versionName": "0.3.9",
            "file": "utubot-phone-0.3.9.apk",
            "notes": "Fixed: b",
        },
    )
    assert (await anon(env).get("/app/phone.json")).status_code == 200
    r = await anon(env).get("/app/phone-changelog.json")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-cache"
    entries = r.json()["entries"]
    assert [e["versionCode"] for e in entries] == [12, 11]
    assert entries[0] == {
        "versionName": "0.3.9",
        "versionCode": 12,
        "date": entries[0]["date"],
        "notes_title": "",
        "notes": "Fixed: b",
    }
    assert entries[1]["notes"] == "New: a" and entries[1]["notes_title"] == "Older"
    assert entries[0]["date"].endswith("Z") and len(entries[0]["date"]) == 20


async def test_phone_changelog_is_empty_without_a_feed_and_caps_at_twenty(env, tmp_path):
    env.cfg.server.app_dir = str(tmp_path / "none")
    assert (await anon(env).get("/app/phone-changelog.json")).json() == {"entries": []}
    for code in range(1, 26):
        publish(
            env,
            tmp_path,
            {
                **VALID,
                "versionCode": code,
                "versionName": f"0.3.{code}",
                "file": f"utubot-phone-0.3.{code}.apk",
            },
        )
        assert (await anon(env).get("/app/phone.json")).status_code == 200
    entries = (await anon(env).get("/app/phone-changelog.json")).json()["entries"]
    assert len(entries) == 20
    assert entries[0]["versionCode"] == 25


async def test_a_refused_feed_is_not_recorded(env, tmp_path):
    publish(env, tmp_path, {**VALID, "package": "dev.example.other"})
    assert (await anon(env).get("/app/phone.json")).status_code == 404
    assert (await anon(env).get("/app/phone-changelog.json")).json() == {"entries": []}


async def test_a_feed_without_a_plain_version_name_is_refused_and_not_recorded(env, tmp_path):
    publish(env, tmp_path, {k: v for k, v in VALID.items() if k != "versionName"})
    assert (await anon(env).get("/app/phone.json")).status_code == 404
    assert (await anon(env).get("/app/phone-changelog.json")).json() == {"entries": []}


async def test_a_recorded_phone_changelog_stays_after_the_feed_is_removed(env, tmp_path):
    publish(env, tmp_path, {**VALID, "notes": "New: a"})
    assert (await anon(env).get("/app/phone.json")).status_code == 200
    (tmp_path / "app" / "phone.json").unlink()
    entries = (await anon(env).get("/app/phone-changelog.json")).json()["entries"]
    assert len(entries) == 1 and entries[0]["notes"] == "New: a"
