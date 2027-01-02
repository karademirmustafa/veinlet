#!/bin/sh
# Check, test and build everything, then start the server and request its pages.
set -eu
cd "$(dirname "$0")"
blood=${BLOOD:-blood}
port=${CHECK_PORT:-18080}

"$blood" check
"$blood" lint
"$blood" test
mkdir -p target
"$blood" build site.main -o server
"$blood" build site.bw_call -o target/page.wasm --emit cdylib --target wasm32-unknown-unknown --opt z --lto full

PORT=$port ./server &
server=$!
trap "kill $server 2> /dev/null" EXIT
get() { curl -fsS --retry 20 --retry-delay 1 --retry-connrefused "http://127.0.0.1:$port$1"; }
home=$(get /)
# Another program on the port would answer too.
kill -0 $server 2> /dev/null || { echo "The server stopped. Is port $port free? CHECK_PORT names another." >&2; exit 1; }
get /kept > /dev/null
get "$(echo "$home" | grep -o '/assets/page\.[0-9a-f]*\.wasm' | head -n 1)" > /dev/null
echo "All checks passed"
