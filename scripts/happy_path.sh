#!/usr/bin/env bash
# The happy-path suite: one command that installs an x86 debug APK on an emulator and walks the screens a viewer uses.
#
#     scripts/happy_path.sh <apk> [--only STEP[,STEP...]] [--keep]
#
# What it stands up (nothing reaches the internet; no YouTube, Stremio, Real-Debrid or Cinemeta is contacted):
#   - the real ai-backend of this checkout (scripts/happy_path/backend.py): Stremio's HTTP replaced by fixtures, the editor model by the
#     mock model server, `[youtube] offline`;
#   - scripts/emulator_mock_films.py: the catalogue, the streams add-on, subtitles, the film file and YouTube's search;
#   - an Android TV emulator as uid nobody, with the loopback-only firewall rule of that uid (added if missing, removed again only
#     when this run added it).
# Everything runs under the Android lock (/tmp/utubot-android.lock). Exit 0 and a pass file only when every step passed.
#
#   HP_WORK     working directory (default /tmp/utubot-happy-path): logs, screenshots, data, the emulator's home
#   HP_RESULTS  where the signed-off pass file goes (default /root/code/temp/happy-path)
#   HP_AVD_PORT console port of the emulator (default 5554; adb serial emulator-<port>)
set -uo pipefail

APK=${1:-}
[ -f "$APK" ] || { echo "usage: scripts/happy_path.sh <x86 debug apk> [--only STEP,...] [--keep]" >&2; exit 2; }
APK=$(readlink -f "$APK")
shift
ONLY=""; KEEP=0
while [ $# -gt 0 ]; do
  case "$1" in
    --only) ONLY=$2; shift 2 ;;
    --keep) KEEP=1; shift ;;
    *) echo "unknown argument $1" >&2; exit 2 ;;
  esac
done

REPO=$(cd "$(dirname "$0")/.." && pwd)
LOCK=/tmp/utubot-android.lock
if [ -z "${HP_LOCKED:-}" ]; then
  export HP_LOCKED=1
  exec flock "$LOCK" "$0" "$APK" ${ONLY:+--only "$ONLY"} $([ "$KEEP" = 1 ] && echo --keep)
fi

W=${HP_WORK:-/tmp/utubot-happy-path}
RESULTS=${HP_RESULTS:-/root/code/temp/happy-path}
EMU_PORT=${HP_AVD_PORT:-5554}
ADB_PORT=5199
FILMS_PORT=18851; BACKEND_PORT=18852; MODEL_PORT=18853
SDK=/opt/android-sdk
NOBODY=65534
FW_RULE=(! -o lo -m owner --uid-owner $NOBODY -j REJECT --reject-with icmp-port-unreachable)
RUN=$W/run-$(date +%Y%m%d-%H%M%S)
mkdir -p "$W" "$RUN/shots" "$RESULTS"
LOG=$RUN/suite.log
exec > >(tee -a "$LOG") 2>&1
echo "happy path: apk=$APK repo=$(git -C "$REPO" rev-parse --short HEAD) run=$RUN"

export ANDROID_ADB_SERVER_PORT=$ADB_PORT ANDROID_HOME=$SDK ANDROID_SDK_ROOT=$SDK
export PATH=$SDK/platform-tools:$PATH
# adb's key lives in the emulator's home: the emulator trusts it only when it exists before the first boot
adb() { HOME="${HP_WORK:-/tmp/utubot-happy-path}/uhome" command adb "$@"; }
EMU_ENV=(HOME="$W/uhome" ANDROID_AVD_HOME="$W/avdhome" ANDROID_EMULATOR_HOME="$W/uhome/.android" TMPDIR="$W/uhome"
         ANDROID_ADB_SERVER_PORT=$ADB_PORT ANDROID_HOME=$SDK ANDROID_SDK_ROOT=$SDK)
PIDS=(); FW_ADDED=0

cleanup() {
  set +e
  if [ "$KEEP" = 0 ]; then
    adb -s emulator-$EMU_PORT emu kill >/dev/null 2>&1
    sleep 2
  fi
  for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done
  pkill -u $NOBODY -f "qemu-system.*-avd tv" 2>/dev/null
  [ "$KEEP" = 0 ] && adb kill-server >/dev/null 2>&1
  if [ "$FW_ADDED" = 1 ]; then iptables -D OUTPUT "${FW_RULE[@]}"; echo "firewall rule removed (this run added it)"; fi
}
trap cleanup EXIT

ts() { date +%s; }
START=$(ts)

# --- firewall: the emulator's uid has no route out
if iptables -C OUTPUT "${FW_RULE[@]}" 2>/dev/null; then echo "firewall: rule for uid $NOBODY already in place"
else iptables -A OUTPUT "${FW_RULE[@]}" && FW_ADDED=1 && echo "firewall: rule for uid $NOBODY added"; fi

# --- the film file (a 5 minute test pattern, kept between runs)
mkdir -p "$W/media"
[ -f "$W/media/film.mp4" ] || ffmpeg -loglevel error -f lavfi -i testsrc=size=640x360:rate=25 -f lavfi -i sine=frequency=440 -t 300 \
  -c:v libx264 -preset ultrafast -pix_fmt yuv420p -c:a aac -movflags +faststart "$W/media/film.mp4"

