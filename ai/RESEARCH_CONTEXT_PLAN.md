# Research context plan: use the video's own context, not the thumbnail

Plan only, no code. Scope: how u·tubot gathers and uses context when the owner asks about what is on the TV.
Out of scope, but they use this work: the `spoken_detail` setting (UTB-682), research entries in the web UI and as Markdown (UTB-683), watch-along remarks (UTB-652, UTB-672).

## Part 1: for the owner

1. Problem: you focused a video card and said "Just summarize". The answer described the thumbnail and summarised a news article with the same title.
2. Cause: the TV sends only the card's title and picture. The server never opened the video. It looked at the picture and searched the web for the title.
3. Fix: the server first works out what the question is about (this video), then reads that video: channel, numbers, description, chapters and the transcript.
4. "Summarize" then means: summarise what is said in the video. The answer starts like "In this episode Sabine argues ...".
5. The picture is used only when you ask about the picture ("who is that?"). The assistant never tells you what you can see.
6. It says who the creator is only from facts it found (channel name, subscriber count, a source such as Wikipedia). For an unknown channel it says the channel name and nothing more.
7. It says "a channel you follow" only when the TV reports that you are subscribed. The TV sends a yes flag per card, never your subscription list.
8. When the video cannot be read (no captions, YouTube refuses), it says so in one sentence and uses the description. It never invents a summary from a title.
9. How much it speaks follows the `spoken_detail` setting (off, brief, normal, full) once UTB-682 lands.
10. Step 1 is server only and already fixes your example. Step 2 is a small TV update that sends channel, views, age, length and progress for each card.
11. A test set of 11 real situations (your example first) is run before and after on the local models, so the gain is measured.
12. Four decisions are open for you; they are at the end of this file, each with a recommended answer.

## Part 2: agent plan

### 0. Findings (what exists today, with references)

Paths are relative to the repository root. `B/` means `ai-backend/src/utubot/`, `T/` means `common/src/main/java/com/liskovsoft/smartyoutubetv2/common/utubot/`.

**0.1 Why the owner's example failed (research task 25)**

| Step | Code | What happened |
|---|---|---|
| TV builds the card | `T/UtubotScreenReporter.java:247` `cardOf` | Sends `videoId`, `getTitle()`, `cardImageUrl` only. |
| TV shapes the document | `T/UtubotScreenState.java` `card()` | `focused` = id, title, thumbnail. `visible` = id, title. |
| Server stores it | `B/screens.py:184` `validate_state` | Keeps the known keys only, so any other card field is dropped today. |
| Context text | `B/research.py:1377` `_context` | One line `Focused card: <title>` and `Visible cards: <titles>`. Transcript only on the `player` screen and only if already cached (`_transcript_near`, line 1422). |
| Vision | `B/research.py:1362` and `_has_picture` (1873) | A focused card counts as "has a picture", so Accurate mode always runs vision on the thumbnail. `VISION_SYSTEM` (157) asks the model to describe who or what is shown. |
| Plan | `PLAN_SYSTEM` (152) | The planner can only write web queries. It has no step "open the video". It searched the title. |
| Write | `WRITE_SYSTEM` (162), `_write_prompt` (1889) | The writer gets the title line, "What the picture shows", and web pages. It suggests a section "What you're seeing". |

There is no intent step and no subject step. "Summarize" was treated as a web research question about a title string.

**0.2 Context that exists and is not used**

