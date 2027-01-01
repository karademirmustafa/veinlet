"""Save an address in a real Chrome, over its own debugging pipe, so no driver or package is needed."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from verify import ROOT, WASM, free_port, start

NAMES = ["google-chrome", "chromium", "chromium-browser",
         "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
FILL = """(() => {
  const fields = document.querySelectorAll('form input');
  [%s, %s].forEach((text, i) => {
    fields[i].value = text;
    fields[i].dispatchEvent(new Event('input', { bubbles: true }));
  });
  document.querySelector('form').requestSubmit();
})()"""


class Chrome:
    """Chrome reads commands on descriptor 3 and answers on 4, each message ended by a zero byte."""

    def __init__(self, binary, profile):
        commands, self.commands = os.pipe()
        answers, to_us = os.pipe()
        self.answers = os.fdopen(answers, "rb")
        # The shell moves the pipes to the two numbers that Chrome expects.
        self.process = subprocess.Popen(
            ["sh", "-c", f'exec "$@" 3<&{commands} 4>&{to_us}', "sh", binary, "--headless=new", "--no-sandbox",
             "--disable-dev-shm-usage", "--no-first-run", "--disable-background-networking",
             "--disable-component-update", "--remote-debugging-pipe", f"--user-data-dir={profile}"],
            pass_fds=(commands, to_us), stderr=subprocess.DEVNULL)
        os.close(commands)
        os.close(to_us)
        self.last, self.errors, self.session = 0, [], None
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
            if answer.get("method") == "Runtime.exceptionThrown":
                self.errors.append(answer["params"]["exceptionDetails"])
            if answer.get("id") == self.last:
                if "error" in answer:
                    raise SystemExit(f"{method}: {answer['error']}")
                return answer["result"]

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

    def save(self, street, city):
        self.run(FILL % (json.dumps(street), json.dumps(city)))


def main(compiler):
    binary = os.environ.get("CHROME") or next(filter(None, map(shutil.which, NAMES)), None)
    if not binary:
        raise SystemExit("Chrome was not found. Set CHROME to its path.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        Path(tmp, "target").mkdir()
        list(ThreadPoolExecutor().map(
            lambda args: subprocess.run([compiler, "build", *args], cwd=ROOT, check=True, stdout=sys.stderr, timeout=300),
            [("address_page.bw_call", "-o", f"{tmp}/target/page.wasm", *WASM),
             ("address_page.main", "--dev", "-o", f"{tmp}/page"),
             ("address_api.main", "--dev", "-o", f"{tmp}/api")]))
        page_port, api_port = free_port(), free_port()
        origin = f"http://localhost:{page_port}"
        signal.alarm(60)  # A read from a hung Chrome would never end.
        running = [start(f"{tmp}/page", page_port, API_URL=f"http://localhost:{api_port}")]
        try:
            chrome = Chrome(binary, f"{tmp}/profile")
            running.append(chrome.process)
            chrome.send("Page.navigate", url=origin)
            chrome.wait_for("The list did not load.")
            chrome.save("1 Main St", "Ankara")
            chrome.wait_for("That did not save. Try again.")
            running.append(start(f"{tmp}/api", api_port, WEB_ORIGIN=origin))
            chrome.run("document.querySelector('form').requestSubmit()")
            chrome.wait_for("1 Main St, Ankara")
            chrome.save("1 Main St", "Ankara")
            chrome.wait_for("This address is already saved.")
            if chrome.errors:
                raise SystemExit(f"errors on the page: {chrome.errors}")
        finally:
            for process in running:
                process.kill()
                process.wait()
    print("The form works in a browser")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
