# The TV sound plan (UTB-1324: other apps lose sound until a reboot)

Status: plan, nothing implemented. The hold on UTB-1324 lifts when step 1 and step 2 are done and the
deltas are written into the "Deltas" section below. No app code changes before a delta names a suspect.

## What the owner reported

22 Dec: "frequently both stremio and netflix having issues with sound. they both act like they are
somehow muted. rebooting tv fixes the problem. when they are broken, utubot still works nicely." It
started after u·tubot development and testing on that TV.

## What the healthy snapshot already says

`/root/code/temp/tv-audio/20261222-233958-baseline-ok` (22 Dec 23:39 UTC, TV healthy, read-only):

- u·tubot held audio focus (ExoPlayer `AudioFocusManager`, `USAGE_MEDIA/CONTENT_TYPE_MOVIE`) and an
  active media session in `PLAYING`; `Audio playback (lastly played comes first) uid=10005 packages=dev.utubot.tv`.
- `getAudioHwSyncForSession n=23` since boot (tunneled playback by some app, not attributed to a package).
- Recording activity for uid 10005 (`src:VOICE_RECOGNITION`) is paired: every `rec start` has a `rec stop`.
- The SPDIF offload pipes were already `RUNNING` while healthy (`SETarget=SpdifOutput`,
  `OutputDevice=SpdifOutput, DigitalAudioFormat=PCM`), so a running SPDIF pipe by itself is not the delta.
- In code: tunneling is off by default (`common/.../prefs/PlayerTweaksData.java:726`, applied at
  `common/.../exoplayer/controller/ExoPlayerController.java:1025`); auto volume is on by default
  (`PlayerTweaksData.java:756`), so a `LoudnessEnhancer` is attached whenever the player volume is above 1
  (`common/.../exoplayer/other/ExoPlayerInitializer.java:154`) and re-parameterised every five minutes
  (`common/.../exoplayer/other/VolumeBooster.java:88`).

## Step 1 — capture the broken state, before any reboot

When the owner says the sound is broken, and before rebooting:

1. `/root/code/temp/tv-audio/snapshot.sh broken` (read-only: no app launch, no settings change).
2. Extend that script first, in one commit of its own, so the capture is comparable: logcat `-b all` with
   a larger tail, and a second read of `media.audio_flinger` and `media.audio_policy` ten seconds after
   the first, so a stuck pipe shows as a delta inside one snapshot.
3. Then the A/B steps, each with a one-line note (what was done, what Stremio and Netflix did):
   - **A** `adb shell am force-stop dev.utubot.tv`, then open Stremio. Sound back: u·tubot holds the
     broken state. Still broken: the cause is not a resource u·tubot holds.
   - **B** with u·tubot killed, start it, play two minutes, leave the app, then open Stremio: does the
     break reproduce on demand?
   - **C** repeat B changing one variable at a time: a voice ask in between (the microphone), background
     playback left running (background mode "sound"), auto volume off (no `LoudnessEnhancer`).

## Step 2 — the diff

Compare `broken` with the baseline key by key and write every delta into the "Deltas" section below
before touching code. Anything present in both snapshots is not the cause.

- `dumpsys_audio.txt`: the focus owner line, the `Audio playback ... packages=` list, every
  `rec start`/`rec stop` pair for uid 10005 (an unpaired start is a recorder left open), any `setMode`,
  `setParameters` or effect line.
- `dumpsys_media.audio_flinger.txt`: the output threads and their type, `PipeSink frames written`,
  `threadLoop_standby`, the `getAudioHwSyncForSession` count, any track left open but stopped.
- `dumpsys_media.audio_policy.txt`: the selected strategy and its `Sources:` line (`hw_av_sync output`,
  `offload output`, `direct_multichannel_pcm output`), the active output device, the patch list.
- `dumpsys_media_session.txt`: u·tubot's session state, the media-button session, the audio package list.
- `logcat.txt`: audio HAL and `AudioFlinger` errors, track release failures.

## Step 3 — the delta names the suspect