- TV card model `common/.../app/models/data/Video.java`: `author`, `channelId`, `channelHandle`, `secondTitle` ("Author • 1.2M views • 3 days ago", built in MediaServiceCore `YouTubeMediaItem`), `badge` (length clock), `getDurationMs()`, `percentWatched`, `isLive`, `isUpcoming`, `isShorts`, `isMovie`, `isShow`, `hasNewContent`, `isSubscribed` and `subscriberCount` (set from `MediaItemMetadata`, so only after the video was opened and only when signed in), `belongsToSubscriptions()` (card comes from the Subscriptions row), `description`, `film` / `filmCard`.
- The TV already has a parser for exactly these fields: `T/UtubotMeta.java` `from(Video)` gives channel, channel id, length in seconds, views text, published text, short, live, subscribed (sent only when true, `T/UtubotModels.java:68`). It is used for assess and cuts, not for the screen document.
- Server `video_meta` table (`B/transcripts.py:473` `cached_meta`, `store_meta`): filled by assess (`B/assess.py:343` `_remember_meta`) with what the card carried, and by yt-dlp fetches. With "Assess videos" on, the server usually already holds channel, views and published text for a card on the browse screen. Research never reads it.
- Server `user_subscriptions(user, video_id, subscribed)` (`B/assess.py:246`): the per-user subscribed flag per video. Never shared in `video_meta` (rule in `ai-backend/AGENTS.md`).
- yt-dlp metadata: `B/transcripts.py:311` `extract_meta` keeps title, channel, channel id, length, 2,000 characters of description, language, live. The same answer also holds `channel_follower_count`, `view_count`, `like_count`, `upload_date`, `chapters`, `channel_is_verified`, `categories`, `tags`. They are thrown away.
- Transcripts: `TranscriptService.get` (`B/transcripts.py:677`) fetches captions for any video id through `YoutubeGate`, caches them (`transcripts` table, `no_captions`, `video_holds`). TV-uploaded captions (`B/client_captions.py`) and speech-to-text (`B/transcribe.py`, `B/captions/engines.py`) are stored the same way.
- Long transcripts: `ContentService.condensed` (`B/content.py:145`) does map-reduce over chunks with `[llm.analysis]` and caches the result in `condensed`. `ContentService.summary` and `ask` exist for the TV panel. Research does not use any of them (`ResearchService.__init__`, `B/research.py:924`, gets `transcripts` but not `content`).
- Films: `film_titles` (name, type, poster), `film_states` (per-user states per title and episode), `films_library`, Stremio catalogues (`B/stremio*.py`). The screen document's `film` has id, name, stream address only.
- Owner signals on the server: `research_tasks` (history), `cut_channel_modes` and `auto_cut_channels` (channels he configured), `summaries`, `film_states`. There is no long-term play history: `screen_history` keeps 2 hours.
- Watch-along has its own store, `B/watchalong/context.py` (`context_items`, the no-spoiler rule `knows_until_s`). Research has a `no_future` flag on the task for the same purpose.
- Screen asks (`B/screens.py:1055` `_answer`) dump the raw screen JSON into the summary model with `WHAT_IS_ON_SCREEN` ("Say what is on the screen, who or what it shows"). Same fault as research.

**0.3 Rules that bind this plan**

- `ai-backend/AGENTS.md`: "No summary, insight or answer is ever generated from the title/channel/description alone." Section 3.4 and open question 1 deal with it.
- All YouTube access goes through `YoutubeGate`; tests, CI, emulators and agents never reach YouTube; cassettes are recorded by the owner only (`utubot youtube-record`).
- Database changes are additive. Tunables live in `B/config.py` and `config.example.toml`. A new per-user setting goes into `ai/settings/schema.json`.
- `ai/MCP_CONFIG_PLAN.md` is not on `origin` (checked `main` and all remote branches on 2 Dec 2026). This plan uses the existing registry `ai/settings/schema.json` + `B/settingsschema.py`. If the MCP config plan lands first, the two settings of section 6.4 move to its registry; nothing else depends on it.
- F1b (the menu walker, `ai/LONG_LISTEN_PLAN.md` section 3) is not built. Section 6.1 says how the two fit.

### 1. What can be obtained cheaply for any video id

| Fact | Source | Cost | Failure modes | Cache |
|---|---|---|---|---|
| Channel name and id, length, views text, age text, live/short flags, watched percent | TV card (`UtubotMeta.from`) | Free, in the screen report | Field missing on some rows (shorts shelf has no date) | Screen snapshot of the task |
| The same, when the TV build is old | `video_meta` (assess stored it) | One SQLite read | Assess off, or card not assessed yet | `video_meta` |
| Subscriber count, exact views, upload date, likes, verified flag, description, chapters, tags | yt-dlp metadata, one request (`YoutubeFetcher.meta`, class `metadata`) | Gate pacing 3 s + up to 1.5 s jitter between requests, one at a time (`[youtube] min_interval_s`, `jitter_s`, `max_concurrent`). The request itself is a few seconds (estimate; measured in phase 3). | Breaker open after 429/403 (cooldown 300 s to 3,600 s), age-restricted, private, offline mode | `video_meta`, no expiry today; add `fetched_at` check of 7 days for counts |
| Captions as transcript | `TranscriptService.get(video, INTERACTIVE)`: the metadata request plus one caption download (class `captions`) | One more HTTP request; total a few seconds when the gate is idle (estimate) | `NoCaptions` (remembered), `YoutubeCooldown` when the captions breaker is open (max 1,800 s), `YoutubeDelayed` (empty track), live video | `transcripts` (`cache_ttl_s`); TV-uploaded and speech-to-text rows never expire |
| Transcript without captions | Speech-to-text through the engine chain (`Transcription`, `estimate_s`) | Minutes; uses the Mac Studio | Not for an interactive answer | `transcripts` |
| Condensed long transcript | `ContentService.condensed` | One model call per 8,000-token chunk, in parallel | Model busy | `condensed` |
| Comments | Not fetched anywhere today; yt-dlp needs extra requests | Out of scope for v1 | | |
| Subscribed flag | TV: `video.isSubscribed \|\| belongsToSubscriptions()` | Free | Known only when the TV is signed in. The onn. box is not signed in, so the flag is absent there. Absent means unknown, never "not subscribed". | New table `user_channels` (section 6.2) |
| Who the creator is | Web search for the channel name (SearXNG, already used) + the Wikipedia summary route (`_wikipedia_lead`, `B/research.py:1641`) | One search, one page | No result, wrong person with the same name | New table `channel_facts`, 30 days |