# --- the subtitle film: the same picture and sound (stream copy, no re-encode) with three embedded SubRip tracks: English [CC], Czech and
# Czech forced, in that order. No image track: this ffmpeg has no subtitle encoder for one (dvdsub, pgssub), so the picker's
# "not supported" line is covered by the unit tests only.
SUBS="$W/media/film-subs.mkv"
if [ ! -f "$SUBS" ]; then
  mkdir -p "$W/media/srt"
  printf '1\n00:00:02,000 --> 00:00:06,000\nHello from the embedded English track\n\n2\n00:00:08,000 --> 00:00:12,000\nThe second English line\n\n' > "$W/media/srt/en.srt"
  printf '1\n00:00:02,000 --> 00:00:06,000\nZdravím z vložené české stopy\n\n2\n00:00:08,000 --> 00:00:12,000\nDruhý český řádek\n\n' > "$W/media/srt/cs.srt"
  printf '1\n00:00:02,000 --> 00:00:06,000\nJen cizí řeč\n\n' > "$W/media/srt/forced.srt"
  ffmpeg -loglevel error -i "$W/media/film.mp4" -i "$W/media/srt/en.srt" -i "$W/media/srt/cs.srt" -i "$W/media/srt/forced.srt" -t 300 \
    -map 0:v -map 0:a -map 1 -map 2 -map 3 -c copy -c:s srt \
    -metadata:s:s:0 language=eng -metadata:s:s:0 title="English [CC]" \
    -metadata:s:s:1 language=cze -metadata:s:s:1 title="Čeština" \
    -metadata:s:s:2 language=cze -metadata:s:s:2 title="Čeština[Forced]" -disposition:s:s:2 forced \
    "$SUBS" || echo "the subtitle film could not be made"
fi

# --- the AVD (created once)
mkdir -p "$W/uhome" "$W/avdhome"
if [ ! -d "$W/avdhome/tv.avd" ]; then
  echo no | ANDROID_AVD_HOME="$W/avdhome" JAVA_HOME=${JAVA_HOME:-/opt/jdk-25} $SDK/cmdline-tools/latest/bin/avdmanager create avd \
    -n tv -k "system-images;android-34;android-tv;x86" -d tv_1080p --force >/dev/null 2>&1 || { echo "cannot create the AVD"; exit 1; }
fi
adb kill-server >/dev/null 2>&1; adb start-server >/dev/null 2>&1
chown -R $NOBODY:nogroup "$W/uhome" "$W/avdhome"

# --- backend, model, film stubs (all on loopback)
rm -rf "$W/data"; mkdir -p "$W/data"
sed -e "s#@@W@@#$W#g" -e "s#@@TOKEN_SHA@@#$(printf %s happy-path-token | sha256sum | cut -d' ' -f1)#" \
    "$REPO/scripts/happy_path/config.toml.in" > "$W/config.toml"
export UTUBOT_SECRETS_KEY=$(python3 -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())")
export UTUBOT_CONFIG=$W/config.toml
(cd "$REPO/ai-backend" && uv sync --quiet --offline >/dev/null 2>&1 || true)
python3 "$REPO/scripts/emulator_mock_films.py" --port $FILMS_PORT --media "$W/media/film.mp4" --subs-media "$SUBS" --duration-s 300 >"$RUN/films.log" 2>&1 & PIDS+=($!)
(cd "$REPO/ai-backend" && exec uv run --offline python ../scripts/happy_path/backend.py model $MODEL_PORT 3) >"$RUN/model.log" 2>&1 & PIDS+=($!)
(cd "$REPO/ai-backend" && exec uv run --offline python ../scripts/happy_path/backend.py serve "$W/config.toml" $BACKEND_PORT) >"$RUN/backend.log" 2>&1 & PIDS+=($!)
for _ in $(seq 60); do curl -sf -H "Authorization: Bearer happy-path-token" localhost:$BACKEND_PORT/v1/me >/dev/null && break; sleep 0.5; done
curl -sf -X POST -H "Authorization: Bearer happy-path-token" -H 'content-type: application/json' \
  -d '{"email":"viewer@example.com","password":"fixture"}' localhost:$BACKEND_PORT/v1/films/stremio/login >/dev/null \
  || { echo "backend did not come up or the Stremio fixture login failed"; exit 1; }
echo "stubs up after $(( $(ts) - START )) s"

# --- the emulator, as uid nobody
env "${EMU_ENV[@]}" setpriv --reuid=$NOBODY --regid=$NOBODY --groups="$(getent group kvm | cut -d: -f3)" \
  $SDK/emulator/emulator -avd tv -port "$EMU_PORT" -no-window -no-audio -no-snapshot -wipe-data -no-boot-anim \
  -memory 2048 -cores 2 -dns-server 127.0.0.1 -gpu swiftshader_indirect >"$RUN/emulator.log" 2>&1 & PIDS+=($!)
SERIAL=emulator-$EMU_PORT
for _ in $(seq 240); do
  [ "$(adb -s $SERIAL shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break; sleep 1
done
[ "$(adb -s $SERIAL shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] || { echo "emulator did not boot"; exit 1; }
echo "emulator booted after $(( $(ts) - START )) s"
adb -s $SERIAL shell settings put global window_animation_scale 0
adb -s $SERIAL shell settings put global transition_animation_scale 0
adb -s $SERIAL shell settings put global animator_duration_scale 0

HP_ADB_HOME="$W/uhome" HP_SERIAL=$SERIAL HP_RUN=$RUN HP_APK=$APK HP_REPO=$REPO HP_RESULTS=$RESULTS HP_START=$START HP_WORK=$W \
HP_FILMS=$FILMS_PORT HP_BACKEND=$BACKEND_PORT HP_ONLY=$ONLY \
  python3 "$REPO/scripts/happy_path/run.py"
RC=$?
echo "total $(( $(ts) - START )) s, exit $RC"
exit $RC
