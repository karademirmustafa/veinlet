#!/bin/sh
# Compares one page service on one processor core: ./load.sh NAME PORT SMALL COMMAND...
# SMALL is the size in bytes of `/` without the list, or 0 when the service never leaves it out.
# The API runs already, and API_URL names it. Needs Linux, curl, jq and oha.
set -eu
name=$1 port=$2 small=$3
shift 3
origin=http://127.0.0.1:$port
export PORT="$port" HOST=127.0.0.1 HOSTNAME=127.0.0.1 NODE_ENV=production

began=$(date +%s%N)
taskset -c 0 "$@" >/dev/null 2>&1 &
pid=$!
trap 'kill $pid' EXIT
until curl -sfo /dev/null "$origin/directory"; do sleep 0.005; done
start=$((($(date +%s%N) - began) / 1000000))

memory() { awk -v field="$1:" '$1 == field { printf "%.1f", $2 / 1024 }' "/proc/$pid/status"; }
fire() { taskset -c 1-3 oha --no-tui --output-format json -H 'Accept-Encoding: gzip' "$@"; }
sleep 1
idle=$(memory VmRSS)
for path in / /directory; do
    full=$(curl -s -o /dev/null -w '%{size_download}' -H 'Accept-Encoding: gzip' "$origin$path")
    fire -c 32 -z 4s "$origin$path" >/dev/null # Node.js compiles busy code while it runs.
    for _ in 1 2 3; do fire -c 32 -z 3s "$origin$path"; done | jq -sc --arg name "$name" --arg path "$path" --argjson full "$full" \
        --argjson small "$([ "$path" = / ] && echo "$small" || echo 0)" '
        {$name, $path, per_second: (map(.summary.requestsPerSec | round) | sort), statuses: (map(.statusCodeDistribution | keys) | add | unique),
         complete: (map(if $small > 0 then (.summary.sizePerRequest - $small) / ($full - $small) else 1 end) | min), bytes: $full}'
    fire -z 3s -c 1 "$origin$path" | jq -c '{one_visitor_at_a_time: (.summary.requestsPerSec | round)}'
    fire -c 32 -z 10s -q 50 --latency-correction "$origin$path" | jq -c '{at_50_per_second: {p50_ms: (.latencyPercentiles.p50 * 1000), p99_ms: (.latencyPercentiles.p99 * 1000)}}'
done
jq -nc --arg name "$name" --argjson start "$start" --argjson idle "$idle" --argjson peak "$(memory VmHWM)" '{$name, start_ms: $start, $idle, $peak}'