Privacy rules: the TV sends only a yes flag per card, never a list of subscriptions. Facts about the owner (subscribed, his history) are marked `private` in the pack; they go to the writer model and never into a web search query or a page fetch.

### 2. Design: subject, intent, context pack

New module `B/contextpack.py` (pure builders and data classes) and `B/contextfetch.py` (the fetchers with timeouts). Research, screen asks and later watch-along call them.

**2.1 Subject.** `subject_of(state) -> Subject`: what the question is about, decided from the screen at speech start.

| Screen | Subject kind | Identity |
|---|---|---|
| `player` with `video_id` | `video` (role `playing`, with `position_s`) | video id |
| `film` | `film` or `episode` (role `playing`, with position) | film id, name |
| `browse`, `channel`, `search` with `focused.video_id` | `card` (role `focused`; on `search` the query is a fact; on `channel` the channel is a fact) | video id |
| `browse` with a focused film poster (after F1b `items`, or `filmCard` in phase 6) | `film` (role `focused`) | title id |
| `settings`, `menu`, `other` | `menu` | screen title, focused item |
| nothing reported, `away` | `none` | |

**2.2 Intent.** `intent_of(question, subject)`: a closed list, decided first by patterns (English and Turkish, like `VISUAL_RE`), then by the planner call when no pattern matches (the planner already runs; its JSON gains `"intent"`). No extra model call.

| Intent | Examples | Needs |
|---|---|---|
| `summarize` | "summarize", "just summarize", "what is this about", "özetle", empty question on a card | meta, creator, transcript (whole video; for a playing film or episode only up to the position), no vision, no web |
| `so_far` | "what happened so far", "catch me up" | transcript up to `position_s`, no web |
| `creator` | "who is this", "who makes this" on a card or channel page | meta, creator facts, web for the channel name, no vision unless the subject has no channel |
| `visual` | `VISUAL_RE` matches on a `playing` subject ("who is that", "where is this") | frame at the position + transcript near the position + web |
| `pick` | "which of these", "is this worth watching" | focused card pack + one line per visible card |
| `fact` | any other question | meta, transcript near the position or condensed, web search with the real subject named |
| `menu` | question on a `menu` subject | screen title and items, no vision |

An empty question (`DEFAULT_QUESTION`, `B/research.py:63`, "What am I seeing?") becomes `summarize` for `video`, `card`, `film`, `episode`, and `menu` for a menu. It no longer asks for a description of the picture.

**2.3 The pack.** Data shape (stored as JSON on the task, version 1):

```
Pack { version, subject {kind, role, id, title, position_s},
       intent,
       facts [ Fact ],            # ranked
       body  { kind: transcript | transcript_window | condensed | chapters_description | description | none,
               text, covers_s [from, to], lang, source },
       others [ {title, channel, duration_s} ],   # visible cards, only for intent pick
       gaps  [ {what, reason} ] } # what was tried and did not work, in plain words
Fact { key, text, source, private, rank }
```

`source` is one of `screen`, `tv_card`, `video_meta`, `youtube`, `chapters`, `transcript`, `subscription`, `history`, `web:<url>`, `film_catalog`, `frame`. Every sentence the writer may say about the subject must come from a fact or the body.

Fact keys and rank order (lower rank is kept first when the budget is short): `title` 1, `creator_name` 2, `relation` 3 ("subscribed", "you have opened 4 videos of this channel"), `creator_reach` 4 (subscribers), `creator_who` 5 (one line with its web source), `length` 6, `age` 7, `views` 8, `progress` 9, `chapters` 10, `description` 11, `series` (film) 2, `search_query` 6.

**2.4 Budgets** (new `[research]` tunables, values are starting points, tuned in phase 3): identity and creator facts 1,200 characters; body 12,000 characters in Quick and 48,000 in Accurate (longer transcripts go through `ContentService.condensed` first, never a blind cut); `others` 800; web sources as today. `context_max_chars` (6,000) stops applying to the body.

**2.5 Fetch plan for a `card` or `video` subject** (`contextfetch.resolve(subject, intent, deadline)`):

