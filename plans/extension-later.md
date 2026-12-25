# u·tubot in Firefox: the releases after release 1

Written 23 Dec 2026. Order as the owner gave it: R2 director's cut on the computer, R3 summaries on the phone, R4 director's
cut on the phone. Each release gets its own plan (owner part + agent part) when it starts; this file fixes the direction.

Shorthand used once: DF = Firefox on the computer, MF = Firefox for Android.

---

## R2: director's cut on the computer

What he gets: on a video page the panel gains a "Cut" part. A ready cut is offered ("Director's cut ready: …, Apply"), a chosen
cut skips its parts while the video plays, a toast says "Skipped 0:48" with Back, and he can ask for a cut (preset or a typed
description; the model choice of the TV). The background plumbing exists already (`cuts.list`, `cuts.request`, `cuts.follow`,
the model list, the session id); the skipper is the old plan's decision 13 (one armed timer for the next skipped part, re-armed
on play, seek and speed change; a user seek into a skipped part wins).

### Sponsor segments: live beside SponsorBlock, or do it ourselves?

| | A. Live beside the SponsorBlock extension | B. u·tubot skips sponsor segments itself |
|---|---|---|
| How | Both extensions move `video.currentTime` on their own. We add three rules so they do not fight (below). | The extension, or better the server, asks the SponsorBlock API (`/api/skipSegments/<first 4 hex of sha256(video id)>`, the privacy-friendly form) and merges those ranges into the cut's skip list, as the TV does. |
| His settings | His existing SponsorBlock choices (categories, mute or skip, per channel) keep working unchanged. | A second set of category switches to build and keep in step with what he set in SponsorBlock. |
| Work | Small: the three rules and tests with a fake "other extension" script in the fixture. | Medium: a server route with a cache (so the TV could share it), a contract change, parity for the TV, settings UI, the skip-notice UI. |
| Risks | We depend on how another extension behaves; it can change. | The database licence is CC BY-NC-SA 4.0 with attribution; the public API asks clients to cache and not hammer it; one more outside service in a pipeline that must also run without cloud. |
| Without SponsorBlock installed | Sponsors are not skipped unless the cut itself removed them (the removal presets usually do: "plugs"). | Works alone. |
| Phone (R4) | SponsorBlock exists for Firefox for Android too, so the same answer holds. | Same code works there. |

The three rules for A:

1. **A jump we did not make is not always the user.** Today's rule says "any seek that is not ours is the user's and wins: the
   part plays". A SponsorBlock jump that lands inside one of our skipped parts would then play that part. New rule: a seek counts
   as the user's only when a key press or pointer event on the page happened in the second before it; any other foreign seek that
   lands inside a skipped part is followed by our own jump to that part's end.
2. **No ping-pong.** After our jump, if the position moves back into the same part within 2 s without user input, we stop skipping
   that part for this playback and show nothing. One loop guard, tested.
3. **One notice at a time.** Our toast waits 300 ms and is not shown when the player already carries another extension's skip
   notice at that moment (detected by "a foreign element appeared over the player in the last 300 ms", not by SponsorBlock's
   class names, which are theirs to change).

**Recommendation: A in R2.** He already runs SponsorBlock and tuned it; A costs a fraction of B, adds no outside service and no
second settings page, and the cut's own removal presets already take most sponsor reads out. B is kept as a later option with a
clear trigger: he wants one extension instead of two, or the phone turns out to need it. If B is built, the request goes through
the server (one cached route for TV and extension), not from the browser.

R2 also needs, from the old plan: the main-video rule (never a hover preview), the ad guard (no skipping while an ad plays), the
length guard (cut built for another length is refused with the message), the end-of-video rule. Failure walk for R2: cut build
failed, cut slow, no transcript, navigation mid-request, ad in progress, SponsorBlock present and absent, video length changed.

---

## R3: summaries on the phone (Firefox for Android)

### What Firefox for Android allows (checked 23 Dec, Mozilla Extension Workshop, "Differences between desktop and Android extensions")

- Content scripts, `storage`, `permissions`, `runtime` messaging and most of `tabs` work. Touch and pointer events reach content
  scripts like any page script.
- The toolbar button does not exist: the extension's button is an entry in **menu → Extensions**, and the popup opens as an
  overlay over the page. That is three taps and hidden: fine as a fallback, not as the way in.
- **Not available:** context menus (`menus`), keyboard shortcuts (`commands`), the sidebar, `windows`, native messaging. An
  extension **cannot register in Android's share sheet**; only Firefox itself is a share target.
- Android may stop an idle extension process; the background must be an event page (ours is) and keep no state in memory (ours
  does not).
