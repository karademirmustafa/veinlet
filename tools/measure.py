"""Measure what a visitor downloads on a slow connection, when the list shows and the form reacts, and how fast it answers keys."""
import json
import os
import shutil
import signal
import statistics
import sys
import tempfile
import time

from test_browser import SUBMIT, Chrome, build, find_chrome
from verify import MAIN_ST, expect, free_port, request, start

RUNS = 5
# 150 ms added to each request and 1.6 Mbit/s. Lighthouse applies its limits in another way, so do not compare.
NETWORK = {"offline": False, "latency": 150, "downloadThroughput": 1_638_400 / 8, "uploadThroughput": 750_000 / 8}
# Times slower than this machine. Chrome slows down only the main thread, not the compiler of the WebAssembly file.
PROCESSOR = 6
TYPED = "Ataturk Caddesi 12"
WATCH = """new MutationObserver(() => {
  if (document.querySelector('li')) window.listed ??= performance.now();
  if (document.querySelector('[data-bw-hydrated]')) window.reacted ??= performance.now();
}).observe(document, { subtree: true, childList: true, attributes: true });
window.keys = [];
addEventListener('keydown', e => window.pressed = e.timeStamp, true);
addEventListener('input', () => requestAnimationFrame(() => setTimeout(() => keys.push(performance.now() - pressed))), true)"""
RESULT = """JSON.stringify({
  list_ms: Math.round(window.listed),
  form_ms: Math.round(window.reacted),
  key_ms: keys.map(Math.round),
  files: Object.fromEntries([...performance.getEntriesByType('navigation'), ...performance.getEntriesByType('resource')]
    .filter(e => e.name.startsWith(location.origin) && !e.name.endsWith('/favicon.ico'))
    .map(e => [new URL(e.name).pathname, e.transferSize])),
})"""


def visit(chrome, url, slower=1):
    chrome.open("about:blank")
    chrome.send("Emulation.setCPUThrottlingRate", rate=slower)
    chrome.send("Network.enable")
    chrome.send("Network.emulateNetworkConditions", **NETWORK)
    chrome.send("Page.enable")
    chrome.send("Page.addScriptToEvaluateOnNewDocument", source=WATCH)
    chrome.send("Page.navigate", url=url)
    chrome.wait_for("1 Main St, Ankara")
    chrome.wait_to_react()
    chrome.run(SUBMIT)
    chrome.wait_for("Enter a street.")
    chrome.run("document.querySelector('input').focus()")
    for i, letter in enumerate(TYPED, 1):
        chrome.press(letter, ord(letter.upper()), letter)
        deadline = time.monotonic() + 10
        while chrome.run("keys.length") < i:
            if time.monotonic() > deadline:
                raise SystemExit(f"Letter {i} of {TYPED!r} did not show. Errors: {chrome.errors}")
            time.sleep(0.01)
    expect("typed", chrome.run("document.querySelector('input').value"), TYPED)
    result = json.loads(chrome.run(RESULT))
    # An open tab that is slowed down keeps a processor busy and disturbs the next visit.
    chrome.send("Page.close")
    return result


def visit_cities(chrome, url, *blocked):
    """A page whose heading has a font of its own. Without the file, the heading keeps the look of the first moment."""
    chrome.open("about:blank")
    chrome.send("Network.enable")
    chrome.send("Network.clearBrowserCache")
    chrome.send("Network.setBlockedURLs", urls=list(blocked))
    chrome.send("Network.emulateNetworkConditions", **NETWORK)
    chrome.send("Page.enable")
    chrome.send("Page.addScriptToEvaluateOnNewDocument", source="""window.moved = 0;
new PerformanceObserver(l => l.getEntries().forEach(e => moved += e.value)).observe({ type: 'layout-shift', buffered: true });
new PerformanceObserver(l => l.getEntries().forEach(e => window.largest = e.startTime)).observe({ type: 'largest-contentful-paint', buffered: true })""")
    chrome.send("Page.navigate", url=url)
    chrome.wait_until("document.readyState === 'complete' && window.largest && document.fonts.status === 'loaded'")
    time.sleep(0.3)
    expect("own font", chrome.run("[...document.fonts][0].status"), "error" if blocked else "loaded")
    result = json.loads(chrome.run("""JSON.stringify({ first_ms: performance.getEntriesByName('first-contentful-paint')[0].startTime, picture_ms: largest,
  font_ms: performance.getEntriesByType('resource').find(e => e.name.includes('figtree'))?.responseEnd ?? 0, moved })"""))
    chrome.send("Page.close")
    return result


def summary(visits):
    if any(v["files"] != visits[0]["files"] for v in visits):
        raise SystemExit(f"The visits downloaded different files: {visits}")
    times = {name: [v[name] for v in visits] for name in ("list_ms", "form_ms")}
    times["key_ms"] = [ms for v in visits for ms in v["key_ms"]]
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
            cities = {"with_font": [], "without_font": []}
            visits = {"first_visit": [], "next_visit": [], "first_visit_slow_processor": [], "next_visit_slow_processor": []}
            for _ in range(RUNS):
                for name, seen in visits.items():
                    if name.startswith("first"):
                        chrome.open("about:blank")
                        chrome.send("Network.clearBrowserCache")
                    seen.append(visit(chrome, origin, PROCESSOR if name.endswith("processor") else 1))
                for name, blocked in (("with_font", ()), ("without_font", ("*figtree*",))):
                    cities[name].append(visit_cities(chrome, f"{origin}/cities", *blocked))
        finally:
            signal.alarm(0)
            for process in running:
                process.kill()
                process.wait()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({**{name: summary(seen) for name, seen in visits.items()},
                      "cities": {name: {key: round(statistics.median(v[key] for v in seen), 3) for key in seen[0]} for name, seen in cities.items()}}, indent=2))


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
