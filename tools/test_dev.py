"""Check dev.py on a copy: a broken contract change, its fix in the page, an open page that follows and names a failed test, and a clean stop."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from dev import PROJECT, watch
from test_browser import FILL, SUBMIT, Chrome, find_chrome
from verify import ROOT, expect, request


def edit(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def main(compiler):
    binary = find_chrome()
    expect("tests that fail without a word", watch.update("/usr/bin/false", PROJECT, [], {}, lambda: None), "The compiler ended with 1.")
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(shutil.copytree(ROOT, Path(tmp, "web"), ignore=shutil.ignore_patterns("target", "*.db*", ".git", ".blood-toolchain")))
        chrome, profile = None, tempfile.mkdtemp()

        def start():
            return subprocess.Popen([sys.executable, "tools/dev.py", compiler], cwd=copy, text=True, stdout=subprocess.PIPE)

        def stop():
            dev.send_signal(signal.SIGTERM)
            dev.wait(timeout=15)

        def wait(text):
            for line in dev.stdout:
                print(line, end="", file=sys.stderr)
                if text in line:
                    return
            raise SystemExit(f"dev.py ended before: {text}")

        def add(port, city):
            return request(port, "POST", "/v1/addresses", {"street": "1 Main St", "city": city})[0]

        def reloaded():
            deadline = time.monotonic() + 10
            while chrome.run("window.old"):
                if time.monotonic() > deadline:
                    raise SystemExit("The open page did not reload")
                time.sleep(0.02)

        def wait_for_note(*parts):
            deadline = time.monotonic() + 10
            while not all(part in (text := chrome.run("document.getElementById('veinlet-dev')?.textContent") or "") for part in parts):
                if time.monotonic() > deadline:
                    raise SystemExit(f"The page shows {text!r} instead of {parts}")
                time.sleep(0.02)

        dev = start()
        # A read from a hung Chrome would never end.
        signal.signal(signal.SIGALRM, lambda *_: sys.exit("The test took over 5 minutes"))
        signal.alarm(300)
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
            wait_for_note("The newest version did not build", "Closed")
            edit(page, "        .Duplicate =>", "        .Closed => \"Closed.\",\n        .Duplicate =>")
            wait("api and page: tested and running")
            expect("new rule in the API", add(8081, "Atlantis"), 422)
            reloaded()
            chrome.wait_to_react()
            # Only the new page knows this rule, and it gets here only with the text from before the reload.
            chrome.run(SUBMIT)
            chrome.wait_for("Closed.")
            # This page has no island, and its policy allows no script.
            chrome.open("http://localhost:8080/directory")
            chrome.wait_for("Directory")
            directory = copy / "examples/addresses/server/directory.blood"
            directory.write_text(directory.read_text().replace('"Directory"', '"All addresses"') + '\n@timeout(ms: 500) test "added later" { assert "new" == "old" }\n')
            wait("waiting for a fix")
            chrome.wait_for("All addresses")
            wait_for_note("The tests of this version failed.", "added later")
            edit(directory, "namespace address_server", "namespace address_server\n)")
            wait("waiting for a fix")
            wait_for_note("The newest version did not build", "unmatched closing delimiter")
            chrome.run("window.old = true")
            directory.write_text(directory.read_text().replace("namespace address_server\n)", "namespace address_server").replace('"new" ==', '"old" =='))
            wait("page: tested and running")
            reloaded()
            chrome.wait_for("All addresses")
            expect("no failure on the page", chrome.run("!!document.getElementById('veinlet-dev')"), False)
            chrome.run("window.old = true")
            stop()
            edit(directory, "namespace address_server", "namespace address_server\n)")
            dev = start()
            wait("waiting for a fix")
            wait_for_note("The newest version did not build")  # Also before anything was built.
            edit(directory, "namespace address_server\n)", "namespace address_server")
            wait("api and page: tested and running")
            reloaded()
            chrome.wait_for("All addresses")
            # The browser would ask whether its copy, with the old script, is still good.
            expect("ETag of a page with the script", request(8080, "GET", "/directory")[1]["ETag"], None)
        finally:
            if chrome:
                chrome.process.kill()
                chrome.process.wait()
            # Chrome may still be writing to its profile.
            shutil.rmtree(profile, ignore_errors=True)
            stop()
            signal.alarm(0)
        for port in (8080, 8081, 8082):
            try:
                request(port, "GET", "/healthz")
            except ConnectionRefusedError:
                continue
            raise SystemExit(f"Port {port} is still in use")
    print("dev.py checks passed")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
