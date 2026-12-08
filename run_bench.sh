#!/bin/sh
# Runs the whole bench: each Nginx configuration against the same storm, spread over 10, 100 and 400 addresses.
# usage: ./run_bench.sh                                every configuration and spread, observe mode, and the
#                                                      shared-address scenario (about 40 minutes)
#        ./run_bench.sh <variant> <spread> [seconds]   one storm run, e.g. ./run_bench.sh shield-njs 100 30
#        ./run_bench.sh shared <variant> [seconds]     the shared-address scenario, no storm (60 s by default)
# variants: baseline, shield, shield-njs, observe. Raw results go to results/raw/<variant>-<spread>[-<seconds>s]/.
set -eu
cd "$(dirname "$0")"
DURATION=${DURATION:-90}
RATE=${RATE:-20}
if docker compose version >/dev/null 2>&1; then DC="docker compose"; else DC="docker-compose"; fi

usage() { echo "usage: ./run_bench.sh                               (full bench)" >&2
          echo "       ./run_bench.sh <variant> <spread> [seconds]  variant: baseline, shield, shield-njs, observe" >&2
          echo "       ./run_bench.sh shared <variant> [seconds]    shared-address scenario" >&2; exit 2; }
valid() {
  case "$1" in baseline|shield|shield-njs|observe) ;; *) echo "unknown variant: $1" >&2; usage;; esac
  case "$2" in ''|*[!0-9]*) echo "spread must be a number of addresses, e.g. 100" >&2; usage;; esac
  [ "$2" -ge 1 ] && [ "$2" -le 1000 ] || { echo "spread must be between 1 and 1000" >&2; usage; }
  case "$3" in ''|*[!0-9]*) echo "seconds must be a whole number, e.g. 30" >&2; usage;; esac
  [ "$3" -ge 5 ] || { echo "seconds must be at least 5" >&2; usage; }
}

one() {
  variant=$1; spread=$2; dur=${3:-$DURATION}
  run="$variant-$spread"
  [ "$dur" = "$DURATION" ] || run="$run-${dur}s"
  echo "== $run ($dur s at $RATE requests per second)"
  start "$variant"
  $DC run --rm replay --run "$run" --variant "$variant" --spread "$spread" --rate "$RATE" --duration "$dur"
}

start() {  # start Nginx with one configuration, empty logs
  $DC stop edge app >/dev/null 2>&1 || true
  mkdir -p runtime results/raw
  : > runtime/next-hits.jsonl
  : > runtime/access.jsonl
  VARIANT=$1 $DC up -d --force-recreate --wait edge app >/dev/null
  $DC exec -T edge nginx -t -c "/etc/nginx/bench/$1.conf" 2>&1 | tail -1
}

shared() {
  variant=$1; dur=${2:-60}
  run="shared-errors-$variant"
  echo "== $run ($dur s, no storm)"
  start "$variant"
  $DC run --rm replay --run "$run" --variant "$variant" --scenario shared-errors --duration "$dur"
}

case $# in
  0) ;;
  2|3) if [ "$1" = shared ]; then valid "$2" 1 "${3:-60}"; else valid "$1" "$2" "${3:-$DURATION}"; fi ;;
  *) usage ;;
esac
$DC --profile replay build -q
./tools/record_versions.sh
if [ $# -ge 2 ] && [ "$1" = shared ]; then
  shared "$2" "${3:-60}"
elif [ $# -ge 2 ]; then
  one "$@"
else
  for v in baseline shield shield-njs; do for s in 10 100 400; do one "$v" "$s"; done; done
  one observe 100
  for v in shield shield-njs; do shared "$v"; done
fi
$DC stop >/dev/null
python3 tools/summarize.py results
