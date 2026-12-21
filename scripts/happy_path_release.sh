#!/usr/bin/env bash
# Sign off a published release for the owner's TV: build the x86 debug APK of the release's commit under the release's version name,
# run the happy-path suite on it and leave /root/code/temp/happy-path/pass-<version>.json (result pass or fail).
# `tv-install --require-pass` installs the release only when that file says pass.
#
#     scripts/happy_path_release.sh 0.3.119        run from any checkout of the repository (it only reads tags and adds a worktree)
#
# Exit codes are the suite's: 0 pass, 1 a step failed or the Android lock stayed held past HP_LOCK_WAIT_S, 5 another run
# holds the emulator lock, 6 the build failed. The lock is taken before anything else and held for the whole build and
# suite, so no worker's emulator can start between the two; the gate is the caller that asks for an emulator retry
# (HP_EMU_RETRIES, one attempt after the first).
set -euo pipefail
VERSION=${1:?usage: happy_path_release.sh <version, e.g. 0.3.119>}
shift
TAG=utubot-v$VERSION
HERE=$(git rev-parse --show-toplevel)
WT=/root/code/worktrees/happy-path-release-$VERSION
OUT=/tmp/utubot-happy-path/release-$VERSION
LOCK=/tmp/utubot-android.lock
if [ -z "${HP_LOCKED:-}" ]; then
  export HP_LOCKED=1 HP_EMU_RETRIES=${HP_EMU_RETRIES:-1}
  exec flock -w "${HP_LOCK_WAIT_S:-3600}" "$LOCK" "$0" "$VERSION" "$@"
fi
mkdir -p "$OUT"
git -C "$HERE" fetch -q github "refs/tags/$TAG:refs/tags/$TAG" 2>/dev/null || git -C "$HERE" fetch -q origin "refs/tags/$TAG:refs/tags/$TAG" 2>/dev/null || git -C "$HERE" rev-parse -q --verify "refs/tags/$TAG" >/dev/null || { echo "no tag $TAG"; exit 2; }
rm -rf "${WT:?}" 2>/dev/null || true
git -C "$HERE" worktree prune
git -C "$HERE" worktree add -q --detach "$WT" "$TAG"
trap 'git -C "$HERE" worktree remove --force "$WT" >/dev/null 2>&1 || true' EXIT
(
  cd "$WT" && export JAVA_HOME=/opt/jdk-25 ANDROID_HOME=/opt/android-sdk UTUBOT_VERSION_NAME="$VERSION"
  ./gradlew --console=plain :smarttubetv:assembleStutubotDebug > "$OUT/build.log" 2>&1
) || { echo "build of $TAG failed, see $OUT/build.log"; exit 6; }
APK=$(ls "$WT"/smarttubetv/build/outputs/apk/stutubot/debug/u-tubot_"$VERSION"_x86.apk)
rc=0
"$WT/scripts/happy_path.sh" "$APK" "$@" || rc=$?
exit $rc
