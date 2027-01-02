"""Check dev.py on a copy: a broken contract change, its fix in the page, an open page that follows, and a clean stop."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from test_browser import FILL, SUBMIT, Chrome, find_chrome
from verify import ROOT, expect, request


def edit(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def main(compiler):
    binary = find_chrome()
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(shutil.copytree(ROOT, Path(tmp, "web"), ignore=shutil.ignore_patterns("target", "*.db*", ".git", ".blood-toolchain")))
        chrome, profile = None, tempfile.mkdtemp()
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
            chrome = Chrome(binary, profile)
            chrome.visit("http://localhost:8080")
            chrome.run(FILL % (json.dumps("2 Side St"), json.dumps("Atlantis")))
            chrome.run("window.old = true")
            contract, page = copy / "examples/addresses/contract/contract.blood", copy / "examples/addresses/page/page.blood"
            edit(contract, "    Duplicate\n", "    Duplicate\n    Closed\n")
            edit(contract, "pub fn check(a: NewAddress) -> Option<AddressError> {\n",
                 "pub fn check(a: NewAddress) -> Option<AddressError> {\n    if a.city == \"Atlantis\" { return .Some(.Closed) }\n")
            wait("waiting for a fix")
            expect("old API keeps running", add(8081, "Atlantis"), 201)
            edit(page, "        .Duplicate =>", "        .Closed => \"Closed.\",\n        .Duplicate =>")
            wait("api and page: tested and running")
            expect("new rule in the API", add(8081, "Atlantis"), 422)
            deadline = time.monotonic() + 10
            while chrome.run("window.old"):
                if time.monotonic() > deadline:
                    raise SystemExit("The open page did not reload")
                time.sleep(0.02)
            chrome.wait_to_react()
            # Only the new page knows this rule, and it gets here only with the text from before the reload.
            chrome.run(SUBMIT)
            chrome.wait_for("Closed.")
            edit(copy / "examples/addresses/server/server.blood", 'text(200, "ok")', 'text(200, "fine")')
            wait("page: tested and running")
            expect("new page service", request(8080, "GET", "/healthz")[2], b"fine")
        finally:
            if chrome:
                chrome.process.kill()
                chrome.process.wait()
            # Chrome may still be writing to its profile.
            shutil.rmtree(profile, ignore_errors=True)
            dev.send_signal(signal.SIGTERM)
            dev.wait(timeout=15)
        for port in (8080, 8081, 8082):
            try:
                request(port, "GET", "/healthz")
            except ConnectionRefusedError:
                continue
            raise SystemExit(f"Port {port} is still in use")
    print("dev.py checks passed")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
