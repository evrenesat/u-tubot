#!/usr/bin/env bash
# Sign off a published release for the owner's TV: build the x86 debug APK of the release's commit under the release's version name,
# run the happy-path suite on it and leave /root/code/temp/happy-path/pass-<version>.json (result pass or fail).
# `tv-install --require-pass` installs the release only when that file says pass.
#
#     scripts/happy_path_release.sh 0.3.119        run from any checkout of the repository (it only reads tags and adds a worktree)
#
# Exit codes: 0 pass, 1 a step failed, 5 the emulator lock stayed held past HP_LOCK_WAIT_S (or cannot be opened),
# 6 the build failed, 7 the Android lock stayed held past HP_LOCK_WAIT_S (`flock -E`).
# Both locks are taken before anything else and held for the whole build and suite, in that order: the Android lock
# (/tmp/utubot-android.lock) against another suite or gate, the emulator lock (/tmp/utubot-emulator.lock) against a
# worker's emulator, which the suite used to take only after the several-minute Gradle build (UTB-1300). The gate is
# the caller that asks for an emulator retry (HP_EMU_RETRIES, one attempt after the first).
set -euo pipefail
VERSION=${1:?usage: happy_path_release.sh <version, e.g. 0.3.119>}
shift
TAG=utubot-v$VERSION
HERE=$(git rev-parse --show-toplevel)
WT=/root/code/worktrees/happy-path-release-$VERSION
OUT=/tmp/utubot-happy-path/release-$VERSION
LOCK=/tmp/utubot-android.lock
EMU_LOCK=/tmp/utubot-emulator.lock
WAIT=${HP_LOCK_WAIT_S:-3600}
if [ -z "${HP_LOCKED:-}" ]; then
  export HP_LOCKED=1 HP_EMU_RETRIES=${HP_EMU_RETRIES:-1}
  exec flock -E 7 -w "$WAIT" "$LOCK" "$0" "$VERSION" "$@"
fi
# The emulator lock is taken here, before the build, and handed to the suite on the inherited fd 9 (HP_EMU_LOCKED=1
# makes scripts/happy_path/emulator_up.sh keep it instead of taking it again). It is opened read-only and never
# created over an existing file: on a shared /tmp with fs.protected_regular=2 a lock file of another uid cannot be
# opened for writing, and a missing one is created world read-write so no uid is locked out (UTB-1300).
[ -e "$EMU_LOCK" ] || (umask 000; : >>"$EMU_LOCK") 2>/dev/null
exec 9<"$EMU_LOCK" || { echo "the emulator lock $EMU_LOCK cannot be opened by this run"; exit 5; }
flock -w "$WAIT" 9 || { echo "the emulator lock $EMU_LOCK stayed held past ${WAIT}s"; exit 5; }
export HP_EMU_LOCKED=1
mkdir -p "$OUT"
git -C "$HERE" fetch -q github "refs/tags/$TAG:refs/tags/$TAG" 2>/dev/null || git -C "$HERE" fetch -q origin "refs/tags/$TAG:refs/tags/$TAG" 2>/dev/null || git -C "$HERE" rev-parse -q --verify "refs/tags/$TAG" >/dev/null || { echo "no tag $TAG"; exit 2; }
rm -rf "${WT:?}" 2>/dev/null || true
git -C "$HERE" worktree prune
git -C "$HERE" worktree add -q --detach "$WT" "$TAG"
trap 'git -C "$HERE" worktree remove --force "$WT" >/dev/null 2>&1 || true' EXIT
(
  cd "$WT" && export JAVA_HOME=/opt/jdk-25 ANDROID_HOME=/opt/android-sdk UTUBOT_VERSION_NAME="$VERSION"
  # 9>&- : the Gradle daemon must not inherit the emulator lock fd, or a kept daemon holds it after this run
  ./gradlew --console=plain :smarttubetv:assembleStutubotDebug > "$OUT/build.log" 2>&1 9>&-
) || { echo "build of $TAG failed, see $OUT/build.log"; exit 6; }
APK=$(ls "$WT"/smarttubetv/build/outputs/apk/stutubot/debug/u-tubot_"$VERSION"_x86.apk)
rc=0
"$WT/scripts/happy_path.sh" "$APK" "$@" || rc=$?
exit $rc
