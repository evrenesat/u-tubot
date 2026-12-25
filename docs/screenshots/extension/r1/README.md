# The pictures of release 1

Every picture here is one scene of the extension, drawn by `sh extension/scripts/e2e.sh --shots test_shots.py`
(`extension/tests/e2e/test_shots.py`) in the pinned headless Firefox against the stand-in fixture page and the mock
backend; no picture contacts YouTube. The watch-page scenes pin their palette through the fixture (`?dark=1`) and their
width through the window; the state scenes feed one plain view state of `src/content/ui/view.js` through the test-only
hook, so a scene is data and nothing else. Regenerate them all with the command above; this table names every scene it
writes.

| Scene | What it shows | Light | Dark |
|---|---|---|---|
| before | the watch page as YouTube shows it with the extension off: no u·tubot element in the page | [1440×900](before-1440-light.png) · [1100×800](before-1100-light.png) | [1440×900](before-1440-dark.png) · [1100×800](before-1100-dark.png) |
| collapsed | the watch page with the collapsed u·tubot bar by the player | [1440×900](collapsed-1440-light.png) · [1100×800](collapsed-1100-light.png) | [1440×900](collapsed-1440-dark.png) · [1100×800](collapsed-1100-dark.png) |
| ready-both | both summaries ready: the short one and the long one with the prompt row | [1440×900](ready-both-1440-light.png) | [1440×900](ready-both-1440-dark.png) |
| loading | the long block still loading while the short one is ready | [1440×900](loading-1440-light.png) | — |
| pending-with-retry | the backend is still working on it, with Retry | [1440×900](pending-with-retry-1440-light.png) | — |
| needs-transcript | no captions yet: the server's message and Transcribe in background | [1440×900](needs-transcript-1440-light.png) | — |
| transcribing-40 | the transcription running, at 40% with its estimate | [1440×900](transcribing-40-1440-light.png) | — |
| delayed-countdown | YouTube is slowing us down, retrying in 42 s | [1440×900](delayed-countdown-1440-light.png) | — |
| failed-with-reason | the video failed with the server's reason, and nothing to press | [1440×900](failed-with-reason-1440-light.png) | — |
| failed-retry | the summary failed (HTTP 503), with Retry | [1440×900](failed-retry-1440-light.png) | — |
| not-paired | Pair with your server first | [1440×900](not-paired-1440-light.png) | — |
| unreachable | can't connect to the server | [1440×900](unreachable-1440-light.png) | — |
| rate-limited | The server is limiting requests. Retrying in 30 s | [1440×900](rate-limited-1440-light.png) | — |
| long-text | a 6000-character summary that scrolls inside its block | [1440×900](long-text-1440-light.png) | — |
| options-import | the settings page at the first import, with the YouTube notice | [1440×900](options-import-light.png) | — |
| options-paired | the settings page after pairing: the Connected line, Advanced closed | [1440×900](options-paired-light.png) | — |
| popup-ready | the toolbar popup of a watch tab with both summaries (its own element, 420×560) | [420×560](popup-ready-light.png) | — |