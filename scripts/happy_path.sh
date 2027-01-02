#!/usr/bin/env bash
# The happy-path suite: one command that installs an x86 debug APK on an emulator and walks the screens a viewer uses.
#
#     scripts/happy_path.sh <apk> [--only STEP[,STEP...]] [--keep] [--tablet]
#
# What it stands up (nothing reaches the internet; no YouTube, Stremio, Real-Debrid or Cinemeta is contacted):
#   - the real ai-backend of this checkout (scripts/happy_path/backend.py): Stremio's HTTP replaced by fixtures, the editor model by the
#     mock model server, `[youtube] offline` (recorded cassettes answer metadata and captions, the media archive answers the demo video's audio and video);
#   - scripts/emulator_mock_films.py: the catalogue, the streams add-on, subtitles, the film file (the archived demo media bytes) and YouTube's search;
#   - an Android TV emulator as uid nobody, with the loopback-only firewall rule of that uid (added if missing, removed again only
#     when this run added it).
# Everything runs under the Android lock (/tmp/utubot-android.lock) and the emulator lock (/tmp/utubot-emulator.lock,
# taken before the emulator and held for the run: one emulator at a time on this host). Both are taken before any work
# and held on fds the children inherit. Exit 0 and a pass file only when every step passed; 5 when the emulator lock is
# held by another run or cannot be opened; 7 when the Android lock is held past HP_LOCK_WAIT_S or cannot be opened;
# 8 when a stub, adb or emulator port is held by a process of another run (only without a network of its own, which
# root always makes) — the suite needs the ports to itself, and a run on held ports would judge this release on the other run's stubs and emulator (UTB-3078);
# 1 when the emulator did not boot or a step failed.
#
#   HP_WORK        working directory (default /tmp/utubot-happy-path): logs, screenshots, data, the emulator's home
#   HP_RESULTS     where the signed-off pass file goes (default /root/code/temp/happy-path)
#   HP_AVD_PORT    console port of the emulator (default 5554; adb serial emulator-<port>)
#   HP_ADB_PORT, HP_FILMS_PORT, HP_BACKEND_PORT, HP_MODEL_PORT alternate the adb server and the three stub ports
#   HP_EMU_RETRIES boot attempts after the first (default 0; the release gate asks for one, scripts/happy_path/emulator_up.sh)
#   HP_EMU_LOCKED  1 when the caller already holds the emulator lock on an inherited fd (the release gate does, and runs
#                  the suite with it): the suite then keeps that lock instead of taking it again
#   HP_LOCKED      1 when the caller already holds the Android lock on an inherited fd (the release gate does, and runs
#                  the suite with it): the suite then keeps that lock instead of taking it again
#   HP_LOCK_WAIT_S how long the Android lock may be waited for (default 3600)
set -uo pipefail

ARGS=("$@")
APK=${1:-}
[ -f "$APK" ] || { echo "usage: scripts/happy_path.sh <x86 debug apk> [--only STEP,...] [--keep] [--tablet]" >&2; exit 2; }
APK=$(readlink -f "$APK")
shift
ONLY=""; KEEP=0; TABLET=0
while [ $# -gt 0 ]; do
  case "$1" in
    --only) ONLY=$2; shift 2 ;;
    --keep) KEEP=1; shift ;;
    --tablet) TABLET=1; shift ;;
    *) echo "unknown argument $1" >&2; exit 2 ;;
  esac
done
AVD=tv
[ "$TABLET" = 1 ] && AVD=tablet

REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/scripts/happy_path/emulator_up.sh"
LOCK=/tmp/utubot-android.lock
# The Android lock is taken before any work and held for the run, on an fd the children inherit; the release gate
# takes it before its build and hands it over (HP_LOCKED=1), so the suite keeps that lock instead of taking it a
# second time. It is waited for, bounded: this is the run that may wait for the host.
if [ -z "${HP_LOCKED:-}" ]; then
  hp_lock 8 "$LOCK" "${HP_LOCK_WAIT_S:-3600}" || exit 7
