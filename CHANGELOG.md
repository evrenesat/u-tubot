# Changelog

Versions are `<major>.<minor>.<patch>`: `major.minor` is `utubot.version`, the patch counts the releases of that series
(`docs/development.md`). Every app change merged to `main` is released automatically. Release APKs are signed with the u·tubot
release key; the certificate SHA-256 is in each release's notes on GitHub. User-facing notes of the next release go under
`## Unreleased`; a release publishes the lines its predecessor did not carry.

## Unreleased

- A remote key opens the menu of the focused card, the way a long press of OK does, on remotes that send no long press. Settings,
  u·tubot → Remote: LIST, Menu, TV menu and Info always open it, yellow and green can be switched off, and "Test remote keys" shows
  every key your remote sends and lets you make any other key open the menu.
- New: in the player the green key switches a temporary x10 jump on and off: with it on, a forward or rewind jump moves ten times as
  far, and it switches itself off after ten minutes without a jump, on a new video and when the player closes.
- New: the player controls also carry a "Fast seek x10" button for the same switch, lit while the fast seek is on. A TV that already
  runs u·tubot shows it after one tick in Settings, Player, General, Button options; the green key works without that tick.
- Fixed: a film or an episode no longer stops for a second a few seconds after it starts when its subtitle is already on the TV — the
  player carries that subtitle in the stream it opens, so the stream is opened once and nothing is fetched or opened again while it plays.
  The first play of a title whose subtitle is not on the TV still fetches it while the title plays.
- The phone app's Settings screen has a search field: type a word of a setting's title or of the help text under it and the
  matching settings show (clearing it brings the screen back). The web Settings search matches the help text too, and the
  film and stream cache settings are findable from the TV settings search ("cache", "USB stick", "stream").
- Fixed: a series you watched on another TV or in Stremio now shows in Continue watching on this TV, on the episode you left, and the row opens it.
- Fixed: Continue watching shows a title you just watched or removed on this TV as you left it, and a TV that has not reached your server for six hours keeps its own list instead of an old one.
- Phone builds reach the phones: every release now carries a signed phone build and installs it on the phones that are on, so a
  phone fix no longer waits for a hand-built APK. The devices page shows the build each device runs next to the newest phone
  build, so a phone that is behind is plain to see.
- Films show their scores: the IMDb rating and the Rotten Tomatoes one (the critics' score, and the audience score when the service has it)
  on the poster cards of the Films rows and of the films search, and on the details screen (the IMDb score on the facts line, the Rotten
  Tomatoes ones as chips). The server asks a ratings service by IMDb id and keeps the answer, so a title is asked once and a month; the
  service's key is the environment variable `[films.ratings] api_key_env` names, and until it is set no score is shown.
- Real-Debrid token and stream add-on address can be entered once on the web Settings page ("Accounts and services"); your TVs get them and the films developer entry uses them, no typing. A TV that already has a token asks once whether to keep it on your server.
- Settings from the web reach the TV within seconds while the app is open (it keeps one request open at the server). The web Settings page now also sets the update check interval, development mode, browse refresh, text scroll speed and the keys that jump between cut parts for each TV, and "Check for u·tubot updates" (Settings, Updates) follows the server too. A TV keeps the values it already had.
- Caption storage in Settings, u·tubot: the HQ captions kept on the TV now show their size, videos and tracks, with a warning past
  200 MiB. "Delete old captions" removes tracks older than 30 days, 90 days or 1 year, or all of them, after a confirmation and reports
  how many went. The store still never deletes or replaces a track by itself.
- New: a "Skim the film" cut keeps the story beat by beat — the scene's best moments, in order, no cut mid-shot or mid-sentence — to
  about half a film's length. It runs from the timed transcript, or from a picture pass when you pick "Watched" for it, and falls back
  to speech recognition when the film has poor or no captions.
- Fixed: the Updates list and release notes are short plain lines instead of long commit text.
- AI verdicts and summaries that are ready survive a restart of the app: the TV keeps them on its own storage for 3 days, scoped by the
  backend address, the user's token and the backend's version, so the rows and the summary panel do not ask the backend again. Only ready
  answers are kept; failures, pending answers and transcript states are asked again. A prompt import, refresh or a default change clears
  the kept summaries, and a summary that was still loading then is not kept.
- Retry really tries again: besides asking the backend again, it now makes the backend forget its short-lived memory of a failed fetch or
  answer of that video (a busy model is never remembered; other failures for 2 minutes). The backend can also list what it keeps per
  video and clear chosen artifacts, and the media archive can free its least recently used files at its quota when the owner turns that on.
- Media archive: nothing downloaded from YouTube is thrown away and nothing is fetched twice. Every audio and video file a pipeline keeps is
  stored once, content-addressed by its sha256, on a disk the server points at with a size limit (`[archive] path` and `[archive] quota_bytes`);
  the next time the same video and format is needed the stored file is reused instead of downloading it again. When the limit is reached the job
  stops with a clear message and nothing is deleted on its own — the admin lists the archive and frees a video's files from the web Settings (Server,
  admin), or turns on least-recently-used eviction at the limit.
