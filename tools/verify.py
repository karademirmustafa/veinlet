"""Test, build and run the page and the API as separate services, then check both over real sockets."""
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WASM = ["--emit", "cdylib", "--target", "wasm32-unknown-unknown", "--opt", "z", "--lto", "full"]
MAIN_ST = {"street": "1 Main St", "city": "Ankara"}
ADDED = {"id": 1, **MAIN_ST}


def request(port, method, path, body=None, kind="application/json", **headers):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    if body:
        headers["Content-Type"] = kind
    client.request(method, path, json.dumps(body) if body else None, headers)
    response = client.getresponse()
    data = response.read()
    client.close()
    return response.status, response.headers, data


def expect(name, seen, wanted):
    if seen != wanted:
        raise SystemExit(f"{name}: expected {wanted}, got {seen}")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start(binary, port, **env):
    server = subprocess.Popen([binary], cwd=Path(binary).parent, env={**os.environ, "PORT": str(port), **env})
    deadline = time.monotonic() + 5
    while True:
        try:
            expect("health", request(port, "GET", "/healthz")[0], 200)
            return server
        except OSError:
            if server.poll() is not None or time.monotonic() > deadline:
                server.kill()
                raise SystemExit(f"{binary} did not start")
            time.sleep(0.01)


def stop(server):
    server.send_signal(signal.SIGTERM)
    expect("clean stop", server.wait(timeout=10), 0)


def check_page(port, api_url, wasm):
    status, headers, page = request(port, "GET", "/")
    expect("page", (status, headers.get_content_type()), (200, "text/html"))
    expect("page may call the API", f"connect-src 'self' {api_url};" in headers["Content-Security-Policy"], True)
    # Follow the page's own links, so a broken one fails here and not in a browser.
    island, = re.findall(r'data-bw-src="([^"]+)"', page.decode())
    status, headers, data = request(port, "GET", island)
    expect("wasm", (status, headers.get_content_type(), data == wasm), (200, "application/wasm", True))
    script, = re.findall(r'<script[^>]* src="([^"]+)"', page.decode())
    status, headers, _ = request(port, "GET", script)
    expect("script", (status, headers.get_content_type()), (200, "text/javascript"))


def check_api(port, origin):
    def api(method, body=None):
        status, headers, data = request(port, method, "/v1/addresses", body, Origin=origin)
        expect("CORS", headers["Access-Control-Allow-Origin"], origin)
        return status, json.loads(data)

    _, headers, _ = request(port, "OPTIONS", "/v1/addresses", Origin=origin, **{
        "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    expect("preflight origin", headers["Access-Control-Allow-Origin"], origin)
    expect("preflight method", "POST" in headers["Access-Control-Allow-Methods"], True)
    expect("preflight header", headers["Access-Control-Allow-Headers"], "Content-Type")
    status, headers, _ = request(port, "POST", "/v1/addresses", MAIN_ST, Origin="http://other.test")
    expect("other website", (status, headers["Access-Control-Allow-Origin"]), (403, None))
    expect("not JSON", request(port, "POST", "/v1/addresses", MAIN_ST, "text/plain")[0], 415)
    expect("empty list", api("GET"), (200, []))
    expect("add", api("POST", MAIN_ST), (201, ADDED))
    expect("duplicate", api("POST", MAIN_ST), (409, "Duplicate"))
    expect("missing street", api("POST", {**MAIN_ST, "street": " "}), (422, {"Missing": {"field": "street"}}))
    expect("list", api("GET"), (200, [ADDED]))


def main(compiler):
    def run(*args):
        subprocess.run([compiler, *args], cwd=ROOT, check=True, stdout=sys.stderr, timeout=300)

    run("test")
    with tempfile.TemporaryDirectory() as tmp:
        wasm = Path(tmp, "target/page.wasm")
        wasm.parent.mkdir()
        list(ThreadPoolExecutor().map(lambda args: run("build", *args), [
            ("address_page.bw_call", "-o", str(wasm), *WASM),
            ("address_page.main", "--dev", "-o", f"{tmp}/page"),
            ("address_api.main", "--dev", "-o", f"{tmp}/api"),
        ]))
        page_port, api_port = free_port(), free_port()
        origin, api_url = f"http://localhost:{page_port}", f"http://localhost:{api_port}"
        # Neither service needs the other to start, answer or stop.
        page = start(f"{tmp}/page", page_port, API_URL=f"{api_url}/")
        try:
            check_page(page_port, api_url, wasm.read_bytes())
            stop(page)
            api = start(f"{tmp}/api", api_port, WEB_ORIGIN=f"{origin}/")
            try:
                check_api(api_port, origin)
                stop(api)
            finally:
                api.kill()
        finally:
            page.kill()
        print(json.dumps({"passed": True, "wasm_bytes": wasm.stat().st_size}))


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
