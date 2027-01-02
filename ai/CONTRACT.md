# u·tubot wire contract v1

The TV app (`stutubot` flavor) talks only to the u·tubot backend. The backend owns
all model calls (any OpenAI-compatible endpoint), downloads, ASR and per-user policy. The app stays
thin: it sends metadata, receives verdicts, renders marks, hides, dialogs and
subtitle tracks.

Base URL example: `https://utubot.example.com` or a LAN URL such as `http://10.0.0.5:8790`.
All paths below are under `/v1`. JSON, UTF-8. Times are seconds.

## Auth

`Authorization: Bearer <user token>` on every call except `GET /v1/health` (browsers may use a session cookie instead, see
[Web UI endpoints](#web-ui-endpoints)).
One token per person (owner, partner, ...). Unknown token: `401
{"error":"unauthorized"}`. Per-user policy (topics to hide, thresholds,
language) lives on the backend, so two TVs with different tokens behave
differently with the same APK.

Every call authenticates as one of three kinds: a paired device's token, a config or user token, or
a browser session (a cookie from a sign-in). A session made from a password, a Tailscale sign-in or
a config or user token may use the browser-only settings and secrets routes (`GET
/v1/me/settings/status|history`, `GET/PUT /v1/me/devices/{id}/settings`, `GET/PUT/DELETE
/v1/me/secrets`); a session made through a one-time web-login link is device-originated and is
refused there exactly like a device token, since any device token can mint such a link and the link
does not record which kind asked for it. A paired device's token keeps its own device channel and
the user's own routes but not those browser-only routes, and it never becomes a full browser
session: `POST /v1/auth/login` with a token always signs in, but a session made from a paired
device's token — through the one-time web-login link or by pasting the token into the sign-in form
— is device-originated (its stored `via` is `"device-token"`) and is refused the browser-only
routes exactly like the token itself, while a session made from a config or user token stores
`"user-token"` and keeps the browser powers; a session stored with the older `"token"` value, made
before the split and whose origin is unknown, counts as device-originated too. `PUT /v1/me/password`
refuses a device-originated caller, and the
user-administration writes (`POST /v1/users`, `PUT /v1/users/{name}`,
`PUT /v1/users/{name}/password`) refuse one too, so a TV's key can neither sign in as a full browser nor
choose the password that opens those routes, through its own account or the admin surface. A
config or user token is treated as a browser. A write through `PUT /v1/me/settings` is recorded
in the settings audit with `via` `web` for a browser session or a config token and `extension`
for a device-originated caller.

## Common objects

`VideoMeta` (what the app knows from the card; every field but `video_id`
optional). The assess prompt judges clickbait from the title plus this
context, so a punchy headline on a subscribed creator's regular show is not
called clickbait:

```json
{"video_id":"dQw4w9WgXcQ","title":"...","channel":"...","channel_id":"UC...",
 "duration_s":754,"published":"3 days ago","upload_date":"2026-11-20","views":"1.2M views",
 "likes":12000,"dislikes":300,"is_subscribed":true,"subscriber_count":6200000,
 "channel_description":"...","channel_titles":["...","..."],
 "is_short":false,"is_live":false,"description":"..."}
```

`Flag`:

```json
{"kind":"clickbait|low_quality|inflated|topic","label":"Clickbait",
 "severity":0.0-1.0,"reason":"short human text"}
```

`Verdict`:

```json
{"video_id":"...",
 "status":"ready|pending",        // pending = still computing, ask again later
 "action":"none|mark|hide",       // backend applies the user's policy
 "mark_label":"Clickbait · 12m≈2m", // short text for the card, null if none
 "flags":[Flag],
 "title_question":"Does X work on Y?",  // null when the title asks nothing
 "answer_short":"Yes, since v3.",       // null until known
 "insight_ready":true, "captions_ready":false}
```

`BatchVideo` (one visible row the TV sends to `POST /v1/batch`):

```json
{"video_id":"...",
 "tasks":[{"task":"summary"},{"task":"answer"},{"task":"assess"}],
 "title":"...","channel":"...","channel_id":"UC...",
 "duration_s":754,"is_live":false}
```

`BatchTaskStatus` (the state of one preloaded task, reported by `POST /v1/batch` and `GET /v1/batch`):

```json
{"task":"summary|answer|assess",
 "status":"queued|running|ready|failed",
 "priority":1,                       // background priority, never the interactive one
 "result":{...},                     // the stored result, null until `ready`
 "error":"the title poses no question",  // null until `failed`
 "updated_at":1700000000.0}
```

## Transcript status

Summaries, insights and answers are made from a real transcript only: YouTube captions (`source`
`youtube_captions`) or one the backend built from the audio (`asr`). They are **never** made from the
title, channel and description alone, so there is no `metadata_only` source any more. The responses of
`insight`, `summary` and `ask` all carry `transcript_status`, and when the transcript is the reason there
is no text they say why:

| `transcript_status` | `status` | extra fields | what the app does |
|---|---|---|---|
| `ok` | `ready` | `source` | shows the text |
| `delayed` | `pending` | `error` (user-facing, "YouTube is limiting transcript downloads; retrying in ~N min"), `retry_after_s` | shows `error`, asks again after `retry_after_s` (not before) |
| `none` | `needs_transcript` | `can_transcribe`, `message` ("No captions. Transcribe the audio in the background?", or while YouTube limits the caption API "Captions are temporarily unavailable from YouTube; transcribe the audio instead (~N s)?"), `estimate_s` (rough seconds, may be null) | shows `message`; when `can_transcribe` offers a "Transcribe in background?" action that calls `POST /v1/videos/{id}/transcribe` |
| `transcribing` | `pending` | `progress` 0.0-1.0 (finished chunks over all chunks of the speech-recognition step), `estimate_s` | shows progress, asks again later |
| `failed` | `failed` | `error`, `reason`, `can_transcribe` | shows `error`; `reason` is `private`, `members_only`, `age_restricted`, `unavailable`, `forbidden`, `no_audio_format` (no download format of the video could be read just now; Retry may help), `too_long`, `live` (video problems), `offline` (a server in offline mode has no recorded answer for this video) or absent (a transcription job failed); offers the transcribe action again only when `can_transcribe` |
| `null` | any | none | the problem is not the transcript (model busy, generic failure) |

`delayed` means YouTube slowed the server down (HTTP 429, bot check, 403 on the watch request, network error, an incomplete answer or an open cooldown) **and the
audio cannot stand in** (see below); it is never cached, so the same request works once `retry_after_s` has passed. `none` is remembered by the backend for 3 days
(`[transcripts] no_captions_ttl_s`) and then checked again; `can_transcribe` is false for live streams and videos
longer than `[captions] max_duration_s`, or when no configured speech engine serves the video's language. The summary of a video whose transcription is queued or running answers `pending` with
`transcript_status: "transcribing"` until the transcript exists, then works normally with `source: "asr"`.

**Captions limited.** YouTube limits the caption API (timedtext) separately from the audio download. While the backend's caption breaker is
open, or waiting for its single background probe, or a caption fetch has just been refused (429, 403), a request is treated like "no
captions" instead of `delayed` whenever a speech engine can take the video (not live, within `[captions] max_duration_s`, an engine serves
its language) and the audio endpoint is healthy: the policy below starts the transcription (`pending` + `transcribing`) or the answer is
`needs_transcript` with the "Captions are temporarily unavailable ..." `message`, `can_transcribe: true` and `estimate_s`. `delayed` is
what remains when no engine is available, the video cannot be transcribed, the audio endpoint is cooling too (a bot check) or the problem
is a network error. This answer is never remembered; the transcript made from the audio has `source: "asr"` and is kept: captions that
arrive later do not replace it and it is not fetched again. After a caption cooldown the backend sends exactly one background request to
find out whether captions work again; no request of a user is ever used for that (`docs/server.md`, YouTube limits).

**Automatic transcription.** When a `summary`, `insight` or `ask` request finds no captions (or the captions are limited, see above), the user's policy decides whether the
backend asks or just does it. `auto_transcribe` (`off`, `on_open`, `on_dwell`; default `on_open`) and `auto_transcribe_max_minutes`
(default 30) are per-user settings. With `on_open` or `on_dwell` and a video up to the maximum (a length the client did not send is looked up with one paced `metadata` request when that class is healthy), the request itself queues
the transcription (no user prompt) and answers `status: "pending"`, `transcript_status: "transcribing"`, `progress`, `estimate_s`
instead of `needs_transcript`; asking again returns the progress, then the real answer. The side panel's request (`summary?prompt=panel`)
is passive: it starts a transcription only for `on_dwell`; the Summary view, `insight`, `ask` and ad-hoc summaries are explicit and start
one for `on_open` as well as `on_dwell`. Everything else keeps `needs_transcript` (policy `off`, a longer video or one whose length could not be learned, a full
per-user queue, no engine for the language) and the app shows the question as before. Explicit requests run the job at interactive
priority (claimed first, interactive engine use); a side-panel job is background work and is promoted when the user then opens the video.

## Endpoints

### `GET /v1/health` (no auth)
`{"ok":true,"version":"0.3.202611261430+a1b2c3d","commit":"a1b2c3d"}`. `version` is the real backend version, `0.<series>.<commit time>+<short sha>` from the
checkout the server runs (the series is the minor of `utubot.version`, the commit time the HEAD commit date in UTC as `YYYYMMDDHHMM`); an install without git reports the package version and no commit.
It changes with every deploy, so the TV's disk cache keyed on it starts fresh after a deploy.
`optional_missing` lists the optional parts that are not installed (`research`, `watched`, `asr`), each as `{"part","used","effect"}`: `used` says whether the server's config uses that part and
`effect` the plain words of what does not work without it; a server with every part installed answers `[]`, and an answer without the field is an older server.

### `GET /v1/me`
`{"user":"owner","policy":{...},"admin":false,"backend_version":"0.3.202611261430+a1b2c3d","prime":false,"class":"normal","settings_version":3,"features":{"assess":true,"insight":true,"captions":true}}`
`settings_version` is the version of the [settings document](#per-user-settings), a cheap way to notice a change. `prime` and `class`
say whether the caller's work is prime (`normal` otherwise).

### `POST /v1/assess`
Batch triage for one row/emission (≤ 50 videos).

Request: `{"videos":[VideoMeta],"section":"home|subscriptions|search|channel|other","wait_ms":1200}`

Response: `{"results":[Verdict]}` — same order, one per input.

Rules:
- Cached verdicts return immediately. Uncached ones run the fast title-tier
  classifier; the backend waits at most `wait_ms` (cap 3000) then returns
  `pending` for unfinished items while work continues in the background.
- The app must never block a row longer than `wait_ms` + 500 ms network slack.
  On error/timeout it shows the videos unfiltered.
- Deep (transcript) analysis may refine a verdict later; the app re-reads the
  cache-backed verdict on the next load.
- The triage classifier judges clickbait from the title plus the channel/video
  context above (subscription, subscriber count, channel description and usual
  format from recent titles, views, likes, upload date): a comedic, satirical
  or hype-framed headline on a channel the viewer subscribes to is not
  clickbait by itself, and only a clear, out-of-the-ordinary mismatch is. The
  subscription used is the viewing user's own: the backend remembers the last
  `is_subscribed` each user reported for a video and includes it in that user's
  triage key, so one user's subscription cannot change another user's verdict.
  A client sends the flag only when it is true; when it is absent the backend
  keeps the user's last known value for the video. The backend can re-triage a
  user's recent clickbait verdicts on subscribed channels (`utubot assess-fixup`)
  so a wrong label from the title-only prompt disappears without the owner
  asking; the shared deep analysis is kept.

### `POST /v1/batch` (the feed snapshot)
The visible rows the TV is showing, with the tasks the TV wants preloaded for each: `summary`,
`answer` and `assess`. This is also the "feed snapshot" that drives preloading (R6).

Request: `{"videos":[BatchVideo],"wait_ms":1200}`

`BatchVideo`: `{video_id, tasks:[{task:"summary|answer|assess"}], title, channel, channel_id,
duration_s, is_live}` — the same card metadata a single insight or ask request carries.

Response: `{"tasks":[{video_id, tasks:[BatchTaskStatus]}]}` — one entry per input video, in input
order; `BatchTaskStatus`: `{task, status:"queued|running|ready|failed", priority, result, error,
updated_at}`.

Rules:
- Every task is queued at background priority (`priority` = the backend's background value, never
  the interactive one) so a feed snapshot never displaces a viewer's interactive work.
- The backend waits at most `wait_ms` (cap 3000) before returning the current status; the tasks
  keep running in the background afterwards. The TV shows a working indicator and polls `GET /v1/batch`
  to fill its panels and marks as results land.
- A video whose title poses no question is queued for `answer` and fails it immediately ("the title
  poses no question"); its `summary` and `assess` tasks still run.
- A re-submission of a snapshot that already has a task `queued` or `running` for this user does not
  re-queue it. At most `[batch] max_videos_per_request` (50) videos and `[batch] max_tasks_per_request`
  (150) tasks are accepted per request; more return 400.
- Results are stored per user, so `GET /v1/batch` reports each user's own progress.

### `GET /v1/batch`
The calling user's batch progress. Optional query field `video_id` (repeatable) restricts the report
to those videos; without it the report covers the user's recently submitted rows.

Response: `{"tasks":[{video_id, tasks:[BatchTaskStatus]}]}`, the same `BatchTaskStatus` as above,
grouped by video. A user with no rows returns `{"tasks":[]}`.

### `GET /v1/videos/{id}/insight?wait_ms=20000`
Optional query fields: `title`, `channel`, `duration_s` (used if the backend has
no metadata yet). Starts a job if none exists.

```json
{"video_id":"...","status":"ready|pending|failed|needs_transcript","error":null,
 "title_question":"...","answer":"2–3 sentences","answer_confidence":0.0-1.0,
 "summary":"markdown-ish plain text, ≤ 1200 chars",
 "key_points":["...","..."],
 "inflation":{"duration_s":754,"essential_s":120,"ratio":0.16},
 "source":"youtube_captions|asr",
 "transcript_status":"ok|delayed|none|transcribing|failed|null"}
```
Plus the extra fields of [Transcript status](#transcript-status) when `transcript_status` is not `ok`.

### Prompt sets (custom summary prompts)

Summaries are produced by user-chosen prompts. A prompt set is a JSON file
that can be hosted anywhere (gist, short URL, the backend itself) and
imported by URL. Format:

```json
{"tubeai_prompt_set": 1,
 "id": "my-prompts", "name": "My prompts", "version": "2026-11-12",
 "prompts": [
   {"id": "tldr", "label": "TL;DR", "default": true,
    "system": "You summarize YouTube videos for a TV viewer...",
    "template": "Title: {title}\nChannel: {channel}\nDuration: {duration}\n\nTranscript:\n{transcript}\n\nGive a 5-bullet TL;DR.",
    "max_tokens": 700, "model": null, "task": "summary"}
 ]}
```

Template variables: `{title} {channel} {duration} {description} {transcript}
{language} {question}` (`{question}` = the question the title poses as the
title triage detected it, empty when none). `model` is an optional alias
override (null = the backend's summary model). `task` is optional,
`"summary"` (default) or `"glance"`: which `[llm.*]` table runs the prompt
(`[llm.glance]` falls back to `[llm.summary]` with reasoning off). Files
without `task` stay valid. Prompt ids are unique within a set; the effective
key is `<set_id>/<prompt_id>`.

- `GET /v1/prompts` → `{"default":"builtin/tldr","panel_default":"builtin/glance","sets":[{"id","name","version","source_url","prompts":[{"id","key","label","default","panel_default"}]}]}`.
  `default` is the Summary view's prompt, `panel_default` the one for automatic side-panel summaries.
- `POST /v1/prompts/import` `{"url":"https://..."}` → the imported set (replaces a set with the same id; `source_url` remembered).
- `POST /v1/prompts/refresh` → re-fetches every set that has a `source_url`.
- `PUT /v1/prompts/sets/{set_id}` body = prompt-set JSON (direct upload/edit).
- `DELETE /v1/prompts/sets/{set_id}`
- `PUT /v1/prompts/default` `{"key":"set/prompt"}` → `{"default":"set/prompt"}`
- `PUT /v1/prompts/panel-default` `{"key":"set/prompt"}` → `{"panel_default":"set/prompt"}`; `404` for an unknown prompt.
  Unset, it follows the server's `[summary] panel_prompt` (default `builtin/glance`).

Prompt sets are per user. Built-in set `builtin` always exists: `glance`, `tldr`,
`answer-title`, `takeaways`, `worth-it`, `eli-new`.

`builtin/glance` is the panel summary: at most ~280 characters in at most 3 short lines,
plain text, in the user's language. When the title poses or implies a question or is a
curiosity gap, line 1 is `→ ` plus the direct answer from the transcript (or `→ ` plus a
few words saying the video does not answer it), then 1-2 lines with the gist. It runs on
`[llm.glance]` with a 160 token answer budget and reasoning off by default.

### `GET /v1/videos/{id}/summary?prompt=<set/prompt>&wait_ms=20000`
Also accepts the metadata query fields of `insight`. Omitted `prompt` = the
user's default. `prompt=panel` = the user's panel default (`panel_default`);
the response's `prompt` carries the resolved key. Cached per (video, prompt
key, prompt content hash), so editing a prompt invalidates only that prompt's
summaries.

With `[summary] auto_long = true` (or the user's policy field `auto_long`), a
`prompt=panel` request that ends `ready` also queues the user's `default`
prompt for the same video at background priority, so the Summary view is
usually already cached. Off by default; explicit `prompt=<key>` requests never
queue anything.

```json
{"video_id":"...","prompt":"my-prompts/tldr","status":"ready|pending|failed|needs_transcript",
 "text":"...","source":"youtube_captions|asr","error":null,
 "transcript_status":"ok|delayed|none|transcribing|failed|null"}
```
Plus the extra fields of [Transcript status](#transcript-status) when `transcript_status` is not `ok`.

`POST /v1/videos/{id}/summary` with `{"prompt_text":"...", "system":"..."}`
runs an ad-hoc prompt (not cached long-term) — for quick iteration.

### `POST /v1/videos/{id}/ask`
`{"question":"..."}` → `{"answer":"...","status":"ready|pending|failed|needs_transcript","transcript_status":"ok|delayed|none|transcribing|failed|null"}`,
plus the extra fields of [Transcript status](#transcript-status) when it is not `ok`.

### `POST /v1/videos/{id}/transcribe`
Queue a background transcription of the audio (the answer to "Transcribe in
background?"). Optional query fields `title`, `channel`, `duration_s` as for `insight`, and `force` (bool) to
build from the audio even when YouTube captions are already stored. The backend downloads the
audio (paced with every other YouTube request), runs its speech recognition and stores the text as the video's
transcript with source `asr`. Idempotent: asking again while the user's job is queued or running returns that job.
Without `force`, nothing is queued when a transcript already exists; with `force` a stored caption transcript is
replaced (an ASR transcript already there is still returned as `ready`).

```json
{"video_id":"...","job_id":"a1b2c3d4e5f6","status":"queued|running|ready",
 "transcript_status":"transcribing|ok","progress":0.0,"estimate_s":630}
```
The job is interactive (the user asked), whatever the automatic-transcription policy says. `estimate_s` is the audio download plus the
chosen speech engine's chunked recognition time.
`400` when the video cannot be transcribed (live, or longer than the configured maximum), `429` when the user
already has the maximum number of active transcriptions (`[captions] transcribe_max_active_per_user`, 5).

A transcript runs speech recognition with word times (the strongest answer), so the one run is reused by every feature that needs the audio: a
later "Prepare HQ captions" (`POST /v1/videos/{id}/captions`) finds that run in the cache and reuses it rather than recognising again, and the
captions job's `asr` stage reports `cached` and `reused_from_job` (this transcript job's id). The cache is keyed on the audio and the separation;
the result is stored under the language the audio was recognised in, so a language-detected transcript answers a later ask for that language, and
an automatic ask (no language) reuses whichever language is cached. The cache version bumps when this sharing changes.

### `POST /v1/videos/{id}/retry`
The Retry action. Forgets everything the backend remembers about a *failure* of this video, so the next request really tries again:
a failed or delayed transcript fetch, the "no captions" memory, and failed summary, insight, answer and analysis tasks. Stored successes
(transcript, summaries, captions, analyses) stay. Nothing is generated here: the client asks again right after (summary, insight, assess).
`{"ok":true,"cleared":{"fetch":2,"tasks":1,"analysis":0}}` (counts of memories dropped). Same auth and rate limits as other `/v1` routes.

Failure policy (what a client may rely on): successes are cached and versioned by their key (prompt content hash, language, model);
failures are short-lived. A busy language model (`error` = "the language model is busy, ...") is never remembered, any other model failure
for `[summary] failure_cooldown_s` (2 min), a video that cannot be read for `[transcripts] video_failure_ttl_s` (15 min). A client keeps
no failure longer than that either, and always offers Retry.

### `GET /v1/videos/{id}/transcript`
Where the transcript stands. Cheap: never contacts YouTube.

```json
{"video_id":"...","transcript_status":"ok|delayed|none|transcribing|failed|unknown",
 "source":"youtube_captions|asr","lang":"en","engine":"mac","model":"whisper-large-v3-turbo",
 "progress":0.4,"estimate_s":630,"job_id":"...",
 "can_transcribe":true,"message":"...","error":null}
```
Only the fields that apply are present (`source`/`lang` with `ok`, plus `engine`/`model` when the source is `asr`, `progress`/`estimate_s`/`job_id` with `transcribing`,
`can_transcribe`/`message`/`estimate_s` with `none`, `error`/`reason`/`can_transcribe` with `failed`,
`error`/`retry_after_s` with `delayed`). `job_id` appears only for the caller's own job, never another user's.
`unknown` (only here) means the backend has not looked yet.

### `GET /v1/jobs?limit=50`
The caller's background jobs of every kind, newest first (the raw list behind the later shelf; `GET /v1/shelf` below groups the ones still waiting or processing with the cuts). `limit` 1-200.

```json
{"jobs":[{"id":"a1b2c3d4e5f6","kind":"transcript|captions","video_id":"...","title":"...or null",
          "state":"waiting|processing|ready|failed","progress":0.0-1.0,"error":null,
          "created_at":1700000000.0,"finished_at":null,"retry_after_s":null,
          "stage":"asr_chunk","delivered":false,"delivered_at":null,
          "detail_url":"/#/jobs/a1b2c3d4e5f6","api_url":"/v1/jobs/a1b2c3d4e5f6"}]}
```
`stage` is the stage of the job's newest log event (what it is doing, or did last), `delivered`/`delivered_at` say whether a client has fetched
the result (below), `detail_url` is the web UI page of the job (relative to the server, needs a web sign-in) and `api_url` the JSON report.
`waiting` = queued (including while YouTube has the server in a cooldown; then `retry_after_s` says roughly how long),
`processing` = running, `cancelled` = the user cancelled it while it waited. `error` is a short generic message for `failed`.
A waiting job can be cancelled and a failed or cancelled one retried: `POST /v1/jobs/{id}/cancel`, `POST /v1/jobs/{id}/retry`
(`{"ok":true}`; `404` for another user's or an unknown job, `409` when the state does not allow it, `429` when a retry would exceed
`[captions] transcribe_max_active_per_user`).

### `GET /v1/jobs/{id}`
The detail report of one job: what was requested, what was done, what happened. Allowed for the job's owner and for admins; `404` for
anybody else and for an unknown id.

```json
{"id":"a1b2c3d4e5f6","kind":"transcript|captions","user":"owner","state":"waiting|processing|ready|failed|cancelled",
 "progress":1.0,"error":null,"priority":"interactive|background","class":"normal|prime","attempts":0,
 "created_at":1700000000.0,"updated_at":1700000050.0,"finished_at":1700000050.0,"retry_after_s":null,
 "detail_url":"/#/jobs/a1b2c3d4e5f6","api_url":"/v1/jobs/a1b2c3d4e5f6",
 "can_cancel":false,"can_retry":false,
 "inputs":{"video_id":"...","title":"...","channel":"...","duration_s":1740,"language":"tr","lang":"auto","translate_to":null,
           "requested":{"user":"owner","client":"Living room TV","endpoint":"POST /v1/videos/{video_id}/captions",
                        "trigger":{"kind":"explicit"},"priority":"background","class":"normal","at":1700000000.0}},
 "outputs":{"transcript":{"source":"asr","lang":"en","engine":"mac","model":"whisper-large-v3-turbo","chars":4830,"lines":6,
                          "segments":6,"stored_at":1700000050.0,"from_this_job":true,"first_lines":["[00:00] ..."],
                          "text_url":"/v1/jobs/a1b2c3d4e5f6/transcript.txt"},
            "captions":[{"lang":"tr","label":"Turkish (u·tubot)","speakers":1,"cues":612,"bytes":58120,"created_at":1700000050.0,
                         "from_this_job":true,"preview":[{"start":1.2,"text":"..."}],
                         "vtt_url":"/v1/videos/{video_id}/captions/tr.vtt","text_url":"/v1/jobs/a1b2c3d4e5f6/transcript.txt?lang=tr"}]},
 "delivery":{"delivered":true,"count":6,"last_ts":1700000900.0,
             "clients":[{"client":"Living room TV","user":"owner","count":6,"last_ts":1700000900.0,"via":["captions_status","vtt"]}]},
 "events":[{"id":1,"ts":1700000000.0,"stage":"queued","status":"ok","detail":{"user":"owner","client":"Living room TV",
            "trigger":{"kind":"explicit"},"priority":"background"}}]}
```
`outputs.transcript` is for `transcript` jobs and `outputs.captions` for `captions` jobs; both show what is stored for the video now
(`from_this_job` is false when another job made it, null for rows from before the log), with the first 10 lines or cues. `can_cancel` and
`can_retry` are true only for the job's owner. `trigger` is `{"kind":"explicit"}`, `{"via":"regen"}` (queued again by `utubot captions-regen`) or `{"kind":"auto","mode":"on_open|on_dwell",
"passive":false,"max_minutes":30}`; `client` is the name a TV was linked under, `Web UI` or `API token`.

`events` is the log in order of writing. `status` is `running`, `ok`, `warn`, `skipped`, `failed`, `info`, `cancelled` or `interrupted`;
a `running` event is followed by the `ok`/`failed`/`skipped` event of the same stage, which carries `seconds`. Stages: `queued`, `promoted`,
`started` (also `class`), `in_line` (a normal caption or transcript job waiting for prime work: `reason:"priority"`, `progress`,
`message`), `gate_wait`, `caption_recheck` (`found` carries `words` and `caption_kind` = `manual|auto`), `audio_download` (`format_id`, `track` = `original|dubbed|descriptive|unmarked`, `original`,
`language`, `bytes`, `duration_s`, `source` = `downloaded|from_archive`), `media_archive` (`bytes`, `sha256` prefix; skipped when the audio
came from the archive), `ffmpeg`, `separation` (skipped when off, the tool failed, or the ASR answer was cached), `chunking`, `asr` (`cached`
the speech recognition was reused from the cache instead of re-run, `reused_from_job` the transcript or cut job whose run it reused,
`saved_s` an estimate of the recognition seconds the reuse avoided), `asr_chunk`
(also `word_timing`, `words`, `word_mode`), `asr_wait` (`engine`, `waited_s`, `attempts`, `outcome` = `ready|gave_up`), `asr_fallback` (`reason` also `no_word_times`, `engine_unavailable`), `asr_recheck` (`start_s`, `end_s`, `reason` = comma-joined `language_mismatch|hallucination|sparse`, `action` = `forced_language|smaller_window|next_engine|dropped`, `detected`, `expected`, `outcome` = `replaced|kept|failed`, `flagged_share_before`, `flagged_share_after`; `dropped`: `dropped_segments`, `dropped_s`; `skipped` = `budget|requests`, `detected_after`; `asr` also has `rechecked_chunks`, `unresolved_chunks`, `skipped_chunks`, `recheck_requests`, `hallucination_drops`, `dropped_s`, `cache` = `not_stored_unresolved`), `stitching`,
`word_timing` (`word_timing` = `real|mixed|interpolated`, `words`, `real`, `interpolated`, `real_share`, `zero_length`, `stretched`, `squeezed`,
`nonmonotonic`, `unfixed`, `words_per_s`, `speech_s`, `silences`; `warn` with `message` when the times are estimates, `skipped` with `reason` = `no_words`),
`ref_check` (captions jobs: `reference_words`, `anchors`, `anchor_share`, `median_s`, `p10_s`, `p90_s`, `within_s`, `source` = `words|rows`, `regions` = list of `[start_s, end_s, median_s]`; `warn` when `regions` is not empty; `skipped` with `reason` = `no_reference|too_few_anchors|other_script`; changes no times), `diarization` (`reason` and `message` when skipped; only when diarization is configured), `cues`, `align` (`mode` = `silence|words|captions_timing|merge`; `words`:
`speech_cues`, `fill_cues`, `fill_from_words`, `merged_short`, `caption_cues`, `moved`, `words`; boundaries snap to silences; `captions_timing` is skipped with `reason` = `no_words|word_times_estimated`: the caption cues are kept as they are),
`sync_score` (`cues`, `speech_overlap`, `starts_in_silence`, `char_timed_cues`, `silence_share`; skipped with `reason` = `no_cues|no_audio_check|no_silences`),
`proofread` (`corrected`, `warned`, `chars_in`/`chars_out`, `cached`, `split_exact`, `split_at_pause`, `split_by_chars`, `overlong`; skipped with `reason` = `off|no_llm|translated` when a translation follows and only the translated text is proofread), `proofread_batch` (a batch that
kept its original text — length mismatch, empty text, growth or shrink beyond `proofread_max_ratio`), `text`, `translate` (`source`, `to`, `cues`, `batches`, `retried`, `split`, `untranslated`; `warn` when `untranslated` > 0, `split_exact`, `split_at_pause`, `split_by_chars`, `overlong`), `stored`, `retry`, `finished`, `failed` (`error_class`,
`message`, `stage`, `technical`) and `delivered` (`via` = `captions_status|vtt|transcript_status|summary|summary_panel|insight|answer|transcript_txt`,
`client`, `user`, `count`, `first_ts`). Details never carry a URL, token or secret. A job from before the log has one synthetic event,
`finished` (or `queued` while it waits) with `detail.synthetic: true` and the message "finished (no detailed log, created before event
logging)".

**Delivery.** Fetching a result adds (or counts up) a `delivered` event on the job that made it: `GET /v1/videos/{id}/captions` with tracks,
`GET .../captions/{lang}.vtt`, `GET /v1/videos/{id}/transcript` (source `asr`), a ready summary, insight or answer built from a transcript
that audio produced, and `GET /v1/jobs/{id}/transcript.txt`. The same client and kind within `[captions] delivery_coalesce_s` (300) only
raises `count`. This is how to see whether a TV actually downloaded a track.

### `GET /v1/jobs/{id}/transcript.txt`
`text/plain`, served as an attachment: the stored transcript of a `transcript` job, or the cue text of a `captions` job's track (query
`lang` picks the track; default the first). Same access as the report; `404` when nothing is stored.

### `POST /v1/videos/{id}/captions`
Queue high-quality captions. Body: `{"lang":"auto","translate_to":null,"force":false}`. An unset `translate_to`
follows the user's `captions_translate_to` setting, which unset follows `[captions] translate_to` (default `"en"`):
captions come out in English whatever the source language; `"off"` keeps the source language instead.
`force: true` skips the YouTube caption recheck and builds the track from the audio even when captions exist (the
caption-recheck event says `skipped` / `forced`).
→ `{"status":"queued|running|ready|failed","job_id":"...","eta_s":null}`

### `POST /v1/videos/{id}/captions/client`
Caption tracks the client already holds, so the server need not fetch them from YouTube (its yt-dlp requests are rate limited).
Body: `{"tracks":[{"lang":"en","kind":"auto|manual","name":"English","format":"json3|srv3|vtt","body":"<raw timed text>","original":true}]}`
(`name` and `original` optional; `original` marks the video's own spoken language). Optional `title`, `channel`, `duration_s`,
`is_live` query parameters like the other video routes. Limits (`[transcripts] client_max_tracks`, `client_max_track_bytes`, default 10
and 2 MiB): too many tracks or a bad language code is `400`, a track over the size `413`, a format or kind outside the lists `400`, and a
body that holds no readable timed text in any track `400`. One track is picked the way the server's own fetch picks (an authored track in
the video's language, its automatic original, any authored, any automatic) and stored exactly like a fetch (`source = youtube_captions`,
words kept for json3) but marked `origin = client`. A fresh stored copy that is manual is never replaced by an automatic upload, a
stored speech-recognition transcript is never replaced, and an upload that brings nothing better than a fresh stored copy of the same
kind is dropped; real captions clear the video's "no captions" and failure memories and end the wait of a fetch, cut or summary that
was waiting for the transcript. Every later request finds the copy in the 30-day cache, so no yt-dlp call follows.
→ `{"stored":true|false,"reason":"stored|kept_manual|kept_asr|kept_existing","lang":"en","kind":"auto|manual","tracks":1}`

No track: the player lists no caption track for the video. Send `{"tracks":[],"none":true}`. The server marks the video `no_captions`
at once (the same memory a fetch that found nothing leaves, expiring after `[transcripts] no_captions_ttl_s`, 3 days) and ends the wait
of everyone waiting for this video's upload, so it goes on to speech to text without asking YouTube. A stored copy is kept
(`kept_existing`); an empty list without `none` is still `400`, and `none` next to tracks is an ordinary upload (the tracks win).
→ `{"stored":false,"reason":"no_captions|kept_existing","lang":null,"kind":null,"tracks":0}`
The word is the household's own client speaking, as an upload is; it is not proof. It expires like a fetch's answer and a later real
upload clears it. When the player was wrong (the video does have captions) the server's own caption fetch is held off for at most
`no_captions_ttl_s`, and a speech to text transcript is made in the meantime.

### `GET /v1/videos/{id}/captions`
```json
{"status":"none|queued|running|ready|failed","progress":0.0-1.0,
 "tracks":[{"lang":"en","label":"English (u·tubot, 2 speakers)",
            "url":"/v1/videos/{id}/captions/en.vtt","speakers":2,"timing_version":1}]}
```
`timing_version` (additive, may be `null`) is the version of the timing scheme that made the track (`null`: made before it existed, or
with `[captions] timing_mode = "legacy"`); clients ignore it.

### `GET /v1/videos/{id}/captions/{lang}.vtt`
`text/vtt`. Speaker turns are prefixed `[S1] `, `[S2] ` when diarized.
Auth via header, or `?token=` for players that cannot set headers.

### `GET /v1/inbox?limit=50`
`{"items":[InboxItem],"unread":N}` (see [Inbox](#inbox-addendum-2026-11-26)); default `limit` 50,
range 1..200, `400` outside the range. The flat view stays unchanged for older clients; new clients
read the grouped view below.

### `GET /v1/inbox/videos?limit=50`
`{"videos":[InboxVideo],"also_looked_at":[InboxVideo],"unread":N}` (see
[Inbox grouped by video](#inbox-grouped-by-video-addendum-2026-12-30-utb-3550)); default `limit` 50,
range 1..200, `400` outside the range.

### `POST /v1/inbox/read`
Request `{"ids":[int]}` (≤ 200). `{"ok":true}`.

### `POST /v1/inbox/read-all`
`{"ok":true}`.

### `POST /v1/inbox/dismiss`
Request `{"ids":[int]}`. `{"ok":true}`.

### `POST /v1/feedback`
`{"video_id":"...","kind":"clickbait|...","correct":false,"note":null}` → `{"ok":true}`.
Stored for later threshold tuning.

### `POST /v1/ledger`
`{"operation":"GET /videos/{id}/insight","message":"HTTP 502: ...","video_id":null,"component":"client","category":null,"detail":null}` →
`{"ok":true}`. A client (TV, extension) reports a failure of its own call to the backend's error ledger. `component` outside the known
set (`client`, `job`, `youtube`, `llm`, `transcript`, `cut`, `download`, `sync`, `assess`, `research`, `speech`, `content`) becomes
`client`; `category` is an optional hint from `youtube-refused|rate-limited|timeout|network|model-error|transcript|config|sync|bug|unknown`
(anything else is a 400), else the backend maps it from `message`, and an unmapped one is flagged for triage on the admin page
(`GET /v1/admin/ledger`, admin only). `operation` is at most 128 characters and `message` at most 2000; a longer report is the same 400
as an unknown category (records written inside the backend truncate an oversized operation instead). Clients report only their own
transport and 5xx failures, at most one per distinct message a minute and ten a minute overall.

## App behaviour summary

- Assess: one `POST /v1/assess` per row emission from `HiddenVideoResolver`.
  `action=hide` removes the card (unless the app's "mark only" switch is on),
  `action=mark` adds `mark_label` as a coloured card mark.
- Summary panel mode: a toggle (quick toggle + settings + context menu
  item). While on, a card that keeps the focus for the panel delay (Settings,
  default 1.8 s) gets a passive preview in the right strip of the screen
  (~35% width, below the top bar, never focused, browse stays usable) with
  the card's title and the short summary. The panel requests `prompt=panel`
  and, if the backend answers 400 or 404, the first prompt of `GET /v1/prompts`; its header label is the label of
  `panel_default`. The Summary view (Info key or the context menu item "u·tubot summary") is a focused view with the
  prompt list and the long summary of the user's `default` prompt, which the user changes by moving through
  the list. The first Back hides the panel and keeps the focus on the card; the toggle turns the mode off.
- Context menu: "AI answer" (shows `answer_short` in the item label when
  known), "Summary panel on/off", "Prepare HQ captions".
- Summary panel and Summary view: handle `transcript_status`. `delayed`: show the `error` text and a "Retrying in N s" countdown, and retry after
  `retry_after_s` (1 s at least, 10 min at most) while the card or view is shown. `none` (`status: "needs_transcript"`): show
  `message` and, when `can_transcribe`, a "Transcribe in background?" action that calls `POST /v1/videos/{id}/transcribe`;
  afterwards the view follows `GET /v1/videos/{id}/transcript` (every 4 s; the passive panel every 20 s, no faster than it
  polled a `pending` summary, one long poll) until the transcript is `ok`, then asks for the summary again.
  `transcribing`: "Transcribing… N% (~M min)" (the `estimate_s` when given) and the same follow-up, with nothing to press when the
  server started the job itself. `failed`: show `error`; offer the action again only with
  `can_transcribe`, and no Retry when `reason` is present. None of these answers is kept by the app. Retry (the user's action, not the
  countdown of a `delayed` answer) first calls `POST /v1/videos/{id}/retry`, whatever it answers, then asks again. The app keeps only ready
  verdicts and summaries on disk, per backend address, token and backend version (`version` of `GET /v1/health`) for 3 days, and drops them with
  a prompt import, refresh or default change; a summary request that was in flight then is shown but not stored again. The AI answer shows
  the same states for an insight, counts a delay down and follows a running transcription like the view does (the transcription the user
  starts is started from the Summary view of the video). `message` is shown as the server wrote it in the panel, the view and the answer;
  the app's own wording is only the fallback. Every `insight`, `summary` and `transcribe` call carries `title`, `channel` and `duration_s`.
- Settings → AI features → Prompts: list sets, "Import from URL", "Refresh all",
  choose default.
- Player: when `captions_ready`, offer the u·tubot track(s) in the subtitle
  picker ("u·tubot: <label>"); optionally auto-select. The app asks `GET /v1/videos/{id}/captions` when a video starts and, while the
  answer is `queued` or `running`, every 10 s while the video plays; ready captions are added to the playing video, selected and
  announced. It downloads each ready track once (`GET .../captions/{lang}.vtt`, `Authorization` header) into its own storage and keeps
  it for good: the backend is not asked again for a video whose captions are stored, and a track never changes once stored.
- Settings: Import setup (first item), enable switches, mark-only switch, pairing, test button.
  Backend URL and token are under Advanced. Private builds can bake defaults
  (`-PutubotUrl=… -PutubotToken=…`); public builds ship with none.
- Browse sections (Home, Subscriptions, the feeds and grids, u-tubot#65) are cached on the TV, never on this backend: a focus
  shows the last loaded cards at once from memory or the disk cache, then refreshes in the background only after the named
  "Browse refresh" minutes (5, 10, 20, 30 or 60; 10 by default); "Refresh section" reloads immediately. An account or locale
  change clears the cache. No request of this contract is added: the cache is local to the app.

## Clients

Two clients speak this contract: the TV app (`stutubot` flavor) and the browser extension (`extension/`, Firefox first, planned in
`ai/BROWSER_EXTENSION_PLAN.md`; until it is built, that plan's parity matrix is its side of a feature). A feature of this
contract is built for both. Exceptions, each with its reason:

- The QR sheet of "Describe on phone…": TV only. The extension has a keyboard, takes the description itself
  (`POST /v1/videos/{id}/cuts {"prompt"}`) and opens the cut sheet (`/cuts/{request_id}`) in a tab.
- The TV's "Describe by voice…": TV only. It records the TV's microphone and uploads the recording (`POST /v1/speech`, a
  `recording.wav`, with the TV's UI language as the optional `language` hint); the extension has a keyboard and takes the
  description itself, as the QR sheet does. The endpoint is client-agnostic; only the recording UI is TV-only.
- The sponsor-segment merge of a cut jump and turning SponsorBlock fully off while a cut is applied: TV only. The browser has
  no built-in sponsor skip, so neither the merge of the cut's jump past the sponsor segments nor the suppression of the sponsor
  skip over the cut's ranges applies; it comes back when the cut is off or the video has no active cut.
- The cut model choice (`models`, `model` on `POST /v1/videos/{id}/cuts` and `PUT /v1/cut-requests/{id}`): TV and phone sheet now. The extension
  has the background plumbing (`cuts.request` takes `model`, the list is parsed) but no cut request UI yet, so its Model select is a
  follow-up row in the plan's parity matrix (`cut-model`) that lands with the "Cut" tab in checkpoint 18.
- Watch along (`/v1/me/watch`, `/v1/me/personas`): the phone page only in version 1. The persona watches what the TV plays (a video, a film or episode, another
  titled player) through the screen state the TV already sends and speaks on the phone, so the TV app needs no change and no release; the extension reaches it by opening the phone page
  in a tab, and its row `watch-along` in the plan's parity matrix is the extension side. A persona that speaks on the TV and in the
  extension's tab is a later step.
- Screen at speech start (F1a: `onset_ago_ms`, the history resolver, `changed_ago_ms`/`sampled_ago_ms`/`speed`/`away`, the About line): phone and TV app. The extension has no TV screen to describe and no phone microphone: not applicable (row `screen-at-speech-start` in the plan's parity matrix).
- Which TV the phone follows (`GET /v1/me/screen/tvs`, the TV button of the phone page): the phone page only. The extension has no TV screen to
  choose and the TV app is the screen itself: not applicable (row `tv-selector` in the plan's parity matrix).
- The "Speed of analysis" setting (`analysis.analysis_speed`): the web Settings page. It is one per-user choice about
  how the server works (transcription, captions, picture analysis), stored in the user policy and read there; the TV app,
  the phone and the extension have no control of their own and simply get the effect of the analysis they trigger
  (row `analysis-speed` in the plan's parity matrix).
- The browse cache: TV only. YouTube's site owns its own loading.
  A refreshed row takes the id of its cached row by title and position, then by title and first video, and by title alone only
  when the title is not empty; a cached row is taken by one new row only, so rows sharing a title keep their own cards.
- The 3-day disk cache of ready verdicts and summaries: TV only. It is scoped to the backend version; the extension
  keeps its caches in `storage.session`, which ends with the browser session, and does not keep failures either.
- Caption upload (`POST /v1/videos/{id}/captions/client`): TV and Firefox extension. The TV player is handed YouTube's caption
  tracks with the stream and sends the original-language and user-language tracks once per video per session. On the first
  Summarize of a video, the Firefox extension reads the watch page's own caption track (original language first, manual before
  auto) through the page's own session within a few seconds and uploads it before the summary is asked; only the caption text
  and its language leave the browser, no cookie or account data. A page with no usable track, or a read that fails or runs out
  its few seconds, sends nothing and today's path stays. The `none` form for a video with no track stays TV only; Chromium reads
  nothing until its page-world bridge lands. Its row `client-captions` is in the plan's parity matrix.
- The film subtitle sync (`POST`/`GET /v1/films/subtitles/{id}/sync`): TV only. The extension has no film player and no film subtitle
  picker; its row `film-subtitle-sync` is in the plan's parity matrix.
- The feed snapshot (`POST /v1/batch`, `GET /v1/batch`): the visible rows' video ids with the summary/answer/assess tasks to preload,
   queued at background priority so they never displace a viewer's interactive work, and filled into panels and marks as the results
   land (`GET /v1/batch`). It is also the feed snapshot that drives preloading (R6). TV first; the extension sends the visible cards of
   a page as one snapshot, and its row `feed-snapshot` is in the plan's parity matrix.
- Content extraction cache (one speech-recognition run serves every feature: "Prepare HQ captions", cuts and watched cuts reuse a
  transcript's run instead of recognising again; the `asr` stage of a job reports `cached`/`reused_from_job`/`saved_s`): TV + backend
  only. The extension does no extraction and has no jobs UI, so it shows no job-stage details; these fields are backend metadata the web
  UI job detail page renders. Its row is in the plan's parity matrix.
- Voice control (consent, history, the live socket, the Talk page): TV app, phone page and phone app first; the extension's intended
  role (the playing tab as a screen, a Talk button in the panel) waits for the background-socket check of the plan's checkpoint 12,
  and until then its row `voice-control` in the parity matrix is the exception. The live server is the plan's `realtime/`.
- What the TV shows (`POST /v1/device/screen`, `GET /v1/me/screen`, the frame and the asks): TV and phone only. The extension has no
  TV player to report and nothing on its page is a screen the owner asks about; its row `screen-state` is in the plan's parity matrix.
- The screen state's `next` (what comes next): the TV app reports it for YouTube (its own checkpoint); the server derives it for a
  series episode the TV has not reported one for. The browser extension does not report a screen state, so it has no `next` (its
  row `screen-state` in the plan's parity matrix).
- The phone app (`phone/`, the second screen; epic #189, part C): a client of the pairing and screen routes below, not of
  the TV's features. It pairs with a 6-digit code (`POST /v1/pair`) or from the QR of the web admin's "Link a TV" (`GET /enroll/<token>`,
  the device token in the reply), shows "Now on TV" (`GET /v1/me/screen?wait_ms=25000`, `GET /v1/me/screen/frame`) and asks
  (`POST /v1/me/screen/ask`, `GET /v1/me/screen/asks`); an ask's frame is its `frame_url`, the picture stored with that ask
  (`GET /v1/me/screen/asks/{id}/frame`), not the live `GET /v1/me/screen/frame`. The extension has no second-screen
  view yet; its side is the parity matrix row `phone-screen` in `ai/BROWSER_EXTENSION_PLAN.md`.
  The phone's "Now on TV" strip (page only, no wire change): a player with a YouTube `video_id` shows its poster, a film with a frame shows the frame, other screens show a card with their name, nothing playing shows one line.
- `GET /app/update.json`: TV only. Firefox updates extensions itself.
- `GET /ext/updates.json`: extension only; the TV uses `/app/update.json`. Firefox only updates a self-distributed
  add-on from an update manifest we host: see "Extension updates" below.
- Phone updates: see "Phone updates" below (the phone is not the TV; `GET /app/phone.json` is its feed).
- Update interval and development mode (offering the install at once when idle): TV only, the extension is updated by Firefox.
- "What's new" after an app update: TV only (the extension's own version history is the add-on's). The two lists of `GET /v1/changelog`
  (app versions, backend deploys) are in the extension options page too; until the options page exists, that is row `whats-new` of the
  plan's parity matrix.
- The version a client runs, as the server learns it: the extension sends `X-Utubot-Extension-Version` on every call and the server keeps
  the last report per paired browser (`GET /v1/admin/browsers`); the TV app already reports its app version through settings sync
  (`app_version`) and the phone app has no version to report, so neither sends the header (row `extension-version` of the parity matrix).

The extension sends the bearer token from its background context only, to the backend's own origin, with no cookies
(`credentials: "omit"`) and never as `?token=`. It needs no CORS headers from the backend.

## Addendum (backend implementation, 2026-11-12)

- Public endpoints (no token): `GET /setup.json`, `GET /v1/health`, `POST /v1/pair`,
  `GET /app/update.json`, `GET /app/info.json`, `GET /app/<file>.apk`, `GET /app/latest/<abi>.apk`, `GET /enroll/<token>`,
  `GET /v1/bootstrap`, `POST /v1/bootstrap`, and for the web UI `GET /`, `GET /ui/*`
   (static files, no data), `POST /v1/auth/login`, `POST /v1/auth/logout`, `GET /web-login/<token>`. Everything else needs a bearer token or a session cookie. Rate limits return `429
   {"error":"rate limited"}` with `Retry-After`. Bodies over 256 KiB return 413.
- A user's own daily cost budget (`[usage] user_budget_usd`, `0` = unlimited) is checked before each of their calls on their own upstream; a call past it is refused with
  `429 {"error": ...}` and a `Retry-After` (seconds to the next UTC day). Own-upstream calls cost their tokens at `[usage] own_upstream_price_usd_per_million`
  (default `0`: unpriced, so the budget is never reached and an unpriced user is never blocked); calls on the server default are the owner's spend, are never
  counted against the budget and are never refused by it. `[usage] user_requests_per_min` (`0` = follow the global limit) caps their
  requests the same way, on any upstream. A user's own upstream (see `/v1/me/provider`) is where their calls run; without one they use the server default.
  Each user in `users.toml` may override just their own limits with `user_budget_usd` / `user_requests_per_min` (leave `null` for the server value),
  so an owner keeps the global key and issues a user a lower cap. Background jobs claimed by the worker run with their owner bound, so the model
  calls they make are charged to that user's daily budget; transcript and captions jobs run as their owner but their proofreading and translation use the server's models, because the track is shared. The user's own provider key is
  encrypted at rest in the secret store (`[security] secrets_key_env`, default `UTUBOT_SECRETS_KEY`, AES-256-GCM); without a master key it stays
  as-is in the sqlite file (`0600`), and old clear values stay readable. A non-admin's `PUT /v1/me/provider` base url must not point at a private, loopback or otherwise internal
  address (SSRF); admins may point at a LAN upstream. Shared captions use the server's model, not your upstream: a caption track is shared by
  everyone who watches the video, so its proofreading and translation are paid and done by the server.
- Video ids must match `^[A-Za-z0-9_-]{11}$`, else `400`.
- `POST /v1/pair` `{"code":"123456","device":"Living room TV"}` -> `{"token":"utb_...","user":"owner"}`.
  Codes are single use, valid 15 minutes, created by `utubot user pair NAME` or the admin UI.
  Wrong codes: `403`; lockout after repeated failures: `429`. Each device gets its own token.
- `GET /v1/me` `features` also lists `"transcribe": true` (the endpoints above exist).
- `GET /v1/me` also returns `"admin": bool`. `PUT /v1/me/policy` patches the caller's policy.
- Admin only (user with `admin = true`, else `403 {"error":"forbidden"}`):
  `POST /v1/admin/pair {"user"}` -> `{"code","expires_in_s"}`, `GET /v1/admin/users`,
  `GET /v1/admin/browsers` (the paired browsers and the extension version each last reported),
  `DELETE /v1/admin/devices/{id}`, `PUT /v1/admin/users/{name}/policy`.
  `GET /v1/admin/users/{name}/secrets` -> `{"available","secrets":[{"key","set","last4","updated_at","title","description"}],"devices"}`
  for the five film keys (`films_rd_token`, `films_addon_url`, `films_rd_proxy_url`, `films_rd_proxy_user`,
  `films_rd_proxy_password`), never a value; a device-originated caller gets `403`, an unknown user `404`.
  `POST /v1/admin/tv-accounts` `{"source","name","keys":[...],"device":"TV","route":"tunnel"|"direct","revoke_device_id"?}`
  makes `name`, copies only the chosen film keys from `source` (decrypted and encrypted again for `name`, each
  through `name`'s settings version), gives one enrollment link and returns `{"user","source","shared","device",
  "route","link","expires_in_s","revoked"}`; no value is returned, logged or audited. Nothing else of `source`
  (settings, history, Stremio, YouTube, the provider key) moves. A missing key, unknown source, existing target,
  unknown or foreign `revoke_device_id` and a missing master key are refused before any change (`404`/`409`/`400`/
  `503` with `secrets_not_set_up` or `secrets_unreadable`); `revoke_device_id` must belong to `source` and is revoked
  after the link is made, with its device-level keys and deliveries removed. The same flow is
  `utubot user add-tv SOURCE NAME [--key KEY ...] [--device NAME] [--route tunnel|direct] [--revoke DEVICE_ID]`
  (no key flags share every film key the source holds; no value is printed) and the admin page card
  "Add a TV for someone else".
- One-time web sign-in link (issue 203): the TV's "u·tubot web admin" entry asks for a link that
  opens the web UI on the same device, signed in, instead of a QR. `POST /v1/web-login` (a bearer
  token, i.e. any authenticated user — a paired TV has its device token) -> `{"token":"wtl_...","expires_in_s":60}`.
  The client opens `GET /web-login/<token>` (public, no auth) in a browser: the backend spends the
  link once, makes a cookie session for that user (the session's `agent` records the device that
  asked for the link, so the sign-in is attributable), and `302`s to `/#/home`. The link is single
  use and lives `security.web_login_ttl_s` (60 s by default); an already-used, expired or unknown
  link answers `400 {"error":"This sign-in link is invalid or expired"}`. The request is rate
  limited per address (`security.web_login_attempts_per_ip_per_min`). The QR of "Describe on phone…"
  stays the fallback only when no browser is installed on the device.
- One-step onboarding (issue 10). A server with no users offers to create the first admin:
  `GET /v1/bootstrap` (public) -> `{"onboarding": true|false, "name": "<setup name>"}`.
  `POST /v1/bootstrap` `{"name":"owner","password":"..."}` (public) creates that admin, signs them in
  and answers exactly like `POST /v1/auth/login` (cookie + `csrf`). Once any user exists it answers
  `409 {"error":"this server already has users; sign in instead"}`; a weak password or bad name is
  `400`; it is same-origin checked and rate limited per address
  (`security.bootstrap_attempts_per_ip_per_min`). The web UI's sign-in page shows the form while
  `onboarding` is true.
- One-step device enrollment. `POST /v1/me/devices/enroll` `{"device":"Living room TV"}` (bearer or
  session, `device` optional, default `TV`) -> `{"device","link","expires_in_s"}`, where `link` is
  `<server.public_base_url>/enroll/<token>` and the token starts `etrk_`. Opening that link fetches a
  setup file **with a device token**: `GET /enroll/<token>` (public) -> the `/setup.json` object plus
  `"token":"utb_..."`, with `Cache-Control: no-store` and `Referrer-Policy: no-referrer`. The link is
  single use and lives `security.enrollment_ttl_s` (900 s). An unknown, used or expired link is
  `403`; when the account already has `security.max_devices_per_user` devices it is `409` and the
  link is **not** spent (retry after revoking one). A client that imports this setup applies the
  backend, update address, defaults and the token and skips pairing; an older client ignores `token`
  and pairs as usual. An enrollment made by `POST /v1/admin/tv-accounts` also carries the route:
  `direct` sets the new device's `films_rd_proxy_url` = `direct` marker at redemption (via `admin`,
  by the admin who made the link), `tunnel` leaves the user-level tunnel to apply. `GET /v1/qr?data=<url>`
  (authenticated) returns a PNG QR of `data` (at most `security.qr_max_chars`), which the web UI shows
  for the enrollment link.
- `GET /v1/me` policy also carries `auto_long` (`null` = follow the config).
- Extra read endpoints: `GET /v1/prompts/sets/{set_id}` (raw set JSON), `GET /v1/captions/jobs`.
- A prompt's `model` is an alias or `provider:model` naming a configured provider.
- Prompt-set format key stays `tubeai_prompt_set` for compatibility.
- `GET /app/update.json` serves the file published by `utubot app publish` (Electric Eel format).
  Per-architecture keys `downloadUrlList_<abi>` (`arm64-v8a`, `armeabi-v7a`, `x86`, `x86_64`, `universal`)
  win over `downloadUrlList` for the device's primary ABI. `GET /app/latest/<abi>.apk` answers
  `302` to the versioned APK of the latest release. `GET /app/info.json` returns the latest version,
  per-ABI file names, sizes, sha256 and the configured Downloader codes, for the landing page.

## Extension updates

Firefox updates a self-distributed add-on only from an update manifest on an https address we host, so the backend serves two
public routes next to the `/app` routes (no token, no cookie, rate limited like `/app/update.json`), reading the files from
`<app_dir>/ext/`:

- `GET /ext/updates.json`: the manifest, as `application/json` with `Cache-Control: no-cache`; `404 {"error":"no update published"}` when the file is absent.
- `GET /ext/<filename>`: the signed package, as `application/x-xpinstall`, only when the name matches `^u-tubot-[0-9]+\.[0-9]+\.[0-9]+\.xpi$` and the file exists; otherwise `404`. No listing, no upload route, nothing outside that directory.

The release script of checkpoint e07 writes both files.

## Director's cuts (addendum, 2026-11-20)

A cut is a model-picked list of parts to keep; the TV skips the rest with its sponsor-skip
engine. Cuts exist only when the backend config names an explicit model (`[llm.cuts]`); without
it the build routes (`POST /v1/videos/{id}/cuts`, `PUT /v1/cut-requests/{id}`) answer
`409 {"error":"Cuts are not configured on this server (no [llm.cuts] model)."}`, the read
routes answer `200` with `"configured": false`, and `GET /v1/me` features carries `"cuts": false`.

Refused download (addendum, 2026-11-26, issue #205): when YouTube answers the server's download with HTTP 403 the server retries with
the next client after `forbidden_backoff_s` (24 Dec: yt-dlp's default clients first, then `android_vr`, then the `[youtube] player_clients` entries; a client with no usable format, "Requested format is not available", goes on the same way, and none having one is the reason `no_audio_format`, not `forbidden`).
25 Dec: for the caption audio and the watched cut's own video download that retry is the gate's — every player client is its own paced slot
(`YoutubeGate.run_started` with `players=`), the wait between two is on the gate's clock and never a blocking sleep, and the breakers hear
the outcome once at the end, so an intermediate refusal opens nothing and adds no strike.
26 Dec: the frame's stream lookup (`ScreenFrames._video` → `youtube_stream`) and the research slice's audio-stream lookup
(`_youtube_source`) go through the same gate walk, so a 403 there retries the next player client the same way; when every client refuses,
the frame answers `404` "YouTube could not be reached just now" and the research slice fails with the same message.
The old hand-rolled `retry_forbidden`/`with_client` walk in `screens.py` is gone with its last caller. The metadata and caption request still walks `[youtube] caption_clients` itself:
it asks the next client when one lists no caption track, not only when one refuses, which the gate's refusal-only retry cannot express.
If that fails too, a cut waits up to `[cuts] client_captions_wait_s`
for the TV to upload its captions (`POST /v1/videos/{id}/captions/client`) instead of failing: the request stays `needs_transcript` with
`error` = "YouTube refused the server; using the TV's captions…" (the TV's cut picker shows it in place of "Needs a transcript"), then
builds as soon as the captions arrive, or fails once the wait ends. Each such refusal adds one to the `youtube_forbidden` metric of the
day (`usage_daily`). Only the TV uploads captions, so the extension's cut fails after the wait (see "Clients").

Channel defaults (addendum, 2026-11-26): the owner can store a cut mode per channel, from the
TV's cut sheet or the web UI. A channel is the YouTube `channel_id` the client sends with the video
facts (at most 64 characters). An omitted mode resolves in order: the owner's default for the
video's channel, else the user's `cuts.cut_mode`, else `[cuts] default_mode`; the rule that
decided is `mode_rule` (`request`, `channel`, `user` or `server`). A default `watched` while it is
unavailable still reports its rule but runs `quick`.

- `GET /v1/cut-channels` -> `{"channels":[{"channel_id","channel_name"?,"mode":"quick"|"watched"|
  null,"updated_at"?}]}`, by channel name then id. A channel the owner has cut but not given a
  default appears with `"mode": null`.
- `PUT /v1/cut-channels/{channel_id}` body `{"mode":"quick"|"watched"|null,"channel_name"?}` ->
  the stored row. `mode: null` clears the default. Storing `watched` while it is unavailable
  answers `409`. `DELETE /v1/cut-channels/{channel_id}` -> `{"ok":true}`, idempotent.
- Channel defaults belong to their owner. The optional `channel_id` query param rides next to the
  other video facts on `GET /v1/videos/{id}/cuts`, `POST /v1/videos/{id}/cuts` and
  `PUT /v1/cut-requests/{id}`; the picker answer adds `default_mode`, `mode_rule`, `channel_id`,
  `channel_name` and `channel_mode` (the owner's stored override, or `null`).

- `GET /v1/videos/{id}/cuts` -> `{"configured":bool,"suggested_preset":str|null,
  "presets":[{"id","label","suggested":bool,"state","request_id"?,"error"?,"cut"?}],
  "models":[{"id","label","local":bool,"default":bool}],"selection":{...}|null}`. State is `none` | `waiting` | `building` |
  `needs_transcript` | `ready` | `failed` for this video; `ready` carries the cut document.
  `models` lists the models a cut may build with, the local one (`[llm.cuts].model`, `local:true`,
  `default:true`) first, then the owner's `[cuts] choosable_models` (cloud, `local:false`); a server
  with no local model lists none. The picker offers these and a request names one with `model`;
  the optional query parameter `model` (validated like the POST body, `400` otherwise) names the model whose ready cuts the listing shows, else the user's effective default; a cut built on another model does not show as ready in that view, and with both stored the shown model's cut wins. The TV sends its picked model there. the `default` entry is what a request without a model runs on for this user (their `cuts_model` while it is still allowed, else the local one).
  `suggested` is present on every preset; `suggested_preset` names the one a client should
  offer first (today `cut-no-filler-tight`, on videos longer than `[cuts] tight_suggest_after_s`,
  30 min by default) or is `null`. A suggestion only changes order and marking; it never builds
  or applies a cut by itself.
  `selection` is what the video opens with: the viewer's choice for this video (a preset, a typed
  request, or `off`), else the preset they used last when it has a ready cut here that this viewer
  made or chose; `null` when neither does, so a client offers the ready cuts instead of picking one.
  A cut a request built by the server itself is never a selection (UTB-1251): the video opens uncut
  and the cut is offered, so it plays only when the viewer picks it. Ready cuts are shared, so the
  last-used preset alone never applies a cut another viewer had the server build (UTB-1322); a
  choice the viewer made is theirs whatever built the cut, and a viewer asking for an automatic cut
  takes it over, so both still open with it.
  Fields:
  `{"source":"chosen"|"last"|"off","off":bool,"preset_id"?,"request_id"?,"state","cut"?}`;
  `cut` rides once the selection is ready.
- `GET /v1/videos/{id}/cuts` also carries a strong ETag (`etag`, echoed in the body and the `ETag` header; a hash of the whole answer, so it changes when a preset's state, a ready cut, the selection or the modes change) and `Cache-Control: max-age` (the backend's `[cuts] cache_max_age_s`, 900 s). A client that serves the menu from a local cache re-validates it with `If-None-Match` and gets `304` (carrying the same `ETag`) when nothing changed, so the menu opens instantly from that cache while the backend is slow or down and refreshes in the background; the cut document on the wire is unchanged, so this is backward with earlier backends (offline-first, issue 146).
- `POST /v1/videos/{id}/cuts` body `{"preset":"<preset id>"}` | `{"prompt":"<what to keep>"}` |
  `{"await_prompt":true}` -> `{"request_id","state"}`. `preset`/`prompt` are mutually exclusive
  (sending both answers `400`); `await_prompt` creates a `waiting` request the phone fills (the
  TV's "Describe on phone…").
  A preset or a typed description is also remembered as the viewer's choice for the video (a
  preset also becomes the preset used last for the user); filling a waiting request remembers it too.
  The caller's known video facts ride as query params (`title`, `channel`, `duration_s`,
  `is_live`) so the phone queue can show them before the backend learns them itself.
  Optional `"model":"<alias>"` builds this one request with that alias instead of the server's `[llm.cuts]` model (no fallback; `400` unless it is the server's own model or the server's `[cuts] choosable_models` lists it). The model is resolved once when the request is queued (the request's `model`, else the user's `cuts_model` while it is still allowed, else `[llm.cuts].model`) and stored; the cut document's `model` says which one built it, and a request only joins another one on the same resolved model. `PUT /v1/cut-requests/{id}` accepts the same optional `model`.
  The server derives the `x-session-id` of the model calls itself (a short hash of the user, the video and the resolved model) so every call for one video and model shares it; a client `x-session-id` header is ignored. Optional `"force":true` rebuilds the cut even when one is stored; it reuses the stored transcript
  (captions the server fetched, the TV uploaded, or speech-to-text). Optional `"adjust_from":"<video id>"` (a film release) names another release of the same title with a ready cut of the same preset: its kept ranges are carried to this release by subtitle alignment (no model call; a bad fit builds the cut as usual), and the cut document says `adjusted_from`. A preset with no cut here but one on another release lists `adjust_from: {video_id, release}`. Optional `"rebuild":true` (a film release only) ignores the stored cut of the release and builds it again for the length the request states; the new cut replaces it and cuts of other releases stay. Optional `"refetch":true` also drops the stored
  captions and builds the transcript from the audio, as `force` does for transcribe and captions. Neither is echoed in the
  request document, and a forced or refetching request never joins a request of another kind. Transcripts a client uploaded
  (`captions/client`, the TV or the Firefox extension) and speech-to-text ones never expire. When YouTube refuses the download (HTTP 403, "Requested
  format is not available", "try again later") the server tries the next player client, then the cut waits for the TV's captions and says so
  in `error`; removed, private or members-only videos fail at once.
  Duplicate active requests (same video + preset/prompt/waiting) return the existing row; a
  `failed` row never blocks a new request, so asking for the same preset again starts a fresh
  build and keeps the failure in the history. A per-user cap on concurrent builds answers `429`.
- `PUT /v1/videos/{id}/cut-choice` body `{"preset":"<preset id>"}` | `{"request":"<request id>"}` |
  `{"off":true}` -> `{"ok":true}`. Remembers what the viewer chose for the video; exactly one kind
  (otherwise `400`). A preset also becomes the preset used last for the user. `off` is the
  explicit choice to play uncut and is kept for that video.
- `GET /v1/cuts/{request_id}?wait_ms=3000` long-polls (default `cuts.default_wait_ms` 3000 ms,
  cap 20000 ms, omit `wait_ms` to take the default) while `waiting`/`building` and returns the
  request document below.
- `GET /v1/cut-requests` -> `{"requests":[...]}` newest first (max 100), the phone queue.
- `PUT /v1/cut-requests/{id}` `{"prompt"}` fills a `waiting` request and starts the build
  (`409` when it is not waiting any more). `DELETE /v1/cut-requests/{id}` dismisses a request
  (a building one is stopped); dismissed requests leave the queue.
- `GET /cuts/{request_id}` (no auth): `302` to `/#/cuts/{request_id}`, the QR target that opens
  the request's cut sheet in the web UI.

Request document (both the queue cards and the single request):
`{"id","video_id","state","source","mode_rule","preset_id","prompt","error","created_at","updated_at",
"title"?,"channel"?,"channel_id"?,"duration_s"?,"stage"?,"ahead"?,"progress"?,"cut"?,"job_id"?,"instruction"?,"raw_answer"?,"model"?}`.
`model` is the model the request builds with (the resolved default or the chosen alias); it rides so a
client can show which model a waiting or building cut uses.
`stage` (`transcript`|`model`|`checking`, `in_line` while a normal build waits for prime work, and for a video too long for one request `map`|`reduce`;
clients show an unknown stage as its name) rides while building; `progress` (`{"done","of"}`,
additive) rides during `map` and counts the excerpts answered; `cut` once ready; `job_id`
opens the build report in the jobs API; `raw_answer` is the model's answer, trimmed. A video whose
transcript does not fit one model request (`[cuts] max_input_tokens`) is cut by map/reduce: excerpts
on chapter boundaries apply the task to their own text, one final call picks the cut with the same
length selection; no video is refused for being long. A cut with no target length (a removal
preset, a saved preset with no length) is limited on that path to `[cuts] map_max_keep_frac`
(default 0.90) of the video, keeping the highest-ranked parts; the model still chooses them.
Each `map` event carries the excerpt's `kept_s`, `removed_s` and `parts`, and the `reduce` event
carries `kept_s` and `target_s` or `cap_s` (additive; older clients ignore them).

The cut document (`cut`): `{"version","video_id","transcript_hash","duration_ms","label",
"summary","parts":[{"label","start_ms","end_ms"}],"skip_ranges_ms":[[from,to]...],"kept_ms",
"kept_s"?,"target_s"?,"source","preset_id","model","built_at"}`. `kept_s` is `kept_ms` in seconds
(one decimal) and `target_s` the preset's target length in seconds, `null` for typed prompts, saved
presets and videos already short enough (both additive; older cuts lack them, clients read `kept_ms`). All times are milliseconds of the video the cut was
built for (`duration_ms`); a client does not apply a cut whose video length differs by more than
2 s. `transcript_hash` identifies the transcript the cut was built from; clients carry it and do not
compare it (they hold no transcript). `skip_ranges_ms` is the sorted,
non-overlapping complement of `parts`.
`source` is the transcript's origin (`youtube_captions` or `asr`) on YouTube cuts. A cut of another
source (a film or episode, see "Cuts of films and episodes") may carry it as `{"kind","key","release_key"?,
"release_duration_ms"?}` instead; a client that ignores it reads the YouTube `video_id` as today.
A cut may also carry optional `transitions` (`[{"after_part","type","duration_ms","asset":{"ref",
"sha256"?},"engine","engine_version","status"}]`, status `none|pending|ready|failed`) from the later
feature that generates them. Both fields are additive: `parts` and `skip_ranges_ms` never depend on
them, old cuts lack them, and a client that cannot show transitions skips as today.
A described quick cut built with `[llm.cuts_director]` configured may also carry an additive
`brief` (`{"reading","keep","drop","target_s","needs_picture"}`): one director call before the cut
model works out what the viewer asked for, the cut model is given the brief's keep/leave-out lines,
and the brief's length becomes the local target when the request itself named none. A director
failure is a warning on the `model` stage and the cut builds as without the brief; presets,
automatic cuts and Watched cuts are unchanged. The version of such a described quick cut carries
`|director=<config model>`, so cuts stored before the table was configured rebuild once; an admin
override does not change it.

Build rules (mirrored from the backend config, `[cuts]`): caption fragments are merged into
numbered sentence-like units (new unit on a pause over 0.6 s or sentence punctuation, 15 s
cap; only an auto-caption fragment's repeated tail is dropped (an authored caption or ASR
text keeps a genuine repeat); the model answers JSON with kept unit id ranges (`from`/`to`), a label per part, a
one-line summary and `kept_s`; ids are validated (must exist, sorted, never overlapping) with
one repair round; kept parts are merged (gaps under 2 s) and short parts (under 4 s) dropped
on the model's boundaries clamped to the video first, then the kept boundaries are padded 0.3 s
before and 0.5 s after.
Keeping under 10 % of the video ("this would remove almost everything") is refused, except
for a cut with a target length, for the presets that keep a small part by design (`[cuts]
short_presets`: just the answer, the demo, the highlights) and for a described cut whose brief
names what to keep. Keeping over 95 % ("nothing to cut")
is refused only for a typed prompt without a target: a named preset has no upper guard, because
a removal preset that keeps nearly all of the video is a valid answer. The removal presets report the result in `summary` ("Removed 1:12
of filler, 2 % of the video"), and the model may add a `removed` object of category seconds so the
same summary names the largest categories ("Removed 9:40: tangents 5:10, repetition 3:00, plugs
1:30"); when nothing at all is removed that summary is "No filler found"
(or "Nothing was removed") and the cut is `ready`, not failed. A missing timed transcript
queues a transcript job (`needs_transcript`) and the build waits for it (15 min); live streams
are refused. Builds run
as their own async tasks (never in the caption worker's queue) with a per-user cap, and one
finished cut is shared per (video, preset or prompt, model, transcript) cache key — two requests
with the same key that are in flight together share the model call too.

Target length (addendum, 2026-11-24): a built-in preset can have a target length (`[cuts]
preset_target_s`, today `cut-highlights-5` = 300 s) and a tolerance (`length_tolerance`, default
0.15 = +/- 15 %). The model is told the target, asked to keep about `over_ask_frac` (0.2) more and to
give every part a `rank` (1 = most important; optional, an answer without ranks counts in video
order). The server takes parts by rank until the target is reached, trims the last one at a unit
boundary so the total stays inside the band, and returns them in video order. The selection charges
the merged, padded, video-clamped length (a gap under `merge_gap_s` is part of the cut it
counts) and never selects a part under `min_part_s` on its model boundaries, so the parts it
counts survive `finalize_parts` inside the band. An answer below the
band gets one retry that names the measured length; a second short answer fails the request
("The model kept only N s of the T s this cut aims for"). A preset with a target skips the keep
fraction guard; a video no longer than the band's top is cut without a target. Clients show the real
length (`kept_ms`) next to the preset label, for example "Highlights in 5 min · 5:02" (TV picker; the
browser extension's cut checkpoints show the same, plan section 3).

A built-in preset can also target a fraction of the video instead of a fixed length (`[cuts]
preset_target_frac`, a `0 < f < 1` fraction; `cut-skim-film` defaults to `0.5`). Its target is
`duration_s * f`, applied after `preset_target_s` and only when the video is long enough to fall
outside the band, so `target_s` in the cut document is the effective fraction target. `cut-skim-film`
("Skim the film") keeps the story beat by beat — the scene's best moments, in order, no cut mid-shot
or mid-sentence — to about half the film's length; it has no description (the preset infers the story
from the scenes). It runs in either mode: `quick` from the timed transcript, or `watched` when the
viewer picks it for the vision pass. It is offered like the other built-in presets (`GET
/v1/videos/{id}/cuts`), and it is a film-length cut: for a film too long for one request the map/reduce
path limits it to `[cuts] map_max_keep_frac` of the video (the model still picks).

Length of saved presets and typed prompts (addendum, 2026-11-24): the same band and rank selection
apply to any cut that has a target. The target is, in order: a built-in preset's `preset_target_s`;
a saved preset's explicit `length_min` / `length_frac` (a fraction needs the video's duration); the
length the description asks for, read by a small English parser (`half`, `a third`, `a quarter`,
`N %`, `N minutes`, `N min`, `under N minutes`, `shorter by half`; "the first half", "skip the first
5 minutes" or two different lengths give no target). Built-in presets' own wording is never read. The
cache version includes the target and the band settings (`length_tolerance`, `over_ask_frac`), so a
cut built before this rebuilds once and changing either setting rebuilds targeted cuts;
`target_s` in the cut document is the effective target (`null` without one).

### Cut modes: Quick and Watched (addendum, 2026-11-24)

Every cuts route keeps its Quick behaviour, and the new fields are additive: a client that
ignores them sees the caller's default mode exactly as before. Quick is the transcript-only
engine above. Watched is opt-in picture analysis: it stores a small video copy, describes 2x2
frame grids with `[llm.cuts_vision]`, joins those descriptions to the same transcript units,
and asks `[llm.cuts]` for the timeline. It is available only when `[llm.cuts_vision]` is set,
the `watched` Python extra (Pillow) is installed, `[cuts.watched] enabled` is true, and the
video is not live or longer than `[cuts.watched] max_video_minutes` (90 by default).

- `GET /v1/me` features gains `"cuts_watched": bool` (whether Watched could run on this server;
  watched availability per video also answers `409` with its plain reason).
- `GET /v1/videos/{id}/cuts` adds `"default_mode":"quick"|"watched"` and
  `"modes":[{"id","label","default":bool,"available":bool,"reason"?,"eta_s"?}]`. A preset keeps
  its existing top-level state fields for the caller's default mode and adds
  `"by_mode":{"quick":{...},"watched":{...}}` with the same state fields as the top level.
- `POST /v1/videos/{id}/cuts` and `PUT /v1/cut-requests/{id}` accept optional `"mode"`; without
  it the request takes the user's `cut_mode` (below). Unavailable Watched answers
  `409 {"error":"<the modes reason>"}` before a request is queued.
- The request document gains `"mode"` (always present, `quick` for old rows), and while
  `building` also `"progress"` (0 to 1) and `"eta_s"` (remaining estimate, integer seconds).
  A failed Watched request gains `"fallback"`: the Quick state (`none`/`ready`/...) of the same
  preset or description, which the client offers with one press. Quick requests never carry it.
- Request/build stages gain `"video"`, `"grids"`, `"describing"` and the queue stage `"in_line"`.
  The visible sequence for Watched is `transcript` -> `video` -> `grids` -> `describing` ->
  `model` -> `checking`; cached stages report `skipped`.
- The cut document gains `"mode":"quick"|"watched"`. Watched also adds
  `"watched":{"grids":int,"model":"<vision alias>","partial":bool,"coarse":bool}`. `version`
  stays 1; Quick documents keep every existing field.
- `GET /v1/processed`: each cut entry gains `"mode"` (`quick` for old rows), so a tile can
  label a Watched cut.
- `GET /v1/processed` (#393): an item of a film release carries `"film"`: `{"source_key","release_key","title_id","type":"movie|series",
  "progress_id","name","season","episode","file_name","stream_size","poster","release_duration_ms"}`, read from the facts the TV stated
  with the cut request (nothing new is stored; `name` is the title without the episode suffix). A TV that never asked for the cut saves
  them and opens the film on that release's stream. A YouTube video has no `film`.

The per-user setting `cut_mode` (`"quick"` default or `"watched"`) is the viewer's default, in the
`cuts` section of `GET/PUT /v1/me/settings` and `GET /v1/me`. Its choices are
`["quick","watched"]`; the server-wide default is `[cuts] default_mode`. Changing it does not
start a build. Watched is still chosen per request on the TV and phone, and the choice holds for
that picker session.

The per-user setting `cuts_model` (a model alias, `null` = follow the server) is the model a cut
builds with when the phone does not name one, in the `cuts` section of `GET/PUT /v1/me/settings`.
Its choices are the server's `models` list (see `GET /v1/videos/{id}/cuts`): the local model first
then the choosable cloud ones; an unknown alias is refused (`400`). When unset the request runs on
the server's `[llm.cuts].model`. Changing it does not start a build.

Build rules for Watched: a failure never turns into a dead Quick job. If more than 20 % of
scenes stay unseen (`max_unseen_frac`), the vision model stays busy/unavailable, the stored
video exceeds 90 minutes or 1 GiB, free disk falls below the configured floor, a describe
estimate exceeds `describe_s_per_grid_max` per grid, or the 1-hour build deadline passes, the
request goes `failed` with a plain reason and the Quick `fallback`. One Watched build runs at a
time per server (`[cuts.watched] max_concurrent`, default 1): a second request emits `in_line`
and waits its turn. A request waiting for its transcript holds no slot: the transcript comes
first, then the slot. The video copy and scene/grid caches are per video and video description;
grids are per preset's description and removed after the build unless `keep_grids`.

Admin: `GET /v1/admin/videos/{id}/tdt` returns the newest stored TDT for debugging a watched
build (`{"cache_key","tdt"}`; `404` when none). `DELETE /v1/admin/archive/{video_id}` also drops
that video's watched scene, description and label caches.

No-target long videos (repair, 2026-11-25): a map/reduce cut with no target length is capped at
`map_max_keep_frac` of the video (default 0.90), keeping the highest-ranked parts; a one-pass cut is
unchanged and a named preset may still keep nearly all of a short video. Cuts built before this
algorithm (`cuts.algo_version` older than the current build) that kept over `repair_near_full_frac`
on the map/reduce path are superseded once, on server start or by `utubot cuts repair`, and the same
user, video and preset or prompt is queued again; the wire documents do not change.

## Cuts of films and episodes (addendum, 2026-11-28, issue 295)

A film or an episode playing in the TV's main player is cut like a YouTube video, from its subtitles. The cut routes are the same
(`GET/POST /v1/videos/{id}/cuts`, `PUT .../cut-choice`, `GET /v1/cuts/{id}`, the queue); what differs is the id and the facts the TV states.

- **The id** is derived, never guessed: `f` plus the first ten hex digits of the SHA-256 of `{source_key}|{release_key}` (eleven characters,
  so every route keyed by a video id works). The release is the stream file, so cuts, the cut choice and the stored subtitles are per
  release. The `release_key` is hashed in its normal form: NFC, every run of whitespace one space, ends trimmed, an unpaired surrogate U+FFFD (`ai/film_id_vectors.json` holds the vectors both sides test). A request whose id does not match its source and release is `400`, and the message names the expected id; ids derived by older builds (key only stripped or raw) are still accepted, and a release stored under one keeps it.
- **The facts**, as query parameters on the cut list and the cut request: `source_kind=film`, `source_key` (`imdb:tt0111161`, or
  `imdb:tt0944947:S1E2` for an episode), `release_key` (the stream's name and size), `release_duration_ms` (the player's length; the details
  screen sends the length it last saw or the catalogue runtime), `file_name`, `stream_size`, `stream_fps` (when the player opened the file),
  `sub_lang` (the viewer's subtitle language, two letters), `title` and `poster` (a public image address; stored only when its origin is in
  `[films] poster_origins`). The server keeps them with the video facts, so a phone request for the same id needs none. The stream address
  is never sent.
- **The transcript** is a subtitle file from a Stremio subtitles add-on (`[films] subtitles_url`, OpenSubtitles v3 by default), asked by IMDb
  id (`/subtitles/{movie|series}/{tt..[:season:episode]}/filename=..&videoSize=..`). Only the IMDb id, season, episode, file name and size
  leave the server. The candidate in the viewer's language (else English) whose release name best matches the file name is tried first (token
  overlap, release group, hash match). It is used only when its timing fits the release: enough cues, the last cue before the stream's end plus
  a margin, reaching at least `min_last_cue_frac` of it, covering `min_cover_frac` of it, and the subtitle's and the stream's frame rates
  agreeing (`fps_tolerance`) when both are known. The first failure is the reason told: the request fails with plain words
  ("The subtitles end at 4 min but this stream is 126 min, so they belong to a different cut of the film."), shown as the preset's error.
  A stored transcript (an earlier fetch, or captions the TV sent through `POST /v1/videos/{id}/captions/client` from the file's own tracks)
  is used first and never refetched.
- **Modes**: Quick (the default) and Watch it (`watched`, labelled `Watch it`). Watch it is offered when Watched is configured
  (`[llm.cuts_vision]`); otherwise `modes[watched]` is `available: false` with the reason and a request for it is `409`. A film is never
  made Watch it by a default, only by a request that says `mode: "watched"`.
- **Watch it** (#403): the cut request body gains `"stream_url"` (the address of the release's stream, up to 4096 characters). It can carry the
  Real-Debrid key, so it is used for that job only: kept in memory, never stored, logged, put in an event or an answer, and not sent for Quick.
  A Watch it request without it is `409` ("Watch it needs the film's stream from the TV"); after a server restart a building request has no
  address and fails the same way. The server downloads the file itself (`watch/film.py`: one guarded GET, public hosts only unless
  `[cuts.watched] film_stream_hosts` lists the host) into `<media_dir>/film_watch/<release id>.film`, keeps the cache within
  `film_cache_bytes` (48 GiB) and `film_cache_hours` (24 h), so another preset of the same film does not download it again, takes the frames
  with the ordinary Watched pipeline and describes them on `[llm.cuts_vision]` (local); the editor call stays on `[llm.cuts]`. The length
  limit is `film_max_minutes` (240), the file limit `film_max_bytes` (64 GiB). The request card of a building Watched request carries
  `"stage_progress"` (0 to 1) while `stage` is `video` (the download) or `describing` (the analysis); the TV shows "Downloading the film: N %"
  and "Analysing the picture: N %".
- **Columns**: `cut_requests` and `cuts` keep `source_kind` `film`, `source_key`, `release_key`, `release_duration_ms`; the cut document's
  `source` is `{"kind":"film","key","release_key","release_duration_ms"}`.
- **Other releases**: a cut built for another release of the same title is offered for this one (its `video_id` rewritten to this release's,
  plus `shared_from_video_id`) only when both lengths are known and agree within `[cuts] release_duration_tolerance_ms`.
- **Applying**: a TV applies a film cut whose length is within `[films] apply_tolerance_ms` (30 s; subtitle sync is not frame exact), not the
  2 s of a YouTube video.
- The queue card and the inbox carry `title`, `thumbnail` (the poster) and `source_kind`; the phone page shows the poster and no YouTube link.
- Clients: TV only. Films play in the TV app; the extension has no film player. Its row is in the plan's parity matrix.

## Automatic cuts (addendum, 2026-11-30, UTB-521)

The server asks for some cuts by itself. They are ordinary quick cuts of a built-in or saved preset, marked `background`: they wait behind
every cut a viewer asked for, hold none of the viewer's build seats, do not count against `[cuts] max_queued_per_user` and add nothing to the
inbox. A viewer asking for the same cut while it waits takes it over (the request becomes theirs, at the front). They show in the picker like
any cut (building, ready, failed). Limits in `[cuts.auto]` (`enabled`, `max_age_h`, `max_duration_s`, `max_per_request`,
`max_pending_per_user`, `trailer_story_frac`).

- **Generated, not applied** (UTB-1251): a cut the server asked for itself is never what the video opens with. `GET /v1/videos/{id}/cuts`
  returns no `selection` for it (also when the preset used last is that preset), the video starts uncut and the cut is offered — the picker
  row and the ready-cut offer — so it plays only when the viewer picks it. The TV's "Apply ready cuts automatically" (`ai.auto_cuts`,
  default off) stays the one switch that applies a ready cut on its own.
- **Trailer** (`cut-trailer`, label "Trailer"): a built-in preset for films only (a YouTube video is not offered it, a request for it is
  `409`). About 3 minutes (`[cuts] preset_target_s`): a hook, the tone, the key characters, no ending, stop on a cliff. The model picks only
  from the first `trailer_story_frac` (0.7) of the film, so the ending cannot be shown whatever it picks. Like the other built-in presets it is
  shared by every viewer of the release.
- `POST /v1/videos/{id}/auto-cuts` with the film facts as on the cut routes (the TV calls it when a film's details open, with the release the
  Play button would use) -> `{"requested":[{"preset","request_id","state"}],"reason":"ok"|"series"|"off"|"not a film"}`. One request per
  (user, release), remembered in `auto_cut_log`, so a cut that is building, ready or was dismissed is never asked for again; a series
  episode is never asked for (`series`); the viewer's switch `cuts.auto_trailer` (user scope, default on, TV pref `auto_trailer`, web
  Settings > Director's cuts) off answers `off` and builds nothing. A YouTube video is `400`. The stream address is never sent.
- **Channel rules**: per channel, a list of preset ids (built-in YouTube presets or the viewer's saved ones). `GET /v1/auto-cuts/channels` ->
  `{"trailer":bool,"presets":[{id,label}],"channels":[{channel_id,channel_name?,presets,updated_at}],"known":[{channel_id,channel_name?}]}`
  (`known`: channels this viewer's devices showed or cut that have no rule); `PUT /v1/auto-cuts/channels/{channel_id}` `{"presets":[...],
  "channel_name"?}` (an empty list removes the rule; an unknown preset or the Trailer is `400`); `DELETE` removes it. The web Settings page edits
  them; the TV reads the list (Settings, AI features).
- **Finding new videos.** The backend keeps no list of a channel's uploads and never polls YouTube (all YouTube access stays behind the gate),
  so there is no feed to follow. A video counts as new when a device first shows it: a card in a feed answer (`POST /v1/assess`) or an opened
  video (`GET /v1/videos/{id}/cuts` with `channel_id`). It is cut when its channel has a rule, it is not a short or live, is not longer than
  `max_duration_s`, and is no older than `max_age_h` by the card's text ("3 hours ago", English only); a card whose age cannot be read counts
  only when the backend had never seen the video. One feed answer starts at most `max_per_request` cuts. Gap: a channel's videos that no
  device shows are not cut until one does.
- Clients: the Trailer and the switch are TV only (films play on the TV); the channel rules are set on the web page and read by the TV. The
  browser extension row is `auto-cuts` in the plan's parity matrix.

## Voice prompts (addendum, 2026-11-21)## Voice prompts (addendum, 2026-11-21)

The phone's spoken cut description becomes text through the gateway only: this backend posts the
audio to the gateway `POST /v1/audio/transcriptions` (`[speech] alias`). The audio is not
stored: no file, no transcript row, and the server log records only the client, alias, bytes and
duration. The multipart form is closed after the read, so a spooled temp file is unlinked before
the response leaves. Without `[speech] alias` (or without the named provider in `[llm.providers]`)
the route answers `503 {"error":"Speech is not configured on this server; type the cut instead."}`
and `GET /v1/me` features carries `"speech": false`.

- `GET /v1/speech/backends`: `{"listed", "default", "current", "backends":[{"id","class","balanced","targets":[{"engine","role"}]}]}`, the speech aliases the user may choose (`voice.speech_alias`); `POST /v1/speech` uses the user's choice, else `[speech] alias`.
- `POST /v1/speech` answers `{"text","language"}` (`language` is the recogniser's code, from the `verbose_json` response, or null). The native phone voice path passes it on: the shell keeps the language with the words, hands both to the page, and a spoken question goes to `POST /v1/me/research` with `source: "voice"` and `question_language` (the plain code, `tr-TR` is `tr`; omitted when the recogniser said none), so the answer comes in the language the question was spoken in ("Phone research", one language end to end). The page's own voice (the cut description box) does not: it puts the text in the box and the owner edits and sends it as typed text.
- `POST /v1/speech`: `multipart/form-data` with one recording in the field `audio` (the field
  name `file` is accepted too), an optional `language` hint (the caller's language; it overrides
  `[speech] language` for that request) and an optional `context` (a short list of names and words the recogniser should expect, e.g. "Stargate SG-1. Kid, Teal'c"; sent as the OpenAI-style `prompt` form field, stripped and cut to 600 characters; blank or missing sends no client prompt, and the server then builds the prompt from the TV's latest fresh screen: title, episode tag and cast). Authenticated like every `/v1` route. It has its own body cap,
  `[speech] max_upload_bytes` (default 8 MiB) — `413 {"error":"request too large"}` before the
  form is read; `security.max_body_bytes` (256 KiB) stays for every other route. A per-user
  rate limit, `[speech] per_user_per_min` (default 10), answers `429 {"error":"rate limited"}`
  with `Retry-After`. When the recogniser refuses a request that carried a prompt (`400` or `422`) the server asks once more without it; a refusal of the prompt itself never turns into a failed question. The prompt text is never logged (it holds what the viewer is watching).
- `200 -> {"text":"<transcribed text>"}`. The text is returned as it came; the phone puts it in
  the description box and keeps it editable, never sending it itself.
- Plain errors: `"Speech service is busy, try again or type it."` (`429`/`503`/`504` upstream,
  timeouts, and transport failures such as the gateway being unreachable), `"Speech could not be
  transcribed, try again or type it."` (other upstream refusals), `"The recording was empty; try
  again or type it."` (empty upload, `400`), `"The recording is too long or too large; try again
  or type it."` (upstream `413`).
- The forwarded file part keeps a decoder-friendly extension: the phone sends `recording.webm` or
  `recording.m4a`, the TV `recording.wav` (16 kHz mono PCM muxed on the device), and a bare client filename gets an extension from the content type.
- `GET /v1/me` features adds `"speech":bool` and `"speech_max_s":int` (default 50) and `"speech_long_s":int` (default 120, the TV's describe-a-cut recording; a WAV over `[speech] chunk_s` is cut at quiet points and transcribed in pieces), the phone's
  recording limit. The gateway route's engine refuses a chunk over about 55 s, so the
  default stays below it; a longer description takes several Speak taps, each appended to the
  box.

## Saved cut presets and the phone share target (addendum, 2026-11-21)

The owner can save a description from the cut sheet as his own preset. Saved presets are rows of
the user's prompt set `cut-presets` (`task:"cuts"`), so `GET /v1/videos/{id}/cuts` lists them
beside the built-ins and a save/delete changes both views. That set never appears in
`GET /v1/prompts` (summary defaults and the prompt pickers exclude cut tasks); managing saved
presets is phone-only in v1. A saved preset's id is `cut-mine-<12 hex>` (a hash of its name and
description), so saving the same name and description replaces the earlier copy. A built-in
preset cannot be deleted from this list, and a user may keep at most 20 saved presets. A built
cut carries the saved label (`label` in the cut document), not the id.

- `GET /v1/cut-presets` -> `{"presets":[{"id","label","length_min"?,"length_frac"?}]}` in saved
  order, the owner's own only.
- `POST /v1/cut-presets` `{"label","prompt","length_min"?,"length_frac"?}` ->
  `{"preset":{"id","label","length_min"?,"length_frac"?}}`. `length_min` (0.5..600 minutes kept) or
  `length_frac` (0.05..0.95 of the video kept), not both; `0`/absent means none (see Target length,
  "Length of saved presets and typed prompts"). The label is 1..60
  characters, the description 1..2000 (the same cap as a typed prompt); empty or too long
  answers `400 {"error":"<plain reason>"}`. The description becomes the preset's task text.
- `DELETE /v1/cut-presets/{preset_id}` -> `{"ok":true}`; `404` for an unknown id (a built-in id
  is unknown here). The last saved preset deletes the set.
- Built-in presets show their full prompt and can be edited per user (UTB-520):
  `GET /v1/cut-presets/builtin` -> `{"presets":[{"id","label","instruction","default_instruction",
  "edited","prompt_version","editor_rules":{"system","reminder"}}]}` (`instruction` is what the
  user's cuts run on; `editor_rules` are the shared rules sent with every cut, read-only);
  `GET .../builtin/{id}` is one of them; `PUT .../builtin/{id}` `{"instruction"}` stores the user's
  own text (an override in the `cut-presets` set; the shipped text, or empty, is refused or
  removes it) and answers the preset; `DELETE .../builtin/{id}` removes the override ("Reset to
  default"). `404` for an id that is not a built-in. Cuts of the user use the override; the cut
  identity is the hash of the effective instruction, so edited and default cuts never answer for
  each other and the default identity is the one existing cuts already have. Both web pages
  (Prompts, Cuts) edit through these routes; the phone app is this web UI.

The web UI is a PWA (manifest at `/manifest.webmanifest`, icon, standalone) and takes Android's
Share target: YouTube -> Share -> u·tubot. Nothing on the server receives the shared POST.

- The manifest's `share_target` is `{"action":"/shared","method":"POST",
  "enctype":"multipart/form-data","params":{"title":"title","text":"text","url":"url"}}`.
- `/sw.js` (public static, `Service-Worker-Allowed: /`) handles `POST /shared`: it keeps the
  newest shared `url` (else `text`) in the Cache API under `/__shared-item` with its timestamp,
  then answers `303` to `/#/cuts`. Items older than 10 minutes are dropped when taken.
- The Cuts page asks the worker for the item once (`take-share`), deletes it, and starts a
  `{"await_prompt":true}` request for the URL's video id; the sheet opens. A shared item without
  a YouTube link says "paste the link in New cut" and starts nothing.
- `/manifest.webmanifest` and `/sw.js` are public like `/` and `/ui`; CSP allows `manifest-src
  'self'` and the site's own worker, and `Permissions-Policy` allows the microphone for self
  (the Speak button), with camera and geolocation still off.

## Processed videos (addendum, 2026-11-23)

The TV's *Processed* section asks for the videos a user recently processed. This is a read-only
view: it combines the caller's caption jobs (`jobs`, kind `captions`), the caller's cut requests
(`cut_requests`) and the shared `summaries` table. No new storage is written.

`GET /v1/processed?limit=50` (auth required; default 50, 1..200, `400` outside the range)
returns `{"videos":[...]}`, one item per video id, newest last change first. `limit` counts
videos, not caption or cut entries; a video with several jobs still is one item. A video is
listed when the caller has at least one caption job or non-dismissed cut request for it. Only
the caller's rows are combined; another user's caption jobs and cuts never appear. Dismissed
cut requests are not listed, and a video with only dismissed requests does not appear.

Item:

```json
{"video_id":"dQw4w9WgXcQ",
 "title":"...",              // cached metadata title, else the newest caption job's title; null if neither
 "thumbnail":"https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg", // metadata thumbnail_url/thumbnail, else this standard URL
 "duration_s":633.0,         // cached metadata duration in seconds; null when unknown
 "updated_at":1763900000.0,  // newest updated_at among the item's caption jobs and cut requests
 "summary":true,             // any stored summary for this video (summaries are shared per video)
 "captions":[{"job_id":"...","lang":"en","translate_to":"en",
              "state":"waiting|processing|ready|failed|cancelled",
              "progress":1.0,"error":null,"created_at":1763899900.0,"updated_at":1763900000.0}],
 "cuts":[{"request_id":"...","state":"waiting|building|needs_transcript|ready|failed",
          "preset_id":"cut-demo","preset_label":"Only the demo","prompt":null,"error":null,
          "created_at":1763899800.0,"updated_at":1763899900.0}]}
```

Captions and cuts are newest first. `state` for caption jobs is the client-facing job state used
by `GET /v1/jobs` (raw `queued` is `waiting`, `running` is `processing`). A cut's `preset_label`
is the built-in or saved preset label; it is null for a prompt request, whose text rides in
`prompt`. Empty history is `{"videos":[]}`.

## Inbox (addendum, 2026-11-26)

The TV's *Inbox* is one item per ready AI result: a ready cut, a requested summary/TL;DR, a
research/insight answer, or a ready HQ caption. Unlike [Processed](#processed-videos-addendum),
this is **new storage**: each result writes one row, so the viewer can come back to a result after
leaving the video.

`GET /v1/inbox?limit=50` (auth required; default 50, 1..200, `400` outside the range) returns
`{"items":[...],"unread":N}` — newest first, unread count for the caller.

```json
{"items":[{"id":1,"video_id":"dQw4w9WgXcQ","kind":"cut|summary|research|captions",
           "result_id":"...","prompt_key":"...",
           "title":"...","length_s":754,"label":"Only the demo","created_at":1763900000.0,
           "read":false}],
 "unread":3}
```

- `kind` is one of `cut`, `summary`, `research`, `captions`.
- `result_id` is the item's dedup identity with `kind`/`video_id`: the cut's `request_id`, the
  summary's `prompt_key`, the research's language, the caption's `lang`. A result reported ready
  again (a re-ready, or a client polling) does not make a second item, and the first `created_at`
  is kept.
- `prompt_key` is the summary's prompt key (null for other kinds).
- `title`/`length_s`/`label` come from the result: a cut's title/length/label, a summary's prompt
  title/length, the research's metadata title/length, the caption's label. `label` is null for
  research and captions (the client derives it from `kind` + `result_id`).
- `read` is derived from `read_at` (null = unread). Read state is **per user and global**: any
  client (phone, extension, TV) for that user can mark an item read or unread, so the state is
  shared across devices.

`POST /v1/inbox/read` `{"ids":[...]}` (≤ 200) marks those items read (`{"ok":true}`); `POST
/v1/inbox/read-all` marks all the caller's items read; `POST /v1/inbox/dismiss` `{"ids":[...]}`
(`{"ok":true}`) hides them (a read-only flag — the item can be created again later). All three
affect only the caller's items; another user's rows are untouched.

## Inbox grouped by video (addendum, 2026-12-30, UTB-3550)

The Inbox folds every ready result of one video into one tile: one row per video on the TV, and the same grouped answer for
the web and the extension. Grouping happens on read, so rows already stored fold at once with nothing to clean up. The old
flat `GET /v1/inbox` answer above stays unchanged, so clients that predate grouping keep working.

`GET /v1/inbox/videos?limit=50` (auth required; default 50, 1..200, `400` outside the range) returns:

```json
{"videos":[{"video_id":"dQw4w9WgXcQ","title":"...","channel":"...","thumbnail":"https://...",
            "length_s":754,"created_at":1763900000.0,"unread":true,
            "results":[{"id":3,"video_id":"dQw4w9WgXcQ","kind":"cut","result_id":"cut1",
                        "prompt_key":null,"title":"...","length_s":754,"label":"Only the demo",
                        "thumbnail":"https://...","created_at":1763900000.0,"read":false}, ...],
            "pending":[{"kind":"cut","state":"processing","progress":0.7,"label":"Only the demo",
                        "mode":"quick","updated_at":1763899000.0}]}],
 "also_looked_at":[InboxVideo],
 "unread":3}
```

- **One tile per video.** `videos` holds the tiles with at least one deliberate result (`cut`, `research`, `captions`) or
  deliberate work still being made (a viewer's pending cut, a pending explicit `captions` job, or an interactive `transcript`
  job), newest result first; `also_looked_at` holds the tiles that only have quick `summary` results (and no deliberate
  pending work), newest result first. A background/server cut (`background=1`), a background captions regen job
  (`trigger.via = "regen"`) or a passive auto-transcript job does not make a summary tile deliberate. `limit` caps the videos
  across both parts, taking deliberate tiles first.
- **Deliberate first, summaries below.** Each tile's `results` are its non-dismissed inbox rows, deliberate kinds first and
  quick `summary` results below (newest first within each). `created_at` is the newest result's time: it dates the tile and
  sorts it.
- **Unread.** A tile's `unread` is true when any of its results is unread (`read` false). The top-level `unread` counts the
  deliberate tiles with at least one unread deliberate result: quick summaries never raise the unread number, and pending
  deliberate work does not raise it either (it is not a ready result). Read state is still per user and shared across clients.
- **Title, channel, length.** `title`/`channel`/`thumbnail`/`length_s` come from the cached metadata (`video_meta`) when it
  has them, else from the newest result carrying one; `channel` is also stored on new inbox rows (additive `inbox.channel`).
  The thumbnail falls back to YouTube's standard `mqdefault.jpg` URL, as before.
- **What is still being made.** `pending` lists that video's queued/running jobs (`captions`, `transcript`) and
  waiting/needs-transcript/building cuts, each with `state` (`waiting` or `processing`), `progress` (0..1), `label` (a cut's
  prompt or preset id, a caption job's language) and `mode` for cuts. It is read-only from the same slow-pipeline rows the
  Later shelf reads; videos with only pending work and no ready result are still Later's, not Inbox's. The tile's deliberate
  classification reads a pending cut's `background` (only the viewer's own counts), a job's kind/priority and its queued
  trigger (a `captions` job counts only when it is explicit, not the server's `regen` job), but those flags are not carried
  in `pending`.
- **Dismiss all.** Dismissing a tile sends all its result ids to the existing `POST /v1/inbox/dismiss`: the tile leaves. A new
  result for that video later inserts a new row and brings the tile back, unread. Choosing a result marks that result read
  through `POST /v1/inbox/read`; opening the Inbox still marks all results read.
- **Next/previous (TV).** From an opened Inbox result, the media next/previous and channel down/up keys move between the tiles
  in the Inbox's order (deliberate videos first, then also looked at, newest first within each), stop at the ends, open the
  landed tile's primary result (a summary or research result shows its view, a cut or captions opens the video) and mark that
  primary result read. The Summary view's hint says the keys move between videos.
- **Glance stays out.** The passive panel request (`prompt=panel`, the hover glance) never writes an inbox result; only an
  explicit request (`summary` without `panel`, `insight`, a cut, ready captions) does.

## Later shelf (addendum, 2026-11-30, issue 16)

The TV's *Later* section answers "where is the video I asked about?" without reopening it. A
caption/transcript job or a cut can take minutes, so the viewer leaves and comes back to one list
of the work still to come. This is a read-only view: it combines the caller's jobs (kinds
`captions`, `transcript`) and the caller's `cut_requests`. No new storage is written and nothing
reaches YouTube or a model. Only the caller's rows are combined; another user's jobs and cuts never
appear. (The `summaries` table and the [Inbox](#inbox-addendum-2026-11-26) are not read here.)

Since UTB-588 (2026-12-24) the shelf has two groups, not three: finished work used to stay in a
`ready` group, so Later, Inbox and Processed showed the same videos. A video is on the shelf only
while some of its requested work is still queued or building; once it is finished the video leaves
the shelf, and finished work is read from the Inbox and Processed.

`GET /v1/shelf?limit=50` (auth required; default 50, 1..200, `400` outside the range) returns one
item per video, in two groups always present in this order:

```json
{"groups":[
  {"state":"waiting","videos":[...]},
  {"state":"processing","videos":[...]}]}
```

A video's group is the furthest its work has got: `processing` when any of its work is running (job
`running`, cut `building`), else `waiting` (job `queued`, cut `waiting` or `needs_transcript`). A
video whose work only failed or was cancelled is not listed. `limit` caps the number of videos
across both groups, taking `waiting` first, then `processing`; within a group the newest change is
first, ties by `video_id`.

Item:

```json
{"video_id":"dQw4w9WgXcQ",
 "title":"...",              // cached metadata title, else the newest job title, else the video id
 "thumbnail":"https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg", // metadata thumbnail_url/thumbnail, else this standard URL
 "duration_s":633.0,         // cached metadata duration; null when unknown
 "state":"waiting|processing",
 "progress":0.4,             // the running job's or cut's progress, 0..1; 0 when nothing is running
 "updated_at":1763900000.0}  // newest change among the item's jobs and cuts
```

The item carries no result flags (the `summary`, `captions`, `cuts` and `research` keys of the
three-group answer are gone) and no result payload; what a video's work produced is read from the
[Inbox](#inbox-addendum-2026-11-26), [Processed](#processed-videos-addendum-2026-11-23) and the
video's own summary, transcript and cut routes. A client that still reads a `ready` group sees it
empty or absent, and one that reads the flags sees none. The TV walks the groups the server sends,
so it shows the change with no TV release.

## Voice control (addendum, 2026-11-26)

Backend half of `ai/VOICE_CONTROL_PLAN.md` (checkpoint 1: consent, history, retention). Everything here is additive and
exists only when the server has `[voice] enabled = true` (default `false`). With it off every route below answers
`404 {"error":"voice is not enabled on this server"}` (after authentication), `GET /v1/me` has `"features":{"voice":false}` and no
other new key, and `/setup.json` is unchanged: a client that predates voice sees nothing different, and one that knows voice
reads `features.voice`.

- `GET /v1/me` (voice on): `features.voice` is `true`, plus `"device":{"id","name"}|null` (the paired device behind the token;
  `null` for a config token or a browser session) and `"voice":{"enabled","listen_mode":"push"|"wake","speak","retention_days"}`.
  `voice.enabled` is that device's own consent (off until switched on). The live server calls it with the device's token and
  may cache it for 60 s, so a switch-off reaches it within a minute.
- `GET /setup.json` (voice on) gains `realtime_url`: `server.public_base_url` + `[voice] realtime_path` (default `/rt`),
  with the scheme of the base address. Clients open the WebSocket on it (`wss`/`ws` equivalents of `https`/`http`).
- `GET /v1/me/voice` -> `{"enabled":true,"retention_days","default_retention_days","consent":{"version":1,"text":[...]},
  "devices":[{"id","device","enabled","listen_mode","speak","consented_at"}]}` (every paired device of the caller, off ones
  included). The consent text is the server's, so every client shows the same words.
- `PUT /v1/me/devices/{id}/voice` `{"enabled"?,"listen_mode"?:"push"|"wake","speak"?,"consent_version"?}` -> the device's
  `{"enabled","listen_mode","speak","consented_at"}`. Switching a device on needs `consent_version` equal to the
  current `consent.version` (`400` otherwise: show the text first). `404` for a device the caller does not own.
- `PUT /v1/me/voice` `{"retention_days"?:0..365,"all_off"?:true}` -> the overview. `all_off` switches every device of the
  caller off (switching one on again asks for consent again). A shorter retention deletes older records at once; `0` keeps nothing.
- `POST /v1/voice/commands` `{"text","tool","args":{},"outcome":"ok|failed|cancelled|refused|clarify|none","marks":{"stt_ms":410}}`
  -> `{"stored":true,"id"}` (`{"stored":false,"id":null}` when retention is 0). The live server files one record when a
  command ends, with the token of the device that spoke; a paired device that has not switched voice on gets `403`. `text` is
  at most `[voice] max_text_chars` (`413`), `args` at most `max_args_bytes`, `marks` at most 16 names of milliseconds. Rate limited
  per user (`commands_per_min`, `429`). No audio is ever part of a record.
- `GET /v1/voice/commands?limit=50` (1..`history_page_max`, `400` outside) -> `{"retention_days","commands":[{"id","at","device_id",
  "device","text","tool","args","outcome","marks"}]}`, newest first, expired records already gone. `DELETE /v1/voice/commands/{id}`
  -> `{"ok":true}` (`404` for an unknown or foreign id); `DELETE /v1/voice/commands` -> `{"deleted":N}`. All of them touch the caller's
  records only.
- Web UI: TVs page, "Voice control" card (a switch per device with the consent text, spoken replies, hands-free, retention, all-off)
  and a "Voice" page (the history, delete one or all). Both appear only when `features.voice` is true.
- Clients: the TV app is the screen and, later, a controller; this checkpoint adds no TV code (it ignores the new keys). The
  extension's row is `voice-control` in the plan's parity matrix.

**What is stored, where it is processed and how voice is turned off** (checkpoint 11, plan section 2.13). Stored: the command
records only — the heard text, the tool, its arguments, the outcome, the timing marks and the timestamps, per device. No audio
is stored anywhere: `POST /v1/speech` answers and forgets, the live server holds an utterance in memory until the engine
answered, writes no file and logs no audio (its statistics carry marks, not sound). Retention is the user's (`retention_days`,
default `[voice] retention_days` = 30, 0 keeps nothing): a job started with the app (`[voice] prune_interval_s`, a day by
default) walks every user's history and drops the expired rows; lowering the retention or choosing 0 deletes at once, and a
record filed by a user who keeps nothing is gone before the request answers. Processed: the gateway's own engines — the TV's
"Describe by voice…" and the phone app post their recording to `POST /v1/speech` (`[speech] alias`); the cloud alias never
receives audio. The platform recogniser (Google's) is a per-device choice of voice control, off by default and labelled as
Google's; it belongs to the checkpoint that delivers the TV microphone (checkpoint 9, #185), and the "Record for evaluation"
switch of the plan belongs to the checkpoint that delivers the recording flow (checkpoint 4, #182) — until then neither
exists and nothing records audio for evaluation. The listening indicator: the phone app shows it in the app and in its
microphone foreground notification; the TV's mic symbol belongs to checkpoint 3 (#183). Voice is turned off three ways, each
reaching the live server within its 60 s identity-cache window: per device (the Devices page switch, or
`PUT /v1/me/devices/{id}/voice`), for every device at once (`PUT /v1/me/voice {"all_off":true}`, after which switching one
on asks for consent again), and for the whole server (`[voice] enabled = false`: every voice route answers 404 and
`/setup.json` has no `realtime_url`). The live server closes a switched-off device's sockets, ends its open utterance at
once (the user's other devices are told `heard failed`, so no indicator stays on) and refuses its next `hello`.

## Playback control (addendum, 2026-12-03, UTB-765)

Plan: `ai/PLAYBACK_CONTROL_PLAN.md` (checkpoint 3: the dry run and the boundaries; checkpoint 4: `say`). Everything here is behind
`[voice] enabled` (default `false`): with it off the routes answer `404 {"error":"voice is not enabled on this server"}` after
authentication, and no other route changes. Auth is the same as the other `/v1/me` routes (the device's own token or a web session; the user's config token too).

**No URL.** The API never accepts an address. The video is the one the device had focused or playing at the moment the owner started
to speak (`onset_ago_ms`, read through `screens.state_at`), or a `video_id` the caller names. A URL in any field is `400`.

- `POST /v1/me/playback/resolve` body (JSON, at most `[playback] resolve_body_max_bytes`, else `413`):
  `{"text": string (required, at most `[playback] text_max_chars`), "video_id"?: 11-char id, "device"?: a paired device id of the caller
  (`404` otherwise), "position_s"?: seconds (overrides the TV's position), "kind"?: "scene"|"intro"|"recap"|"credits"|"sponsor"|"until"|"to"
  (default scene), "hint"?: string, "mode"?: "dry_run"|"execute" (default dry_run), "idempotency_key"?: string (at most 64 chars, echoed),
  "onset_ago_ms"?: number, "onset_source"?: string}`. Any other field is `400`.
  - `dry_run` answers `200`: the Resolution object (below) plus `"mode","heard","video_id"` (null when no video),`"position_s"`,
    `"latency_ms"`. `Cache-Control: no-store`.
  - `execute` answers `409 {"error":"no push channel to the TV exists yet, so only the dry run works. Nothing was skipped.","code":"no_push_channel"}`.
    No channel to the TV exists yet; execute and undo arrive with checkpoint 14.
  - A resolve already running for the same user answers `409 {"error":"...","code":"busy"}`. One at a time per user.
  - The resolve is limited per user by `[voice] commands_per_min` (`429` with `Retry-After`) and answers within `[playback] resolve_timeout_s`
    (8 s): after that the Resolution is `gave_up: true`, `reason_code: "timeout"`, `explanation` "I ran out of time, so nothing was skipped.".
  - No video at speech start: `reason_code: "no_video"`, no action, the explanation says no video is playing.
  - No transcript for the video: `reason_code: "no_text"`, `needs_transcript: true`, and the transcript job is queued through the
    existing job queue with trigger `{"kind":"playback"}`, at most once per video per `[playback] no_text_job_cooldown_s` (600 s).
- `POST /v1/me/playback/say` body (JSON, the same limits as `resolve`): `{"text": string (required, the words that were heard),
  "video_id"?: 11-char id, "device"?: a paired device id of the caller (`404` otherwise), "position_s"?: seconds, "onset_ago_ms"?: number,
  "onset_source"?: string}`. Any other field is `400` — the kind, the mode and the hint are not asked for, and there is no audio yet
  (the existing `POST /v1/speech` path is the audio one). The text is read against the fixed phrase table (`playback/phrases.py`,
  English, Turkish and Dutch, no model):
  - a fixed number of seconds ("skip 2 minutes", "120 saniye atla", "sla 2 minuten over") answers `200` with one `seek` to
    `position + seconds` and **no model call**; `reason_code: "ok"`, `"phrase": "seconds"`. The landing never passes the end of the
    video: it keeps `[playback] end_margin_s` before it (the margin the resolver keeps), read from the stored length of the video when
    the video is not the one on the TV, and the explanation says the video ends there when the end cut the skip short. **A number the
    owner spoke is never asked back**: `needs_confirmation` stays `false` and `question` empty however long the skip is (the
    confirmation rule below is the resolver's, for a jump it worked out itself). No video at speech start: the `no_video` answer above.
  - a kind ("skip this scene", "bu sahneyi atla", "sla de intro over", ...) runs the same dry run as `resolve` with that kind and
    `"phrase"` naming it (`"scene"|"intro"|"recap"|"credits"|"sponsor"`), so the model, the 409s, the limits and the history are the
    resolve ones.
  - anything else answers `200 {"heard","actions":[],"reason_code":"not_a_skip","explanation":"I only know skip phrases here."}` with no
    action, no model call and a history outcome of `none`. A number of seconds over `[playback] say_skip_max_s` (3600), and `0` itself,
    are not a skip.
  The answer is the `resolve` body plus `"phrase"` (left out when nothing was understood). **The TV applies the action itself**: nothing
  is pushed to it (checkpoint 5 of the plan).
- `GET /v1/me/playback/boundaries?video_id=<id>&from_s=<s>&to_s=<s>` (`to_s` after `from_s`, span at most
  `[playback] boundaries_span_max_s`, else `400`) -> `{"video_id","from_s","to_s","reason_code":"ok"|"no_text","cached":bool,"truncated":bool,
  "candidates":[{"time_s","kind":"sentence_gap"|"chapter","strength","detail"}]}`. At most `[playback] boundaries_max` candidates, sorted by time.
  The full list of a video is cached in `playback_boundaries` keyed by a hash of the transcript (text, segments, words, source, caption kind),
  the chapters and the `[playback]` settings; a changed transcript or chapter list recomputes it.

**Resolution object** (the resolver's, `playback/resolver.py`, `to_dict`):
`actions`: `[{"tool":"seek","args":{"to_s"}}]` or `[{"tool":"next_part","args":{}}]` (a cut's part end), or `[]`;
`explanation`: one line for the owner; `confidence`: 0..1 (rounded to 3 places; chapter and no-text answers have fixed values);
`alternatives`: `[{"to_s","why"}]` (at most `[playback] alternatives_max`); `evidence`: `[{"kind","at_s","detail"}]`;
`gave_up`: bool; `reason_code`; `needs_transcript`: bool; `needs_confirmation`: bool with `question` (a skip over
`ask_over_s` or `ask_over_frac` of the video); `show_more_hint`: bool (the "Right = more, Back = undo" case).

**Reason codes:** `ok` (a jump at or above `jump_conf`, or a chapter kind), `no_text`, `no_match` (the description does not match what is
said; nothing jumps), `low_confidence` (below `ask_conf`: jump to the next chapter or `no_text_jump_s` ahead, and say so),
`unparsed` and `model_unavailable` (nothing skipped), `not_supported_yet` (`until`, `to`), `no_video`, `timeout`, `busy`,
`not_a_skip` (`say`: the words are not a skip the table knows).

**Confidence rules** (the resolver's, in order): at or above `jump_conf` (0.7) the chosen candidate is taken; from `ask_conf` (0.4) up to
`jump_conf` the earliest plausible candidate is taken and "Right = more" is offered; below `ask_conf` nothing is guessed. The model answers
a candidate index, never a time.

**Confirmation:** a skip longer than `ask_over_s` (300) or over `ask_over_frac` (15%) of the video sets `needs_confirmation`; the client
asks before it applies the action. This is the resolver's rule, for a jump it worked out itself from a description: a `say` fixed number
of seconds is the number the owner spoke, so it is never asked back.

**Voice history:** every call files one `voice_commands` row (see "Voice control") with `tool: "skip"`, the heard text, `args`
(`kind`, `mode`, `reason`, `video_id`, and `phrase` on a `say` that understood one), the outcome (`ok` | `none` | `clarify` | `failed` | `refused`) and `marks.resolve_ms`. No audio is
involved. Under the user's retention; `retention_days` 0 keeps nothing.

**Clients:** the phone page (dry run only, behind the Settings switch "Show playback tools") and the TV app (its own resolve through the
live server, later). The browser extension can call these three routes later (its parity row is checkpoint 14 of the plan); until then
they are not part of the extension.

## Live server (addendum, 2026-11-27)

The real-time half of `ai/VOICE_CONTROL_PLAN.md` (checkpoint 2): the Go service in `realtime/` (`utubot-rt`). Not the Python backend: its
own process, reached at `realtime_url` from `/setup.json` (`<public base>/rt`). Nothing here exists until the owner deploys it; without
`realtime_url` a client has no voice, and every other feature is unchanged. This checkpoint has no speech engine and no model: `say`
is understood by the phrase matcher only, and `listen` answers "Speech is not available on this server".

Routes (under the path, default `/rt`): `GET /rt/v1/ws` (WebSocket), `GET /rt/v1/health` (`{"ok":true}`, no auth),
`GET /rt/v1/stats` (`Authorization: Bearer <admin token>` from `UTUBOT_RT_ADMIN_TOKEN`; `404` when none is set, `401` otherwise wrong): the last
1,000 commands as `{"count","window","outcomes","hops":{hop:{"n","p50_ms","p90_ms","p99_ms","max_ms"}},"families":{family:{hop:...}}}` with
hops `server`, `push_ack`, `act`, `total`, `queue` and families `player`, `cut`, `captions`, `view`, `navigate`, `ask`, `other`.

Frames are JSON text, every one has `"t"`; unknown types and fields are ignored. Binary frames are audio of an open `listen`. A frame over
64 KiB closes the socket. Sides: D = device, S = server.

- D to S `hello` (first, within 5 s): `{"t":"hello","v":1,"token","roles":["screen"|"controller"],"client","name","tools":[...],"mic","speaker"}`.
  The token is a device token as for the backend (`utb_` prefix, at most 128 characters; anything else is refused as `unauthorized` without asking the
  backend) and rides in the frame. S checks it with `GET /v1/me` and re-checks every 30 s with a 15 s cache, so a revoked device or a voice switch-off
  closes the socket within the 60 s window. `tools` is what a screen can run (names of the plan's tool table); a screen only receives those.
  A browser's `Origin` must match the allow-list (`origins`, host patterns); a native client sends none.
  Protection of the backend's sign-in budget: upgrade attempts are limited per client address (30 a minute; the address is the last entry of
  `X-Forwarded-For`, which the proxy must set), at most 64 sockets may be waiting for their hello, and every `/v1/me` call of the live server carries
  `X-Utubot-Client: realtime` and `X-Utubot-Realtime-Secret: <secret>` (the secret is `UTUBOT_RT_BACKEND_SECRET` on the live server and `UTUBOT_REALTIME_SECRET`
  on the backend, same value) so the backend can count them apart from users' own addresses. **The backend counts a request carrying both in its own, larger
  bucket** (`[security] rate_per_ip_per_min_realtime`, 6000 a minute by default, keyed apart from the `ip:` bucket of the proxy address). The header alone
  grants nothing: without the matching secret a request stays in the users' bucket, and with no secret configured on the backend there is no separate bucket.
  A 429 on it refuses only the live server's own checks, never a user, so a flood of well-formed junk tokens cannot starve the users behind that address.
  A device that cannot be re-checked (backend unreachable or rate limited) keeps its socket for 10 minutes, then closes with `not_verified`.
- S to D `welcome`: `{"t":"welcome","device_id","user","voice":{"enabled","listen_mode","speak","retention_days"},"peers":[{"device_id","name",
  "roles","client","focus"?}],"server_time_ms"}`. `focus` is the screen's last `focus` frame as sent (left out when it is over 8 KiB). Or `error` and close: `unauthorized`,
  `voice_off` (the server's `features.voice` is false, or this device has not switched voice on), `too_many` (8 sockets per user),
  `bad_hello`, `unsupported_version`, `hello_timeout`, `backend_unavailable`, `shutdown` (a hello that arrives while the server stops). A second socket of the
  same device replaces the first: the older one gets `replaced`, which is **terminal**, a client must not reconnect on its own after it (two copies
  of the app would otherwise replace each other forever). After `revoked`, `voice_off`, `not_verified`, `unauthorized` a client reconnects only after the user acts;
  after `shutdown`, `idle_timeout` or a plain close it reconnects with backoff.
- S to D `peers` `{"peers":[...]}` whenever another device joins or leaves, or a screen's video, screen, playing state, cut state or view changes (not its position).
- D (screen) to S `focus`: `{"t":"focus","seq","screen":"player|browse|menu|search|other","video":{"id","title","channel","duration_s"}|null,
  "position_s","playing","rate","cut":{"active","label","part","parts","preset_id"|"request_id"}|null,"captions":{"track"}|null,
  "view":"summary|answer|cuts|none","at_ms"}`. The server keeps the latest per screen (a lower `seq` is ignored) and times it by its own clock (`at_ms` is informational). A screen that has not
  reported for 15 s no longer counts as playing. The understanding stage is given the focus with `playing` aged that way and the position extrapolated
  from the time the frame was received, `playing` and `rate`. Send on change (debounced 300 ms) and every 5 s while playing.
- D (controller) to S `say`: `{"t":"say","id","text","target"?}` (text up to 2,000 characters; `target` pins a screen by device id; a `say` id seen from the same device in the last 2 minutes is ignored, so a frame resent
  after a reconnect does not run twice). `listen`:
  `{"t":"listen","id","state":"start|end|cancel","format","target"?}` followed by binary frames; limits 30 s, 2 MiB, one utterance per
  controller at a time, 20 utterances a minute and 30 minutes a day per user (`error` codes `busy`, `too_long`, `rate_limited`,
  `daily_audio_limit`, `no_listen`). Audio is counted and dropped; the server never writes it anywhere. Elapsed time is charged to the day's audio on every way an utterance ends (end, cancel,
  too long, the server's own 30 s timer, a disconnect), and every device of the user is sent `heard` `failed` when it ends, so no screen keeps its microphone
  indicator on. The limits belong to the user and survive reconnecting. A refused frame answers `error` with one of `not_screen`, `not_controller`,
  `bad_frame` (unknown screen or view, empty text), `too_long`, `rate_limited`, `busy`, `no_listen`, `daily_audio_limit`. A screen too slow to take its queue is closed with `slow_consumer`.
- S to every device of the user `heard`: `{"t":"heard","id","state":"listening|transcribing|understood|failed","text"?,"tool"?,"message"?}`;
  `reply`: `{"t":"reply","id","text","more":false,"speak":false}` (a refusal or failure in words: "The TV is not connected", "Focus a video first");
  `outcome`: `{"t":"outcome","id","command_id"?,"tool","state","message"?}` with `state` one of `ok`, `failed`, `refused`, `timeout`, `expired`,
  `busy`, `cancelled`, `offline`, `none`, `clarify`, `rate_limited` (told to the user, but not filed in the history and not counted in the statistics). `id` is the `say` or `listen` id.
- S to the target screen `command`: `{"t":"command","id","tool","args","origin":{"device_id","kind":"text|voice"},"expires_ms","confirm":{"text","eta_s"?}|null}`.
  `id` is the server's own (`c<n>`), `expires_ms` is a time on the server's clock (`welcome.server_time_ms`, `pong.server_ms`), 10 s after the
  command was made. A command is sent once, never replayed after a reconnect, and a screen must ignore one past `expires_ms` and one it
  already saw. The target is the pinned screen, else the only connected one that lists the tool, else the one that is playing, else the
  one whose focus changed last within 10 minutes; two playing screens and no pin give an `ask` frame.
  The commands of the voice remote (UTB-1657) are `next_episode` — no arguments; the screen that is playing starts the next episode of the
  series and answers `refused` with its own message when there is none — and `search`, whose `args` are `{"query"}` (the term, at most 200
  characters) and `{"source"}` one of `youtube`, `films`, `series`, left out when the words name no row. A screen is sent only a tool it
  listed in its `hello`: one that cannot do it is told so ("… cannot do that") and the command never reaches it.
- D (screen) to S `ack`: `{"t":"ack","id","state":"received|confirm_shown|started|done|failed|refused","message"?,"data"?}`. `received` first
  (within 2 s, or the command is dead and the controller is told "The TV did not answer"), then `done`/`started`/`failed`/`refused` (within
  30 s). A screen handles one command at a time; up to 3 wait behind it (each expiring at 10 s), more are refused as `busy`. The `message` of
  a `failed`/`refused` is shown to the user as the reply.
- S to D `revoke` `{"id","reason"}`: the screen drops that command or its confirmation (no `received` in time, no answer to a confirmation).
- Confirmation is decided by the server from its tool table and the focus (`research`; a `watched` cut; HQ captions of a video over 30
  minutes). The screen shows the text, sends `confirm_shown`, and then the user answers on the TV (the screen acks `started` or `refused`) or by
  voice/another device: `answer` `{"id","option":"yes|no"}` from a controller (or `say` "yes"/"no") is forwarded to the screen as `answer`.
  Unanswered for 15 s the command is cancelled (`revoke`, outcome `cancelled`).
- S to D `ask` `{"id","text","options":[...],"expires_ms"}`: a question (which screen, or a clarifying question of the model), kept 30 s. The answer to a
  clarifying question is read as the user's next command. Any device answers with `answer`
  `{"id","option"}` (an option label) or by saying the option (or "the first"/"the second"); an unrelated utterance drops the question.
- `ping`/`pong`: either side sends `{"t":"ping","ts"}` and the other answers `{"t":"pong","ts"(echoed),"server_ms"}`; a device answers the server's
  ping (every 20 s) with `{"t":"pong","ts":<its clock ms>}`, from which the server keeps the clock offset. A socket silent for 45 s is dropped
  (`idle_timeout`).
- A device whose token is revoked, or whose voice switch is turned off, is closed within the cache window (`revoked`, `voice_off`);
  the close removes the device at once: its open utterance ends (the user's other devices are told `heard failed`) and no audio
  frame of it is accepted afterwards. The server shutting down closes with `shutdown`; clients reconnect with backoff (1 s to 30 s,
  jitter). A backend that cannot be reached does not close sockets: the last good answer stays in use.
- After a command ends the server files one record with `POST /v1/voice/commands` using the speaker's own token (outcome mapped to the
  route's vocabulary, `marks` of `server_ms`, `push_ack_ms`, `act_ms`, `total_ms`, `queue_ms`). Best effort: filing goes through a bounded queue and a record is dropped when it is full, a failure is logged only. The `queue`/`server` hops stop when the frame is queued for the socket's writer, not when it is written.
- Clients: the TV app is the screen (checkpoint 3), the phone page, the phone app and later the extension are controllers. Server only in this
  checkpoint: no client speaks this protocol yet, so the parity matrix row `voice-control` is unchanged.

## Screen state, frame and asks (addendum, UTB-605)

`POST /v1/device/screen` (bearer token, the device's own token). The TV tells the backend what it shows. Body (JSON, at most 64 KiB):
`{"screen":"browse|search|channel|player|film|settings|other","query"?,"at":<seconds since epoch>,"focused"?:{"video_id","title"?,"thumbnail"?},
"visible":[{"video_id","title"?}] (at most 30),"video_id"?,"title"?,"film"?:{"id","name"?,"stream_url"?,"source_kind"?,"source_key"?,"release_key"?,"release_duration_ms"?,"file_name"?,"stream_size"?,"stream_fps"?,"sub_lang"?},"position_s","duration_s","paused"}`.
`position_s`, `duration_s` and `paused` are present only with a player or film. Empty text is left out. Answer `204`; the state is kept
per device, the latest one wins. A failed post is silent: the next change sends the state again.
The film's release facts (`source_kind`, `source_key`, `release_key`, `release_duration_ms`, `file_name`, `stream_size`, `stream_fps`, `sub_lang`) are optional: the TV sends the same facts as the cut routes, an unknown one is left out, and the server ignores them when absent. The stream address stays only in `stream_url`, never a key.
A `source_key` the server can parse (`imdb:tt0111161`, `imdb:tt0944947:S1E2`) is kept in the stored state and fills `imdb`, `season` and `episode` of the film when the TV did not send them (a sent value always wins); a `source_key` it cannot parse is dropped like the other facts, never an error. It is not secret (an IMDb id) and stays in what a client reads.

Film subtitle lines (UTB-1013): a film's `film` object may carry `"subtitles_near":[{"t_s","text"}]`, at most 30 entries in time order. These are the cues of the subtitle track selected on the TV (embedded or from the internet, whatever the player holds) whose start lies in `[position_s - 20, position_s + 5]`. `text` has its markup and `{...}` tags removed, white space collapsed and is cut to 200 characters. The field is omitted when no subtitle track is selected, nothing is loaded yet, or no cue falls in the window. The TV reads the lines from memory on the scheduler thread, never from disk. Not sent for a YouTube video.

Film subtitles near the position (`film.subtitles_near`, UTB-1012): an optional list, at most 40 items, of `{"t_s":<seconds>,"text":<line>}` (text at most 300 characters) that the TV reported for the lines around the paused position. The server keeps the well-formed items and drops the others without refusing the post; an absent or empty list is left out. A research question on a film puts them in the context and in the vision prompt as `Subtitles near the position:` (only the lines inside the vision window: from `[research] vision_transcript_before_s` (20) before the position to `vision_transcript_after_s` (5) after it; a watch-along question keeps only those before it). In the vision prompt the times are relative to the pause (`[-2.4 s] ...`).

Sent on every change (screen, focus, play, pause, seek) after a debounce of about 1 s, with a heartbeat every 30 s while the player runs.
With the device setting `screen.share` off the TV sends one `{"screen":"other"}` and stops. The setting is device scope, default on.
The browser extension sends the same document from its watch, search and channel pages (parity row `screen-share`, not built yet).

## Setup file (`GET /setup.json`)

Public, rate limited like `/v1/health`. The app's "Import setup" fetches it so nothing is typed
but a short address.

```json
{"utubot_setup":1,
 "name":"Family server",
 "backend_url":"https://utubot.example.com",
 "update_url":"https://utubot.example.com/app/update.json",
 "pairing":true,
 "defaults":{"assess":true,"mark_only":false,"answer_in_menu":true,
             "summary_panel":false,"auto_captions":true},
 "prompt_set_urls":["https://example.com/my-prompts.json"]}
```

- `utubot_setup` (required): format version, `1`.
- `backend_url` (required) and `update_url` (optional): `https`, or `http` for private
  addresses only (loopback, RFC1918, link-local, CGNAT/tailnet, `.local`, single-label names). With
  no `update_url` the app never checks for updates. The backend builds both from
  `server.public_base_url`.
- `name`: shown after the import. `pairing`: when true the app opens the 6-digit pairing dialog next.
- `defaults`: the app's switches; missing keys leave the current value. The backend takes
  them from `[setup.defaults]`.
- `prompt_set_urls` (optional): imported after pairing succeeds.

`GET /enroll/<token>` serves the same object plus one extra key, `token`, a device token for the
caller of the one-time link (above). That is the only difference: same `utubot_setup`, `backend_url`,
`update_url`, `pairing`, `defaults` and `prompt_set_urls`. A client that understands `token` stores
it and treats the device as paired; one that does not ignores it and pairs normally.

The app builds the address to fetch from what the user types: a bare host
(`utubot.example.com`, `host:port`) becomes `https://<host>/setup.json` (`http` for a bare private
address, which cannot hold a certificate); a full URL is fetched as typed.

## Web UI endpoints

The phone web UI (`GET /`, static files under `/ui/`) uses the same API as the app. Its additions:

### Sign-in for browsers

- `POST /v1/auth/login` `{"username":"owner","password":"..."}` or `{"token":"utb_..."}` ->
  `{"user":"owner","admin":true,"csrf":"<64 hex>","expires_in_s":2592000}` and `Set-Cookie: utubot_session=...; HttpOnly; SameSite=Lax;
  Path=/; Max-Age=2592000` (`Secure` when the browser reached the server over HTTPS, directly or through a trusted proxy that sends
  `X-Forwarded-Proto: https`). `401 {"error":"invalid username or password"}` (an unknown user and a wrong password are identical),
  `429` with `Retry-After` once the address, the account or the server is locked out after repeated failures, `403` for a
  cross-origin `Origin`.
- `GET /v1/auth/session` -> `{"user","admin","via":"cookie|token","csrf":"..."|null,"has_password":true}`.
  With `[auth] tailscale_identity` on, a safe request (`GET`, `HEAD`, `OPTIONS`) from a loopback peer carrying a mapped
  `Tailscale-User-Login` (Tailscale Serve) creates the session here; `via` is `cookie` and `csrf` is set, as for any other sign-in.
- `POST /v1/auth/logout` -> `{"ok":true}`, ends the session and clears the cookie.
- `PUT /v1/me/password` `{"current_password":"...","new_password":"..."}` -> `{"ok":true,"csrf":"..."|null}`. `current_password` is
  required when a password exists. At least 10 characters. Ends the user's other sessions.
- A session lasts 30 days from the last use. `POST`, `PUT` and `DELETE` authenticated by the cookie must send `X-CSRF-Token` with the
  value from login or `GET /v1/auth/session` (else `403 {"error":"csrf token missing or wrong"}`), and an `Origin` header, when present,
  must name this server. Bearer-token calls need neither.

### Per-user settings

`GET /v1/me/settings` (admins: `GET /v1/users/{name}/settings`):

```json
{"user":"owner","version":3,"updated_at":1700000000.0,
 "settings":{
   "models":{"glance":"llama3.2:3b","summary":"llama3.1:8b","answer":"llama3.1:8b","triage":"llama3.2:3b","analysis":"llama3.1:8b"},
   "prompts":{"default":"builtin/tldr","panel_default":"builtin/glance"},
   "filtering":{"hide_topics":[],"mark_topics":[],"hide_clickbait_above":0.9,"mark_clickbait_above":0.6,
                "hide_low_quality_above":0.9,"mark_low_quality_above":0.65,"mark_inflated_ratio_below":0.35,
                "inflated_min_duration_s":300,"answer_in_label":false,"mark_only":false},
   "summaries":{"language":"en","auto_long":false},
   "transcripts":{"auto_transcribe":"on_open","auto_transcribe_max_minutes":30,"captions_translate_to":"en"},
   "tv":{"summary_delay_ms":1800,"summary_panel":false,"auto_captions":true,"update_checks":true}},
 "overrides":{"models":{"glance":"llama3.2:3b"}},
 "defaults":{ "...": "the same shape: what applies with no override" },
 "choices":{"tasks":["glance","summary","answer","triage","analysis"],"auto_transcribe":["off","on_dwell","on_open"]}}
```

`settings` is what applies (a TV reads this); `overrides` only what the user changed; `defaults` what a reset returns to. The
precedence (override, `[users.policy]`, `[default_policy]`, built-in, then the server setting an unset field follows) is in
[docs/server.md](../docs/server.md#per-user-settings). `version` rises by one on every change, also through `PUT /v1/me/policy` and
the prompt-default calls. `auto_transcribe` is `off`, `on_dwell` or `on_open`; the TV settings are `summary_delay_ms` (0-10000),
`summary_panel`, `auto_captions`, `update_checks`; thresholds are 0-1.01; at most 50 topics of at most 80 characters.

`PUT /v1/me/settings` (admins: `PUT /v1/users/{name}/settings`) takes a partial document and returns the new one:

```json
{"version":3,"allow_unlisted_models":false,
 "settings":{"models":{"summary":"qwen3:14b","glance":null},"filtering":{"hide_topics":["asmr"]},"tv":{"summary_delay_ms":1000}}}
```

`null` removes the user's override of that setting. `version` is required from a browser session (`428
{"error":"send the settings version you loaded with the change","version":3}` without it) and optional for bearer-token callers;
when given and stale the answer is `409 {"error":"settings changed since you loaded them; reload","version":4}` (the write is a
compare-and-set, so of two writers from the same version only one succeeds). Errors are `400 {"error":"..."}` naming the field
(`unknown setting filtering.nope`, `invalid settings: auto_transcribe: Input should be 'off', 'on_dwell' or 'on_open'`). A task model
must appear in `GET /v1/models` unless an admin sends `allow_unlisted_models: true` (`400` with `"unlisted":"<model>"` otherwise; `403`
when a non-admin sends the flag). `PUT /v1/me/policy` answers `403` to a non-admin that sets `models`.

### Web settings (`[settings_sync] enabled`, default off)

Plan: [`ai/WEB_SETTINGS_PLAN.md`](WEB_SETTINGS_PLAN.md). With the switch off every route below answers `404` after authentication,
`GET /v1/me` has no `features.settings_sync` and the settings document has no `values`, so an old client sees nothing new. That `404`
carries `"code":"settings_off"` (every other answer of these routes that fails carries `"code"` too, see **Secrets**): a TV tells the
server's own answer from a gateway's by that code, and only `settings_off`, `secrets_not_set_up` and `no_device` tell it that the server
requires nothing of it. A caller that is no paired TV (a config token) gets `400` with `no_device`, or `no_device_proxy` when its user has a
Real-Debrid proxy: a TV with such a token then plays no film until it is paired. All routes are additive and need a signed-in caller.

- `GET /v1/settings/schema` -> the file `ai/settings/schema.json` (`schema_version`, `groups`, `settings`); `ETag` is the
  `schema_version`. A setting is named only there. Per setting: `key` (`ai.summary_panel`), `group`, `title` (at most 60 characters),
  `description` (at most 160), `type` (`bool`, `int`, `float`, `enum`, `string`, `list`, `model`, `prompt`, `secret`), `default`, the range
  (`min`, `max`, `step`, `presets`, `choices`, `max_items`, `max_len`), `scope` (`user` or `device`), `device_override` (one TV may hold
  its own value), `remote` (`rw`, `ro`, `none`), `confirm`, `clients` (`tv`, `extension`, `web`, `phone`), `since`, `phase`, `store`, `tv_pref`.
  A client sends its schema version and ignores keys it does not know; the server never sends a key with a higher `since`.
- `GET /v1/settings/index?q=<text>` -> `{schema_version, query, results}`: the search over the same schema, every setting by
  `title`, `path` (its group title), `help` (its `description` plus its optional schema `help` field) and `key`. Matching ignores case and accents; every word of `q` must
  match. Each result carries `key`, `title`, `path`, `help`, `group`, `type`, `rank` (`title`, `path`, `help` or `key`: the best field a word
  hit) and `snippet` (the matched text). Results are ranked title, then path, then help, then key, in schema order within a rank, at most 50.
  An empty `q` gives no results. The web Settings page and the phone Settings screen use it; on the web a new setting in the schema is found with no UI edit, while the phone searches its own screen rows and needs a row there for a new phone setting.
- `GET /v1/device/settings?have=<version>&schema=<n>&wait_ms=<ms>` (a paired device's token; a browser session or config token gets `400`) ->
  `{"version":41,"schema_version":2,"settings":{"ai.summary_panel":{"v":true,"rev":39,"from":"user"}}}`, every key this client may see,
  resolved for this device (`from`: `device`, `user`, `default`). `have` is the version the TV has applied; the server records it.
  When `have` equals the current version the answer is `{"version":41,"unchanged":true,"app_channel":3101}` (under 300 bytes). `Cache-Control: no-store`.
  Every answer carries `app_channel`: the newest `versionCode` in the app channel's `update.json` (0 when there is none). A long poll also ends,
  with the full document, when that number changes while it is held, so a TV hears of a new release within its wait (and the poll's step), with no
  extra loop; the TV checks the channel at once only when the number is above its installed `versionCode`.
  **Long poll (schema 2):** with `have` and `wait_ms` (capped by `[settings_sync] long_poll_max_ms`, default 20000) an `unchanged` answer
  is held until the user's settings version differs from `have` or the wait ends; a change answers at once with the full document, and
  the wait ends `unchanged` when nothing moved. Without `have`, or with `wait_ms` 0 or absent, nothing changes. A server older than this
  ignores `wait_ms` and answers at once; a client takes an `unchanged` that came back in under half the wait as "this server does not
  hold requests" and polls on a timer instead.
- `POST /v1/device/settings` `{"schema_version","app_version","applied_version","initial":false,
  "changes":[{"key","value","base_rev"}],"report":{...}}` -> the same document plus `"results":[{"key","outcome"}]` with `outcome`
  `applied`, `superseded`, `invalid` or `not_remote`. At most 200 changes and 64 KiB. A TV change lands as that TV's own value, never as
  the user's (the web page offers "Use for all my TVs"). `base_rev` is the `rev` the TV last saw: equal to the key's current `rev`
  -> applied; different -> `superseded`, the server's value stays (the arrival order decides, never a device clock) and the lost value
  stays in the history. **First sync** (`initial: true`, once per device): each change may carry `"user_set": true` (the value was
  chosen on the TV). For every key the server compares the TV's value with the value it would give; equal -> nothing stored;
  different and `user_set` -> the TV's value becomes this TV's own value (`via: migration`), so the TV keeps what it chose;
  different and not `user_set` (an untouched default) -> checked against `base_rev` like any change, so it never replaces a newer
  web value. A second `initial` is a normal sync, except after an app update that brought new keys (schema 2): the TV then sends
  `"initial": true` with `"from_schema": <the schema it had synced at>` and only the keys newer than that; those keys take its
  own `user_set` values as above (`via: migration`) and every older key stays a normal base-checked sync. `report` keeps at most 20 short scalar entries; a body over 64 KiB is `413`.
- The routes below this one (status, history, a TV's document and `PUT`) are for a browser session or config token: a paired TV's token gets `403`, so a TV cannot read or change its sibling TVs.
- **Schema 2** (per-TV settings): `updates.checks` (user value, a TV may override; `tv_pref` `update_checks`) and the keys of scope
  `device`: `ai.auto_scroll_speed`, `ai.cut_jump`, `updates.interval_minutes`, `updates.development_mode`, `browse.refresh_minutes`.
  They have `since: 2`, so a client that sends `schema=1` never receives them and the web page shows "update the app" for that TV. A key of
  scope `device` has no user-level value: it is not in `GET /v1/me/settings` `values` and a `PUT` of it there is `400`; it is set per TV
  (`PUT /v1/me/devices/{id}/settings`, `400` for a key the TV's reported schema is too old for). The numeric choices (scroll speed,
  update interval, browse refresh) are `enum` keys with number values, the exact set the app accepts; `ai.cut_jump` values are
  `left_right`, `up_down`, `off`.
- **Secrets** (checkpoint 6; the schema's `secret` keys `secrets.films_rd_token` and `secrets.films_addon_url`, `deliver: tv`). Stored in
  `user_secrets`, AES-256-GCM, a fresh nonce per write, the user and the key name as associated data. The master key is 32 random bytes
  (base64) in the environment variable named by `[security] secrets_key_env` (default `UTUBOT_SECRETS_KEY`), never in the config file,
  the database or git. Without it every secret route answers `503 {"error":"secret storage is not set up on this server","code":"secrets_not_set_up"}`
  and nothing is stored; a secret that was written with another master key or does not decrypt answers `503 {"code":"secrets_unreadable"}`.
  The TV lifts its proxy block on `secrets_not_set_up`, `settings_off` and `no_device` only: any other error (a gateway's page, `secrets_unreadable`)
  leaves it blocked and it asks again at the next round.
  `GET /v1/me/secrets` (browser) -> `{"available":bool,"secrets":[{"key":"films_rd_token","set":true,"last4":"4f2a","updated_at",
  "delivered_to":[{"id","device","at"}]}]}` (`last4` is the last 4 characters of a token, only the host of an address);
  `PUT /v1/me/secrets/{name}` `{"value"}` (`400` for a bad value: a token is one word of 8 to 1000 characters, an address is https, or
  http for a private host) and `DELETE` answer for a browser; a device token gets `403`. No route returns a value to a browser.
  `GET /v1/device/secrets?have=<rev>` (a paired TV only; `no-store`) -> `{"rev","secrets":{name:value},"set":[name]}`, or
  `{"rev","unchanged":true,"set":[...]}` when `have` is the current revision; it records that this TV was given them. The settings
  answer carries `"secrets_rev"` (0 without any), and a TV asks only when it changed. `PUT /v1/device/secrets/{name}` `{"value"}` lets a
  TV keep its own value on the server (decision D2: only after its owner agreed on the TV); `409` when the server has one (the server
  wins). A removal on the web removes the value on the next fetch. The audit and the History keep only the words `set` and `cleared`.
  `utubot user secret set <user> <name>` reads the value from stdin; `utubot secrets check` and `utubot secrets rotate
  --new-key-env VAR` print counts only. The revision (`rev` of the device secrets answer and `secrets_rev` of the
  settings answer) is always a non-negative 32-bit integer taken from the user's settings counter; a copy made
  without that counter, or a counter above 2^31-1 (a millisecond clock), is refused by the store and writes nothing.
  The per-user AI provider key (`PUT /v1/me/provider`) uses the same store (name
  `provider.api_key`, never delivered to a TV); at the first start with a master key every clear-text key moves in, the old column is
  blanked after the new row decrypts back to the same value, and the database file is rewritten (`VACUUM`) so no clear copy stays;
  `key_sha256` is unchanged. Without a master key the provider key stays in its column as before.
- **Real-Debrid proxy** (UTB-1228; the secrets `films_rd_proxy_url`, `films_rd_proxy_user`, `films_rd_proxy_password`, same routes and
  delivery as the token). Real-Debrid bans an account used from more than one IP address, so with an address set every Real-Debrid request
  leaves through the owner's home proxy and never direct. The address is `http://host:port`, `socks5://host:port` or `socks5h://host:port`
  (`400` otherwise); the page shows only its host, and nothing of the user and password. Empty (not set) means no proxy. On the TV:
  every request of `UtubotRealDebridClient` (it carries the key), and the player's reading of a film stream: **every** film stream, whatever
  its host is (a Real-Debrid link, an add-on redirect, a CDN host the app has never seen, an address it cannot parse). Only film traffic asks
  (`UtubotRdProxy.Config.routes()` takes no address), so YouTube and the u·tubot backend stay direct. A proxy that is set but does not
  answer, or whose address cannot be read, fails the request with "Real-Debrid proxy unreachable" (stream list, player start, and
  `device.rd_proxy: "unreachable"` plus the event `rd.proxy.unreachable` in the diagnostics report); it never falls back to a direct call.
  On the server: `[cuts.watched] film_rd_proxy_env` names the environment variable (default `UTUBOT_RD_PROXY_URL`) that holds the proxy
  address, with `user:password@` when it needs a login; with it set, every hop of a film download or frame read to a Real-Debrid host goes
  through it, an unreachable proxy fails the job ("Real-Debrid proxy unreachable"), and a malformed address (no scheme, `socks4`, no host)
  fails with "Real-Debrid proxy setting is invalid" — the address, host and user included, never enters that message. The server's own
  downloads use that environment variable, not these three secrets; the u-tubot backend address and YouTube never use it.
  With a proxy set, every hop of a server fetch of a film leaves through it except a host listed in `film_stream_hosts` (the add-on's own
  host included: it may pass the caller's address on to Real-Debrid); `NO_PROXY` in the environment changes nothing. `GET /v1/admin/status`
  also carries `"rd_proxy":{"state":"off"|"invalid"|"reachable"|"unreachable","tv_assignments":N,"devices":[…]}` (`off`: the server's film reads leave directly; `tv_assignments`: how many proxy addresses are kept for users or TVs, a direct marker is none, so `off` next to a count above 0 is a warning; one row per paired TV: `id`, `name`, `user`, `route` (`proxy`|`direct`), `why` (`device marker`, `device value`, `user value`, `nothing set`), `reported_support` (its app sent `rd_proxy_required`), `applied`, `check`); never a value.
  A frame or subtitle read that the proxy refuses records the reason `rd_proxy_unreachable` or `rd_proxy_invalid`.
  The TV's film-length probe (the platform's own HTTP stack) does not run while a proxy is set.
  **Safe by default.** The user's own address is what every TV of the user gets, including one paired again under a new device id: the
  account leaves from one home, so no TV of that user may go direct by accident. A device value (`PUT|DELETE
  /v1/admin/devices/{device_id}/secrets/{name}` for an admin, `{"value"}` in the body, or `utubot device secret set <device_id> <name>` with
  the value on stdin) wins over the user's on that TV alone. The one value that means "this TV goes direct although the user has a proxy"
  is `films_rd_proxy_url` = `direct` kept **for one device id**: the admin route and `utubot device secret set <device_id>
  films_rd_proxy_url --direct` set it, `--clear` (or the admin `DELETE`, or forgetting the device) removes it and the TV is back on the
  user's proxy. `direct` for a user is refused (`400`: it can only be set for one TV), and a marked TV is given no address, user or
  password whatever the user holds. `GET /v1/device/secrets` adds `"films_rd_proxy_required":"1"|"0"` to
  `secrets` ("1" when an address applies to this TV); the `set` list names the device's own values too. The TV stores "required", applies
  it with no prompt and fails closed: with no address held, a required TV, and a paired TV the server has not answered for yet, send no
  Real-Debrid request. While it waits for that first answer the message is "Waiting for the u·tubot server before playing films"; once the
  server has spoken, a proxy that is set but does not answer, or whose address cannot be read, fails the request with the plain "Real-Debrid
  proxy unreachable" (stream list, player start, and `device.rd_proxy: "unreachable"` plus the event `rd.proxy.unreachable` in the
  diagnostics report). It reports `rd_proxy_required`, `rd_proxy_applied` and `rd_proxy_check`
  (`yes`/`no`/`blocked`, `ok`/`failed`/`off`, one request through the proxy to Real-Debrid's time service) in the `report` of its settings post,
  never the address or login; `GET /v1/admin/devices/{device_id}/rd-proxy` shows `required`, `route`, `why`, `reported_support`,
  `delivered_at`, `assigned_to_device` and that report.
- The owner's Stremio auth key (`films_stremio_auth`, set by `POST /v1/films/stremio/login` from the Stremio login) uses the same store but
  is server-side only: it is not in the schema, is never delivered to a TV and never returned by the secret routes. The import runs on the
  server, so the key never leaves it; see [Stremio library import](#stremio-library-import-addendum-2026-11-28-issue-308).
- `GET /v1/me/settings/status` -> `{"version","now","devices":[{"id","device","last_used","syncs","applied_version","applied_at",
  "last_sync_at","schema_version","app_version","migrated","report","overrides":[key],"pending":[key]}]}`; `pending` is every key whose `rev`
  is above the TV's `applied_version` among the keys that TV's schema may see.
- `GET /v1/me/devices/{id}/settings` -> the device document with `device` (state). `PUT /v1/me/devices/{id}/settings`
  `{"version","settings":{key:value|null}}` sets or (`null`) removes a TV's own values; `version` is required (`428`, `409` as for the
  document).
- `GET /v1/me/settings/history?limit=50&key=&device=` -> `{"entries":[{"id","at","key","title","device_id","device","old","new","by","via",
  "actor","outcome"}]}`, newest first; `via` is `web`, `tv`, `admin`, `migration`, `extension` or `cli` (a secret stored with `utubot user secret set` on the server); `outcome` is `applied` or `superseded`. `title` is the
  schema title of the key; a secret kept for one TV reads as its schema title and the TV's name (`Real-Debrid proxy address (Her TV)`),
  never the bare device id. Kept 180 days
  and 5,000 entries per user.
- `PUT /v1/me/settings` also takes the schema's dotted keys (`{"settings":{"ai.assess":false}}`, `null` resets) beside the old
  sections, and `GET` adds `values` (`{key:{"v","rev","from"}}` for every user-level key). `rev` is the settings `version` at which the
  key last changed; the version still rises by one on every change.
- Known value mismatch, decided: `ai.panel_delay_ms` (server `tv.summary_delay_ms`) now defaults to 1800 ms (the TV's value), range
  0-10000. `ai.mark_only` is one key backed by `filtering.mark_only`: today only the TV acts on it (hide or mark a card); the server
  never reads it when it answers, and `/setup.json` only carries the starting value.

### Models

- `GET /v1/models` -> `{"fetched_at":1700000000.0,"cache_ttl_s":300,"refreshed":false,"providers":[{"name":"local","default":true,
  "key":"configured|missing|not needed","ok":true,"error":null,"stale":false,"fetched_at":1700000000.0,"added":["qwen3:14b"],
  "models":[{"id":"qwen3:14b","value":"qwen3:14b","new":true}]}]}`. Each provider's `/models` is cached for 5 minutes. `value` is
  what a task takes (`provider:id` for a provider other than the default). `new` marks models that appeared since the previous list
  (for 3 days); `added` those found by the latest fetch. A provider that fails is `ok:false` with a short `error` (and `stale:true`
  while an older list is kept). Admins also get `base_url` (no credentials). API keys are never returned.
- `POST /v1/models/refresh` fetches again now (at most every 10 s; `refreshed:false` when it was too soon).

The server re-fetches the provider lists on an interval (`[models] refresh_interval_s`, 3600 s by default; `0` disables it) so a model a provider starts serving shows up in `GET /v1/models` without a restart. A summary request that names no model uses the owner's default summary model (`[models] default_summary_model`, a bare model or `provider:model`) when set, else the `[llm.summary].model` from config.toml; a per-prompt or per-user model always wins.

### Status and updates

- `GET /v1/status` -> `{"version","uptime_s","youtube":{"state":"closed|half_open|open","healthy":true,"cooldown_remaining_s":0,
  "background_waiting":0,"classes":{"captions|metadata|media":{"state":"closed|half_open|open","cooldown_remaining_s":0,"strikes":0}}},
  "asr":{"engines":[{"name","kind","model","enabled","healthy","unhealthy_for_s","languages","priority","max_parallel","background_only","word_times"}]},"usage":{"day":"2026-11-12","llm":{"calls","errors","prompt_tokens","completion_tokens"},
  "transcripts":{"youtube_captions","asr"},"analyses":{"used","cap"}},"jobs":{"waiting","processing","failed"}}` (counts of the caller's jobs; usage
  is for the current UTC day). `youtube.state`, `healthy` and `cooldown_remaining_s` summarise the three endpoint classes (open if any is open, the longest
  cooldown); `classes` has each one, because a limit on one does not stop the others. Engine entries never carry URLs or keys.
- `GET /v1/updates` -> `{"channel":{"published":true,"version_name","version_code","changelog","files":{"arm64-v8a":{"file","size"}},
  "published_at"},"github":{"configured":true,"repo","checked_at","latest":{"tag","version","published_at","url"}|"error":"..."},
  "behind":true,"last_sync":{"checked_at","status","version_name","error"}|null,"update_url"}`. `last_sync` is the last real
  `utubot app sync-release` run (`sync-github` is its alias). `POST /v1/updates/refresh` asks GitHub again (cached otherwise for 10 minutes).
  The sync reads the forge chosen by `[app] forge` / `UTUBOT_FORGE` (`github` default, or `forgejo` with `forgejo_url`); this status
  route still reads GitHub only, and no wire field changes with the forge. GitHub calls carry only `[app] github_token_env`
  (never `UTUBOT_FORGE_TOKEN`); a Forgejo token goes only to the Forgejo scheme, host and port. GitHub check runs are read 100 per page across every page, so a failed run past the first 30 is seen. Forge code: `src/utubot/forge.py`.
  CLI: `utubot app ci-state --sha <sha> [--repo OWNER/NAME] [--forge github|forgejo]` prints `success|pending|failure` and exits
  `0|2|1` (unreachable forge `75`, configuration error `1`) for the deploy script.
- `GET /v1/admin/services[?refresh=true]` (admin only) -> `{"checked_at":<epoch s>,"services":[{"id","group","label","host","state",
  "detail","latency_ms","checked_at"}],"continue_behind":[{"user","device_id","device","age_ms","missed"}]}`: one entry per external dependency the config names — `llm:<name>` (group `models`, its
  `/models`), `asr:<name>` (`speech`, an openai-kind engine's origin), `research:search|browser|gateway|tts` (`research`),
  `films:subtitles:<n>`, `films:meta`, `films:ratings` (`[films.ratings] url`), `films:stremio` (`[films.stremio] datastore_url`,
  one row for the Stremio endpoints) and `app:forge` (only when `[app] forgejo_url` is set) — plus `youtube` (`group "youtube"`, no probe: `state` follows the circuit
  breaker, `detail` is "no probe, circuit breaker state", `latency_ms` null). `host` is `hostname[:port]` only (no scheme, userinfo,
  path or query; an IPv6 host is bracketed), `state` is `up|down` (an answer below 500 is `up`; a 5xx, a timeout or a refusal is `down`) and `detail` is
  `HTTP <code>`, `timed out`, `refused` or `error` — never an exception text or a url. A snapshot is cached `[services] cache_ttl_s`
  (30 s; `0` disables it) and `?refresh=true` probes again at once; each probe waits `[services] timeout_s` (3 s) and reads at most
  `[services] max_bytes` (8 KiB) of the answer, which it drops — only the status counts. The probes send no
  credentials and follow no redirect, and no key or url is ever returned. Code: `src/utubot/services.py`.

- `GET /v1/changelog?kind=app|backend&limit=50` (any signed-in user; `kind` defaults to `backend`) -> `{"kind","current":"<backend version>"|null,
  "entries":[{"kind","version","at":<epoch s>,"commit":"<sha>"|"","changes":[{"group":"features|fixes|other","text","pr":<number>|null,"task":"<KEY>"|null,"pr_url":"<url>"|null}]}]}`,
  newest first. A sourced row (a release whose `release.json` lists `changelog_sources`) always carries `task` and
  `pr_url`, null when the release does not know them, so it is told from an unsourced row (unsourced and older rows carry neither). `backend` entries are deploys: written at server start when the running commit differs from the last recorded
  one (never twice for a restart), `changes` are the merged first-parent commit subjects between the two commits in plain words
  (`type/scope: summary (#n)` becomes "Scope: summary" under New or Fixed; docs, test, chore, ci and refactor commits are left out). `app` entries are
  the app releases the release sync saw: `version` is the app version name, `at` its GitHub release time, `changes` the lines of
  its `release.json` changelog as their authors wrote them (older releases: the bullets of the release body), each under its own
  group (`New:`/`Fixed:`/`Changed:` become features/fixes/other; a line without a known group is `other`).
  The TV shows both lists on one page under Settings, Updates, What's new: every app version newest first with Installed now and Not installed yet, then the server deploys (no QR code); the request uses `limit=200`; the web UI shows them under Updates.

### Crash reports and player logs (addendum, 2026-11-28, issue 301)

- `POST /v1/device/reports` (paired TV token only; a config token or browser session is refused with 400), body gzip (`Content-Encoding:
  gzip`) or plain JSON, at most `[reports] max_report_bytes` (default 2 MiB, also once unpacked, 413 past it) -> `{"id":"<n>"}`.
- The report is a JSON object: `{"schema":1,"app":{"version","code","flavor"},"device":{"model","sdk"},"failures":[...],"events":["MM-dd
  HH:mm:ss.SSS name detail",...]}`. `failures` are the TV's player failure records (kinds `crash`, `anr`, `*_error`, `stall`...; a crash holds
  its stack, the screen and the last 60 events) and `events` the player event log (open stream, format, decoder, state, seek, track changes,
  errors, Back, activity lifecycle). The TV redacts before it sends: URL queries and user info, opaque path segments (Real-Debrid tokens
  sit in an add-on address), values after token/key/secret/password/authorization, bearer and device tokens, the token and add-on
  address the TV holds, the Real-Debrid proxy's host and any login its address carries (masked at any length), IP and email addresses. The
  server stores the report as it came and never logs its content.
- The report has an extra object `captions`: `{"uploads","failures","no_tracks"}`, counts since the app started: caption uploads the
  backend kept (answered), failed upload attempts, and videos the player listed no caption track for (reported with `none`). Counters only.
- A caption upload that fails is retried in the same playback after 2 s and 4 s (three attempts in all); the video is then left for the next play.
- Stored in `device_reports` per user and device (name, app version, crash, ANR and error counts), kept `[reports] keep_days` (30) and at
  most `max_bytes_per_user` (50 MiB, oldest first). CLI: `utubot reports list [--user U] [--limit N]`, `utubot reports show ID`.
- `GET /v1/status` also has `"reports":{"days":7,"reports","crashes","anrs"}` (the whole server for an admin, else the caller's own).
- The TV sends (`ReportUploader`) only while nothing plays: a minute after the app starts, 30 s after the player closes and every 6 hours,
  with a doubling wait (1 min up to 1 h) after a failure; what the server confirmed is deleted on the TV. Clients: TV only; the browser
  extension has no player to log (`ai/BROWSER_EXTENSION_PLAN.md`, parity matrix).

### Phone wake word counters and bridge (addendum, 2026-12-02, UTB-650)

- The phone app (`phone/`, paired device token) sends the same `POST /v1/device/reports` with an extra object `wake`:
  `{"phrase","model_version","sensitivity","listening_s","triggers","false_triggers","overruns","barge_in_triggers","barge_in_false_triggers","period_start_ms","period_end_ms"}`
  next to the usual `schema`, `app` (`flavor` `phone`), `device`, `failures` (empty) and `events` (empty). Counters only, no audio and no
  text. A trigger is false when its prompt was cancelled, its transcript was empty, or (wake-started prompts only, at least 4 words) it repeated what the app had just said. A wake word heard while the app was speaking is a barge-in: counted in `barge_in_triggers` and `barge_in_false_triggers`, never in the per-listening-hour numbers. The phone
  sends at the start of the voice service and every 6 hours, and keeps what the server did not confirm. The server stores the report as it came.
- Native bridge `UtubotNative` (server origin only) gains `wakePhrase()` (the active phrase, empty without a wake word) and `spoke(text)`
  (the text of the page's own audio, so the phone drops a transcript that repeats it). The page may define `utubotPhone.setDuck(on)`
  (lower or restore its audio while the phone listens for the wake word through it); the phone calls it only if it exists.
  The page's wake label reads `wakePhrase()` when present and keeps its generic text otherwise.
- Clients: phone only. The TV has no wake word and the extension has no microphone loop; not an AI feature of either.

### Phone wake word diagnostics and input (addendum, 2026-12-02, UTB-675)

- Phone only, on device: no wire change. Thresholds per level are `low 0.6`, `medium 0.4`, `high 0.25` in the model's meta file;
  the sliders change the live detector (sensitivity and gain) while dragged and are saved on release, without a restart. The Settings
  screen shows `Wake word diagnostics: rms, peak, best score` at 2 Hz while open and resumed; the best score is held for 3 s after it is
  reached so a short flash stays readable. With the wake word off or no detector loaded it shows `Wake word off` and the screen does not
  tick. The log (tag `UtubotVoice`) gets one `wake levels (5 s)` line every 5 s (only with a detector), naming the honoured source and the
  gain. Levels are raw PCM16, before the input gain; the score is the wake word's best score in the window.
- Input: the models take the PCM16 values as float32 on the int16 scale (not divided by 32768). A user gain (0.5x to 4x, default
  1x, clamped to the PCM16 range) is applied to those values before the detector. A hidden microphone source (`VoiceRecognition`
  default, `Mic`, `Unprocessed`) is read by the capture on the next start and logged; its picker shows in debug builds only. A source the
  device refuses falls back to `VoiceRecognition`, logs it, and the stored value is reset to the source that opened (the reset is a
  single write of the source only, so a failed write is logged and does not stop the listening).
- Settings: "Back" (not "Back without saving"): the sliders are saved as they are moved, the other fields on "Save". The Settings
  line's first reading starts from the last tick (the window is not the whole session). The log line reads the live gain of the detector.
- Clients: phone only (the TV has no wake word, the extension has no microphone loop); not an AI feature of either.

### Prompt timeout and spoken-answer level (addendum, 2026-12-03, UTB-760)

- Phone app only (the TV has no microphone; the extension has no phone app): not an AI feature of either.
- Prompt timeout: `VoiceSettings.promptTimeoutS`, 0 to 300 s, default 0 = off (the recording ends only by a tap, the wake phrase
  again, a cancel or the cap). Stored as `prompt_timeout_s`; a stored 15 (the old default) is read as not set until the setting is
  saved once (`prompt_timeout_set`), so existing installs get off. A value above 0 ends a tap-started recording as if tapped
  (`EndReason.TIMEOUT`) and a wake-started one as a draft the page sends or cancels. The cap `max_record_s` (240 s, the upload
  limit) wins when smaller. The green timer shows `mm:ss / mm:ss` (elapsed / limit) while a timeout is on. Settings: a slider with
  "Off" at 0 and "<n> s" otherwise, help "Stop and send after this many seconds of recording. Off means you stop it yourself."
- Spoken answers: `spoken_detail` (`off`, `short`, `medium`, `full`; default `medium`), replacing the `read_aloud` switch. Migrated
  from `read_aloud` (true = medium, false = off) when `spoken_detail` is not stored. Settings shows the selector with one-line
  explanations: Short the direct answer, Medium the answer and the key facts, Full the whole answer. The task stores the short line
  plus the three levels; the task view (`GET /v1/me/research/{id}`) returns `answer.spoken` as the text of the level the task was
  asked with (`off` reads as medium), and the levels themselves are never sent. `GET /v1/me/research` (history) and the session tree
  keep the short line; an answer stored before the levels read as their short line.
- Wire: the phone page sends `spoken_detail` in every `POST /v1/me/research` body next to `question` and `mode`. The shell gives the
  level to the page with `window.utubotPhone.setSpokenDetail(level)` (on load and on change); a level that arrives before the page
  is ready is kept and delivered when it is, and one that is not a level keeps the last known one, so the page never falls back to
  `medium` on a garbled or late message. The page reads `?spoken=<level>` of its own address on load too, so it knows the level from
  the first moment; the shell puts the level there on every load and reloads the page when it changes (UTB-1121-5). With `off` the
  page speaks nothing: the answer shows as text under a "Listen to the answer" button that reads it in the phone's own voice once, on
  the owner's tap, and the phone's own text-to-speech fallback is silent too. The server reads the level too: `off` makes no voice at
  all, for a fresh answer and for a cached one ("Phone research", Server speech); a level it does not know is 400, and a body without
  the field is `medium`.
- Tests: `phone/app/src/test/.../voice/PromptTimeoutTest.kt` (clamp, label, migration, read_aloud mapping), `PromptRecorderTest`
  and `VoiceLoopTest` (timeout for tap and wake starts, 0 never ends, cap wins), `ai-backend/tests/js/phone.test.mjs` (level values, body, bridge),
  `ai-backend/tests/js/phone-off.test.mjs` (the manual player of a finished answer with the level off),
  `ai-backend/tests/test_research_reply.py` (the level off makes no voice, a cached answer with it off, an unknown level is 400).

### Screen state, frame and asks (addendum, 2026-12-01, issue 425 part A)

What the owner's TV shows, a picture of it and questions about it. Settings in `[screens]` (`docs/server.md`). Built in
`src/utubot/screens.py`.

- `POST /v1/device/screen` (paired TV token only; a browser session or config token is refused with 400) with the screen as JSON:
  `screen` one of `browse|search|channel|player|film|settings|other|away` (required), `title`, `video_id`, `film` `{id,name,stream_url}` (optional release facts as in "Screen state" above),
  `position_s`, `duration_s`, `paused`, `focused` `{video_id,title,thumbnail}`, `query`, `visible` (at most 30 `{video_id,title}`),
  `at`, and `next` `{video_id,title}` (optional: what comes next; the TV app sets it. An object with neither field is dropped,
  a value that is not an object is 400 like the other fields; a client shows nothing when it is missing). Unknown keys are dropped;
  `section`, `row`, `rows`, `filter` and `detail` are described below; a bad value is 400. Above `[screens] max_state_bytes` (32 KiB) it is 413. Answers 204.
  The latest state per device is one row (overwritten). The history keeps full rows per device, bounded by age (`history_keep_s`, 2 h)
  and bytes (`history_keep_bytes`, 8 MiB), never by count (F1a, below).
- `/v1/me/screen*` accept a user token, a browser session or the user's own paired device token (same user only: a device sees
  its owner's data and never another user's). `position_s`, `duration_s` and `at` must be finite numbers from 0 to 10^10, else 400.
- `GET /v1/me/screen?device=&have=<rev>&wait_ms=<=25000` (user token or browser session) -> `{"rev","device","age_s","state"}` for the
  user's most recent TV, or the named one of theirs (404 for a device that is not theirs). Long poll: held until `rev` differs from
  `have` or the wait ends (the answer is then the same rev). `{"state":null}` when nothing was reported. `no-store`.
  When the stored `state` has no `next` and the screen is a film episode, the reply's `state` carries a derived `next`
  `{"season","episode"}` of the episode after the one in `film`, from the kept episode list (`screen_next.py`, the same lookup as the
  research context); it is added at read time, never stored, and `rev` and the long poll do not change. A stored `next` from the TV is
  returned as it is. A client shows nothing when `next` is missing.
- `GET /v1/me/screen/frame?device=` -> a JPEG of what is on screen, `Cache-Control: max-age=5`:
  - `player` with a `video_id`: the stream address through yt-dlp (`YoutubeGate.run`, class `media`, paced like every YouTube request),
    one frame at `position_s` rounded down to 5 s, scaled to `[screens] frame_width` (1280) px by ffmpeg.
  - `film` with a `stream_url`: one frame at `position_s` rounded down to 5 s (a research question on a film takes it at the exact
    position instead: see "Film frames at the exact onset" below), taken by ffmpeg that SEEKS the film over HTTP range
    requests and never downloads it. The server starts a loopback proxy (`FilmSeekProxy`, `127.0.0.1`, a random path per grab);
    ffmpeg reads `-ss <position>` from it. Each range ffmpeg asks for is one request of the film download's guarded client (the
    address pinned, every redirect hop checked, the host rule `[cuts.watched] film_stream_hosts`, the public-address rule otherwise).
    The proxy forwards only the range ffmpeg asked for (`206`); an origin that ignores the range (`200`) is refused, so a seek never
    silently reads from byte 0. A playlist (HLS or DASH, by path, content type) is refused (404). ffmpeg gets
    `-protocol_whitelist http,tcp -format_whitelist mov,matroska,mpegts,avi`, so it can open nothing but the proxy. The JPEG is capped at
    `[screens] frame_max_bytes` (8 MiB). The frame is cached per film (its `film.id`, or the address when the id is missing, so a
    re-signed address of the same film shares it) and 5 s bucket. One frame is given up after `frame_total_timeout_s` (180 s).
    Subtitle sync (checkpoint 3, `subsync_audio.py`): `FilmSeekProxy(max_bytes=...)` caps the film bytes one proxy may pass on; the
    default is none (frames unchanged). When the cap is spent the proxy stops the read and records `reason` `budget`; a client
    disconnect (ffmpeg dropping a seek) is never an origin failure and never sets a reason. `plan_windows` gives the sample windows of
    a film (4 at 10/35/60/85 % under an hour, 6 at 8/24/40/56/72/88 % from an hour; 90 s shrunk by the 2 GiB budget to 40..90 s);
    `extract_window` cuts one into a 16 kHz mono WAV (centre channel for 6+ channels, else downmix; `aresample=first_pts=0` on both
    chains so a late-starting audio stream starts at the window's zero). The WAV's frames are counted: fewer than 90 % of the planned
    length raises `AudioWindowTruncated` (`reason` `budget` when the byte cap was spent, else `short`; `seconds` is what arrived);
    an empty window is truncated with 0 seconds. Other failures raise `AudioWindowError`.
    `extract_window` deletes the target before ffmpeg runs, so a WAV left by an earlier cut is never returned as success. The
    spent cap is recorded before the chunk that uses it is written, so a client that drops on that chunk still gets `budget`.
    Every request the proxy makes to the film host carries browser headers (`User-Agent` as the research fetches, `Accept: */*`,
    `Accept-Language`) and the `Range` ffmpeg asked for; the TV's own headers and no cookie are never forwarded (`browser_headers.py`).
    When the origin's answer is not the expected one, the grab records one reason code on the frame error (`FrameUnavailable.reason`),
    logged once per grab with the host name only (never a path or an address):
    `origin_403` (the host answered 403), `origin_not_range` (200 to a range request), `origin_timeout` (the host did not answer
    in time), `origin_refused_host` (the address was refused by the host rule or the public-address rule, or the connection failed),
    `not_media` (a playlist or a non-media content type).
    A seek that fails, a missing ffmpeg, a refused origin or a frame over the cap: 404 `the frame could not be grabbed`; the research
    vision step then says `The picture of the film could not be taken (the film host refused the request)` when a reason code is known
    and `The picture of the film could not be taken` otherwise, for a film (see below) and `No picture of the screen is available` otherwise.
  - any other screen with a `focused.video_id`: that card's YouTube thumbnail.
  - anything else, or a frame that cannot be grabbed: 404 with a fixed reason. Offline: 404.
  Frames are cached by source and position bucket, least recently used first, in at most `frame_cache_mb` (64) MB; a hit runs no
  ffmpeg and no yt-dlp. Concurrent misses of one key share one run, and at most `frame_max_concurrent` (2) ffmpeg runs go at once;
  the YouTube gate is held only for the stream lookup.
- `POST /v1/me/screen/ask` `{"question","device"?}` -> `202 {"id","status":"queued"}`. The screen state the owner's latest TV reported
  is stored with the question before any work. An empty question means "What am I seeing?" (what is on screen, who or what, and one
  useful fact). Longer than `ask_max_question_chars` (1000) is 400; no TV reported is 404.
- The worker answers each queued ask (`ask_workers`, 1), with the user's own upstream bound as for other calls, at most `ask_timeout_s`:
  - a video on screen: the video ask path (`ContentService.ask`, the transcript and the answer model), with the position and the
    title added to the question;
  - any other screen: the summary model with the screen JSON as context.
  The answer is plain Markdown, cut to `ask_max_chars`, and ends with a link to the picture of the ask (`[Frame](/v1/me/screen/asks/{id}/frame)`)
  when the screen has a picture and it could be taken. That picture is grabbed at the ask's own exact position and stored with the ask
  (`screen_asks.frame`), so the link keeps showing what the TV showed when the ask was answered, also days later; when no picture could be
  taken the answer has no `[Frame]` line and `frame_url` is null. States: `queued|working|done|failed`, with `error` on a failure (a fixed,
  public message).
- `GET /v1/me/screen/asks?limit=<=100&after=<id>` -> `{"asks":[...]}` newest first; `after` is the id of the last one seen.
  `GET /v1/me/screen/asks/{id}` -> one ask: `id`, `status`, `question`, `answer`, `error`, `frame_url`, `device`, `created_at`,
  `updated_at` (never the picture itself). An ask of another user is 404.
  `GET /v1/me/screen/asks/{id}/frame` -> the JPEG stored with that ask, `Cache-Control: private, max-age=86400`; an ask of another user or
  one without a stored picture is 404 `no frame`. `GET /v1/me/screen/frame` is unchanged: it is the live frame of a device's latest state.
- Restart: every ask left `working` is queued again at start (this process is the only worker) (their answer and picture are cleared). Asks
  finished for longer than `ask_keep_days` (7) are deleted at start.
- Tables `screen_state`, `screen_history`, `screen_asks` (additive; see `db.py`). Clients: TV and phone; see "Clients".

### Screen at speech start (addendum, 2026-12-02, F1a of `ai/LONG_LISTEN_PLAN.md`)

An answer is about what the TV showed when the owner started to talk, not when the transcript came back. No wall clock is compared
between devices: each device sends elapsed offsets and the server uses its own clock only.

- TV, new optional fields of `POST /v1/device/screen` (finite numbers, else 400; an age over 600000 is clamped to it, never refused): `changed_ago_ms` (0 to 600000: the age of the first
  change that was not sent yet, on the TV's monotonic clock; a heartbeat sends the age of the last change), `sampled_ago_ms` (0 to
  600000: the age of the playback read, only with a playing video or film), `speed` (0.1 to 4, `PlayerEngine.getSpeed()`) and the screen
  kind `away` (the app is not in front; sent once, no heartbeat until it is back). `at` stays a log value and is never used for
  ordering. A TV without the fields counts as `changed_ago_ms` 1000 and `sampled_ago_ms` 0. The two ages are stored as
  `screen_history.changed_at` and `sampled_at` (`received_at` minus the age); they are not part of the stored state.
- TV timing: a send is armed 1 s after a change and forced at most 3 s after the first unsent change, even when changes keep arriving.
  A heartbeat runs on every screen: 30 s in the player, 60 s elsewhere; none runs while the screen is `away`. The `away` report is sent only
  when no activity came to the front within 1 s of the last one pausing, and it keeps the player's facts.
- Phone, `POST /v1/me/research`, `POST /v1/me/screen/ask` and `POST /v1/me/watch/ask` take optional `onset_ago_ms` (0 to 600000: when
  the speech or typing started, before this request) and, on research and screen asks, `onset_source` (`wake|tap|typed|page|voice`). Research also takes `snapshot_of` (a task id of the same user): the new task copies that
  task's stored screen and onset ("Try again"); an unknown id is 404.
  A missing, negative, over-range or non-numeric value is ignored (the latest state is used as before; never an error).
  `onset_at = now - onset_ago_ms/1000 - [screens] one_way_delay_s` (0.05).
- Resolver `ScreenStore.state_at(user, device, t)`: the newest change time `<= t + resolve_slack_s` (0.75), rows from the
  future ignored; among the rows of that unchanged stretch (change times within `same_change_s` 0.5, the heartbeats) the report sampled
  closest to `t` is used (the last at or before it, else the first after). `kind` is `exact`, `stale` (the newest report seen by `t` is older than `stale_s` 150, or the row is `away`),
  `latest` (nothing was known at `t`, the latest state stands in) or `none` (nothing reported at all: no onset state, latest as before).
  A playing, unpaused `player` or `film` row has `position_s` moved to `t` by `(t - sampled_at) * speed`, within 0 and `duration_s`
  (a pause or seek is a later row, so nothing is moved across it). It is never moved past the last report seen plus `heartbeat_s` (60).
  The history is pruned by age at start and every `prune_interval_s` (600), so a quiet TV loses its rows too; the byte bound counts the
  body text only.
- Research: the task stores the resolved state as its `screen`, with `_onset` `{source, onset_at, kind, age_s, extrapolated_s, device}`
  and the columns `onset_at`, `onset_source`; the session join, the cache key, the frame (`vision`) and the model context use that state
  ("At the moment you started speaking: ..." plus a note for `stale` and `latest`). A task never re-reads the history.
- Watch-along: the question's stored `position_s` is the video position at onset when the TV showed that video then, and the prompt
  says when it was spoken; the session's own position is untouched.
- Task view and session tree nodes gain `about`: `{text, kind, onset_at, position_s, device}` or `null` (never a guess), `text` one line:
  `Video "<title>" at 12:03`, `Film "<name>" at 1:12:40`, `(paused)`, else `Browse - focused: <card> (<n> cards visible)`.
- Page (`phone/`): onset from the native `UtubotNative.lastOnsetAgoMs()` when the shell has it (also `ask(text, mode, meta)` with
  `meta.onset_ago_ms`), else the page's own mark: the mic tap, the change to `recording`, or the first typed character (only for a question sent from the field, at most 60 s old and not after a 30 s pause). The answer shows
  `About: <text>`. Also: `UtubotNative.wakePhrase()` names the wake phrase in the label; `utubotPhone.setDuck(level)` sets the volume of
  the answer and the watch-along audio (1 restores); `UtubotNative.spoke(text)` is called with the spoken text when the page starts audio
  (the shell's echo filter).
- Clients: the phone and the TV app. The browser extension has no TV screen and no phone microphone: not applicable.

### Which TV the phone follows (addendum, 2026-12-02)

A user can have several paired TVs (another room, a second TV). The server keeps one screen state per device; without a `device` it answers for
the TV it ranks first: one that is active and in the app, then playing, then the one whose screen changed last (a heartbeat does not count as
a change), then the TV the client already follows. The phone page lets the owner pick one. Screens are per user: another person's
TV is never in this user's list, and a device of another user is 404 on every call that takes `device`.

- `GET /v1/me/screen/tvs` (user token or browser session) -> `{"tvs":[{"device","name","age_s","changed_age_s","active","screen","title"}]}`, newest report first
  (`no-store`). Only this user's devices that reported a screen are listed (a paired TV that never reported, or a revoked one, is not).
  - `device`: the device id to send as `device`. `name`: the device's pairing name.
  - `age_s`: seconds since its last report, on the server clock (one decimal).
  - `changed_age_s`: seconds since its screen last changed (a heartbeat is not a change), on the server clock (one decimal);
    equal to `age_s` on a row that predates the change column. The phone ranks the live TVs by it (a playing one first) to predict Auto.
  - `active`: `age_s <= 2 x [screens] heartbeat_s` (120 s with the default 60) and the screen is not `away`.
  - `screen`: the screen kind of its latest state. `title`: one short line of what it shows, at most 80 characters: the video title, the film name,
    `Search: <query>`, the channel title, else `Menu` (browse), `Search`, `Channel`, `Settings`, `In the app` (other), `Not in the app` (away).
- Calls that take a device: `GET /v1/me/screen?device=`, `GET /v1/me/screen/frame?device=`, `POST /v1/me/screen/ask {"device"}`,
  `POST /v1/me/research {"device"}` and `POST /v1/me/watch {"device"}`. With no `device` the screen poll answers for the TV Auto follows (the
  ranking above, re-read on every answer of the long poll); the other calls answer for the most recent report. `GET /v1/me/screen/asks` lists the
  user's asks of every TV (each names its `device`) and takes none.
- Phone page (`phone/`): the "Now on TV" strip shows a button with the followed TV's name and a chevron; it opens a list (`aria-expanded`, `ul`/`li`,
  Escape and arrow keys) with "Auto (most recently active)" and each TV with what it shows and how fresh it is (`playing now`, `on now`, `idle 5 min`,
  `off for 2 h`). One TV (or none) hides the chevron and the list. The choice is a device id in `localStorage` (`utubot_phone_tv`; a missing or
  throwing storage means the choice lasts for the visit); Auto removes it and is the default. A choice applies at once: the screen poll restarts for
  the new device and every call above sends it. Under Auto the page sends no `device` at all (the poll, the frame, research and the watch-along
  start) and the strip names the TV the server answered for.
- The list is read at start, every 20 s, when the list is opened, and when a poll answers for a device the page does not know. A stored choice
  that is no longer listed (revoked) falls back to Auto with a short message. The Auto row says `Following <name>` under Auto and `Currently <name>`
  under a choice, naming the TV the ranking above picks (the page ranks the live TVs by a playing one first, then the smallest `changed_age_s`). A TV
  with no report for 15 minutes (`age_s >= 900`, a page constant) is `off` in the list and the strip says `No report for <age>` (an older TV app
  reports only while it plays, so the words say what is known, not that the TV is off) and
  offers "Switch to <name>" for the TV Auto would follow; a list older than 60 s shows no notice (the phone may have lost its network). The page
  never switches by itself. A watch-along session keeps the TV it started on; a new choice applies to the next session.
- Clients: the phone page. Not applicable to the TV app (it is the screen) and to the extension (row `tv-selector` in the parity matrix).

### Screen state: what is being browsed (addendum, 2026-12-24, UTB-1085-1)

The TV reports what it is browsing next to the screen state (`POST /v1/device/screen`, new optional keys); the server stores it
for the answers that use it (slice 2 of UTB-1085). The old `visible` list keeps working unchanged.

- `section`: text, or an object `{"id": number, "label": text}` — the label is stored as text (clipped to 300 characters).
  Any other type is dropped without a word.
- `row`: the title of the focused row (text, clipped like `query`).
- `filter`: the search chip label (text, clipped like `query`).
- `detail`: `{"title": text, "year": whole number, "season": number, "episode": number}` for a film page; season and episode
  as `_episode_number` reads them (whole numbers, a missing one left out). Only valid fields are kept; an empty `detail` is
  left out. A `detail` that is not an object is 400.
- `rows`: a list of at most 12 (`BROWSE_ROWS_MAX`) objects `{"title": text, "focused": true?, "cards": [card]}`; a row left
  with no card after the drops is left out. A card is
  `{"kind", "video_id"?, "id"?, "title", "subtitle"?, "year"?, "rating"?, "progress"?, "thumbnail"?, "focused"?}`:
  - `kind` one of `video|movie|series|channel|playlist` (an unknown kind is dropped, the card kept);
  - `video_id` optional — a film or series card has none (a focused card without it is accepted);
  - `year` a whole number from 1800 to 2200 (`CARD_YEAR_MIN`/`CARD_YEAR_MAX`);
  - `rating` a number from 0 to 100 (`CARD_RATING_MAX`);
  - `progress` the percent watched, a whole number from 0 to 100 as the TV sends it (`CARD_PROGRESS_MAX`);
  - text fields clipped to 300 characters (`id` to 200, `thumbnail` to 4000), never refused for length;
  - a card with no title is dropped before the cards are counted.
- Caps: at most 30 cards per row (`BROWSE_CARDS_MAX`) and 150 in all (`BROWSE_CARDS_TOTAL_MAX`). Past a cap the report is
  refused with 400 and a message that names the limit; a wrong container type (`rows` not a list, a row not an object,
  `cards` not a list, `detail` not an object) is 400. A single bad field inside one card (a year of 99, a rating of 500, an
  unknown `kind`) is dropped and the card is kept; nothing is retried. The whole state stays under `[screens] max_state_bytes`
  (32 KiB, above it 413 as before); the TV app trims itself under that limit.
- Clients: the TV app sends these keys from slice 6 of UTB-1085; the phone page only reads answers (nothing to do); the
  extension sending the same keys for YouTube pages is slice 10.
- Client scope: the TV app sends all keys. The extension sends `section`, `rows` (video, channel and playlist cards), `row` and `filter` for YouTube pages when its screen share is built; `detail` and film or series cards are TV only, because a browser has no Films section (parity row `screen-browse-context` in `ai/BROWSER_EXTENSION_PLAN.md`). The phone page sends none: it only asks and reads.
- The answer context lists the section, the search filter, the film page, and the rows with their cards, cut at 1500 characters;
  the cache key follows the rows.
- A recommendation or judgement question on a screen that lists titles is answered with one search on those titles, in
  quick and accurate mode.
- A recommendation question never ends as a refusal when titles are on screen: the writer is told to pick from the
  list, and a refusal is replaced by a short pick list that is not cached.

### Phone research (addendum, 2026-12-01, UTB-646)

A question about what the TV shows, answered with sources and rich blocks, for the phone page `/phone/` (and the native shell that wraps it).
Built in `src/utubot/research.py` (pipeline, validation, queue) and `research_routes.py`. Settings in `[research]` (`docs/server.md`, "Phone research").
All routes take a user token or browser session (a state-changing call from a session needs the CSRF header); a task of another user is 404.

- `POST /v1/me/research` `{"question","mode":"auto|quick|accurate|article","device"?,"spoken_detail"?}` -> `202 {"id","mode","status":"queued"}`. `mode` defaults to `auto`:
  quick when the question asks for speed (`be quick`, `quick`, `quickly`, `fast`, `short answer`, `briefly`, `in one line`, Turkish `hızlı`, `kısaca`;
  any case), else accurate; the cue is removed from the question. `quick`, `accurate` and `article` are kept as asked (stored and echoed as given);
  `article` runs the Accurate pipeline on its own worker lane at background priority, with its own timeout (`article_timeout_s`, 600 s) and outside
  `max_active`; the kept shelf and the voice cue come later (UTB-1034). The returned `mode` is the one used. An
  empty question is "What am I seeing?". The screen state of the user's latest TV (or the named `device`) is stored with the task before any work
  (a task without a reported screen is allowed). 400 for a bad mode, a `spoken_detail` that is not `off`, `short`, `medium` or `full`, or a question
  over `question_max_chars` (1000); 404 for a device that is not theirs; 429 past `max_active` (4) queued or working quick or accurate tasks of one user (article tasks are not counted).
  `spoken_detail` is the spoken-answer level of the task (default `medium`, stored with it): `off` makes no voice ("Server speech" below).
- `GET /v1/me/research/{id}?after=<seq>&wait_ms=<=25000` (long poll) -> `{"id","question","mode","status":"queued|working|done|failed","error",
  "steps":[{"seq","kind":"context|vision|search|read|write","text","at"}],"answer":{"spoken","blocks","notice"}|null,"screen","frame_url","created_at",
  "seconds","cached"}`. `notice` is null when no page was refused, else `{"sites":["<host>"],"message":"Some pages needed a sign-in"}`
  (UTB-1027-4). `steps` holds only the rows after `after` (seq counts from 1 per task). `answer.spoken` is the text of the
  level the task was asked with (`spoken_detail`; `off` reads as medium); history and the session tree keep the short line. Held until a step after `after` exists, the task
  finishes, or the wait ends; a finished task answers at once. `screen` is the stored snapshot (a film's stream address is removed). `frame_url`
  is `/v1/me/research/{id}/frame` (the JPEG the vision step looked at) or null. `error` is a fixed public message. `no-store`.
- `GET /v1/me/research?limit=<=100&before=<id>` -> `{"items":[{"id","question","mode","status","image","spoken","created_at"}]}`, newest first;
  `image` is the first picture of the answer as an image-proxy address, or null.
- `GET /v1/me/research/image?u=<url>` -> the picture. Served only for an `http(s)` address that appeared in this user's research results (stored
  with the task: every candidate the writer saw and every picture of the answer); anything else is 404, so it is no open proxy. Fetched with
  `guarded_get` (public addresses only, redirects checked, `image_timeout_s`, `image_max_bytes`), the type is judged on the first bytes (JPEG, PNG,
  GIF, WebP; never SVG), cached in memory (`image_cache_mb`, LRU), `Cache-Control: private, max-age=image_max_age_s`.
- `GET /v1/me/research/{id}/frame` -> the stored JPEG, 404 when there is none.
- Answer blocks, in display order (all optional; every `url` is `http(s)`; images in `url`/`image` fields are returned as
  `/v1/me/research/image?u=...` addresses and `source_url`/`url` of links stay the outside address):
  `{"type":"text","markdown"}` (Markdown subset; `[n]` cites item n of the links block), `{"type":"heading","text"}`,
  `{"type":"image","url","caption","source_url"}`, `{"type":"card","title","subtitle","image","url","facts":[[label,value]]}`,
  `{"type":"links","items":[{"title","url","site","snippet"}]}` (the sources, numbered; at most one block), `{"type":"video","youtube_id","start_s","title"}`,
  `{"type":"timeline","items":[{"t","label"}]}`, `{"type":"quote","text","source_url"}`, `{"type":"table","columns","rows"}`,
  `{"type":"spoiler","warning","markdown"}` (see "Spoilers" below).
  Clients render text as text (never as markup) and open `video` as a YouTube link.
- Film frames at the exact onset (UTB-736): a research question on a `film` screen takes its frame at the exact playback position of
  the onset (`_onset`, the moment the user started speaking), not rounded to `frame_position_step_s`. The cache key of such a frame is
  the film and the 0.5 s bucket of the position (`@exact<bucket>`), so it never shares an entry with the rounded watch-along frame.
  When that frame cannot be taken (no ffmpeg, an origin that ignores ranges, a timeout), `research_tasks.frame` stays empty, the vision
  step says so, and the writer is told the picture is missing: its spoken answer must contain the sentence "I could not get the picture
  from the film." and must not name or guess the person shown (a reply without it gets one repair call). Frames are kept for
  `[research] frame_keep_days` (7): a daily job sets `research_tasks.frame` to NULL for tasks created before that; the answer stays.
- Pipeline: context (screen state, transcript lines within `transcript_window_s` of the position, film name, episode name and neighbours when the kept list knows them); resolve (the spoken question read against the screen, UTB-1239 addendum); vision (the frame from
  `ScreenFrames`, accurate mode or a question like "who is this"); plan (1 query quick, up to `accurate_queries` 4); search (SearXNG
  `format=json`, categories `general` and `images`); read (accurate: the top `read_pages` 3, main text by stdlib HTML parsing, `page_max_chars`);
  write (one model call returning `{"spoken","blocks"}`, and one more round when the answer gives up, UTB-1239 addendum). The answer is validated: known block types and keys only, every links `url` must be a
  source that was found, every image `url` a listed image, every `[n]` must exist, a links block is required when sources were found. One repair
  call names the problems; a second failure gives a single text block (tags stripped) plus the sources. Each stage appends a step.
- Durable: the task row is written before any work, `working` tasks are queued again at start, finished ones are deleted after `keep_days`
  (7). Cache: a finished task of the same user with the same (normalized question, video or film and `position_bucket_s` (30 s) bucket, mode) answers
  within `cache_ttl_s` (1 h) without any model call (`cached: true`).
- Tables `research_tasks`, `research_steps`, `research_urls` (additive, `db.py`). Clients: the phone page `/phone/` (static, sends `Origin`-checked
  session calls); the TV app has no UI for it (it is a phone feature); the extension row is `phone-research` in the parity matrix.
- Page bridge for the native shell (all optional): `window.UtubotNative` `speak(text)`, `stopSpeaking()`, `startVoice()`, `voiceState()`; the shell
  calls `window.utubotPhone.ask(text, mode)` and `window.utubotPhone.setVoiceState(idle|listening|recording|transcribing|asking|speaking|error)`.
  The page speaks `answer.spoken` when an answer it asked for is done, and reloads once (at most once a minute) when a call answers 401.

### Phone research: resolve the on-screen subject (addendum, 2026-12-19, UTB-1239)

- A dictated question is often garbled and names nothing ("...the message eventually will be enough from the future..."), yet it is about the paused film. Whenever a screen state exists, one model call (`RESOLVE_SYSTEM`, `[research] resolve_model`/`resolve_max_tokens`, empty = `[llm.summary]`) reads the question against the screen lines, the subtitles, the episode fields, the cached cast (one prompt line "Cast and characters of this title: <names>", `scene_cast_max`, when the cached list has it) and the earlier conversation and returns `{"about_screen","confidence","question","subject","related","asks_future","changed"}`. The repaired `question` is used for the planner and the writer (the raw words stay in `research_tasks.raw_question`); `subject` goes to the planner, which must name it (title, season, episode, episode name) in every query, one for the plot or ending and one for related episodes; `asks_future` adds one line to the writer context. A word not in the context that sounds like a name in the cast (Kit for Kid or Kitt, Daniel for Danielle) is a misheard name repaired to that name; a real name in the context is kept. `changed` is a list of `[heard, meant]` pairs (empty when nothing changed); `confidence` (0 to 1, how sure of the meaning) is parsed by `parse_resolution`: outside 0 to 1 is clamped, a non-number or boolean is 0.0, NaN or infinity is 0.0, missing is 1.0, a malformed pair is dropped and words are cut to `SHORT_MAX_CHARS`; unusable JSON takes the question to the screen when a film or video is on it (`resolve_fallback`) and never replaces the question with an empty string. The `refers_to_screen`/`is_visual` regex stays only as a fast path to `about_screen=true`; a model failure or timeout keeps the question as heard, keeps the regex gate and adds a step saying so. A `context` step ("Resolved the question: ...") appears only when the resolver changed something; when `changed` is not empty, two steps also show "Heard: <raw>" and "Understood as: <question>", and a repaired question naming a cast member (whole word of at least 4 letters, `names_cast_of`) puts the question on the screen. When `changed` is not empty and `confidence < [research] interpret_min_confidence` (0.6), `LOW_CONFIDENCE_NOTE` joins the writer context: it says in one short line what was understood and answers from the best reading with the scene brief, never asking the viewer a question back (`RESOLVE_SYSTEM` keeps "Never ask the viewer to clarify").
- A follow-up carries the thread (UTB-1240): the resolver runs whenever a screen state exists **or** the question follows an earlier one (`parent_id`, or the automatic follow-up link), and `RESOLVE_SYSTEM` merges the thread — a follow-up that only adds context or corrects the subject ("I mean this episode", "it continues the 2010 episode") is the earlier unanswered question restated with that context, a follow-up after a give-up answer re-asks that earlier question, and the repaired question is one self-contained question naming the title and the episode, never the follow-up alone. `about_screen` is inherited from the thread: true when a screen exists and a turn of the chain described the scene or gave up (`thread_about_screen`, the chain bounded by `followup_depth`). `PLAN_SYSTEM` builds the queries from the resolved question. No wire change.
- The writer never asks the viewer to name the film or episode when the context names one (`WRITE_SYSTEM`); with thin evidence it gives the most likely answer and says what is uncertain. The accurate no-source prompt no longer says "answer from the context only and say so" (quick keeps it).
- Accurate rounds: an answer that gives up (`is_giveup`: the sources do not tell, or the viewer is asked to name the film or episode) triggers one more round of wider queries (series + episode name, wiki, episode guide, related episodes), a read and a write, up to `[research] accurate_rounds` (2, live) in all. A give-up answer is marked `giveup` in the stored answer and is never served from the cache (like a fallback answer).
- The cache key (`cache_key`) holds the screen (video or film and position bucket) whenever a screen exists; this supersedes UTB-1115's keying of a non-deictic question on no screen.
- Settings: `[research] resolve_model`, `resolve_max_tokens`, `accurate_rounds` (all live, in the server settings schema).
- Tests: `tests/test_research_resolve.py` (the UTB-1238 regression: SG-1 S05E10 "2001" paused at 848 s is searched under its own name; the bad-JSON fallback; the second round; the give-up answer never cached; the episode fields; the two-turn thread of UTB-1240: the earlier question and the screen reach the resolver and the planner and the writer get the resolved question, a follow-up with no deictic word inherits the screen of its thread, a follow-up with no screen still merges it, and the prompt rules).
- Clients: phone only (the TV does not ask questions). Browser extension: n/a; the `phone-research` row of the parity matrix covers it.

### Phone research: short plain queries and plot pages first (addendum, 2026-12-19, UTB-1241)

- The third checkpoint for owner bug UTB-1238 (the resolver names the episode but retrieval fails): generated queries were long, quoted and stuffed and SearXNG returned junk, the answer hedged, and a follow-up said the answer was "behind a spoiler" with no spoiler block.
- Query style: `PLAN_SYSTEM` asks for short plain keyword queries (3 to 7 words, no quotes, no question words or abstract phrasing, an `S05E10`-style code only when it stands alone in one query). A canonical plot query (`plot_queries`, built from the screen's own fields — the series and the episode name from the resolver's subject or the screen title, never from the planner — `<series> <episode name> episode plot`, a film `<title> <year> film plot`) and one per related episode always join the planner's queries (`_plan_and_search`), so a bad planner cannot lose them; `wider_queries` (the round-2 and give-up set) carries them too.
- Source quality: pages are read plot-first. `[research] preferred_source_hosts` (host suffixes: fandom.com, wikipedia.org, imdb.com, gateworld.net, tvtropes.org, reddit.com by default) are read before the rest; `low_quality_source_hosts` (facebook.com, instagram.com, tiktok.com, twitter.com, x.com, pinterest.com, t.me, telegram.me, podcasts.apple.com, spotify.com by default) only while no better result exists. `_read` ranks `found.sources` by these lists (a stable sort, each group keeping its search rank) before it reads the top `read_pages`, so the plot pages are the ones read and the ones the writer sees first. The lists are settings, not code paths.
- Evidence judge: in accurate mode, after the first read, when no read page's text carries both the series and the episode name (`subject_terms`, `any_mentions_subject`), one more round runs the wider plot queries (`wider_queries`) and reads again before writing; `subject_first` then puts the pages that name the episode first for the writer.
- Answer consistency: `consistency_problems` flags an answer whose text points at a spoiler block it does not carry (`BELOW_SPOILER_RE`: "behind a spoiler", "the answer is below", "hidden") or a spoken give-up while a read page names the episode. `_write` rewrites once with the problem named (`CONSISTENCY_NOTE`); the second answer is kept as is.
- Settings: `[research] preferred_source_hosts`, `low_quality_source_hosts` (both live lists, in the server settings schema). No wire change: the task view, the steps and the answer shape are as UTB-1240 left them.
- Tests: `tests/test_research_queries.py` (the canonical plot query is built from the fields and searched; the plot page is read and cited while the junk social page is not; the evidence round fires when no read page names the episode; `rank_sources`, `subject_first`, `consistency_problems`; an answer that points at a missing spoiler and a hedge that a read page contradicts are each rewritten once).
- Clients: phone only (the TV does not ask questions). Browser extension: n/a; the `phone-research` row of the parity matrix covers it.

### Phone research: the review follow-ups of the spoiler repair (addendum, 2026-12-19, UTB-1243)

- Two follow-ups of the UTB-1238 final review (PR 723), both server side, no wire change: the answer shape, the task view and the steps are as UTB-1241 left them.
- Language: `GIVEUP_RE` and `BELOW_SPOILER_RE` were English only, so a Turkish give-up ("Kaynaklar ... bilgi vermiyor", "yeterli bilgi yok", "hangi film olduğunu bilemiyorum") was neither searched again nor kept out of the cache (`_reuse`, `thread_about_screen`), and a Turkish pointer at a spoiler the answer does not carry ("spoiler'ın arkasında") was not a consistency problem. Both regexes carry Turkish forms next to the English ones (as `DEICTIC_RE`, `VAGUE_RE` and `MULTI_CUE_RE` already do); the other answer languages keep the English shapes until a card names them. The Turkish give-up shapes read the common give-ups ("Kaynaklarda bu konuda bilgi yok", "Kaynaklar bunu söylemiyor", "bundan bahsetmiyor", "bilgi bulamadım", "yeterli bilgi bulunmuyor", "hangi bölümü kastettiğinizi", "dizinin adını söyler misiniz"); "bilinmiyor/bilmiyorum/bilemiyorum/söylemiyor" count only with a source or subject word near them (a bare one is a fact of a good answer) and the verbs the viewer is asked to act with reject their infinitive ("filmi söylemek gerekirse" is no give-up). The Turkish pointer shapes cover "spoiler içinde", "spoiler olarak aşağıda" and "spoiler bölümünde". The two lines a spoiler repair puts in are in the answer language: `SPOILER_WARNING_DEFAULTS` and `SPOILER_SPOKEN_DEFAULTS` (one per answer language, informal, the English as the fallback, the shape of `CHATTER_ANSWERS`), and `validate_answer`, `redact_spoiler_leaks`, `fallback_answer` and `_kept_spoilers` take the language.
- The leak exemption reads the viewer's own words: a run of a spoiler that the viewer already said is not a leak, and the words meant are the `research_tasks.raw_question` of this turn and of the earlier turns it follows, never the resolver's rewrite, which names the subject and the topic and would exempt a real leak. `validate_answer` takes them as `known` and falls back to `question`.
- The PR 725 review round, server side only: a give-up is searched again only for a question about the screen (never for a paused film the question is not about), each extra round searches queries no earlier round searched and stops when none are left, a YouTube video gets no plot/wiki/episode-guide wider queries, and the episode name drops a spelled-out "Season N, Episode N" and the quotes so the canonical plot query and the subject terms stay short.
- Tests: `tests/test_research_final_review.py` (a Turkish give-up and a Turkish pointer; the review's Turkish give-ups read and the good Turkish answers not; the repair lines in every answer language and the English fallback; the exemption on the viewer's words of the thread and not on the rewrite; a Turkish give-up searched again and not cached; a leak the rewrite would hide is repaired end to end; the give-up round rules above), `tests/test_research_resolve.py` (the give-up answer is searched again and never cached).
- Clients: phone only (the TV does not ask questions). Browser extension: n/a; the `phone-research` row of the parity matrix covers it.

### Phone research: general questions (addendum, 2026-12-08, UTB-1115)

- A research question is a general assistant question when the TV has no usable screen: no report, a report older than `[research] screen_max_age_s` (default 600 s), or screen `away`. The answer then comes from the question and the sources alone; the steps say `No screen is in use; answering from the question alone`. The writer is a research assistant; the screen context is optional and is given only to a question that points at the screen (`refers_to_screen` or a visual question).
- The cache key (`cache_key`) includes the screen position bucket only for a question that points at the screen. A general question has the same key at any position, so it is answered from the cache at any position. Superseded by UTB-1239: the key holds the screen whenever a screen exists; a question with no screen keys on no screen.
- Sessions and follow-ups work with no screen: a general question joins the `other` session of its day; a vague follow-up with no screen links to the last general question of that session within `followup_window_min`, without a position check.
- Settings: `[research] screen_max_age_s` (`research.screen_max_age_s` in the server settings, live).
- Tests: `tests/test_research_general.py`.
- Clients: phone only (the TV does not ask questions). Browser extension: n/a; the `phone-research` row of the parity matrix covers it.

### Phone research: spoilers (addendum, 2026-12-06, UTB-1014)

- A film or series answer: the writer is told the viewer's position is the present (`SPOILER_RULE`, next to the screen rule).
  Anything after the position is a spoiler and stays out unless the question clearly asks about the future. A spoiler goes ONLY in
  `{"type":"spoiler","warning","markdown"}` (`warning` one short line with no spoiler words, at most `SHORT_MAX_CHARS` 120; `markdown`
  at most `text_max_chars`). When the subject is ambiguous (for example "that device") the writer names in one line which one it means.
- Validation: the block is accepted in its own position and kept whole. `spoiler_leaks` rejects the answer when any run of
  `SPOILER_NGRAM` (5) words of a spoiler block (a spoiler of 3 to 4 words: the whole text and its 3-word runs; 1 to 2 words: the whole text) shows in `spoken`, a text, the document, a card, a quote or the warning; the reply is
  repaired once, like any schema problem. The spoken answer is never built from a spoiler block (`speakable` reads the text blocks
  only); the article (`document_from_blocks`) and the fallback text skip it too.
- Clients: the phone page renders a spoiler as a blurred box "Spoiler: tap to show" with its warning; a tap shows the text, a tap again
  hides it. An answer with a spoiler opens with a toast "This answer has a hidden spoiler" that leaves after 4 s (no button, not
  blocking). The toast's motion is the page's reduced-motion rule (durations near zero).
- Browser extension: n/a. The extension does not render research answers yet (`phone-research` in `ai/BROWSER_EXTENSION_PLAN.md` is
  the page in a tab; the extension side is its row), so the spoiler box comes with that tab, not in this change.
- Tests: `tests/test_research_spoiler.py`, `tests/js/spoiler.test.mjs`.

### Phone research: the picture strip and the subtitles (addendum, UTB-1012)

- The picture of a question is a strip of frames, not one: the paused moment (0 s) and the offsets in `[research] vision_offsets_s` (default `[-3.0, -1.5, 0.0, 1.0]`, at most 8) around the position, clamped to 0 and to the duration when known, fetched concurrently by the existing frame cache keys. A `no_future` (watch-along) question asks only the offsets at or before the position.
- The strip's offsets are exact for a YouTube video too (`@exact<bucket>` keys, the 0.5 s bucket, no rounding to `frame_position_step_s`), so each offset is its own frame; watch-along keeps the rounded step.
- The moment must arrive (it is the stored `research_tasks.frame`); a failed offset is left out and the others are kept. A failed moment says what it said before (no picture, or the film could not be taken).
- The vision model gets the strip as several images in time order, each text-labelled `Frame at <offset> s`, with the note that the viewer paused at 0 s and may mean anything in the strip. With `vision_multi_image = false` (a model that takes one image) the strip is one labelled contact sheet, side by side, no wider than `[screens] frame_width` (`vision_strip.py`, Pillow).
- The research tool `frames(start_s, end_s, count)` (`ai-backend/src/utubot/research_tools.py`): `count` pictures at exact positions spread evenly over the range (first and last included), clamped to 0, to the duration and, for a `no_future` question, to the pause. At most `[research] frames_max_count` (default 6) are taken; a request for more is capped and says so. Grab failures are reported per position (`failed_s`); with no picture the model is not called. One vision call describes all pictures (several images, or one labelled contact sheet with `vision_multi_image = false`) and returns each picture's time and description, or the reply text when it is not a JSON list.
- The research tools are one registry, `TOOLS` in `research_tools.py` (name, description, JSON schema): `captions`, `search_web`, `read_page`, `screen`, `transcribe`, `frames`. A `ToolSession` is one question: its own reach and its own transcription budget (`transcribe_total_s`, shared by that question's slices only). A film's `captions` reads the TV's `film.subtitles_near` lines (nothing is stored); a YouTube video's reads the transcript (condensed notes are stored by span, in characters, apart from the whole video's tokens rows).
- The research tool `transcribe(start_s, end_s)` (`research_transcribe.py`): a film slice is read as one mono 16 kHz WAV from the viewer's track; the question's budget is taken only after the source is checked, and given back when the source is refused.
- The YouTube transcript in the vision prompt is the lines from `vision_transcript_before_s` (20) before to `vision_transcript_after_s` (5) after the position. The writer's context keeps `transcript_window_s` as before.
- A film's `film.subtitles_near` (see "Screen state, frame and asks") goes into the vision prompt and the context as `Subtitles near the position:`, only the lines in the vision window (-20..+5 s). The vision prompt's transcript and subtitle times are relative to the pause (`-2.4 s`); a pause in a silent gap gets no transcript section (no fallback to the start of the transcript).
- Tests: `tests/test_research_vision_strip.py`. Clients: server only (parity n/a); the TV's `subtitles_near` report is a separate task.

### Phone research: whole captions in the context (addendum, UTB-1097)

- The writer's prompt starts with a stable block: the whole stored captions of the title that is playing (a `player` or `film` screen with an id), sized to the answering alias's window. It is computed once per task and passed to both writer calls (the first round and the give-up round), so both rounds see the same prefix, and it sits before `Question:` with the scene window, the screen text and the question after it: the stable prefix a provider prompt cache can reuse. No provider cache parameter is sent in this slice.
- Budget: `window x share - answer_reserve_tokens` tokens, turned into characters with `[summary] chars_per_token`. `share` is `[research] context_share` (0.6, accurate) or `quick_context_share` (0.3, quick). `window` is `[research] context_windows[<alias>]` for the alias the writer call runs on (`quick_model`/`accurate_model`, else the `[llm.summary]`/`[llm.answer]` model), else `context_window_default` (100000) when the alias has no entry.
- Fill order, stopping at the budget: the caption lines before the position first (each `[mm:ss]`-labelled; the oldest are left out first, with a note), then the rest of the title after the position inside a fence headed `AFTER THE VIEWER'S POSITION (spoiler zone)` (the answer may use them only in the hidden spoiler block), then the other episodes of the series (below).
- Other episodes of the series (UTB-1097-4): the `video_meta` rows of the same IMDb id whose `source_key` is `imdb:<tt>:S<season>E<episode>` and whose `source_kind` is `film`, found by a range on the `source_key` expression (the `video_meta_source_key` index, never a `LIKE`), and only when the server already holds their captions in `transcripts` — nothing is fetched for another episode. The current episode is never among them; two releases of one episode keep the one with more lines (a tie: the smaller video id); an episode without stored lines is left out without a word, because nothing was lost for the viewer.
- Order and cap of the other episodes: the earlier ones first, nearest first (the highest `(season, episode)` below the current one first), then the later ones, nearest first; at most `[research] max_other_episodes` (8, 0 turns them off) of them, so a short budget keeps the nearest. A later episode is a spoiler: its block is headed `LATER EPISODE OF THIS SERIES, <code> <title> (spoiler zone, captions the server holds)` and its lines sit inside a fence, the fence counted in the budget, with the same rule as the zone after the position (only the hidden spoiler block). A watch-along (`no_future`) question never sees a later episode at all.
- The server checks the rule, it does not only ask for it (UTB-1097-5): an answer that repeats six or more consecutive words of the captions after the position, or of a later episode, outside a spoiler block is a leak, and it is treated like a leak of a spoiler block — the writer is asked once more, and a second leak is cut (`redact_spoiler_leaks`), an empty spoken line becoming the standard spoiler line, so the owner always hears something. The run is one word longer than the `SPOILER_NGRAM` (5) of a spoiler block: the hidden set is every run of the whole remainder of the title, so a phrase of ordinary dialogue that happens to be exclusive to it would otherwise cut an answer that never meant to spoil (UTB-2514, review r0 finding 3). A run the viewer already knows is not a leak: `research_context.hidden_runs` takes the runs of the fenced zones and drops the ones the lines before the position, the earlier episodes, the question and the screen context hold, and a watch-along (`no_future`) question hides nothing because nothing after the position was sent. The `[mm:ss]` labels of the caption rows are not words, so a run that crosses two rows is one run. The check generates the runs of the (short) public text and looks them up, so its cost follows the length of the text and not the size of the hidden set.
- Split point: the start of the `position_bucket_s` (30 s) bucket of the position. A line is "before" when its segment ended at or before the split, every other line is "after", so every question on one title in one bucket sends a byte-identical prefix.
- The `about_screen` gate: the block is given only when the question is about the screen (`about_screen`), the same gate as the screen text. A question that is not about the screen ("how tall is Everest") on a film screen carries no captions.
- A watch-along (`no_future`) question never carries a line after the pause: its "after" list is empty, so there is no spoiler fence.
- A transcript with text but no segments has no times: it counts as after the position (it goes into the fenced zone) and is dropped for a watch-along.
- Captions are read from the `transcripts` table (the one `TranscriptService.cached` reads). A film's are keyed by its backend video id (`film.id`, the key `store_client_captions` and the film pipeline store the subtitles under). A playing YouTube video missing from the cache is fetched once through `transcripts.get`, in accurate mode and on the `player` screen only; quick mode stays quick and never waits for YouTube, and a film is never fetched. A `NoCaptions` or `YoutubeError` gives no lines and is not retried in the same question.
- Two notes when the block is empty: no caption lines and no other episodes (a movie, a film screen with no `source_key`, or a series whose other episodes were never opened) gives `No captions are stored for this title: answer from the screen and the sources only, and say so.`; lines that do not fit the budget give `The captions of this title do not fit the context budget: answer from the screen and the sources only.` (no offer of a transcription job yet; UTB-1079 is not wired here).
- One log line per writer call: `research prompt: task=<id> estimated_tokens=<n> stable_prefix_chars=<n> stable_prefix_set=<bool>`, the tokens estimated with `tokens_of` over all the message text; the prompt text itself is never logged.
- Tests: `tests/test_research_context.py`. Clients: server only (parity n/a); the phone, the TV and the Firefox extension all send questions to the same research route and get the effect without a client change.

### Phone research: documents, sessions, server speech (addendum, 2026-12-02)

- Write step output: `{"spoken","blocks","document":{"title","subtitle","hero_image","markdown"}}`. `spoken` is the answer itself, said out loud to a
  friend who asked: one or two natural sentences, the first holding the answer (no lists, citations or URLs; never opening with what the viewer is
  watching). A too-long line is cut at a sentence end by `research_spoken.cut_short`, never with a repair call. `document` is the long-form article
  (accurate 400-900 words, quick 120-300): a lead paragraph,
  `##` sections, `[n]` citations into the links block, pictures only as `![caption](<listed image url>)`, no raw HTML. `hero_image` is a listed image
  url or the word `frame`. Validation like the blocks (citations must exist, pictures only from the task, at most `document_max_chars` 12000); one
  repair call, and when the second reply still has a bad document the document is built from the validated blocks (`document_from_blocks`).
  The fallback answer has one too. Stored inside the answer JSON (no new column).
- `GET /v1/me/research/{id}` adds `answer.document` (hero and Markdown pictures as `/v1/me/research/image?u=` addresses; `frame` becomes
  `frame_url`), `mode_reason` (`toggle`, `cue:<words said>` or `default`), `session_id`, `parent_id` and `speech` (`none|pending|ready|failed`;
  the sentences of a voice being made do not add a value, so a page that does not know the segments keeps waiting for `ready`).
  The raw question is logged in the first (context) step: `Asked: "..." . On screen: ...`.
- Sessions: `research_sessions(id,user,subject_kind video|film|other,subject_id,subject_key,title,thumbnail,created_at,updated_at)`; a task has
  `session_id` and `parent_id` (the task it follows up). A task joins the user's session of its subject (YouTube video id, film id); screens with no
  subject join one `other` session per day. Tasks made before sessions existed are placed by their stored screen snapshot at start (`backfill`);
  an empty stored question becomes "What am I seeing?".
- `POST /v1/me/research` also takes `parent_id` (the user's own task; 404 otherwise) and `session_id` (400 when it is not the parent's session);
  a follow-up joins its parent's session whatever the TV shows, is never answered from the cache of the same words, and its planner and writer
  get the thread so far (`followup_depth` 4 answers: question, spoken, start of the article; at most `followup_context_chars`).
  `202` also returns `mode_reason` and `session_id`. `session_id` without `parent_id` is 400. `utc_offset_min` (minutes east of UTC, default 0) sets the day of the `other` session.
- Scene brief (UTB-1073): for a question about the screen, after vision and before the plan, one model call (`[research] scene_model`, empty = the plan model; `scene_max_tokens`, `scene_max_chars`) writes a short brief from the screen title and episode, the captions near the position and the picture description. It is a step (`context`, `Scene: ...`), stored in `research_tasks.scene`, given to the planner and the writer (a person on screen is named with his role in THIS title, never another), and a failure only drops it (`The scene could not be described`). Search queries about the screen carry the title and episode tag (`S01E03`) once (`with_screen_names`). When the screen is a series with a cached episode list (UTB-1094-3), the brief also carries the title's cast and characters (`scene_cast_max`, default 20; 0 leaves it out) and the synopsis of the episode on screen (`scene_synopsis_max_chars`, default 600), spoiler-guarded (`SPOILER_BLOCK_NOTE`: anything after the position only in a spoiler block with a neutral warning, never text); a watch-along keeps the cast and leaves the synopsis out, and a title without a cached list keeps the brief as before.
- Vague follow-ups (UTB-1073): a question with no subject of its own (a pronoun such as he, this, it, or why, or at most 3 words) on a title (video or film) that has a question asked within `followup_window_min` (default 10) minutes in the same session (a cancelled question is no parent), and whose playback position is within `followup_position_s` (default 120) seconds of that question's, becomes a follow-up of that question (`parent_id`); a watch-along or background question never links, nor is one linked to; the thread (question, scene, answer, article start) reaches the planner and writer. An explicit question is not linked.
- `GET /v1/me/research/sessions?limit=&before=&q=` (newest `updated_at` first; `before` is the `next` of the previous page; `q` is a search over question text (letters fold case for ASCII only, surrounding whitespace is ignored), max 200 chars, `\`, `%` and `_` are literal) -> `{"next","items":[{"id","subject_kind","subject_id","title","thumbnail","count","last_question",
  "created_at","updated_at"}]}` newest first; `GET /v1/me/research/sessions/{id}` -> the session with `tasks` as a tree (`id`, `parent_id`, `question`,
  `mode`, `status`, `error`, `created_at`, `spoken`, `document_title`, `children`); failed and working tasks are in it. `GET /v1/me/research` still works
  (items add `session_id`).
- Server speech: after the answer is stored, a background job sends the text of the level the task was asked with (`spoken_detail`; an answer stored before the levels reads as its short line) sentence by sentence to `[research] tts_url` (OpenAI-compatible
  `POST {tts_url}/audio/speech` with `{model,input,voice,response_format:"mp3",speed}`, bearer key from `tts_key_file`, one retry after
  `tts_retry_wait_s` on 429; one request at a time) and joins the MP3 pieces without their ID3 tags and Xing/Info frames; a cached answer copies the file only when the asked level and the earlier task's level read the same text, and otherwise makes a voice of its own; a voice interrupted by a restart is made again at start, from the asked level; the file is kept under `<data_dir>/research-speech/<id>.mp3` and deleted with the task.
  `GET /v1/me/research/{id}/speech` -> `audio/mpeg`, 404 until `speech` is `ready`. The voice is `[research] tts_voices[answer_lang]`, and the default map has an entry for every language of `answer_languages` (`{en = "Jasper", tr = "Bella", de = "Luna", fr = "Bruno", es = "Rosie", it = "Hugo", pt = "Kiki", nl = "Leo"}`: the built-in voice names, `answer_default_lang` keeping `tts_voice`), so an answer is read in the language it was written in and never with the English default; the built-in service speaks English only, so these are the names to replace with the voices of the service `tts_url` points at. A language with no voice gets no audio: `speech` is `none` and `speech_reason` is `no voice for <Language>` (the phone shows it, never its own voice), the one fallback being `answer_default_lang`, which is read with `tts_voice`. Off by default (`tts_enabled`, `tts_url` empty): the server's own config turns it on; the page then uses `UtubotNative.speak`.
  The level of the task decides first: `spoken_detail` `off` makes no voice at all — no job, no call to the service, no file copied for a cached
  answer — and `speech` is `none` with `speech_reason` `off`. Each sentence is also stored as its own MP3 while the voice is made, and two
  routes list and serve them ("each spoken sentence is a file of its own" below).
- One language end to end (`ai-backend/src/utubot/research_lang.py`, `research.py`). Each task has `answer_lang` (a code of `[research] answer_languages`) and `lang_source`: `asked` (the speech recogniser's language, sent as `question_language` on `POST /v1/me/research` by the phone's voice path — a spoken question carries `source: "voice"` and the plain code the recogniser heard, a region dropped; a code outside `answer_languages` or an unreadable one is no instruction), `typed` (the `lingua-language-detector` library on the question, restricted to `answer_languages`, unsure below a confidence floor, offline), `last` (the user's last answer's language, for a short or unclear question) or `default` (`[research] answer_default_lang`, English). The language is enforced at every level, in this order: the decision above (`asked` beats the words of the transcript, so a question spoken in Turkish is not read as English because the recogniser's text looks English); the writer, told `Write every field (spoken, blocks, document) in <Language>.`; the reply, checked on its prose (quotes, citations, links and marks ignored) — a field not in `answer_lang` gets one repair round naming it, and if still foreign only the conforming parts are published (a foreign text block and sentences dropped), never a mixed answer; the spoken sentences, the ones not in the language dropped before synthesis (logged); and the voice, `tts_voices[answer_lang]` or none. The view carries `answer_lang` and `speech_reason`. Chatter acknowledgements are kept in English and the languages listed in `CHATTER_ANSWERS`.
- Page: `/phone/?theme=auto|light|dark&spoken=off|short|medium|full` (theme default auto, auto follows `prefers-color-scheme` live; the
  spoken-answer level is the shell's, default `medium`, and a page with no app around it picks it itself, UTB-682-6); routes `#/r/<id>` (document view, opened
  automatically when a research the page started finishes) and `#/s/<id>` (session thread). The page plays the server speech with an `<audio>` element
  (CSP `media-src 'self'`) and falls back to `UtubotNative.speak(spoken)` only when the server speech fails; a new question calls `stopSpeaking()`.
  While the voice is made the page plays the sentences as they come (`speech/segments`, one element for all of them, the sentence after the one
  playing fetched while it lasts), so an answer starts after its first sentence; the shell hears one `playbackStarted` and one `playbackEnded` per
  answer and never one per sentence, or the microphone would reopen between them (`phone/segments.js`). A server with no segments route (404) gets
  the joined file as before, and `UtubotNative.speak` reads the answer only when nothing of it was heard.
  The document view has a follow-up input that posts with `parent_id`. The answer page reads the answer, then the follow-up box and
  controls, then the Sources last (citation chips still scroll to them). A follow-up belongs to the conversation of the answer it was asked on,
  also when the intent gate held it first ("Ask anyway" keeps the parent) and when its transcript is made after a long recording (the page
  renews the follow-up mark when transcription starts). Clients: phone page only; the TV app has no UI for it; extension row
  `phone-research` in the parity matrix covers documents, sessions and speech with it.

### Phone research: each spoken sentence is a file of its own (addendum, 2026-12-26, UTB-671-1)

The voice starts after the first sentence instead of after the whole answer: every sentence is stored as its own MP3 as soon as the speech
service returns it, and two routes tell the page which ones exist. The joined file and `speech` are as before, so a page that does not know
the segments keeps waiting for `ready`. Server only (the phone page plays the segments in UTB-671-2; the TV app has no research voice; the
extension opens the phone page, row `phone-research`).

- Splitting (`research_speech.split_sentences(text, limit, first=FIRST_SEGMENT_MAX_CHARS)`): a first sentence longer than `FIRST_SEGMENT_MAX_CHARS`
  (120) is cut after its last comma, semicolon or colon within those 120 characters, so sound starts sooner; with no such mark it stays whole.
  Only the first sentence is cut, and only for the spoken answer (watch along reads its remarks whole). The 120 and the three marks are
  assumptions from the first measurement of the wait, not tuned on a service.
- Storage: the sentences are asked for in order, one request at a time under the shared lock. Sentence `n` is written to
  `<data_dir>/research-speech/<id>-<n>.mp3` (the bytes as received) as it comes back, and `research_tasks.speech_count` holds the number of
  sentences (set once before the first request, null until then). `speech` stays `pending` until the last one is stored; then the joined file
  is written and `speech` becomes `ready`. A sentence the service refuses (after its one 429 retry) stops the run, deletes the segment files
  of that task and sets `speech` to `failed`, as today. A restart deletes the stale segment files of every task it makes again; cancelling,
  pruning and deleting a task remove the segment files with the joined one.
- `GET /v1/me/research/{id}/speech/segments` -> `{"count","ready","done","state"}`: `count` the number of sentences (null until they are
  split), `ready` the indexes whose MP3 exists in ascending order, `done` true when `speech` is `ready` or `failed`, `state` the `speech`
  value. 404 for an unknown task or one of another user. A task whose `speech` is `ready` but that has no segment files (an answer copied
  from the cache, or one made before this change) answers `{"count":1,"ready":[0],"done":true,"state":"ready"}`: the joined file is its
  segment 0, so a page needs one code path. `no-store`.
- `GET /v1/me/research/{id}/speech/segments/{index}` -> `audio/mpeg`, `Cache-Control: private, max-age=3600`; 404 until that file exists (an
  index past `count` is a 404, never a 500). Both routes take a user token or browser session like every other research route.

### Phone research: a spoken cue sets how much is read back (addendum, 2026-12-25, UTB-682-5)

- A question may carry a spoken cue at its start or end that sets how much is read back for that question only, whatever
  the phone's setting says: `[research] spoken_short_cues` (default `briefly`, `in short`, `quickly`, `kısaca`) ask for the
  short level, `spoken_full_cues` (default `in detail`, `tell me everything`, `read it all`) for the full level. The cue is
  compared ignoring case and extra spaces, the longest cue of both lists wins, and a cue in the middle of a question is no
  cue ("what does in detail mean here" has none). `research_spoken.spoken_cue` reads it from the words as they were asked:
  the speed cues (`be quick`, `briefly`, ...) still choose Quick mode first (UTB-840), then this step removes a spoken cue
  the speed step left in the text ("in detail") and stores its level with the task. The cache key uses the text without
  either cue, so one question asked with and without a cue shares one answer (the level is not part of the research).
- `off` is never overridden: a phone set to Off stays silent when the question says "in detail" (the owner's Off must
  really be off); the cue still removes the words from the question. A question that is only a cue keeps today's behaviour
  for the text (the default question) and still sets the level. `raw_question` keeps the owner's exact words. An empty cue
  list means no cues; nothing retries.
- Server only: the phone app and the browser tab send the same question and the server decides; the page does not copy the
  cue list. The TV has no research page. Not in this slice: the selector in the browser tab (UTB-682-6, the addendum below).

### Phone research: the browser tab picks how much is read aloud (addendum, 2026-12-25, UTB-682-6)

- The page owns the level when no app is around it: the ask bar carries a "Read answers aloud" group (`div.toggle.wide`,
  `role="group"`) with the four `button.seg` Off, Short, Medium, Full in `SPOKEN_DETAILS` order and one
  `p.muted.small` help line under it. It is built only when `UtubotNative.startVoice` is absent — a plain browser tab
  and the extension's tab (the extension defines no `UtubotNative`); with the phone app the app's Settings stays the
  only selector and nothing is added to the page.
- The words are the phone app's Settings words (`HEAR_LABELS`, `HEAR_HELP` in `ai-backend/src/utubot/web/ui/js/phone/logic.js`):
  Off "Nothing is read aloud.", Short "The direct answer.", Medium "The answer and the key facts.", Full "Reads the
  whole answer."
- A pick is the page's own choice and takes the page's usual path: it calls `setSpokenDetail(level)`, so the level is
  remembered in the page's storage (`utubot_spoken_detail`), sent as `spoken_detail` with every question, stops what is
  playing on `off`, and repaints the mark. A level the shell sends (`window.utubotPhone.setSpokenDetail`) or that the
  address names (`?spoken=`) lands on the page too. The marked level is the one the next question sends, so a level the
  page does not know is never shown as chosen, and a storage that refuses keeps the choice for that page only, without
  an error.
- No wire change and no new CSS: the row uses the existing `.toggle.wide`, `.seg`, `.muted` and `.small` rules, and the
  server sees the same `spoken_detail` it always has.
- Clients: the phone page and the extension's tab, which is that same page (row `phone-research`, "Same", in
  `ai/BROWSER_EXTENSION_PLAN.md` — no extension code and no new matrix row). The TV has no research page.
- Tests: `ai-backend/tests/js/hear-selector.test.mjs` (the four choices with the current one marked, none with the app
  around, Full marks and posts `full`, Off stops the playing audio and posts `off`, Short while a question waits changes
  only the next question, a refusing storage keeps the choice, the help line follows the level) and
  `docs/screenshots/phone-hear/capture.cjs` (the row is built only without `UtubotNative.startVoice`, a pick marks and
  sticks, nothing overflows at 1440 and 390 px).

### Phone research: cancel (addendum, 2026-12-24, UTB-1078-1)

- Status `cancelled` (`research_tasks.status`, a finished state like `done` and `failed`, `error` "the research was
  cancelled", no answer; no migration because the column has no CHECK), listed in history, never reused from the cache
  because the cache reads only `done` rows.
- A cancelled turn is no part of the thread (UTB-1078-3): it is no parent of a vague follow-up, and `conversation`,
  `known_words` and `thread_about_screen` skip it (its own parent still counts), so its question, scene, answer and
  words stay out of the thread.
- `POST /v1/me/research/{id}/cancel` (owner only; 404 for an unknown or another user's id; 401 without a session) -> the
  task view. A queued or working task becomes `cancelled` and its pipeline stops; a finished task is returned unchanged
  (idempotent).
- The long poll (`GET /v1/me/research/{id}?wait_ms=`) ends at once on `cancelled`, like on `done` and `failed`.
- Cancel stops a running voice job, clears a pending or ready voice of a cancelled task (`speech_state` `none`, file deleted,
  `GET .../speech` 404), and clears only a pending voice of a finished task; a ready voice of a finished answer stays.
- Send after: the phone shell's value (default 3 s, 0 sends at once, at most 10) reaches the page through
  `window.utubotPhone.setSendAfter(seconds)` on every page load. A spoken or typed question, also a follow-up with its
  parent, waits that long with a Cancel before it is posted; chips, "Ask anyway" and "Try again" do not wait.
- `window.utubotPhone.cancel()` and `setSendAfter()` called before the page is ready are kept and delivered by `ready()`.
- Cancel drops a waiting question and cancels a running answer on the server, and says "Cancelled" only when the server
  agreed. Clients: phone page only; the extension row `phone-research` in the parity matrix covers it.
- A spoken `cancel` or `stop` (the whole turn, any case, trailing punctuation allowed) is not sent as a question: it
  cancels the held question or the running answer, stops audio that is playing, and says `Nothing to cancel` when there
  is nothing.

### Intent gate: accidental and partial voice questions (addendum, 2026-12-02, UTB-751)

- Voice input that is accidental or partial is held before anything thinks or speaks. `source: "voice"` or `"listen"` on `POST /v1/me/research`
  and `POST /v1/me/watch/ask` runs the gate; typed text (`source` absent or `text`) is never gated; `force: true` skips it.
- The gate (`intentgate.py`): rules first, no model: empty text, filler and greetings, speech-engine filler on silence (`thank you`, `you`,
  `bye`, `thanks for watching`), the wake phrase alone (`hey jarvis`, `jarvis`, `ok jarvis`; stripped before the other rules). A voice text longer than
  `[intent] tv_audio_max_chars` (400, about 70 words) that does not end with a question mark is held as the show's own dialogue (`tv_audio_suspect`). Then clear by rule
  (no model call): a text that starts with a question word or a command verb (`question-start`) or ends with a question mark (`question-mark`), with at
  least `[intent] min_words` (3) words; a text of 2 words that starts with one is also clear (`question-start`). Texts longer than `judge_max_words`
  (8) are clear (`long`). Texts shorter than `min_words` are held (`short`). A voice text the rules do not decide that repeats the subtitle lines the TV
  reported near the position (`film.subtitles_near` within `[intent] tv_audio_window_s` (90) s of `position_s`, the screen kind not read) is held as the
  show's dialogue (`tv_audio_subtitles`) when at least `[intent] tv_audio_overlap` (0.6) of its words appear in those lines in order. Then, for the rest, one
  fast-tier call with timeout `judge_timeout_s`
  (3 s) answering `{"clear": true|false, "why": "..."}`. The judge holds only when it says `clear: false`, the text has at most
  `judge_hold_max_words` (5) words and no question word or command verb; otherwise the text is clear (`judge-clear`).
  A failed or timed-out judgement is clear.
- Held: `200 {"held": true, "text": <the text>, "reason": <code>}`. No task, no answer model call, no speech, no utterance. Reason codes:
  `empty`, `wake`, `filler`, `tv_audio_suspect`, `tv_audio_subtitles`, `short`, `question-start`, `question-mark`, `long`, `judge-clear`, `judge-unclear`, `judge-timeout`, `judge-error`.
  The kind is `clear`, `unclear` or `accidental`.
- Counters: table `intent_verdicts(day, kind, reason, n)`, counted per verdict. Read with `GET /v1/admin/status` (`intent`: the last 7 days). The text is
  never logged or stored. A held verdict is logged as `intent held kind=<kind> reason=<reason> words=<n> source=<voice|listen>
  start=<question|command|other>`: the decision context, never the text.
- The page (`/phone/`): a held card "I wasn't sure this was a question" with the text in quotes, "Ask anyway" (the same request with `force: true`) and
  "Dismiss". Nothing is spoken, no sound, no navigation; the card lasts 24 h and at most the last 5 are kept in page state.
- Config: `[intent]` in `config.example.toml`, `docs/server.md` ("Intent gate"). Off with `enabled = false`.

### Acknowledged input and blank questions (addendum, 2026-12-04, UTB-786)

- Blank questions: `POST /v1/me/research` with a blank or whitespace `question` answers `400 {"error":"no question"}` (no task, no gate, no
  model call) unless the body has `default_question: true`. Only the page's "What am I seeing?" chip sends that flag.
- Ignored input is never silent. The page shows its notice for `NOTICE_MS` (6 s): `Heard "<text>" and ignored it (<reason>)`. Reasons, from the
  gate's reason codes (`held` replies from PR 495 reuse them): `filler` maps to `sounds like background noise`, `judge-unclear` to `didn't sound like a finished question`, `tv_audio_suspect` and
  `tv_audio_subtitles` to `sounded like the show`, and `short` to `not a question`; `empty` and `wake` map to `empty`; a voice echo of the page's own answer is `my own voice`. A voice turn is an echo only when it has at
  least 3 words, at least 80% of them appear in order (whole words) in the spoken text, and that speech started within the last 120 s. Only
  audio that actually started playing counts (phone answer, the "Listen to the answer" replay, or watch-along remark; a silent answer records nothing). An echo keeps the
  "Ask anyway" card (the watch view, the answer view, the document view and the Conversation view too: every ignored turn draws its card where the notice shows, `heldSection` in `main.js`). Nothing is sent to the research engine for these.
- "Ask anyway" sends the held text as a voice turn (`source: "voice"`) with `force: true`. A forced turn skips the own-voice check (`turnCheck` takes `force`), so it is not ignored a second time.
- A blank voice or typed turn shows `I didn't catch any words` (6 s, the same notice as UTB-783) and sends nothing.
- Clients: phone page (the decision lives in `logic.js` `turnCheck`, the text in `ignoredNotice`, shown by `showNotice` in `main.js`); the held card shows on the home, answer, document and Conversation views and in watch along.
  Extension parity: not applicable, the browser extension has no phone page.

### Phone research: the words lead, chatter, clean transcripts (addendum, 2026-12-02, UTB-758)

- The question is cleaned before anything else (`clean_question`): a phrase of 2 to 8 words repeated 3 or more times in a row
  (ignoring case and punctuation) keeps one copy, a trailing "..." and a cut-off last word that prefixes the word it repeats are dropped,
  leading filler ("um", "uh", "okay so") is stripped. `research_tasks.raw_question` keeps the text as said; `question` is the cleaned one.
  A transcript made only of repetitions of one phrase is stored with `research_tasks.asr_loop = 1` (kept for evaluation) and treated as that phrase.
- Chatter: a cleaned question made only of `[research] chatter_phrases` (default: testing, test, i'm just testing, hello, hi, hey, can you hear
  me, are you there, one two three, okay) is answered with one fixed sentence and `spoken` equal to it, with no planner, search, vision, card or
  link, and no model call. The writer prompt carries the same rule for other remarks.
- The screen is background: the screen context (and the picture) reaches the planner and the writer only when the question refers to it
  (deictic words such as this, he, she, it, here, now, scene, episode, film, movie, show, video, character, actor, song, ending, plus "what am I
  watching" and "who is that" by the vision cues; `refers_to_screen`, `is_visual`). A question without such a reference gets no screen subject.
  The planner returns no queries when no search is needed; then no search runs (step "No web search is needed for this question").
- The writer's rules: answer exactly what the user said, in their language; the screen context is background, never described unless asked;
  the document title comes from the question or its answer, not from the screen.
- Page: the answer title is the document title, else the question (`answerTitle`); the screen line is labelled "Context" and collapsed under the question.
- Clients: phone page only (the TV app has no research UI; extension row `phone-research`).

### Phone push to talk: turns and playback (addendum, 2026-12-02)

- The mic is turn-based. Page views (label, mic look): `idle` neutral mic "Tap the mic to ask"; `wake` (wake word on, the only ambient state) "Say R2T4 or tap the
   mic"; `recording` the mic turns green with a live level ring, a red stop square inside, a running timer (mm:ss) and the caption "Listening. Tap to send.", with a small
   separate Cancel control; after the second tap `transcribing` "Understanding..." (a spinner, mic disabled) until the transcript arrives; `draft` "The recording hit its
   limit. Tap to send." (a wake recording that reached the cap, sent by a tap or discarded by Cancel); `thinking` "Thinking..." (page side, while the answer runs);
   `speaking` "Speaking... tap to stop". Priority: recording, draft, transcribing, speaking, thinking, wake, idle. The state names the shell sends (`voiceState` in bridge.js)
   are these views; the page maps them, no second channel is invented.
- Shell to page (all optional): `window.utubotPhone.setVoiceState(...)` as above, where `listening` now means only "wake word active" (without one the shell
  rests in `idle`); `setVoiceLevel(level 0..1, elapsedS)` while recording; `stopPlayback()`.
- Page to shell (feature-detected, an older shell keeps working): `UtubotNative.playbackStarted()` and `playbackEnded()` bracket every sound the page
  plays (the answer audio, watch-along audio), once when the first source starts and once when the last stops; `UtubotNative.cancelVoice()` ends a
  recording without sending it. The shell maps playback (and its own TTS) to `speaking`; in `speaking` it ignores audio frames (no recording, no voice
  detector, no wake word), and `startVoice()` there only stops playback.
- Tapping the mic while speaking: the page stops all playback (`<audio>` and `stopSpeaking()`), tells the shell, and only then calls `startVoice()`.
- Shell `stopPlayback` call: when a tap arrives while the shell is speaking it calls `window.utubotPhone.stopPlayback()` and begins recording when
  `playbackEnded()` arrives (after 1.5 s anyway); a shell that is told nothing for 3 minutes stops being `speaking`. The page shows `wake` only for a
  shell that has `playbackStarted` (an older shell says `listening` without a wake word). The watch-along view has the same mic and label.
- The page never starts a sound while the user records or waits for the transcript: an answer's voice or a watch-along remark that becomes ready is held
  and played after the turn; after 30 s of waiting it stays text only.
- Microphone release (addendum, 2026-12-02, UTB-715): `UtubotNative.micPause()` is called when a text input or textarea gains focus and
  `UtubotNative.micResume()` 1 s after it loses focus (both feature-detected, no-ops without the shell; a page keeps one pending resume at a time).
  The page also gives the microphone back at once when it sends a question (Send or Enter in the ask bar, a chip, a follow-up; the page has no form,
  so no `submit` event is waited for) and on `visibilitychange` while the document is hidden (UTB-995-1); a resume is sent only while a pause is
  held, never twice. A sent question keeps the microphone back until the field loses focus, and returning to a visible page re-takes the pause while
  a text field still has focus.
  The shell releases the microphone while any reason holds: the page (reason `page`) or another app recording (`AudioManager` recording callback, reason
  `other-app`; a silenced recording of ours counts as taken). The voice loop goes to `idle` while paused; after the other app stops recording the
  shell waits 2 s and reopens the microphone, retrying with back-off 2 s, 4 s, ... up to 30 s while it is still busy. The shell also drops the page's
  reason when the WebView is disposed, when a new page starts (a reload leaves no blur), and when the app leaves the screen (UTB-2149: a field that never
  blurred cannot dictate with the screen off, and the wake word must not stay deaf). Clients: the browser extension has no phone app or microphone (`n/a`).
- Explicit recording (UTB-740). Every user-started recording (a mic tap, a wake word, or a follow-up) runs until the user ends it: nothing ends it on silence, so a
  thinking pause never cuts a sentence. `PromptRecorder` counts samples, not time, so it needs no clock and has no energy gate and no `NO_SPEECH_TIMEOUT` end; energy
  feeds only the level ring and the voiced count. It ends on a second tap (`USER_DONE`), a Cancel (`USER_CANCEL`, discards), the wake phrase said again
  (`WAKE_STOP`, the last 1.5 s are trimmed so the phrase is not sent), or the cap. A wake-started recording ignores the wake word for the first 3 s (the start phrase
  itself); a tap-started recording ignores the wake word entirely. The cap is the phone's Settings setting `max_record_s` (default 240 s): 240 s of 16 kHz mono is about
  7.7 MB, under the server's 8 MiB WAV upload cap (`[speech] max_upload_bytes`). At the cap a tap-started recording is sent as if tapped, a wake-started one is kept as a `draft` the page sends (tap) or discards (Cancel). The old
  silence-based stop is gone and no setting adds it.
- Empty audio is refused, not sent. When a recording ends and its voiced frames are under a minimum, the page shows "I didn't hear anything" and does not call the speech
  route; this text is never spoken aloud. No status or error text anywhere in the page or shell is passed to `speak` — only the final answer (and a watch-along remark) is.
  Clients: phone only (the browser extension has no microphone loop); not an AI feature of either.

### Phone listening starts by itself (addendum, 2026-12-03, UTB-759)

- The phone listens for the wake word as soon as the app opens (after pairing, with the wake word on and the microphone granted), and again when the app
  returns to the foreground. `ListeningLauncher.shouldStart(paired, wakeEnabled, micGranted, alreadyRunning, appVisible, scope)` decides; a second start is
  ignored. A missing microphone permission is requested at the first open; a denial leaves the wake word off until the next app open (no restart loop).
- Settings: turning the wake word on starts listening at once, off stops it (after a capture the user started, once that capture ends). The home screen
  label follows the service state (`Listening` = "Say <phrase> or tap the mic"), never the last tap.
- A tap never changes the wake state: it starts a capture directly; when the capture ends or is cancelled the loop returns to Listening.
- The service is sticky, and `onTaskRemoved` restarts it when the wake word is on. There is no boot receiver: Android 14 forbids a microphone service started
  from boot or the background, so the Settings help reads "The wake word listens while the app is running. Open the app once after a restart."
- Clients: phone only (the TV has no microphone loop; the extension has no phone app); not an AI feature of either.

### Phone stand mode (addendum, 2026-12-25, UTB-2061)

- The app sends `setStand(true|false)` to the page through `window.utubotPhone`; the page calls the handler's `stand(on)` when it is ready, or keeps the
  value for `ready()` when it is not (like `pendingVoice`). A page without `setStand` ignores the call.
- The page calls `UtubotNative.standExit()` when the user taps the page's own exit control; the shell checks the origin (the same `trusted()` check as every
  other bridge call) and then calls its `onStandExit` callback. A shell without `standExit` is detected: the page simply does not call it.
- Clients: stand mode is the phone app and its page only; the TV app and the browser extension have no stand (the extension has no always-on screen), which
  is the parity exception.

### Where the wake word listens (addendum, 2026-12-24, UTB-1790)

- The phone's Settings toggle "Listen only while u·tubot is on screen" (`listen_scope`, `always` or `foreground`, default `always`, the old behaviour) says
  where the wake word listens. With `foreground` the wake word runs only while the app is on screen (`VoiceHub.appVisible`, set by the Activity's ON_START and
  cleared by ON_STOP): leaving the screen ends it through the stop that lets a running capture finish (`ListeningLauncher.shouldStop`), a start is refused
  while the app is not on screen (`ListeningLauncher.mayRun`, which the service also checks at its own start, so the system's sticky restart with no screen
  shuts down), and coming back to the screen calls that stop off, so a capture that outlives the hide leaves the wake word listening. `always` keeps every
  rule above, and the task-removed restart. The scope never ends a capture the user started. The Settings help under the wake word says where it listens in
  either scope.
- The home screen tells the page whether the wake word listens with the screen off (`listensInBackground`, false with `foreground`), so the page's own
  microphone hint follows the scope.
- Clients: phone only (the TV has no microphone loop; the extension has no phone app); not an AI feature of either, and no parity row.

### Subtitle picker of a film (addendum, 2026-11-28, issue 300)

- `GET /v1/films/subtitles?source_key=imdb:tt..[:S1E2]&file_name=<stream file>&size=<bytes>&lang=<viewer language>` -> `{"subtitles":[{"id",
  "lang","name","score","hash_match","best"?}]}`: the add-on's subtitles in the viewer's language, then English, each best release match first
  (`best` marks the first); other languages are not listed. 400 for a bad key, 404 when none, 502 when the add-on fails. Signed-in users only.
- `GET /v1/films/subtitles/{id}.vtt?source_key=&file_name=&size=` -> the listed subtitle as WebVTT (`text/vtt`). The TV names it by the
  id of the list, never by an address; the server looks the id up in its own list of that stream and downloads it with the same guarded client
  as the film cuts. The add-on's lists and files are cached in memory for an hour (64 entries), shared with the cut builder.
- `POST`/`GET /v1/films/subtitles/{id}/sync?source_key=&file_name=&size=` -> the sync of that listed subtitle against the stream: the job's
  state, the verdict and the one line for the viewer ("Subtitle sync" below). Signed-in users only.
- `GET /v1/films/subtitles/fit?source_key=&file_name=&size=&lang=&duration_ms=` -> every listed subtitle scored against the
  words already heard of that release, with the one to apply at once ("Subtitle sync", "Scoring every listed subtitle at
  once" below). Signed-in users only.
- The TV (`UtubotFilmSubtitlesController`) side-loads the file as a text track merged with the stream, applies the viewer's delay by shifting
  the cues of its copy, and keeps the choice and the delay per title on the TV. Clients: TV only (no film player in the browser extension).

### Subtitles in capitals (addendum, UTB-1109)

- The server sends a subtitle as the provider wrote it and never changes its case: no route rewrites the text of a cue. The TV alone converts
  the track it shows when that track is written in capitals, so the same file reads in sentence case on the screen and untouched on the server.
- The conversion is the rule `UtubotSubtitleCase` (sentence case: the first word of a sentence and of a line, `I` and its contractions, the
  built-in and the names learned from the track's own mixed-case cues, Turkish and Dutch), pinned by the shared vectors
  `ai/subtitle_case_vectors.json`, read by `UtubotSubtitleCaseTest`. A track is all caps when more than half of its cues with at
  least six letters are at least 80% upper case; a tie has no verdict and each cue is then judged alone.
- The TV converts the cues as it shows them (`SubtitleManager.toShow`, for the file's own tracks and for the internet's alike, both through the
  same text output): the same cues at the same time and place, with their size and alignment, and every other track (a mixed-case one, a picture
  track) is left alone. Subtitle files are never rewritten.
- The TV's own copy of the track carries the same converted text: the captions it uploads for a film cut and the subtitle lines of the screen
  report are read through a reader of the session's own (`UtubotFilmCaptions`).
- The switch is the device-only setting `subtitle_case` (`UtubotSettings.isSubtitleCaseEnabled`, on by default, never synced): it decides for the
  track on the screen at once, and the track the player selects is the one converted (`PlayerUIController.onTrackSelected`).
- Clients: TV only (the browser extension has no film player: `ai/BROWSER_EXTENSION_PLAN.md`, row `film-captions`).

### Film subtitles: remembered choice, request and every track (addendum, 2026-12-03, UTB-770)

- `GET /v1/films/prefs/subtitles` -> `{"default":{"on","lang","last"},"titles":{"<title id>":{"on","lang","last"}}}`. `last` is `null` or
  `{"kind":"embedded"|"addon","lang","release"}` (`release` is a short label, never an address). A new user reads `{"on":true,"lang":"","last":null}`:
  an empty `lang` is "no language of its own", so subtitles are on in the language of the TV that reads the document (UTB-1246).
  `PUT` the same document keeps the whole document (the newest wins); `400 {"error"}` for a value that is not valid (a bad code, kind, flag, size or
  more than 500 titles). Stored in `film_prefs.subtitle_json` (additive column, `''` until the first save). Signed-in users only.
- `GET /v1/films/subtitles` takes `fresh=true` to ask the add-on again instead of its one-hour cache (the TV's "Request subtitles").
- TV: whether subtitles are on is one global state — the account default, the last On or Off the viewer chose anywhere, which wins over every
  title's entry (UTB-1319, the owner's "remember on/off state globally"). The remembered choice is kept per release, per series or film (an
  episode with no choice of its own takes the one of its series) and as that account default. While the state is on the title's entry picks the
  language and the track only — a title entry that says off is read for its language, so turning subtitles back on comes on in the language the
  title had — and a title with no entry of its own takes the default's language. Its language is the one the viewer chose; with none it is the
  player's subtitle language of the settings (the device's), else English. While the state is off every film opens with nothing on, whatever the
  title entries say. A film opens with that track on as soon as the track exists (the file's own first, then the internet's); the TV reads the
  embedded text tracks of the stream (all of them, forced and SDH flags, codec; PGS is listed as "image subtitles (not supported)") on track
  change and again at 5 s and 20 s.
  The Subtitles menu entry of the u-tubot menu opens the list, "Request subtitles" asks with `fresh=true`, "Off" turns the track off. The film is
  not paused by any of it. Clients: TV only; the browser extension has no film player (see the parity matrix in `ai/BROWSER_EXTENSION_PLAN.md`).

### Subtitles for every episode (addendum, 2026-12-03, UTB-771)

- `[films] subtitles_urls` is the ordered list of subtitles sources (Stremio add-on style, `<base>/subtitles/<movie|series>/<id>.json`);
  `subtitles_url` stays the first one. The same sources serve the picker and the cut builder.
- Per source the queries go in this order, and a query is made only while the ones before it found nothing usable (a subtitle with an
  address, the episode asked for, the viewer's language then English): (1) the id form `tt..:S:E`; (2) the OpenSubtitles file hash, sent as
  `videoHash=<16 hex>&videoSize=<n>` when the cut builder can read the stream (two 64 KiB range reads through the film seek proxy, the
  film's guards, cached per release, never stored); (3) the neighbour episode `tt..:S:E-1`, whose release must name the catalogue title of
  the episode asked for (whole words, in order); (4) the episode's own IMDb id from the catalogue, `/subtitles/series/tt<episode>.json`;
  (5) the absolute order number `tt..:1:<n>` for a season after the first. A timed subtitle must still fit the release (`check_timing`).
- The catalogue is `[films] meta_url` `/meta/series/<imdb>.json` (`meta.videos[]`: season, episode, name, the episode's id); read only when the
  id form fails; specials (season 0) are not numbered. Only the series' IMDb id leaves the server for it.
- `GET /v1/films/subtitles` answers `{"subtitles":[...],"attempts":[{"source","how","count"}],"reason"?}`. `how` is `id`, `hash`, `neighbour`,
  `episode_id` or `absolute`; `count` is the usable subtitles of that query. `reason` is set when the list is empty, in plain words: "No
  subtitles found: tried <source> by id, <source> by neighbour episode, ..." (or "Subtitles were found but none fits this stream. <why>").
  Optional `duration_ms` (the release length) applies the timing check to the list; `show_all=true` lists the subtitles whose timing does
  not fit with `may_be_out_of_sync` (the TV never switches such a subtitle on by itself). Without `duration_ms` only the address and the
  language are checked. The file route `GET /v1/films/subtitles/{id}.vtt` searches every query the same way.
- Clients: TV only (the film player). Parity: not applicable to the browser extension.

### Episode names (addendum, 2026-12-03, UTB-772)

- `GET /v1/films/episode-title?imdb=tt..&season=S&episode=E` -> `{"name":"..."}`: the episode's name from the series meta of `[films] meta_url`
  (Cinemeta by default; `meta.videos[]` with `season`, `episode`, `name` or `title`), kept in `film_episode_titles(title_id,season,episode,name,updated_ms)`.
  `""` when the meta has no name for it (not stored). `400` for a bad id or numbers, `502` when the meta cannot be read. The TV asks it only
  when its own names give none.
- `POST /v1/films/episode-title` `{"imdb","season","episode","name"}` keeps a name the TV found (trimmed, at most 200 characters) and answers
  `{"name"}` with the name kept. The same user-token rule as the other film routes.
- Title of an episode: `"<Series> · S01E22 · <Episode name>"` (`EpisodeTitle.format`, zero-padded, no double spaces; the name is left out
  only when unknown). The TV's chain: the series meta in memory, the name kept on the TV per episode, the release file name after its SxxEyy
  tag, and only when all three are empty the server (one call, then kept). `open(Stream)` starts the player at once when the film already
  carries an episode name; without one it keeps the server lookup. The player title, the phone's "Now on TV" `film.name` and the research
  subject use it.
- Clients: TV only (films play in the TV app). The extension has no film player; its row is in the plan's parity matrix.

### Episode lists on the server (UTB-1005, checkpoint 1 of the watch-progress design)

- `GET /v1/films/episodes/{title_id}` (any signed-in user; a bad IMDb id is `400`) -> `{"title_id","fetched_ms","ok_ms","episode_count","error","episodes":[{"season","episode","name","released_ms","synopsis","imdb_id","runtime_min","still","score","score_source","votes","guest_stars"}],"cast"}`.
  The list of one series from `[films] meta_url`, kept in `film_episodes(title_id,season,episode,name,released_ms,synopsis,imdb_id,runtime_min,still,score,score_source,votes,guest_json)` with one row per
  series in `film_episode_lists(title_id,fetched_ms,ok_ms,episode_count,error,cast_json)`. Specials (season 0) are left out, as on the TV.
  A series with no list yet is fetched once by the route; a failed fetch answers `error` and no episodes. `season` and `episode` query
  parameters (both or neither; one alone is `400`) or the path `GET /v1/films/episodes/{title_id}/{season}/{episode}` name an episode
  page: only then its guest stars are asked slowly and cached for 30 days, and the selected episode carries them. A slow or failed source
  delays the answer by at most `[films] tvmaze_timeout_s` (2 s by default).
- The per-episode details (`synopsis`, `imdb_id`, `runtime_min`, `still`, UTB-1255) come from the same catalogue answer: `meta.videos[]` `description` (or `overview`),
  `imdb_id`, `runtime` ("45", 45, "45 min" or "1h 5min" are whole minutes) and `thumb`. A field the catalogue leaves empty is kept empty; `still` is kept only as an
  https address with a host (a screen may load it on its own). `synopsis` is cut to `[films] episode_synopsis_chars` (500). The columns are additive (nullable); a list
  refreshed without them keeps them empty.
- The episode's score, source, votes and guest stars (UTB-3565) are additive nullable columns `score`, `score_source`, `votes` and `guest_json`: an absent
  score or vote count is null, never 0, and `score_source` is empty when no score is known. A score names its source (`IMDb` or `TVmaze`); the IMDb score wins
  when known. Guest stars are `[{"name","role"}]`, at most `[films] episode_guest_max` (10), from TVmaze's `/episodes/{id}/guestcast` only when an episode page opens.
  TVmaze (`[films] tvmaze_url`) fills a missing synopsis from its `/shows/{id}/episodes` `summary` with the HTML removed (the catalogue's own description is
  kept);   episodes match by the series IMDb id (`/lookup/shows?imdb=`) plus season and episode, and names whose whole-word sets differ do not match (a different numbering
  gives today's page; a shared substring, as in "Pilot" and "Pilot Part 2", is not a match). TVmaze is asked at most `[films] tvmaze_max_calls` (20) calls in `tvmaze_window_s` (10 s), cached `tvmaze_cache_days` (30) in
  `film_tvmaze` and `film_episode_guests`; a failure keeps what was cached and records the error, delaying the answer by at most
  `tvmaze_timeout_s` and never losing the list.
- The IMDb score and votes of the owner's series and their episodes come from IMDb's daily files (`[films.ratings] imdb_ratings_url` and `imdb_episode_url`,
  `title.ratings.tsv.gz` and `title.episode.tsv.gz`): the daily pass in `FilmsLibrary.run` (`FilmRatings.refresh_daily`) checks free disk
  (`imdb_min_free_bytes`) first, streams both files keeping only rows of the series in the owner's lists (kept episode lists, series progress, series titles and
  episode states), deletes the downloads, and keeps `film_imdb_ratings(title_id,imdb,votes,fetched_ms)` and
  `film_imdb_episodes(title_id,season,episode,episode_id,imdb,votes,fetched_ms)` plus its state in `film_imdb_state`. Episodes match by the series IMDb id plus
  season and episode; a catalogue episode's own IMDb id that disagrees with the file's mapping is not matched. A failure keeps the old rows and records the error;
  the pass is due after `imdb_max_age_s` (a day) and a failure is asked again after `imdb_retry_s` (an hour).
- The cast (`cast`, UTB-1094-2) comes from the same catalogue answer: `meta.cast[]` is a list of names or of objects with `name` and optional `character`; each entry
  becomes `"Name (Character)"` when the character is named, else `"Name"`; duplicates are dropped; at most 30 entries are kept. The column `cast_json` is additive
  (`TEXT NOT NULL DEFAULT ''`); an old row without it reads as `[]`. A failed refresh keeps the old cast.
- Refresh: on every series progress write (`PUT /v1/films/progress`) whose list is missing or a day old, in the background; and daily in
  the loop of `FilmsLibrary.run` for every series with a live progress row or a watched episode. A list is due after
  `[films] episodes_max_age_s` (a day); a failed one is asked again after `episodes_retry_s` (an hour). One progress write starts at
  most `[films] episodes_kick_max` (5) background fetches; the rest wait for the daily pass.
- A failed or empty answer (HTTP error, not JSON, no episode) never replaces a good list: it stores `error` and `fetched_ms`, and keeps
  `ok_ms` and the episodes.
- Clients: the TV reads this route for the selected episode's synopsis, score with its source and guest stars (`GET /v1/films/episodes/{title_id}/{season}/{episode}`, UTB-3566, "Episode details on the TV" below); it never shows `votes`. The browser extension has no Continue watching and no film player. Parity: not applicable to the browser extension.

### Episode details on the TV (addendum, 2026-12-20, UTB-1255; UTB-3562 and UTB-3566, 2027-01-01)

- The series details screen (`FilmDetailsActivity`) leads with the selected episode in the header beside the poster: the series name as a small line, then
  "S6 E18 · <episode name>" as the title (the card's title without its own "Episode N:"; the season and number are unpadded), the line "air date | runtime"
  (`released_ms` as "Mar 1, 2020", "45 min"), the episode description up to 8 lines — or the plain line "No description for this episode in the catalogue."
  when the catalogue has none — the still when the catalogue has one (https only), then Play, Cuts and the state chips. The separate "Episode details" block
  under the pickers is gone. The episode picker cards carry the same air date and runtime under the title.
- A "Series" block under the streams shows what the header showed before: the year, runtime and scores line, the score chips, and the series plot, plus
  "Cast: …" (the first 8 names), "Genres: …" and "Director: …" when the catalogue answer has them. A "Series info" button after Cuts moves the focus to
  this block. A film keeps its page (title, facts, scores, plot, Play, Cuts and the streams beside the poster).
- `UtubotFilmsCatalog.parseItem` also reads the series' `genres` (or `genre`), `cast`, `director` and `writer` as lists of names: entries are strings or
  objects with a `name`, empty entries are dropped; `Item` carries them through its second constructor (the old constructor keeps empty lists), and the
  screen shows cast, genres and director, never writer. No new request: the catalogue answer already carries them.
- The data is the series' episode list the TV already keeps (`UtubotFilmsProgress.rememberEpisodes`, prefs `utubot_films_episodes`), which stays
  `[[season,number,title,releasedMs],...]`: the episode details are not kept in the prefs (nothing reads them back and the list is never pruned); a list
  an earlier build of this feature stored with details reads as well. The catalogue details come from
  `UtubotFilmsCatalog.meta("series", id)` (`meta.videos[]` with `description`/`overview`, `released`, `runtime`, `thumb`), the same catalogue the server's
  `GET /v1/films/episodes/{title_id}` reads.
- The episode page also asks the server for the selected episode (`GET /v1/films/episodes/{title_id}/{season}/{episode}`,
  `UtubotClient.filmEpisodeDetails`) off the main thread after the page is shown, and again when the selected episode changes. Under the episode's
  title line it shows the score with its source (`IMDb 8.4` or `TVmaze 7.8`), and under the description `Guest stars: name (role), ...` with the first
  6 names; when the catalogue left the description empty, the server's non-empty `synopsis` replaces the plain no-description line. The answer lands
  after the page is drawn and changes only the text of those three views: the focus and the Play and Cuts buttons stay as they are. A missing score
  (null or 0), source, guest stars or synopsis shows nothing for that value; a failed or unreachable server leaves the catalogue's own description and
  no score or guest stars. `votes` is not shown. No new endpoint: the route the server already answers.
- A still is loaded only from an https address with a host (`Episode.httpsOnly`); an http address is not shown, and an address that is not a readable web
  address is dropped without costing the rest of the episode list. The air date is the catalogue's day (UTC), never the device's. No new endpoint and no new
  request: the screen reads what the catalogue answer already carried.
- The episode a series opens on is decided by one pure rule, `UtubotSeriesPick` (no clock, store or network; inputs the episode list, the card's season and
  episode with 0 for none, a `Known { Entry entry(Episode); boolean marked(Episode); }` lookup and `nowMs`; output the episode and a reason word). In order:
  (1) the card's episode when it is in the list, or, when that episode is finished (a progress row at 90 % or a Watched mark), the first aired, unfinished
  episode after it (`card`, `card_finished_next`); (2) with no card episode, the newest row that is finished or has 30 s or more: started gives that episode
  (`resume`), finished gives the first aired, unfinished one after it (`next`); (3) with no such row but marks, the first aired, unfinished episode after the
  last marked one (`after_marks`); (4) with nothing known, the first aired episode (`first`); (5) when no aired, unfinished episode follows the anchor, the
  anchor episode itself (`finished_last`). An empty list gives null. `pickInSeason(season)` gives the newest started episode of that season, else the first
  unfinished one after the season's last finished one, else its first episode. `FilmDetailsActivity.onMeta` picks the series' episode with it and logs one
  line in tag `UtubotFilmDetails`: `pick: <title id> SxxEyy reason=<word>`; the season buttons use `pickInSeason`. An episode card's tick and the screen's
  watched check read a finished row or a Watched mark (`UtubotFilmStates.isOn`).
- Clients: TV only (films and series play in the TV app). Parity: not applicable to the browser extension (no film player, no series screen); the row is in the
  plan's parity matrix (`ai/BROWSER_EXTENSION_PLAN.md`).

### Continue watching on the server (UTB-1055, checkpoint 3 of the watch-progress design)

- `GET /v1/films/continue` (signed in; another user's rows never appear) -> `{"seq","generated_ms","more","items","hidden","episodes","watched_ids"}`. The answer is `derive_continue` (`film_continue.py`) over the user's `film_progress` rows, `film_states` watched rows and the stored episode lists, at the server clock. `watched_ids` is the sorted set of the user's watched ids (`film_states` `watched` rows: a film's title id, or an episode id `<imdb>:<season>:<episode>`) and is covered by the ETag, so the TV reads the authoritative watched set from the answer instead of merging its local watched states.
- `seq` is the top progress seq the list was computed from. `ETag` is a strong hash of the answer without `generated_ms`; `If-None-Match` with the same ETag (or `*`) answers `304` with the ETag and no body.
- `items` (at most 100, newest first; `more` is true when cards were left out): `{"title_id","type","name","poster","kind":"resume"|"next"|"finished_unknown","id","season","episode","episode_title","position_ms","duration_ms","updated_ms","device","reason"}`. `reason` is `episodes_unknown` on a `finished_unknown` card and `null` otherwise.
- `hidden`: every other title with a live row, `{"title_id","name","reason"}` with a reason from `dismissed`, `film_finished`, `series_complete`, `waiting_for_air_date`, `below_floor`, `unsupported_id`. A live row of a video shorter than `MIN_FINISH_DURATION_MS` (two minutes, an error clip pulled from Stremio) never anchors a card; a title with no other anchor is `below_floor`.
- `episodes`: the stored episode list of every series with a live progress row whose list exists, by IMDb id: `{"season","episode","name","released_ms"}` per episode (`released_ms` is null when the list has no air date); a series whose list is missing has no entry. The ETag covers it, so a new list changes the ETag.
- A series whose list is missing or a day old starts one background fetch per call (at most `[films] episodes_kick_max`); the answer never waits for it. Until the list exists a finished anchor is `finished_unknown`.
- TV (UTB-1661, UTB-793-2): the Continue watching row of the Films section draws from this answer. After each watch progress round the TV fetches the list with its stored ETag and keeps it as its copy (`UtubotFilmsContinue`, prefs `utubot_films_continue`); `BrowsePresenter.showFilmsRows` and `filmsTitleIds` hand `UtubotFilmsContinue.load(appContext)` to `UtubotFilmsBrowse.libraryRows`, which draws one poster per card in the server's order — a film in progress, a series on its next episode ("Next: S01E13 …"), a finished series with no list ("S02E12 finished") — and the card carries the episode, so the details screen opens on it. Each card becomes a `UtubotFilmsProgress.Row` (`UtubotFilmsContinue.rows`), so the line under a poster is worded by the one rule. A 304 only moves the fetch time; a failed fetch keeps the copy. The copy is drawn while it is fresh (`now - fetched_at <= UtubotFilmsContinue.FRESH_MS`, six hours) and while this TV holds one: a TV that never fetched an answer, or one that has not reached the server for six hours, draws the local rule (`UtubotFilmsProgress.continueRow`) plus Stremio's own resume rows — the offline fallback, and the rule a build without a server keeps. A title with a change queued on this TV (`UtubotFilmsProgress.pending`) is drawn from the local rule instead of its card, and left out when the local rule has no row for it, so a just-watched episode stays visible and a just-removed one stays out until the next sync. Episode data carried by the answer (the top-level `episodes` map; the TV parser also accepts a list on a series card or `[season,number,title,releasedMs]` tuples) fills this TV's episode cache (`UtubotFilmsProgress.rememberEpisodes`) and the card's `episode_title` its episode-name cache, so the offline fallback row and episode names read the server's copy; the details screen still parses the catalogue itself. While the copy is fresh the TV draws queued local titles with the answer's `watched_ids` and does not merge this TV's watched-state store (`UtubotFilmStates`) into the Continue row; the offline fallback (`UtubotFilmsProgress.continueRow`) reads this TV's progress watched marks and `UtubotFilmStates.watchedIds()` as before, so all TVs agree once they share one answer. The per-TV catalogue fetch (`UtubotFilmsEpisodes.refresh`) is not run while a fresh server copy is available and stays the offline fallback. Every build logs one line in tag `UtubotFilms`: `continue: source=server|local cards=N`.
- Clients: the TV draws the row from it (above); the web renders it in a later slice. Parity: not applicable to the browser extension (no Continue watching, no films section).
- Seen devices (`film_continue_seen.py`, UTB-4049): a paired device that fetches the list (also a `304`) records `seq` and `at_ms` in `film_continue_seen(user, device_id, seq, at_ms)`, primary key `(user, device_id)`; a caller without a device token (`auth.device_id_of`) is not recorded. `behind(db, now_ms, after_ms)` names each device whose stored `seq` is below its user's newest progress `seq` for longer than the wait (`[films] continue_seen_wait_hours`, 24 h) and whose token still exists and was used since that change (`device_tokens.last_used`); a revoked token or a device not used since the change is off. Each entry carries `user`, `device_id`, `device` (name), `age_ms` (age of its last fetch) and `missed` (newest seq minus stored seq). The admin Services page (`#/services`, `GET /v1/admin/services` `continue_behind`) shows one plain line per device; no progress row is changed.
- Daily consistency check (`film_continue_seen.py`, UTB-4226): `consistency_findings(db, now_ms, after_ms, users)` reuses `behind` and adds a plain `message` per device naming its name, missed changes and the age of its last fetch; within the wait it produces no finding, and with `users` only active accounts are reported. `check_consistency(svc)` runs it for `auth.user_names()`, logs each finding as a warning and returns them; the daily loop (`FilmsLibrary.run`) runs it once per `[films] continue_seen_check_s` (86400 s). `GET /v1/admin/continue-consistency` (admin only) answers `{"findings":[...]}` and `utubot films continue-check` prints the same; no progress row is changed.

### Stremio library import (addendum, 2026-11-28, issue 308)

The owner's Stremio watch state is copied into the per-user films store (the **My list** and **Continue watching** rows the TV reads). Import
only; a two-way sync is a later investigation. The owner signs in once on the web; the server keeps only the Stremio auth key (encrypted in the
secret store as `films_stremio_auth`, server-side only, never delivered to a TV and never the password).

- `POST /v1/films/stremio/login` `{"email","password"}` (signed-in users only) -> `{"ok":true}`. Logs in to Stremio (`POST https://api.strem.io/api/login`,
  `{"type":"Login","email","password","facebook":false}`), keeps the returned `result.authKey`, forgets the password. `400` for a bad email/password or a Stremio
  auth failure (`{"error": message}`), `502` when Stremio answers in an unreadable shape.
- `POST /v1/films/stremio/import` (signed-in users only) -> `{"watchlist","resume","watched","unmapped","items":[{id,type,title_id,name,poster,season,episode,position_ms,watched,last_watched}]}`. Reads the library with the stored key (`POST https://api.strem.io/api/datastoreGet`,
  `{"authKey","collection":"libraryItem","ids":[],"all":true}`), maps it, and writes the films store. `400 {"error":"connect your Stremio account first"}` when no key is stored,
  `502` on a Stremio error. A movie maps to one film entry (id = IMDb id, `state.timeOffset` ms as `position_ms`, watched when `timesWatched` or `flaggedWatched` is above 0); a
  series gets a resume entry for the episode in `state.video_id` (id = `imdb:season:episode`, `position_ms` from `timeOffset`, ignored below 1 s) and a
  watched entry per episode its `state.watched` bitfield proves (the anchor episode, and every set bit when the anchor is in season 1 at index
  `episode - 1`; other bits need the series' video list, which the library does not carry). Removed items are skipped; an id that is not an IMDb movie
  or series is counted in `unmapped`.
- `POST /v1/films/stremio/import` also keeps the result per user (`films_library`); the server reads the library again once a day.
- `GET /v1/films/library` (signed-in users only) -> `{"connected","synced_at","watchlist","resume","watched","unmapped","items":[...as in the import, plus last_watched_ms],"continue":[{id,type,title_id,name,poster,season,episode,position_ms,duration_ms,mtime_ms}]}`.
  The kept library, with no Stremio call (a connected account never read is read once). `connected:false` with empty lists without an account. `continue` is Stremio's Continue watching
  (`LibraryItem::is_in_continue_watching` and `continue_watching_preview.rs` in stremio-core): type not `other`, not removed unless `temp`, `timeOffset` above 0, newest `_mtime` first, at most 100.
  A series that finished an episode stands on the next one with `position_ms` 1. The TV copies it when the films home opens and on the settings-sync cycle; no button.
- `GET /v1/films/catalogs` -> `{"connected","rows":[{"key","title","addon","type","genres","pageable","default_genre"}]}`: the catalog rows of the user's Stremio add-ons in Stremio's order. The server reads the account's add-on collection with the stored auth key (stremio-core `AddonCollectionGet`, answered with `{addons:[{manifest,transportUrl,flags}]}`) and takes the catalogs of each manifest that lists the `catalog` resource; a catalog that needs an extra other than `genre` (search, Stremio's last-videos list) is left out, and a required `genre` (Cinemeta's New is by year) starts on its first option. Cached (`[films.stremio] catalog_rows_ttl_s`); a failed read keeps the rows it had. **Without a Stremio account** the rows are those of the public catalogue (`[films] meta_url`, its `/manifest.json`), `connected` is `true` here and in the search below (rows can be read), and nothing about the user is sent; `GET /v1/films/library` and `/v1/films/stremio/status` still say that no account is connected.
- `GET /v1/films/catalog?key=&skip=&genre=` -> `{"key","skip","items":[{id,type,name,poster,year}],"has_more"}`: one page of a row, read from the add-on at `{base}/catalog/{type}/{id}[/genre=..&skip=..].json`. The TV names a row by `key`, never by address (the server only fetches rows it found in the collection); entries without an IMDb id are left out; cached (`catalog_page_ttl_s`). `POST /v1/films/catalogs/refresh` drops the cache.
- `GET /v1/films/search?q=` -> `{"connected","rows":[{"key","title","addon","type","items":[{id,type,name,poster,year}]}]}`: the search rows of the user's own add-ons, those whose catalogs declare the `search` extra, read at `{base}/catalog/{type}/{id}/search={q}.json`. `Movies` and `Series` (first add-on per type, the better match first) then the other add-ons' rows; each row keeps the add-on's order, poster-less titles last. Without a Stremio account the public catalogue is searched.
- **Library states (issue 351; the u·tubot server is the source of truth).** Per user and title: `want_to_watch`, `watched` (a film, or one episode of a series by `video_id` `<imdb>:<season>:<episode>`), `liked`, `disliked`. Liked and disliked exclude each other (turning one on writes the other off); watched combines with either; only watched belongs to an episode; a series is not watched as a whole. Each row keeps `on`, `changed_ms`, `origin` (`tv`, `web`, `stremio`) and `seq`, a per-user counter that is the cursor of the change feed. The newest change wins: a write older than the stored row (or, for liked and disliked, older than a newer opposite) is ignored and answered `stale`; a client clock more than 5 minutes ahead is clamped.
  - `GET /v1/films/states` -> `{"seq","more","items":[{title_id,video_id,state,on,changed_ms,origin,seq,type,name,poster}]}`: every state that is on. With `?since=<seq>` it is the feed after that cursor, removals included (`on:false`); `more` is true when the page (5000 rows) was cut.
  - `PUT /v1/films/states` `{"title_id","state","on","video_id"?,"type"?,"name"?,"poster"?,"origin"?("tv"|"web"),"at_ms"?}` -> `{"ok","changed","stale","seq"}`. `400` for an id that is not an IMDb id, an unknown state, or a state that has no meaning for the title (a poster outside `[films] poster_origins` is not stored).
  - `DELETE /v1/films/states/{title_id}?origin=` turns off every state of the title and its episodes -> `{"ok","cleared"}`.
  - `GET /v1/films/states/titles` -> `{"titles":[{title_id,type,name,poster,changed_ms,states:[..],watched_episodes:[..]}]}`: the library for the web page (Films, under More).
  - TV: a copy in `utubot_film_states` shows a toggle at once and queues it; each films sync round sends the queue then takes the feed. The details screen and the poster menu carry Want to watch, Watched (the shown episode for a series), Like and Dislike; the Films section adds the rows Want to watch, Watched and Liked; disliked titles are hidden from catalog and search rows unless the device setting `films_show_disliked` is on (device-only, not synced). Stremio has no like or dislike, so those stay in u·tubot.
- **Watch progress (UTB-801, TV half step 1; the server half is UTB-801 on the backend).** A resume position per playable id (a film's IMDb id, an episode `tt...:season:episode`) is kept on the server and shared by every TV, Stremio and the web. TV: `UtubotFilmsProgress` keeps an `Entry` with `device` and `removed`; a local save or removal is queued (`pending`) and `merge` takes the server's copy without queuing it; `UtubotFilmProgressSync.sync(store, source, deviceName)` sends the queue in batches of 50 (a 400 drops that batch and logs), then pages the feed from the stored `seq`; `UtubotProgressSendPolicy` sends while playing at most every 20 s and every other reason at once. The wire of the endpoints (`PUT`/`GET /v1/films/progress`, `DELETE /v1/films/progress/{id}`) is the one in the server half; the TV's HTTP client and the player wiring come in step 2.
- **Watch progress (UTB-801, TV half step 2).** HTTP: `UtubotClient.putProgress` (`PUT /v1/films/progress`, body `{"items":[{id,title_id,type,name,poster,season?,episode?,position_ms,duration_ms,updated_ms,device}]}`, season and episode only for an episode), `progress(since)` (`GET /v1/films/progress?since=`, one page of `{seq,more,items}`; the items carry `removed` and `seq`), `deleteProgress(id)` (`DELETE /v1/films/progress/{id}`, the server dismisses the title and keeps episode positions). The same auth and timeouts as the other calls; a 400 is `UtubotFilmProgressSync.Refused` (through `UtubotFilmProgressSource`, the real `Source`). A removal is sent only as the DELETE, never as a PUT item. `UtubotFilmProgressSync.runInApp(context, minAgeMs)` runs one round (not before `minAgeMs` since the last one) and `flushAsync` sends the queue now on the IO executor. The device label is `UtubotFilmProgressSync.deviceName(context)`: `<model> (<4 hex of the token hash>)`, not the bare model.
- **Watch progress removal (UTB-816, UTB-3564).** Removing a title from Continue watching never touches a finished entry or an episode position. `UtubotFilmsProgress.removeFromContinue` stores and queues only a title-level removal whose id is the title's IMDb id; episode entries stay live with their positions, so opening an episode later resumes. The server's `DELETE /v1/films/progress/{id}` does the same: an episode removal writes the title-level removal row (`id` equal to `title_id`, `removed:true`, position 0) and keeps the episode row, while a film's id is its title id. The row hides a title whose title-level removal is at or after the title's anchor (its newest entry that is finished or at or above the 30 s floor; UTB-1018), so a "Next:" card is hidden by it alone, a later start under the floor does not bring it back, and only progress strictly newer than the removal does. A remote removal at an equal time replaces the local row even with a larger position, but never overwrites a watched entry (merge returns false), and a film marked watched keeps its mark when removed.
- Send floor (UTB-821): `UtubotFilmProgressSync` does not send an unwatched position below `MIN_RESUME_MS` (30 s); such an entry leaves the queue and the local copy stays as it was. A watched mark, whatever its position, and a removal are always sent. So a 3 s start cannot overwrite the 40:00 another TV stored.
- Continue watching, finished series (UTB-1004, review UTB-1009). One anchor per title: its newest started or finished entry; an entry under 30 s that is not finished never anchors, so it never hides a title. A started episode earlier than the furthest finished or started episode takes over the card only when it played at least `MIN_REWATCH_MS` (5 minutes) or `REWATCH_SHARE` (a fifth) of its length; its own row's finished state decides whether it is skipped, and its position stays, so the episode itself resumes (UTB-3564). A started anchor is a resume card (kind `resume`). A finished episode keeps its series with the first aired episode after it that is not finished (kind `next`, subtitle `Next: S01E13 ...`, skipping finished episodes); with no list, the card is kind `finished_unknown`, subtitle `S02E12 finished`. The series leaves when no unfinished episode is left or none has aired. A removed title stays out. Missing or stale (older than 24 h) lists are fetched in the background from the catalogue's series meta (`UtubotFilmsCatalog.meta("series", id)`), at most one request per title per 10 min (`UtubotFilmsProgress.claimEpisodeRequest`; an interrupted request gives its slot back, `releaseEpisodeRequest`), off the main thread through `UtubotRx`. The Films episode fetch runs after the sync round outcome (`BrowsePresenter.updateFilmsRows`), so a series that arrives by sync gets its list in the same open. The list is `utubot_films_episodes[titleId]` as a plain array `[[season,number,title,releasedMs],...]` (what an older build reads); its time is `utubot_films_episode_times[titleId]`. The wrapped format `{"at","episodes"}` of an earlier build is read and migrated on read. Each title the row considers logs one line, tag `UtubotFilms`, format `continue: <title_id> "<name>" shown kind=<resume|next|finished_unknown> anchor=<SxxEyy|film|none> episodes=<n> [next=<SxxEyy|none|unknown>] source=local` or `continue: <title_id> "<name>" hidden reason=<dismissed|below_floor|film_finished|series_complete|waiting_for_air_date> anchor=<...> episodes=<n> source=local`.
- Old dismissals (UTB-821, fixed UTB-830): the old `utubot_films_dismissed` store is migrated once (flag in the sync prefs) to title-level removals dated by the old removal and queued. A title is skipped when any stored entry of it, episodes included, is newer than the old removal, or it has a finished mark. A migrated removal is flagged in the queue; before it is sent the round pulls the feed (`pull`), and the removal is dropped when the merged store holds anything newer than it for the title or its episodes. The DELETE is dated by the server, so a removal sent without this check would hide newer progress. Ordinary removals are never flagged and are sent at once. The store is then cleared.
- Stremio rows (UTB-821): a Stremio Continue row whose title has a title-level removal at or after the row's `lastWatched` is hidden (`UtubotFilmsProgress.dismissedAfter`), like the progress rows.
- Triggers: a film's save in `VideoStateController.saveFilmProgress` asks `UtubotProgressSendPolicy.sendNow` with PLAYING on each tickle (the existing minute tick, no new timer), PAUSED from `onPause`, FINISHED from `onPlayEnd`, EXIT from the engine release; a due send is `flushAsync`. Pulls: `UtubotFilmsLibrarySync.outcomeInApp` runs the progress round after the states round (at most every 5 minutes on the settings cycle, at once on the films browse after its 60 s age); a failed round is logged (`UtubotFilms` tag) and retried at the next one. Removal and "Mark watched" in `UtubotFilmMenu` flush at once.
- Resume: the details line reads `Resumed from <device> at mm:ss` when the entry's `device` is another TV (`UtubotFilmsProgress.resumedFrom`); the same device or an unknown device keeps `Resume mm:ss`. The device label is `<model> (<4 hex>)`: the TV model and the first 4 hex characters of the SHA-256 of its pairing token (the pairing reply has no device id; the token itself is never sent). Two TVs of one model get different labels; the label shows both. The Continue watching row reads the merged store.
- **Films stream prefs (UTB-769, version 1, 2026-12-03).** The stream a viewer uses for a series is kept per user on the server. `GET /v1/films/stream-prefs/{series}` -> `{"signature":{...}|null,"updated_ms"}`; `PUT` `{"signature":{...}}` -> `{"ok","signature","updated_ms"}` replaces it; `DELETE` -> `{"ok","forgotten"}`. `series` is the IMDb id of the series (`tt` plus 5 to 10 digits, else `400`). A signature is a JSON object of the keys `addon`, `provider`, `resolution` (height, 0 to 4320), `codec`, `group`, `pattern` (file name with the episode number masked as `S##E##`), `pack` (bool); any other key or type is `400`, strings at most 200 characters, the whole at most 2000. Storage: table `film_stream_prefs(user, series, signature, updated_ms)`, additive.
  - TV: the signature is kept in the settings (`films_stream_prefs`, device only) and rules are in `UtubotStreamChoice` (score, signature, match) and `UtubotStreamPrefs`/`UtubotStreamKeeper` (after `STICKY_AFTER_S` 60 s of playback with no error the play counts as started; only a stream the viewer picked by hand from the list is stored, with `manual: true`, and it replaces the stored signature; an automatic pick is never stored). A stored signature applies unless a cached stream this TV decodes is taller than its resolution (`UtubotStreamChoice.outranks`): a manual one always applies, so a manual 720 pick sticks even when a 2160 stream exists. A series episode whose list arrives uses the applicable signature's match first (exact addon, provider and group, else resolution, codec and provider; packs match packs, uncached never), else the playable order. The details path (Play) plays the same remembered stream when it is available (`UtubotStreamPrefs.preferred`) and the "Using your usual stream" line shows only then; a missing remembered stream plays the ranked first with no line.
  - Playable order: the best stream the TV can play, never "play safe". Cached before uncached; then a codec the TV has no decoder for last; then a height above the display's own height (`UtubotFilmFormat.Device.maxHeight()`, the largest physical mode, 2160 on a 4K TV) lower; then a bitrate above `SPEED_SHARE` (1 / 1.5, a stream at 1.5 times its bitrate must fit) of the TV's link (see the addendum 'Link measurement and the stream choice'; 200 Mbit/s, `ASSUMED_BITS_PER_S`, when nothing is known); then the higher resolution first (2160 > 1080 > 720 > 480), then the larger file first within a resolution, then the list order. A Remux or a file over 25 GB is not demoted: it is ranked by the same rules. A stream the TV cannot show in colour still ranks last (`sortedFor` tier). Constants live in `UtubotStreamChoice`.
  - Not done in this version: the TV does not push the stored signature to `PUT /v1/films/stream-prefs/{series}` yet and does not read it back at start (the local store is the only copy); the start timeout of `START_TIMEOUT_S` (15 s) and the one-line "fell back" message are not wired to the player; the `[films] max_height`, `sticky_after_s` and `start_timeout_s` config keys are not read by the server (the TV uses the constants). The browser extension: Not applicable (TV films only).

- **Films progress (UTB-794, version 1, 2026-12-05).** The resume position of a film or episode is kept per user on the server, so every TV of the user and Stremio share it. A playable `id` is a film's IMDb id (`tt` plus 5 to 10 digits) or an episode `<imdb>:<season>:<episode>` (the same id the TV store uses). Table `film_progress(user, id, title_id, type, name, poster, season, episode, position_ms, duration_ms, updated_ms, device, removed, seq)`, primary key `(user, id)`, index `(user, seq)`; additive.
  - `PUT /v1/films/progress` `{"items":[{"id","title_id","type":"movie"|"series","name","poster"?,"season"?,"episode"?,"position_ms","duration_ms","updated_ms","device"}]}` (1 to 50 items) -> `200 {"ok","stored","ignored","seq"}`. Per item: `id` and `title_id` are IMDb ids (the id of an episode belongs to its title); `duration_ms` > 0; `0 <= position_ms <= duration_ms * 1.1`; `updated_ms` is the client time, clamped to the server clock plus 5 minutes. The newest `updated_ms` wins; an older item is `ignored`; an equal `updated_ms` keeps the larger position. A bad item is `400 {"error"}` naming its id, and nothing in the request is stored. The batch is one transaction: every item is checked first, then all are written in one commit or none. `duration_ms` is at most 100 hours; text that cannot be encoded as UTF-8 and a `poster` that does not parse are 400. A poster outside `[films] poster_origins` is not kept.
  - `GET /v1/films/progress` -> `{"seq","items"}`: every title with a position (not removed), newest first, at most 500. With `?since=<seq>` -> `{"seq","more","items"}`: the changes after that seq, removals included, at most 200 per page (`more` true when cut; ask again from `seq`).
  - `DELETE /v1/films/progress/{id}` ("remove from continue watching") -> `{"ok","seq"}`: an episode id dismisses its title with a title-level removal row (`id` equal to `title_id`, `removed:true`, position 0) with a new seq and keeps the episode row and its position, so every TV drops the title and opening the episode later resumes; a film's id is its title id and keeps its row as a removal. The removal is dated `max(server clock, stored updated_ms)`, so a replayed fast-clock write stays ignored. A later older PUT does not bring it back; a newer PUT does.
  - Item shape: `{"id","title_id","type","name","poster","season","episode","position_ms","duration_ms","updated_ms","device","watched","removed","seq"}`. `watched` is `position_ms >= 0.9 * duration_ms` (`WATCHED_SHARE` in the TV) and never true for a removal.
  - Stremio (UTB-796): the position travels both ways with the library (`stremio_sync.py`, `FilmProgress`). Pull: a Continue-watching item (stremio-core rule, `timeOffset` >= `MIN_RESUME_MS`, `duration` > 0) whose `lastWatched` is newer than the stored `updated_ms` (5 s tolerance) is stored with device `Stremio`; an episode uses `state.video_id`. Push: a row newer than Stremio's `lastWatched` (5 s tolerance) is written into `state.timeOffset`, `duration`, `video_id`, `lastWatched`, plus `timesWatched`/the episode bit when watched (>= 0.9 duration; offset 0). A removal writes offset 0. A title Stremio lacks is added only when it is wanted or the position is >= `MIN_RESUME_MS`. A watched state changed after the row's `updated_ms` wins: the row does not re-mark the film or episode nor overwrite its offset and lastWatched. A pushed watched mark sets `lastWatched` to its `changed_ms` (never later than the item's own newer value, never the sync clock); a watched episode bit already in the item or not placeable is not pushed again. One-time migration `film_progress_stremio_error_clips_v1` deletes live Stremio progress rows (`removed=0`) of a video under two minutes with a position under 30 s (add-on error clips); removal rows stay. A push waiting for its timer (progress or state) is dropped when the switch is off by then; the sync re-reads the server's states after pulling Stremio's, so a state Stremio changes in the same sync wins over an older position; an undecryptable Stremio key is logged and never fails the PUT. A TV PUT schedules one push for the user at most every 60 s, only with the switch on, off the request path; a Stremio error is recorded in `last`, never fails the PUT. The sync result gains `progress_pulled` and `progress_pushed`.
  - Not done yet: the TV does not push or read these routes (its local `utubot_films_progress` is still the only copy until the TV task lands). The browser extension writes finished Stremio episodes to `PUT /v1/films/progress` (UTB-4179, the addendum below); it still shows no films section.

- **Stremio sync of the library states (issue 351 part 2).** A per-user switch (`film_prefs.stremio_sync`, off until the owner turns it on; with it off the server alone is the truth). `GET /v1/films/stremio/sync` -> `{"enabled","connected","synced_at","last":{pulled,pushed,skipped,error}|null,"local_only":["liked","disliked"]}`; `PUT` `{"enabled":bool}` (`400` without a connected account); `POST` syncs now (`400` while off). A sync runs on the daily refresh, on a web import, on Films open (`GET /v1/films/library`, when the last sync is older than `[films.stremio] open_sync_min_age_s`, 300 s) and a few seconds (`push_delay_s`) after a TV or web change.
  - Mapping (`stremio_sync.py`; stremio-core `src/models/ctx/update_library.rs`, `src/types/library/library_item.rs`, `src/types/api/request.rs`, `stremio-watched-bitfield`): `want_to_watch` is `libraryItem.removed == false` (`AddToLibrary` sets `removed=false, temp=false`, `RemoveFromLibrary` sets `removed=true`). `watched` of a film is `state.timesWatched > 0` (or `flaggedWatched`); marking adds 1, sets `lastWatched`, zeroes `timeOffset` (`mark_as_watched`); unmarking sets `timesWatched` and `flaggedWatched` to 0. `watched` of an episode is a bit of `state.watched` (`{anchor}:{anchor_length}:{base64(zlib(bits))}`, bit `i` is `values[i/8] >> i%8`); the video list is not known here, so a bit is placed only relative to the anchor inside the anchor's season (or in a new field) and any other episode stays in u·tubot (`skipped`); Stremio's other bits are kept. A watched bit whose placement leaves the bits unchanged (already reached Stremio) or cannot be placed is never pushed again, and only ops that changed the item count in `pushed`. A pushed watched mark sets `lastWatched` to its `changed_ms`, never later than the item's own newer `lastWatched` (never the sync clock). Liked and disliked never leave the server.
  - Write: `POST https://api.strem.io/api/datastorePut` `{"authKey","collection":"libraryItem","changes":[LibraryItem..]}` -> `{"result":{"success":true}}`. Each change is the whole item as read with only `removed`/`temp`/`state.timesWatched`/`flaggedWatched`/`lastWatched`/`timeOffset`/`state.watched` and `_mtime` changed; a title Stremio lacks is created as a `LibraryItem::from(MetaItemPreview)` (`removed=false, temp=false, posterShape "poster"`, default state), and skipped when its name is unknown.
  - Conflict: the newest change wins. A Stremio change is dated by the item's `_mtime` (set on every change of the item, playback included, so coarse), a u·tubot one by `changed_ms`; equal values need nothing; a title Stremio lacks counts as time 0. Stremio changes come in with origin `stremio`.
- `GET /v1/films/stremio/status` (signed-in users only) -> `{"set":true|false}`: whether the account is connected.
- Clients: TV + web UI + backend. The browser extension shows no films section (a watchlist is IMDb titles, not a YouTube video), so it has no row; see
  the parity matrix in `ai/STREMIO_PLAN.md` and the contract's "Clients" section.

### Stremio-to-server progress write path (addendum, 2027-01-02, UTB-4179)

When an episode finishes on Stremio, the browser extension writes that completion to the server's existing watch progress endpoint, so the server's Continue watching list reflects it for every TV on the next fetch. No server route or table changes.

- Site (`extension/src/content/stremio.js`, bundled as `stremio.js` by `build.mjs`; manifest `content_scripts` entry on `https://web.stremio.com/*`, `https://www.stremio.com/*` and `https://stremio.com/*`): watches Stremio web playback through `site.js` (`createStremioWatcher`): when the playing `<video>` reaches 0.9 of its duration or ends, and the page address names an episode (`tt...:season:episode`, season 0 included), it sends one `stremio.report` message to the background (one report per episode). It holds no backend address or token.
- Message: `stremio.report` is a content-set message (`src/shared/messages.js`); the sender check accepts extension pages, YouTube, Stremio origins (and the fixture origin in the test build only). Its `video_id` is the Stremio episode id, not a YouTube video id. The background (`src/background/main.js`) instantiates `createStremioHook` and passes it to the router, which dispatches the message to `hook.report(payload)`.
- Hook (`extension/src/background/stremio-hook.js`): `finishedEpisodeOf(report)` reads a Stremio playback completion or a Stremio library item (`_id`, `type: "series"`, `state` with `video_id`, `duration`, `timeOffset`, `lastWatched`, `watched`). An episode is finished when the report says so (`finished`/`completed`/`ended`), its position is at least 0.9 of the duration (`WATCHED_SHARE`), or the library item's watched bitfield (`state.watched` `{anchor}:{anchor_length}:{base64(zlib(bits))}`, decoded as the server's `watched_episodes`) proves that episode watched even at offset 0. Season 0 specials are accepted, matching the server's episode regex. A report that is not a finished episode is ignored and sends nothing. `createStremioHook({storage, fetchImpl, log, now, device})` returns `report(report)`; `device` is used when the report names none, else `Stremio`.
- Write (`extension/src/background/progress-sync.js`): `progressItemForEpisode` builds one item for `PUT /v1/films/progress` with `id` `<imdb>:<season>:<episode>`, `title_id` the IMDb id, `type: "series"`, `name`, `poster`, `season`, `episode`, `position_ms` (the reported position when it is at least 0.9 of the duration, else the duration, so the server counts it watched), `duration_ms`, `updated_ms`, and `device: "Stremio"`. `createProgressSync(...).send(item)` reads the stored backend address and token (`utubot.backend`, `utubot.token`), sends the bearer header only to the stored backend, and posts `{"items":[item],"sent_ms":<now>}`. It carries the extension version header when supplied.
- Retry: a failed write (network failure, timeout, non-2xx or unreadable answer) is retried once. If the second attempt also fails, the background logs `stremio progress write failed after retry: <reason>` and answers `{ok:false}` without throwing, so the extension keeps working. An unpaired extension logs once and sends nothing.
- The server stores the item as an ordinary finished episode row (`film_progress`), and `GET /v1/films/continue` derives the series' next-episode card from it; any TV fetching the list after the write sees that card. The path does not need the Stremio auth key: the extension only reports playback, it does not write Stremio's own library.
- Tests: `extension/src/background/progress-sync.test.js` (`node --test src/background/progress-sync.test.js`) covers the hook, watched bitfield, season 0, device option and the background router message against a mock server for `PUT /v1/films/progress` and `GET /v1/films/continue`; `extension/tests/unit/stremio.test.js`, `messages.test.js` and `manifest.test.js` cover the Stremio page address, watcher, sender check and manifest entry; no real service is contacted.

### Films progress conflicts (addendum, 2026-12-05, UTB-831 part A)

A conflict is two independent changes of the same title since the last state both sides knew. Sequential progress (a TV resumed from another's position and went on) is no conflict. Part A is the server rule for the TV and web writes. Part B is the Stremio pull rule (below).

- Rule (`film_progress.classify_write`, one pure function): a write conflicts when ALL hold: it carries `base_updated_ms` > 0 (the `updated_ms` of the row the writer started from; 0 or missing means no base known, then the old rule applies), the stored row's `updated_ms` > that base, both positions >= 30 000 ms, they differ by >= 60 000 ms, neither is a removal, and they are not both watched (>= 0.9 duration). Otherwise the old rule applies (newest `updated_ms` wins, equal time keeps the larger position).
- Setting `film_prefs.progress_conflict` (default `ask`; column added to `film_prefs`): `ask` parks the conflict, `furthest` resolves at once to the larger position, `newest` is the old rule and never asks. `GET /v1/films/prefs/progress` -> `{"progress_conflict"}`; `PUT` with `{"progress_conflict"}` -> the same, any other value `400 {"error"}`.
- Table `film_progress_conflicts(user, id, mine_json, theirs_json, created_ms, resolved_ms, resolution)`, primary key `(user, id)`, index `(user, resolved_ms)`; additive. One open conflict per id: a new parking replaces the older row.
- `PUT /v1/films/progress`: an item may carry `base_updated_ms` (int >= 0; a bad value is `400` naming the id, like every other check). The batch is still one transaction. In `ask` a conflicting item is not stored: the row is untouched, the item counts as `ignored` and the reply gains `"conflicts":[{"id","mine","theirs"}]` (`mine` = the incoming write, `theirs` = the stored row, both in item shape). In `furthest` the larger position is stored with `updated_ms` = server now and the winner's device, nothing is parked. `newest`: old rule. `conflicts` is `[]` when there is none.
- `GET /v1/films/progress/conflicts` -> `{"items":[{"id","title_id","name","type","season","episode","mine":{...},"theirs":{...},"created_ms"}]}`: the unresolved ones, newest first, at most 50.
- `POST /v1/films/progress/conflicts/{id}/resolve` `{"choice":"furthest"|"mine"|"theirs"}` -> `{"ok","seq","item"}`. The choice is written as a NEW row (`updated_ms` = server now, device `resolved`, seq bump) and the conflict is marked resolved (`resolved_ms`, `resolution`). `furthest` takes the largest position of mine, theirs and the current row. `mine`/`theirs` never overwrite a row written after the parking: a row is written after the parking when its `seq` differs from the `seq` of `theirs` (the parked snapshot; decided by sequence, never by the TV clock dates). Such a row stays and only the conflict closes (`resolution` `kept`). The resolved row is dated `max(server now, stored updated_ms + 1)`, so a replayed older write stays ignored. Resolving an already resolved conflict is a 200 no-op returning the stored row. Unknown id, or another user's: `404`. A bad choice: `400`.
- A newer normal write after the parking does not delete the conflict; it stays in the list until resolved.
- Clients: the TV (`stutubot`) shows the dialog; the browser extension has no films section (Not applicable). Until the TV lands, nothing reads these routes.
- Stremio pull (part B, `stremio_sync.py`): a Stremio position is a conflict when all hold: a base row exists for its playable id, Stremio's `lastWatched` or `timeOffset` changed since the base, the server row's `updated_ms` changed since the base, the rule of `classify_write` holds (both >= 30 s, gap >= 60 s, no removal, not both watched). The base is `film_progress_stremio_base(user, id, stremio_last_watched, stremio_offset_ms, server_updated_ms, seen_ms)`, primary key `(user, id)`, written at the end of each successful sync for the ids it saw (a parked id keeps its old base); a Stremio error restores the base it had. `ask` parks the Stremio position as `mine` (device `Stremio`) with the server row as `theirs` and leaves both sides untouched; `furthest` stores the larger position on the server (`updated_ms` = now, the winner's device) and pushes it to Stremio through the normal push even if the server row is dated within the tolerance; `newest` is the old rule. No base (first sync) is the old rule.
- A resolve moves the base to the row as it now stands (and, for a parked Stremio position, to the Stremio side as parked), so the next sync pushes the choice to Stremio and does not park the same divergence again.
- A position parked by a Stremio pull is never pushed in the same sync, and its base is kept. A failed sync (Stremio error) restores only the base rows of the titles its failed put carried, and only those that are still its own write (`seen_ms` is the sync's start and the content is what it wrote); a playable id the pull also stored (a Stremio move that landed before the failed put; the pulled set and the rollback key by playable id, a film or one episode, never by title) gets Stremio's fetched copy and the pulled server row as its base, since the push did not land. A stored row counts as pulled when its `seq` changed, its device is `Stremio` and its `position_ms` equals Stremio's position, so a furthest conflict that Stremio wins (stamped with the current time) counts too, while a server win that keeps the row labelled `Stremio` at the server's own position does not (its base keeps the copy from before). Any other title's base is left as it stands, and a resolve made while the sync waited (during the Stremio fetch or the failing put) is always kept. The base is read after the Stremio fetch, so a resolve made during the fetch is part of the snapshot; a successful push then leaves the base equal to Stremio. A failed library fetch writes nothing and does not restore.
- Clients: the TV (`stutubot`) shows the dialog; the browser extension has no films section (Not applicable).
- TV half (UTB-845, 2026-12-05). The reply shapes above are the truth: `resolve` answers `{"ok","seq","item"}` and the TV reads the row from `item` (`UtubotClient.resolveProgressConflict`). The rule is `GET`/`PUT /v1/films/prefs/progress` (`UtubotClient.progressConflictMode` / `setProgressConflictMode`): each sync round reads it into `films_progress_conflict` (device copy; a failed read keeps it), and saving it in the films settings sends it. `films_progress_conflict` is device-only in the schema lists (its own route, not the settings sync).
  - Base: a title's base is the `updatedAt` of the last server copy the TV received (`merge`) or sent (`parkConflicts`). It only moves forward; a local write or a playback start never replaces it. A write carries it as `base_updated_ms` (0 when none).
  - Dialog "Different progress for <title>": Furthest (focused), This TV, Other. Only Furthest asks again with "Remember my choice" (it sets the rule to `furthest`); This TV and Other answer at once and never change the rule (`UtubotProgressConflicts.rememberedRule`). Back snoozes that conflict until the films browse opens or the app starts (`UtubotProgressConflictDialog.wake`). A single resolve runs at a time on its own subscription and the dialog is not shown while it runs.
  - When it shows: on the films browse open, after a sync round (in front, not in the player), and on resume outside the player. Never during playback.
  - Resume (UTB-865, UTB-3558): `UtubotFilmPlay.resumeFrom` answers in this order: the last position this play saved when above 0 (even past 90 % of the length); with a parked conflict, the resume point of the furthest of the TV's entry and both parked sides; the opened start when above 0; the stored entry's resume point. A save of a position under 30 s that is not finished is neither written nor queued when the stored entry of the id is not a removal and is finished or has 30 s or more (`UtubotFilmsProgress.save`). A write of this TV that passes the parked pair (`UtubotProgressConflicts.passes`: watched, or at or beyond both positions while neither parked side is watched) makes the TV ask the server to resolve `furthest` (`UtubotFilmProgressSync.passedConflicts`), even when the server parks that write again, so the conflict does not stay open and the other TVs get the position. Every resolve (the automatic one and the dialog's answer) sets the id's base from the reply's `updated_ms` (the server's clock; no TV-clock comparison). The reply row replaces the local row only when the local row is not queued and not further than the reply (`UtubotFilmsProgress.takeResolved`); a queued local row (a removal, or a position that is further, by `UtubotProgressConflicts.furthest`) is kept queued and the conflict closes. A kept row that is not newer than the reply is re-dated to `reply.updated_ms + 1` (device cleared), so the server accepts it as newer than the resolved row and the next pull's `merge()` does not overwrite it. Only the base moves to the reply's time. A row changed after the request was sent (the snapshot compare) is never replaced.
  - Round order (`UtubotFilmProgressSync.round`): the rows and removals queued before the round are sent first; the automatic path compares each passed row against the snapshot taken when its batch was built; the resolves that failed on the network in an earlier round (`resolve_due`, read at the start of the round) are retried after the writes, removals, the pull and the conflict list. A refused batch leaves the base unchanged.
  - Server (`film_progress.py`, UTB-926): `furthest` ranks a watched mark first, then the larger position, the same as the TV (`_furthest_key`).
  - A watched mark wins over positions in `furthest`, on the TV (`UtubotProgressConflicts.furthest`) and on the server (`film_progress._furthest_key`): a finished title is stored as 1 of 1 and must not lose to a parked position.
  - The dialog gate is one choke point: `UtubotProgressConflictDialog.showNext` checks foreground and the player flag itself (`mayShow`). The films browse sync callback is ignored once the browse view paused.

### Watch progress: removal identity and clock correction (addendum, 2026-12-06, UTB-1007 checkpoint 5)

Design: `/var/tmp/utubot-plans/watch-progress-stable-design.md`, rules R5 and R9. Server only; the TV is a later checkpoint and keeps working unchanged.

- Removal identity (`FilmProgress.remove`): a removal keeps the type, name and device of the stored row. A title with no stored row takes the hints the DELETE carries (`kind`, `name`, `device`); without hints it is as before (`movie`, empty name and device). Before, every removal lost its name and device (design row 17).
- Removal time (R5): `DELETE /v1/films/progress/{id}` takes optional `at_ms` (the TV clock when the viewer removed the title, corrected by `sent_ms`). The removal is dated `min(server now, at_ms corrected)`. Progress stored after that time is newer and is kept, so a removal sent late does not hide what was watched later on another TV (design row 8). A removal without `at_ms` keeps the old rule (the stored `updated_ms` or server now, whichever is later).
- Clock correction (R9): `PUT /v1/films/progress` takes optional `sent_ms` (the TV clock at send). Each item's `updated_ms` is shifted by `server now - sent_ms` when the two differ by more than 5 s (`film_progress.clock_shift`), then clamped to server time + 5 min as before. A TV whose clock is slow is no longer ignored; a small skew (5 s or less) is kept as sent. Without `sent_ms` the old behaviour holds.
- Wire: optional fields only. Query of the DELETE: `sent_ms`, `at_ms`, `device`, `name`, `kind` (`movie|series`, anything else is `400` naming the id; `name` and `device` are cut to 300 and 100 characters). A bad `sent_ms` or `at_ms` (negative, not a whole number, bool) is `400`. Old TVs send none of them and keep working.
- Tests: `ai-backend/tests/test_film_progress_removal_clock.py` (29 tests, 23 of them red on the code before this checkpoint).
- Clients: the TV and the browser extension have no change in this checkpoint (the TV sends the fields in a later checkpoint). Not applicable for the extension: it has no Continue watching row.

### Films Continue watching, the pure rule (addendum, 2026-12-06, UTB-1003 checkpoint 2)

- `derive_continue(progress_rows, watched_states, episode_lists, dismissals, now_ms)` in `ai-backend/src/utubot/film_continue.py` returns `(items, hidden)`. No route yet; checkpoint 3 serves it as `GET /v1/films/continue`. Pure: no clock, database or network. The design is `watch-progress-stable-design.md`, sections C and D.
- R1 finished: a row with duration >= 120 000 ms and position >= 90 %, or a mark (position 1 of 1), or the id is in `watched_states` (`film_states` `watched`). R2 started: position >= 30 000 ms (1 000 ms for device `Stremio`) and not finished.
- R3 anchor: the started or finished live row with the largest `(updated_ms, seq)`; a row under the floor is never the anchor. A started episode earlier than the furthest finished or started episode is left out of the anchor unless it played at least `MIN_REWATCH_MS` (5 minutes) or `REWATCH_SHARE` (a fifth) of its length (`film_continue.py`, and the same rule in `UtubotFilmsProgress.anchorOf`); whether its row is finished comes from its own position/duration or mark, not a `film_states` watched bit, and its position stays. R4 card: a started anchor is `resume`; a finished film leaves (`film_finished`); a finished series anchor gives `next` (the first aired, unfinished episode after the anchor in season and episode order), or leaves (`series_complete`, `waiting_for_air_date`); a missing list, or an anchor absent from it, or a season-0 anchor with no other, gives `finished_unknown` with reason `episodes_unknown` and is never dropped.
- R5: a title-level removal (id equal to title_id) hides the title while no anchor is newer than it; dismissals (`dismissals`, title id to ms) hide it the same way. R6 order: `updated_ms` descending, then `seq`, then `title_id`. R8: every other title with a live row is in `hidden` with a reason from `HIDDEN_REASONS` (`dismissed`, `film_finished`, `series_complete`, `waiting_for_air_date`, `below_floor`, `unsupported_id`).
- Tests: `tests/test_film_continue_table.py` on the synthetic fixtures in `tests/fixtures/film_continue/` (titles and names invented, times fixed by `now_ms`).

### Scores of a title: IMDb and Rotten Tomatoes (addendum, 2026-12-20, UTB-1256)

The score of a film or series (IMDb out of ten, Rotten Tomatoes in percent) is kept on the server, so the films cards and the details screen
only read it. The IMDb score and votes come from IMDb's daily files (`[films.ratings] imdb_ratings_url` and `imdb_episode_url`) with no key,
as above ("Episode lists on the server", UTB-3565); the IMDb score wins when known. The Rotten Tomatoes scores and the rest of a title's
facts are asked by IMDb id from one public ratings service (`[films.ratings] url`, OMDb by default). The service needs an API key:
`[films.ratings] api_key_env` names the environment variable that holds it (never the key itself, never in the tree, never in a log line and
never in an answer); the key is read when a title is fetched and goes only to that host. Without the key the IMDb scores are still answered;
when neither a key nor an IMDb row exists the feature is off and every answer says `enabled: false`.

- `GET /v1/films/ratings?ids=<comma-separated IMDb ids>` (any signed-in user; at most `[films.ratings] max_ids` ids, a title asked twice
  once, an id that is not an IMDb id `400 {"error":"unknown title"}`, more ids `400 {"error":"too many titles"}`) ->
  `{"enabled","items":[{"id","type","imdb","imdb_votes","rt_critics","rt_audience","year","runtime","fetched_ms","ok_ms","error"}]}`.
  `imdb` is the IMDb score out of ten (the IMDb file's score wins over the ratings service's) and `rt_critics`/`rt_audience` whole percents;
  each is null when the source names none and `error` says why a title has none. `enabled` is true when the ratings key is set or the IMDb file
  kept a series score; it is false only when neither source can answer. Only the IMDb id leaves the server: no user, no title name, nothing
  about the viewer.
- Kept in `film_ratings(title_id, type, imdb, imdb_votes, rt_critics, rt_audience, year, runtime, fetched_ms, ok_ms, error)`, one row per
  title, additive, and the IMDb file's rows in `film_imdb_ratings(title_id, imdb, votes, fetched_ms)`; a route item merges the two and the IMDb
  file wins. A score is kept `[films.ratings] ttl_s` (a month); a title the service does not know, or one whose fetch failed, is
  asked again after `retry_s` (a day), so a row is never fetched twice in a row. One call fetches at most `max_ids` titles, `max_parallel`
  at a time; the rest are answered from what is stored. One call never waits longer than `timeout_s`: the fetches that
  did not finish are asked again at the next open.
- The service is asked at `[films.ratings] url` with `?apikey=<key>&i=<imdb id>&plot=no`, through the address guard like every other
  outside call. The Rotten Tomatoes scores are the entries of the answer's `Ratings` list whose source names a tomato: the critics' one,
  and an audience one when a source names an audience (the service names the critics' score today; the field is kept for when it does).
- TV: `UtubotFilmRatings` reads the scores and keeps what the server answered on this TV (`utubot_films_ratings`, asked again after a day),
  so a poster shows its score at once. The Films rows and the films search build their posters with the scores this TV knows (the card's
  badge, which both skins draw) and ask for the rest off the main thread. Every title on screen is asked for, the pages a scroll brings into
  an add-on row included, and the scores that changed are put on the rows already drawn and nowhere else (one `ACTION_SYNC` per row on screen,
  which both skins rebind in place): drawing the section again would drop the page a viewer scrolled to and move the focus back to its top.
  The badge on a poster is the IMDb score and the Rotten Tomatoes percent, `IMDb 8.9 · 91%`, with no name for the tomato: a poster badge is
  one line that ends in an ellipsis, and `IMDb 7.4 · RT 91%` lost its percent on the add-on rows; the details screen names both scores in full.
  Only the ids this endpoint takes (`tt` + 5 to 10 digits) go out, so one id outside it cannot fail the batch of the others; an answer with
  `enabled: false` is kept per id as "no score" so no screen asks again on every redraw; and the store is free while a screen waits on the
  server. The details screen asks for its own title, puts the IMDb score on the facts line (the catalogue's own is never shown next to it)
  and the Rotten Tomatoes ones as chips.
- Clients: the TV app and the server. The browser extension shows no films section (films are IMDb titles, not a YouTube video), so its row
  `film-ratings` in the plan's parity matrix is Not applicable. The web UI's Films page lists the titles the server keeps and their states;
  it shows no score. The app's About and the docs credit TVmaze and IMDb for the episode and score data.

### Sidebar hide by use (addendum, 2026-12-05, UTB-859)

TV only, no wire change. The setting `ui.sidebarHideAfterDays` (0 Off, 1, 2, 3, 7, 14, 30, 60; 14 by default; a stored 7, 14, 30 or 60 keeps its value) is synced like the other UI settings. The usage is per device (`utubot_sidebar_usage`, not synced) and never reaches the server.

- Hidden: an enabled section not opened for the setting's days, counted from the later of its first sight and its last use. Settings and Search are never hidden; the section open and the focused one are protected too. Pinned ids (Search, Settings) don't take one of the three most recent slots: the three most recently used other sections stay visible.
- Usage counts only when the viewer enters the section (UTB-1035): the focus moves from the rail into the section's content (`ModernBrowseFragment.routeKey`, DPAD right) or OK on the section (`onSectionClicked`), through `BrowsePresenter.onSidebarSectionEntered`. A focus resting on the rail item does not count, however long, and neither does the section selected by itself when the screen opens. No timer. Opening a hidden section from elsewhere (`selectSection`) shows it in the list at once; the use counts when the viewer enters it.
- More and Less (negative ids -2 and -3) toggle on OK only, never on focus. Leaving the rail collapses the hidden sections again.
- The modern skin only (`ModernBrowseFragment`, the rail; Hybrid uses the same fragment). The classic skin (`BrowseFragment`) is unchanged: every section is shown, More is never added, nothing collapses. The presenter asks its view `BrowseView.hidesUnusedSections()` (default false; the modern fragment returns true), so a classic view never hides anything.
- OK on More or Less toggles (`onSectionClicked`). Collapse: on Back (`onBackPressed`, before the rail takes the focus) and on leaving the rail (`onFocusLeft`). More, Less and the account item never count a use.
- The rail is updated in place (`rebuildSections(false)`, `updateRail`): the replacement More or Less is added before the stale one is removed, so the rail keeps the focused item, and nothing is cleared or reloaded when only More or Less changes. The modern rail restores the focus on the replacement after its single rebuild. The open section stays selected, so the content is not reloaded.
- Focus on More or Less is never reported as a section and never toggles; moving onto More, Less or the account item cancels the pending use of the section left.
- Classic skin (`BrowseFragment`): unchanged from main. `BrowsePresenterSidebarTest.theClassicSkinShowsEverySectionAndNoMore` pins that a view without the modern flag gets every section and no More.
- The requested start section (`selectSection` before the screen exists) and the configured boot section are never hidden. The start section counts nothing until the viewer enters it.
- Timing: the presenter's sidebar clock is one `LongSupplier` (`System::currentTimeMillis` in the app, set by tests only), which stamps the use; `BrowsePresenterSidebarTest` pins the entry rules through the presenter.
- Clients: the TV (`stutubot`) only, the modern skin. The browser extension has no sidebar, so it is Not applicable; the rule is not part of the parity matrix.

### Devices, prompts, videos

- Voice control additions to the web UI: see [Voice control](#voice-control-addendum-2026-11-26).
- `GET /v1/me/devices` -> `{"devices":[{"id","user","device","created_at","last_used","app_version","app_flavor"}],"phone":{"version_name","version_code"}|null}`
  (`app_version`/`app_flavor`: the build the device last reported through `POST /v1/device/reports`, `""` when it never did; `phone`: the
  newest phone build the server knows, from the published `phone.json` feed, `null` when none is published — see "Phone builds on the wire"),
  `DELETE /v1/me/devices/{id}` (own devices
  only), `POST /v1/me/pair` -> `{"user","code","expires_in_s"}` (a one-time pairing code for the caller).
- `GET /v1/me/provider` -> the caller's own upstream as `{"host","key_sha256"}` (a short key fingerprint, never the key), plus `"model"` when they pinned one, or
   `{"configured": false}`; any token works (a paired device may read the fingerprint). `PUT /v1/me/provider` `{"base_url","api_key","model"}`
   stores it and returns that plus `"configured": true`; requires a browser session (cookie plus `X-CSRF-Token`) and answers `403 {"error":"forbidden"}`
    to every other token (a paired device's token, a config-file token, or a session a one-time web-login link made). A base url without a scheme, an
    empty key, or one that points a non-admin at a private/internal address is `400`; admins are exempt from the SSRF guard. A base url the server cannot
    reach before storing is `400` too: after the guard, the server sends `GET <base_url>/models` with the caller's key (`[models] timeout_s`, default 10 s)
    and a transport error, any status >= 400 or an unreadable body answers `400 {"error":"the upstream is unreachable: <detail>"}` — the detail names the
    exception type, the status code or "unreadable model list", never the address or the key — and nothing is stored (a previously stored upstream stays).
    `model` (optional, `""` by default) is the name the upstream serves: when empty the caller's calls send the server's alias without its `provider:` prefix, as before;
    when set it is trimmed, a name with any whitespace is `400 {"error":"the model name must not contain spaces"}` (checked before the list, so that is the message a
    spaced name gets) and it must be one of the ids that same `GET <base_url>/models` listed, else `400 {"error":"the model '<name>' is not listed by the upstream"}` —
    in both cases nothing is stored. When stored, every call of that user on the upstream sends the pinned name exactly as listed, with no `provider:` strip (a `:` in
    an id, as in `llama3.1:8b`, is kept) and the fallback chain collapsed to a single try; a name the upstream later stops listing fails at call time like any failing
    call, with no silent fallback to the server's models. An old row written before this column reads as `""` and behaves as before.
   `DELETE /v1/me/provider`
   clears it (`404` when none) and also requires a browser session; the server default is used for the caller's next calls. The key is stored on
    the server, encrypted at rest in the secret store when `[security] secrets_key_env` is set, never returned.
- Answers made on a user's own upstream are not stored in or read from the shared caches (summaries, insights, condensed notes); every in-memory key (running tasks, remembered answers) carries the caller's scope. The server's keys do not change. Triage and the deep analysis follow the same rule: a triage row's stored key carries the caller's scope and a deep analysis lives in memory alone, so neither fills the shared triage or deep-analysis caches. Cuts follow it too: a cut built on a user's own upstream is stored under that user (`cuts.user`) and under a cache key carrying their scope, so it is handed back to their own request alone, while the cut menu, the ready cut of another release of a film and the carry-over (`adjust_from`) read the server's cuts only (`cuts.user IS NULL`), which stay shared. Watched cuts follow it too: a watched cut built on a user's own upstream is stored under that user and under a cache key carrying their scope, and scene descriptions made on an own upstream are not stored at all (neither `scene_descriptions` nor `scene_labels`; the build keeps the description in memory), so the readers that pick a description of a video — the watch-along pre-watch, the cut studio — never read one made on an own upstream, and such a build describes the video again.
- `POST /v1/prompts/validate` with a prompt set -> `{"ok":true,"id","name","prompts":2}` or `400` with the validator's messages.
- `POST /v1/videos/resolve` `{"text":"https://youtu.be/..."}` -> `{"video_id":"..."}` (an id, or a watch, shorts, live, embed or
   youtu.be link; `400` otherwise; nothing is fetched).

### User administration (admin only)

`GET /v1/users` -> `{"users":[{"name","admin","prime","class","has_password","has_token","devices","sessions","admin_editable","usage","usage_window","provider"}]}`;
`POST /v1/users` `{"name","admin":false,"prime":false,"password":null}` (a user without a token; `409` if it exists, `400` for a bad name or a short
password); `PUT /v1/users/{name}` `{"admin":true,"prime":true}` (either field optional; `409` for a user declared in `config.toml` or for your own `admin` flag);
`PUT /v1/users/{name}/password` `{"password"}`; `GET/PUT /v1/users/{name}/settings` as above. The three writes (`POST /v1/users`,
`PUT /v1/users/{name}`, `PUT /v1/users/{name}/password`) refuse a device-originated caller (a paired device's token, or a session a
one-time web-login link made) with `403 {"error":"forbidden"}`, as `PUT /v1/me/password` does ("Auth"). The older `GET /v1/admin/users`,
`POST /v1/admin/pair`, `DELETE /v1/admin/devices/{id}` and `PUT /v1/admin/users/{name}/policy` stay. Each user also carries `usage`
(`{"cost","calls","day"}`, the caller's own cost and calls for the UTC day), `usage_window` (`{"cost","calls"}`, the same over the last
`[usage] window_days` days, for the owner's page) and `provider` (`{"host","key_sha256"}` or `{"configured": false}`); neither carries a key.

### Media archive (admin only)

Every media file a pipeline downloads from YouTube is kept once, content-addressed by its sha256 under `[archive] path`
(empty: `<data dir>/archive`), with one `media_archive` row per video: `video_id`, `sha256`, `kind` (`audio`, later `video`),
`format_id`, `codec`, `bitrate_kbps`, `language`, `original`, `size`, `ext`, `path` (relative), `fetched_at`, `job_id`. Pipelines
read from the archive first and download only when the media is missing, so a video is never fetched twice.

- `GET /v1/admin/archive?video_id=&limit=` -> `{"files","usage_bytes","quota_bytes","state":"ok|warn|full","entries":[...rows...]}`.
- `DELETE /v1/admin/archive/{video_id}` -> `{"ok":true,"removed","bytes_freed","stage_cache_rows_removed"}`; `404` when nothing is stored for it.
  Without eviction this is the only cleanup: nothing in the archive is deleted automatically. At `quota_bytes` (0: no limit) new
  downloads are refused (the job fails with "The media archive is full...") until an admin removes entries; at `warn_frac` (0.9) a
  warning is logged.
- `[archive] eviction` (`never`, the default, or `lru`) and `evict_protect_s` (default `3600`): with `lru` a download that would start
  at or past `quota_bytes` first frees the least recently used entries (a lookup hit stamps the row's use; an entry never read counts
  from its `fetched_at`) until the usage fits; a stored file that leaves the archive over the quota frees what it can, never itself.
  Entries used within `evict_protect_s` and the file just stored are never evicted; when that is not enough the download is refused as
  without eviction.
- `GET /v1/admin/videos/{video_id}/artifacts` -> `{"video_id","artifacts":[{"kind","rows","bytes","newest_at"}],"total_bytes"}`
  (per kind: `metadata`, `transcript`, `captions`, `triage`, `analysis`, `summary`, `condensed`, `insight`, `pipeline`, `verdict`,
  `archive`).
- `DELETE /v1/admin/videos/{video_id}/artifacts?kind=summary&kind=...` -> `{"ok":true,"removed":{kind:rows}}` (`400` for an unknown
  kind). With no `kind` it removes every kind but the media archive; `kind=archive` removes the archived media, as the archive delete
  above.
- `GET /v1/admin/status` also carries `"archive":{"files","usage_bytes","quota_bytes","state"}`.

### Watch along (version 1, 2026-12-02, UTB-651/652)

A persona watches what the TV plays with the viewer (a YouTube video, a film or series episode, or another player with a title), from the
screen state the TV sends (`POST /v1/device/screen`). `ai-backend/src/utubot/playback_subject.py` `subject_of(state)` turns that state into one
`PlaybackSubject` (`kind` video|film|other, `key`, `title`, `position_s`, `duration_s`, `paused`, `speed`, `media_id`): a `player` with a video id is
`video:<video_id>` (unchanged), a `film` is `film:<film.id>` or `film:imdb:<tt>:<season>:<episode>` when the TV sends `imdb`, `season` and `episode`,
any other screen with a title and a duration is `other:<16 hex of sha256(title)>`, and a menu, `away` or a screen without a position is no subject.
The context store and the notes use `subject.context_key`; the playhead, the frame request, captions and onset all go through the subject. Off until
`[watchalong] enabled`; `features.watchalong` of `GET /v1/me` says so, and every route below answers 404 while it is off. Plan:
`ai/WATCH_ALONG_PLAN.md` (checkpoints 1 and 2, with checkpoint 0's cache probe built into the product).

- **Spoiler rule.** Every stored note (`context_items`: caption, scene, digest, fact, key_moment) carries `knows_until_s`. Only
  `ContextStore.visible(subject, seen_until_s, skipped)` returns text for a prompt, an answer or a remark, and only rows with
  `knows_until_s <= seen_until_s`. `seen_until_s` is the highest playhead reached while playing (the TV's last position plus the
  time since, at most `extrapolate_max_s`); a forward seek of more than `seek_jump_s` marks the skipped part, which is left out. The
  one look ahead is caption *timings* (numbers) to find a gap for speech. Research a remark starts reads no transcript past the position
  (`research_tasks.no_future`) and never shares a cached answer. `tests/test_wa_no_spoiler.py` checks this and greps for other readers.
- **Personas** (`personas`, `persona_versions`): `GET/POST /v1/me/personas`, `GET/PUT/DELETE /v1/me/personas/{id|slug}`,
  `GET .../versions`, `POST .../versions/{n}/restore`. Fields: `name`, `category`, `description`, `system_prompt`, `traits`
  (`humor`, `skepticism`, `warmth`, `formality` 0-100; `expertise`, `catchphrases` lists), `voice_id` (a built-in voice), `research`
  (`per_hour`, `fact_check`), `talkativeness` 0-100, `cooldown_s`, `language`, `depth` (`""`, `listen`, `glance`; `follow` and
  `next_to_me` are refused until a later version), `strategy` (`""`, `auto`, `prewatch`, `live`), `frame_s`, `roles` (`watcher`, `planner`,
  `talker` aliases), `no_gap_mode` (`speak` default, `text`: used only when a transcript exists and no quiet gap is found within
  `gap_wait_s`; never speaks without a transcript). Every change is a new version; restore appends the earlier body. Three ready personas (mira, gus, pip) exist per user.
  `GET /v1/me/voices` lists the built-in voices (`[watchalong] voices`) and whether the server speaks.
  `POST /v1/me/voices/{voice_id}/preview` speaks `[watchalong] voice_preview_text` in that voice (MP3, rate-limited to `voice_preview_per_min`).
  The system text of a session starts with `Your name is <name>.` and renders the four trait sliders into words by code
  (`watchalong/prompts.py`): five words per trait, one per `TRAIT_STEP = 20` of the slider (0-19, 20-39, 40-59, 60-79, 80-100).
- **Session**: `POST /v1/me/watch {"persona","device"?,"depth"?,"strategy"?,"frame_s"?}` starts (one per user; a second ends the first),
  `PUT` `{"state":"watching"|"quiet","quiet_s"?,"talk":"more"|"less","depth","strategy","frame_s"}`, `DELETE` stops, `GET` returns the session
  (state, video and position, `seen_until_s`, `skipped`, `depth` {setting, effective, note, frame_s}, `strategy` {setting, used, why},
  `prewatch` progress, `budget`, `busy_s`, `gate`), the user's settings and the budget. A session follows the TV's video; a restart keeps it. A TV state older than three report intervals (`tv_report_s` x `tv_stale_reports`, not while
  paused) counts as no TV, and a session whose page has not asked for events for `poll_idle_end_s` ends (the page also ends it on `pagehide`). Quiet drops
  waiting remarks and starts no research; only answers still come.
- **Hearing.** No remark is made without understanding. The session view carries `heard` {`state`: `none`, `waiting`, `partial`, `ready`,
  `blocked`; `heard_until_s`; `reason`; `text`; `gate_text`}: `ready` while the playhead is within `gap_tolerance_s` (20 s) of the heard point,
  `partial` beyond it (reason `not_heard`), `waiting` when captions exist but no spoken line has been heard yet (`Captions found: waiting for
  the first spoken line`, reason `not_heard`), `blocked` while YouTube limits the server (`Blocked: ... retrying in MM:SS`, a countdown from the
  caption breaker), `none` with `No captions found` or no transcript (`Listening to the video: no transcript`). No video playing: empty text.
  `gate_text` is the page line for the gate reason. The gate refuses a decision unless `heard` is ready, so no talker call is made without
  captions; its reasons are `quiet`, `paused`, `heard` (`not_heard`, `no_transcript`, `no_captions`, `blocked`), `cooldown`, `interval`,
  `nothing_new`, `budget`, `busy`. A text remark has `drop_reason` `no_gap_text`; a waiting remark `late`, a held one `below_threshold`.
  Persona version changes take effect at the next tick and the view shows `persona.notice` (`Updated to vN`) for `watchalong.reload_notice_s`
  (300 s), then the page drops it.
- **Status line (UTB-701).** `heard.line` is the 2.4 line from the cached transcript: `Hearing the video: captions (Turkish, automatic)`,
  `Hearing the video: captions from the TV (...)` (client upload), `Listening to the video: transcribed until 12:30 (Turkish, speech to text)`,
  and `Catching up: transcribed until 41:00, you are at 43:10. Quiet until then.` when the playhead is past the heard point. `heard.text`
  stays the short reason text. `persona.language` is the language name; `persona.rules` {`threshold`, `gap`} are the gate's threshold and
  gap in words (`remarks need interest 0.40 or more`, `at most one remark every 90 s of video`). The page prints both under the status line.
  While pieces arrive the line reads from the stored piece (speech to text, its language). The view reads no database: the source of the lines
  is kept when they load and the resolver's `transcript_requests` row once per run. Its states give `Getting the captions from the TV` (waiting
  for the TV), `Cannot hear this video yet: <reason>. No remarks.` (unavailable) and `Could not hear this video: <reason>. Remarks pause there.` (failed).
  The session view has `subject` {`kind`, `title`} and `note`: the note is the heard text (`heard.text`), so a picture alone never
  produces a remark. A film or episode without captions reads `Listening to the video: no transcript` (`heard.reason` `no_transcript`);
  another player reads `No transcript for this player`; the resolver's line replaces either once a transcript is being asked for.
- **Film context.** A film or episode gets what the film pipeline has, in this order: its captions (`transcripts` keyed by the film id, which
  the cut pipeline already uses), the scene analysis a Watched cut stored for that release id (read even before captions arrive), and a
  picture: the frame request for a film carries the stream address from the TV's latest state; with no stream there is no picture and no
  failure is counted. With no stored transcript a film is heard from the subtitle lines the TV sends around the playhead
  (`film.subtitles_near`, kept per session up to `[watchalong] film_lines_max` lines, one line running to the next one or `film_line_s`):
  a stretch the TV did not send is not heard, and with no subtitle track selected on the TV nothing is heard and the quiet note above
  stays. Every note keeps `knows_until_s`, so the spoiler rule is the same. The system prompt of a film or other subject adds
  the guard "You may only use what you have seen up to the current position, from the notes below. Do not use your own memory of the plot,
  cast changes or later episodes." (`prompts.SPOILER_GUARD`; not added to a YouTube video).
  The film's `imdb`, `season` and `episode` in the screen state are accepted and used only for the episode key (`film:imdb:<tt>:<season>:<episode>`);
  the TV does not send them yet, so an episode is keyed by its film id until it does.
- **Remarks.** Gate (quiet, paused, cooldown, interval, nothing new, budget, busy) then one talker decision `{"interest","say","note",
  "research","fact_check"}` (one repair). It speaks when `interest >= threshold`, linear from 0.95 (talkativeness 0) to 0.35 (100), moved by
  More/Less (15 each) and by `bad`/`late` feedback. A weaker remark is stored `dropped` (shown under "Held back"). A remark is placed in a
  gap between spoken lines (`state: scheduled`, then `released`). A remark with no gap within `gap_wait_s` (4 s) is spoken at the playhead in
  mode `speak` (the persona's `no_gap_mode`, default) or shown as `text` in mode `text` (`no_gap_text`); it never speaks over a line in mode
  `text`. A remark with no timings at all is shown as text (the gate makes no remark without captions). A scheduled remark whose gap
  passes is `dropped` (`late`). Voice: `[research] tts_*` behind a `VoiceEngine`; a remark waits `speech_wait_s` for its audio.
- `GET /v1/me/watch/events?after=<seq>&have=<rev>&wait_ms=` (long poll): `{"rev","items","last","session"}`; an item has `id`, `seq`, `kind`
  (`remark`, `answer`, `research`, `question`, `note`), `role`, `text`, `state`, `drop_reason`, `position_s`, `interest`, `speech`
  (`none|pending|ready|failed`), `research_task_id`, `reply_to`, `feedback`. Audio: `GET /v1/me/watch/utterances/{id}/speech` (MP3).
  `PUT /v1/me/watch/utterances/{id} {"feedback":"good|bad|late"}`: `good` lowers the session's threshold bias (the persona says more like that),
  `bad` and `late` raise it (less like that); each moves it by `bias_step`, bounded at ±0.3, while a session is running.
- `POST /v1/me/watch/ask {"text","source":"voice"|"text"}` -> 202 `{"id","command"}`: a short control phrase ("quiet", "more", "less") is applied at
  once without a model call; any other text is answered with one model call from what the persona already knows (the append-only prefix
  or the stored notes), no transcript fetch, frame or search first; the answer is an event, and a needed web check follows as a second one.
- **Strategies.** `live`: an append-only prompt prefix (system, log of notes in arrival order, then a boundary and the changing tail), so a
  model that remembers prompts reads only new lines; an epoch rewrites it once when it passes `prefix_max_tokens`. `prewatch`: a background
  job per video (captions, the scene analysis a Watched cut already stored, a digest per `digest_chunk_s` from the playhead forward, resumable,
  lead `prewatch_lead_s` until `prewatch_commit_s` of viewing). `auto` reads the stored probe of the talker alias (`alias_probes`): `live` when it
  caches prompts and answers within `live_ttft_ms`, else `prewatch`; `POST /v1/me/watch/probe` (202) measures it (three one-token calls).
- **Engines.** Roles `watcher` (feature `watch_vision`), `planner` (`watch_plan`), `talker` (`watch_talk`). Resolution: session override, persona
  `roles`, the admin's per-feature alias, `[watchalong.roles]`; `[watchalong] provider` gives bare aliases their own provider (their own gateway
  client token). `GET /v1/me/watch/roles` shows per role alias, class, calls, median, p90, first token, queue wait, cache share, tokens and cost
  this hour; `PUT /v1/me/watch/roles/{role} {"alias","scope":"session|persona|server","confirm":true}` switches it for the next call (`server` needs an
  admin; an empty alias resets; without `confirm: true` the server answers 400). Local engines only: a `cloud` class or `:cloud-fallback` alias is
  refused with 403 and no fallback is ever configured. Every call is checked again in the engine, whatever stored the alias (a persona's
  `roles` are checked when saved or restored too); an alias a session or persona names must be listed by the gateway (400 if not).
- **Background and budget.** Every call runs in the background class except the answer to a question. `engine_s_per_hour` (600, per user, settable
  with `GET/PUT /v1/me/watch/settings`) is shared by role (`[watchalong.shares]`): pre-watch stops first, then pictures drop to `listen`, then
  remarks stop; questions always pass. A busy answer or a queue wait over `busy_queue_ms` pauses background work for `busy_pause_s`; there is
  no retry on another engine. The model client gains `stream_complete` (time to first token, queue wait, `cached_tokens`).
- Tables (additive): `personas`, `persona_versions`, `room_sessions`, `context_items`, `prewatch_jobs`, `utterances`, `role_calls`, `alias_probes`,
  `watch_settings`, `transcript_requests`; `research_tasks` gains `no_future` and `background`.
- **Transcript resolver** (`transcript_source.py`, UTB-698). When a session meets a video without timed lines, the resolver runs once per
  `caption_retry_s` in the background: (1) the cache, (2) while a client plays the video, its own caption upload, waited for
  `[watchalong] client_captions_wait_s` (120) before YouTube is asked, (3) YouTube captions, one request per video and only while the metadata
  class is healthy and the captions class is neither open nor probing (no server caption request while blocked), (4) speech to text of the audio,
  queued at background priority with trigger `{"kind": "watchalong"}`
  (from the media archive when the audio is kept, else downloaded). Captions without timings never count. A refused caption request
  waits `[watchalong] transcript_retry_s` (or the TTL of the refusal); a failed speech job is retried after the same time. Each step is
  recorded in `transcript_requests` (`video_id`, `user`, `source`, `state` `ready|transcribing|failed|unavailable`, `reason`,
  `captions_next_at`, `next_at`); the status line reads the row's state and reason (`Getting the captions from the TV`, `Cannot hear this video
  yet: <reason>. No remarks.`, `Could not hear this video: <reason>. Remarks pause there.`); the page shows only the status line, not the row.
- **Pieces and coverage** (task 4 of the watch-along review). Speech to text of a video longer than `[captions] asr_part_min_s` (3600) is stored in pieces of `asr_part_s` (600) seconds; a shorter video keeps the one run that HQ captions and cuts reuse (see above)
  in table `transcript_parts` (`video_id`, `start`, `end`, `lang`, `engine`, `model`, `segments` as `[start, end, text]` on the video's timeline, `job_id`;
  additive). A piece is stored when it finishes; the pieces are done from the viewer's position forward (a seek sets the running job's `focus_s`),
  then the pieces before it. The whole transcript (`transcripts`, source `asr`) is written when every piece exists, as before. A watch-along session
  reads the stored pieces while the whole transcript has no timed lines, and the status line reads the stored piece (speech to text,
  its language). A piece with no speech (music, silence) is stored with `speechless` = 1 and no lines, and the job goes on; an engine
  error still fails the piece, and a failed piece is not stored.
  A video over `asr_part_min_s` asked for HQ captions later does not reuse the pieces: the whole speech to text runs again (pieces use `want_words=False` and per-piece cache keys, so the word-timed run of the HQ captions is not made from them).
- Configuration changes are explicit actions (the form's Save, the Switch confirmation, PUTs); no model call changes a setting.

### Feature models (admin only)

Each feature a pipeline runs through (`FEATURE_KEYS`: `glance`, `summary`, `answer`, `triage`, `analysis`, `captions`,
`cuts`, `cuts_vision`, `cuts_director`; a feature with no `[llm.<task>]` table — `cuts`, `cuts_vision`, `cuts_director` — is listed once configured) runs on a
gateway alias. A call resolves the model as an explicit one (a per-user `models` entry or a prompt's `model`) first, else the
admin's per-feature override, else the `[llm.<task>]` default in `config.toml`; the override only replaces the default, so a call
that names a model is routed exactly as before. The choice is server-wide, stored in a `feature_models` row and effective on the
next call (no restart); it is logged in `feature_audit`. Cost is not billed by this server — the gateway reports a real per-alias cost;
without a gateway the cost is estimated from tokens and an optional per-alias price
(`[usage] price_usd_per_million`, dollars per 1M prompt+completion tokens; an alias with no price reports an unknown cost, never a
guessed one). Every model call records its feature, alias, wall time and tokens in `feature_calls`.

- `GET /v1/admin/features` -> `{"features":[...], "aliases":[...], "window_days":7}`. `aliases` is the list the switch is
  validated against: the live model values `GET /v1/models` shows plus every alias this server already knows from its config
  (each feature's model and fallback, and the speech alias), so a choice is offered even before the catalog is fetched.
- Each feature row is `{"feature","alias","fallback":[...],"overridden":bool,"changes":[{"from","to","by","at"}],"usage":{...}}`:
  the alias in force (override or default), its configured fallback, whether an admin override is set, the last 20 audit rows
  (`from`/`to` may be null on a reset), and the `usage` for the alias in force over the last `window_days`
  (`{"calls","prompt_tokens","completion_tokens","tokens","cost","median_ms","p90_ms","samples"}`; both time values null with no
  sample, `cost` null without a price).
- `PUT /v1/admin/features/{feature}` `{"alias"}` -> the feature row; `400` for an unknown `feature`, an empty alias, or an alias
  not in the `aliases` list (refused, nothing applied).
- `DELETE /v1/admin/features/{feature}` -> the feature row with `alias` back on the config default and `overridden` false; `404`
  when there is no override to reset, `400` for an unknown `feature`.

Per-feature runs also carry their cost and wall time on the result: the insight, summary, ask and cut answers gain `cost_usd`
(rounded to 5 dp) and `elapsed_s`. The schema is additive — `feature_models(feature PK, alias, changed_at, changed_by)`,
`feature_calls(id PK AUTOINCREMENT, feature, alias, ts, elapsed_ms, prompt_tokens, completion_tokens, cost)` with a
`feature_calls_feature` index, and `feature_audit(id PK AUTOINCREMENT, feature, from_alias, to_alias, changed_by, at)` (both alias
columns nullable: a fresh override has no `from`, a reset has no `to`).

Every response carries `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and
`Referrer-Policy: no-referrer`; `/v1/*` answers are `Cache-Control: no-store`.

## Briefing template (addendum, UTB-1118, checkpoint G2a)

A briefing is a fixed 1920x1080 stage of pages, drawn by plain HTML, CSS and ES modules at `GET /briefing/`
(static; the page policy applies, no inline code, no CDN). Assets: `/ui/briefing/*`. The template renders any briefing
JSON that matches the G1 shape: `{id, title, subject, language, pages[]}`, page types `cover, text, quote, image, gallery,
numbers, timeline, video, related, sources`, each with its own fields; a media slot is `{query, asset_id?, origin, credit,
license?, alt}` and a slot's `asset_id` is resolved through `/v1/me/briefings/{id}/assets/{asset_id}` (same-origin only;
any other address is dropped). A slot with no usable asset falls back to a typographic block.
The loader takes the briefing id from the `?id=` query or from the `/b/<id>` view path, and the view token from the
`?token=` query; it fetches `/v1/me/briefings/{id}` and its pictures `/v1/me/briefings/{id}/assets/{asset_id}` with that
token. `GET /briefing/` and `GET /b/{briefing_id}?token=` serve this template (`/b/` checks the view token and the
briefing, see "Briefings: the TV view"). The static fixture `/ui/briefing/fixtures/demo.json` is shown only with
`?demo=1`, and with neither an id nor the flag the page says the briefing could not be loaded. Keys: Right, Down, Enter
and PageDown go forward; Left, Up, Escape, Backspace and PageUp go back; Home and End jump to the ends.

## Phone updates (addendum, 2026-12-02, UTB-750)

- Feed: `GET /app/phone.json`, public, no auth, `Cache-Control: no-cache`. Shape:
  `{"package":"dev.utubot.phone","versionCode":11,"versionName":"0.3.8","file":"utubot-phone-0.3.8.apk","sha256":"<64 lower hex>","size":31316901}`.
  The server validates it on every read: package equals `dev.utubot.phone`, `versionCode` an int > 0, `versionName` a non-blank string
  of at most 64 characters, `file` matches the APK name pattern (no path), `sha256` 64 lower hex, `size` an int > 0. Anything else, or a
  missing file, answers `404 {"error":"not found"}`.
- `changelog` is optional: `["short note", ...]`, the "what is new" notes of the newest build. The server serves only the first 8
  non-empty strings, each trimmed and at most 200 characters; anything else is dropped and the key is left out when no note is left,
  so a bad `changelog` never makes the feed 404.
- The APK is `GET /app/<file>` (same route as the other APKs). All phone builds are signed with the same key, so Android accepts
  them as updates of each other.
- The phone checks the feed through its paired server (the URL is `<server>/app/phone.json`; never logged with a query or token),
  compares `versionCode` with its own, downloads the APK to `cacheDir/updates/`, checks size and sha256 against the feed before
  use, and deletes older downloads. One download at a time: a process mutex plus a `download.lock` file in that folder; each download
  writes its own uniquely named `.part` file.
- Install: `PackageInstaller` session with `setRequireUserAction(USER_ACTION_REQUIRED)` on Android 12+, so the system installer prompt
  always appears and the user confirms every install (no silent install; the manifest has no `UPDATE_PACKAGES_WITHOUT_USER_ACTION`).
  The prompt is started from an Activity, never from a broadcast receiver. Without "install unknown apps" for the app
  the Settings row says "Allow installs from this app" and opens that system page. The main screen asks, once per newer version and
  in this order, "Update notifications" (only when notifications are not allowed; "Allow" requests POST_NOTIFICATIONS) and "Install
  updates" (only when installs are not allowed; "Allow" opens the system page). "Not now" and "Allow" both record the answer for that version
  (`UpdateHub.answerPrompt`); the question is never marked asked before it is shown (state flow `UpdateHub.prompt`). Notifications are skipped
  when the app may not post them; the banner and the Settings row still show the update. The notification question is asked once, ever;
  "Allow" then opens the app's notification page where the system prompt cannot appear (before Android 13, or after the first request on 13+,
  `notificationAction`). Install without the install permission opens the install question even when it was answered before, and the install
  continues when the app is resumed with the permission (`pending_install`).
- Banner: while a newer version is known than the installed `versionCode` the main screen shows its state with an "Install" button
  (`bannerText`): "Update X available", "Update X ready (tap Install)", "Downloading update X, n%", "Installing update X", "Confirm update X to
  install it", or "Update X: <reason>" after a failure. It is hidden during a voice turn (Recording, Draft, Transcribing, Asking, Speaking)
  and comes back after it. "Install" runs the same pass as Settings' "Install" (mobile-data question first when it applies).
- Status is saved (`UpdateHub.attach(context)`, `UpdateStatusStore.kt`): the stable state (Idle, UpToDate, Available, Ready, Failed with its reason),
  the latest feed and the last check time are kept in `utubot_update` preferences. Transient states (Checking, Downloading, Installing,
  AwaitingConfirm) are not saved. Every process that records a result (the app, the worker, the install receiver) attaches first. A restart
  computes the state from the feed against the installed version (`restoredState`): a feed not newer than installed is UpToDate (a restart
  after an install); a newer one is Available unless the saved state is Ready or Failed (kept with its reason).
- Settings state text: "Update X available (tap Install to install it)"; "Update X ready (tap Install)"; "waiting for your confirmation" when the
  install prompt waits for the user; a failed check with no network says "No connection" (`failureText`, and `Check now` while offline sets it at
  once without a pass). The Settings "Install" button shows while a newer version is known, whatever the state.
- Results (success, failure text, signature mismatch) show in the Settings row and the banner, never spoken; the install receiver saves the
  result in its own process (`UpdateHub.attach`), so a success is not offered again after the package is replaced. The notification tap runs
  only for a new intent: not on a restored Activity (`savedInstanceState`), not from history, and once per intent (`UPDATE_INSTALL_CONSUMED_EXTRA`).
- Schedule: periodic check every 6 h (WorkManager, connected network) plus one check 60 s after app start; "Check now" runs it at once and,
  when a newer build is found, downloads it and opens the installer prompt (a manual install: it ignores the 30 s background rule, but never a
  voice turn). Network use per path: the feed check (a few hundred bytes) runs on any network, mobile data included, and "Check now" never asks
  before it. Only the APK download obeys "Only on Wi-Fi" (`downloadAllowed`): a scheduled pass that must wait queues a one-time pass that
  requires an unmetered network (`scheduleOnUnmetered`); Install (banner, Settings, notification tap) asks once ("Download over
  mobile data?") when no unmetered network is up and no verified APK is cached (`needsMobileConfirm`); "Check now" asks only when a newer
  build is already known, and when none is known it checks first and, if it finds one, leaves it `Available` with the Install button. "Not now" still runs the check
  (without the download), and an install of a cached APK never asks. A download already cached and verified is not downloaded again, and a
  second caller waiting for the lock reuses it.
- Settings: "Update automatically" (default on), "Only on Wi-Fi" (default on). Automatic: download in the background; install only when
  the voice loop is idle (no recording, transcribing, asking, speaking or capturing), retry in 10 minutes otherwise, and never before the
  app has been in the background for 30 s (the time since the app last left the foreground, stored in `utubot_update` preferences, so a
  restarted process keeps counting; a manual install ignores the 30 s). Manual: one notification "Update X available" (channel `updates`, low importance, once per
  version); its tap downloads and installs. The tap follows "Only on Wi-Fi" as Install does: it asks "Download over mobile data?" once, never silently.
- Parity: not applicable (phone only).

## Phone microphone (addendum, UTB-773)

- One capture per phone: the voice service owns the microphone through `ListeningMachine` (Stopped, Starting, Listening, Capturing, Paused). The app launch, the mic tap, the Settings toggle and the release of a pause are requests to it; a request while the microphone is open is refused and logged, never a second capture.
- Logs (`UtubotVoice`): each transition once with its reason (`listen: A -> B (reason)`), each capture `capture#n start|stop reason`, and the live count every 5 s next to the wake levels line.
- Explicit capture: no noise floor and no voice gate while recording; a tap starts it at the tap, a wake word starts it with the audio from 1.5 s before the hit (the 3 s pre-roll minus the phrase tail). Only the wake phrase's own audio is dropped.
- Microphone release for other apps is ON by default (UTB-867; setting `mic_release_off`, stored only when the owner turns it off; Settings: "Release the microphone when another app records", help "Lets keyboard dictation, calls and other recorders use the microphone; listening resumes by itself."). With it off no `AudioRecordingCallback` is registered, and the page's and other apps' pauses and the call or screen-off release are dropped by `VoiceHub.pause`; `MicPauseControl` still runs and applies the pauses that remain (silence, the pause button).
- With it on (UTB-776): a recording counts as another app's only when its `clientAudioSessionId` is not one of our `AudioRecord` session ids (`FrameCapture.ownSessionIds()`); `MicPausePolicy` needs 2 s of foreign recording to pause, 2 s free to resume, and allows at most one pause or resume per 10 s (a held one logs `mic release: transition held`).
- Self-check (UTB-776): 15 s after the launch the log has `selfcheck OK: captures live=<n> loops=<n> pausesLast60s=<n> rms>0=<true|false>` when exactly one capture is live, else `selfcheck FAIL: ...` at warning level.
- One open per start (UTB-779): every open has a generation from the machine; `release()` and shutdown cancel the in-flight open, and an open that is no longer current creates no loop, detector or capture. `wakeOn()` never reopens while Starting; it reopens only a Listening loop without a detector (`wakeOnAction`). The app sends the start once (`VoiceHub.startSent`) even when the launch and the resume both ask. `FrameCapture.start` on a live capture logs `capture refused: already live` and throws; it never opens a second `AudioRecord`.
- Quiet microphones (UTB-783): voicing is relative to the recording. The noise floor is the 20th percentile of its frame energies (the pre-roll included), at least 3; a frame is voiced at energy >= max(4 x floor, 40). The fixed 500 is gone. The live `level` is relative to that threshold. Frames stay 80 ms.
- Normalising (UTB-783): when a recording has voice, the PCM sent to `api.speech` is scaled so its loudest second has rms 2000 (gain at most 30x, never below 1x, clamped to 16 bit). The kept draft is the same audio. Silence is never sent: a recording with less than 300 ms of voice is dropped.
- Never silent (UTB-783): a dropped recording shows "I didn't hear words. Level <rms> (needs <threshold>). Speak closer or louder." in the page and the notification for at least 5 s. A sent recording holds the question first (UTB-1078-5): the page shows the grace bar — `Heard: <transcript>`, `Sending in N s` and a Cancel — for the "Send after" time (3 s by default, the shell's `setSendAfter`), and the research task is created when the hold ends; Cancel drops it. A later `setSendAfter` re-times the next question, not one already held. With the hold off (Send after 0) a sent recording shows "Heard: <transcript>" for 6 s before its answer, as before. A blank transcript shows "I didn't catch any words" and the page submits nothing (the default question "What am I seeing?" is only for the chip). A server or network error shows its message for at least 5 s. All of these use the one page notice (`showNotice`, `NOTICE_MS` 6 s, UTB-790): ignored input and blank turns show one notice each, never a second chip.
- Log (UTB-783, tag `UtubotVoice`): one line per recording, `recording end reason=<user|cap|timeout|cancel> ms=<n> voicedMs=<n> rms=<n> floor=<n> threshold=<n> peak=<n> -> <sending|dropped:<why>>`, then `speech: <chars> chars in <ms> ms` or `speech error: <message>`.
- Clients: the phone app only (the browser extension has no microphone): not applicable.

## Phone microphone: coexist with other apps (addendum, UTB-867)

- Release by default: see the release bullet above. Other apps (keyboard dictation, calls, recorders) get the microphone; listening resumes by itself. Every guard of UTB-776 stays (own sessions ignored, 2 s debounce, one transition per 10 s, guarded unregister).
- Silenced microphone (`SilenceWatch`, `SILENCE_WINDOW_MS` = 3 s): Android 10+ feeds zeros to the apps that lose the microphone. A live capture whose frames are all exactly zero for 3 s is released (`PAUSE_REASON_SILENT`) and logged as `mic silent 3s -> released`. A real quiet room has rms of a few units, never exactly 0, so it never trips this. A gap of more than 1 s resets both the run of zeros and the run of signal. The page shows "Microphone in use by another app. Retrying in <n> s." (`onSilence` sets this text once per silent release, with that retry's delay, and does not count down); the notification shows the fixed text "Microphone in use by another app" for the whole silent state and never the delay. The service stays up with the wake word off too (`idleAction`, `VoiceIdle.kt`). The retry reopens the microphone after 10 s, then 20 s, 40 s, 60 s at most (`silenceRetryDelayMs`); the back-off restarts only after 5 s of sustained signal (`SIGNAL_SUSTAIN_MS`), so one frame of signal between two silences does not reset it. When the retry delivers signal the microphone is listening again and the log says `mic retry ok`. A retry that is still silent is released again. The frame path allocates nothing (plain longs with a NOT_SET sentinel; `HotPathAllocationTest`).
- A tap (push-to-talk) while the microphone is given up never starts a recording: the loop refuses and the page says "Microphone <status>. Recording did not start." (`VoiceHub.pausedText`); the notification shows its fixed silent text while the status is silent, so the refusal text is on the page only then. It holds for every pause kind (silent, courtesy, user, page, other app; `VoiceLoopTest`). A wake word is refused the same way. A refused tap during playback leaves the loop Idle, not Speaking, once the page confirms the stop; `resume()` then recovers and the wake word is scored again (`aRefusedTapDuringPlaybackRecoversAfterThePauseEnds`). A tap in Idle or Listening while the page plays stops the page once (`onStopPlayback`) and then refuses with one message (`aTapAfterAPauseStopsThePagePlaybackOnceAndSaysSoOnce`).
- Every error is an event: `VoiceHub.fail` gives each message an id (`VoiceError`), and the page dismisses by that id, so a repeated identical message shows again (`VoiceHubErrorTest`).
- Shutdown rule (`idleAction`, `VoiceIdle.kt`, `VoiceIdleTest`): when a capture ends and whenever a pause starts or ends, the service stays up through any pause while the wake word is on. With the wake word off, only a silent pause with no other pause keeps it up; any other pause shuts it down. A pending stop (wake word turned off mid-recording, `stopWhenIdle`) always shuts it down; turned on mid-recording (`reopenWhenIdle`) reopens once nothing pauses. A tap that started the service holds the decision off while it is undelivered (`tapPending`); a refused tap is shown first, then `ServiceIdle` settles and, with the wake word off, the service shuts down and the notification goes away. A tap accepted in Speaking is not settled by the tap itself, but it waits up to 1.5 s (`STOP_WAIT_MS`) for the page to stop; a pause that arrives while it waits drops it: a silent pause shows the retry message and keeps the service up, any other pause drops it with no message, and with the wake word off the service then shuts down (5 of 5 on the real service). The pause watch is wired in `ServiceIdle.attach` (`ServiceIdleTest` covers a pause held before the watch and a call pause before the tap).
- Courtesy (`releaseForCourtesy`): while the phone is in a call (`AudioManager.mode` IN_CALL or IN_COMMUNICATION), or the screen is off and the wake word is off, the microphone is released (`PAUSE_REASON_COURTESY`) and resumed when neither holds. Polled every second. The setting "Release the microphone when another app records" gates it too: with the setting off the call and screen-off release does not happen (`VoiceHub.pause` drops it).
- Pause for 10 minutes: the notification action "Pause 10 min" and the Settings button "Pause listening for 10 minutes" hold `PAUSE_REASON_USER` for 10 minutes (`USER_PAUSE_MS`), then listening resumes by itself. Without a running service the button does nothing.
- Visible status: one line, "Microphone: listening | released for another app | released (paused by you) | silent (another app has priority) | off", on the main page overlay, in Settings and in the foreground notification text. It is driven by the real states (`ListeningMachine` through `VoiceHub.listenChanged`, the silence and every pause reason) and updates live. Its logs: `mic state <old>-><new> reason=<reason>` once per change, tag `UtubotVoice`, with the keys `off`, `listening`, `released`, `paused-by-you`, `silent`.
- Pauses owned by the service (silent, courtesy, user) end with the service's capture (`VoiceHub.clearServicePauses`); the page's and other apps' pauses keep their setting. A pause the owner asked for shows over a silence ("released (paused by you)") and keeps showing after the silence's retry clears.
- The status line always shows, "Microphone: off" included (main page overlay, not hidden when off).
- Clients: the phone app only (the browser extension has no microphone): not applicable.

## Phone voice end-to-end test (addendum, UTB-788, UTB-810, UTB-875, UTB-1078)

- A real phone runs the real voice path with only the microphone replaced by a file: the debug build's fourth source `Injected` (`mic_source = Injected`, Settings "Injected file" under "Microphone source (debug build)") reads 16 kHz mono PCM16 from `Android/data/dev.utubot.phone/files/inject/current.wav` (app-private `files/inject/current.wav` as a fallback). Until the PLAY control it delivers room noise (rms 8); a PLAY starts the file from its first frame, in real time (80 ms frames 80 ms apart), then noise again. Everything else is the real code (wake word, ListeningMachine, PromptRecorder, VoiceLoop, upload, page).
- Debug only: `Injected` is a debug-source class (`phone/app/src/debug/`), found by name from `deviceMicOpener`; `MicSource.fromParam` reads `Injected` as VoiceRecognition in a non-debuggable build; the release APK has neither the reader nor the receivers.
- Debug broadcasts (debug manifest only, exported for `adb`, each ignored unless the app is debuggable): `dev.utubot.phone.debug.SET_MIC_SOURCE` to `SetMicSourceReceiver` (`--es source Injected`) stores the source; `dev.utubot.phone.debug.PLAY_INJECTED` to `PlayInjectedReceiver` starts the file in the running injected recording. Nothing plays before PLAY, so a case sends it only after the app shows "Listening. Tap to send." (the tap case) or right before the wake phrase (the wake case).
- How to run it: `phone/scripts/voice-e2e.sh <serial> <wav> <expected-substring>` (one tap case) or `phone/scripts/voice-e2e.sh <serial> --all` (tap speech, wake phrase, room noise, 12 s silence inside a tap). Every recording ends only by the user (a tap, Cancel, the wake phrase again or the cap): there is no silence endpoint, so the silence case asserts the capture is still open after 12 s and ends on the explicit tap. The serial is always passed in. Prints PASS or FAIL with the evidence; exits 1 on FAIL. The script reads the previous source (`mic_source`, with run-as) once, before the first `Injected`, and restores it in one EXIT trap (also INT and TERM) on every path (single case, `--all`, failure, Ctrl-C); after the restore it reads the source back and prints a loud warning and exits non-zero if it is not the previous one. `phone/scripts/voice-e2e.sh --self-test` (no phone; `ADB=<fake adb>` override) proves the restore after `--all` with a failing case and after a success, the warning when the phone does not confirm, and the pass file (written for the version code the fake `adb` reports, removed by a failing `--all`).
- Script checks: the WAV is pushed to the external path and copied to the app's private files; both copies must have the WAV's byte size, or the case FAILs (a stale file never passes). A failed read of the pairing or of `GET /v1/me/research` FAILs the case with the error printed; it never reads as "no new task".
- The pass file (UTB-875): a `--all` run where every case passed and none was skipped writes `$PASS_DIR/e2e-pass-<versionCode>.txt` with three lines (`date=<ISO time>`, `serial=<SERIAL>`, `cases=4`) and logs `pass file: <path>`; the version code is read from the phone with `dumpsys package` (the same read the installer uses) and an empty one FAILs the write. A failed `--all` run removes the pass file of the build on the phone, so a regression on the same version code is visible. A single-fixture run, a failed run and a run with a skipped case write no pass file; a failed write makes the run fail. `PASS_DIR` defaults to `$HOME/.cache/utubot-phone-e2e`. The phone installer installs a build only when this file exists for its version code (`FORCE=1` overrides), so a build reaches the owner only after the real-phone test passed.
- What it asserts: logcat `UtubotVoice` has `recording end ... -> sending` and `speech: <n> chars`; the page (uiautomator dump) shows `Heard: <text>` with the expected substring — in the grace bar while the question waits its "Send after" (3 s by default, UTB-1078-5), so the page is captured from the moment the recording ends and before the log checks (the log buffer only grows), because the bar is gone for good once the hold ends; a new research task (`GET /v1/me/research`, the app's own pairing read with run-as, token never printed) has that question — the read is polled for up to 10 s, because the task is created only when the hold ends. Room noise: `-> dropped`, the page shows "I didn't hear words", no new research task.
- Wake case: the wake phrase starts a recording (`capture#<n> start`, then the page shows "Listening. Tap to send."); a tap ends it (`recording end reason=user ... -> sending`) and the page shows `Heard: <text>`. It needs a synthetic wake fixture (`wake-capital.wav` in `$FIXTURES`); with none the case prints `SKIP` with the reason and the run lists it under `SKIPPED:`, never PASS.
- Notices and log lines are the ones on main (UTB-783): `Heard: <text>` (in the grace bar while the question waits its "Send after", UTB-1078-5), "I didn't hear words. ...", `recording end reason=<user|cap|timeout|cancel> ... -> sending|dropped:<why>`.
- Clients: the phone app only (the extension has no microphone): not applicable.

### Phone research: research browser reader (addendum, UTB-1030, checkpoints B1 to B3)

- Outbound only; the phone wire does not change. `ai-backend/src/utubot/web_reader.py` uses the official MCP Python SDK (`mcp`) over Streamable HTTP at `[research] browser_mcp_url` (no default host), with `Authorization: Bearer <token>` read from the environment variable `[research] browser_token_env` (default `RESEARCH_MCP_TOKEN`).
- One MCP session per read: `initialize` (protocol `2025-06-18`), `notifications/initialized`, then the calls; the session ends when the read finishes (the SDK sends `DELETE`). A 404 mid-read reopens the session once; a second loss is `failed`.
- Only two tools are sent: `browser_navigate` with `{"url"}` and `browser_snapshot` with `{}` (no filename). A tool result with `isError` is `failed`.
- The page URL is the `Page URL:` line of the snapshot; if the snapshot has none the read is `failed` (never the requested URL).
- One process-wide lock: a caller waits `reader_wait_s` (20) for it, then gets `busy`; a read is cut at `reader_timeout_s` (30) with `timeout`. An answer larger than `browser_snapshot_max_bytes` (256 KiB) is refused while it is read (`failed`).
- Outcomes of the client: `ok`, `busy`, `timeout`, `unavailable` (no URL or token, refused token, no answer), `failed`.
- `read_page(url, user=...)` (B3) wraps the client: the browser is used only for a user with `research_browser = true` in `users.toml` (default off; others and no user get `unavailable`); the URL is checked before the browser navigates (http(s) only, public addresses only) and the final page URL is checked the same way (`unsafe`); a snapshot whose host is neither the requested host nor its registrable domain (public suffix list, `publicsuffix2`, offline) is discarded and retried once; a cross-domain redirect that persists is `login_required`.
- Outcome names: `unsafe` is a URL refused by the safety check, so it does not collide with the research pipeline's `blocked` page outcome.
- Not in this checkpoint: use from the research pipeline (B4).
- CLI: `utubot reader-check <url>` prints `final url: ...`, `outcome: ok` and the first 300 characters of the snapshot; on error prints `outcome: <name>` and exits 1.
- Second driver, `GatewayReader` (UTB-1061): the read-only research gateway on VM104 (evreniops PR 289). `GET {[research] browser_gateway_url}/page?url=<URL>` returns the page text with a `Page URL:` line; no token is sent; the request has a 30 s client timeout. `browser_gateway_url` has no default host in code.
- `WebReader.from_config` picks the MCP driver when `RESEARCH_MCP_TOKEN` (`browser_token_env`) is set and `browser_mcp_url` is set, else the gateway when `browser_gateway_url` is set, else `unavailable`.
- Gateway outcomes: a `403` whose body says `host not allowed` is `not_allowed` (the caller falls back to a plain fetch); `5xx` and no answer are `unavailable`; a timeout is `timeout`; other `4xx`, an oversized answer or no `Page URL:` line is `failed`. `read_page` runs the same final-URL and same-site checks on the gateway's answer (the gateway checks only the requested host, not redirects).
- Clients: backend-only (the research browser reader); the phone and the extension see nothing new: not applicable.

### Phone research: the pages a site needs a session for (addendum, UTB-1656)

- The read step of the research pipeline (`research.py::_read`) has a second way to read a page. `[research] browser_read_hosts`
  (host suffixes, empty by default) lists the sites read through the research browser instead of a plain fetch; every other page,
  and every page when the list is empty, is read with plain HTTP as before.
- A page of a listed host goes to the browser only for a viewer with `research_browser = true` in `users.toml` and when the server
  has a browser (`browser_mcp_url` + its token, or `browser_gateway_url`); otherwise it is read with plain HTTP.
- The snapshot is read by `page_outcome.classify`: a page it calls `ok` becomes the source text (folded, cut at `page_max_chars`)
  and the step says `Read <site> through the browser`. Every other end leaves the source without text and the step says
  `Could not read <site>`; `_browser_page` names the three ends `BROWSER_READ`, `BROWSER_SIGN_IN` and `BROWSER_FAILED`. A plain
  page read that was refused with 401, 403 or 429 (`SIGN_IN_STATUSES`) says `<site> did not let me read it (it may need you
  signed in)` instead; every other failure keeps `Could not read <site>` (UTB-1027-1).
- Only a real sign-in wall is named in the answer: `read_page`'s `login_required` (the browser ended on another site) or a
  snapshot `classify` calls `login_required`. One `{"type":"text"}` block per site with `SIGN_IN_NOTICES[lang]` ("You need to sign
  in to `<site>` to read that page." in English, one line per answer language, English when the language has none), a site two
  pages of named once. It is part of the answer the phone is served (`answer.blocks` of `GET /v1/me/research/{id}`), not only a
  step.
- A read that ended for another reason never says a sign-in is needed: `busy` (the browser takes one task at a time and the wait
  ran out), `timeout`, `unavailable`, `not_allowed`, `unsafe`, `failed`, and a `blocked` (captcha) page.
- Setting: `research.browser_read_hosts` (server settings, `live`, group "Research: pages and images"); `config.example.toml`
  carries it with an empty default and the note that the list holds the sites the owner is signed in to.
- Clients: the phone page shows the block as ordinary text; no wire change. The TV has no research UI. Browser extension: n/a
  (the `phone-research` row of the parity matrix).
- Tests: `tests/test_research.py` (a listed site is read through the browser and not with plain HTTP; an unlisted site and the
  empty default are plain; a login form and a redirect to a login site each put the notice in the served answer; six other ends
  leave the step and never ask for a sign-in; a site two pages could not read is named once; the notice is in the answer's
  language).

### Phone research: reading sites (addendum, UTB-1027-3)

- Additive table `reading_sites(url, site_name, visit_count, last_read_at, sign_in_status)` (`url` primary key; defaults
  `site_name = ''`, `visit_count = 0`, `sign_in_status = 'unknown'`; `last_read_at` null until read). It records which pages the
  research pipeline reads and whether the site asked for the owner's sign-in.
- The read step of the pipeline records a site after a successful page read (plain HTTP or the research browser): the row
  counts one visit, stamps `last_read_at` with the server clock, sets `sign_in_status` to `ok` and keeps `site_name` as the
  page's host. A page refused with 401, 403 or 429, or a browser read behind a sign-in wall, sets `sign_in_status` to
  `sign_in_required` without counting a visit or stamping a read time; other failures record nothing.
- Admin endpoints (admin only; ordinary user `403`, no token `401`):
  - `GET /v1/admin/reading-sites` (also `/admin/reading-sites`) -> `{"sites":[{"url","site_name","visit_count","last_read_at","sign_in_status"}]}`,
    newest read first.
  - `POST /v1/admin/reading-sites/{url}/mark-read` (also `/admin/reading-sites/{url}/mark-read`; `url` may carry slashes and be
    percent-encoded) -> the updated site row with `visit_count` raised by one and `last_read_at` set to now; an unknown url is
    created with `visit_count = 1`, `site_name` its host and `sign_in_status = unknown`.
- Web admin page: `#/admin/reading-sites` (`web/ui/js/pages/readingsites.js`, linked from the Admin page) lists the sites with
  their status and visit count and has a `Mark read` button for each.
- Clients: backend-only (the phone page and the TV app see nothing new; the extension is not applicable): the admin sees the
  table on the web UI. Tests: `tests/test_research_reading_sites.py`.

### Phone research: sign-in notice in the answer (addendum, UTB-1027-4)

- The answer JSON carries a `notice` field beside `spoken` and `blocks` (in the stored answer only when a site refused;
  `client_answer` always sends it, null when none). A page read refused with 401, 403 or 429 (`SIGN_IN_STATUSES`), or a
  browser read behind a sign-in wall, is collected once per site hostname (`site_of`), in the order the pages were read.
  One or more refused sites make `notice = {"sites":["<host>", ...],"message":"Some pages needed a sign-in"}`; no refused
  page makes it null. The notice adds no step and does not change the answer text or the blocks: the older per-site text
  block for a browser sign-in wall stays as before (UTB-1656).
- Clients: the phone page can show `notice.message` as a banner above the answer, separate from the answer text; the TV
  has no research UI and the extension is not applicable (`phone-research` row of the parity matrix).
- Tests: `tests/test_research_notice.py` (a refused page carries the notice with its site and leaves the answer text and
  steps unchanged; two refused sites are both listed; every page read successfully gives null; a browser sign-in wall
  also lists its site).

### Phone research: browser fallback for refused pages (addendum, UTB-1027-2)

- The read step of the research pipeline (`research.py::_read`) falls back to the research browser when a plain page
  read is refused with 401, 403 or 429 (`SIGN_IN_STATUSES`): it calls `web_reader.read_page` for that URL through
  `_browser_page` instead of leaving the step as a refusal. The fallback runs only when the server has a browser, the
  viewer has `research_browser = true` in `users.toml`, and the accurate writer's whole routed chain (`[llm.answer]`
  through `[llm.tasks.accurate_write]`, `accurate_model` and fallbacks included) is local engines in the gateway's
  cached model classes; otherwise the old path runs unchanged. A host in `[research] browser_read_hosts` already goes
  to the browser before the plain read, so the fallback is for every other refused host.
- On success the browser snapshot text becomes the source text (folded, cut at `page_max_chars`), the site is recorded
  as read (`ok`, one visit) and the step says `Read <site> via your browser`. A browser sign-in wall (the browser
  stayed on another site or the snapshot is a login form) records `sign_in_required`, adds the site to the answer's
  sign-in text block and the `notice`, and leaves the step `Could not read <site>`. Every other browser failure
  (`busy`, `timeout`, `unavailable`, `not_allowed`, `unsafe`, `failed`, a captcha page) leaves `Could not read <site>`,
  records nothing and never says a sign-in is needed.
- With no local writer model, no `research_browser` setting, no server browser or a plain failure other than 401/403/429,
  no browser call is made and the old step, sign-in notice and reading-site record are unchanged.
- Clients: backend-only; the phone page sees the step and the answer text it already shows, no wire change. The TV has
  no research UI; the browser extension is not applicable (`phone-research` row of the parity matrix).
- Tests: `tests/test_research_browse.py` (401, 403 and 429 each read through the browser fallback with the snapshot
  text in the writer prompt and the site recorded as read; a cloud-only or unknown writer model skips the fallback and
  keeps the old sign-in warning; no `research_browser` setting skips it; a 500 never calls the browser; a fallback
  sign-in wall names the sign-in in the answer and the notice).

### Phone research: bounded agent loop (addendum, UTB-1027-5, research agent checkpoint C4)

- `src/utubot/research_agent.py` (new) holds `run_agent(session, llm, task, messages, max_iterations=...)` and
  `openai_tools()`: the registry `TOOLS` of `research_tools.py` wrapped as OpenAI function schemas. The loop accepts
  one `ToolSession`, asks the model with `tools` and `tool_choice="auto"`, executes each tool call through
  `session.call` (unknown tools and bad arguments come back as refusals, never raises), feeds each result back as a
  `tool` message capped at `[research] tool_result_max_chars`, and asks again. A reply with no tool call ends with
  its text; at most `[research] agent_iterations` (default 5) tool-call rounds run, and a further request for tools
  stops with `capped=True` and the partial answer assembled from the model's text or the executed tool results.
  The return carries `text`, `spoken`, `blocks`, `iterations`, `tool_calls`, `capped` and `results`.
- `src/utubot/config.py` adds `[research] agent` (bool, default false: the feature flag) and `agent_iterations`
  (int, default 5); both have entries in `ai/settings/server_schema.json` and `config.example.toml`.
- The research pipeline (`research.py::_pipeline`) checks `cfg.research.agent`: with it off the old direct
  search/read/write pipeline runs unchanged; with it on the task delegates to `_agent_pipeline`, which builds one
  `ToolSession` for the question (the app passes the content service, ASR backend and YouTube gate) and calls
  `run_agent`. The agent's assembled answer goes through the answer contract (a valid JSON reply is validated, the
  partial text becomes a fallback answer with the sources the tools found, pick fallback and give-up marking stay).
- Clients: backend-only; the phone page, the TV and the browser extension see no wire change (`phone-research`
  parity n/a). Tests: `tests/test_research_agent.py` (flag and default cap, tool execution and conversation,
  default/configurable caps with partial answer, refusals, result cap, pipeline unchanged with the flag off and
  delegating with it on); `tests/test_research.py` stays green.

## Gateway tool calls (addendum, UTB-1029, research agent checkpoint A2)

- Backend only (`src/utubot/llm.py`); no client wire changes. `LLMClient.complete()` and `chat_result()` take optional `tools` (OpenAI function schemas) and `tool_choice`. Without `tools` the request body is unchanged (`model`, `messages`, `max_tokens`, `temperature`, plus `reasoning_effort` when the task sets it); `tool_choice` alone is not sent.
- A reply's `choices[0].message.tool_calls` is parsed into `Completion.tool_calls` and `ChatResult.tool_calls`: a list of `ToolCall(id, name, arguments, raw_arguments, error)`, in the order the model sent them. `arguments` is the parsed JSON object; when it is not valid JSON or not an object, `arguments` is None, `raw_arguments` keeps the string and `error` says why. The call is kept, not dropped, so the caller can answer it with the error. An entry without a function name is ignored. A `tool_calls` value that is not a list is a malformed reply (`LLMError`), as before.
- A reply with `tool_calls` and no text is no longer an error in `chat_result()` ("model returned no answer" is raised only when there is neither text nor tool calls). Callers that never pass `tools` see no change.
- Clients: backend-only plumbing for the research agent (checkpoint A2 of the research agent plan); the phone and the extension see nothing new in this checkpoint: not applicable.

### Server settings (addendum, UTB-1081)

- Plan model: `ai/MCP_CONFIG_PLAN.md` (layers, audit, restart flags). Built here only for `[research]`, admin only, no per-user scopes yet.
- Schema: `ai/settings/server_schema.json` (one entry per `[research]` field, with `title`, `description`, `apply` `live` or `restart`). The loader is `ai-backend/src/utubot/server_settings.py`. `tts_key_file` and `browser_token_env` are never in the schema, the document or a write (a file path and an env name, not values).
- `GET /v1/admin/server-settings` -> `{"groups","settings":[{key,value,default,from:"config|overlay",apply,restart_needed,...}],"restart_needed"}`.
- `PUT /v1/admin/server-settings` `{"settings":{key: value | null}}`: all changes validated as one configuration, then one transaction; `null` removes the overlay and the file's value applies again. `400` names the key. Non-admin: `403`.
- `GET /v1/admin/server-settings/history?limit=` -> `{"entries":[{id,key,old,new,by,token,at}]}` (token is the token id, never the token).
- Overlay table `server_settings(key, json, changed_at, changed_by)`; audit `server_settings_audit(id, key, old_json, new_json, by_user, token_id, at)`; both additive.
- Merge: `build_services` merges the overlay over `config.toml` before any service is built. A `live` change replaces `cfg.research` (read per use). A `restart` key (`workers`, `image_cache_mb`, `browser_mcp_url`, `browser_gateway_url`) is saved and reported `restart_needed` until the server restarts.

## Video facts in the metadata cache (addendum, UTB-681, research 1.1)

- `video_meta` rows written from a yt-dlp answer (`extract_meta`) keep, beside the older keys, `subscriber_count` (channel followers), `view_count`, `like_count`, `upload_date` (`YYYYMMDD` string), `channel_verified`, `chapters` (`[{start_s, title}]`, titles capped at 200 chars, at most 40), `categories` and `tags` (at most 15 each). A key yt-dlp did not return is null (and absent from a stored row).
- Server-only: no endpoint returns these keys yet. The research pack (research-context plan, phase 1) reads them; the wire shapes above stay as they are until then.

### Phone research: reply handling (UTB-1121)

- The writer's reply is read by `research_reply.py`: strict JSON first, then fenced or prose-wrapped objects, then `json_repair`. A reply that still does not parse becomes a fallback answer (`answer_quality: "fallback"`, `fallback: true`): the screen description or a short note, never the raw JSON. The spoken line and every text block are sanitised of JSON keys, braces and links. A reply that does parse is no exception: a `spoken` field that is itself JSON is never the spoken line, the first text block's words stand in (UTB-2348).
- A reply cut short (`llm.chat` appends `CUT_MARK`) is asked once more with the answer limit doubled (`TRUNCATION_RETRY_FACTOR`) and a note to be shorter. `write_max_tokens` (6000) is the writer's limit.
- The raw reply of a failed parse is logged to the ledger: component `research`, category `bug`, message `REPLY_FAILED_LEDGER`, detail capped at 4000 characters.
- Dependency: `json-repair>=0.30` in the `research` extra.
- The phone sends `spoken_detail` (`off`, `short`, `medium`, `full`) with every research question; the server stores it and obeys `off`: no speech job, no call to the voice service, `speech_reason: "off"` on the task. The server does not shorten the spoken line for `short` or `full`; the page decides what it reads. A body without the field behaves as before (`medium`).

## Extension version (addendum, 2026-12-24, UTB-1641)

The server learns which extension version each paired browser runs, so a release can say whether the owner's browser has it yet.

- The extension sends `X-Utubot-Extension-Version: <manifest version>` on every call it makes to its backend (`extension/src/background/client.js`; the version is read once from `runtime.getManifest()` in `extension/src/shared/api.js`). It goes only to the backend's own origin, beside the bearer token, on every call: health, pair, summaries, cuts and the ledger report.
- The server keeps the last report per paired device: `device_tokens.ext_version` and `device_tokens.ext_seen_at` (additive columns). Only a paired device's token has a row to write. A version that is not a plain one (empty, longer than 64 characters, or not starting with a digit and holding only `0-9A-Za-z.+-`) is dropped and the call still answers; the last report is the one that stands.
- `GET /v1/admin/browsers` (admin only) -> `{"browsers":[{"id","user","device","ext_version","ext_seen_at","created_at","last_used"}]}`, newest report first. Only a device that has reported a version is in it, so a TV, the phone and a browser that has not called since this revision are absent. `403` for an ordinary user.
- The device rows of `GET /v1/me/devices` and of `GET /v1/admin/users` carry no new key (the phone-build addendum below adds `app_version` and `app_flavor` to the rows of `GET /v1/me/devices` only); `utubot user devices` prints `ext <version>` after the device name of a browser that reported one.
- Clients: the extension is the only sender. The TV app already reports its own app version through settings sync (`app_version`, `UtubotSettingsSync`) and the phone app has no version to report, so neither sends this header (row `extension-version` in the plan's parity matrix).

## Phone builds on the wire (addendum, 2026-12-24, UTB-1764)

The server tells which build each linked device runs and which phone build is newest, so the devices page can say when a phone is behind.

- `GET /v1/me/devices` (the caller's own devices): every device row carries `app_version` (the version the device last reported
  through `POST /v1/device/reports`, `""` when it never did) and `app_flavor` (the `app.flavor` of that report, `""` when it
  carried none); a top-level `phone` key carries the newest phone build the server knows — `{"version_name","version_code"}` from
  the published `phone.json` feed, or `null` when none is published. Old clients read the keys they know and ignore the rest.
- The phone reports its build once per build on its update check (`UpdateWorker`, `VersionReporter`), with the documented report
  shape: `schema` 1, `app` `{"version","code","flavor":"phone"}`, `device` `{"model","sdk"}`, empty `failures` and `events`. The
  server stores the report as it came and keeps the last `app.version` and `app.flavor` per device (`device_reports.app_flavor`,
  an additive column). The TV reports its own version through the same endpoint with its crash reports.
- The feed is written by `utubot app publish-phone` from a signed APK (docs/server.md, "Updates"); the release sync writes the
  TV feeds only, so publishing the phone feed is the owner's step. The train installs the phone build of a release over adb and
  shows a phone behind in its own status.
- Clients: the phone is the only sender of a phone build report; the browser extension has no app build to report (row
  `extension-version` in the plan's parity matrix).

### Film start timing (addendum, 2026-12-24, UTB-1654)

- Clients: **TV app only**. The browser extension plays no films and has no u·tubot player (`ai/BROWSER_EXTENSION_PLAN.md`, the rows `film-*`
  "Not applicable"), so there is no film start to time there; the phone has no film player either. The wire contract does not change: no
  endpoint, field or route is added, and the server's part of a start is the three asks below, as they have always been.
- The TV writes one logcat line per phase of a film's start, tag `UtubotFilmStart` (`adb logcat -s UtubotFilmStart`): `begin`, `prepare`,
  `subtitle attach` (carried by the first source, selected, or reopened — a second prepare, which drops the buffer), `first frame`,
  `playing`, a `gap` per buffering with its length and whether it fell before or after the first frame, and an `end` line. Every number is
  milliseconds since the source was opened. No file is written, nothing is uploaded, and no line holds an address, a token or a title:
  the subtitle line names the language alone, and the picker's label of a subtitle (its language and the name of its file, which carries
  the title of the film) never reaches the player.
- A film's first source carries its subtitle when the file is on the TV already: the viewer's pick, or the subtitle that release ended up
  with in the language the account asks now (`UtubotFilmSubtitles.carriedChoice`, kept per release and per language by the TV). Then the
  start asks the server nothing for subtitles and opens the source once. A subtitle whose file is not there is fetched while the film plays
  and merged in with one open of the source (UTB-1247); the trace names that merge (`reopened`) and its gap.
- The server's part of a start, and what it costs (measured on loopback against the mock add-on, UTB-1654): `GET /v1/films/prefs/subtitles`
  (a row of the database, no add-on ask), `GET /v1/films/subtitles` (one add-on list per release, kept for an hour: a second ask of the
  same release makes none), `GET /v1/films/subtitles/{id}.vtt` (the list is already kept, so one file download per release), and, for a
  series, `GET /v1/films/episode-title` before Play. A `duration_ms` on the list is the only ask that downloads every listed subtitle.
  `ai-backend/tests/test_film_start_timing.py` pins the number of add-on asks, that a warm release asks none, that the wait for the add-on
  is an `await` (the other asks of the start are answered while it runs) and that only the length ask downloads the files.

## Voice command grammar (addendum, 2026-12-25, UTB-1104 A1; step A1b, 2026-12-28, UTB-2803)

Step A1 of the voice remote plan: the first words a device hears are read by rules, with no model.
`ai-backend/src/utubot/voice_commands.py` turns one transcript into a command or into nothing, and
`ai-backend/src/utubot/voice_phrases/<language>.toml` holds the words of one language: `en.toml`,
`tr.toml` and `nl.toml` (step A1b). Nothing is on the wire yet: no route, no endpoint, no client
change, and a text that is not a command reaches the intent gate and the model exactly as today.

- `parse_command(text, language="en") -> Command | None`, with `Command(action, args, confirm)`.
  **It returns None for a question; no model is called.** A question, a chat line, an address or a
  text over 200 characters is `None`; an unknown language raises `ValueError`.
- Actions (the tool names of the live server, `realtime/internal/intent/tools.go`, where they
  exist): `play`, `pause`, `resume`, `seek`, `restart`, `stop`, `next_episode`, `previous_episode`,
  `next_part`, `previous_part`, `search`, `open_title`, `back`, `home`, `subtitles`,
  `whats_playing`. The same actions and the same arguments in every language.
- Arguments: `seek` `{"by_s": int}` — signed seconds, clamped to ±86400; `search`
  `{"query": str, "scope": "youtube"|"films"|"all"}`, the default scope `all`, and the scope words
  `series` and `movies` mean `films`; `open_title` `{"title": str}`. Every other action carries no
  arguments. `confirm` is true for `open_title` alone: the screen asks before it opens a title it
  heard. A query and a title keep the casefolded words of the transcript.
- Reading order: normalise (casefold, every other punctuation mark a space, spaces collapsed; for
  `tr` the two Turkish i's are put in place first, "İ"→"i" and "I"→"ı", because "İ" casefolds to
  "i" plus a combining dot above and "I" to "i" instead of "ı", and either would split the word),
  drop a leading wake word (`hey jarvis`, `ok jarvis`, `jarvis`) and the politeness around the command
  (`please`, `can you`, …), then a text that starts with a question word, or that holds a question
  particle of the language anywhere in it (the Turkish `mi`/`mı`/`mu`/`mü`), is a question — except
  the `whats_playing` phrases ("what's playing", "what is playing", "ne oynuyor"), which are exact
  matches found before that rule. Then the exact phrases, the seek family, the search family and
  the open-title family.
- Every word of a family comes from the phrase file, never from the code: `[seek]` names the words
  that lead a seek per direction and the gap words between them and the count, `[search]` the search
  verb, the rows with the scope each names, the preposition and the words that alone are no query,
  `[open_title]` the verbs that open a title and the article and kind word behind them, and
  `verb_last` says whether the verb stands at the end of the sentence (Turkish) or first (English,
  Dutch). The seek count and its unit may stand anywhere in the sentence and the direction words may
  stand on either side of them ("skip 30 seconds", "30 seconden vooruit", "30 saniye ileri git"); a
  body that names both directions is no seek.
- A title is a name, not a sentence: more than 8 words, or a question word inside it, and
  "play the part again where he laughs" stays a question. A text holding `://`, `www.` or a
  digit-dot-digit address is never a command.
- Tests: `ai-backend/tests/test_voice_command_grammar.py` (74 commands over every action, 42
  questions and chat lines that must stay `None`, and that the module imports nothing of the
  backend but the standard library) and
  `ai-backend/tests/test_voice_command_grammar_languages.py` (a command table and a question table
  per language, a table of the owner's own phrases in lower case, with a capital first letter and in
  all capitals, one cross-language table where the same command in three languages gives one action
  and one set of arguments, and that the three files hold the same shape).
- Clients: backend-only plumbing; the phone, the TV app and the extension see nothing new in this
  checkpoint (no route reads the grammar yet): not applicable. The extension's side stays the
  `voice-control` row of the plan's parity matrix until a voice client checkpoint gives it a Talk
  button of its own.

## Device commands (addendum, 2026-12-28, UTB-1104 A0)

Step A0 of the voice remote plan (`ai/VOICE_CONTROL_PLAN.md` 2.3): the backend half of the channel that carries a
command to a paired TV. Everything is behind `[voice] enabled` (default `false`: both routes answer `404`) and
behind a device token — a config token or a browser session gets `403 "the command channel is for a paired
TV"`. The device id always comes from the token, never from a parameter of the request. The rules are the ones of
2.3 (sent once, an expiry, one device per command); the frames and the ack states are the ones written here, and
the Go live server's frames call the action `tool` and the refusal `refused`, so a move there renames fields on
both sides.

- `GET /v1/device/commands?wait_ms=25000` -> `{"commands":[{"id","action","args","expires_ms"}]}` with
  `Cache-Control: no-store`. `wait_ms` is at most `[voice] command_poll_max_ms` (25000); with nothing queued
  the request is held until a command arrives or the wait is over, and it ends at once when the TV hangs up.
- `POST /v1/device/commands/{id}/ack` `{"state":"done"|"failed"|"unsupported"}` -> `{"ok":true}`. Only the
  device the command was made for may ack it, and only once it was handed to it: any other device, an unknown id
  or a command no poll of that device took is `404`, a state outside the three is `400`. Acking the same state
  again is `{"ok":true}` and leaves the record as it is; acking another state is `409`. A command past its
  expiry still records its ack and is kept marked late.
- Actions are the closed list of the grammar without `whats_playing` (a question), plus `show_briefing`: `play`, `pause`,
  `resume`, `seek`, `restart`, `stop`, `next_episode`, `previous_episode`, `next_part`, `previous_part`,
  `search`, `open_title`, `back`, `home`, `subtitles`, `show_briefing`. An argument is a plain, finite value (`str`, `int`,
  `float`, `bool`), a text at most `[voice] command_arg_chars` (200) and never an address (the shapes the
  grammar refuses in a transcript: `://`, `www.` or a digit-dot-digit, anywhere in the text); the arguments
  together stay under `[voice] max_args_bytes` (4096). Anything else is `400` — `413` when they are too large —
  and a command for a device the user does not own is `404`.
- `POST /v1/me/command` `{"device_id","action","args"}` queues one command for a device of the caller and answers
  the queued frame `{"id","action","args","expires_ms"}` plus `"woken"` (`true|false`). Behind `[voice] enabled`
  (else `404`), the caller needs a token (phone/web/config token or a paired TV's own token; an anonymous call is
  `401`); unknown body fields are `400`, an action outside the closed list is `400`, a device the caller does not
  own is `404`. `show_briefing` takes only `{"briefing_id"}`: the id matches `[A-Za-z0-9_-]{6,64}` and is one of
  the caller's stored briefings, else `400` / `404`. When `show_briefing` is queued for a device that is not
  connected (no poll open or ended within 30 s), the backend calls the host TV waker before queueing:
  `POST <tv_waker_url>/<tv_waker_wake_path>?tv=<short name>` with `Authorization: Bearer <token>` where the short
  name comes from `[voice] tv_waker_names` (paired device name -> waker name, case-folded) and the token from the
  env var named by `tv_waker_token_env`. The waker's address, token and failure are never logged; an unset waker
  or a failed wake still queues the command and reports `"woken": false`.
- A command expires `[voice] command_ttl_s` (10) after it was made and is **sent once**: the poll that hands
  it over removes it, so a reconnect never replays it. Its record is kept `command_keep_s` (600) and then
  dropped. The queues live in the backend process's memory: one process holds them and a restart drops what
  is at most ten seconds old, which is the intended behaviour.
- Built here: `POST /v1/me/command` and the TV waker (`tv_waker.py`), and on the TV side `UtubotDeviceCommandsRunner`
  (the long poll, the main-thread execution and the ack) and `UtubotCommandExecutor` (`show_briefing` opens the
  briefing screen through `UtubotBriefingOpen` and acks `done`, a missing/unsafe id or expired command `failed`,
  any other action `unsupported`). Not built here: the phone page that sends the command, the choice between two
  TVs, the wait for the ack, and the `mode=execute` change of `POST /v1/me/playback/resolve`.
- Tests: `ai-backend/tests/test_device_commands.py` (a fake TV's long poll answered in under a second, the
  send-once and expiry rules, the ack and its refusals — including a command no poll took and a second ack with
  another state — that one user's TV never gets another's command, the closed action list with `show_briefing`, the
  phone route queueing and waking an idle TV, no wake for a connected TV, its refusals and voice-off `404`);
  `common/.../UtubotCommandExecutorTest` and `UtubotDeviceCommandTest`.
- Config: `[voice] tv_waker_url` (`""`, empty sends without a wake), `tv_waker_token_env` (`"TV_WAKER_TOKEN"`),
  `tv_waker_wake_path` (`"/wake"`), `tv_waker_timeout_s` (`8.0`), `tv_waker_names` (`{}`).
- Clients: the TV app polls, executes and acks `show_briefing` (see "Briefings: the TV view"); the phone page and
  the extension's `voice-control` side remain later checkpoints.

### Link measurement and the stream choice (addendum, 2026-12-08, UTB-1120)

- The TV keeps its own link estimate, device-local, not synced: the throughput (bits per second) of large media loads (at least 1 MiB) for 20 minutes, persisted in the `utubot_link` preferences. Progressive film loads are not fed (their speed is the film bitrate, not the link's). The estimate is the 90th percentile of the window, unknown below 6 loads.
- The effective link for the stream choice starts from 0.7 of the Wi-Fi link speed (Mbit/s, `WifiManager`), else 200 Mbit/s. A measurement can raise it; only a real film stall (recorded in the preferences within the window) lets a measurement lower it. A stream whose average bitrate times 1.5 exceeds it ranks below the ones that fit.
- A film's stall record carries `linkMeasuredKbps`, `linkWifiMbps`, `linkWifiBandGhz` and `linkWifiRssi` in `detail`; the meter and Wi-Fi are read once per record. Its `throughputKbps` stays NULL until the first completed media load; `hosts` is always a JSON array, filled when a load starts (a new attempt can even carry the previous source's), so a request that hangs still carries its hosts. A film's loads are fed to the record like any other, so a stall mid-playback usually carries both.
- Under Auto (the default and original rule), the film's buffer time target comes from its bitrate and the byte cap (`FilmBufferPlan`): at most 10 minutes and never below the old 30 s medium target. Under Auto playback starts after 20 s of buffer, or after 15 s on a rebuffer; when the cap holds less at the bitrate, the threshold is what the cap holds with a 10% margin, and a film starts when the cap is holding the loading. Loading has hysteresis at the target. High and Highest are the `Film buffer: Auto / High / Highest` setting (UTB-1335-1, built here; see "Film buffer setting" below); the "Slow network" notice with the Wi-Fi band is UTB-1335-2 (the stall already shows the disk-cache notice, or the "This stream loads slowly…" toast) and the buffer readout is UTB-1335-3, both not yet built.
- Device-local: the link samples live in the `utubot_link` preferences and are not a synced setting.
- Parity: TV only — the browser extension has no film player, so it neither picks a film's stream nor sizes a film's buffer. The row is `film-link` in `ai/BROWSER_EXTENSION_PLAN.md` (section 3): "Not applicable" on both desktops.

#### Film buffer setting (UTB-1335-1)

- `film_buffer` is a device-only setting of this TV (stored as `auto`, `high` or `highest`, default `auto`, not synced); Auto keeps the original rule, High asks for a 40 s start threshold and a 90 s target floor, Highest for 60 s and 180 s, and the byte cap still bounds the start threshold and the 10-minute maximum bounds the target.

### Subtitle sync (addendum, 2026-12-25, UTB-2467; the server routes 2026-12-28, UTB-2808; the scoring of a whole list 2026-12-28, UTB-2908)

The server listens to a few sampled windows of a film, hears what is said, and works out how the timing of one
listed subtitle differs from the stream (`ai-backend/src/utubot/subsync_service.py`, the fit in `subsync_fit.py`).
It changes nothing itself: the answer is a verdict and one line, and the TV re-times the WebVTT it downloads.

#### The two routes

- `POST /v1/films/subtitles/{id}/sync?source_key=&file_name=&size=` starts the sync of one listed subtitle. The
  release facts are the query parameters of the list and the file routes; the body is
  `{"stream_url": "...", "duration_ms"?: >= 1, "audio_lang"?: "..."}`. The stream's address goes in the body, as
  a film cut's does: kept in memory for the job, never stored, never logged, never echoed, at most 4096
  characters; `duration_ms` is the stream's length and `audio_lang` the language of the audio track the film
  plays in, both optional. Signed-in users only; an empty subtitle id or one over 64 characters is 404.
- `GET /v1/films/subtitles/{id}/sync` with the same facts and no body answers the same body: the running job,
  the stored verdict, the last failure of this process, or `none` (jobs live in memory, so a restart answers
  `none` unless the verdict is stored).
- The statuses of both: `200` a stored or a finished answer, `202` the job runs and the client polls, `400` a
  bad fact (a release key the server cannot read, a body it cannot validate), `404` a subtitle the server does
  not offer for this film — which is also what an older server with no sync route answers, and the TV shows one
  line and changes nothing — `409` another film is being synced right now.

#### Scoring every listed subtitle at once

- `GET /v1/films/subtitles/fit?source_key=&file_name=&size=&lang=&duration_ms=` scores every subtitle of
  the picker's list (`show_all`, the same facts as the list route) against the words already heard of that
  release. No film byte is read and no speech engine runs: the stored evidence is matched against each
  subtitle's cues and fitted, and every verdict is stored in `film_subtitle_sync` exactly as the sync of
  that file would store it, so a later `POST .../sync` of the same file answers at once. Signed-in users
  only; 400 for a bad release key, and the list's own refusal (`502`, or `404`) when the add-on fails.
- The body is `{"evidence": false, "subtitles": []}` when nothing was heard of this release yet, else
  `{"evidence": true, "best": <id|null>, "subtitles": [{"id","verdict","offset_ms","scale","confidence",
  "anchors"}]}` — the same verdicts, offsets and confidences as the one body above, with the number of
  anchors behind each. A subtitle whose file cannot be downloaded is `uncertain` with `0` anchors and no
  stored row.
- `best` is the subtitle the client may apply at once: the one whose verdict is `in_sync` or `shift` at
  confidence `high` with the most anchors, a tie going to the smaller absolute offset; `null` when none
  qualifies. A client that wants a subtitle synced starts the job for it as usual — `best` only says which
  one is worth starting.
- Clients: TV only (no film player and no film subtitle picker in the browser extension, as for the sync
  routes above).

#### The one body, from both routes

    {"state": "none"|"running"|"done"|"failed",
     "reason": <str|null>, "message": <str>,
     "verdict": <str|null>, "offset_ms": <int|null>, "scale": <float|null>,
     "confidence": <str|null>}

- `state` is `running` while the job listens, `done` when a verdict is stored, `failed` when the job stopped
  with a `reason`, and `none` when nothing is known for this subtitle of this release.
- `reason` is why it stopped (one of the ten below, or `subtitle_unavailable`), never an address, and null
  whenever the job runs or finished. `verdict` is `shift`, `in_sync`, `uncertain`, `different_cut` or
  `other_language`, `confidence` is `high`, `medium` or `low`, and all three are null while the job runs and when it
  failed. A client reads a null as the empty string it is told to be.
- The line is `new cue time = scale * old time + offset_ms`: `offset_ms` is added to a cue's own time, so a
  negative offset moves every cue earlier (the speech was heard before the cue was timed) and a positive one
  moves them later; `scale` is the frame-rate ratio and 1 when the file is timed at the stream's rate. Both are
  null until a verdict is stored.
- `message` is the one line for the viewer, in the server's words, and is never empty on a finished or a failed
  answer.

#### Every message the server can answer

| `reason` | `message` |
|---|---|
| `busy` (409) | Another film is being synced right now; try again in a moment. |
| `subtitle_unavailable` (404) | the refusal's own line: "That subtitle is not offered for this film." or "That subtitle file has no readable lines." |
| `no_audio` | This film has no audio track, so its subtitles cannot be checked. |
| `tracks_unreadable` | The film's audio tracks could not be read. |
| `budget` | The film is too large to check within the byte limit of a sync. |
| `stream_refused` | The film stream could not be read for syncing. |
| `window_failed` | A window of the film could not be read. |
| `asr_failed` | Speech to text failed for this film. |
| `timeout` | Checking the subtitles against the film took too long; nothing was changed. |
| `failed` | The subtitles could not be checked against the film; nothing was changed. |

And the lines of an answer that has a state of its own: `running` — "The subtitles are being checked against
the film."; `none` — "These subtitles have not been checked against this film yet."; the verdict
`other_language` — "The film is spoken in another language than these subtitles, so they cannot be checked.";
and the four verdicts of the fit: `in_sync` — "The subtitles already match the film. Nothing was changed.";
`different_cut` — "This subtitle file is a different cut of the film, so it cannot be synced to this stream.";
`uncertain` — "The subtitles could not be checked against the film closely enough. Nothing was changed.";
`shift` with confidence `high` — "The subtitles come <n> s too early; syncing moves every cue <n> s later." (or
"too late" and "earlier"), or "The subtitles are timed for another frame rate and come <n> s too early; syncing
rescales and shifts them." when `scale` is not 1; `shift` with any other confidence — "It looks like the
subtitles come <n> s too early, but this is not certain." (with "are timed for another frame rate and" when
`scale` is not 1): it promises no change, for a TV that applies only `high`.

#### What is stored, and the limit

- Two shared tables, keyed by the release and the subtitle file and never by a user: `film_audio_evidence`
  (the words heard in the sampled windows, with their times, per film file) and `film_subtitle_sync` (the
  verdict per subtitle file, by the sha1 of its bytes). Only text with times is stored: no sound, no film
  bytes, no address, no key. The evidence of the last `[films.sync] evidence_max_files` releases (200) is
  kept, the oldest goes.
- The limit of one job: at most `[films.sync] max_bytes` (2 GiB) of film bytes read through the guarded seek
  proxy, `[films.sync] job_timeout_s` (180 s) for the whole job, and `[films.sync] max_jobs` (1) job server
  wide — a second film is answered `busy` (409) while one runs, and the same release joins its running job.
  The fit's own rules are the twenty-two fit keys of `[films.sync]` (`docs/server.md`).
- One log line per finished job (seconds, bytes read, windows, anchors, verdict), never an address.
- TV (`UtubotFilmSubtitlesController`): the picker offers "Sync this subtitle" for an internet subtitle with an
  id. The TV starts the job once and polls every 2 s up to 240 s while the film keeps playing. It applies the
  answer at once when the job is `done`, the verdict is `shift` and the confidence is `high`; with confidence
  `medium` it asks first ("Move the subtitles?": the server's line, "Apply +2.4 s", "Keep as it is"); any
  other answer changes nothing. The remembered
  choice keeps the sync (the next retime is `scale` * time + sync + delay) and the shifted file is named by
  it, so the next play carries it. "Undo sync" drops the sync and keeps the delay.
- Clients: TV only — the browser extension has no film player and no film subtitle picker (row
  `film-subtitle-sync` in the plan's parity matrix).

## Taste profile (addendum, UTB-1093)

- The writer gets the user's stored taste brief only for a question about taste (the cue words; the planner returns no question class yet) and only when every `(provider, model)` in the writer's own routed chain (`llm.chain`, fallbacks included) is an engine the gateway's cached class list names `local`. A cloud, unknown, empty chain, or the user's own upstream gets no brief and the answer is written as without it.
- The engine classes come from the daily pass (`TasteService.refresh_classes`), never from a request; a failed read keeps the last good map and a provider never inherits another's classes.
- An answer written with a brief carries an internal `taste` flag (like `fallback`: a bare flag, never brief text, never sent to a client): the question cache never serves it, so a switched-off or cleared profile, or a writer moved to a cloud engine, always answers again.
- The brief is personal data: never logged, never in a step text; the context step says only "Using your viewing history" when a brief was added.
- Clients: server only — the phone, the TV app and the extension questions all pass through the writer. Not in this version: the pages to see or switch off the profile (UTB-1093-7 to 9).

## Taste profile (addendum, 2026-12-24, UTB-1093-7)

- `GET /v1/me/taste` returns `{enabled, profile, brief, computed_at, version, source_counts, exclude: {title: [...], channel: [...]}}` for the signed-in user only. `profile` is the structured document (genres, kinds, `series_in_progress`, `finished_recent`, `abandoned`, `liked`, `disliked`, `liked_shares`, `viewing`, `trends`, `source_counts`); `brief` is at most `[taste] brief_max_chars` characters.
- `PUT /v1/me/taste` takes `{"enabled"?: bool, "exclude"?: {"title"?: [ids], "channel"?: [keys]}, "clear"?: bool, "refresh"?: bool}`. Exclusions replace the list they name; `clear` deletes the stored profile (the next pass rebuilds it); `refresh`, an exclusion change or a switch change schedules a debounced recompute. Returns the view. 400 on a bad body: the whole body is checked before anything is written, so a bad field changes nothing.
- The profile is recomputed off the request path: daily (`FilmsLibrary.run`) and debounced after a progress write, a state change or a Stremio library refresh.
- The writer gets the brief only for a question about taste (cue words, then the preset flag; never a factual or scene class) and only when the writer alias is listed by the gateway as `local`. A cloud, unknown or unreachable alias gets no brief. A user who switches it off, or who excludes a title, gets no brief that uses it.
- Stremio import is one input (source `stremio`): a title the server has progress for is not counted from Stremio.
- The profile is personal data: it is shown to its owner only, never with a shared link, and never logged in full.
- Clients: the phone page (`/phone/#/t`) and the web admin page (`#/taste`) show and control this; the TV app and the browser extension do not yet (parity row `taste`, slice 10).
- Not in this version: YouTube watch or search history (none on the server), per-title genres (`taste_title_meta` is empty until a genre pass fills it), a planner question class. Channel exclusions are stored but change nothing until a YouTube watch history exists on the server.

### The add-on's clips of a refused request (addendum, 2026-12-26, UTB-2763)

- When Real-Debrid refuses the request, the stream add-on answers with one of its own short videos under its `/videos/` path instead of
  the file. The TV reads every address under that path as one of those clips, whatever its name, and names the reason: `blocked` (the
  account is blocked), `limit` (its usage limit is reached), `downloading`, `failed` or `other`. No wire change and no new secret.
- A clip is never played, never cached and never kept as a watch position: the film cache refuses it (the event `film.cache.refused`) and
  the position is not saved.
- A blocked account and a reached limit end the walk over the film's streams, because every further request is refused the same way, and
  the film page says plainly "Real-Debrid has blocked this account. Check your Real-Debrid account or email." or "Real-Debrid usage limit
  reached. Check your Real-Debrid account.". The other reasons pass over to the next stream as before.
- The player log carries the event `rd.refused` with the reason and never the address (it can carry the Real-Debrid key), so the
  diagnostics report shows it.
- The check of a stream's address, and of where the add-on's link redirects, leaves through the Real-Debrid proxy as every film request
  does and never direct (UTB-1228).
- Clients: TV only — the extension has no film player and the phone has no films, as for the rows `film-link` and `film-ratings` in
  `ai/BROWSER_EXTENSION_PLAN.md`.

### Analysis speed (addendum, 2026-12-25, UTB-2504)

One user setting, `analysis_speed` (`fast` | `balanced` default | `accurate`), in the user policy (`analysis.analysis_speed`
in `ai/settings/schema.json`, web only, `since` 3). `GET/PUT /v1/me/settings` section `analysis`; the wire refuses a value
that is not one of the three with `400`, and `speed.clean` (`src/utubot/speed.py`) is the fallback of an internal caller
to `balanced`. `balanced` is the behaviour without the setting.

What the speed does, from the owner's policy (`Auth.analysis_speed`), the rules in `src/utubot/speed.py`:

- Speech to text (`captions/engines.py`), on the speed the job runner bound for the claimed job (`JobQueue._bind_speed`):
  `fast` puts the quickest healthy engine of the chain first (`speed_factor`), cuts the audio into chunks 1.5x longer
  (`FAST_CHUNK_FACTOR`) and never re-listens (`asr_recheck` off); `accurate` cuts them 2x shorter with a 60 s floor
  (`ACCURATE_CHUNK_FACTOR`, `MIN_CHUNK_S`) and keeps the re-listen. The `chunking` event names the limit that was used.
  A job with no owner, and work outside the job runner, runs at `balanced`. A speed that cannot be read logs one warning
  and binds nothing: it never fails a job and is never retried for it.
- Picture analysis: the research vision call runs on the alias of the speed (`[research] vision_fast_model`,
  `vision_accurate_model`; empty falls back to `vision_model`), and the watch-along picture interval is 2x longer at `fast`
  and 2x shorter at `accurate` (`FAST_FRAME_FACTOR`, `ACCURATE_FRAME_FACTOR`), kept inside `glance_frame_min_s` and
  `glance_frame_max_s`, unless the session or the persona set one. The director's-cut grid analysis is not shaped by this
  setting: its speed/quality trade is the cut mode (`ai/CUT_MODES_PLAN.md`).
- Research: the per-question cue (`be quick`, `briefly`, ...) still picks the mode of the answer; the speed only changes the
  alias the picture step is sent to. A speed whose alias is not configured runs on `vision_model`, and an alias the model
  service refuses ends the step as any vision failure does ("The picture could not be described"): no second try on another alias.
- Clients: a server-side choice of the web Settings page; the TV app, the phone and the extension have no row of their own
  and take its effect through the analysis they trigger (row `analysis-speed` of the plan's parity matrix).

## LLM routes (addendum, 2026-12-26, UTB-1099 slice 1; client behaviour 2026-12-29, slice 2)

- `[llm.tasks.<name>]` names a route per model call site: `alias` (never empty), `fallback` (list, tried in order), `priority` ("interactive" or "background", default "background" — the two queue classes of `llm.INTERACTIVE`/`llm.BACKGROUND`, the names `captions.events.PRIORITY_NAMES` prints; not a third naming), `cloud_ok` (default false), `personal` (default false), `timeout_s` (null: the deadline of the route's priority; over 0 when set), `max_prompt_tokens` (null: no cap; 1 or more when set). `[llm].cloud_aliases` lists the aliases a cloud endpoint serves, written `provider:model` or as a bare model on the default provider.
- Privacy rule, enforced at config load (the server refuses to start, naming the route and alias), with `cloud_ok` the only way past it and two limbs: an alias or fallback that `is_cloud` (listed in `cloud_aliases`) is refused for a route that is `personal` or lacks `cloud_ok`; and an alias whose resolved provider is not on the owner's own network is refused for the same routes. "On your own network" is `security.is_local_host` of the provider's `base_url` host — loopback, `localhost`, a private or link-local address, a single-label name or a private suffix (`.local`, `.lan`, `.home`, `.internal`, `.ts.net`) — so a public hostname or address is off it whatever `cloud_aliases` says, and a bare route alias on a cloud `default_provider` with an empty `cloud_aliases` does not start. A `personal` route stays on a local provider even with `cloud_ok`. Nothing is dropped silently. A `:` prefix counts as a provider only when that provider is in `[llm.providers]` (as `LLMClient.resolve` does), so a tagged model like `llama3.1:8b` is a model name on the default provider, not a provider pair; a prefix that is not configured stays part of the model name and fails at the call, as it does for a fixed task's `model`. Picture routes (`frames` and `vision`, `PICTURE_ROUTES` in `llm_routes.py`) must be `personal`, and their alias and fallbacks must all resolve to the provider of `[llm.cuts_vision]` (or `default_provider` when that task is unset); a picture route on another provider is refused at load, naming the route and alias — pictures never go to another provider.
- The rule covers the alias the route names, not the call: an explicit `model=` argument, the admin's per-feature override and a viewer's own upstream (`current_user_provider`) all beat the route alias. At runtime `LLMClient.chain` filters again (`_private`): for a route that is `personal` or not `cloud_ok`, every target `is_cloud` is dropped from the chain (a per-request `model=` can name one even though the config was valid). When the filter leaves the chain empty, `complete` and `stream_complete` raise `LLMError("no alias this route may use: <route>")` before any send; the log line names the route, never the prompt.
- Priority (`route_priority`): a routed call runs at its route's queue class. An `interactive` route promotes the caller's priority to `INTERACTIVE`; a `background` route keeps the caller's priority unchanged — it never demotes (the cut engine passes `INTERACTIVE` when nobody paused it and the viewer is waiting, so a route may promote but not demote). The result drives the slot limiter and the call record. Unrouted calls (`task.route` null) take exactly the old path.
- Deadline (`_route_deadline`): the caller's `deadline_s` when given, else the route's `timeout_s` when set, else null (the priority default of `deadline_for` applies). Used by `complete`, `stream_complete`, `chat_json` and `chat_result` alike, so a JSON or chat call on a route gets the route's deadline too; the deadline uses the route's promoted priority (`route_priority`).
- Prompt cap (`_check_prompt`): a routed call with `max_prompt_tokens` is refused before any send when its prompt is larger — text characters (a string `content`, or the `text` of each `{"type": "text"}` part; image parts do not count) floor-divided by `PROMPT_CHARS_PER_TOKEN` (4, the same chars-per-token estimate as the cut engine's `[cuts].chars_per_token`, but fixed). The refusal is an `LLMError` naming the route, the estimate and the limit; no fallback or retry follows it (the same prompt on another alias is the same size), so it fails once, loudly, and the caller handles it as any model failure. `chat_json` does not retry a refused prompt: it re-raises after one attempt.
- `route_task(name, base)`: without `tasks[name]` the base task comes back unchanged (an install with no routes behaves exactly as before); with one, the task's `model` and `fallback` are replaced by the route's, `route` is set to the name and the base task's `provider` is cleared, so the alias runs on the default provider (or its own `provider:` prefix) — the pair the privacy rule checked is the pair that runs, and a route that is not `cloud_ok` may only name aliases of local providers. Everything else (`max_tokens`, `reasoning_effort`, `feature`, `temperature`) stays the caller's.
- Precedence is unchanged (`LLMClient.effective_model`): an explicit `model=` argument wins, then the admin's per-feature override, then the task's model, which is now the route alias. A route never overrides a viewer's own model choice or an admin override. A route alias on a summary call also outranks `[models] default_summary_model`, which `effective_model` reads only when the task names no model.
- `[cuts].choosable_models` is a second, unrelated owner-declared list of aliases the cuts engine may pick; nothing ties it to `[llm].cloud_aliases` or to a route, so the two may disagree until the admin page lands.
- Slice 2 wires the client (`complete`, `stream_complete`, `chat_json`); no call site uses a route yet, so no behaviour changes without the table. Per-alias slot pools, route recording and the call sites land in later slices.
- Measurement (slice 4, 2026-12-29): every routed call attempt leaves one row in `llm_route_calls` (`route`, `ts`, `alias`, `fallback_used`, `ok`, `priority`, `prompt_tokens`, `completion_tokens`, `ttft_ms`, `total_ms`, `queue_ms`) — numbers and the alias string only, never a prompt or an answer; an unrouted call writes no row. A failed alias attempt is one row with `ok=0` and that alias; the answering alias is recorded with `fallback_used` when it is not the first. `ttft_ms` is the first-token time on the stream path and null on the non-stream path; `queue_ms` is the slot wait. A refused prompt and an empty chain raise before the loop and record nothing (no send happened); a slot-wait timeout records `ok=0` with the wait in `total_ms`. Rows are kept `ROUTE_KEEP_DAYS` (7) by a sweep throttled to once a day; a failed insert is logged and never fails the model call. `RouteUsage.table` gives one row per configured route for the last 24 h (zeros for a route with no calls).
- Admin endpoint and page (slice 5, 2026-12-29): `GET /v1/admin/llm-routes` (`Depends(admin_user)`) answers `{"window_hours": 24, "routes": [...]}` — one row per configured route sorted by name, each with `alias`, `fallback`, `priority`, `cloud_ok`, `personal`, `timeout_s`, `max_prompt_tokens` and the `RouteUsage.table` row (calls, errors, fallbacks, p50_ms, p90_ms, ttft_p50_ms, prompt_tokens, completion_tokens, aliases), null times for a route with no calls. Never a key, base URL, prompt or answer. The web UI's "LLM routing" page (`#/admin/llm-routes`, `web/ui/js/pages/llmroutes.js`) shows the table from the Admin card; a failed request shows `failure(...)` with a retry, no configured routes shows "No [llm.tasks.<name>] route is configured." with a link to the docs, and null times show dashes. A wide table scrolls sideways.
- Call sites (slices 6–8, 2026-12-29/31): the interactive calls `intent`, `preset`, `question`, `screen_question`, `resolve`, `scene`, `plan`, `quick_write`; the background text jobs `triage` (title triage over the viewer's topic list, personal), `deep_check` (tier-2 inflation check over the public transcript, no topic list), `translate`, `proofread` (public caption text), `condense` (map notes over public captions), `summary` (prompt-set summary, not glance) and `insight` (transcript plus the viewer's topics, personal); the heavy local calls `cuts` (quick director's cut over the public transcript, map and reduce included), `watched_cut` (the picture-aware cut's editor call over the transcript and descriptions, personal), `frames` (watched-cut frame grids, personal picture route), `vision` (research frame descriptions, personal picture route), and `accurate_write` (accurate research answer, personal since signed-in page text can reach the writer). The background routes may name a cloud fallback only with `cloud_ok`; `triage`, `insight`, `watched_cut`, `frames`, `vision` and `accurate_write` stay local as `personal`, and the two picture routes must share the provider of `[llm.cuts_vision]` (or `default_provider` when it is unset). `cuts_task` and `cuts_model` stay unrouted so the cut cache key and local-alias checks keep reading `[llm.cuts].model`; `routed_cuts_task(cfg, task, route)` routes the call only when the request did not name its own alias (a viewer's choice wins, unrouted with no fallback), and `cuts` and `watched_cut` both use it (`cuts.py`, `watch/service.py`). The research vision call keeps an explicit `rc.vision_model` and the accurate writer keeps an explicit `rc.accurate_model` over the route alias. Without a `[llm.tasks.<name>]` table the call passes its fixed task unchanged; a refused prompt reaches the site's handler (triage and deep check leave the item pending for that round, proofread keeps the cue lines, translation keeps the source cue lines on a prompt-cap refusal), with one attempt and no retry on unchanged input. `watchalong` stays unrouted: it picks its alias per persona role and passes an explicit `model=`, so a route alias would never apply and a route queue class would override the engine's own busy and budget rules. `changelog.py` polish stays unrouted too.
- Clients: web admin only — the phone, the TV and the Firefox extension do not call the route (parity: not applicable to those clients); the call-site routes are backend only, the clients reach them through the server endpoints.

### Research as Markdown (addendum, 2026-12-29, UTB-683-1)

- Markdown export: `GET /v1/me/research/{id}.md` (one entry) and `GET /v1/me/research/sessions/{id}.md` (the whole session,
  tasks oldest first, follow-ups nested under their parent). Both `Depends(current_user)`, `Content-Type: text/markdown;
  charset=utf-8`, `Cache-Control: no-store`, registered before `/sessions` and `/{task_id}` so the path parameter cannot
  swallow them. An id that is not digits, or is not the caller's or does not exist, is `404` with one body (no leak of
  whether it exists); no token is `401` as every `/v1/me/` route. A session with no entries returns the header block and
  `**Entries:** 0`, not an error.
- The text: the session title (`Research` when none), the video line for a video session, the entry count and time; per
  entry the question as a heading, mode, time, the About line, the answer (text, headings, pictures as links, cards,
  timelines, quotes, tables, video links), the sources numbered as the answer's `[n]` citations, the failure line for a
  failed entry and `Status:` for a queued or working one. Markup in a question is escaped where it becomes a link label.
- A `spoiler` block is written as `**Spoiler:** <warning>` followed by its text as a block quote, never plain text under
  a heading; no raw HTML such as `<details>`. A block with an unknown `type`, or a known type missing its required field,
  is skipped, not an error.
- The export carries no token, no frame bytes (the frame is a link to `/v1/me/research/{id}/frame`, never inlined) and no
  screen state beyond the About line. Tests: `tests/test_research_markdown.py`.
- Web UI page (UTB-683-3): a "Research" page (`ai-backend/src/utubot/web/ui/js/pages/research.js`, route `#/research`,
  nav icon `info`, after Later). The list is `GET /v1/me/research/sessions` (newest first, `limit=20`, `before` paging,
  `q` matches the question text, at most 200 characters). A session opens at `#/research/{id}` and shows every entry in
  order: question, mode, time, the About line, the answer as the phone shows it (article for a document, blocks
  otherwise; spoilers stay hidden until tapped), the sources, the steps collapsed, and a link to the video (`youtubeHref`).
  Follow-ups are indented under the question they follow. "Copy as Markdown" and "Download .md" fetch the session `.md`
  route once and use the text; a failed fetch shows its error text in a toast and keeps the buttons usable, a refused
  clipboard falls back to the download and says so, an unknown session shows the failure box with the reason, an empty
  search names the question searched for, and a list that cannot load shows the failure with a Retry. Nothing is built
  from strings (no `innerHTML`). Tests: `tests/test_webui.py`, `tests/js/research.test.mjs`.
- Clients: web only for the page (plain authenticated GETs) and the web page is this slice (UTB-683-3). The phone page
  already shows research; a Markdown button there is not this slice. The TV has no research page; the extension row
  `phone-research` opens the phone page, nothing to add.

## MCP endpoint (addendum, UTB-654-2)

- `POST /mcp` (`ai-backend/src/utubot/mcp_server.py`) is a stateless JSON-RPC 2.0 endpoint for admin agents: the first, smallest surface of `ai/MCP_CONFIG_PLAN.md`, over the "Server settings" registry (`[research]` only). Not the MCP SDK's own ASGI app: the existing admin token check and audit token id are reused, and every POST answers with one JSON body. A client that speaks Streamable HTTP can talk to a server that answers every POST with one JSON body.
- Off until `[mcp] enabled = true` (default false; `[mcp]` also carries `protocol_version`, default `2025-06-18`, and `server_name`, default `utubot`). The admin check runs first, so an anonymous caller is `401` whatever the flag says (as every data route is); while the flag is off every method answers `404`.
- Admin only: no token `401`, non-admin `403` (the same check as `/v1/admin/server-settings`). `GET /mcp` and `DELETE /mcp` answer `405` (no server-initiated stream, no session). Invalid JSON body: `400` with JSON-RPC error `-32700`; a batch: `-32600`; unknown method: `-32601`. Methods: `initialize` (reports `protocolVersion`, `capabilities: {tools: {}}` and `serverInfo` from the config and the build version), `notifications/initialized` (no id: `202`, empty body), `ping` (`{}`), `tools/list`, `tools/call`.
- Tools: `server_settings_list` (no arguments; the same document as `GET /v1/admin/server-settings`) and `server_settings_set` (`changes`: an object of key to value or null; the same validation, one transaction and audit as `PUT /v1/admin/server-settings`; the audit `token_id` is the caller's, taken as that route takes it). A tool result is `{content: [{type: "text", text: <JSON string>}], isError}`; a refused change is `isError: true` with the `ServerSettingsError` text, never a JSON-RPC error. Secrets are never returned (the document omits them).
- Tests: `tests/test_mcp_server.py`. Clients: backend only — no client uses the endpoint yet (parity: not applicable). The per-user and device tools, dry run, undo, pairing and the in-app assistant are later slices of `ai/MCP_CONFIG_PLAN.md`.

## Cast list of a title (addendum, 2026-12-29, UTB-731-1)

- The credited cast of a film or an episode — each person's name, the character, whether they are main cast or a guest,
  and a profile photo with its credit line — is read from TMDB (`ai-backend/src/utubot/castlist.py`) for the research
  "who is that actor" question. This slice is the source only: no route, no answer block and no client shows it yet
  (the side-by-side card is UTB-731-3), so there is no wire change.
- `[cast]` configures it: `tmdb_key_env` (the environment variable that *names* the TMDB API key, `UTUBOT_TMDB_KEY` by
  default — the key is never in the config file, never logged and never in an error message), `timeout_s` (10),
  `people_max` (30 credited people kept per title, main cast first and guests after) and `response_max_bytes` (1 MiB,
  the cap one answer is read under).
- Without that variable TMDB is off: the lookup makes no request to it. An episode then falls back to Wikidata main cast
  with Wikimedia Commons photos (`scope="series"`, source `"wikidata"`, no character and no guests) and every answer
  is cached per title for `cache_days` (30); a title that does not parse, a failure, an answer that is not JSON and an
  empty cast answer nothing, as before.
- Every request goes through the guarded client (one host, no redirects, a timeout and the byte cap), and only the
  title's name and the key leave the server. No face is compared here: a model never names a person from a face,
  and the photo is shown beside the frame for the owner to recognise.
- Clients: backend only — no wire change and no client shows a cast list yet (parity: not applicable until UTB-731-3).

### Briefings: the document and its storage (addendum, UTB-1117, G1)

- A briefing is a JSON document for the TV's magazine presentation: `{id, title, subject, language, mode, created_at, private, assets[], sources[], pages[]}`. `mode` is `quick` (5 pages), `accurate` (10) or `deep` (20); the page count must match. `created_at` is set by the server when the briefing is stored. `private` is true when the briefing used pages read with the viewer's sign-in (never auto-opened on a TV). `assets` lists the asset ids the slots may name; `sources` are `{title, url, site?}` (http or https only, and a URL never contains HTML or markup).
- Page types (closed list): `cover`, `text`, `quote`, `image`, `gallery`, `numbers`, `timeline`, `video`, `related`, `sources`. Each page has `type`, `animation` (one of `ken-burns`, `parallax`, `count-up`, `timeline-reveal`, `fade`, `none`) and an optional `voice_text` (at most 600 characters, never the on-screen text).
- Text budgets in characters: `cover.title` 80, `cover.subtitle` 160, `text.title` 120, `text.body` 700, `quote.quote` 300, `quote.attribution` 120, `image.caption` 200, `gallery.title` 120, `numbers.title` 120, `numbers.items` 6 at most (`value` 20, `label` 120), `timeline.title` 120, `timeline.items` 2 to 8 (`when` 30, `text` 160), `video.title` 120, `video.caption` 200, `related.title` 120, `related.items` 1 to 6, `sources.title` 120. Titles, text and source URLs never contain HTML or markup (a `<tag` or `</tag` match answers "must not contain HTML or markup").
- Media slot: `{query, asset_id?, origin, credit, license?, alt}`; `origin` is `web`, `commons`, `poster`, `generated` or `youtube`. A slot's `asset_id` must be one of the briefing's `assets`. An `image` page has one slot, a `gallery` two to six, a `cover` at most one, a `video` one slot with origin `youtube`. A `generated` slot's `credit` starts with "Generated".
- `video` page: `youtube_id` (11 characters) and `start_s` (whole seconds). A `related` item is `{kind: video|film, title, youtube_id?, note?}`; a `video` item needs `youtube_id`. A `sources` page needs at least one `sources` entry.
- Validation: the first error is named by its path with the page type tag dropped, for example `pages.1.slots.0.alt`. Unknown fields are refused. `utubot briefing-check <file>` prints each problem with its path and exits 0 (valid), 1 (invalid) or 2 (not JSON).
- JSON schema: `ai/briefing.schema.json`, generated from `utubot.briefing.Briefing` (pydantic); a test fails when it drifts from the code. `briefing.problems(doc)` lists every problem. The fixture `ai-backend/fixtures/briefing/demo.json` (with its placeholder images under `fixtures/briefing/assets/`) has every page type and validates; a quick fixture `ai-backend/tests/fixtures/briefing/quick.json` validates too.
- Storage: table `briefings(user, id, json, created_at)`, kept for `[briefing] keep_days` (default 30) from the time it was stored; older rows are pruned on each write and read. Another user's briefing is a 404.
- Endpoints (bearer/cookie auth, the viewer's own briefings only; a briefing view token `?token=` also authenticates the document and asset routes for its own briefing):
  - `GET /v1/me/briefings` -> `{"briefings": [{id, title, subject, mode, language, created_at, private, page_count}]}`, newest first, at most 50.
  - `GET /v1/me/briefings/{id}` -> the document; 404 `{"error":"no such briefing"}` for an unknown id or another user's; an invalid or expired view token is 401.
  - `GET /v1/me/briefings/{id}/assets/{asset_id}` -> one stored picture (`slot.asset_id`): when `[briefing] assets_dir` is set and the file `<asset_id>.jpg|.jpeg|.png|.webp` exists, that file with `Cache-Control: no-store`; else the cached JPEG bytes from the asset store (`briefing_assets.data`), `image/jpeg` with `Cache-Control: private, max-age=3600`. An invalid asset id is 400, a missing briefing/asset or no file/cached bytes is 404, an invalid/expired token is 401.
- Clients: the TV app shows a briefing in `UtubotBriefingActivity` (the WebView template opened by the `show_briefing` command through `UtubotDeviceCommandsRunner` / `UtubotBriefingOpen`, and the debug harness for the fixture); the browser extension shows no briefing yet (the parity row `briefing` in `ai/BROWSER_EXTENSION_PLAN.md`).
- Config: `[briefing] keep_days` (default 30), `view_ttl_s` (default 60), `assets_dir` (default `""`, empty serves no asset files, only the cached JPEG bytes from the asset store).

### Briefings: the TV view (addendum, 2026-12-09, G5a/G5c)

- `POST /v1/device/briefings/{briefing_id}/view` (paired TV only; the device id comes from the device token) -> `{"token":"utbv_...","expires_in_s":<ttl>,"url":"/b/{briefing_id}?token=<token>"}`. A config token or browser session is 403 "the briefing view is for a paired TV", an unknown or another user's briefing is 404 and no token is minted. The token is bound to the user, the device and the briefing, kept only as its SHA-256, expires `[briefing] view_ttl_s` after minting and is not single-use (the page fetches the document and its pictures with it).
- `GET /b/{briefing_id}?token=` is the viewer URL the TV's WebView opens; it resolves the view token for that briefing (401 invalid/expired), checks the briefing exists (404), and serves the static template HTML (`Cache-Control: no-cache`) unchanged. The template reads the id from the `/b/<id>` path and the token from the query, then fetches `GET /v1/me/briefings/{id}?token=` and `GET /v1/me/briefings/{id}/assets/{asset_id}?token=` on the same origin. Without a token the document and asset routes still use the bearer/cookie session.
- The TV side: `UtubotBriefingActivity` opens the template in a full-screen WebView (a briefing id asks the view token first and loads `/b/{id}?token=`, no id opens `/briefing/?demo=1` for the debug harness); a second `show_briefing` (`onNewIntent`) replaces the old WebView/token and loads the new id; only the backend's own origin loads, a renderer that dies closes the screen, and Back returns to the screen that opened it. `UtubotBriefingOpen` opens the screen from the current screen when one is up (same task), else from the application context with a new task; `UtubotDeviceCommandsRunner` calls it for `show_briefing`.
- Tests: `ai-backend/tests/test_briefing_view.py` (mint, page, token-authenticated document/assets, binding and expiry, paired-TV and ownership refusals, missing token), `tests/js/briefing.test.mjs` (the `/b/<id>` path with its token loads the document and pictures), `common/.../UtubotBriefingPageTest`.

### Briefing document (G1)

- `ai-backend/src/utubot/briefing.py` validates the briefing JSON with pydantic v2 models (`extra="forbid"`): document `id` is `[A-Za-z0-9_-]{6,64}`, `title` at most 120 characters, `subject` at most 200, `language` matches `[a-z]{2,3}(-[A-Za-z0-9]{2,8})*`, `created_at` is non-negative, `assets` has at most 60 unique ids matching `[A-Za-z0-9_-]{1,64}`, `sources` at most 40, and `pages` 1 to 20 matching `mode`.
- Source entries have `title` at most 160 characters and `site` at most 80; slot fields have `query`, `credit` and `alt` at most 200 characters and `license` at most 80; a `related` item has `title` at most 120 and `note` at most 160; `youtube_id` matches `[A-Za-z0-9_-]{11}`.
- Text is stripped; every text field and source URL refuses HTML or markup (a `<tag` or `</tag` match answers "must not contain HTML or markup"). Validation paths drop the page type tag, so a bad slot field on page 1 is `pages.1.slots.0.<field>`, and cross-check paths are `pages.<i>.slots.<j>...` (mode page count, unique assets, slot asset id in assets, video slot origin youtube, generated slot credit starts "Generated", related video item youtube_id, sources page needs sources). `problems(raw)` lists every problem; `check(raw)` returns plain JSON or raises `BriefingInvalid`.

### Briefings: the writer (addendum, UTB-1159, G3)

- `POST /v1/me/briefings` (bearer auth) with `{subject, language?, mode?}` -> `201 {id, mode, page_count}`. `subject` is 1 to 200 characters; `language` is a language code (default `[research] answer_default_lang`); `mode` is `quick`, `accurate` or `deep` (default `[briefing] default_mode`, `accurate`). A bad body is `400` with the reason; a briefing the writer cannot make is `502` with a plain reason (for example "no pages could be read for this subject"). The stored document is read with `GET /v1/me/briefings/{id}`.
- The writer (`briefing_writer.py`): (1) the `summary` task plans up to `[briefing] search_queries` web queries (default 4) from the subject; (2) the research mode's search and page reader fetch the pages (`[researchmode]` lists, caches and pacing apply; at most `[briefing] max_pages`, default 12, and `source_chars` characters of each); (3) one call on `[llm.briefing]` (model alias `heavy`, feature `briefing`, deadline `[briefing] write_deadline_s`, default 300 s) writes the document from the numbered sources; (4) the document is checked with the G1 validator, and one repair call names the problems; a document still invalid is refused and not stored.
- Only open-web pages are read, so a briefing is never `private`: a reply that marks itself private is stored as not private. Pages read with the viewer's sign-in never reach the writer. The G4a picture resolver fills the writer's media slots: a resolved slot gets its `asset_id`, `origin`, `credit` and `license`, and the id is listed in `assets`; an unresolved slot stays without `asset_id` for the typographic fallback.
- The server makes the `id` (16 hex characters) and sets `created_at`; a model's own `id` is ignored.
- Refused without research mode: `[researchmode] enabled` must be true and a search URL configured, else `502` "briefings need web research: [researchmode] enabled and a search url", before any model call.
- `GET /v1/me/briefings` lists each briefing with `page_count` (the number of pages), not a `pages` array.

### Briefing pictures (addendum, UTB-1161, G4a and G4b)

- Scope: the picture store, the Wikipedia/Commons resolver of a briefing's media slots and the writer's slot fill (`ai-backend/src/utubot/briefing_assets.py`, `briefing_resolve.py`, `briefing_writer.py`). The slot schema, the page types and the document are in "Briefings" (UTB-1117); the slot's `origin: commons` and its `credit` and `license` come from here.
- No hot-linking: a picture is fetched once through the guarded client (SSRF and redirect checks as for research pictures), sniffed, decoded and re-encoded as a JPEG at quality 85 (EXIF, XMP and every other metadata dropped), resized so its longest side is at most `[briefing] asset_max_side` (1920; never upscaled). The TV never contacts the source.
- Refused, not stored: not a JPEG, PNG, GIF or WebP by content; a declared or streamed body over `asset_fetch_max_bytes` (10 MiB, 10 485 760 bytes); more than `asset_max_pixels` (40 000 000) pixels; a shorter side under `asset_min_side` (480); a 404 or any error. Without Pillow (the `watched` extra) nothing is stored.
- Dedupe: the row id is the sha256 of the kept JPEG. Two sources with the same bytes share one row; each source url has one link row (`briefing_resolved`), so a repeated request for the same source is answered from the store with no network call. Each slot query and language has one link row (`briefing_queries(query, language, asset_id, created_at)`), so a repeated slot query in the same language is answered from the store without a Wikipedia/Commons search.
- Keep: rows and links older than `asset_keep_days` (30) are pruned on each read or write (`get`, `data`, `stored_for`, `stored_for_query`, `remember_query`, `fetch` and `prune`). A pruned picture is fetched again on the next request.
- Stored fields: `id`, `mime` (`image/jpeg`), `width`, `height`, `bytes`, `origin`, `credit`, `license`, `page_url`; the bytes are in the row (`briefing_assets.data`). Tables are additive (`CREATE TABLE IF NOT EXISTS`).
- Asset route: `GET /v1/me/briefings/{briefing_id}/assets/{asset_id}` (bearer/cookie auth or the briefing's view token) serves the cached JPEG bytes of an asset listed in that user's briefing, `image/jpeg` with `Cache-Control: private, max-age=3600`, when no `[briefing] assets_dir` file answers; a configured `assets_dir` file takes precedence with `Cache-Control: no-store`. An invalid id is `400`, an unknown briefing, another user's briefing or an asset not listed is `404`. The TV never contacts the source.
- Wikipedia resolver: one article search on `https://{language}.wikipedia.org/w/api.php` per slot query (`generator=search`, namespace Article, `prop=pageimages`, `piprop=original|name`, `formatversion=2`, at most `asset_search_limit` (8) articles), then the Commons `imageinfo` (`titles=File:...`, `iiprop=url|size|mime|extmetadata`) of each article's lead picture for its licence, author and size; an article with no lead picture or no usable Commons licence is dropped.
- Commons resolver: one request to `https://commons.wikimedia.org/w/api.php` per slot query (`generator=search`, namespace File, `prop=imageinfo`, `iiprop=url|size|mime|extmetadata`, `formatversion=2`, at most `asset_search_limit` (8) files), with the descriptive Wikimedia user agent. A candidate is kept only when its MIME type is a picture type, its shorter side reaches `asset_min_side`, its URL is https and its licence (`LicenseShortName`) is named. The author is `Artist`, else `Credit`, else "Wikimedia Commons"; HTML entities are unescaped first and tags stripped until no markup remains, in both. Candidates keep the API's rank order, with repeats removed.
- Slot resolution: a slot's query is sent as its text only (whitespace folded); the resolver first answers a cached slot query and language from the store with no network call, else tries the Wikipedia lead picture first, then Commons file search, chooses the first candidate the store can fetch and stores it with its slot query link. The writer resolves every slot query after the model reply (Wikipedia/Commons, cached by slot query and source url), sets `asset_id`, `origin: commons`, `credit` and `license` and lists the id in `assets`; a slot with no picture keeps no `asset_id` and its `origin: commons`, `credit: Wikimedia Commons` for the typographic fallback.
- Not in this checkpoint: the web-image resolver (G4c), TMDB or Cinemeta posters (G4c), clip finding (G4d), and AI illustrations (G4e, blocked until modelgate has an image alias). A person slot is not yet routed away from G4e; that rule comes with G4e.
- Config: `[briefing]` in `config.example.toml` (`asset_fetch_timeout_s`, `asset_fetch_max_bytes`, `asset_max_redirects`, `asset_max_side`, `asset_max_pixels`, `asset_keep_days`, `asset_min_side`, `asset_search_limit`).

## Profiles (design, not yet shipped; addendum, UTB-1107 B0)

Design in `docs/PROFILES_PLAN.md`; nothing here is live. A profile is a sub-key inside the paired user (shared TV settings, stream keys,
cuts, budgets and consent stay on the user). Profile-scoped tables are keyed by `data_key`: the bare user name for the default profile
(no row moves), `<user>#<profile id>` for the others; profile-scoped tables include progress, states, continue-seen cursors
(`film_continue_seen`), inbox, research, screen asks, voice history, briefings and taste. The TV's YouTube account is a link key computed server-side: `HMAC(server key, lower(email))` when the
account has an email, else the fallback `HMAC(server key, int id + name)` when there is no email; a signed-out account with neither has
no link key. It never selects a server user. B1's migration adds exactly the three additive tables `profiles`, `profile_links` and
`profile_devices` (declared in `db.SCHEMA`, created by `executescript(SCHEMA)` before `_migrate`) and moves no rows; B1 writes none of
them and adds no other table or column. The nullable additive column
`cut_requests.profile_key` carrying the requesting profile into the U cut job (`cut_choices` is written under the profile key,
`cut_last_presets` stays on the bare user) is added later with the profile switch in B2a/B3a, not in B1; when it exists, `cuts.create`
stores the requesting profile key in `profile_key` for a viewer request (the bare user name for the default profile, `<user>#<profile id>`
otherwise), and background/server-created jobs store NULL; NULL also covers viewer requests written before the column existed, and such
a row routes to the bare user key (default profile) in the ready-cut inbox, so no backfill is needed. Take-over idempotency is kept in
`profiles.copied_from` (the sorted comma-joined source keys of all anonymous profiles of the user) and `profiles.copied_at`. A device
with no `profile_devices` row uses the default profile (bare user name). A phone is set to one profile; a device's profile never comes
from a parameter. The `X-Utubot-Profile` request header carries a profile id (not a name) and takes precedence over the device's stored
profile for that request only; an unknown id or a profile of another user is 404. The `GET /v1/me` response gains a `profile` field
(the profile name) in B1. Global all-key scans (including `film_continue_seen.behind`'s `device_tokens` join behind `/v1/admin/services`)
treat the stored `user` column as a data key and map it through `base_user(data_key)` for
U/auth lookups (voice retention, device lists, user config). A take-over copies every P row of the anonymous profiles except the
Stremio-bound data, `film_continue_seen` (the device fetch cursor; the new profile starts with none) and the U column
`film_prefs.progress_conflict`; it merges `film_prefs.subtitle_json` deterministically — the last
non-empty `default`, the union of `titles`, the lexicographically last source winning per title id — because that column has no timestamp
to break a tie between two anonymous sources.

## Apps and devices (addendum, 2026-12-06, UTB-987)

What the admin-side pages show today (kept; pinned by `ai-backend/tests/js/admin-pages.test.mjs`, one test per page):

- Admin (`#/admin`, admin only): Users (each row: admin, prime, password, token, TVs, today's cost and calls, upstream; set password,
  pairing code, admin, prime, own upstream, remove devices), "Add a user", "Add a TV for someone else" (source film keys, new account
  name, TV name, route, optional old pairing revoke, create button), "Media archive" link, "Feature models" link, "LLM routing" link,
  "Error ledger" link.
- TV devices (`#/tvs`, any user): "Link a TV" (code or QR link), "Linked TVs" (name, linked and last used, Revoke, Settings of this TV),
  voice control when on, "TV settings" (or a link to Settings), "Cut mode".
- App updates (`#/updates`, any user): "On this server" (published version, time, builds, changelog), "Latest GitHub release" with Check
  now, "Last sync", "App versions" (release list), "Backend deploys" (running version and list), "TV update address".
- Changelog (`#/changelog`, any user): Server tab (running deploy and its list); TV app tab ("Your TVs" with each TV's version and
  behind-count, "TV app releases").

Added later (UTB-987, admin only): the "Apps and devices" card on `#/updates` is fetched from `GET /v1/admin/apps`; an ordinary user
sees no card (the request is refused and the card is omitted). It shows the latest published phone, TV and extension versions with time
and notes, and every paired device with its kind, installed version, last seen and badge (see below).

### Phone feed notes and phone changelog (UTB-987)

- The feed `GET /app/phone.json` may carry two more optional fields: `notes` (plain text, at most 2000 characters) and `notes_title`
  (plain text, at most 120 characters, the release title). A field that is not a string or is over its limit is left out of the
  answer; the feed still serves (the other fields keep their validation, which is unchanged).
- The host script that writes the feed reads the notes from `<apk name>.notes.txt` next to the APK (first line = `notes_title`);
  see `ai-backend/deploy/README.md`, "Phone release notes". The script is outside this repository.
- `GET /app/phone-changelog.json` (public, no auth, `Cache-Control: no-cache`) -> `{"entries":[{"versionName","versionCode","date","notes_title","notes"}]}`,
  newest first, at most 20. `date` is UTC ISO 8601 (`2026-12-06T10:00:00Z`) of the feed file's write time. Each feed read, and every server start,
  records the feed's release in table `phone_changelog` (keyed by versionCode; an edited note updates its row; no secrets stored).
  A feed with only the legacy `changelog` list stores those lines as its notes. A missing or refused feed leaves the list as it is:
  empty before any valid feed was recorded, and previously recorded releases stay after the feed is removed or becomes invalid.

### Admin Apps and devices (`GET /v1/admin/apps`, admin only)

- `GET /v1/admin/apps` -> `{"channels":{"phone":{...},"tv":{...},"extension":{...}},"devices":[{...}]}`; `403` for an ordinary user.
  Each channel has `published`, `version_name`, `version_code` (`null` for the extension), `published_at`, `notes_title` and `notes`
  (the phone/TV release notes; the extension manifest carries none). The extension channel is the newest `version` in `ext/updates.json`;
  `published_at` is the feed/latest/manifest file time (the phone's is the UTC ISO 8601 date of its recorded release).
- Each device row has `id`, `name`, `user`, `kind` (`phone` from a phone-flavored report or a paired device whose name says phone
  when it has no report, `TV` from a report or settings sync, `extension` from `device_tokens.ext_version`, `device` when nothing was
  reported), `installed`, `last_seen`, `channel_version`
  and `status` (`up to date`, `update available`, `unknown` when a channel is published but no version was reported, `""` when the
  channel has no published version, so no badge is shown).
- `installed` is the newest version among the device's settings-sync version, its newest report that carries `app_version` (a later
  report without one never clears it) and its extension version (`ext_version`/`ext_seen_at`). `last_seen` is the newest of the
  report time, settings sync time, extension report time and the device token's `last_used`. Devices with `update available` come
  first, then `unknown`, then `up to date`, then no badge, by name inside each group. The Apps and devices card shows the plain
  sentence "The phone has not reported its installed version yet." when no phone row is present, even while TV or extension rows are
  listed; a phone row with no reported version says it has not told its version (badge `version unknown` when the phone channel is published).

## Challenge route (addendum, UTB-4205)

- `POST /challenge` (authenticated, `202`) takes a JSON object with strings `video_id` (11-character YouTube id),
  `title`, `channel`, `transcript` and optional string `statement`; a missing or wrong-typed field, a bad body or an
  invalid video id is `400`. It creates a task and returns `{"task_id": "..."}` immediately.
- Input safety (UTB-4236): a transcript over `[research] challenge_transcript_max_chars` (default 50000), a statement
  over `challenge_statement_max_chars` (default 2000) or an empty title is `422` with a `detail` message and starts no
  task. One user may challenge the same `video_id` once per `challenge_cooldown_s` (default 60 s); a second request
  inside the window is `429`. The rendered article has raw HTML tags stripped before it is stored or returned.
- The background task runs `extract_claims` -> `search_evidence` -> `rule_verdict` per claim -> `render_article` in
  that order. Tasks live only in memory (a dict keyed by task id, no database table or migration) and belong to the
  requesting user.
- `GET /challenge/{task_id}` (authenticated) -> `{"task_id", "status"}` where status is `pending`, `running`, `done`
  or `error`. When `done` it adds `article` (the markdown verdict article) and `verdicts` (one object per claim with
  `claim_id`, `verdict`, `confidence`, `summary`, `claim_text`, `neutral_snippets` and `opposite_snippets`). When a
  stage raises, status is `error` with a safe `message` field. An unknown task or another user's task is `404`.
