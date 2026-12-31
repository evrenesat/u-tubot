# Custom director's cut by voice (plan)

Status: draft 2, 2026-12-31. Step 1 findings from code; emulator run is checkpoint 1.
Scope: one-press custom cut description by voice on the TV (TV microphone; the remote's own mic key belongs to
Google assistant and is not relied on, `ai/VOICE_CONTROL_PLAN.md:102-104`) or phone, coordinated
by a stronger engine, follow-up versions, inbox naming, and extension parity.
Related: `ai/CUT_MODES_PLAN.md`, `ai/FILM_CUTS_PLAN.md`, `ai/CONTRACT.md` ("Director's cuts"),
`ai/BROWSER_EXTENSION_PLAN.md` (parity rule), `ai/VOICE_CONTROL_PLAN.md`.

---

# Part 1: owner plan

## What changes for you

- One press from the player and from a video's menu starts "Describe the cut by voice…"; the TV microphone
  (the remote's own mic key belongs to Google assistant and is not relied on) or the phone microphone records,
  the recognised words are shown, and you can say more to correct them before building.
- A described cut goes through a coordinator on a stronger engine: it turns your words into a cut brief
  (keep, drop, target length, order, picture needed), chooses tools (transcript, scene descriptions),
  builds, checks the result against the brief and repairs it once. It asks at most one short question,
  only when a wrong guess would change the cut; the question is shown on the TV, phone and extension cut
  sheets, the build waits for the answer, and if nobody answers before the server's wait limit it proceeds
  with the coordinator's stated default assumption, recorded in the cut. Dismissing cancels the build.
- The coordinator engine has its own setting on the server's model page, separate from the presets,
  named by role (a tier alias). Its default is chosen by measuring the usual `[llm.cuts]` engine and the
  stronger engine on described requests in `cutbench.py`, reporting quality and time.
- A finished cut can be followed up ("shorter", "keep the interview part") from its ready cut on the TV,
  phone or extension; each follow-up is a new version linked to its parent and every version is kept.
- The ready result goes to the Inbox as something you asked for on purpose, with the owner's description
  (truncated as today's cut label) or the own-cut name once renamed as its name.

## Assumptions made (reviewer/owner can change)

- Setting: `[llm.cuts_director]` task (feature `cuts_director`, role label "Director (described cuts)") on
  the existing model page/feature override plumbing; presets keep `[llm.cuts]`.
- Default engine is selected from a measured `cutbench.py` run, not guessed; until measured, the configured
  `[llm.cuts]` engine is the safe fallback.
- At most one question is part of the coordinator response; no question when the brief is unambiguous. The
  question and its default assumption ride on the cut request card/document, are answered with
  `PUT /v1/cut-requests/{id} {"answer"}` while `state="asking"`, and a timeout proceeds with the default.
- Each follow-up is a new request with `parent_request_id`, `root_key` and `version`, so every version stays
  stored and replayable under its own cut cache key.
- The Inbox item's `label` already carries the described cut's prompt truncated to 80 chars (or the own-cut
  name once renamed); its `title` stays the video title unless changed for intentional described cuts.

---

# Part 2: agent plan

## 1. Findings from today's code (Step 1)

### 1.1 The three "Describe" ways

| Path | Entry point | How it works | What works | Failures seen in code |
|---|---|---|---|---|
| "Describe on phone…" (TV) / "Describe the cut…" (tablet) | `UtubotMenu.showCutsDialog` -> `describeOnPhone` (`UtubotMenu.java:936`) -> `UtubotCutQrView` | Creates `cut_requests` row with `await_prompt=true` (`waiting`). TV shows QR/address to `/cuts/{id}`; touch sheet (`UtubotCutQrView.buildTouchSheet`) types text or opens browser sheet. Phone sheet (`web/ui/js/pages/cuts.js`) has text box + `Speak` mic (`MediaRecorder`/`getUserMedia`) -> `POST /v1/speech`, text lands in editable box; Build -> `PUT /v1/cut-requests/{id}`. | Waiting request, QR, phone typed and phone voice upload work when speech configured and browser can record. | No speech engine: "Speech is not configured on this server; type the cut instead."; no browser recorder/mic; empty recording "No speech heard"; speech engine busy/failed (`speech.py` MSG_BUSY/MSG_FAILED); cut engine busy (`LLMError` -> "The model service is busy; try again."); no captions (`needs_transcript` / transcript wait); empty prompt validation. |
| "Describe by voice…" (TV) | `UtubotMenu.describeByVoice` (`UtubotMenu.java:955`) -> `UtubotCutSpeechView` | `UtubotSpeechInput.describe` captures TV mic via `AudioCapture` (`AudioRecord`, 16 kHz mono PCM; sources `VOICE_RECOGNITION` then `DEFAULT` then `MIC`), 120 s cap and `DESCRIBE_END_SILENCE_MS=4000`; uploads WAV to `POST /v1/speech`; sheet shows editable transcript; Use calls `POST /v1/videos/{id}/cuts {"prompt"}`. | Reachable from cuts menu, which opens from video menu (`UtubotMenu.java:87`), player (`UtubotCutController.java:463`) and film details; transcript edit/re-record works. | No usable TV mic/permission (`ERROR_NO_MIC`: "This TV has no usable microphone; type the description."); silent recording (`ERROR_EMPTY`); speech busy/failed; silence gate ends early/no speech; no captions; engine busy; sheet cancels capture on detach/hidden. |
| Phone sheet voice (web UI) | `cuts.js` `micButton` on waiting cut sheet | `getUserMedia` + `MediaRecorder` -> multipart `POST /v1/speech` -> appends text to description box; Build sends prompt. | Works on the phone browser cut sheet; text editable before build. | Same speech failures; browser permission/no MediaRecorder; upload/network error. |

The native phone app has voice capture plumbing (`phone/.../voice/PromptRecorder.kt`, `UtubotApi.speech`)
but no cut-request UI/routes, so today its microphone is not wired to cuts.

There is no one-press entry from the player/video menu directly to voice: it is a row inside the cuts menu
("Describe by voice…"), and on TV "Describe on phone…" only opens a QR waiting sheet; phone voice lives on
the browser sheet. Emulator check: `adb` and AVDs `tv`, `tablet` exist on this host, but no emulator instance
was running at write time; checkpoint 1 runs these paths on the emulator with
`scripts/emulator_mock_backend.py`, including the failure cases, and records the result.

### 1.2 Current described-cut build

- A prompt is stored on `cut_requests.prompt`; `CutService._instruction` returns it as the task text
  (`cuts.py:3772`). `CutService._label` returns `row["prompt"]` for described cuts (`cuts.py:3802`), and
  `cut_document` stores it as `label[:80]` (`cuts.py:1411`). `cuts_model` uses `[llm.cuts]` (`cuts.py:107`).
- Quick path: one transcript-only model pass with `[llm.cuts]` (`CUT_SYSTEM`, no reasoning effort by
  default), `parse_cut_answer`, optional target from `parse_length_intent`, `finalize_parts`. There is no
  coordinator/brief, no tool choice, no check against the owner's words, and no semantic repair round
  (only format retry / length retry in watched path).
- Watched path (`watch/service.py`) does have scene descriptions via `[llm.cuts_vision]` and an editor
  pass on `[llm.cuts]`, but still no brief/coordinator, no result-vs-brief check, and picture is chosen by
  mode rather than by what the words need.
- "Your cuts" (`cuts.py` `own_cuts`, `rename_own_cut`) keys described cuts by `prompt_key` and keeps a
  name from the first words; it does not keep versions or follow-ups. A follow-up prompt today creates a
  separate description, not a version of the finished cut.

### 1.3 Failures and gaps to cover

- Nothing heard: speech empty/silence gate (`ERROR_EMPTY`, MSG_EMPTY) and TV `ERROR_NO_MIC`.
- Engine busy: speech MSG_BUSY; cut `LLMError` message; coordinator must say its own busy reason.
- No captions: `needs_transcript`, transcript wait, "This transcript has no timed speech to cut."
- No picture data: Quick ignores picture; Watched unavailable without `[llm.cuts_vision]`/Pillow or fails
  on download/describe and offers Quick. Coordinator choosing picture tool must handle absent picture with
  a plain reason and fall back to transcript when the brief allows it.
- Inbox today (`cuts.py:_finish` -> `inbox.add`) uses `KIND_CUT` with `title` = the video title and
  `label` = `doc["label"]`; for described cuts `_label` returns the prompt (`cuts.py:3802`) and
  `cut_document` truncates it to 80 chars (`cuts.py:1411`), so the label already carries the owner's
  description (truncated). Only the renamed own-cut name (`cut_names`) is unused and `title` is the video
  title; described cuts are not marked as "asked for on purpose" differently from presets.
- No coordinator engine setting, no measured default in `cutbench.py`, no follow-up versions.

## 2. Library survey (reuse, no new runtime dependency expected)

| Existing piece | What it gives | Use in this work |
|---|---|---|
| `llm.py` (`LLMTask`, `LLMClient`, `effective_model`, `chain`, `features.override_for`, `STUDIO_RECORDER`, session affinity, cost/time) | Per-task alias/provider/reasoning/max_tokens/fallback; feature override on model page; measured calls and studio recorder plumbing | New `[llm.cuts_director]` task/feature, coordinator calls with own model and reasoning; record quality/time |
| `studio.py` (`Studio`, `step`; `cuts.py:57` imports `Studio, step`) | Studio steps, call recording, run/cost/time attribution | Coordinator steps and measured coordinator calls |
| `config.py` (`FEATURE_KEYS`, `CutsConfig`, `LLMConfig._tag_features`, model settings catalog) | Role/tier task config, feature tagging, validation, settings page metadata | Add director role alias, default selection/report, validation |
| `cuts.py` (`CutEngine`, `build_units`, `serialize_units`, `parse_cut_answer`, `finalize_parts`, `cut_document`, `CutService`, cache keys, `_finish`, inbox) | Transcript units, cut document, cache, jobs, inbox | Brief/tool/build/check/repair pipeline, follow-up request chain, own-cut naming |
| `cutbench.py` (`BenchTranscript`, `BenchRequest`, scorer over `build_units`->model->`finalize_parts`) | Offline fixtures and quality/time measurement | Add described requests/fixtures and measure usual vs stronger engine; report quality and time |
| `watch/describe.py`, `watch/join.py`, `watch/service.py` | Scene descriptions/TDT, watched serialization, vision task | Picture tool and scene evidence for coordinator when picture needed |
| `speech.py`, `UtubotSpeechInput`, `AudioCapture`, `UtubotSilenceGate`, `UtubotCutSpeechView`, `UtubotCutQrView`, `cuts.js` mic | Speech upload, TV/phone recording, editable transcript, silence gate | One-press voice entry, correction by speaking more, phone/TV parity |
| `inbox.py` (`KIND_CUT`, `InboxService.add`) | Inbox result rows with `prompt_key`, `title`, `label` | Inbox item named by owner words / own-cut name |
| `phone/.../voice/PromptRecorder.kt`, `UtubotApi.speech`, `phone` app shell | Phone native microphone and `/v1/speech` | Phone app microphone path (parity with web/TV) |
| `prompts.py` (`PromptStore`, `own_cut_presets`) | Saved presets and own-cut presets | Keep presets separate from director role; version names |
| Pydantic/JSON/httpx already in backend | Validation and HTTP | Brief/question schemas; no new library needed unless a schema validator proves useful |

Extension parity: add a parity row in `ai/BROWSER_EXTENSION_PLAN.md` section 3 (custom cut by voice /
coordinator); until checkpoint 18 the extension side is the row, and the extension uses text description
in its Cut tab when it lands (it has no microphone UI per the existing `cut-speech` row).

## 3. Build checkpoints

1. **Emulator + baseline check**: run the three Describe paths on emulator with mock backend and record
   what works/fails (nothing heard, speech busy, no captions, no picture). Commit findings to DEVLOG/plan.
2. **Coordinator engine + brief/tools/build/check/repair** in `cuts.py`: add `[llm.cuts_director]` role
   config and model-page feature; described requests only run coordinator (presets unchanged); brief has
   keep/drop/target/order/picture_needed; tool choice transcript/scene; build via existing cut engine;
   check against brief and repair once; at most one optional question; failures plain. Add tests.
3. **Measured default in `cutbench.py`**: add described-request fixtures, run usual vs stronger engine,
   report quality/time, set documented default; tests for scorer/report.
4. **Follow-up versions + inbox naming**: link follow-up prompts to parent/version chain, keep every
   version, "shorter"/"keep the interview part" paths; Inbox item uses owner words/own-cut name as title
   and marks intentional request; tests.
5. **One-press voice from player and video menu + phone mic**: add direct player/menu entry, TV mic and
   phone (web + native app) recording, recognised text shown and corrected by saying more; failures
   surfaced; tests (Java unit + backend tests).
6. **Contract/docs + parity + verification**: update `ai/CONTRACT.md` endpoints/fields, extension parity
   row, DEVLOG; run `cd ai-backend && uv run pytest -q` and `sh scripts/check.sh --base origin/main
   --heavy`; emulator happy-path/failure checks.

## 4. Risks

- Stronger engine can be slower/busy; coordinator must fail gracefully and never silently change presets.
- Picture tool needs `[llm.cuts_vision]` and watched extra; absent picture must be handled without
  pretending to see it.
- Bench fixtures are invented; measurement must report both quality and time and be repeatable offline.
- Version chain must not overwrite older cuts; cache keys need version/parent identity.
- Voice correction flow must preserve the transcript box on TV/phone and never send before confirmation.