- Open and to be proven first (the old plan's checkpoint 10, the gate of R3): Manifest V3 behaviour on Android; a 20 s long
  poll surviving; plain http to a private server with HTTPS-only mode; installing an unlisted signed file (hidden menu: Settings,
  About Firefox, five taps on the logo, "Install extension from file") and **whether such an install updates itself from
  `update_url` on Android**. If it does not, the choice is a store listing (public, his yes needed) or manual updates.
- Page facts for `m.youtube.com` (to be confirmed on his phone, no test opens YouTube): the player is a fixed block at the top in
  portrait; double-tap on the player seeks, a long press plays at 2x, a swipe down minimises; Android's own back gesture owns the
  left and right screen edges; Firefox's toolbar hides on scroll; in landscape the video goes fullscreen and anything of ours
  must move into the fullscreen element to stay visible.

### Three designs

Width of the drawings: a phone in portrait.

#### Option 1: the glance strip (my pick)

One thin line that we put **between the player and the video title**. The line is the button and, after the tap, the line *is*
the answer: it shows the first line of the short summary ("→ No, it only works on …"). A tap on the line, or a swipe up on it,
opens a bottom sheet with the full short summary, the long Summary and the prompt list. The sheet has two stops (half, full) and
closes by swipe down or Back.

```
┌──────────────────────────────────────┐   ┌──────────────────────────────────────┐
│ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │   │ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │
│ ▓▓▓▓▓▓▓▓▓▓▓▓  video  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │   │ ▓▓▓▓▓▓▓▓▓▓▓▓  video  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │
│ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │   │ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │
├──────────────────────────────────────┤   ├──────────────────────────────────────┤
│ u·  Summarize                      ⌃ │   │ u·  → No: it only works on Pixel   ⌃ │
├──────────────────────────────────────┤   ├──────────────────────────────────────┤
│ I tried the new camera trick so      │   │ I tried the new camera trick so      │
│ you don't have to                    │   │ you don't have to                    │
│ Channel · 1.2M views · 2 days ago    │   │ Channel · 1.2M views · 2 days ago    │
│ [Subscribe]   Like 12K  Share  …     │   │ [Subscribe]   Like 12K  Share  …     │
│ ──────────────────────────────────── │   │ ──────────────────────────────────── │
│ Up next                              │   │ Up next                              │
│ ▒▒▒▒▒▒  Another video title          │   │ ▒▒▒▒▒▒  Another video title          │
└──────────────────────────────────────┘   └──────────────────────────────────────┘
        before the tap                              after the tap

┌──────────────────────────────────────┐
│ ▓▓▓▓▓▓▓▓▓▓▓▓  video  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │   the video keeps playing above the sheet
├──────────────────────────────────────┤
│              ━━━━━                   │   drag: half / full / closed
│ u·tubot                          ✕   │
│ → No: it only works on Pixel 9.      │   short summary
│ The trick is a hidden setting…       │
│ ──────────────────────────────────── │
│ Summary                              │
│ (TL;DR) (Takeaways) (Worth it?) ›    │   prompt list, scrolls sideways
│ The video tests the claim on three   │
│ phones. On the Pixel 9 it works…     │
│                                      │
│ TL;DR · Source: YouTube captions     │
└──────────────────────────────────────┘
        the sheet (half stop)
```

- How it works technically: a content script on `m.youtube.com` inserts one host element (closed shadow root) after the player
  container; the site layer finds that place and puts it back when the page redraws (the same rule as the desktop panel). Tap =
  `click`; swipe = `pointerdown`/`pointermove`/`pointerup` on **our own** element with `touch-action: none` on the strip and the
  sheet's handle, so the page's scroll and Android's edge gestures are never touched. The sheet is a fixed element sized with
  `visualViewport` (so the hiding Firefox toolbar and the keyboard do not cut it) and padded with `env(safe-area-inset-bottom)`.
- Why this one: it is in his thumb's reach, it is visible without being in the way (one line, 36 px), it needs no hidden gesture
  to discover, it does not fight YouTube's player gestures, and the result itself replaces the button: the answer to a clickbait
  title is readable without opening anything. That is the part no toolbar button gives.
- Limits: it is in the page, so a YouTube redesign can move it (fallback: Option 2's bubble appears instead, by itself); it is not
  visible in fullscreen landscape (the bubble covers that).

#### Option 2: the docking bubble

A small round u·tubot button that floats over the page, snapped to the right edge under the player. Drag moves it along the
edge; it remembers its place. Tap = Summarize; while the server works, a ring around it fills; when the summary is ready it
shows a dot and a tap opens the same sheet as Option 1. It fades to a thin tab after 3 s without touch and moves into the
fullscreen element in landscape.

```
┌──────────────────────────────────────┐   ┌──────────────────────────────────────┐
│ ▓▓▓▓▓▓▓▓▓▓▓▓  video  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │   │ ▓▓▓▓▓▓▓▓▓▓▓▓  video  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │
│ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │   │ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ │
├──────────────────────────────────────┤   ├──────────────────────────────────────┤
│ I tried the new camera trick so      │   │ I tried the new camera trick so      │
│ you don't have to               ╭──╮ │   │ you don't have to                  ┃ │
│ Channel · 1.2M views            │u·│ │   │ Channel · 1.2M views               ┃ │
│ [Subscribe]   Like 12K  Share   ╰──╯ │   │ [Subscribe]   Like 12K  Share        │
│ ──────────────────────────────────── │   │ ──────────────────────────────────── │
│ Up next                              │   │ Up next                              │
│ ▒▒▒▒▒▒  Another video title          │   │ ▒▒▒▒▒▒  Another video title          │
└──────────────────────────────────────┘   └──────────────────────────────────────┘
     bubble (ring fills while working)          after 3 s: a thin tab on the edge
```

- How it works technically: a `position: fixed` host element with pointer events for drag (`setPointerCapture`), snapped 12 px
  inside the screen edge because Android's back gesture owns the last few millimetres; on `fullscreenchange` the host is moved
  into `document.fullscreenElement`. Place and "tab or bubble" are kept in `storage.local` through the background.
- Good: works on every page shape and in fullscreen, needs no knowledge of YouTube's layout at all. Bad: it covers page content
  (the Share row in the drawing), floating bubbles get in the way of scrolling thumbs, and it shows nothing until tapped.

#### Option 3: share a video to Firefox and the summary opens by itself

For videos he meets outside Firefox (the YouTube app, a chat): Share → Firefox. Firefox opens the video page in a new tab and
u·tubot opens the sheet with the summary at once, no tap in the page.

```
 YouTube app: Share ──▶ ┌───────────────┐ ──▶ ┌──────────────────────────────────────┐
                        │ Share with    │     │ ▓▓▓▓▓▓▓▓▓▓▓  video (paused) ▓▓▓▓▓▓▓▓ │
                        │ ◉ Firefox     │     ├──────────────────────────────────────┤
                        │ ○ Messages    │     │              ━━━━━                   │
                        │ ○ Copy link   │     │ u·tubot                          ✕   │
                        └───────────────┘     │ → No: it only works on Pixel 9.      │
                                              │ The trick is a hidden setting…       │
                                              │ Summary  (TL;DR) (Takeaways) ›       │
                                              │ The video tests the claim on three…  │
                                              └──────────────────────────────────────┘
```

- How it works technically: an extension cannot be a share target, and it cannot see that a tab came from a share. So this is a
  rule in the content script: a watch page that is the first entry of its tab (`history.length === 1`), has no referrer and
  became visible within 2 s of loading is treated as "opened from outside", and the sheet opens and asks (switch in the
  settings, off by default). The server's phone page already is a real share target (contract addendum of 21 Nov); that stays
  the way for people without Firefox.
- Good: zero UI in the page, and it turns the YouTube app into a front end for u·tubot. Bad: the rule is a guess that also
  fires for a link opened from another app or a bookmark; "Open links in apps" must be off in Firefox or the YouTube app takes
  the link back; it does nothing for videos he already has open in Firefox. It is an addition, not the main way in.

#### Looked at and dropped

- **Long press on the player:** YouTube uses it (2x speed), and long press on text opens Android's selection menu.
- **Swipe from the screen edge:** the left and right edges belong to Android's back gesture, the bottom edge to the home gesture
  and Firefox's toolbar, the top to pull-to-refresh.
- **Gesture on the title (double tap, pull):** a tap there expands YouTube's description; nothing tells him the gesture exists.
- **The Extensions menu popup:** kept as the fallback that always works, but three taps deep.

### My pick

**Option 1 as the way in, with the bubble of Option 2 only where the strip cannot be** (fullscreen landscape, or when the strip's
place is not found), and Option 3 as a small extra switch once 1 works. One sheet serves all three.

R3 plan outline: (1) the Android gate (old checkpoint 10) on an emulator and his phone, including the install and update
question; (2) the site layer for `m.youtube.com` with a fixture; (3) strip and sheet; (4) the same failure walk as R1 at phone
width; (5) screenshots at 360 and 412 wide, light and dark, before and after; (6) release on the phone through `phone-install`'s
sibling for Firefox, or the store listing if `update_url` does not work on Android.

---

## R4: director's cut on the phone

- The skipper of R2 on the mobile site's video element. New facts to prove on his phone: the element reports no duration until
  it has loaded; Firefox slows timers in a background tab and when the screen is off, so the armed timer is backed by
  `timeupdate` (already the old plan's safety net); the 2x long press changes `playbackRate` (the timer is re-armed on
  `ratechange`); fullscreen and picture-in-picture keep the same video element, so skipping goes on.
- UI: the sheet of R3 gains the "Cut" part; the skip toast is a line at the bottom of the player with Back, moved into the
  fullscreen element in landscape. The glance strip shows "Director's cut ready · Apply" when one exists.
- SponsorBlock: the same three rules as R2 (it exists for Firefox for Android). If he wants one extension on the phone, this is
  the point where option B of R2 is built, through the server.
- Depends on R2 (skipper, cut UI) and R3 (site layer, sheet, the Android gate).

---

## After R4, in the old plan's order

Marks and hiding on cards, the AI answer, HQ captions, the Processed list, then Chrome, Edge and Brave. The old plan
(`ai/BROWSER_EXTENSION_PLAN.md`) stays the reference for those; its release wiring (sections 9 and 12) is replaced by R1's.
