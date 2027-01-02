"""Run the page and the API, and after each save test, rebuild and restart only what changed.

Browsers reach the page through a proxy, which reloads open pages after each update.
"""
import http.client
import os
import re
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from verify import request

ROOT = Path(__file__).resolve().parents[1]
WASM = ["--emit", "cdylib", "--target", "wasm32-unknown-unknown", "--dev"]
PROXY = 8080
PORTS = {"page": 8082, "api": 8081}
CONTRACT = "examples/addresses/contract"
PACKAGES = {
    "api": ["examples/addresses/api"],
    "page": ["veinlet", "examples/addresses/page", "examples/addresses/server"],
}
FILES = {
    "api": {"api": ["address_api.main", "--dev"]},
    "page": {"page": ["address_server.main", "--dev"], "page.wasm": ["address_page.bw_call", *WASM]},
}

# Text in named fields survives the reload. blood-web takes it over when the island starts, or hears the event.
RELOAD = b"""const fields = () => [...document.querySelectorAll(
  "textarea[name], input[name]:not([type=password], [type=file], [type=hidden], [type=checkbox], [type=radio])")];
const kept = JSON.parse(sessionStorage.getItem("veinlet-dev") || "[]");
sessionStorage.removeItem("veinlet-dev");
for (const field of fields()) {
  const i = kept.findIndex(([name]) => name === field.name);
  if (i < 0) continue;
  field.value = kept.splice(i, 1)[0][1];
  field.dispatchEvent(new Event("input", { bubbles: true }));
}
new EventSource("/__dev/updates" + new URL(document.currentScript.src).search).onmessage = () => {
  sessionStorage.setItem("veinlet-dev", JSON.stringify(fields().map((field) => [field.name, field.value])));
  location.reload();
};
"""


class Updates:
    """The time of the last update, so that a page from before a restart of this program is old too, or 0 before the first."""

    def __init__(self):
        self.last, self.changed = 0, threading.Condition()

    def add(self):
        with self.changed:
            self.last = time.time_ns()
            self.changed.notify_all()

    def wait_after(self, seen):
        with self.changed:
            self.changed.wait_for(lambda: self.last and str(self.last) != seen)


class Proxy(BaseHTTPRequestHandler):
    """Passes requests on to the page service and adds the reload script to its HTML."""

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except ConnectionError:  # The browser left.
            self.close_connection = True

    def do_GET(self):
        path, _, version = self.path.partition("?")
        if path == "/__dev/reload.js":
            self.start(200, [("Content-Type", "text/javascript")])
            self.wfile.write(RELOAD)
        elif path == "/__dev/updates":
            self.start(200, [("Content-Type", "text/event-stream")])
            self.server.updates.wait_after(version)
            self.wfile.write(b"data: updated\n\n")
        else:
            self.forward()

    def forward(self):
        version = self.server.updates.last
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        script = f'<script src="/__dev/reload.js?{version}"></script>'.encode()
        # The script can only be added to HTML that is not compressed, and a 304 would bring back an old one.
        left_out = {"accept-encoding", "connection", "if-none-match"}
        headers = {name: value for name, value in self.headers.items() if name.lower() not in left_out}
        page = http.client.HTTPConnection("127.0.0.1", PORTS["page"])
        try:
            page.request(self.command, self.path, body, headers)
            answer = page.getresponse()
        except OSError:
            self.start(502, [("Content-Type", "text/html")])
            self.wfile.write(b"The page service is not running yet." + script)
            return
        headers = answer.headers
        is_html = headers.get_content_type() == "text/html"
        # The end of the connection ends the body.
        left_out = {"connection", "transfer-encoding"}
        if is_html:
            left_out |= {"content-length", "etag"}
            if policy := headers["Content-Security-Policy"]:
                # Pages without an island allow no script. Where the policy has these rules, the first ones count.
                headers.replace_header("Content-Security-Policy", f"{policy}; script-src 'self'; connect-src 'self'")
        self.start(answer.status, [(name, value) for name, value in headers.items() if name.lower() not in left_out])
        while part := answer.read1(65536):
            self.wfile.write(part)
        if is_html and self.command != "HEAD":
            self.wfile.write(script)
        page.close()

    do_HEAD = do_POST = forward

    def start(self, status, headers):
        self.send_response_only(status)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()

    def log_message(self, *_):
        pass


