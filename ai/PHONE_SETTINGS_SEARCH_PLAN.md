# Phone settings search, and the cache settings in it (plan, UTB-1659)

Status: implemented 24 December 2026 (this branch). Owner requests 39 (the phone Settings screen has no search)
and 15 (the stream and film cache settings must be findable).

Related: `ai/WEB_SETTINGS_PLAN.md` (the web Settings page and its search), the TV search of PRs #616/#629
(`SettingsSearch.java`, release 0.3.160), `ai/PHONE_SETTINGS_SEARCH_PLAN.md` tests below.

---

## What changes for you

- The phone app's Settings screen has a search field under the title. Typing a phrase shows every matching
  setting whose title, section path or help text holds every word of it (a help-only phrase like "dictation"
  finds "Release the microphone when another app records"). Online the server's ranked index decides the results;
  offline the same rule runs over the local list. Tapping a result clears the field, jumps to the setting and
  highlights it; a setting hidden by the screen state shows a short note at its place instead of its controls.
  Clearing the field brings the whole screen back.
- The web Settings page search matches the title, description, help text and section path of every setting
  (the help text comes from the schema's `help` field), keeps the server's ranked order, shows the matched help
  snippet under the row, and scrolls to and highlights the top match.
- The TV search is unchanged: it already matches the help text. The cache settings are checked against its index
  and are findable: "Film disk cache" (Settings > AI features) by "cache", "film", and by its help text ("USB
  stick", "plays smoothly"); the Films stream settings "Few-streams fallback" and "Stream addon address" by
  "stream".

## The one shared search index

The four fields, and the rule every client applies:

| Field | Web (`schema.json` via `GET /v1/settings/schema`) | Phone (`settingsRows`) | TV (`settings_index.json`) |
|---|---|---|---|
| title | `title` | row title | `title` |
| path | group title | row section | path |
| description | `description` | merged into the row's help text | (the row itself) |
| help text | `help` (optional) | the text under the row (description plus optional schema `help`) | `help` |

The rule (the TV's `SettingsSearch.java` is the reference): case and accents do not count; a word matches inside
a longer one ("focus" finds "focused"); every word of the query must match one of the indexed fields, ranked title
over path over help. The key is not a search field; the phone uses it only to map server hits onto its rows. The
phone and web match over their own fields, so the rule is shared and the field sets differ by what each client
shows. Online the phone uses the server index (`GET /v1/settings/index`) and maps its hits onto the rows by key;
offline it runs the same ranking over `settingsRows`. The phone row title and the schema description/help text of
every phone setting match the schema title and combined description/help exactly, so an online and an offline
search return the same rows, ranks and snippets. The wake word row carries the schema description and both scope
help lines ("running" and "on screen") whatever `ListenScope` is, while the screen itself shows only the active
scope's line through `wakeWordHelp(scope)`.

## What was built

- **Schema** (`ai/settings/schema.json`, `settingsschema.py`): an optional `help` field, at most
  `MAX_HELP_CHARS` (320) characters, never a copy of the title or the description. The nine TV/web settings carry
  the help text the TV shows under them (`utubot_strings.xml` descriptions): assess, mark only, answer in menu,
  summary panel, auto captions, auto cuts, trailer for films, update checks, development mode. The phone settings
  also carry their row help text (wake word, input gain, microphone source), so the server index finds the same
  phrases as the phone's local list. The microphone source schema description and help carry the full option help
  lines the screen shows under each option ("The default and the best choice.", "Many phones add automatic gain
  here, so the level changes.", "Raw sound with no gain or noise handling: quiet and noisy. Not on every phone.",
  "Test builds only: plays a file instead of the microphone."); the phone row builds the same text from
  `MicSource.entries`, so online and offline searches agree sentence for sentence. Adding the phone keys raised
  `schema_version` to 4 and gave them `since: 4`.
- **Web** (`web/ui/js/pages/settings.js`): `SEARCHABLE` is `title, description, help`. The page draws the
  schema as it comes, so a setting with help is searched without another UI edit, and the server index
  (`GET /v1/settings/index`) supplies the ranked hits; the page orders pages, groups and rows by that rank, and
  falls back to the same accent-insensitive local ranking when the server does not answer; a stale failed index
  answer does not clear a newer query's hits. The matched help snippet shows under the row, and the top match is
  scrolled into view and outlined with the focus highlight.
- **Phone** (`phone/.../ui/SettingsSearch.kt`, `SettingsScreen.kt`): a pure matcher (`SettingsSearch`, the phone
  half of the rule) and a search field. It ranks title, section path and help text, case and accents ignored.
  With a query the screen lists the matching rows (section, title, snippet or help); online the server's ranked
  index decides the rows, offline the local list does. With an empty query the whole screen is unchanged.
  `settingsRows` carries every row of the screen with the help text under it, so a row cannot be missed by the
  search when its help text changes. Tapping a result clears the query, sets the highlight key, and the full screen
  scrolls to and highlights that setting; settings hidden by the screen state (microphone source in a release
  build, sensitivity and input gain with the wake word off, pause listening with the microphone off or asleep)
  still render their setting block with a short note, so the jump and highlight work.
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
  match, accents, section path matches, key not a search field, title/path/help ranking, broad queries uncapped,
  server hits mapped by key, every row help word present in the server index from `ai/settings/schema.json` and
  the server help words present in the row help, and `onlineAndOfflineSearchReturnTheSameRowsForEveryScopeAndPhrase`
  pinning equal rows, ranks and snippets for both ListenScopes), with the screen's screenshot references
  regenerated at the new height (3000 dp) and the search previews added at 412 x 915 dp.
- Backend: `tests/test_settings_index.py` checks the phone keys and phrases online (quiet voices, steady level,
  raw sound, general source, test builds, running, on screen), broad queries uncapped, the key not searched, and
  the route's ranked order; `tests/test_settings_search_help.py` compares the phone rows' help words with the
  server index; `tests/test_settings_schema.py` pins `since: 4`.
- Web: `tests/js/settings.test.mjs` (help-only match, case, partial word, accents, ranked order, focus highlight
  and scroll, stale failed index request).
- TV: the existing `SettingsSearchTest`/`SettingsIndexAssetTest` (Java) keep the shipped index honest.

Parity: n/a, not an AI feature; the browser extension has no settings screen (the schema search serves the TV
app and the web app).

## Not done (later steps)

- The schema `help` field for the settings that have no distinct TV help text yet.