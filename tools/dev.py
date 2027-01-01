"""Run the page and the API, and after each save test, rebuild and restart only what changed."""
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from verify import request

ROOT = Path(__file__).resolve().parents[1]
WASM = ["--emit", "cdylib", "--target", "wasm32-unknown-unknown", "--dev"]
PORTS = {"page": 8080, "api": 8081}
CONTRACT = "examples/addresses/contract"
PACKAGES = {
    "api": ["examples/addresses/api"],
    "page": ["veinlet", "examples/addresses/page", "examples/addresses/server"],
}
FILES = {
    "api": {"api": ["address_api.main", "--dev"]},
    "page": {"page": ["address_server.main", "--dev"], "page.wasm": ["address_page.bw_call", *WASM]},
}


def snapshot():
    seen = {}
    for path in [*ROOT.glob("veinlet/[!.]*.blood"), *ROOT.glob("examples/addresses/*/[!.]*.blood")]:
        try:
            seen[path] = path.stat().st_mtime_ns
        except FileNotFoundError:  # An editor is replacing it.
            pass
    return seen


def affected(paths):
    changed = {p.parent.relative_to(ROOT).as_posix() for p in paths}
    return {name for name, packages in PACKAGES.items() if changed & {CONTRACT, *packages}}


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


def update(compiler, services, running):
    """Return an error, or None when every service runs its new version."""
    files = {name: args for s in services for name, args in FILES[s].items()}
    # Files stay in target/next until every job passes, so a failed job leaves the last good ones in place.
    jobs = [["test", CONTRACT, *(package for s in services for package in PACKAGES[s])],
            *(["build", *args, "-o", f"target/next/{name}"] for name, args in files.items())]

    def run(job):
        return subprocess.run([compiler, *job], cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    for result in ThreadPoolExecutor().map(run, jobs):
        if result.returncode:
            return result.stdout
    for name in files:
        os.replace(ROOT / "target/next" / name, ROOT / "target" / name)
    return "\n".join(filter(None, [restart(name, running) for name in services])) or None


def main(compiler):
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    (ROOT / "target/next").mkdir(parents=True, exist_ok=True)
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
