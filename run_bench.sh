#!/bin/sh
# Runs the whole bench: each Nginx configuration against the same storm, spread over 10, 100 and 400 addresses.
# usage: ./run_bench.sh                                every configuration and spread, plus observe mode (about 35 minutes)
#        ./run_bench.sh <variant> <spread> [seconds]   one run, e.g. ./run_bench.sh shield-njs 100 30
# variants: baseline, shield, shield-njs, observe. Raw results go to results/raw/<variant>-<spread>[-<seconds>s]/.
set -eu
cd "$(dirname "$0")"
DURATION=${DURATION:-90}
RATE=${RATE:-20}
if docker compose version >/dev/null 2>&1; then DC="docker compose"; else DC="docker-compose"; fi

usage() { echo "usage: ./run_bench.sh                               (full bench)" >&2
          echo "       ./run_bench.sh <variant> <spread> [seconds]  variant: baseline, shield, shield-njs, observe" >&2; exit 2; }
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
  $DC stop edge app >/dev/null 2>&1 || true
  mkdir -p runtime results/raw
  : > runtime/next-hits.jsonl
  : > runtime/access.jsonl
  VARIANT=$variant $DC up -d --force-recreate --wait edge app >/dev/null
  $DC exec -T edge nginx -t -c "/etc/nginx/bench/$variant.conf" 2>&1 | tail -1
  $DC run --rm replay --run "$run" --variant "$variant" --spread "$spread" --rate "$RATE" --duration "$dur"
}

case $# in
  0) ;;
  2|3) valid "$1" "$2" "${3:-$DURATION}" ;;
  *) usage ;;
esac
$DC --profile replay build -q
./tools/record_versions.sh
if [ $# -ge 2 ]; then
  one "$@"
else
  for v in baseline shield shield-njs; do for s in 10 100 400; do one "$v" "$s"; done; done
  one observe 100
fi
$DC stop >/dev/null
python3 tools/summarize.py results
