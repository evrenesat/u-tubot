# Watch-along personas, voices, MCP and room profiles: owner plan

Status: draft, 1 December 2026. Nothing in this plan is built. It waits for your decisions below.
Record: UTB-651 (parts UTB-652 watch-along, UTB-653 voices, UTB-654 MCP, UTB-655 room profiles).
Detail for the people who build it: [WATCH_ALONG_PLAN.md](WATCH_ALONG_PLAN.md).
It builds on the companion plan v2 (approved 30 November, branch `plan/companion-v2`), on phone research
([#435](https://github.com/evrenesat/u-tubot/pull/435), [#436](https://github.com/evrenesat/u-tubot/pull/436))
and on the phone app (branch `phone-mic`).

## What you get

1. **A persona watches with you.** A persona is one saved set: a model, a system prompt, traits, a voice,
   a research allowance and a talkativeness level. You switch one on. It follows what the TV plays and
   learns the content only as far as you have watched. It never reads ahead, so it cannot spoil.
2. **It speaks only when it has something worth saying.** Each possible remark gets an interest score.
   A remark is spoken only above the threshold of the persona, after a pause since its last remark, and
   in a gap between spoken lines of the video. You say "quiet" or "more" at any time. A button does the same.
3. **It can research and fact-check while you watch.** It uses the research you already have, with sources.
   The remark is short. The full answer with sources waits on the phone in the session of that video.
4. **It speaks with a voice you choose.** First from the voices the server has. Later with a voice cloned
   from a sample. The persona speaks on the phone first, on the TV later.
5. **You change everything by voice.** "Make her more sarcastic." "Use the other model." "Speak less."
   Each thing you can do by voice you can also do by text. Text is the failsafe and is built first.
6. **One MCP server for the whole suite.** Any MCP client (your agents, Conduktor, a chat app) gets the
   same tools: personas, settings, research, the screen, playback, sessions, profiles. Each tool has its
   documentation built in.
7. **Room profiles.** One switch changes the profile on the phone and on the TV together. Guest mode keeps
   your profile active but stores the conversation as a guest's. It does not change your history or interests.
8. **u·tubot learns what each person likes.** Interests come from the watch history and the questions of
   one profile. The data stays on your server. You can read each line, hide it or delete it.

## How a persona watches

| It uses | Where that comes from today | Step |
|---|---|---|
| Screen state: video or film, position, paused | the TV already sends it (`POST /v1/device/screen`) | 1 |
| The spoken text up to your position | the transcript the server already has for a YouTube video | 1 |
| A picture of the frame now and then, described by a vision model | the frame route the server already has | 3 |
| Web research and fact-check | phone research (`POST /v1/me/research`) | 3 |

Limits you must know: a film has no transcript in this path today, so a persona hears nothing in a film
until a later step uses the film subtitles. A frame of a film works only near its start today.

## The first usable step (a few days)

You open u·tubot's phone page while a YouTube video plays on the TV. You press **Watch along** and pick
one of three ready personas, or you make your own in a form (text). The persona follows the transcript and
the screen state. When a remark passes its threshold, the phone speaks it with one of the eight voices the
server has now (English) and shows it as a line of text. **Quiet** and **More** are two buttons. Each
remark is kept in the session of that video. This step uses only the server and the phone page you already
have. It needs no new engine, no TV release and no cloning.

## Later steps

| Step | You get | Estimate |
|---|---|---|
| 0 | Measurements: time and cost of one persona minute; a comparison of cloning engines | 1 day, beside step 1 |
| 1 | **Watch along on the phone page: personas by form, built-in voices, Quiet and More** | 2 to 3 days |
| 2 | Changes by voice and by typed sentence, with confirmation and undo; the MCP server with documentation | 3 to 4 days |
| 3 | Frames and vision; research and fact-check while watching, inside the research allowance | 2 to 3 days |
| 4 | Voices: a categorized, searchable voice list; cloning from a sample; Turkish | 3 to 5 days, after step 0 |
| 5 | Room profiles: one switch for phone and TV; guest mode; who said what is stored | 3 to 4 days |
| 6 | Interests per profile, with a page to read, hide and delete them | 2 days |
| 7 | The persona speaks on the TV; the browser extension; automatic speaker recognition (research first) | not estimated |

The estimates are projections from earlier u·tubot work. They are not promises.

## Decisions

Decision 1 and decision 2 must be answered before step 1. The others can wait until their step.
Answer each with one letter.

### 1. What does "self-modify by voice" change?

- **A. Configuration changes apply at once after you confirm. Code changes become development tasks
  (recommended).** Configuration is: personas, voices, settings, profiles, the active session. The assistant
  says what it will change, you say "yes", and it is done. Each change is a new version, so "undo" works.
  A wish that needs new code ("add a button that...") is written as a task in Conduktor and built by the
  normal flow with tests and review. The running system never edits its own code.
- **B. Configuration changes apply without confirmation.** Faster. A wrong recognition changes a persona.
- **C. The assistant may also change code on the live system.** Not recommended: one bad sentence can break
  the TV app for everyone in the room, and no review or test protects you.

### 2. Which models may a persona use?

- **A. Each local model name of the model gateway. A cloud model only for a persona where you switch it on
  (recommended).** With a cloud persona, the subtitle text and its questions leave the house, inside the
  spend caps of the gateway. Pictures, voices, voice samples and profile data never leave. A cloud persona
  shows a cloud mark.
- **B. Local models only.** Most private. You cannot compare a persona on a large cloud model.
- **C. Each model, no mark, no switch.** Simplest. You cannot see what leaves the house.

### 3. Voice cloning

- **A. Cloning runs only on your machines. Your own voice needs one tap. The voice of another real person
  needs a recorded consent sentence from that person (recommended).** The consent is stored with the voice.
  A cloned voice is never sent to a cloud service and never offered to another account.
- **B. Cloning from each sample, no consent step.** Fast for experiments. A voice of a real person can be
  copied without a record that they agreed.
- **C. No cloning. Only the ready voices.** No risk. You lose the feature you asked for.

The engine is not your decision: step 0 measures XTTS-v2, F5-TTS and Chatterbox for cloning (also in
Turkish) and Kokoro for ready English voices, and the plan takes the one that is fast enough on your
machines with a licence that fits.

### 4. Where does the persona speak?

- **A. On the phone first. On the TV in step 7 (recommended).** The phone works now. The persona's voice is
  separate from the film sound, and you set its volume on the phone.
- **B. On the TV from the start.** One sound source. It needs a TV release and sound mixing first, so the
  first step arrives about one to two weeks later.
- **C. Text only, no voice, until cloning is ready.**

### 5. What is a profile?

- **A. A profile is a person inside your account. A room is your TV and the phones near it. One switch
  changes the active profile of the room (recommended).** No device is paired again. In step 5 the switch
  changes the persona, the conversation, the research sessions and the interests. Watch history and
  settings of the TV follow in a later step, after each stored table is checked.
- **B. A profile is a separate account, as users are today.** Clean separation now. Each switch needs a
  new sign-in or pairing on each device, so it is slow.

Guest mode is the same in both: your profile stays active, the room is marked "guest", and each sentence
and remark is stored for the guest. The fields for automatic recognition (a voice print per profile, a
confidence value, how the speaker was decided) are in the data from step 5. Recognition itself is step 7,
and it needs your consent per profile.

### 6. Interest profiles

- **A. On for each profile, never for a guest. Local only. Each interest shows why it is there, and you
  can hide or delete it. One button deletes all (recommended).** A persona may use the interests of the
  active profile to choose what is worth saying.
- **B. Off until a profile switches it on.**
- **C. No profiling.**

## What I need from you

| What | When |
|---|---|
| Answers to decisions 1 and 2 | before step 1 |
| Ten minutes with a YouTube video on the TV and the phone in your hand | end of step 1 |
| Answers to decisions 3 and 4 | before step 4 |
| A 30 second sample of your own voice, in English and in Turkish | step 4 |
| Answers to decisions 5 and 6 | before step 5 |
| A second person for ten minutes (profile switch and guest mode) | end of step 5 |

## Risks

- A persona that talks too much is worse than none. The defaults are careful: at most one remark in
  90 seconds, and a remark that is late is dropped, not spoken late.
- "Never over dialogue" depends on the timing of the transcript. Without timing (films today) a remark is
  shown as text and spoken only while the video is paused.
- The local model may be too slow for a remark to arrive in time. Step 0 measures this before step 1 is
  merged. A smaller model for the decision "is this worth saying" is the fallback.
- A persona minute costs engine time on machines that also make your cuts. The loop runs below
  interactive work and has a fixed budget per minute of video.
- The ready voices are English only. Turkish needs the engine of step 4.
- A cloned voice of a real person is sensitive. Decision 3 option A keeps a consent record and keeps the
  voice local.
- An MCP server is a new door into the system. Each tool call needs a token of a paired device or user,
  each change needs a confirmation, and each call is logged.
- Profiling stores more private data. It is local, readable and deletable from the first day it exists.
