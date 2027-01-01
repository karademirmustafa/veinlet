"""Measure what a visitor downloads on a slow connection, and how long the form takes to react."""
import json
import os
import shutil
import signal
import statistics
import sys
import tempfile

from test_browser import SUBMIT, Chrome, build, find_chrome
from verify import free_port, start

RUNS = 5
# 150 ms added to each request and 1.6 Mbit/s. Lighthouse applies its limits in another way, so do not compare.
NETWORK = {"offline": False, "latency": 150, "downloadThroughput": 1_638_400 / 8, "uploadThroughput": 750_000 / 8}
# The server's HTML never says "Loading...". The form adds it once it runs.
WATCH = """new MutationObserver((_, me) => {
  if (!document.body?.innerText.includes('Loading...')) return;
  me.disconnect();
  window.reacted = performance.now();
}).observe(document, { subtree: true, childList: true, characterData: true })"""
RESULT = """JSON.stringify({
  ms: Math.round(window.reacted),
  files: Object.fromEntries([...performance.getEntriesByType('navigation'), ...performance.getEntriesByType('resource')]
    .filter(e => e.name.startsWith(location.origin) && !e.name.endsWith('/favicon.ico'))
    .map(e => [new URL(e.name).pathname, e.transferSize])),
})"""


def visit(chrome, url):
    chrome.open("about:blank")
    chrome.send("Network.enable")
    chrome.send("Network.emulateNetworkConditions", **NETWORK)
    chrome.send("Page.enable")
    chrome.send("Page.addScriptToEvaluateOnNewDocument", source=WATCH)
    chrome.send("Page.navigate", url=url)
    chrome.wait_for("Loading...")
    chrome.run(SUBMIT)
    chrome.wait_for("Enter a street.")
    return json.loads(chrome.run(RESULT))


def summary(visits):
    if any(v["files"] != visits[0]["files"] for v in visits):
        raise SystemExit(f"The visits downloaded different files: {visits}")
    times = [v["ms"] for v in visits]
    return {"ms": statistics.median(times), "fastest": min(times), "slowest": max(times), "bytes": visits[0]["files"]}


def main(compiler):
    binary = find_chrome()
    tmp = tempfile.mkdtemp()
    try:
        build(compiler, tmp)
        page_port, api_port = free_port(), free_port()
        origin = f"http://localhost:{page_port}"
        signal.signal(signal.SIGALRM, lambda *_: sys.exit("The measurement took over 90 seconds"))
        signal.alarm(90)
        running = [start(f"{tmp}/page", page_port, API_URL=f"http://localhost:{api_port}")]
        try:
            running.append(start(f"{tmp}/api", api_port, WEB_ORIGIN=origin))
            chrome = Chrome(binary, f"{tmp}/profile")
            running.append(chrome.process)
            first, again = [], []
            for _ in range(RUNS):
                chrome.open("about:blank")
                chrome.send("Network.clearBrowserCache")
                first.append(visit(chrome, origin))
                again.append(visit(chrome, origin))
        finally:
            signal.alarm(0)
            for process in running:
                process.kill()
                process.wait()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({"first_visit": summary(first), "next_visit": summary(again)}, indent=2))


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
