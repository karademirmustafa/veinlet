"""Measure the time from a click on a link to the next page, on a slow connection, with and without loading it early."""
import json
import os
import re
import shutil
import signal
import socket
import statistics
import sys
import tempfile
import threading
import time

from measure import RUNS
from test_browser import Chrome, build, find_chrome
from verify import MAIN_ST, expect, free_port, request, start

DELAY = 0.15
BYTES_PER_SECOND = 1_638_400 / 8
POINTING = 0.3  # Seconds that the pointer rests on a link before the click. Chrome starts after 0.2.
WATCH = """addEventListener('pointerdown', e => sessionStorage.clicked = performance.timeOrigin + e.timeStamp, true);
new MutationObserver(() => { if (document.querySelector('li')) window.listed ??= performance.now(); })
  .observe(document, { subtree: true, childList: true });"""
RESULT = """(() => {
  const paint = performance.getEntriesByName('first-contentful-paint')[0];
  return paint && window.listed ? JSON.stringify({
    picture_ms: Math.round(performance.timeOrigin + paint.startTime - sessionStorage.clicked),
    list_ms: Math.round(performance.timeOrigin + listed - sessionStorage.clicked) }) : '';
})()"""


class SlowConnection:
    """Chrome's own limits do not reach the requests that it makes before a click, so this stands between it and the service."""

    def __init__(self, port):
        self.to, self.early, self.asked = port, True, []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            browser = self.server.accept()[0]
            service = socket.create_connection(("127.0.0.1", self.to))
            threading.Thread(target=self.requests, args=(browser, service), daemon=True).start()
            threading.Thread(target=self.answers, args=(service, browser), daemon=True).start()

    def requests(self, browser, service):
        try:
            while data := browser.recv(65536):
                self.asked += re.findall(rb"^GET (\S+)", data, re.M)
                time.sleep(DELAY)
                service.sendall(data)
            service.close()
        except OSError:
            pass

    def answers(self, service, browser):
        try:
            while data := service.recv(4096):
                if not self.early:  # Chrome does not know a header of this name.
                    data = data.replace(b"\r\nSpeculation-Rules:", b"\r\nX-peculation-Rules:")
                time.sleep(len(data) / BYTES_PER_SECOND)
                browser.sendall(data)
            browser.close()
        except OSError:
            pass


def follow(chrome, slow, target):
    """Opens the directory and clicks on the link to `target`."""
    chrome.open("about:blank")
    chrome.send("Page.enable")
    chrome.send("Page.addScriptToEvaluateOnNewDocument", source=WATCH)
    slow.asked.clear()
    chrome.send("Page.navigate", url=f"http://localhost:{slow.port}/directory")
    chrome.wait_for("1 Main St, Ankara")
    time.sleep(1)
    click = chrome.point(f'nav a[href="{target}"]')
    time.sleep(POINTING)
    click()
    deadline = time.monotonic() + 10
    while not (chrome.run("location.pathname") == target and (result := chrome.run(RESULT))):
        expect(f"{target} opened", time.monotonic() < deadline, True)
        time.sleep(0.01)
    asked = slow.asked.count(target.encode())
    chrome.send("Page.close")
    return {**json.loads(result), "requests": asked}


def main(compiler):
    binary = find_chrome()
    tmp = tempfile.mkdtemp()
    try:
        build(compiler, tmp)
        page_port, api_port = free_port(), free_port()
        signal.signal(signal.SIGALRM, lambda *_: sys.exit("The measurement took over 90 seconds"))
        signal.alarm(90)
        running = [start(f"{tmp}/page", page_port, API_URL=f"http://localhost:{api_port}")]
        try:
            slow = SlowConnection(page_port)
            running.append(start(f"{tmp}/api", api_port, WEB_ORIGIN=f"http://localhost:{slow.port}"))
            expect("add", request(api_port, "POST", "/v1/addresses", MAIN_ST)[0], 201)
            chrome = Chrome(binary, f"{tmp}/profile")
            running.append(chrome.process)
            seen = {}
            for _ in range(RUNS):
                for slow.early in (True, False):
                    for target in ("/cities", "/"):
                        chrome.open("about:blank")
                        chrome.send("Network.clearBrowserCache")
                        seen.setdefault(f"{target} {'early' if slow.early else 'after the click'}", []).append(follow(chrome, slow, target))
        finally:
            signal.alarm(0)
            for process in running:
                process.kill()
                process.wait()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({name: {key: [statistics.median(v[key] for v in visits), min(v[key] for v in visits), max(v[key] for v in visits)] for key in visits[0]}
                      for name, visits in seen.items()}, indent=2))


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
