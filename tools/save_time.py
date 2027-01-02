"""Measure the time from saving a file to the change in an open page, with any development server.

python3 tools/save_time.py http://localhost:8080 examples/addresses/page/page.blood "Add address"
"""
import json
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

from test_browser import Chrome, find_chrome

RUNS = 10
LIMIT_S = 60
TYPED = ["2 Side St", "Izmir"]


def main(url, file, text):
    """`text` is on a button in the page and occurs once in the file. The file is put back at the end."""
    path = Path(file)
    original = path.read_text()
    if original.count(text) != 1:
        raise SystemExit(f"{text!r} must occur once in {file}")
    profile = tempfile.mkdtemp()
    chrome = Chrome(find_chrome(), profile)
    times = []

    def wait_for_button(wanted):
        deadline = time.monotonic() + LIMIT_S
        script = f"[...document.querySelectorAll('button')].some(b => b.textContent === {json.dumps(wanted)})"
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
            path.write_text(original.replace(text, f"{text} {run}"))
            wait_for_button(f"{text} {run}")
            times.append(time.monotonic() - began)
            time.sleep(1)
        kept = chrome.run("[...document.querySelectorAll('form input')].map(i => i.value).join()") == ",".join(TYPED)
    finally:
        path.write_text(original)
        chrome.process.kill()
        chrome.process.wait()
        shutil.rmtree(profile, ignore_errors=True)
    print(json.dumps({"seconds": {"median": round(statistics.median(times), 2), "fastest": round(min(times), 2),
                                  "slowest": round(max(times), 2)}, "typed_text_kept": kept}))


if __name__ == "__main__":
    main(*sys.argv[1:])
