"""Measure the time from saving a file to the change in an open page, with any development server.

The page needs a form with two text fields and a button. The last argument is optional: what the page has once it reacts.
python3 tools/save_time.py http://localhost:8080 examples/addresses/page/page.blood "Add address" "[data-bw-hydrated]"
"""
import json
import shutil
import signal
import statistics
import sys
import tempfile
import time
from pathlib import Path

from test_browser import Chrome, find_chrome

RUNS = 10
LIMIT_S = 60
TYPED = ["2 Side St", "Izmir"]


def main(url, file, text, ready="body"):
    """`text` is all that the button says and occurs once in the file. The file is put back at the end."""
    path = Path(file)
    original = path.read_bytes()
    if original.count(text.encode()) != 1:
        raise SystemExit(f"{text!r} must occur once in {file}")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    # A read from a hung Chrome would never end.
    signal.signal(signal.SIGALRM, lambda *_: sys.exit("The measurement took over 5 minutes"))
    signal.alarm(300)
    profile = tempfile.mkdtemp()
    chrome = Chrome(find_chrome(), profile)
    times = []

    def wait_for_button(wanted):
        deadline = time.monotonic() + LIMIT_S
        script = f"[...document.querySelectorAll('button')].some(b => b.textContent === {json.dumps(wanted)}) && !!document.querySelector({json.dumps(ready)})"
        while not chrome.run(script):
            if time.monotonic() > deadline:
                raise SystemExit(f"{wanted!r} did not appear within {LIMIT_S} s")
            time.sleep(0.005)

    try:
        chrome.open(url)
        wait_for_button(text)
        time.sleep(3)  # Development servers still load their own scripts.
        for field, typed in enumerate(TYPED):
            chrome.run(f"document.querySelectorAll('form input')[{field}].focus()")
            chrome.send("Input.insertText", text=typed)
        for run in range(RUNS):
            began = time.monotonic()
            path.write_bytes(original.replace(text.encode(), f"{text} {run}".encode()))
            wait_for_button(f"{text} {run}")
            times.append(time.monotonic() - began)
            time.sleep(1)
        kept = chrome.run("[...document.querySelectorAll('form input')].map(i => i.value).join()") == ",".join(TYPED)
    finally:
        signal.alarm(0)
        path.write_bytes(original)
        chrome.process.kill()
        chrome.process.wait()
        shutil.rmtree(profile, ignore_errors=True)
    print(json.dumps({"seconds": {"median": round(statistics.median(times), 2), "fastest": round(min(times), 2),
                                  "slowest": round(max(times), 2)}, "typed_text_kept": kept}))


if __name__ == "__main__":
    main(*sys.argv[1:])
