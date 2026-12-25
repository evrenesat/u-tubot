# Phone settings search, and the cache settings in it (plan, UTB-1659)

Status: implemented 24 December 2026 (this branch). Owner requests 39 (the phone Settings screen has no search)
and 15 (the stream and film cache settings must be findable).

Related: `ai/WEB_SETTINGS_PLAN.md` (the web Settings page and its search), the TV search of PRs #616/#629
(`SettingsSearch.java`, release 0.3.160), `ai/PHONE_SETTINGS_SEARCH_PLAN.md` tests below.

---

## What changes for you

- The phone app's Settings screen has a search field under the title. Typing a phrase shows the settings whose
  title or help text holds every word of it (a help-only phrase like "dictation" finds "Release the microphone
  when another app records"). Clearing the field brings the whole screen back.
- The web Settings page search now also matches the help text of a setting, not only its title, description and
  key (PR #592 was never on main; the help text comes from the schema's new `help` field).
- The TV search is unchanged: it already matches the help text. The cache settings are checked against its index
  and are findable: "Film disk cache" (Settings > AI features) by "cache", "film", and by its help text ("USB
  stick", "plays smoothly"); the Films stream settings "Few-streams fallback" and "Stream addon address" by
  "stream".

## The one shared search index

The four fields, and the rule every client applies:

| Field | Web (`schema.json` via `GET /v1/settings/schema`) | Phone (`settingsRows`) | TV (`settings_index.json`) |
|---|---|---|---|
| title | `title` | row title | `title` |
| description | `description` | (the row itself) | (the row itself) |
| key | `key` | (the key is not shown) | (the key is not shown) |
| help text | `help` (new, optional) | the text under the row | `help` |

The rule (the TV's `SettingsSearch.java` is the reference): case and accents do not count; a word matches inside
a longer one ("focus" finds "focused"); every word of the query must match one of the indexed fields. The phone
and web match over their own fields (the phone has no description or key; the web row is its own description), so
the rule is shared and the field sets differ by what each client shows.

## What was built

- **Schema** (`ai/settings/schema.json`, `settingsschema.py`): an optional `help` field, at most
  `MAX_HELP_CHARS` (160) characters, never a copy of the title or the description. Nine settings carry it, the
  help text the TV shows under them (`utubot_strings.xml` descriptions): assess, mark only, answer in menu,
  summary panel, auto captions, auto cuts, trailer for films, update checks, development mode.
- **Web** (`web/ui/js/pages/settings.js`): `SEARCHABLE` is `title, description, key, help`. The page draws the
  schema as it comes, so a setting with help is searched without another UI edit. Showing the matched help inside
  the row (as PR #592 did) is a later step; the search returns the row either way.
- **Phone** (`phone/.../ui/SettingsSearch.kt`, `SettingsScreen.kt`): a pure matcher (`SettingsSearch`, the phone
  half of the rule) and a search field. With a query the screen lists the matching rows (section, title, help);
  with an empty query the whole screen is unchanged. `settingsRows` carries every row of the screen with the help
  text under it, so a row cannot be missed by the search when its help text changes.
- **TV**: nothing to build. The index (`common/src/main/assets/settings_index.json`) already holds "Film disk
  cache" with its help text, and `SettingsSearch.rank` scores the help text (`HELP_CONTAINS`).

Assumption: no TV setting is named "stream cache"; the film cache setting caches the film's stream and the Films
section holds the two stream settings ("Few-streams fallback", "Stream addon address"). All three are in the TV
search index and the test pins them.

## Tests

- `ai-backend/tests/test_settings_search_help.py`: the three paths from the sources and the index they read —
  the web `SEARCHABLE` fields and a help-only phrase per schema setting (case-insensitive, partial words), the
  phone search field, matcher rule and rows, and the TV index: the cache settings returned by title and by help
  text. Run: `cd ai-backend && uv run pytest -q tests/test_settings_search_help.py`.
- Phone: `SettingsSearchTest.kt` (empty query, title case, help-only phrase, partial word, every word must
  match, accents) with the screen's screenshot references regenerated at the new height (2588 dp).
- Web: `tests/js/settings.test.mjs` (help-only match, case, partial word).
- TV: the existing `SettingsSearchTest`/`SettingsIndexAssetTest` (Java) keep the shipped index honest.

Parity: n/a, not an AI feature; the browser extension has no settings screen (the schema search serves the TV
app and the web app).

## Not done (later steps)

- The web row shows the matched help text under the description (PR #592's snippet).
- The phone results list is read-only: tapping a result could scroll to and focus the row.
- The schema `help` field for the settings that have no distinct TV help text yet.