fi
# The emulator lock is taken before any work: a host that already runs an emulator fails at once instead of
# racing it for memory (UTB-1272). Order is always the Android lock, then this one. The release gate takes it
# before its build and hands it over (HP_EMU_LOCKED=1 on the inherited fd 9), so hp_emu_lock keeps that instead.
hp_emu_lock || { echo "this suite needs the emulator lock $HP_EMU_LOCK (the reason is above)"; exit 5; }

W=${HP_WORK:-/tmp/utubot-happy-path}
# Root runs the suite in a network namespace of its own: the stub, adb and emulator ports are fixed, and other jobs of
# this host use the same ones (they held them for half an hour on 29 Dec, and one of their drivers pressed BACK in this
# suite's emulator the night before, UTB-3078). In its own namespace nobody else can hold a port or reach the emulator,
# and there is no route out. The dependency sync is the one step that may need the network, so it runs first. The two
# lock fds pass through the exec. Another uid cannot make a namespace: it keeps the port check below.
if [ "$(id -u)" = 0 ] && [ -z "${HP_NETNS:-}" ]; then
  mkdir -p "$W"
  . "$REPO/scripts/happy_path/backend_up.sh"
  hp_sync_backend "$REPO/ai-backend" "$W/uv-sync.log" || { hp_fail_backend "$W/uv-sync.log" "the dependency sync failed"; exit 1; }
  export HP_NETNS=1 HP_LOCKED=1 HP_EMU_LOCKED=1
  exec unshare --net -- bash "$REPO/scripts/happy_path.sh" "${ARGS[@]}"
fi
[ -z "${HP_NETNS:-}" ] || ip link set lo up || { echo "the suite's own network has no loopback" >&2; exit 1; }
RESULTS=${HP_RESULTS:-/root/code/temp/happy-path}
EMU_PORT=${HP_AVD_PORT:-5554}
ADB_PORT=${HP_ADB_PORT:-5199}
FILMS_PORT=${HP_FILMS_PORT:-18851}
BACKEND_PORT=${HP_BACKEND_PORT:-18852}
MODEL_PORT=${HP_MODEL_PORT:-18853}
export HP_FILMS_PORT=$FILMS_PORT
SDK=/opt/android-sdk
NOBODY=65534
FW_RULE=(! -o lo -m owner --uid-owner $NOBODY -j REJECT --reject-with icmp-port-unreachable)
RUN=$W/run-$(date +%Y%m%d-%H%M%S)
mkdir -p "$W" "$RUN/shots" "$RESULTS"
LOG=$RUN/suite.log
exec > >(tee -a "$LOG") 2>&1
echo "happy path: apk=$APK repo=$(git -C "$REPO" rev-parse --short HEAD) run=$RUN"

# The host must be the suite's alone: the stub, adb and emulator ports are fixed, and a process of another run
# holding one means this run would walk the other run's stubs and emulator and judge this release on them
# (0.3.261, UTB-3078: a stub port held by another run made the suite test against a stale server). Refuse at once;
# the train reads the refusal as no verdict and tries the host again later. Nothing was started yet: no cleanup.
for port in "$FILMS_PORT" "$BACKEND_PORT" "$MODEL_PORT" "$ADB_PORT" "$EMU_PORT"; do
  if hp_port_busy "$port"; then
    echo "port $port is held by another run ($(fuser "$port/tcp" 2>/dev/null | tr -s ' ')); the suite needs the host's ports to itself" >&2
    exit 8
  fi
done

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
  pkill -u $NOBODY -f "qemu-system.*-avd $AVD" 2>/dev/null
  [ "$KEEP" = 0 ] && adb kill-server >/dev/null 2>&1
  if [ "$FW_ADDED" = 1 ]; then iptables -D OUTPUT "${FW_RULE[@]}"; echo "firewall rule removed (this run added it)"; fi
}
trap cleanup EXIT

ts() { date +%s; }
START=$(ts)

# --- firewall: the emulator's uid has no route out
if iptables -C OUTPUT "${FW_RULE[@]}" 2>/dev/null; then echo "firewall: rule for uid $NOBODY already in place"
else iptables -A OUTPUT "${FW_RULE[@]}" && FW_ADDED=1 && echo "firewall: rule for uid $NOBODY added"; fi

