# Device installers

`tv-install` puts a u-tubot build on the owner's TVs (network adb), `phone-install` on the owner's test phone (wireless adb).
`install.sh` copies both into `/root/.local/bin` (`DEST` overridable) and checks their syntax; `scripts/train/device-tools/`
links to these two, so the release train installs the same files.

- `tv-install --require-pass [VERSION]`: a release, only with a happy-path pass file for that version.
- `tv-install --preview APK --tested-apk X86APK`: a preview build (`dev.utubot.tv.preview`, next to the release app). Allowed only
  when `$PASS_DIR/pass-<version>.json` says result=pass for that version and records the SHA-256 of the x86 APK the suite ran.
  The app is never launched, on any TV, and never on the TCL (192.168.1.195:5555).
- `tv-install --sprint APK`: the sprint install-first mode. Only an APK whose application id (`$AAPT2`, default `aapt2`) is
  `dev.utubot.tv.preview`, never the release id; no pass file, because the happy-path walk runs after the install. Waits while
  the TV plays and never launches the app. Exit 5 when the id is not the preview one.
- `phone-install [APK]`: any `utubot-phone-*.apk`, never an equal or older versionCode (`FORCE=1` overrides). No preview mode: the
  phone app is another module and the happy-path suite walks the TV only.

Environment, all optional: `TV`, `PASS_DIR`, `WAIT_MAX_S`, `TV_INSTALL_DIR`, `PHONE_SERIAL`, `PHONE_APK_DIR`,
`PHONE_INSTALL_LOG`, `AAPT2` (the application id of a `--sprint` APK), `INSTALL_LOCK_DIR`. Exit codes: 0 installed or nothing to do; 1 the install failed or the version
is not the one asked for; 2 a bad argument or a missing APK; 3 the device is unreachable; 4 still playing after `WAIT_MAX_S`
(`tv-install`), not authorised (`phone-install`); 5 refused without a happy-path pass; 6 another install of the same device runs.