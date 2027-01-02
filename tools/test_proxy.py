"""Check both services behind the one https address of compose.yaml, which must be running on this machine with a new database."""
import gzip
import http.client
import json
import re
import ssl
import subprocess
import time
import zlib

from verify import ADDED, MAIN_ST, ROOT, expect

SITE = "https://localhost"


def compose(*args):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, capture_output=True).stdout


def connect():
    """Trust only the authority that Caddy made for this machine."""
    deadline = time.monotonic() + 30
    while True:
        try:
            pem = compose("exec", "-T", "proxy", "cat", "/data/caddy/pki/authorities/local/root.crt").decode()
            trust = ssl.create_default_context(cadata=pem)
            if all(begin(trust, "GET", path).status == 200 for path in ("/healthz", "/v1/addresses")):
                return trust
        except (OSError, subprocess.CalledProcessError):
            pass
        if time.monotonic() > deadline:
            raise SystemExit("The services did not start")
        time.sleep(0.5)


def begin(trust, method, path, body=None, **headers):
    client = http.client.HTTPSConnection("localhost", timeout=10, context=trust)
    if body:
        headers["Content-Type"] = "application/json"
    client.request(method, path, json.dumps(body) if body else None, headers)
    return client.getresponse()


def main():
    trust = connect()

    def call(*args, **headers):
        response = begin(trust, *args, **headers)
        return response.status, response.headers, response.read()

    status, _, data = call("POST", "/v1/addresses", MAIN_ST, Origin=SITE)
    expect("the page's origin may save", (status, json.loads(data)), (201, ADDED))
    expect("another origin", call("POST", "/v1/addresses", MAIN_ST, Origin="https://other.test")[0], 403)

    client = http.client.HTTPConnection("localhost", timeout=10)
    client.request("GET", "/")
    plain = client.getresponse()
    expect("plain http", (plain.status, plain.headers["Location"]), (308, f"{SITE}/"))

    status, headers, page = call("GET", "/")
    expect("page with the list", (status, b"<li>1 Main St, Ankara</li>" in page), (200, True))
    expect("policy of the page service", f"connect-src 'self' {SITE};" in headers["Content-Security-Policy"], True)
    wasm = "/" + re.search(rb"assets/page\.[0-9a-f]+\.wasm", page)[0].decode()
    _, headers, packed = call("GET", wasm, **{"Accept-Encoding": "gzip"})
    expect("cached file", (headers["Content-Encoding"], headers["Vary"], "immutable" in headers["Cache-Control"]), ("gzip", "Accept-Encoding", True))
    expect("compressed once", gzip.decompress(packed), call("GET", wasm)[2])

    for number in range(20):
        expect("add", call("POST", "/v1/addresses", {"street": f"{number} Long St", "city": "Ankara"}, Origin=SITE)[0], 201)
    for path in ("/v1/addresses", "/directory"):
        _, headers, packed = call("GET", path, **{"Accept-Encoding": "gzip"})
        expect(f"{path} compressed", (headers["Content-Encoding"], gzip.decompress(packed)), ("gzip", call("GET", path)[2]))
    expect("the same page is not sent again", call("GET", "/directory", **{"If-None-Match": headers["ETag"], "Accept-Encoding": "gzip"})[0], 304)

    for encoding in ("identity", "gzip"):
        compose("pause", "api")
        try:
            response = begin(trust, "GET", "/cities", **{"Accept-Encoding": encoding})
            text = zlib.decompressobj(31).decompress if encoding == "gzip" else bytes
            first = b""
            while b"<h1>Cities</h1>" not in first:
                part = response.read1()
                expect("page goes on", part != b"", True)
                first += text(part)
        finally:
            compose("unpause", "api")
        # A proxy that holds the first part back gets a page without the list, because the service gives up after 2 s.
        expect("rest", text(response.read()).endswith(b"<li>Ankara: 21</li></ul></main></body></html>"), True)
    print("Both services work behind one https address")


if __name__ == "__main__":
    main()
