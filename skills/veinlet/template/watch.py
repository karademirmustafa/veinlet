"""Run the site, and after each save rebuild, restart and test only what changed: python3 watch.py

Browsers reach the page through a proxy, which reloads open pages after each update and shows them what failed.
Without API_URL, sample_api.json answers in place of a backend on the port after PORT.
BLOOD names another compiler than `blood`, PORT another port than 8080.
"""
import http.client
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WASM = ["--emit", "cdylib", "--target", "wasm32-unknown-unknown", "--dev"]


@dataclass
class Service:
    port: int
    packages: list  # Folders with its code.
    files: dict  # What to build, with the compiler's arguments. The one with the service's name is its program.


@dataclass
class Project:
    root: Path
    shared: str  # The folder of the package that all services use.
    services: dict  # Browsers see the one called `page`.
    target: str = "target"  # The folder for what is built. Services get it as VEINLET_TARGET.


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
const updates = new EventSource("/__dev/updates" + new URL(document.currentScript.src).search);
updates.onmessage = () => {
  sessionStorage.setItem("veinlet-dev", JSON.stringify(fields().map((field) => [field.name, field.value])));
  location.reload();
};
// Outside of the body, which belongs to the page.
updates.addEventListener("failed", (event) => {
  const note = document.getElementById("veinlet-dev") || document.documentElement.appendChild(document.createElement("pre"));
  note.id = "veinlet-dev";
  note.role = "alert";
  note.style.cssText = "position:fixed;inset:auto 0 0;z-index:9999;max-height:40vh;overflow:auto;margin:0;padding:1em;background:#8b0000;color:#fff";
  note.textContent = JSON.parse(event.data);
});
"""


class Updates:
    """The time of the last update, so that a page from before a restart of this program is old too, or 0 before the first."""

    def __init__(self):
        self.last, self.failure, self.changed = 0, "", threading.Condition()

    def add(self):
        with self.changed:
            self.last, self.failure = time.time_ns(), ""
            self.changed.notify_all()

    def fail(self, output):
        """Open pages show this until the next update."""
        with self.changed:
            self.failure = output
            self.changed.notify_all()

    def wait_after(self, seen):
        """Yields each new failure since the version `seen`, and returns when there is a newer version."""
        def newer():
            return self.last and str(self.last) != seen

        shown = ""
        while True:
            with self.changed:
                self.changed.wait_for(lambda: newer() or self.failure != shown)
                if newer():
                    return
                shown = self.failure
            yield shown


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
            for failure in self.server.updates.wait_after(version):
                self.wfile.write(f"event: failed\ndata: {json.dumps(failure)}\n\n".encode())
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
        page = http.client.HTTPConnection("127.0.0.1", self.server.page)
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

    do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = forward

    def start(self, status, headers):
        self.send_response_only(status)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()

    def log_message(self, *_):
        pass


def healthy(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", "/healthz")
        return connection.getresponse().status == 200
    except OSError:
        return False
    finally:
        connection.close()


def sources(project):
    folders = {project.shared, *(package for service in project.services.values() for package in service.packages)}
    return [path for folder in folders for path in (project.root / folder).rglob("[!.]*.blood")]


def snapshot(project):
    seen = {}
    for path in sources(project):
        try:
            seen[path] = path.stat().st_mtime_ns
        except FileNotFoundError:  # An editor is replacing it.
            pass
    return seen


def affected(project, paths):
    changed = {parent for path in paths for parent in path.parents}
    return {name for name, service in project.services.items()
            if changed & {project.root / package for package in (project.shared, *service.packages)}}


def restart(project, name, running):
    port = project.services[name].port
    if name in running:
        running[name].terminate()
        running[name].wait()
    if healthy(port):
        return f"{name}: port {port} is used by another program"
    running[name] = server = subprocess.Popen(
        [project.root / project.target / name], cwd=project.root, env={**os.environ, "PORT": str(port), "VEINLET_TARGET": project.target, "VEINLET_DEV": "1"})
    deadline = time.monotonic() + 5
    while not healthy(port):
        if server.poll() is not None or time.monotonic() > deadline:
            return f"{name}: built, but did not start"
        time.sleep(0.01)


def tests(project, packages):
    """The tests in these packages by name. Given a package, the compiler spends seconds on looking for more tests."""
    found, namespace = [], ""
    for path in sorted(path for package in packages for path in (project.root / package).rglob("[!.]*.blood")):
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


def update(compiler, project, names, running, shown):
    """Calls `shown` when every service runs its new version. Returns an error, or None when its tests passed too."""
    target = project.root / project.target
    files = {file: args for name in names for file, args in project.services[name].files.items()}

    def run(name, args):
        """Returns what went wrong, or None."""
        # Builds that share a store wait for each other.
        result = subprocess.run([compiler, "--db", f"target/store/{name}", *args],
                                cwd=project.root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return (result.stdout or f"The compiler ended with {result.returncode}.") if result.returncode else None

    with ThreadPoolExecutor() as pool:
        tested = pool.submit(run, "test", ["test", *tests(project, [project.shared, *(package for name in names for package in project.services[name].packages)])])
        # Files stay in `next` until every build passes, so a failed one leaves the last ones that were built in place.
        for error in pool.map(lambda file: run(file, ["build", *files[file], "-o", f"{project.target}/next/{file}"]), files):
            if error:
                return error
        for file in files:
            os.replace(target / "next" / file, target / file)
        if errors := list(filter(None, [restart(project, name, running) for name in names])):
            return "\n".join(errors)
        shown()
        return tested.result()


def main(compiler, project, port=8080):
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    (project.root / project.target / "next").mkdir(parents=True, exist_ok=True)
    try:
        proxy = ThreadingHTTPServer(("127.0.0.1", port), Proxy)
    except OSError as error:
        raise SystemExit(f"Port {port}: {error.strerror}")
    proxy.updates, proxy.page = Updates(), project.services["page"].port
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    # A failed update stays pending, so fixing the page also finishes a contract change for the API.
    running, pending, seen = {}, set(project.services), snapshot(project)
    changed = True
    try:
        while True:
            if changed and pending:
                began, names = time.monotonic(), " and ".join(sorted(pending))
                version = proxy.updates.last

                def shown():
                    proxy.updates.add()
                    print(f"{names}: running after {time.monotonic() - began:.1f} s, still testing", flush=True)

                if error := update(compiler, project, sorted(pending), running, shown):
                    proxy.updates.fail(("The newest version did not build or start.\n" if proxy.updates.last == version
                                        else "The tests of this version failed.\n") + error)
                    print(f"{error}\n{names}: waiting for a fix", flush=True)
                else:
                    pending.clear()
                    print(f"{names}: tested and running after {time.monotonic() - began:.1f} s", flush=True)
            time.sleep(0.05)
            now = snapshot(project)
            changed = {p for p in now.keys() | seen.keys() if now.get(p) != seen.get(p)}
            pending |= affected(project, changed)
            seen = now
    except KeyboardInterrupt:
        pass
    finally:
        for server in running.values():
            server.terminate()
            server.wait()


class Sample(BaseHTTPRequestHandler):
    """Answers from a file with an answer for each path, read again each time. A POST adds to a list until this program ends."""

    def do_GET(self):
        self.answer(lambda found: (200, found))

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))

        def add(found):
            if not isinstance(found, list):
                return 405, None
            try:
                sent = json.loads(body)
            except ValueError:
                sent = None
            if not isinstance(sent, dict):
                return 400, None
            ids = [entry["id"] for entry in found if isinstance(entry, dict) and isinstance(entry.get("id"), int)]
            new = {**sent, "id": max(ids, default=0) + 1} if ids or not found else sent
            self.server.added.setdefault(self.path, []).append(new)
            return 201, new

        self.answer(add)

    def do_OPTIONS(self):
        """A browser asks before it sends JSON to another origin."""
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST")
        self.send_header("Access-Control-Allow-Headers", self.headers.get("Access-Control-Request-Headers", ""))
        self.end_headers()

    def answer(self, reply):
        """Gives `reply` what the file and earlier saves have for the path."""
        with self.server.turn:
            try:
                answers = json.loads(self.server.file.read_text(encoding="utf-8"))
                if not isinstance(answers, dict):
                    raise ValueError("It needs an object with an answer for each path.")
                found = answers.get(self.path)
                if isinstance(found, list):
                    found = found + self.server.added.get(self.path, [])
                status, answer = reply(found) if self.path in answers else (404, None)
            except (OSError, ValueError) as error:
                print(f"{self.server.file.name}: {error}", flush=True)
                status, answer = 500, None
        body = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def sample(file, port):
    """Stands in for a backend until there is one."""
    url = os.environ["API_URL"] = f"http://localhost:{port}"
    try:
        # On macOS a second program could listen on the port of a running backend.
        socket.create_connection(("localhost", port), timeout=1).close()
    except OSError:
        pass
    else:
        return print(f"The page asks the program at {url}", flush=True)
    if not file.exists():
        return
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Sample)
    except OSError as error:
        sys.exit(f"Port {port}: {error.strerror}")
    server.file, server.added, server.turn = file, {}, threading.Lock()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"{file.name} answers at {url}. To use a backend, start it first or set API_URL, and run watch.py again.", flush=True)


if __name__ == "__main__":
    blood = shutil.which(os.environ.get("BLOOD") or "blood")
    if not blood:
        sys.exit("Blood was not found. BLOOD can name its path.")
    port = os.environ.get("PORT") or "8080"
    if not re.fullmatch("[0-9]{1,5}", port) or not 0 < int(port) < 65534:
        sys.exit("PORT must be a number from 1 to 65533.")
    port = int(port)
    root = Path(__file__).resolve().parent
    if not os.environ.get("API_URL"):
        sample(root / "sample_api.json", port + 1)
    # New packages of the site go next to `site`.
    # A folder of its own keeps the optimized files of check.sh.
    main(os.path.abspath(blood), Project(root, "contract", {"page": Service(port + 2, ["site"], {
        "page": ["site.main", "--dev"], "page.wasm": ["site.bw_call", *WASM]})}, "target/dev"), port)