| Delta in the broken snapshot | Suspect | Code | Change |
|---|---|---|---|
| a `hw_av_sync output` strategy, or a `getAudioHwSyncForSession` burst from u·tubot's pid | (a) tunneled output left open | `ExoPlayerController.java:1025`, `PlayerTweaksData.java:726` | none while the setting is off; if the owner enabled it, keep it off and say why |
| an effect line on a session that outlives playback, or a `LoudnessEnhancer` after the player is gone | (b) effect left attached | `VolumeBooster.java:55,88,114`, `ExoPlayerInitializer.java:154,196`, `smarttubetv/.../widgets/embedplayer/EmbedPlayerView.java:604` | do not attach for the muted preview player; release on pause and on background; drop the five-minute re-parameterisation on this device |
| an unpaired `rec start` for uid 10005 | (c) recorder left open | `common/.../utubot/AudioCapture.java:112`, `UtubotSpeechInput.java:263`, `UtubotSystemRecognizer.java:151`, `KeywordFilterSettingsPresenter.java:60` | release on every exit path and clear the two static holders |
| u·tubot still the focus owner and `PLAYING` with no video on screen | (d) focus or session kept in the background | `ExoPlayerInitializer.java:168`, `PlaybackFragment.java:487,761`, `smarttubetv/.../playback/PlaybackActivity.java:290` | abandon focus and deactivate the session when the app leaves the screen in sound mode |
| only the SPDIF/offload pipe state changed | (e) HAL pipe state | no app code | out of reach: report it as a TV fact, no code change |

`common/.../utils/Utils.java:337` (the global volume ±10 probe) is checked only to rule it out: it writes
the device volume, which the volume UI shows, and cannot mute another app.

## Step 4 — what ships

- Only the named suspect's fix, with a unit test and a `DEVLOG-utubot.md` entry.
- If two broken snapshots name nothing, no guess goes into the app: extend the report the owner can send
  (`common/.../diagnostics/DiagnosticsReport.java:190,201`, `DeviceCapabilities.java:230`) with the audio
  rows that are missing today (output device, effect attached, recorder held, focus owner) and ask for one
  more broken snapshot.
- No `setParameters`, no device-model hack and no change to the upstream volume path without a delta that
  names it.

## Deltas

(empty — filled in step 2)

## Decisions taken

- The A/B steps run on the owner's TV over adb; A only closes u·tubot, C only changes u·tubot's own
  settings, and nothing reboots the TV until the snapshots exist.
- The sound proof is the owner's TV: the emulator runs `-no-audio` (`docs/development.md:157`), so it can
  prove a code path, never the sound.
- Tests and emulator checks never contact YouTube (`AGENTS.md`); the capture is read-only adb.

## Files

- `ai/TV_SOUND_PLAN.md` (this plan, and the deltas)
- `DEVLOG-utubot.md` (the entry for the round)
- capture tool, outside the repo: `/root/code/temp/tv-audio/snapshot.sh`
- then, only the row the delta names: `common/src/main/java/com/liskovsoft/smartyoutubetv2/common/exoplayer/other/VolumeBooster.java`,
  `.../exoplayer/other/ExoPlayerInitializer.java`, `.../exoplayer/controller/ExoPlayerController.java`,
  `.../prefs/PlayerTweaksData.java`, `.../utubot/AudioCapture.java`, `.../utubot/UtubotSpeechInput.java`,
  `.../utubot/UtubotSystemRecognizer.java`, `.../app/presenters/settings/KeywordFilterSettingsPresenter.java`,
  `smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/ui/modern/search/ModernVoiceSearch.java`,
  `smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/ui/playback/PlaybackFragment.java`,
  `smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/ui/playback/PlaybackActivity.java`
- fallback only: `common/src/main/java/com/liskovsoft/smartyoutubetv2/common/diagnostics/DiagnosticsReport.java`,
  `.../diagnostics/DeviceCapabilities.java`
- new tests under `common/src/test/java/com/liskovsoft/smartyoutubetv2/common/`

## Tests

- The capture itself: a `broken` snapshot plus the filled "Deltas" section, and the A/B notes. Command:
  `TV=192.168.1.195:5555 /root/code/temp/tv-audio/snapshot.sh broken`.
- The fix, once named: a unit test next to it, run with
  `./gradlew :common:testStutubotDebugUnitTest --tests '*<NewTest>'`, then the whole module with
  `./gradlew :common:testStutubotDebugUnitTest` (JDK 25, Android SDK; `docs/development.md:126`).
- No test can prove the sound on an emulator (`-no-audio`); the happy path has no sound step
  (`scripts/happy_path.sh:134`).

## Acceptance

On the owner's TCL, after u·tubot has played, taken a voice ask and been left in the background, Stremio
and Netflix still have sound and no reboot is needed — shown by a `broken` snapshot with no u·tubot focus,
session, effect or recording left behind.