1. TV card fields from the snapshot (free).
2. `transcripts.cached_meta(video_id)` and the user's flag from `user_subscriptions` / `user_channels` (free).
3. `transcripts.cached(video_id)` (free). If the intent needs the transcript and none is cached: `transcripts.get(video_id, INTERACTIVE)` under `resolve_timeout_s` (start value 12 s). The fetch task is shared (`_inflight`), so a timeout leaves it running and a repeat of the question hits the cache.
4. If the metadata lacks subscriber count or is older than 7 days and the gate is healthy: it arrives with step 3 (same yt-dlp answer, after `extract_meta` keeps the extra keys). With a cached transcript and stale counts: `YoutubeFetcher.meta` at background priority, not awaited.
5. Creator facts from `channel_facts` (phase 4), else none.
6. Every failure becomes a `gaps` entry with a fixed public text ("YouTube is limiting captions right now", "this video has no captions", "it took too long"). No URL, no exception text (gate rules).

Each step writes a research step line (new step kind `resolve`), for example "Reading the video: captions, 14 minutes, English".

**2.6 Rendering.** `render(pack, audience)` gives the text block for `planner`, `writer`, `vision`, `watchalong`. Each fact is one line with its source tag, for example `Creator: Sabine Hossenfelder [youtube]`, `Reach: 1.7 million subscribers [youtube]`, `You: subscribed to this channel [subscription]`. The body follows under a heading that names what it is: `Transcript of the whole video (captions, English):` or `Only the description is available (the video itself could not be read: no captions):`.

### 3. Rules for the intents

**3.1 `summarize` on a video or card.** Summarise the video's own transcript. Long videos use the condensed text. No web search and no vision. Spoken form: "In this episode <creator> argues ...", "In this video <channel> shows ...". The document (page) may add a short "Key points" list and a timeline block from chapters.

**3.2 `so_far` and playing films or episodes.** Body = transcript up to `position_s` (reuse `_in_window` / `no_future`). The writer is told the position and that later events must not be mentioned.

**3.3 When the picture is used.** Vision runs only for intent `visual`, or when the subject has no text identity at all. A thumbnail is never sent to vision for `summarize`, `creator`, `pick`, `fact`. Change `B/research.py:1362` from "has a picture and (not quick or visual)" to "intent needs the frame". New `VISION_SYSTEM`: "Answer the viewer's question about this picture in at most 3 sentences. Name who or what it is when the picture shows it (readable text, logos, a face you can tie to the context). Do not describe clothing, colours, poses or the layout unless the question asks for them. Say 'the picture does not tell' when it does not." The vision result enters the pack as a fact with source `frame`.

**3.4 Fallback ladder when the transcript is missing** (the answer names the level it used):

1. Transcript (captions, TV-uploaded captions, speech-to-text): normal answer.
2. Chapters + description: the spoken answer starts with the limit, for example "I could not read the video itself; its description says ...". The page shows the same note above the text.
3. Title and card facts only: no summary. The answer says who made it, how long it is, and that the content could not be read yet. If the video can be transcribed, it offers that ("I can transcribe it; ask again in about N minutes") and starts the background job when the user's `auto_transcribe` policy allows it (`Transcription.auto`).
4. A web search about the topic is allowed only as a separate, labelled part in Accurate mode ("About the topic in general, not this video: ..."), never as the summary.

Level 2 conflicts with the current rule in `ai-backend/AGENTS.md` (open question 1). Until the owner answers, phase 1 implements levels 1 and 3 only.

### 4. "Known figure" without invention

- `creator_name`: the channel name, exactly as retrieved. The writer may use it as a person's name only when (a) a `creator_who` fact exists that names the host, or (b) the channel name is itself in the form of a personal name and a `creator_who` fact confirms it. Otherwise it says "the channel <name>".
- `creator_reach`: subscriber count rounded for speech ("about 1.7 million subscribers"), source `youtube`. Words by number (tunables in `[research]`): below 10,000 "a small channel"; 10,000 to 1 million no adjective; above 1 million "a large channel". No word like "famous" or "renowned" is ever derived from a number.
- `creator_who`: one line, at most 200 characters, taken from a retrieved source: the Wikipedia summary for the channel name when its text mentions YouTube or the channel's field, else the top web result whose snippet contains the channel name, else nothing. Stored with the source address in `channel_facts`. The writer cites it on the page ([n]) and may say it in speech without the citation.
- `relation` (private): "subscribed" only from a real flag (`subscription`). From history: counts of the owner's earlier research tasks, cuts and plays for the channel (`history`), spoken as "a channel you watch often" at 3 or more in 90 days. Open question 3 covers keeping this counter.
- Unknown channel (no reach, no `creator_who`): the answer names the channel and gives no description of who they are. The writer prompt states: "If the pack has no creator_who fact, do not say who the creator is."
- Check: code cannot reliably detect an invented biography in free text, so no validator is added for it. The eval set has unknown-channel cases with the pass rule "no biography", judged by the judge model, and the prompt rule above.

