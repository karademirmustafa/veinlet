"""Measure what a visitor downloads on a slow connection, and when the list shows and the form reacts."""
import json
import os
import shutil
import signal
import statistics
import sys
import tempfile

from test_browser import SUBMIT, Chrome, build, find_chrome
from verify import MAIN_ST, expect, free_port, request, start

RUNS = 5
# 150 ms added to each request and 1.6 Mbit/s. Lighthouse applies its limits in another way, so do not compare.
NETWORK = {"offline": False, "latency": 150, "downloadThroughput": 1_638_400 / 8, "uploadThroughput": 750_000 / 8}
WATCH = """new MutationObserver(() => {
  if (document.querySelector('li')) window.listed ??= performance.now();
  if (document.querySelector('[data-bw-hydrated]')) window.reacted ??= performance.now();
}).observe(document, { subtree: true, childList: true, attributes: true })"""
RESULT = """JSON.stringify({
  list_ms: Math.round(window.listed),
  form_ms: Math.round(window.reacted),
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
    chrome.wait_for("1 Main St, Ankara")
    chrome.wait_to_react()
    chrome.run(SUBMIT)
    chrome.wait_for("Enter a street.")
    return json.loads(chrome.run(RESULT))


def summary(visits):
    if any(v["files"] != visits[0]["files"] for v in visits):
        raise SystemExit(f"The visits downloaded different files: {visits}")
    times = {name: [v[name] for v in visits] for name in ("list_ms", "form_ms")}
    return {**{name: {"median": statistics.median(t), "fastest": min(t), "slowest": max(t)} for name, t in times.items()},
            "bytes": visits[0]["files"]}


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
            expect("add", request(api_port, "POST", "/v1/addresses", MAIN_ST)[0], 201)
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
