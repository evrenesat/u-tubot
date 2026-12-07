# Device installers

`tv-install` (the owner's TV) and `phone-install` (the owner's test phone) push u-tubot builds over wireless adb.
`scripts/utubot-preview` installs its preview builds through `tv-install --preview APK --tested-apk X86APK`.

- `tv-install --require-pass [VERSION]`: a release, only with a happy-path pass file for that version.
- `tv-install --preview APK --tested-apk X86APK`: a preview; the pass file must record the SHA-256 of the tested x86 APK. The TV is never launched.
- `phone-install --preview APK`: a preview APK (`*_preview_*.apk`) to the phone.

`install.sh` copies both into `/root/.local/bin`.
