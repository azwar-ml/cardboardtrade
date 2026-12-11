#!/usr/bin/env bash
set -euo pipefail
umask 077

repo=$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/.." && pwd -P)
base=${CARDBOARD_PILOT_BASE:-"$HOME/.local/share/cardboardtrade"}
data=${CARDBOARD_PILOT_DATA:-"$repo/frontend/data"}
runtime="$base/runtime-312/bin/python"
state="$base/local-runs"
pid_file="$state/pilot.pids"
api_url=http://127.0.0.1:8580
web_url=http://127.0.0.1:3580
boot_id=$(< /proc/sys/kernel/random/boot_id)
mkdir -p -- "$state"

status() {
  curl -fsS --max-time 3 "$api_url/readyz" || return 1
  printf '\nConsole '
  curl -fsSL --max-time 3 -o /dev/null -w '%{http_code}\n' "$web_url/console/login"
}

process_identity() {
  local pid=$1 stat
  local -a fields
  IFS= read -r stat 2>/dev/null < "/proc/$pid/stat" || return 1
  # Strip the parenthesized command name before taking field 22 (start time).
  read -ra fields <<< "${stat##*) }"
  [[ ${fields[0]:-Z} != Z && ${fields[0]:-X} != X && -n ${fields[19]:-} ]] || return 1
  printf '%s:%s\n' "$boot_id" "${fields[19]}"
}

signal_pilot() {
  # A pidfd keeps the signal bound to the same process even if its PID is reused.
  "$runtime" - "$1" "$2" <<'PILOT_SIGNAL'
import os
import signal
import sys
from pathlib import Path

pid, expected = int(sys.argv[1]), sys.argv[2]
try:
    descriptor = os.pidfd_open(pid)
except ProcessLookupError:
    sys.exit(0)
try:
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if f"{boot}:{fields[19]}" == expected:
        signal.pidfd_send_signal(descriptor, signal.SIGTERM)
except (FileNotFoundError, ProcessLookupError):
    pass
finally:
    os.close(descriptor)
PILOT_SIGNAL
}

check_ports_clear() {
  local listening
  listening=$(ss -ltnH '( sport = :3580 or sport = :8580 )') || return 1
  if [[ -n $listening ]]; then
    echo "Port 3580 or 8580 is still in use. Pilot startup is paused." >&2
    return 1
  fi
}

stop_pilot() {
  local pid component identity extra current
  local -a pids=() identities=()
  if [[ -f $pid_file ]]; then
    while read -r pid component identity extra; do
      if [[ ! $pid =~ ^[1-9][0-9]*$ || ! $component =~ ^(frontend|backend)$ || -n $extra ]]; then
        echo "Invalid pilot process record. See $pid_file." >&2
        return 1
      fi
      current=$(process_identity "$pid") || continue
      if [[ -z $identity ]]; then
        echo "PID $pid belongs to an older launcher record. Verify and stop it before upgrading." >&2
        return 1
      fi
      if [[ $current == "$identity" ]]; then
        pids+=("$pid")
        identities+=("$identity")
      fi
    done < "$pid_file"
  fi

  local index live
  local signal_failed=0
  for index in "${!pids[@]}"; do
    signal_pilot "${pids[index]}" "${identities[index]}" || signal_failed=1
  done
  for _ in {1..40}; do
    live=0
    for index in "${!pids[@]}"; do
      if [[ $(process_identity "${pids[index]}") == "${identities[index]}" ]]; then
        live=1
      fi
    done
    if (( ! live )); then break; fi
    sleep .25
  done

  if (( live || signal_failed )); then
    echo "Could not verify pilot shutdown. Process records are still in $pid_file." >&2
    return 1
  fi
  check_ports_clear || return 1
  if [[ -f $pid_file ]]; then
    unlink -- "$pid_file"
  fi
}

