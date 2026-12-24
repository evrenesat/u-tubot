- [x] AI feature parity: this change works in the TV app and the browser extension, or `ai/CONTRACT.md` ("Clients") says why
      one of them does not have it. Until the extension exists: the feature's row is in `ai/BROWSER_EXTENSION_PLAN.md`.
      (Not an AI feature: tick and write "n/a".)
      n/a — not an AI feature: the phone app's own settings class. No wire, no TV app and no extension behaviour changes.

- [x] `ai/CONTRACT.md` changed together with the code that changes the wire.
      Not changed and not needed: the change touches no wire. The three keys stay in the same stored file (`utubot_voice`).

- [x] No test or check contacts YouTube; no host, token or key in the tree.
      The new `AppSettingsStoreTest` reads and writes a DataStore over a temporary folder; the diff adds no URL, host, token or key.

- [x] `sh scripts/check.sh --base origin/main` ends with `check: pass` (say here if heavy steps were skipped).
      `check: pass` — run as `sh scripts/check.sh --base origin/main --heavy`: app-unit-tests pass (538 s), phone-unit-tests
      pass (392 tests, 0 failed). No heavy step was skipped: the Android SDK and Gradle are on this host.

## Summary

C7a: the phone app's own settings get their own class over the same stored file.

- New `phone/app/src/main/java/dev/utubot/phone/data/AppSettings.kt`: `AppSettings(themeMode, autoUpdate, wifiOnly)` and
  `AppSettingsStore` over the same `DataStore` (`Context.voiceStore`, now documented as shared) and the same three key names
  (`theme_mode`, `auto_update`, `update_wifi_only`).
- `VoiceSettings` loses those three fields; `VoiceSettingsStore.save` neither writes nor removes the three keys.
- Readers move to `AppSettings`: `PhoneViewModel` (`appSettings`, `saveAppSettings`, the Wi-Fi check in `startPass`),
  `MainActivity`, `SettingsScreen` and `UpdateSettings` (each takes it and an `onSaveApp` next to the voice ones; layout and
  the Save button unchanged) and `UpdateWorker`.
- Cold-start flicker fixed: `loaded` turns true only after the first stored value of both settings flows arrived and the theme
  was applied, so the Activity is not created with the default theme and then created again.
- Assumption: the two `UpdateScheduler` calls moved from `saveVoiceSettings` to `saveAppSettings`, where the two update toggles
  now live.
- Tests: new `data/AppSettingsStoreTest` (keys an earlier release wrote read back; saving one store leaves the other's keys);
  `VoiceSettingsStoreTest` adapted.
- Parity: n/a, phone app only.
