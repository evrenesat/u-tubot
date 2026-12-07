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

# hp_wait_backend PORT PID LIMIT_S: poll the health endpoint until it answers; stop early when the process PID has exited.
hp_wait_backend() {
  local port=$1 pid=$2 limit=$3 i
  for ((i = 0; i < limit * 2; i++)); do
    curl -sf "localhost:$port$HP_BACKEND_HEALTH_PATH" >/dev/null && return 0
    kill -0 "$pid" 2>/dev/null || return 1
    sleep 0.5
  done
  return 1
}

# hp_fail_backend LOG REASON: print the failure and the last 30 lines of LOG.
hp_fail_backend() {
  local log=$1 reason=$2
  echo "backend did not start: $reason"
  echo "last 30 lines of $log:"
  tail -n 30 "$log" 2>/dev/null
}
