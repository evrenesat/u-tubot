# Sourced by scripts/happy_path.sh and scripts/happy_path/test_backend_up.sh: sync the backend's dependencies, then wait for it to answer.
# A failure here ends the run at once with "backend did not start" and the end of the relevant log.
#
#   HP_UV                       the uv binary (default uv)
#   HP_BACKEND_START_TIMEOUT_S  how long the health endpoint may take to answer (default 30)
HP_UV=${HP_UV:-uv}
HP_BACKEND_START_TIMEOUT_S=${HP_BACKEND_START_TIMEOUT_S:-30}
HP_BACKEND_HEALTH_PATH=/v1/health

# hp_sync_backend DIR LOG: `uv sync --offline`; when that fails, `uv sync` online (the gate host can reach PyPI). Both outputs go to LOG.
hp_sync_backend() {
  local dir=$1 log=$2
  if (cd "$dir" && "$HP_UV" sync --quiet --offline) >"$log" 2>&1; then
    return 0
  fi
  echo "uv sync --offline failed (log: $log); retrying online"
  if (cd "$dir" && "$HP_UV" sync --quiet) >>"$log" 2>&1; then
    echo "uv sync online succeeded"
    return 0
  fi
  echo "uv sync failed offline and online (log: $log)"
  return 1
}

# hp_pid_alive PID: 0 when the process runs (a zombie counts as gone: it exited, holds no port and answers nothing).
hp_pid_alive() {
  local pid=$1 state
  kill -0 "$pid" 2>/dev/null || return 1
  state=$(sed -n 's/^State:[[:space:]]*\([A-Za-z]\).*/\1/p' "/proc/$pid/status" 2>/dev/null)
  [ "$state" != Z ] && [ "$state" != X ]
}

# hp_wait_backend PORT PID LIMIT_S: poll the health endpoint until it answers; fail at once when the process this
# run started has exited. The process is checked before the endpoint: an answer on the port from a dead start means
# another run's server holds it, and walking the release on those stubs would judge this version on someone else's
# (0.3.261, UTB-3078: the stubs died on a held port, a stale server answered the health check and step 4 failed on
# "The model service is busy").
hp_wait_backend() {
  local port=$1 pid=$2 limit=$3 i
  for ((i = 0; i < limit * 2; i++)); do
    hp_pid_alive "$pid" || { echo "the process this run started (pid $pid) exited before the health endpoint answered" >&2; return 1; }
    curl -sf "localhost:$port$HP_BACKEND_HEALTH_PATH" >/dev/null && return 0
    sleep 0.5
  done
  return 1
}

# hp_wait_model PORT PID LIMIT_S: poll the mock model server's models endpoint until it answers the mock's own model
# list; fail at once when the process this run started has exited. A dead start on a port something else still holds
# is the host not alone (8), as the suite's early port check refuses; a dead start on a free port or no answer is a
# broken stub (1). A foreign server on the model port answered "The model service is busy; try again." and step 4
# timed out on the cut (0.3.276, UTB-3434).
hp_wait_model() {
  local port=$1 pid=$2 limit=$3 i
  for ((i = 0; i < limit * 2; i++)); do
    if ! hp_pid_alive "$pid"; then
      echo "the model stub this run started (pid $pid) exited before its models endpoint answered" >&2
      if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
        echo "port $port is held by another run ($(fuser "$port/tcp" 2>/dev/null | tr -s ' ')); the suite needs the host's ports to itself" >&2
        return 8
      fi
      return 1
    fi
    curl -sf "localhost:$port/v1/models" 2>/dev/null | grep -q '"fast"' && return 0
    sleep 0.5
  done
  echo "the model stub did not answer its own models endpoint on port $port within ${limit} s" >&2
  return 1
}

# hp_fail_backend LOG REASON: print the failure and the last 30 lines of LOG.
hp_fail_backend() {
  local log=$1 reason=$2
  echo "backend did not start: $reason"
  echo "last 30 lines of $log:"
  tail -n 30 "$log" 2>/dev/null
}