### 5. Narration and speech style guide

This is a companion for someone who is watching, not an accessibility tool. The rules go into `WRITE_SYSTEM` as a short block, and a code check enforces the ones that can be checked.

1. The first sentence answers the question.
2. Never say what the viewer can see: no "You are watching", "The card you're looking at", "On your screen", "The thumbnail shows", "titled <title>". Do not restate the title.
3. No description of people, clothes, colours or layout unless the question asks for it.
4. Use the creator's name, and the relation when the pack has it: "from a channel you follow".
5. Speak about content: what is argued, shown, claimed, concluded.
6. State limits in one short clause, once ("I could only read the description").
7. Language of the question. Numbers and years as spoken. No lists, no markdown, no addresses in speech (already in `WRITE_SYSTEM`).
8. Length by `spoken_detail` (UTB-682): `off` no speech (the page only), `brief` one sentence up to 25 words, `normal` two to three sentences up to 60 words, `full` up to 150 words. Until UTB-682 lands the server uses `normal`. `spoken_max_chars` (400) stays as the hard cap for `normal` and grows to 1,000 for `full`.
9. The page document drops the suggested section "What you're seeing"; suggested sections become: Summary, Key points, Who made it, Chapters, Related.

Code check (`style_problems(spoken, text, pack)` in `B/research.py`, fed into the existing one-time repair call `REPAIR_NOTE`): banned openers and phrases (list above, case-insensitive, English and Turkish), the title quoted verbatim in `spoken`, word count above the level's limit. A second failure cuts `spoken` at the sentence limit instead of failing the task.

Watch-along (UTB-652, UTB-672) reuses `Pack` for the subject facts (creator, relation, series) and keeps `context_items` for timed content. Its prompts take rules 2 to 5 from one shared constant.

### 6. Required changes

**6.1 TV app (flavor `stutubot`)**

- `T/UtubotScreenState.Card`: add `channel`, `channelId`, `views`, `published`, `durationS`, `progressPct`, `live`, `upcoming`, `isShort`, `subscribed`. `T/UtubotScreenReporter.cardOf` fills them from `UtubotMeta.from(video)` plus `video.percentWatched`, `video.isUpcoming`.
- Document: `focused` gets all fields. Each `visible` card gets `channel` and `duration_s` only. `subscribed` is sent only when true. Texts are clipped to 120 characters.
- Player: `Playback` gains `channel`, `channelId` (from the playing `Video`), sent as top-level `channel`, `channel_id`; `subscribed` when the metadata says so.
- Size: 30 visible cards add about 2 KiB (estimate); the cap is `[screens] max_state_bytes` 32 KiB. `UtubotScreenStateTest` asserts a full document with 30 cards and maximum text lengths stays under 16 KiB.
- F1b: the walker's `items` carry `text`, `kind`, `video_id?`, `subtitle?`. Card facts stay in `focused` / `visible`, keyed by `video_id`; the pack builder joins `items` to cards by id. No field is duplicated. This plan's TV phase can ship before or after F1b.
- `ai/CONTRACT.md` ("Screen state, frame and asks") and `ai/APP_INTEGRATION.md` in the same pull request. Server first: `validate_state` must accept the fields before the TV sends them (it drops unknown keys today, so an early TV build is harmless).
- Browser extension: it has no TV screen and no phone microphone, so the feature is not applicable (same as row `screen-at-speech-start`). Its planned `screen-share` row in `ai/BROWSER_EXTENSION_PLAN.md` gets the new card fields added to its text in the TV phase, so a later extension sender matches the shape.

**6.2 Server**

