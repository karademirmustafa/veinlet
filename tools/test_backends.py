"""Check that the page works with APIs that are not part of its workspace: one on Blood Boot and one in Python."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from verify import MAIN_ST, ROOT, check_api, expect, free_port, request, start, stop


def check_details(port):
    """What docs/CONTRACT.md adds to the types. Starts with one address in the list."""
    def add(**address):
        status, _, data = request(port, "POST", "/v1/addresses", address)
        return status, json.loads(data or "null")

    for street in ("x", "X", " x ", "ş" * 40, "\u00a0"):
        status, saved = add(street=street, city="b", added_later=True)
        expect(f"street {street!r}", (status, saved["street"]), (201, street))
    for street in ("", " \t\n\f\r"):
        expect(f"street {street!r}", add(street=street, city=""), (422, {"Missing": {"field": "street"}}))
    for body in ([1], {"street": "a"}, {"street": None, "city": "b"}, {"street": 1, "city": "b"}):
        expect(f"body {body}", request(port, "POST", "/v1/addresses", body)[0], 422)
    addresses = json.loads(request(port, "GET", "/v1/addresses")[2])
    expect("oldest first", [a["street"] for a in addresses[1:]], ["x", "X", " x ", "ş" * 40, "\u00a0"])
    status, headers, _ = request(port, "GET", "/v1/addresses", Origin="http://other.test")
    expect("list for another website", (status, headers["Access-Control-Allow-Origin"]), (403, None))


def check_backend(name, api, page, folder):
    page_port, api_port = free_port(), free_port()
    origin = f"http://localhost:{page_port}"
    database = {"DATABASE_PATH": f"{folder}/{name}.db"}
    if name == "boot-api":
        with open(f"{folder}/log", "w+") as log:
            unprepared = start(api, api_port, stderr=log, **database)
            try:
                for call in (("GET", "/v1/addresses"), ("POST", "/v1/addresses", MAIN_ST)):
                    expect("database without tables", request(api_port, *call)[0], 500)
                stop(unprepared)
            finally:
                unprepared.kill()
            log.seek(0)
            causes = [json.loads(line)["fields"] for line in log]
            expect("causes", [(cause["error"], cause["sql"]) for cause in causes], [
                ("Error.Usage", "SELECT id, street, city FROM addresses ORDER BY id"),
                ("Error.Usage", "INSERT INTO addresses(street, city) VALUES(?, ?) RETURNING id, street, city")])
            expect("no address in the log", MAIN_ST["street"] in str(causes), False)
        subprocess.run([api, "migrate"], env={**os.environ, **database}, check=True, timeout=10)
        # No page has an origin with a path, so this service would refuse every page.
        unusable = {"PORT": str(api_port), "WEB_ORIGIN": f"{origin}/app"}
        refused = subprocess.run([api], env={**os.environ, **database, **unusable}, capture_output=True, timeout=10)
        expect("stopped for its origin", b"InvalidOrigins" in refused.stderr, True)
    backend = start(api, api_port, WEB_ORIGIN=f"{origin}/", **database)
    try:
        check_api(api_port, origin)
        check_details(api_port)
        pages = start(page, page_port, API_URL=f"http://localhost:{api_port}")
        try:
            for path in ("/", "/cities", "/directory"):
                expect(f"{name}: address on {path}", MAIN_ST["city"].encode() in request(page_port, "GET", path)[2], True)
            stop(pages)
        finally:
            pages.kill()
        stop(backend)
    finally:
        backend.kill()


def main(compiler):
    with tempfile.TemporaryDirectory() as tmp:
        for folder, package, name in ((ROOT / "examples/boot-api", "app.main", "api"), (ROOT, "address_server.main", "page")):
            subprocess.run([compiler, "build", package, "--dev", "-o", f"{tmp}/{name}"], cwd=folder, check=True, stdout=sys.stderr, timeout=300)
        # The page service does not start without its WebAssembly file, but only the HTML matters here.
        Path(tmp, "target").mkdir()
        Path(tmp, "target/page.wasm").write_bytes(b"\0asm\1\0\0\0")
        check_backend("boot-api", f"{tmp}/api", f"{tmp}/page", tmp)
        check_backend("python-api", ROOT / "examples/python-api/server.py", f"{tmp}/page", tmp)
    print("The page works with the Blood Boot API and the Python API")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
