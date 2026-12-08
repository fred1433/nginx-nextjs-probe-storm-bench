#!/bin/sh
# Writes results/versions.json: the exact versions and container limits the bench ran with.
set -eu
cd "$(dirname "$0")/.."
if docker compose version >/dev/null 2>&1; then DC="docker compose"; else DC="docker-compose"; fi
NGINX=$(docker run --rm --entrypoint nginx nginx:1.31.10 -v 2>&1 | sed 's/.*nginx\///')
NJS=$(docker run --rm --entrypoint sh nginx:1.31.10 -c 'echo $NJS_VERSION')
NODE=$(docker run --rm --entrypoint node probe-storm-bench/app:1 -v)
NEXT=$(docker run --rm --entrypoint node probe-storm-bench/app:1 -p "require('next/package.json').version")
REACT=$(docker run --rm --entrypoint node probe-storm-bench/app:1 -p "require('react/package.json').version")
PY=$(docker run --rm --entrypoint python probe-storm-bench/replay:1 -V | sed 's/Python //')
HOSTCPU=$(docker info --format '{{.NCPU}}')
HOSTMEM=$(docker info --format '{{.MemTotal}}')
cat > results/versions.json <<JSON
{"nginx": "$NGINX", "njs": "$NJS", "node": "$NODE", "next": "$NEXT", "react": "$REACT", "python_replay": "$PY",
 "app_container": {"cpus": 1.0, "memory": "768m", "next_mode": "next build + next start (production)"},
 "edge_container": {"cpus": 1.0, "memory": "256m", "worker_processes": 2},
 "docker_vm": {"cpus": $HOSTCPU, "memory_bytes": $HOSTMEM}}
JSON
echo "versions -> results/versions.json"
