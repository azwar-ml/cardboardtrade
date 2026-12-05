#!/usr/bin/env bash
set -euo pipefail

launcher=$(realpath -- "$(dirname -- "${BASH_SOURCE[0]}")/../linux-pilot.sh")
if [[ ${1:-} != isolated ]]; then
  exec unshare -Urn bash "$0" isolated
fi

scratch=$(mktemp -d)
tracked=
unrelated=
cleanup() {
  local pid
  for pid in "$tracked" "$unrelated"; do
    if [[ -n $pid ]]; then kill "$pid" 2>/dev/null || true; fi
  done
  python3 - "$scratch" <<'PY'
import shutil
import sys

shutil.rmtree(sys.argv[1])
PY
}
trap cleanup EXIT

export CARDBOARD_PILOT_BASE="$scratch"
mkdir -p "$scratch/runtime-312/bin" "$scratch/local-runs"
ln -s "$(command -v python3)" "$scratch/runtime-312/bin/python"
boot=$(< /proc/sys/kernel/random/boot_id)
sleep 60 &
tracked=$!
sleep 60 &
unrelated=$!
stat=$(< "/proc/$tracked/stat")
read -ra fields <<< "${stat##*) }"

# The pointer deliberately refers to a release that does not exist.
printf '%s\n' "$scratch/missing-build" > "$scratch/latest-quote-pilot"
{
  printf '%s backend %s:%s\n' "$tracked" "$boot" "${fields[19]}"
  # Simulate a stale record containing an unrelated PID with a different start time.
  printf '%s frontend %s:0\n' "$unrelated" "$boot"
} > "$scratch/local-runs/pilot.pids"

"$launcher" stop
if wait "$tracked"; then
  echo "The tracked process unexpectedly exited without SIGTERM." >&2
  exit 1
else
  test "$?" -eq 143
fi
tracked=
kill -0 "$unrelated"
test ! -e "$scratch/local-runs/pilot.pids"
echo "Protected the unrelated PID and stopped the tracked process without the release pointer."
