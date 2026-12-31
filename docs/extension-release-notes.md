# u·tubot browser extension, release 1

You can now summarize a YouTube video in Firefox on the computer.

- On a YouTube video page, press **Summarize** in the **u·tubot** bar: you get the short summary and the long Summary with your prompts.
- The toolbar button opens the same summary for the tab you are on, in a popup.
- A summary you already made shows by itself when the page opens, and the extension updates itself from your server.

To install it on another computer: open your server's extension link (`https://utubot.example.com/ext/u-tubot-0.1.2.xpi`) in Firefox, press **Add**, then **Import setup** and **Pair with code** (see `docs/install.md`).

It does not do yet:

- Director's cut: release 2.
- Phone: releases 3 and 4.
- Marks and hiding on cards, the AI answer, HQ captions: after release 2 on the computer.

Known limits:

- A YouTube page change can move or hide the panel; the toolbar popup keeps working.
- Summaries are kept until the browser closes.

## Changelog lines of the plan's pull requests

- Changelog: New: In the Firefox extension, a summary you already have opens by itself when the YouTube page opens, with no new request.
- Changelog: New: The toolbar button opens a popup with the summary of the video you are watching.
- Changelog: Changed: When the connection to your server fails, the extension now names the way it failed in one plain line.
- Changelog: Fixed: In the Firefox extension the panel stays after the extension updates and shows an updated line with Reload instead of vanishing.
- Changelog: New: Firefox extension options: pairing now checks the connection, and an Advanced section holds the server address and token.
- Changelog: none
- Changelog: New: The Firefox extension is now available in its first full version and keeps itself up to date automatically.
- Changelog: none
- Changelog: New: u·tubot summaries in Firefox on the computer.
