# UTB-1213 refine: #177 "Voice comments with AI rephrasing" (outcome d, parked)

Refined 2026-12-18 per playbooks/refine.md, outcome (d): a real owner decision is
missing. One decision card posted to the owner; the issue stays open and untouched
(no Expected section, no tier label) until the answer.

## What the issue asks

Owner request 2026-11-26: reuse the #176 speech input component to add comments by
voice; an AI pass rewrites the quick spoken entry into a proper short entry
following the owner's own system prompt (editable like other prompt sets). The
stated precondition "come back to this after the voice custom cut ships" is met:
#176 closed 2026-11-27.

## What the code says (checked on this branch, c1368e2e2)

- The TV reads comments and likes them: `CommentsController`
  (common/src/main/java/com/liskovsoft/smartyoutubetv2/common/app/models/playback/
  controllers/CommentsController.java) opens the comments dialog through
  `CommentsService.getCommentsObserve` and `toggleLikeObserve`.
- Nothing can post a comment: `CommentsService` (sibling repo MediaServiceCore,
  mediaserviceinterfaces) has only get / toggleLike / toggleDislike; youtubeapi's
  `YouTubeCommentsService` and `CommentsServiceInt` have no insert; the app has no
  comment composer; the backend has no comment route
  (ai-backend/src/utubot/app.py).
- The speech input component the issue reuses exists and ships: `UtubotSpeechInput`,
  `UtubotCutSpeechView`, `AudioCapture` (common/.../utubot) and `POST /v1/speech`.
- The prompt-set mechanism the issue leans on exists: `prompts.py` prompt sets,
  editable in the web UI (Prompts page), with import/validate routes.
- The voice plan settles only the transport: ai/VOICE_CONTROL_PLAN.md — "#177
  (voice comments) stays in the backlog and reuses `POST /v1/speech`, not the
  live path."

## Why a card and not an Expected section

The rephrased entry has no destination. "A YouTube comment on the watched video"
needs a comment-posting API built first in the pinned sibling repo, an
authenticated session (TV sign-in), and it is a public action on the owner's
account; "a private note kept with the video" is a different, smaller feature with
no public action. No owner rule settles which the request meant (the voice plan
names only the transport), and a wrong guess changes what the issue delivers. So:
one decision card, issue parked.

## The decision card (posted to the owner)

Where should the rephrased voice entry go?

- A YouTube comment on the watched video (recommended): needs a new
  comment-posting API in the pinned sibling repo, then posts publicly as the owner.
- A private note kept with the video: no public action; stored in app and backend,
  seen there later.
- Drop the idea: the issue closes; the voice input stays useful for cut
  descriptions.

## Status

#177 stays open with its `backlog` label until the answer. When answered: refine
per (a)-(c) with the answer applied and close the loop.