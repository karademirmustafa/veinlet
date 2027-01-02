"""Use the built site in a real Chrome, with sample_api.json as its backend: python3 browser_test.py

check.sh runs it after the build. CHROME names a browser that is not in one of the usual places.
"""
import http.client
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.dont_write_bytecode = True  # It would end up in the project's commits.
from watch import Sample, healthy  # noqa: E402

ROOT = Path(__file__).resolve().parent
NAMES = ["google-chrome", "chromium", "chromium-browser",
         "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]


def check(chrome, site, api):
    """What a visitor does. Change it along with your pages."""
    chrome.open(site)
    chrome.wait_for("Tea")
    # Somebody else adds an item, and the button shows it.
    backend = http.client.HTTPConnection("127.0.0.1", api)
    backend.request("POST", "/v1/items", json.dumps({"name": "Lemonade"}))
    backend.getresponse().read()
    chrome.click("Load again")
    chrome.wait_for("Lemonade")


class Chrome:
    """Chrome reads commands on descriptor 3 and answers on 4, each message ended by a zero byte."""

    def __init__(self, binary, profile):
        commands, self.commands = os.pipe()
        answers, to_us = os.pipe()
        self.answers = os.fdopen(answers, "rb")
        # The shell moves the pipes to the two numbers that Chrome expects.
        self.process = subprocess.Popen(
            ["bash", "-c", f'exec "$@" 3<&{commands} 4>&{to_us}', "bash", binary, "--headless=new", "--no-sandbox",
             "--disable-dev-shm-usage", "--no-first-run", "--disable-background-networking",
             "--disable-component-update", "--remote-debugging-pipe", f"--user-data-dir={profile}"],
            pass_fds=(commands, to_us), stderr=subprocess.DEVNULL)
        os.close(commands)
        os.close(to_us)
        self.last, self.errors, self.session = 0, [], None

    def open(self, url):
        self.attach()
        self.send("Page.navigate", url=url)

    def attach(self):
        """Commands go to a new tab from now on."""
        self.session = None
        target = self.send("Target.createTarget", url="about:blank")["targetId"]
        self.session = self.send("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        self.send("Runtime.enable")

    def send(self, method, **params):
        self.last += 1
        message = {"id": self.last, "method": method, "params": params}
        if self.session:
            message["sessionId"] = self.session
        os.write(self.commands, json.dumps(message).encode() + b"\0")
        while True:
            answer = self.receive()
            if "method" in answer:
                self.notice(answer["method"], answer["params"])
            if answer.get("id") == self.last:
                if "error" in answer:
                    raise SystemExit(f"{method}: {answer['error']}")
                return answer["result"]

    def notice(self, event, params):
        if event == "Runtime.exceptionThrown":
            self.errors.append(params["exceptionDetails"])
        # blood-web only warns when the browser draws something else than the server sent.
        if event == "Runtime.consoleAPICalled" and params["type"] == "warning":
            self.errors.append(params["args"])

    def receive(self):
        data = bytearray()
        while (byte := self.answers.read(1)) != b"\0":
            if not byte:
                raise SystemExit("Chrome stopped")
            data += byte
        return json.loads(data)

    def run(self, script):
        result = self.send("Runtime.evaluate", expression=script)
        if "exceptionDetails" in result:
            raise SystemExit(f"script failed: {result['exceptionDetails']}")
        return result["result"].get("value")

    def wait_for(self, text):
        deadline = time.monotonic() + 10
        while text not in (seen := self.run("document.body ? document.body.innerText : ''")):
            if time.monotonic() > deadline:
                raise SystemExit(f"{text!r} did not appear. The page shows: {seen!r}. Errors: {self.errors}")
            time.sleep(0.02)

    def click(self, text):
        """Clicks the button or link with this text."""
        self.run(f"[...document.querySelectorAll('button, a')].find(e => e.innerText.trim() === {json.dumps(text)}).click()")


def find_chrome():
    wanted = os.environ.get("CHROME")
    return next(filter(None, map(shutil.which, [wanted] if wanted else NAMES)), None)


def main():
    binary = find_chrome()
    if not binary:
        print("Chrome was not found, so nothing used the pages in a browser. CHROME can name it.", file=sys.stderr)
        # A run on a build server must not look complete without it.
        sys.exit(1 if os.environ.get("CI") else 0)
    backend = ThreadingHTTPServer(("127.0.0.1", 0), Sample)
    backend.file, backend.added, backend.turn = ROOT / "sample_api.json", {}, threading.Lock()
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    api = backend.server_address[1]
    with ThreadingHTTPServer(("127.0.0.1", 0), Sample) as free:
        port = free.server_address[1]
    profile = tempfile.mkdtemp()
    # A read from a hung Chrome would never end.
    signal.signal(signal.SIGALRM, lambda *_: sys.exit("The browser test took over 60 seconds"))
    signal.alarm(60)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    running = [subprocess.Popen([ROOT / "target/server"], cwd=ROOT, stderr=subprocess.DEVNULL,
                                env={**os.environ, "PORT": str(port), "API_URL": f"http://127.0.0.1:{api}"})]
    try:
        while not healthy(port):
            if running[0].poll() is not None:
                raise SystemExit("target/server did not start")
            time.sleep(0.01)
        chrome = Chrome(binary, profile)
        running.append(chrome.process)
        check(chrome, f"http://127.0.0.1:{port}/", api)
        if chrome.errors:
            raise SystemExit(f"Errors on the page: {chrome.errors}")
    finally:
        signal.alarm(0)
        for process in running:
            process.kill()
            process.wait()
        # Chrome may still be writing to its profile.
        shutil.rmtree(profile, ignore_errors=True)
    print("The pages work in a browser")


if __name__ == "__main__":
    main()