- Update notifications in the main menu: when the backend's `/app/update.json` offers a higher `versionCode` than the installed app and
  "Notify about updates" is on, the app shows the update dialog shortly after it starts and again on its schedule, without opening
  Settings, Updates. Choosing "Not now" (or Back) dismisses that build until a newer one arrives, even when the name is reused;
  "Check for updates" still shows it.
- Server: `utubot app sync-github` asks GitHub for the release list conditionally (ETag/304) and remembers `X-RateLimit-Reset`, so
  the timer no longer spends the anonymous quota on unchanged runs or prints the same rate-limit warning every time; a token via
  `[app] github_token_env` remains the preferred setup.
- Switching between browse sections is instant: each section first shows the cards it had the last time, from memory or from a
  cache kept on the TV across restarts, and only then refreshes in the background, at most every 5, 10, 20, 30 or 60 minutes
  (Settings, u·tubot, Browse refresh; 10 by default). The refreshed rows update in place and keep the card that had the focus;
  "Refresh section" still reloads at once. Switching the account or the language/country clears the cache.
- Server: every transcript and HQ-captions job now has a detail report (web UI: Captions, tap a job; API: `GET /v1/jobs/ID`). It
  shows what was asked for, by which TV or client and why (explicitly or by the automatic-transcription policy), a timeline of every
  stage with its time (audio format and track, chunks, which speech engine took which chunk and why it fell back, speaker labels,
  cues, what was stored), the error of a failed job, a preview of the result with downloads (`.vtt`, transcript text) and which client
  fetched it and when, so a "ready" job that the TV never downloaded is visible. Jobs from before this release show one note instead of
  a log. See `docs/server.md`, Job details.
