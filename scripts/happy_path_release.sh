#!/usr/bin/env bash
# Sign off a published release for the owner's TV: build the x86 debug APK of the release's commit under the release's version name,
# run the happy-path suite on it and leave /root/code/temp/happy-path/pass-<version>.json (result pass or fail).
# `tv-install --require-pass` installs the release only when that file says pass.
#
#     scripts/happy_path_release.sh 0.3.119        run from any checkout of the repository (it reads the tag and adds a worktree)
#
# Exit codes: 0 pass, 1 a step failed, 2 the tag or its lock helper is missing, 5 the emulator lock is held past
# HP_LOCK_WAIT_S (or cannot be opened), 6 the build failed, 7 the Android lock is held past HP_LOCK_WAIT_S (or
# cannot be opened).
# The tag is fetched before the locks and the lock helper is sourced from the tag, not from this checkout: the
# watchdog extracts this script from the tag and runs it from /root/code/u-tubot/u-tubot, which may sit on an old
# detached HEAD without scripts/happy_path/ (UTB-1304). LOCK, EMU_LOCK and OUT override the two lock paths and the
# output directory. Both locks are taken before any other work and held for the whole build and suite, in that
# order: the Android lock (/tmp/utubot-android.lock) against another suite or gate, the emulator lock
# (/tmp/utubot-emulator.lock) against a worker's emulator, which the suite used to take only after the several-
# minute Gradle build (UTB-1300). Both are taken with hp_lock (scripts/happy_path/emulator_up.sh, from the tag) on
# fds the children inherit: a read-only open of a lock file, which fs.protected_regular=2 allows for every uid,
# instead of `flock PATH ...`, which it refuses when the lock file belongs to another, non-root uid (UTB-1302). The
# gate is the caller that asks for an emulator retry (HP_EMU_RETRIES, one attempt after the first).
# WT overrides the build worktree path (the test points it at its scratch dir, so no run of a test removes a
# live /root/code/worktrees/happy-path-release-<version>).
set -euo pipefail
VERSION=${1:?usage: happy_path_release.sh <version, e.g. 0.3.119>}
shift
TAG=utubot-v$VERSION
HERE=$(git rev-parse --show-toplevel)
git -C "$HERE" fetch -q github "refs/tags/$TAG:refs/tags/$TAG" 2>/dev/null || git -C "$HERE" fetch -q origin "refs/tags/$TAG:refs/tags/$TAG" 2>/dev/null || git -C "$HERE" rev-parse -q --verify "refs/tags/$TAG" >/dev/null || { echo "no tag $TAG"; exit 2; }
git -C "$HERE" cat-file -e "$TAG:scripts/happy_path/emulator_up.sh" 2>/dev/null || { echo "no scripts/happy_path/emulator_up.sh in $TAG"; exit 2; }
# The gate asks the suite for one boot retry after the first (the shared suite waits once); the helper's own default
# is 0, so this is set before it is sourced.
export HP_EMU_RETRIES=${HP_EMU_RETRIES:-1}
# shellcheck source=/dev/null
. <(git -C "$HERE" show "$TAG:scripts/happy_path/emulator_up.sh")
WT=${WT:-/root/code/worktrees/happy-path-release-$VERSION}
OUT=${OUT:-/tmp/utubot-happy-path/release-$VERSION}
LOCK=${LOCK:-/tmp/utubot-android.lock}
# The emulator lock is the suite's HP_EMU_LOCK (the helper's variable), so both sides of the handover take the same file.
EMU_LOCK=${EMU_LOCK:-$HP_EMU_LOCK}
WAIT=${HP_LOCK_WAIT_S:-3600}
if [ -z "${HP_LOCKED:-}" ]; then
  hp_lock 8 "$LOCK" "$WAIT" || exit 7
fi
export HP_LOCKED=1
# The emulator lock is taken here, before the build, and handed to the suite on the inherited fd 9 (HP_EMU_LOCKED=1
# makes scripts/happy_path/emulator_up.sh keep it instead of taking it again: a second open of the same file is a
# second lock description, which the first one already excludes).
hp_lock 9 "$EMU_LOCK" "$WAIT" || exit 5
export HP_EMU_LOCKED=1
mkdir -p "$OUT"
rm -rf "${WT:?}" 2>/dev/null || true
git -C "$HERE" worktree prune
git -C "$HERE" worktree add -q --detach "$WT" "$TAG"
trap 'git -C "$HERE" worktree remove --force "$WT" >/dev/null 2>&1 || true' EXIT
(
  cd "$WT" && export JAVA_HOME=/opt/jdk-25 ANDROID_HOME=/opt/android-sdk UTUBOT_VERSION_NAME="$VERSION"
  # 8>&- 9>&- : the Gradle daemon must not inherit the two lock fds, or a kept daemon holds them after this run
  ./gradlew --console=plain :smarttubetv:assembleStutubotDebug > "$OUT/build.log" 2>&1 8>&- 9>&-
) || { echo "build of $TAG failed, see $OUT/build.log"; exit 6; }
APK=$(ls "$WT"/smarttubetv/build/outputs/apk/stutubot/debug/u-tubot_"$VERSION"_x86.apk)
rc=0
"$WT/scripts/happy_path.sh" "$APK" "$@" || rc=$?
exit $rc
