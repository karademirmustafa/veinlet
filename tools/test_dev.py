"""Check dev.py on a copy: a broken contract change, its fix in the page, and a clean stop."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from verify import ROOT, expect, request


def edit(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def main(compiler):
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(shutil.copytree(ROOT, Path(tmp, "web"), ignore=shutil.ignore_patterns("target", "*.db*", ".git", ".blood-toolchain")))
        dev = subprocess.Popen([sys.executable, "tools/dev.py", compiler], cwd=copy, text=True, stdout=subprocess.PIPE)

        def wait(text):
            for line in dev.stdout:
                print(line, end="", file=sys.stderr)
                if text in line:
                    return
            raise SystemExit(f"dev.py ended before: {text}")

        def add(port, city):
            return request(port, "POST", "/v1/addresses", {"street": "1 Main St", "city": city})[0]

        try:
            wait("api and page: tested and running")
            (copy / "examples/addresses/page/.#page.blood").symlink_to("missing")  # What Emacs leaves next to an unsaved file.
            contract, page = copy / "examples/addresses/contract/contract.blood", copy / "examples/addresses/page/page.blood"
            edit(contract, "    Duplicate\n", "    Duplicate\n    Closed\n")
            edit(contract, "pub fn check(a: NewAddress) -> Option<AddressError> {\n",
                 "pub fn check(a: NewAddress) -> Option<AddressError> {\n    if a.city == \"Atlantis\" { return .Some(.Closed) }\n")
            wait("waiting for a fix")
            expect("old API keeps running", add(8081, "Atlantis"), 201)
            edit(page, "        .Duplicate =>", "        .Closed => \"Closed.\",\n        .Duplicate =>")
            wait("api and page: tested and running")
            expect("new rule in the API", add(8081, "Atlantis"), 422)
            edit(copy / "examples/addresses/server/server.blood", 'text(200, "ok")', 'text(200, "fine")')
            wait("page: tested and running")
            expect("new page service", request(8080, "GET", "/healthz")[2], b"fine")
        finally:
            dev.send_signal(signal.SIGTERM)
            dev.wait(timeout=15)
        for port in (8080, 8081):
            try:
                request(port, "GET", "/healthz")
            except ConnectionRefusedError:
                continue
            raise SystemExit(f"Port {port} is still in use")
    print("dev.py checks passed")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
