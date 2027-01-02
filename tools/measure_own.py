"""Measure when a visitor sees the first text of a page with their own data: sent in one part as `/session` is, streamed as `/mine` is, or kept with a part of their own as `/directory` is."""
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.parse

import measure_links
from test_browser import Chrome, build, find_chrome
from verify import expect, free_port, request, start

RUNS = 5
SEEN = "(() => { const p = performance.getEntriesByName('first-contentful-paint')[0]; return document.readyState === 'complete' && p ? Math.round(p.startTime) : 0 })()"


PART = "(() => { const r = performance.getEntriesByType('resource').find(r => r.name.endsWith('/session/visitor')); return r && document.body.innerText.includes('Signed in as') ? Math.round(r.responseEnd) : 0 })()"


def seen_after(chrome, url, script=SEEN):
    chrome.open(url)
    deadline = time.monotonic() + 10
    while not (seen := chrome.run(script)):
        expect("text on the page", time.monotonic() < deadline, True)
        time.sleep(0.02)
    return seen


def main(compiler):
    binary, tmp, running = find_chrome(), tempfile.mkdtemp(), []
    settings = {"SIGN_IN": "on", "DATABASE_PATH": f"{tmp}/addresses.db"}
    try:
        build(compiler, tmp)
        password = subprocess.run([f"{tmp}/api", "add-visitor", "ada"], env={**os.environ, **settings}, check=True, capture_output=True, text=True).stdout.strip()
        page_port, api_port = free_port(), free_port()
        origin = f"http://localhost:{page_port}"
        running.append(start(f"{tmp}/api", api_port, stderr=subprocess.DEVNULL, **settings))
        between = measure_links.Connection(api_port, True)
        running.append(start(f"{tmp}/page", page_port, stderr=subprocess.DEVNULL, API_URL=f"http://localhost:{between.port}", PUBLIC_URL=origin, **settings))
        cookie = request(page_port, "POST", "/session", urllib.parse.urlencode({"name": "ada", "password": password}).encode(),
                         "application/x-www-form-urlencoded", Origin=f"http://127.0.0.1:{page_port}")[1]["Set-Cookie"].split(";")[0].split("=", 1)
        chrome = Chrome(binary, f"{tmp}/profile")
        running.append(chrome.process)
        chrome.open(f"{origin}/healthz")
        chrome.send("Network.setCookie", name=cookie[0], value=cookie[1], url=origin)
        for wait in (0, 0.1, 0.3):
            measure_links.DELAY = wait
            print(json.dumps({"api_waits_ms": round(wait * 1000), **{
                f"{name}_first_text_ms": statistics.median(seen_after(chrome, origin + path) for _ in range(RUNS)) for name, path in (("one_part", "/session"), ("streamed", "/mine"), ("kept", "/directory"))},
                "kept_own_part_ms": statistics.median(seen_after(chrome, f"{origin}/directory", PART) for _ in range(RUNS))}))
    finally:
        for process in running:
            process.kill()
            process.wait()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
