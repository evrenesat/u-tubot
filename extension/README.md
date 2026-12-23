# u·tubot browser extension

Firefox first (desktop and Android), Chromium browsers on desktop after it. It talks to the user's own u·tubot server over the
same contract as the TV app. The plan, parity matrix and checkpoints are in `ai/BROWSER_EXTENSION_PLAN.md`.

The first release works on desktop Firefox: import a setup and pair from the options page, open a YouTube video, and see the
short summary glance in the panel above Up next and in the toolbar popup. The Summary view shows the long answer with the prompt
list and the session prompt, offers Transcribe in background when a video has no captions, and retries delayed or failed answers.

Install the signed unlisted build from the `extension-updates` branch: see `docs/install.md`. Updates come through the manifest's
`update_url`. The extension never creates a GitHub Release, so the TV's and server's APK release feeds stay clean.

Development: `AGENTS.md`. Build and test: `docs/development.md`. Install: `docs/install.md`. Privacy: `docs/privacy.md`.
