# Installing u·tubot on a TV

u·tubot is an Android TV app (package `dev.utubot.tv`, it installs next to SmartTube or Electric Eel). The AI features need a
u·tubot backend that you or someone you trust runs: see [server.md](server.md). Without one the app still works as a
YouTube client, with no marks, summaries or HQ captions.

## 1. Pick the right APK

Every release has one APK per CPU architecture, named `u-tubot_<version>_<abi>.apk`:

| File | Use it on |
|---|---|
| `arm64-v8a` | most current Android TV boxes and TVs (64-bit ARM) |
| `armeabi-v7a` | older boxes, and devices with a 64-bit CPU but a 32-bit system (common on Fire TV sticks) |
| `x86` | emulators and x86 devices |
| `universal` | contains the ARM variants; works everywhere, larger download. Use it when unsure. |

To check a device over ADB: `adb shell getprop ro.product.cpu.abilist`. The first entry that exists as an APK is the right one.

Releases are on <https://github.com/evrenesat/u-tubot/releases> together with `SHA256SUMS`. The server operator can also
publish the same files on the server's own landing page (`https://utubot.example.com/`).

## 2. Install

**With Downloader (no PC needed).**

1. Install the free *Downloader* app (AFTVnews) on the TV from its store.
2. Open it and type the download code shown in the README or on your server's landing page. Or type the URL of a file instead:
   `https://utubot.example.com/app/latest/arm64-v8a.apk` (a stable link that always serves the newest release) or the GitHub
   release asset URL.
3. Allow Downloader to install unknown apps when Android asks, press Install, then Open.

**With ADB.** Enable developer options and network debugging on the TV, then:

```sh
adb connect TV_IP:5555
adb install u-tubot_0.2.2_arm64-v8a.apk
```

**With a USB stick** and any file manager app on the TV.

### Upgrading from 0.1.0

0.1.0 was an unpublished debug build signed with a different key. Android refuses to replace it, so uninstall it once before
installing 0.2.0 or later. From 0.2.0 on, updates install in place. If you ever see "App not installed" on an update, the
installed copy was signed by another key: uninstall and install again (app data is lost).

## 3. First run: Import setup and pair

1. A few seconds after launch the app offers **Import setup**. Pick *Not now* to be asked again next time or *Don't ask again*; you
   can always find it under *Settings, Backend, Import setup* (and *Pair with code* right below it).
2. Type your server's address, for example `utubot.example.com`. A bare host becomes `https://utubot.example.com/setup.json`.
   A full URL is fetched as typed. `http://` is accepted only for private addresses (LAN, loopback, tailnet, `.local`
   names, single-label names), so `10.0.0.20:8790` or `nas.local:8790` work for a server on your network.
   The server operator can instead give you a one-time **enrollment link** from *TVs, Link a TV*
   (`https://utubot.example.com/enroll/etrk_...`, valid 15 minutes, single use, shown with a QR). Paste it
   here, or type the whole link; it carries the server, the defaults and a device token in one fetch.
3. The app stores the server address, the update address and the server's default switches, then opens the
   **6-digit pairing** dialog. With an enrollment link there is no code to type: the app is already paired
   and goes straight to the next screen.
4. Without a link, get a code from the server operator (`utubot user pair NAME`, or the admin section of the web UI). Type it. The code is
   single use and valid for 15 minutes. The app receives its own device token; nothing else is typed on the TV.

