# Refine: R4 mobile-first web UI epic #9 (UTB-1210)

**Task**: Refine draft evrenesat/u-tubot#9 (R4: mobile-first web UI to steer u·tubot)

**Action taken**: (b) It is an epic: split it into child issues, each with its own 'Expected' section.

## Summary

The issue lists thirteen capabilities of a phone-first web app that steers u·tubot. Checked
against `main` (c1368e2e2), nine are already built and phone-tested, one is owned by another
issue, and three are genuinely missing. The epic body now carries the evidence and the child
list, and the `epic` label was added.

## Already in place (no child)

Web UI in `ai-backend/src/utubot/web/ui/`, captured at 390x844 with an overflow check at 360 px
by `docs/screenshots/webui/capture.cjs`:

- **providers and models**: live list, refresh and "(new)" marks - `web/ui/js/pages/models.js`,
  `webroutes.py:242-248`, `llm.py:573-588`, `modelcatalog.py`, background refresh `app.py:469-483`
- **per-task models**: `models.js:5-11,22-117` writing `PUT /v1/me/settings`
  (`webroutes.py:209-219`); the admin per-feature override `admin.js:273-293`
- **prompt sets**: `prompts.js`, routes `app.py:1432-1501`
- **hide/mark policy**: `filtering.js`, the `filtering.*` keys of `ai/settings/schema.json`
- **devices and TV links**: `devices.js:184-313` (list, revoke, pair code, QR, one-step enroll
  link) to `webroutes.py:280-313`, `app.py:963-1001`
- **activity/queue**: `home.js:63-73`, `later.js`, the cut queue `cuts.js:378-486`, `job.js`,
  the error ledger `ledger.js`
- **update channel**: per TV from the web - `updates.checks`, `updates.interval_minutes`,
  `updates.development_mode` (`ai/settings/schema.json`, `settings.js:879-916`) plus the
  read-only Updates page. A second published channel is an owner-pipeline matter, not a web gap
- **settings push to the TV**: built as the TV long poll of `/v1/device/settings` with per-TV
  tabs, applied/waiting chips and History (`devicesettings.py:633-826`, `settings.js`,
  `UtubotSettingsSyncRunner.java`), off by default (`[settings_sync] enabled = false`,
  `config.py:1166-1182`). The under-one-second live push is `ai/WEB_SETTINGS_PLAN.md`
  checkpoint 7, blocked on voice checkpoint 3
- **caption jobs, per video**: `#/captions` (`POST /v1/videos/{id}/transcribe`, the jobs card,
  cancel and retry), `app.py:1612-1728`, `webroutes.py:324-366`

Owned elsewhere: **preload rules** - the backend half is #11 (R6), which keeps the rules, the
budgets and the scheduled preload, and must ship their web surface with it.

## Children created

### #619 (tier:heavy, agent-ready): cache controls on the web

Expected: `GET /v1/admin/cache` (admin only, bounded listing per video with kinds, rows, bytes
and newest write), the existing per-video inventory and purge reused, an Admin -> Cache page
built with `h()` and `textContent`, phone capture at 390 and 360 px, backend and web tests,
contract and parity rows. Rollback: remove the page and the route.

### #620 (tier:heavy, agent-ready): captions for the new videos of a channel

Expected: per-user channel rules (`GET`/`PUT`/`DELETE /v1/caption-channels/{id}`), a rule that
queues the caption job when a device first shows a video of that channel - the feed answer
(`app.py:1370`) or the opened video (`app.py:1820`), exactly where the channel cut rules fire
(`autocuts.py`), one row per (user, video) so nothing is queued twice, a Channels card on
`#/captions` mirroring the cut-channels card (`settings.js:784`), no new TV preference and no
schema key. It is the half of #11 that needs no YouTube account: no polling, no account access.

### #621 (tier:heavy, backlog): the web surface of the preload rules

Depends on #11. Expected: one phone-first page over #11's routes and the existing
`/v1/batch`, `/v1/shelf`, `/v1/status`, `/v1/jobs`; no second rule engine, no control #11 does
not expose.

### #622 (tier:heavy, backlog): TV settings shrink

Depends on the owner setting `[settings_sync] enabled = true` and every TV reporting "Synced".
Expected: the TV keeps Link this TV (the existing pair code and Import setup), Summary panel
(`ai.summary_panel`) and Mark only (`ai.mark_only`); an unsynced TV keeps the full list; every
getter, preference and `UtubotSettingsSync.KEYS` entry stays, so no value is lost;
`settings_index.json` regenerated; unit tests, an emulator run against the mock backend with no
route out, and the touched upstream files listed in `ai/APP_INTEGRATION.md`. The inherited
base-app settings are not touched; `ai/WEB_SETTINGS_PLAN.md` checkpoint 8 stays separate.

## Epic #9 updated

Body: the original request kept, then the evidence above, the four children as a checklist, and
what is not a child (#11 for backend preloading and the account-linked captions,
`WEB_SETTINGS_PLAN.md` checkpoint 7 for the live push). One comment records the split. Labels:
`epic` added, `backlog` kept (an umbrella is not picked up directly).

## No owner question

Every piece was settled by the issue text, `ai/WEB_SETTINGS_PLAN.md` (checkpoints 1 to 6
implemented) or the existing code, so no decision card was posted. The only owner action is
switching the settings sync on when #622 is ready, which is recorded in the epic body.

## Status

#9 is split and labelled; #619 and #620 are agent-ready, #621 and #622 are backlog with their
dependencies named. No code changed, so no test ran.