# --- the film file (a 5 minute test pattern, kept between runs) and its audio-only track for the archive
mkdir -p "$W/media"
[ -f "$W/media/film.mp4" ] || ffmpeg -loglevel error -f lavfi -i testsrc=size=640x360:rate=25 -f lavfi -i sine=frequency=440 -t 300 \
  -c:v libx264 -preset ultrafast -pix_fmt yuv420p -c:a aac -movflags +faststart "$W/media/film.mp4"
[ -f "$W/media/demo.m4a" ] || ffmpeg -loglevel error -i "$W/media/film.mp4" -vn -c:a copy "$W/media/demo.m4a"

# --- the AVD (created once)
mkdir -p "$W/uhome" "$W/avdhome"
if [ ! -d "$W/avdhome/$AVD.avd" ]; then
  echo no | ANDROID_AVD_HOME="$W/avdhome" JAVA_HOME=${JAVA_HOME:-/opt/jdk-25} $SDK/cmdline-tools/latest/bin/avdmanager create avd \
    -n "$AVD" -k "system-images;android-34;android-tv;x86" -d tv_1080p --force >/dev/null 2>&1 || { echo "cannot create the AVD"; exit 1; }
fi
if [ "$TABLET" = 1 ]; then
  cfg="$W/avdhome/tablet.avd/config.ini"
  sed -i -e 's/^hw.lcd.width *=.*/hw.lcd.width = 1920/' -e 's/^hw.lcd.height *=.*/hw.lcd.height = 1200/' \
    -e 's/^hw.lcd.density *=.*/hw.lcd.density = 240/' -e 's/^hw.screen *=.*/hw.screen = multi-touch/' \
    -e 's/^hw.initialOrientation *=.*/hw.initialOrientation = landscape/' "$cfg"
fi
# The adb server must not inherit the two lock fds: a kept server would hold them after this run (UTB-1272).
adb kill-server >/dev/null 2>&1; adb start-server >/dev/null 2>&1 8>&- 9>&-
EMU_USER=()
if [ "$(id -u)" = 0 ]; then
  chown -R $NOBODY:nogroup "$W/uhome" "$W/avdhome"
  EMU_USER=(setpriv --reuid=$NOBODY --regid=$NOBODY --groups="$(getent group kvm | cut -d: -f3)")
fi

# --- backend, model, film stubs (all on loopback)
rm -rf "$W/data"; mkdir -p "$W/data"
sed -e "s#@@W@@#$W#g" -e "s#18852#$BACKEND_PORT#g" -e "s#18851#$FILMS_PORT#g" -e "s#18853#$MODEL_PORT#g" \
    -e "s#@@TOKEN_SHA@@#$(printf %s happy-path-token | sha256sum | cut -d' ' -f1)#" \
    "$REPO/scripts/happy_path/config.toml.in" > "$W/config.toml"
export UTUBOT_SECRETS_KEY=$(python3 -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())")
export UTUBOT_CONFIG=$W/config.toml
. "$REPO/scripts/happy_path/backend_up.sh"
[ -n "${HP_NETNS:-}" ] || hp_sync_backend "$REPO/ai-backend" "$RUN/uv-sync.log" || { hp_fail_backend "$RUN/uv-sync.log" "the dependency sync failed"; exit 1; }
# The demo media enters the media archive as `utubot_demo`'s recorded audio and video (the large file stays in the archive, not git).
ARCHIVE_MEDIA=$(cd "$REPO/ai-backend" && .venv/bin/python3 ../scripts/happy_path/backend.py seed "$W/config.toml" "$W/media/demo.m4a" "$W/media/film.mp4") \
  || { echo "the recorded demo media could not be stored in the media archive"; exit 1; }