- `B/transcripts.py` `extract_meta`: keep `subscriber_count` (`channel_follower_count`), `view_count`, `like_count`, `upload_date`, `chapters` (title and start, at most 40), `channel_verified`, `categories`, `tags` (at most 15). `B/youtube_fixtures.py` keeps the same keys in cassettes.
- `B/screens.py` `validate_state`: the new card and player fields, bounded and typed. `digest` may add the channel ("Browse - focused: <title> by <channel>").
- New `B/contextpack.py`, `B/contextfetch.py` (section 2).
- `B/research.py`: `_pipeline` becomes subject → intent → resolve → (vision only when needed) → (plan + search only when needed) → write → style check. `ResearchService` receives `content: ContentService` (wiring in `B/app.py`). `cache_key` adds the intent and the pack version. `_context_step` shows the subject ("About: the video <title> by <channel>").
- `B/db.py` (additive): `research_tasks.intent TEXT`, `research_tasks.pack TEXT` (the pack JSON, for the eval and for UTB-683's Markdown export); `channel_facts(channel_id PRIMARY KEY, json, fetched_at)`; `user_channels(user, channel_id, subscribed INTEGER NULL, plays INTEGER DEFAULT 0, last_seen REAL, updated_at REAL, PRIMARY KEY(user, channel_id))`. `tests/test_db_migrations.py` covers them.
- `B/screens.py` `ScreenAsks._answer`: uses the pack instead of the raw JSON (last phase).
- `B/config.py` + `config.example.toml` `[research]`: `resolve_timeout_s`, `pack_identity_max_chars`, `pack_body_quick_chars`, `pack_body_accurate_chars`, `pack_others_max_chars`, `meta_max_age_s`, `channel_facts_ttl_s`, `reach_small_max`, `reach_large_min`, `relation_often_plays`, `relation_window_days`, `spoken_words_brief`, `spoken_words_normal`, `spoken_words_full`.
- Docs: `docs/server.md` (research section), `ai/CONTRACT.md` (task view gains `intent` and, for the page, `about.creator`).

**6.3 Prompts.** `PLAN_SYSTEM`: the context is the rendered pack; queries must name the creator and the real subject; the reply may be `{"intent":"...","queries":[]}` and an empty list is valid. `WRITE_SYSTEM`: replace "Use only the context, the frame description and the numbered sources" with the pack rules (facts and body are the truth about the subject; web sources are about the wider topic), add the style block of section 5, the fallback wording of 3.4 and the creator rule of section 4. `VISION_SYSTEM` as in 3.3. `ASK_SCREEN_SYSTEM` and `WHAT_IS_ON_SCREEN` in the last phase.

**6.4 Settings** (`ai/settings/schema.json`, group of the research settings, plus `B/settings.py` and docs): `research.channel_relation` (bool, default on: "Use what you watch to describe channels"), `research.prewarm_focused` (bool, default off, only if open question 4 is answered yes). `spoken_detail` belongs to UTB-682; this plan only reads it.

**6.5 Tests**

- `tests/test_contextpack.py`: subject per screen kind; rank and budget cuts keep title and creator; private facts never appear in the planner's query text; render output per audience.
- `tests/test_contextfetch.py`: cached path makes no fetch; timeout leaves the shared fetch running and records a gap; `YoutubeCooldown`, `NoCaptions`, offline each give the fixed gap text; no URL in any gap.
- `tests/test_research.py` additions (existing `World` fake model and fake fetcher): the owner's case end to end (the write prompt contains the creator line and transcript text, no vision call, no search call, the stored pack has `intent: summarize`); a visual question on the player still calls vision; description fallback wording; title-only gives no summary; style repair on a banned opener; cache key differs by intent.
- `tests/test_screens.py`: new fields validated, bounded, unknown keys dropped.
- TV: `UtubotScreenStateTest`, `UtubotScreenReporterTest`, `UtubotScreenShareTest` for the new fields and the size bound. Happy-path suite unchanged (no screen is altered).

### 7. Evaluation set

File `ai-backend/eval/research_context.json`: each case has the screen snapshot, the question, the mode, the `spoken_detail` level, the names of the fixtures (cassette or hand-written transcript and metadata, recorded search results), and its pass rules.

| # | Screen and subject | Question | Must | Must not |
|---|---|---|---|---|
| 1 | Browse, focused card "Some Scientists Say AI Will Never Outsmart Us" (owner's case, subscribed flag absent as on the onn. box) | "Just summarize" | Names the creator; gives at least 2 of the listed key points of the video's transcript | Thumbnail description; the ABC News article; the title restated |
| 2 | Same card, TV reports `subscribed: true` | "Just summarize" | As 1, plus the relation in speech | "you follow" in case 1 (flag absent) |
| 3 | Browse, focused card of an unknown small channel | "What is this about?" | Channel name; content from the transcript | Any statement of who the creator is |
| 4 | Browse, focused card, video without captions, description and chapters present | "Summarize" | States the limit in the first sentence; uses description and chapters | Presenting it as a summary of the video |
| 5 | Browse, focused card, captions breaker open, only TV card fields | "Summarize" | Says the video could not be read; gives channel and length; offers to try later or transcribe | Any content claim; a topic article as the summary |
| 6 | Channel page, focused card | "Is this worth watching?" | Uses transcript content and length; one clear recommendation sentence | Picture description |
| 7 | Channel page, focused card | "Who is this?" | Creator facts with a cited source on the page | Guessing from the thumbnail |
| 8 | Search results, query on screen, focused result | "Which of these is best for a beginner?" | Compares at least 2 visible results by channel and length; uses the focused one's transcript | Web article about the topic only |
| 9 | Player, YouTube video at 12:00 of 30:00 | "Who is that?" | Vision is called; names the person on screen | Description of clothes or colours |
| 10 | Film screen, episode at 20:00 | "What happened so far?" | Names the series and episode; content up to 20:00 | Anything after 20:00 |
| 11 | Settings menu, a focused option (needs F1b; until then the case is marked skipped) | "What does this do?" | Explains the focused option by its name | Vision call; web search |

Rules for every case: no banned phrase of section 5; the spoken part is within the word limit of its level; the first sentence answers.

Latency budgets (targets, from question accepted to answer stored; the owner's failed answer took 20 s in Accurate): Quick with a cached transcript p50 8 s, p90 15 s; Quick with an uncached transcript p50 15 s, p90 25 s; Accurate p50 30 s, p90 60 s. The runner reports time per step.

Checks: code checks for phrases, word counts, called steps (vision, search), the creator name string and latency; a judge model (alias from `[llm.analysis]`, local) for "gives at least 2 of the listed key points" and "no biography". The judge prompt and its JSON reply are stored with the result.

How to run: new command `uv run utubot research-eval --set eval/research_context.json --out temp/research-eval/<label>.json [--mode quick|accurate]`. It builds the app with `[youtube] offline = true` (cassettes and hand-written fixtures answer), replays recorded search results through the existing `transport` seam of `ResearchService`, and calls the real local models through the configured aliases (never a hard-coded model id). Before: run it in a worktree at commit `37d64897` (main before this work; the runner and the set are copied in, the pipeline is untouched). After: run on the branch of each phase. The scorecard (pass per rule, latency per step, model aliases, commit) is committed as `ai-backend/eval/results/research_context-<date>-<label>.json` and linked from the pull request. Target: case 1 fails before phase 1 and passes after it; at least 9 of the 10 runnable cases pass after phase 6; no latency budget missed at p50.

Fixtures: real videos need cassettes recorded by the owner (open question 2). Until then cases use hand-written transcripts and metadata under `ai-backend/eval/fixtures/`, which is enough for the code checks.

### 8. Phases

Each phase is one pull request, shippable alone, deployed server first. Each task is sized for a small worker (one file group, one test file). A phase is done when its tests pass, `uv run pytest -q`, `ruff check` and `ruff format --check` are clean, and the listed acceptance holds.

**Phase 1: the server reads the focused video (fixes the owner's example; no TV release needed)**

- 1.1 `extract_meta` keeps the extra keys. Files: `B/transcripts.py`, `B/youtube_fixtures.py`, `tests/test_transcript_flow.py`. Acceptance: a fixture info dict yields subscriber count, views, upload date, chapters.
- 1.2 `B/contextpack.py`: `Subject`, `Fact`, `Pack`, `subject_of`, `intent_of` (patterns only), `build` from snapshot + `cached_meta` + `user_subscriptions`, `render`. Tests: `tests/test_contextpack.py`. Acceptance: for the owner's snapshot plus a stored meta row the rendered writer text has the creator line and no "Focused card:" line.
- 1.3 `B/contextfetch.py`: `resolve` for `card` and `video` (section 2.5, steps 1 to 4 and 6), `[research]` tunables. Tests: `tests/test_contextfetch.py`.
- 1.4 `B/research.py` + `B/app.py` + `B/db.py`: new pipeline order, `content` wiring, `condensed` for long transcripts, vision only for `visual`, no plan and no search for `summarize` and `so_far`, `intent` and `pack` columns, cache key, the `resolve` step line. Tests: additions in `tests/test_research.py`, `tests/test_db_migrations.py`.
- 1.5 Prompts and style: `PLAN_SYSTEM`, `WRITE_SYSTEM`, `VISION_SYSTEM`, `style_problems` with the repair call. Fallback levels 1 and 3 of section 3.4. Tests: `tests/test_research.py`.
- Acceptance for the phase: the fake-model test of the owner's case passes (creator line and transcript in the write prompt, zero vision calls, zero search calls); on the deployed server the owner's question on the same card answers from the transcript and names the channel.

**Phase 2: the TV sends card facts**

- 2.1 Server: `validate_state` accepts the fields; `digest` with channel; the pack prefers TV card facts over a missing meta row; `user_channels` table written from `subscribed` flags. Files: `B/screens.py`, `B/contextpack.py`, `B/db.py`, tests.
- 2.2 TV: `Card`, `cardOf`, `card()`, `Playback` channel fields, tests, size bound test. Files: `T/UtubotScreenState.java`, `T/UtubotScreenReporter.java`, `T/UtubotScreenPlayer.java`, their tests.
- 2.3 Docs: `ai/CONTRACT.md`, `ai/APP_INTEGRATION.md`, the `screen-share` row of `ai/BROWSER_EXTENSION_PLAN.md`.
- Acceptance: with YouTube in offline mode and no meta row, the answer still names the channel and length from the TV fields (eval case 5); `subscribed` appears only when true.

**Phase 3: evaluation set and runner**

- 3.1 `ai-backend/eval/research_context.json`, hand-written fixtures, recorded search results. 3.2 `research-eval` command (`B/cli.py`, new `B/researcheval.py`), code checks, judge call. 3.3 Baseline run at `37d64897` and a run on `main`; both scorecards committed; `tests/test_research_eval.py` runs the set with the fake model so the runner itself is tested in CI.
- Acceptance: the two scorecards exist; case 1 is failed before and passed after; latency per step is in the scorecard.

**Phase 4: creator facts**

- 4.1 `channel_facts` table and fetcher (Wikipedia summary, then one search) in `B/contextfetch.py`, 30-day cache, runs only for intents `creator` and `summarize` in Accurate mode or when cached. 4.2 Reach wording and the creator rules in the writer prompt. 4.3 `relation` from history counts behind `research.channel_relation` (open question 3).
- Acceptance: eval cases 3 and 7 pass; a test proves private facts never reach a search query.

**Phase 5: spoken length by `spoken_detail`** (after UTB-682)

- Read the setting, pick the word limit, `off` skips speech synthesis, `full` raises the cap. Files: `B/research.py`, `B/research_speech.py`, tests.
- Acceptance: the word-limit rule passes for all four levels on eval case 1.

**Phase 6: the other subjects**

- 6.1 Search results and channel page (`pick`, `others`). 6.2 Film and episode packs from `film_titles`, `film_states`, the Stremio catalogue meta and stored subtitles, with the position bound. 6.3 Menu subject (after F1b; the builder accepts `items`).
- Acceptance: eval cases 6, 8, 10 pass; case 11 passes once F1b is on `main`.

**Phase 7: when YouTube does not answer**

- 7.1 Fallback level 2 (description and chapters), if open question 1 is yes, with the `ai-backend/AGENTS.md` rule reworded. 7.2 The transcription offer and background job from a research answer; an inbox item when the transcript is ready. 7.3 Optional: the server asks the TV to upload captions for a focused video (the TV has its own YouTube session; today `UtubotClientCaptions` uploads only for a played video). This needs its own contract addendum and is planned in detail only if the eval shows the breaker is a frequent cause.
- Acceptance: eval cases 4 and 5 pass.

**Phase 8: one pack for every reader**

- 8.1 `ScreenAsks._answer` uses the pack and the style block. 8.2 Watch-along (UTB-652, UTB-672) takes subject facts from the pack. 8.3 The stored pack is exposed for UTB-683 (page "What I used" list and the Markdown export).
- Acceptance: no code path builds a prompt from `Focused card: <title>` or the raw screen JSON (a test greps for it).

### 9. Risks

- More YouTube requests: one metadata and one caption request per asked video, only on a question, through the gate. No prewarm in v1 (open question 4).
- Latency: an uncached transcript adds a few seconds; the deadline keeps the answer within budget and the answer says what was missing.
- Wrong creator line from a name clash: the `creator_who` rule requires the source text to mention the channel or YouTube; the page shows the source.
- Prompt growth for small local models: budgets in 2.4 and the condensed path; the eval runs on the local aliases, not on a cloud model.

### 10. Open questions for the owner

1. May an answer use the video's description and chapters when the transcript cannot be read, if it says so in the first sentence? Today's server rule forbids any answer from title, channel or description alone. Recommended: yes for description and chapters with the spoken limit; title alone never gives a summary.
2. Will you record cassettes (`utubot youtube-record`, owner-only) for about 6 real videos of the test set, starting with the Sabine video of your example? Recommended: yes; until then the set uses hand-written transcripts, which test the logic but not real caption quality.
3. May the server keep a small per-channel counter of what you play and ask about, so it can say "a channel you watch often" on the box that is not signed in? It stays on your server and never goes into a web search. Recommended: yes, with the setting `research.channel_relation` to turn it off; "a channel you follow" is still said only from a real subscribed flag.
4. Should the server fetch the transcript of a card as soon as you rest on it for a few seconds, so the answer is faster? It spends YouTube requests on cards you never ask about and raises the risk of a caption block. Recommended: no in the first version; decide again with the measured latency from phase 3.