launch_app() {
  local component=$1 pid identity
  shift
  (cd "$build/build-src/$component" && exec setsid "$@") >"$state/pilot-$component.log" 2>&1 </dev/null 9>&- &
  pid=$!
  identity=$(process_identity "$pid") || return 1
  printf '%s %s %s\n' "$pid" "$component" "$identity" >> "$pid_file"
}

start() {
  local build
  build=$(realpath -e -- "$(< "$base/latest-quote-pilot")") || return 1
  data=$(realpath -e -- "$data") || return 1
  [[ -r "$data/trade.db" && -r "$repo/frontend/.env.local" && -r "$build/pilot.env" && -x $runtime ]]
  (cd "$build" && sha256sum --check --quiet SHA256SUMS)
  (cd "$build/build-src/frontend" && node scripts/console-build.mjs --check)
  stop_pilot

  set -a
  source "$build/pilot.env"
  export TRADE_DATA_DIR="$data" CARDBOARD_PROFILE=store CARDBOARD_DISABLE_PROVIDERS=1 STOCK_EMAIL_MODE=mock
  export SUPPLIER_EMAIL_MODE=mock STOCK_INBOUND_AUTHORIZED=false STOCK_LIVE_SEND_AUTHORIZATION=
  export CARDBOARD_QUOTE_PILOT=1 CARDBOARD_RUN_MIGRATIONS=0 CARDBOARD_RUN_RECOVERY=0
  export BACKEND_URL="$api_url" DISCOVERY_ADMIN_ORIGINS="$web_url" SUPPLIER_PUBLIC_URL="$web_url"
  set +a

  : > "$pid_file"
  if launch_app backend "$runtime" -m uvicorn main:app --host 127.0.0.1 --port 8580 &&
     launch_app frontend node --env-file="$repo/frontend/.env.local" node_modules/next/dist/bin/next start -H 127.0.0.1 -p 3580; then
    local pid component identity failed
    for _ in {1..30}; do
      failed=0
      while read -r pid component identity; do
        [[ $(process_identity "$pid") == "$identity" ]] || failed=1
      done < "$pid_file"
      if (( failed )); then break; fi
      if status >/dev/null 2>&1; then
        echo "Private pilot is ready at $web_url/console/login"
        return
      fi
      sleep 1
    done
  fi
  echo "Pilot startup failed. See $state/pilot-backend.log and pilot-frontend.log." >&2
  stop_pilot || return 1
  return 1
}

run_tests() {
  local output
  output="$(mktemp -d "$state/test.XXXXXXXX")"
  "$runtime" - "$data/trade.db" "$output/trade.db" <<'PY'
import sqlite3
import sys
from pathlib import Path

source = Path(sys.argv[1]).resolve().as_uri() + '?mode=ro'
with sqlite3.connect(source, uri=True) as original, sqlite3.connect(sys.argv[2]) as copy:
    original.backup(copy)
    assert copy.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
PY
  echo "Offline test output: $output"
  (
    cd "$repo/backend"
    unshare -Urn env -i PATH="$PATH" HOME="$HOME" TRADE_DATA_DIR="$output" \
      CARDBOARD_DISABLE_PROVIDERS=1 STOCK_EMAIL_MODE=mock PYTHONDONTWRITEBYTECODE=1 \
      "$runtime" -m pytest -q -p no:cacheprovider tests/test_export_quotes.py tests/test_pricing_policy.py tests/test_console_roles.py
  ) 2>&1 | tee "$output/backend.log"
  (
    cd "$repo/frontend"
    node --test scripts/pricing-math.test.mjs scripts/console-build.test.mjs
  ) 2>&1 | tee "$output/frontend.log"
}

case "${1:-}" in
  start|stop|status)
    # Serialize operators, but close the lock descriptor in the app processes.
    exec 9>"$state/launcher.lock"
    flock -x 9
    case "$1" in
      start) start ;;
      stop) stop_pilot && echo "Private pilot stopped." ;;
      status) status ;;
    esac
    ;;
  test) run_tests ;;
  *) echo "Usage: $0 {start|status|stop|test}" >&2; exit 2 ;;
esac