# The stubs run the synced venv's python directly, not `uv run`: uv keeps the server it started as a child, and
# cleanup's kill reaches only the wrapper — the child would hold the stub port for the next run (UTB-3078).
python3 "$REPO/scripts/emulator_mock_films.py" --port $FILMS_PORT --media "$ARCHIVE_MEDIA" --duration-s 300 >"$RUN/films.log" 2>&1 & PIDS+=($!)
(cd "$REPO/ai-backend" && exec .venv/bin/python3 ../scripts/happy_path/backend.py model $MODEL_PORT 3) >"$RUN/model.log" 2>&1 & MODEL_PID=$!; PIDS+=($MODEL_PID)
(cd "$REPO/ai-backend" && exec .venv/bin/python3 ../scripts/happy_path/backend.py serve "$W/config.toml" $BACKEND_PORT "$W/media/demo.m4a" "$W/media/film.mp4") >"$RUN/backend.log" 2>&1 & BACKEND_PID=$!; PIDS+=($BACKEND_PID)
hp_wait_model $MODEL_PORT $MODEL_PID $HP_BACKEND_START_TIMEOUT_S || { rc=$?; echo "the model stub did not start"; exit "$rc"; }
hp_wait_backend $BACKEND_PORT $BACKEND_PID $HP_BACKEND_START_TIMEOUT_S || { hp_fail_backend "$RUN/backend.log" "no answer on $HP_BACKEND_HEALTH_PATH within ${HP_BACKEND_START_TIMEOUT_S} s"; exit 1; }
curl -sf -X POST -H "Authorization: Bearer happy-path-token" -H 'content-type: application/json' \
  -d '{"email":"viewer@example.com","password":"fixture"}' localhost:$BACKEND_PORT/v1/films/stremio/login >/dev/null \
  || { echo "the Stremio fixture login failed"; exit 1; }
echo "stubs up after $(( $(ts) - START )) s"

# --- the emulator, as uid nobody, under the emulator lock (one emulator at a time on this host)
SERIAL=emulator-$EMU_PORT
HP_EMU_PORT=$EMU_PORT
HP_EMU_LAUNCH=(env "${EMU_ENV[@]}" "${EMU_USER[@]}"
  "$SDK/emulator/emulator" -avd "$AVD" -port "$EMU_PORT" -no-window -no-audio -no-snapshot -wipe-data -no-boot-anim
  -memory 2048 -cores 2 -dns-server 127.0.0.1 -gpu swiftshader_indirect)
hp_emu_up "$SERIAL" "$RUN" || { echo "emulator did not boot"; exit 1; }
PIDS+=("$HP_EMU_PID")
echo "emulator booted after $(( $(ts) - START )) s"
adb -s $SERIAL shell settings put global window_animation_scale 0
adb -s $SERIAL shell settings put global transition_animation_scale 0
adb -s $SERIAL shell settings put global animator_duration_scale 0
if [ "$TABLET" = 1 ]; then
  # The Android TV framework maps the emulator's physical 240 dpi to a density by the display diagonal (329 on 1920x1200).
  # Force the app to draw at the tablet profile's 240 dpi so the layout and the density-derived touch taps match it.
  adb -s $SERIAL shell wm density 240
  adb -s $SERIAL shell settings put system accelerometer_rotation 0
  adb -s $SERIAL shell settings put system user_rotation 0
fi

HP_ADB_HOME="$W/uhome" HP_SERIAL=$SERIAL HP_RUN=$RUN HP_APK=$APK HP_REPO=$REPO HP_RESULTS=$RESULTS HP_START=$START HP_WORK=$W \
HP_FILMS=$FILMS_PORT HP_BACKEND=$BACKEND_PORT HP_ONLY=$ONLY HP_TOUCH=$TABLET \
  python3 "$REPO/scripts/happy_path/run.py"
RC=$?
# HP_WALK names modes of the subtitle sync walk to run after passed steps, on the same emulator (docs/development.md); the gate sets none
if [ "$RC" = 0 ] && [ -n "${HP_WALK:-}" ]; then
  (cd "$REPO/ai-backend" && HP_ADB_HOME="$W/uhome" HP_SERIAL=$SERIAL HP_RUN=$RUN HP_APK=$APK HP_REPO=$REPO HP_WORK=$W HP_SHOTS="$RUN/shots" \
    HP_FILMS=$FILMS_PORT HP_BACKEND=$BACKEND_PORT HP_RESULTS=$RESULTS HP_START=$START HP_ONLY= .venv/bin/python3 ../scripts/happy_path/sync_walk.py $HP_WALK)
  RC=$?
fi
echo "total $(( $(ts) - START )) s, exit $RC"
exit $RC