def snapshot():
    seen = {}
    for path in [*ROOT.glob("veinlet/**/[!.]*.blood"), *ROOT.glob("examples/addresses/**/[!.]*.blood")]:
        try:
            seen[path] = path.stat().st_mtime_ns
        except FileNotFoundError:  # An editor is replacing it.
            pass
    return seen


def affected(paths):
    changed = {parent for path in paths for parent in path.parents}
    return {name for name, packages in PACKAGES.items() if changed & {ROOT / p for p in (CONTRACT, *packages)}}


def healthy(name):
    try:
        return request(PORTS[name], "GET", "/healthz")[0] == 200
    except OSError:
        return False


def restart(name, running):
    if name in running:
        running[name].terminate()
        running[name].wait()
    if healthy(name):
        return f"{name}: port {PORTS[name]} is used by another program"
    running[name] = server = subprocess.Popen(
        [ROOT / "target" / name], cwd=ROOT, env={**os.environ, "PORT": str(PORTS[name])})
    deadline = time.monotonic() + 5
    while not healthy(name):
        if server.poll() is not None or time.monotonic() > deadline:
            return f"{name}: built, but did not start"
        time.sleep(0.01)


def tests(packages):
    """The tests in these packages by name. Given a package, the compiler spends seconds on looking for more tests."""
    found, namespace = [], ""
    for path in sorted(path for package in packages for path in (ROOT / package).rglob("[!.]*.blood")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:  # An editor is replacing it, which is the next change.
            continue
        for kind, name in re.findall(r'^[ \t]*(?:@.*[ \t])?(namespace [\w.]+|test "((?:[^"\\]|\\.)*)")', text, re.M):
            if kind.startswith("test"):
                found.append(f"{namespace}.{name}")
            else:
                namespace = kind.split()[1]
    return found


def update(compiler, services, running):
    """Return an error, or None when every service runs its new version."""
    files = {name: args for s in services for name, args in FILES[s].items()}
    # Files stay in target/next until every job passes, so a failed job leaves the last good ones in place.
    jobs = {"test": ["test", *tests([CONTRACT, *(package for s in services for package in PACKAGES[s])])],
            **{name: ["build", *args, "-o", f"target/next/{name}"] for name, args in files.items()}}

    def run(job):
        # Builds that share a store wait for each other.
        name, args = job
        return subprocess.run([compiler, "--db", f"target/store/{name}", *args],
                              cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    for result in ThreadPoolExecutor().map(run, jobs.items()):
        if result.returncode:
            return result.stdout
    for name in files:
        os.replace(ROOT / "target/next" / name, ROOT / "target" / name)
    return "\n".join(filter(None, [restart(name, running) for name in services])) or None


def main(compiler):
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    (ROOT / "target/next").mkdir(parents=True, exist_ok=True)
    try:
        proxy = ThreadingHTTPServer(("127.0.0.1", PROXY), Proxy)
    except OSError as error:
        raise SystemExit(f"Port {PROXY}: {error.strerror}")
    proxy.updates = Updates()
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    # A failed update stays pending, so fixing the page also finishes a contract change for the API.
    running, pending, seen = {}, set(FILES), snapshot()
    changed = True
    try:
        while True:
            if changed and pending:
                began, names = time.monotonic(), " and ".join(sorted(pending))
                if error := update(compiler, sorted(pending), running):
                    print(f"{error}\n{names}: waiting for a fix", flush=True)
                else:
                    pending.clear()
                    proxy.updates.add()
                    print(f"{names}: tested and running after {time.monotonic() - began:.1f} s", flush=True)
            time.sleep(0.2)
            now = snapshot()
            changed = {p for p in now.keys() | seen.keys() if now.get(p) != seen.get(p)}
            pending |= affected(changed)
            seen = now
    except KeyboardInterrupt:
        pass
    finally:
        for server in running.values():
            server.terminate()
            server.wait()


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
