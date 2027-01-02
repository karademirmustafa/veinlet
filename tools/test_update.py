"""Replace the page service while visitors keep coming, with an API that is one version ahead. No request may fail."""
import http.client
import itertools
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path

from verify import ADDED, ROOT, ListApi, expect, free_port, island, request, start, stop

# What each page must show. `/` comes without its list when the API takes over half a second.
PATHS = {"/": b"<form", "/cities": b"Ankara", "/directory": b"Ankara", "/directory/Ankara": b"Ankara"}


class NextApi(ListApi):
    """Version 1 of the contract with a field that no running page knows."""
    addresses = [{**ADDED, "added_later": {"any": "thing"}}]


class NextApiServer(ThreadingHTTPServer):
    request_queue_size = 128  # With Python's 5, the system drops connections that come at the same time.


class Balancer:
    """Sends each request to the next server, as a load balancer does, and counts the requests in progress."""

    def __init__(self, *ports):
        self.ports, self.turn, self.lock, self.active = ports, itertools.count(), threading.Lock(), {}

    def request(self, path):
        with self.lock:
            port = self.ports[next(self.turn) % len(self.ports)]
            self.active[port] = self.active.get(port, 0) + 1
        try:
            return port, *request(port, "GET", path)
        except (OSError, http.client.HTTPException) as error:
            raise SystemExit(f"{path} from {port}: {error!r}")
        finally:
            with self.lock:
                self.active[port] -= 1

    def move_to(self, *ports):
        """New requests go to `ports`. Returns when the other servers have answered theirs."""
        with self.lock:
            gone, self.ports = set(self.ports) - set(ports), ports
        deadline = time.monotonic() + 10
        while any(self.active.get(port) for port in gone):
            if time.monotonic() > deadline:
                raise SystemExit("a request did not end")
            time.sleep(0.01)


def visit(balancer, stopped, seen):
    """Open pages, and the form's file from whichever server comes next."""
    for path in itertools.cycle(PATHS):
        if stopped.is_set():
            return
        port, status, _, page = balancer.request(path)
        expect(f"{path} from {port}", (status, PATHS[path] in page), (200, True))
        seen.add(port)
        if path == "/":
            other, status, _, _ = balancer.request(link := island(page))
            expect(f"{link} of {port} from {other}", status, 200)
            seen.add((port, other))
        time.sleep(0.01)


def main(compiler):
    with tempfile.TemporaryDirectory() as tmp, NextApiServer(("127.0.0.1", 0), NextApi) as api, ThreadPoolExecutor(9) as pool:
        pool.submit(api.serve_forever)
        running, stopped = [], threading.Event()
        try:
            old, new = Path(tmp, "old"), Path(tmp, "new")
            (old / "target").mkdir(parents=True)
            subprocess.run([compiler, "build", "address_server.main", "--dev", "-o", str(old / "page")], cwd=ROOT, check=True, stdout=sys.stderr, timeout=300)
            # Only the addresses of the files matter here, not what is in them.
            (old / "target/page.wasm").write_bytes(b"\0asm\1\0\0\0")
            shutil.copytree(old, new)
            (new / "target/page.wasm").write_bytes(b"\0asm\1\0\0\0\0\2\1x")
            ports = free_port(), free_port()
            settings = {"API_URL": f"http://127.0.0.1:{api.server_port}", "ASSET_STORE": f"{tmp}/store"}
            running.append(start(old / "page", ports[0], **settings))
            balancer, seen = Balancer(ports[0]), set()
            visitors = [pool.submit(visit, balancer, stopped, seen) for _ in range(8)]
            time.sleep(0.5)
            running.append(start(new / "page", ports[1], **settings))
            balancer.move_to(*ports)
            # The two versions have to meet: each sends HTML whose file the other one is asked for.
            deadline = time.monotonic() + 10
            while not {ports, ports[::-1]} <= seen:
                if time.monotonic() > deadline or any(visitor.done() for visitor in visitors):
                    break
                time.sleep(0.05)
            balancer.move_to(ports[1])
            stop(running[0])
            time.sleep(0.5)
            stopped.set()
            for visitor in visitors:
                visitor.result()
            expect("files requested from the other version", {ports, ports[::-1]} <= seen, True)
            stop(running[1])
        finally:
            stopped.set()
            api.shutdown()
            for server in running:
                server.kill()
    print("No request failed during the update")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