Tip: some TV keyboards (for example TCL's T-IME) drop characters when text is sent in bulk with `adb shell input text`. Type
the address character by character (or paste it with the dialog's *Paste* button).

Pairing later or again: *Settings, Backend, Pair with code*. *Test connection* shows the server version and your user name.
*Advanced* holds the backend address and the token for manual setup.

Importing a setup from a different server replaces the stored address and drops the old token, so you pair again
(an enrollment link for that server replaces it instead, with no pairing).

## 4. Updates

The app checks the update address from the imported setup (`<server>/app/update.json`) with Electric Eel's update checker:
shortly after it starts and then every 5 minutes by default (*Settings, u·tubot, Update check interval*; *Settings, Updates, Notify about updates* switches this off), or on demand
with *Settings, Updates, Check for updates*. It picks the file for the device's architecture and opens the update dialog with the
changelog. A backend typed by hand in *Advanced* (also on 0.2.0) uses `<server>/app/update.json` too. There is no built-in
update source: without a server the app never checks for updates. Updates must be signed with the same key as the
installed app, and the TV asks once to allow installs from the app.

*Settings, Updates, Release notes* lists the u·tubot releases of this repository (tags `utubot-v*`, newest first, the installed
version in bold). It is the only release-notes view. When GitHub can't be reached it shows the changelog of your server's
`update.json` instead. *Settings, About* has the server address, the feedback, releases and repository links of this
repository, and the credits to Electric Eel, SmartTube, TVmaze and IMDb.

## 5. Using it

- Cards in rows get marks (clickbait, low quality, inflated length, unwanted topics) or are hidden, following the policy
  your server keeps for you: [policy.md](policy.md). *Mark only, never hide* keeps everything visible.
- Video menu (long press): **AI answer**, **Summary panel** on/off, **Prepare HQ captions**.
- Summary panel: with the panel switched on, a card that keeps the focus for 1.8 seconds (1, 1.8, 3 or 5 seconds:
  *Settings, u·tubot, Summary delay*) gets a small preview card at the bottom right with a short summary; it never takes the
  focus, and the first Back hides it. Press **Info** on a card (or choose **u·tubot summary** in the video menu) for the Summary
  view: the prompts on the left (Up and Down switch, OK keeps one for the session), the long summary on the right (Right to
  read, Up and Down scroll, Left to go back), Back to close. For a video without captions the view offers **Transcribe in
  background**. A small animated indicator shows while the server is working. See [prompt-sets.md](prompt-sets.md).
- HQ captions: after "Prepare HQ captions" finishes, the track "<language> (u·tubot)" appears in the subtitle picker, and is
  selected automatically unless you turn that off. See [captions.md](captions.md).
- Processed section: the sidebar lists the videos your server recently processed (caption jobs, cut requests and summaries),
  newest change first. Each tile says what is ready there, and opening one plays the video with its HQ captions selected and with
  the director's cut you chose for it (or the preset you used last); with no such ready cut it offers every ready cut through its
  one-press Apply. See [server.md](server.md#processed-videos).
- Director's cuts: order one from the video menu and keep browsing or watching something else while it is built. When it becomes
  ready while the app is open, the TV asks **"Director's cut ready: <video title> (<length>). Play?"** wherever you are: **Yes**
  opens that video with the cut on, **No** leaves the screen and the playback position as they were. A cut that finished while the
  app was closed is waiting in the video's cut picker and the Processed section.

## Browser extension (Firefox on the computer)

The extension puts on-demand summaries on `www.youtube.com` and `m.youtube.com` pages in Firefox on the computer. It needs
the same u·tubot backend as the TV app (see [server.md](server.md)). What leaves the browser is listed in
[privacy.md](privacy.md#browser-extension).

### Install

1. Open the install link your server's operator sends you in Firefox on the computer; it looks like
   `https://utubot.example.com/ext/u-tubot-<version>.xpi` (the server serves its signed packages at `GET /ext/<file>`).
   Firefox asks to add **u·tubot**; press **Add**.
2. The settings page opens after the install. **Import setup**: type your server's address, for example
   `utubot.example.com`. Firefox asks access to that address; the extension then fetches `/setup.json` from it.
3. **Pair with code**: type the 6-digit code from your server's operator (`utubot user pair NAME`, or the admin section of
   the web UI). The page tests the connection and shows **Paired as <user>**. *Advanced* holds the server address and the
   token for a manual setup.

### Using it

- On a video page a collapsed **u·tubot** bar sits by the player. **Summarize** draws the short summary and the long
  Summary with your prompt list; a summary the session already holds shows by itself when the page opens, and a video
  without captions offers **Transcribe in background**.
- The toolbar button (pin it from the extensions menu if the toolbar does not show it) opens the same summary for the tab
  you are on, in a popup.

### Updates

Firefox updates the extension by itself from your server's `<server>/ext/updates.json`, about once a day. To force it:
**about:addons**, the manage menu (the gear), **Check for updates**.

### Remove it

**about:addons** → **u·tubot** → **Remove**. The stored server address and token go with it.
