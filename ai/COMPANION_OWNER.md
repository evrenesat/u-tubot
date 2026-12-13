# Smart-TV companion, plan v2: owner plan

Status: draft, 30 November 2026. Nothing in this plan is built. It waits for your decisions below.
Record: UTB-517. Epic: [#189](https://github.com/evrenesat/u-tubot/issues/189).
Detail for the people who build it: [COMPANION_PLAN.md](COMPANION_PLAN.md).
Plan v1 (26 November): [VOICE_CONTROL_PLAN.md](VOICE_CONTROL_PLAN.md). Plan v2 keeps v1 and adds to it.

## What you get

1. **First step:** you open u·tubot's page on your phone and press **What am I seeing?**
   The TV shows "Looking…" and then a short answer card. The phone shows the same answer.
   The answer uses what the TV shows at that moment: the video and its position, or the search text and the results
   on screen, and what you watched recently.
2. **You can ask anything about it.** "Who directed this?", "Which of these did I watch?", "Is this worth my time?"
   You type or dictate on the phone. Fewer words are enough, because the TV's screen is sent with the question.
3. **Every request is a task that cannot get lost.** A task is saved on the server before anything else happens.
   If the phone sleeps, the TV is off, or the server restarts, the task continues and the answer waits for you.
   You always see its state: queued, working, needs your answer, done, or failed with a reason.
4. **Skills.** A skill is a named kind of task: "What am I seeing?", "Ask about this", "Research", "Find something
   to watch". There is also one general skill for everything else. All skills report in the same way.
5. **Results pop up where you are.** An answer is formatted text with pictures, sources and buttons. On the TV it
   appears as a banner at the top while you watch, as a half-screen side panel, or full screen. The phone gets it
   too, with Preview and Open. You choose the style per skill, as your general default, or for one request.
   Subtitles are never covered: the result stays clear of them or moves them.
6. **Later steps:** you talk instead of pressing (plan v1), a real phone app, and robot mode with a wake word
   (R2T4 merged into the u·tubot phone app).
7. **It stays private.** Screen context and microphones are off until you switch them on for each device.
   The TV shows a symbol each time it shares its screen. Models run on your own machines. Nothing goes to Google.

## What plan v2 changes in plan v1

- Plan v1 built a live channel for instant commands ("pause", "next part"). That part is correct and stays.
  A live command is sent once and expires after 10 seconds. A late "pause" must never fire.
- Plan v1 had no durable tasks and no screen context beyond the video in focus. Plan v2 adds both.
- So there are two lanes. **Live lane:** instant commands and sound, fast, not stored (plan v1, the Go live server).
  **Task lane:** everything that takes longer than a second or must not get lost (this plan).
- The first step of plan v2 needs only the server you already run. It does not wait for the live server,
  which is built but not deployed yet ([evreniops#250](https://github.com/evrenesat/evreniops/issues/250)).

## One fact you should know

You said "we use protocol buffers". In u·tubot today that is not true. All u·tubot messages are JSON, described in
`ai/CONTRACT.md`. Only R2T4 has protocol buffer files. Decision 2 asks how you want this.

## Decisions

Decision 1 and decision 2 must be answered before work starts. The others can be taken as recommended and changed later.

### 1. How do messages travel between phone, server and TV?

All three options give delivery with acknowledgement and retry. The difference is how much we must run and maintain.

- **A. A task table on our server, plus a message list that each device reads from its own position (recommended).**
  Why: a task must be stored in our database in any case (state, result, history, deletion). A separate message
  broker would be a second place that holds the truth, and the two can disagree. This option adds no new service.
  It works from the phone's browser, the TV app and the extension with plain web requests. It is the same pattern
  Conduktor uses. The cost: we write and test the delivery rules ourselves (about 400 lines and a fault test set).
- **B. NATS JetStream.** A proven broker with stored streams and replay. One more service to run, to back up and to
  secure. Every client needs a NATS library, also the TV app and the phone page.
- **C. MQTT (Mosquitto).** Proven for small devices, keeps messages for an offline device. Same costs as B. It also
  loses queued messages if it crashes between two saves, unless tuned.
- **D. Wait and measure.** Build A now with the message format kept independent of the transport, and review B and C
  only if A shows a real limit. This is A with a written review date.

### 2. Message format

- **A. Define every message once in protocol buffer files. Send them as JSON for now (recommended).**
  Why: one definition for the TV, the phone, the server and the live server. The phone page and the TV app can read
  JSON today without new libraries. Binary sending can be switched on later without changing the definitions.
- **B. Protocol buffers in binary form everywhere, now.** Smaller messages. Needs a code generator in four builds
  and a library in the phone page, which today has no build step.
- **C. Keep hand-written JSON as today.** No new tool. The four programs can drift apart.

### 3. What may the TV share as "screen context"?

- **A. Only what u·tubot itself shows: the screen, the item in focus, the search text, the results on screen,
  playback position, and your recent u·tubot history (recommended first).** No new Android permission.
- **B. A plus a picture of the current video frame.** Needed for "who is this?" and "what is that object?".
  A test on your TCL must first show that the app can take the picture. The plan includes this as a later step.
- **C. B plus other apps on the TV (title of what Netflix or another app plays).** Needs a special Android
  permission that you grant once on your own TV. Research first, no promise.
- **D. The phone camera looks at the TV (R2T4's method).** Works for every app, lower quality. Only in robot mode.

### 4. How long is context kept?

- **A. A screen snapshot is kept with its task for 30 days, then deleted. You can set 0, 7 or 30 days and delete
  any task (recommended).** Same rule as the voice history of plan v1. With 0 the snapshot is deleted when the
  answer is ready.
- **B. Never store snapshots, only the answer.** Most private. You cannot check later why an answer was wrong.
- **C. Keep everything.** Useful for a long personal memory. More data to protect.

### 5. Order of work

- **A. Task lane first, then join the live lane (recommended).** You get "What am I seeing?" after one step.
  Voice follows on the same base.
- **B. Finish plan v1 first (voice commands), then tasks.** "Pause" by voice arrives sooner. Tasks and screen
  context arrive about two weeks later.

### 6. Which models answer?

- **A. Local models only, through the model gateway names `coder` (text) and the vision name already used for
  Watched cuts (recommended).** Measured on 26 November: `coder` answers a short request in about 3 seconds.
- **B. A plus a cloud model as fallback for research only.** The question and page texts leave the house. Screen
  snapshots never do.

### 7. R2T4

- **A. Follow plan v1: copy R2T4's Android app into `phone/` as the u·tubot phone app with two modes, classic and
  robot. In plan v2 the phone app uses the same task lane as the TV. The R2T4 repository becomes an archive
  (recommended).** You already said yes to this on 26 November. Plan v2 only adds the task lane and the camera
  as one more context source.
- **B. Keep R2T4 a separate app.** Two apps to pair, sign and release.

### 8. How does the phone get notified when the page is closed?

A phone browser can only receive a notification with the page closed through a push service of Google or Mozilla.

- **A. Inside the open page now; real notifications from the u·tubot phone app, over our own connection
  (recommended).** Nothing passes a vendor's server. Real notifications arrive with the phone app (step 8).
- **B. Browser push now.** Works with the installed page at once. The message is encrypted, but Google or Mozilla
  see that your server sent you something and when.
- **C. A self-hosted notification app (ntfy).** No vendor, works now. One more service and one more app.

### 9. Default way to show a result on the TV

Every value can be changed later in the settings, per skill and for one request.

- **A. While something plays: a top banner, which one key opens into a side panel. When nothing plays: a side panel
  for long answers and a banner for short ones (recommended).** The video is never stopped by a result.
- **B. Always a side panel.** Long answers are readable at once. Covers half of the picture.
- **C. Always full screen, playback pauses.** Best reading. Interrupts what you watch.
- **D. Nothing on the TV, only the Inbox and the phone.**

For the side panel, the recommended start is to draw it over the picture. Shrinking or cropping the picture beside
the panel is a setting, offered only on a TV where the test in step 3b shows it runs smoothly.

## What I need from you

| What | When |
|---|---|
| Answers to decisions 1 and 2 | before step 1 |
| Answers to decisions 8 and 9 | before step 3b |
| Ten minutes at the TV to try "What am I seeing?" | end of step 1 |
| A yes to run one read-only test on your TCL TV (can the app take a picture of the video frame?) | before step 4 |
| The live server deployed ([evreniops#250](https://github.com/evrenesat/evreniops/issues/250)) | before step 6 |
| A phone for the app, an old phone for robot mode | steps 8 and 9 |

## Steps

Each step is one pull request and ends with a test that proves it.

| Step | You get | Estimate |
|---|---|---|
| 0 | Research on screen context: what the TV can capture, written down with evidence | half a day, runs beside step 1 |
| 1 | **"What am I seeing?" from the phone page, answer on the TV and the phone** | 1 to 2 days |
| 2 | Proof that tasks survive a restart, an offline TV and a double send; a Tasks page | 1 day |
| 3 | "Ask about this" and the general skill; dictation on the phone page; questions back to you with up to 4 choices | 1 to 2 days |
| 3b | Results shown as formatted text with pictures: banner, side panel, full screen; the settings; the phone viewer and notice | 2 days |
| 4 | The picture of the frame as context ("who is this?"), if the TV test passes | 1 to 2 days |
| 5 | Research (shown with step 3b's pop-up) and "Find something to watch" as skills (needs research mode, [#161](https://github.com/evrenesat/u-tubot/issues/161)) | after #161 |
| 6 to 9 | Voice: the live lane joined, speech starts tasks, the phone app, robot mode with wake word | plan v1's estimate: 2 to 3 weeks |
| 10 to 11 | The browser extension, the privacy check, your evening test | 2 to 3 days |

The estimates are projections from earlier u·tubot work. They are not promises.

## Risks

- The local text model needs about 3 seconds, sometimes more when the machine is busy. The TV shows "Looking…"
  at once, so you never see a blank screen.
- The TV may not be able to take a picture of the video frame. Then "who is this?" answers from the cast list and
  the subtitles only, or uses the phone camera.
- We write the delivery rules ourselves. A fault test set (step 2) must pass in every later pull request.
- Shrinking or cropping the picture beside a side panel may not run smoothly on your TV. Then the panel is drawn
  over the picture, which always works.
- More private data is stored than today (what was on screen). The retention setting and the delete button exist
  from step 1.
