# Director's cut evaluation and watch history: owner plan

Date: 2026-11-29. Research: [r23-cut-eval](https://github.com/evrenesat/conduktor/issues/376). Related: [r7-mac-vision-model](https://github.com/evrenesat/conduktor/issues/141), [u-tubot #355 cuts on local engines](https://github.com/evrenesat/u-tubot/issues/355). Agent plan: `/tmp/cut-eval-plan/agent-plan.md`.

## What you get

1. **A watch history on your server.** Each YouTube video, film and episode you play on the TV is recorded: title, when, how far. A web page shows the list. You can delete one item or all items.
2. **A label page.** You mark the scenes of a title on your phone: category (violence, sex, your own "cringe" category) and intensity 1 to 3. One title takes about 10 minutes.
3. **Nightly tests on your own engines.** The server makes cuts of titles from your history with different models, prompts and methods. It runs in quiet hours and stops when you watch something. No cloud credits are used.
4. **A report page.** For each variant: how much of the asked content was removed, how much unrelated content was removed by mistake, how exact the cut points are, how well the result plays as a story, and the engine time.
5. **A better default.** The best variant becomes the production default. The tests run again each week on new history.

## How the score works

- Your labels are the truth ("gold"). The score is arithmetic on time ranges, not an opinion of a model.
- A strong local model labels more titles with a written rule book ("silver"). Silver counts only for a category where it agrees with your gold labels.
- A different local model judges how well the cut plays. It does not know which variant made the cut.

## What you do

- Write 2 or 3 sentences for each category that you want.
- Label about 6 titles, one time. After that: a 3-minute check each month.

## Limits

- **Films have no pictures on the server.** A film is cut from its subtitles only, so a silent fight cannot be found. The report shows this limit as a number.
- **The first numbers are rough.** With 6 labelled titles the report says "no clear winner" when the difference is small.
- The first result needs no TV update: the server already knows the titles of your cuts and your film library.

## Decisions

1. **Send watch history to the server?** Today the public privacy text says that the app does not send watch history.
   Recommendation: yes, as a switch that is off by default and on for you. Incognito mode and "history paused" stop the recording. The privacy text is updated.
2. **How long is the history kept?**
   Recommendation: no time limit on your own server, with delete buttons and a "do not use for tests" mark per title. The test set must grow.
3. **When can the tests use the engines?**
   Recommendation: 01:00 to 07:00 (Amsterdam time), at most 2 engine hours each night, and a full stop when a TV plays or a cut is requested. The limit of 2 hours is corrected after [#355](https://github.com/evrenesat/u-tubot/issues/355) gives measured speeds.
4. **Who switches the default?**
   Recommendation: automatic. A variant becomes the default only when it is clearly better on your gold labels, lets no intensity-3 scene through, and is not slower than the limit. You get one notice with the numbers and a one-tap "go back".
