#!/bin/bash
# Measures one page service on one processor core: ./load.sh NAME PORT COMMAND...
# The API runs already, and API_URL names it. Needs Linux, curl, jq and oha.
set -euo pipefail
shopt -s inherit_errexit
name=$1 port=$2
shift 2
origin=http://127.0.0.1:$port
export PORT="$port" HOST=127.0.0.1 HOSTNAME=127.0.0.1 NODE_ENV=production

pid=
stop() { [ -z "$pid" ] || { kill "$pid" && wait "$pid"; } 2>/dev/null || true; }
trap stop EXIT
starts=()
for _ in 1 2 3; do
    stop
    began=$(date +%s%N)
    taskset -c 0 "$@" >/dev/null 2>&1 &
    pid=$!
    until curl -sfo /dev/null "$origin/directory"; do
        kill -0 "$pid" 2>/dev/null || { echo "$name did not start" >&2; exit 1; }
        sleep 0.005
    done
    starts+=($((($(date +%s%N) - began) / 1000000)))
done

memory() { awk -v field="$1:" '$1 == field { printf "%.1f", $2 / 1024 }' "/proc/$pid/status"; }
sleep 1
idle=$(memory VmRSS)

for path in / /directory; do
    # Only two of the three compress by themselves. The kept page is compared without it.
    encoding=$([ "$path" = / ] && echo gzip || echo identity)
    fire() {
        taskset -c 1-3 oha --no-tui --output-format json -H "Accept-Encoding: $encoding" "$@" "$origin$path" | jq -ce '
            if (.statusCodeDistribution | keys) == ["200"] and (.errorDistribution | keys) - ["aborted due to deadline"] == []
            then . else error("wrong answers: \(.statusCodeDistribution) \(.errorDistribution)") end'
    }
    three() { for _ in 1 2 3; do fire "$@"; done | jq -sc "map($value) | sort"; }
    answer=$(curl -s -o /dev/null -w '%{size_download} %header{content-encoding}' -H "Accept-Encoding: $encoding" "$origin$path")
    fire -c 32 -z 4s >/dev/null # Node.js compiles busy code while it runs.
    # A page without its list has another size, so the mean shows whether any was left out.
    value='[(.summary.requestsPerSec | round), .summary.sizePerRequest]' crowd=$(three -c 32 -z 3s)
    value='.summary.requestsPerSec | round' alone=$(three -c 1 -z 3s)
    value='.latencyPercentiles.p99 * 10000 | round / 10' p99=$(three -c 32 -z 5s -q 50 --latency-correction)
    jq -nc --arg name "$name" --arg path "$path" --arg answer "$answer" \
        --argjson crowd "$crowd" --argjson alone "$alone" --argjson p99 "$p99" \
        '{$name, $path, $answer, per_second_32_visitors: ($crowd | map(.[0])), mean_bytes: ($crowd | map(.[1])), per_second_one_visitor: $alone, p99_ms_at_50_per_second: $p99}'
done
jq -nc --arg name "$name" --arg starts "${starts[*]}" --argjson idle "$idle" --argjson peak "$(memory VmHWM)" \
    '{$name, start_ms: ($starts | split(" ") | map(tonumber) | sort), memory_mb: {$idle, $peak}}'
