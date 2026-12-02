# Watch-along personas, voices, MCP and room profiles: owner plan

Status: draft, revision 2, 2 December 2026. Nothing in this plan is built. It waits for your decisions below.
Record: UTB-651 (parts UTB-652 watch-along, UTB-653 voices, UTB-654 MCP, UTB-655 room profiles).
Detail for the people who build it: [WATCH_ALONG_PLAN.md](WATCH_ALONG_PLAN.md).
It builds on the companion plan v2 (approved 30 November, branch `plan/companion-v2`), on phone research
([#435](https://github.com/evrenesat/u-tubot/pull/435), [#436](https://github.com/evrenesat/u-tubot/pull/436)),
on the picture analysis of Watched cuts and on the phone app (branch `phone-mic`).

## What you get

1. **A persona watches with you.** A persona is one saved set: a system prompt, traits, a voice, a research
   allowance, a talkativeness level, a watching depth and the models it uses. It knows the content only as
   far as you have watched. It never tells you something from later in the video.
2. **You set how closely it watches.** From *glance* (subtitles and one picture about every 30 seconds) to
   *next to me* (it sees each scene, with the picture analysis that Watched cuts already use). The setting is
   per persona, and one quick control changes it for now. Closer watching costs more engine time.
3. **Two ways to keep up, chosen automatically.** *Pre-watch:* when you start a video, the server works
   through the whole video in the background, in pieces. The persona is then ready with notes, key moments
   and planned remarks, and slow engines are enough. *Live:* it learns as the video plays and does no work
   ahead. This is quick only on an engine that remembers the earlier part of the prompt, so the plan measures
   that and picks the right way per engine. You can force one.
4. **It answers at once.** When you speak to it, its context is already filled. Nothing is fetched first.
5. **It speaks only when it has something worth saying**, after a pause since its last remark and in a gap
   between spoken lines. You say "quiet" or "more" at any time. A button does the same.
6. **It can research and fact-check**, with sources. The remark is short; the full answer waits on the phone.
7. **Each job has its own engine, and you switch it in one step.** Seeing, planning, talking, research,
   speech and listening each use a model name of their own, local first, with a cloud fallback where you
   allow it. A card shows time and cost for each, live. Watch-along runs behind your development work and
   inside a budget per hour, so your coding agents keep their speed.
8. **A voice you choose, later a cloned voice.** It speaks on the phone first, on the TV later.
9. **You change everything by voice, and by text as the failsafe.** One MCP server gives any MCP client
   the same tools, with built-in documentation.
10. **Room profiles and guest mode.** One switch changes the profile on phone and TV together. Guest mode
    keeps your profile active but stores the conversation as a guest's. u·tubot learns what each profile
    likes; the data is local, readable and deletable.

Limits you must know: a film has no transcript in this path today, so watch-along starts with YouTube.
At today's measured planning numbers *next to me* needs about 49 seconds of picture analysis for one minute
of video. So on your local engines it works as pre-watch, or live with a faster picture model.

## Version 1 (first usable, days): on the phone, for YouTube

| Step | You get | Estimate |
|---|---|---|
| 0 | Measurements: time per job and engine, whether each engine remembers prompts, a comparison of cloning engines | 1 day, beside step 1 |
| 1 | **Watch along on the phone page.** Three ready personas and a form for your own. Live watching from subtitles and one picture at the glance interval (you set the interval, or pictures off). Remarks in a server voice (English), Quiet and More, a box to ask the persona. The Engines card with live time and cost, the budget per hour | 3 to 4 days |
| 2 | **Pre-watch, simple form.** The whole transcript and, where a Watched cut already analysed the video, its scene descriptions, digested in the background. Automatic choice between pre-watch and live. Research and fact-check remarks | 2 to 3 days |

Version 1 needs no TV release, no new engine and no cloning.

## Version 2: it really watches, plans, and becomes yours

| Step | You get | Estimate |
|---|---|---|
| 3 | *Follow* and *next to me*: scene-by-scene pictures from the Watched pipeline at lower cost, live and pre-watch | 3 to 4 days |
| 4 | Planned remarks on a timeline (never ahead of your position); prompt-memory measured and tuned per engine | 3 days |
| 5 | Voices: a categorized, searchable list; cloning from a sample; Turkish | 3 to 5 days |
| 6 | Changes by voice or a typed sentence, with confirmation and undo; the MCP server with documentation | 3 to 4 days |
| 7 | Room profiles: one switch for phone and TV; guest mode; who said what is stored | 3 to 4 days |

## Later

Interests per profile with a page to read, hide and delete them. The persona speaks on the TV. The browser
extension. Films. Automatic speaker recognition (research first).

The estimates are projections from earlier u·tubot work. They are not promises.

## Decisions

Decisions 1 and 2 are needed before step 1. The others can wait until their step. Answer each with one letter.

### 1. What does "self-modify by voice" change?

- **A. Configuration changes apply at once after you confirm. Code changes become development tasks
  (recommended).** Configuration is: personas, voices, engines per job, settings, profiles, the session. Each
  change is a new version, so "undo" works. A wish that needs new code becomes a task in Conduktor and is
  built with tests and review. The running system never edits its own code.
- **B. Configuration changes apply without confirmation.** Faster. A wrong recognition changes a persona.
- **C. The assistant may also change code on the live system.** Not recommended: no review, no test.

### 2. Which engines may each job use?

- **A. Local first for each job. A cloud fallback is a switch per job, off at the start (recommended).**
  You can switch it on for talking, planning and research (subtitle text and questions leave the house,
  inside the spend caps) and, apart from that, for pictures. A job on a cloud engine shows a cloud mark.
  Voice samples and profile data never leave. A busy local engine never causes a cloud call by itself.
- **B. Local engines only.** Most private. *Next to me* live stays out of reach until a local picture model
  is fast enough.
- **C. Each engine for each job, no mark, no switch.** Simplest. You cannot see what leaves the house.

### 3. Voice cloning

- **A. Cloning runs only on your machines. Your own voice needs one tap. Another real person's voice needs
  a recorded consent sentence from that person, stored with the voice (recommended).**
- **B. Cloning from each sample, no consent step.**
- **C. No cloning. Only the ready voices.**

The engine is not your decision: step 0 measures XTTS-v2, F5-TTS and Chatterbox for cloning (also in
Turkish) and Kokoro for ready English voices, and takes the one that is fast enough with a licence that fits.

### 4. Where does the persona speak?

- **A. On the phone first, on the TV later (recommended).** Works now; its volume is separate from the film.
- **B. On the TV from the start.** Needs a TV release and sound mixing; version 1 arrives one to two weeks later.
- **C. Text only until cloning is ready.**

### 5. What is a profile?

- **A. A person inside your account. A room is your TV and the phones near it. One switch changes the
  room's active profile (recommended).** No device is paired again. Watch history and TV settings follow
  in a later step, after each stored table is checked.
- **B. A separate account, as users are today.** Clean separation. Each switch needs a new sign-in per device.

Guest mode is the same in both. The fields for automatic recognition (a voice print per profile, a
confidence value, how the speaker was decided) are in the data from step 7. Recognition itself comes later
and needs consent per profile.

### 6. Interest profiles

- **A. On for each profile, never for a guest. Local only. Each interest shows why it is there; you can
  hide or delete it; one button deletes all (recommended).**
- **B. Off until a profile switches it on.**
- **C. No profiling.**

## What I need from you

| What | When |
|---|---|
| Answers to decisions 1 and 2 | before step 1 |
| Ten minutes with a YouTube video on the TV and the phone in your hand | end of step 1 and of step 2 |
| A yes for the model gateway changes (a name per job, a separate budget for watch-along) | step 1 |
| Answers to decisions 3 and 4; a 30 second sample of your voice in English and Turkish | before step 5 |
| Answer to decision 5; a second person for ten minutes | step 7 |
| Answer to decision 6 | before interests |

## Risks

- Your local engines may not remember prompts, or lose that memory when a coding agent uses the same
  engine. Then live is slow and the plan uses pre-watch. Step 0 measures this.
- Watch-along shares engines with development work. It runs behind that work, with a budget per hour, and
  watches less closely by itself when the engines are busy. The model gateway has no priority between
  clients today; that gap is filed as its own task.
- Pre-watch costs engine time for a video you may leave after a minute. It works only a little ahead of
  you at first and takes the rest when you stay.
- A persona that talks too much is worse than none: at most one remark in 90 seconds, and a late remark is
  dropped, not spoken late.
- "Never over dialogue" depends on subtitle timing. Without timing a remark is shown as text.
- The ready voices are English only. Turkish needs step 5.
- A cloned voice of a real person is sensitive: consent record, local only.
- An MCP server is a new door: tokens, a confirmation for each change, a log of each call.
- More private data is stored (what you watched, said and like). It is local, readable and deletable.