- Fixed: HQ captions that were ready never showed on the TV (#31). The track was added and selected, and about a second later the
  player applied the subtitle choice saved in its settings (usually "no subtitles") once the video's details arrived, which switched the
  captions off again. The captions the app picked for a video now stay selected, until you pick something else in the subtitle menu. The
  track is picked by its id, so a YouTube track in the same language neither hides it nor replaces it; the CC button follows it.
- HQ captions that finish while the video plays are added to it, selected (you asked for them) and announced with "u·tubot captions
  ready"; the video goes on from where it was after a short rebuffer. The app follows a queued or running job of the video every 10
  seconds for as long as it plays. At the start of a video the setting "Select HQ captions automatically" (on by default) decides
  whether the captions are turned on; they are always in the subtitle menu as "u·tubot: <label>".
- HQ captions are kept on the TV: the first time they are ready the file is downloaded into the app's storage, and from then on the
  subtitle menu offers them for that video after a restart or an update of the app, with another backend, or with the backend off the
  air. Nothing is deleted or replaced on its own; Settings, u·tubot, Caption storage is where to remove them; the backend is not asked
  for a video whose captions are stored.
- Fixed: signing in to the web UI from a phone failed with "invalid username or password" when the keyboard capitalised the user name. User names now match regardless of case and surrounding spaces, failed attempts count under one name whatever the case, new users cannot differ from an existing one only by case, and the input fields turn off auto-capitalisation and auto-correction.
- App releases are numbered and published automatically (0.3.x onwards).
- Fixed: the Modern skin could show an empty screen (no grid, the sidebar and the top bar only) after the app started or a section
  loaded. The checks of the rows ran on a background thread, so the rows were put on the screen from there, which collided with the
  layout of the grid and left it empty or invisible. The rows now come out on the main thread, as the other checks do.
- Summary panel, rebuilt as a preview. It no longer takes the focus, dims anything or covers the top bar: it is a small card in the
  right strip below the top bar, and it hides when the focus leaves the cards (sidebar, another section, an empty or loading
  list), a card goes away or the player opens. Its header names the prompt and says "Long-press OK or press Info for summary
  options".
- The panel waits for the card to keep the focus (Settings, u·tubot, Summary delay: 1, 1.8, 3 or 5 seconds, 1.8 by default) and starts
  again whenever the focus moves or a key is pressed, so nothing is asked for while you scroll. It shows the title and "Waiting…",
  then a small working indicator; a result for a card you already left is dropped. The first Back hides the panel and keeps the
  focus on the card; the next Back is the app's (the sidebar). The panel mode stays on.
- The panel asks for the short glance summary (`prompt=panel`; a server that doesn't know it gets the first prompt of its list) and shows
  about three lines; a first line that starts with "→ " is the answer to the title's question and is shown in bold.
- Summary view: Info on a card (or "u·tubot summary" in the video menu) opens a focused view with the prompts on the left and the
  summary on the right. Up and Down move through the prompts (the summary follows after a short rest), OK keeps a prompt for the
  session, Right enters the text, Up and Down scroll it by pages, Left goes back, Back closes the view and the focus returns to
  the same card. The title, the source, the indicator and Retry are on top. The AI answer dialog scrolls and has the indicator and Retry too.
- A small animated indicator and a badge at the top right of every screen but the player show while u·tubot is working.
- Videos without captions: the panel says "No captions — press Info to transcribe"; the Summary view offers "Transcribe in
  background (~N min)", which starts the job on the server and shows "Transcribing… N%" until the summary is ready. When YouTube slows
  the server down the message is shown and the request is repeated after the time the server gives, while the card or view is still
  shown. These states are never kept in the app.
- The panel, the Summary view and the AI answer show the server's own message for a video without usable captions, for example "Captions
  are temporarily unavailable from YouTube; transcribe the audio instead (~90 s)?" when YouTube limits the caption API; the app's own
  wording is only used when the server says nothing. A transcription the server starts by itself shows "Transcribing… N% (~M min)"
  without asking and the summary appears when it is done (the AI answer follows it too). A delay shows the server's explanation and a
  "Retrying in N s" countdown.
- The Settings tile of u·tubot has its own icon (the symbol) instead of the crossed-out "AI" of Content filtering.
- Automatic updates: the app checks for a new version shortly after it starts and then at most every 6 hours, with Electric Eel's
  update dialog and installer (Settings, Updates, Notify about updates turns it off). A backend typed in Advanced on 0.2.0, which
  never stored an update address, now uses `<backend>/app/update.json` for both the automatic and the manual "Check for updates".
- Backend: `utubot app sync-github` publishes the newest GitHub Release into the update channel after checking each APK's SHA-256
  and signing certificate, so a server follows new app releases on its own.
- Fixed: the access token could be sent with a caption request to another host whose address merely started like the backend's
  (`https://backend.example.com.evil.net/...`). The header is now sent only when scheme, host and port are the backend's and the
  path is under the backend's path.
- Fixed: the prompt list, summaries, verdicts, captions and the prompt picked for the session stayed in the app after the prompt
  list changed (choose default, Import from URL, Refresh all, the prompt sets of an imported setup) or after the backend address or
  token changed (import setup, Advanced, pairing), and showed the old backend's data until the app was restarted. They are dropped
  at once, and an answer that arrives after the switch is not kept.
- Fixed: an update found while a video was playing was never offered until the next 6 hour check. It is now offered when the player
  closes (a few seconds after the screen comes back) or at the latest after 5 minutes, never during playback.
- Fixed: clearing the backend in Advanced left its update address stored, so the app kept checking the old server for updates.
- Fixed: with the Summary view open, OK or Enter pressed while the screen below had taken the focus (after a list reload) opened or
  played the card under the view. The first OK, like the first D-pad key, now brings the focus back to the view.
- The app downloads an update only from an https address, or an http address of a local network host (the rule of the backend
  address); `update.json` entries with any other address are skipped, and a file with no usable address is an error.
- The application's label is now a literal "u·tubot" in the manifest (the icon, banner and logo were set already). The system
  installer's "App installed" screen showed the application class name and the generic icon during a self-update; an installer that
  reads the package file without its resources no longer needs them for the name.
- Fixed: a screen's badge controller held its activity strongly while being the value of a weak map keyed by that activity.

Backend (`ai-backend/`) changes in this release:

- Fast transcripts for videos without captions: the request that finds none starts the transcription itself (default policy
  `auto_transcribe = "on_open"`, videos up to `auto_transcribe_max_minutes` = 30; the side panel only with `on_dwell`) and answers
  `pending` + `transcribing` with progress; longer videos still ask. Audio is the lowest-bitrate stream of the ORIGINAL-language track
  (never an AI dub), cut into overlapping chunks and transcribed in parallel (a 29 minute video in about 30 s on a fast engine),
  stitched with the repeated seams removed, and stored with segments, engine and model.
- A chain of speech-to-text engines (`[[captions.asr_engines]]`: OpenAI-compatible servers such as oMLX or a CPU STT box, and local
  faster-whisper) picked by health, language and priority, with fall-through on failure; the old `asr_*` keys still work as one engine.
- When YouTube limits only the caption API ("YouTube is limiting transcript downloads, retrying in 34 minutes") the audio is
  transcribed instead of waiting, as for a video without captions: the user's `auto_transcribe` policy starts it (`pending` +
  `transcribing`) or the answer is `needs_transcript` with "Captions are temporarily unavailable from YouTube; transcribe the audio
  instead (~N s)?". "Delayed" remains only without a speech engine or when the audio endpoint is limited too. A transcript made from the
  audio is never replaced by captions fetched later. After a caption cooldown one background request probes the endpoint (never a
  user's request) and its cooldown is capped at 30 minutes (`[youtube] captions_cooldown_max_s`).
- Speech engines: an engine that went unhealthy while a chunk waited is skipped, an unknown video language prefers engines without a
  language allow-list (a chunk an allow-listed engine took in another language is redone by the next one), and a single 5xx or unreadable
  answer no longer marks an engine unhealthy (two different files in a row, or a connect/timeout failure). yt-dlp's JavaScript runtime
  option is passed on without `js_runtime_path` (looked up on PATH); the yt-dlp floor is 2025.11.12.
- YouTube limits are tracked per endpoint class (caption API, metadata, audio download): a 429 on captions no longer pauses audio
  downloads. `GET /v1/status` shows each class and the engine chain. `[youtube] js_runtime_path` / `remote_components` let yt-dlp solve
  YouTube's JavaScript challenge under systemd.

- New phone-first web UI at `/` to steer u·tubot from a phone instead of the TV remote: Home (version, health, the YouTube gate with its
  cooldown, today's model and transcript counters), Models (a model per task from the live provider list, new models marked), Prompts
  (defaults, import, JSON editor with validation messages, try a prompt on a video link), Filters (topic chips, threshold sliders,
  mark-only), Captions (automatic-transcription policy, jobs with cancel and retry, transcribe from a link), TVs (link a TV with a big
  one-time code, revoke, TV settings), Updates (channel, newest GitHub release, last sync) and Admin (users, passwords, per-user settings).
  Plain HTML/CSS/JS, no build step; a strict Content-Security-Policy, no inline script, no markup built from text.
- Web sign-in with a username and password (`utubot user passwd NAME`, scrypt N=2^17, older hashes upgraded at sign-in) next to the old token sign-in. Browsers get an HttpOnly
  `SameSite=Lax` session cookie (30 days, sliding, `Secure` behind HTTPS), writes need a CSRF header, failed sign-ins lock out per
  address, account and server. Bearer tokens and TV device tokens work as before. Behind two proxies in a row, `[security] client_ip_header`
  with a shared secret names the real client so the per-IP limits do not collapse into one bucket.
- Per-user settings document: `GET/PUT /v1/me/settings` (admins: `/v1/users/{name}/settings`), versioned, with models per task, prompt
  defaults, hide/mark policy, `auto_long`, transcript policy (`auto_transcribe` off, on_dwell or on_open, default on_open;
  `auto_transcribe_max_minutes`, default 30) and the TV settings (summary delay, panel default, auto captions, update checks) the TV will
  read in a later release. Defaults come from `[default_policy]`, `[users.policy]`, `[summary]` and `[setup.defaults]`; a user's own
  choices override them (`docs/server.md`, Per-user settings). A per-task model now really applies to summaries, answers, insights,
  triage and deep analysis.
- `GET /v1/models` lists every configured provider's models (cached 5 minutes, refresh button, newcomers marked new; keys never
  returned); `GET /v1/status`, `GET /v1/updates`, `POST /v1/jobs/{id}/cancel|retry` (jobs gain the state `cancelled`),
  `POST /v1/videos/resolve`, `POST /v1/prompts/validate`, `/v1/me/devices`, `/v1/me/pair` and `/v1/users` for admins.

- YouTube rate limits (HTTP 429) after a burst of caption downloads no longer leave junk behind. Every request that reaches
  YouTube (metadata, caption text, audio) goes through one gate: one at a time, at least 3 s plus jitter apart, interactive before
  background (`[youtube] max_concurrent`, `min_interval_s`, `jitter_s`). A 429, 403 or bot check opens a circuit breaker that
  honours `Retry-After` or backs off from 5 to 60 minutes; background work pauses and resumes instead of failing.
- Summaries, insights and answers are never generated from the title alone any more (`source: "metadata_only"` is gone; rows made
  that way are deleted on first start). A transient YouTube problem answers `status: "pending"`, `transcript_status: "delayed"`,
  an `error` such as "YouTube is limiting transcript downloads; retrying in ~5 min" and `retry_after_s`, and is never cached.
  A video without captions answers `status: "needs_transcript"` (`transcript_status: "none"`, `can_transcribe`, `message`,
  `estimate_s`), remembered for 3 days (`[transcripts] no_captions_ttl_s`) but only from a complete YouTube answer. Problems of one
  video (private, members-only, age-gated, unavailable, a 403/410 on its caption or media URL, too long, live) answer
  `transcript_status: "failed"` with a `reason` and never trip the circuit breaker.
- New `POST /v1/videos/{id}/transcribe` queues a background transcription of the audio (stored as the transcript with source
  `asr`; idempotent), `GET /v1/videos/{id}/transcript` shows its progress, and `GET /v1/jobs` lists your caption and transcript
  jobs (`waiting|processing|ready|failed`; jobs retry at most 3 times). The TV app offers "Transcribe in background?" for
  `needs_transcript`. Audio downloads hold the YouTube gate only until they start; ASR never replaces YouTube captions.
- Fewer YouTube fetches: tier-2 analysis defaults to 30 per user per day (was 40, example config 100), runs only for videos with a
  title question or a clickbait score above the threshold, and only while YouTube is healthy; `[transcripts] max_concurrency` is
  replaced by `[youtube] max_concurrent`.
- New built-in prompt `builtin/glance` for the side panel: at most about 280 characters in 3 short lines. When the title poses
  a question or teases a reveal ("you won't believe", "the truth about", "why ...") the first line is `→ ` plus the answer from
  the transcript. It uses a 160 token budget with reasoning off, on the optional `[llm.glance]` model (falls back to
  `[llm.summary]`).
- `GET /v1/prompts` returns `panel_default` (default `builtin/glance`, config `[summary] panel_prompt`) next to `default`
  (still `builtin/tldr`). Change it with `PUT /v1/prompts/panel-default` or in the web UI. `GET /v1/videos/{id}/summary?prompt=panel`
  uses it. The app's panel asks for it (`prompt=panel`); the Summary view uses `default`.
- `[summary] auto_long = false`: when true (or the policy field `auto_long`), a panel summary also queues the user's default
  long summary in the background (at most `auto_long_max_concurrent = 2` at a time). Opening the long summary yourself takes over
  from the background job, and a background failure never fails your request.
- `builtin/answer-title` answers the title's question or curiosity gap first; the transcript condense step keeps the passage that
  answers it. Prompts accept an optional `task` (`summary` or `glance`); existing prompt-set files are unchanged.
- Fixed: a film whose Trailer cut was built on its own now starts uncut. The cut is still built when the film's details open
  ("Trailer for films", on by default) and is offered in the Cuts menu and with its Apply prompt; it plays only when you pick it.
  "Apply ready cuts automatically" (off by default) stays the one switch that applies a ready cut on its own.
- Fixed: voice search tries the TV's other microphone sources before saying there is no usable microphone, and the player log names
  the reason when no microphone works, so a TV whose audio path is stuck can be diagnosed from a report.

## 0.2.2 (2026-11-12)

Security fixes for backend addresses and tokens. Updates 0.2.1 in place.

- A backend address typed in Advanced follows the same rules as an imported one (https, or http for local network addresses) and
  is refused with a message otherwise. The update address is derived from the validated address: its origin and path plus
  `/app/update.json`, without query or fragment.
- Changing the backend host in Advanced drops the stored token, so it is never sent to another host; pair again afterwards.
- The import log no longer records the query string of the address.
- Importing the same setup again on a paired device keeps the pairing and doesn't open the pairing dialog; it opens only when
  there is no token or the backend changed.

## 0.2.1 (2026-11-12)

Fixes for Import setup and pairing. Updates 0.2.0 in place.

- Import setup now works: the fetch failed on every server with an empty "null" error (the setup file was read with a byte
  count longer than the file), so nothing was imported and nothing was shown.
- Settings, u·tubot lists Import setup and Pair with code first, then the switches, Prompts, Test connection and Advanced.
- The address and pairing code fields submit on OK and on the keyboard's Go, Done, Next, Send or Search key; Back hides the
  keyboard without closing the dialog; an empty value shows a message.
- Import shows "Fetching the setup…", then the server name or the reason it failed (address not found, TLS, timeout,
  connection refused, HTTP status, not a setup file). Each step is logged with the tag `Utubot` (no tokens or codes).
- After an import the pairing dialog opens; once paired the app tests the connection and shows "Paired as <user>".
- The first-launch prompt (Import setup, Not now, Don't ask again) comes back on every launch until the app is set up,
  unless you pick Don't ask again.
- A backend address typed in Advanced also sets the update address (`<backend>/app/update.json`) when none is stored.

## 0.2.0 (2026-11-12)

First signed release.

- **Uninstall 0.1.0 first.** 0.1.0 was a debug build signed with a different (debug) key, so Android refuses to update it
  with 0.2.0. Uninstall it once, install 0.2.0; later releases update in place.
- Import setup: Settings, u·tubot, Import setup. Type your server's address (for example `utubot.example.com`); the app
  fetches the setup from the server, then opens the 6-digit pairing dialog. The first launch offers it.
- The app no longer ships with any backend address. Without an imported setup there are no AI features and no update checks.
- Updates come from the update URL in the imported setup. One APK per architecture: arm64-v8a, armeabi-v7a, x86 and universal.
- Backend: `/setup.json`, `utubot app publish` with several APKs, stable `/app/latest/<abi>.apk` links, a public download page.

## 0.1.0

Debug build, not published.
