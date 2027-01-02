"""Build the Blood Boot API in its own workspace, then check that it and the page work together."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from verify import MAIN_ST, ROOT, check_api, expect, free_port, request, start, stop


def main(compiler):
    with tempfile.TemporaryDirectory() as tmp:
        for folder, package, name in ((ROOT / "examples/boot-api", "app.main", "api"), (ROOT, "address_server.main", "page")):
            subprocess.run([compiler, "build", package, "--dev", "-o", f"{tmp}/{name}"], cwd=folder, check=True, stdout=sys.stderr, timeout=300)
        # The page service does not start without its WebAssembly file, but only the HTML matters here.
        Path(tmp, "target").mkdir()
        Path(tmp, "target/page.wasm").write_bytes(b"\0asm\1\0\0\0")
        page_port, api_port = free_port(), free_port()
        origin = f"http://localhost:{page_port}"
        database = {"DATABASE_PATH": f"{tmp}/addresses.db"}
        with open(f"{tmp}/log", "w+") as log:
            api = start(f"{tmp}/api", api_port, stderr=log, **database)
            try:
                expect("database without tables", request(api_port, "GET", "/v1/addresses")[0], 500)
                stop(api)
            finally:
                api.kill()
            log.seek(0)
            expect("cause in the log", log.read(), "addresses: Error.Usage\n")
        subprocess.run([f"{tmp}/api", "migrate"], env={**os.environ, **database}, check=True, timeout=10)
        api = start(f"{tmp}/api", api_port, WEB_ORIGIN=f"{origin}/", **database)
        try:
            check_api(api_port, origin)
            page = start(f"{tmp}/page", page_port, API_URL=f"http://localhost:{api_port}")
            try:
                for path in ("/", "/cities", "/directory"):
                    expect(f"address on {path}", MAIN_ST["city"].encode() in request(page_port, "GET", path)[2], True)
                stop(page)
            finally:
                page.kill()
            stop(api)
        finally:
            api.kill()
    print("The page works with the Blood Boot API")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
