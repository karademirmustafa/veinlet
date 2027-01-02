#!/bin/sh
# Check, test and build everything, then start the server, request its pages and use them in Chrome.
set -eu
cd "$(dirname "$0")"
blood=${BLOOD:-blood}
port=${CHECK_PORT:-18080}

# Another server on the port could answer in place of the new one.
if curl -s -o /dev/null --noproxy 127.0.0.1 "http://127.0.0.1:$port/"; then
    echo "Port $port is in use. CHECK_PORT can name another." >&2
    exit 1
fi
[ -e package.lock ] || "$blood" pkg lock
"$blood" check
"$blood" lint
"$blood" test
mkdir -p target
"$blood" build site.main -o target/server
"$blood" build site.bw_call -o target/page.wasm --emit cdylib --target wasm32-unknown-unknown --opt z --lto full
# Brotli makes the download about 15% smaller than gzip. The server works without it.
if command -v brotli > /dev/null; then brotli -f target/page.wasm; else rm -f target/page.wasm.br; fi

PORT=$port ./target/server &
server=$!
problem="The server does not answer as built."
finish() {
    status=$?
    kill $server 2> /dev/null || status=1
    [ $status -eq 0 ] && echo "All checks passed" && exit
    echo "$problem" >&2
    exit 1
}
trap finish EXIT
trap 'exit 1' INT TERM
get() { curl -fsS --noproxy 127.0.0.1 --retry 20 --retry-delay 1 --retry-connrefused "http://127.0.0.1:$port$1"; }
home=$(get /)
get /kept > /dev/null
# The page names the file, and the browser gets what was built.
get "$(echo "$home" | grep -o '/assets/page\.[0-9a-f]*\.wasm' | head -n 1)" | cmp - target/page.wasm
problem="browser_test.py failed. Its check() has to match the pages."
python3 browser_test.py
