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

from verify import ROOT, WASM, expect, free_port, start

NAMES = ["google-chrome", "chromium", "chromium-browser",
         "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
FILL = """(() => {
  const fields = document.querySelectorAll('form input');
  [%s, %s].forEach((text, i) => {
    fields[i].value = text;
    fields[i].dispatchEvent(new Event('input', { bubbles: true }));
  });
})()"""
SUBMIT = "document.querySelector('form [type=submit]').click()"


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
        self.last, self.errors, self.session, self.paused = 0, [], None, []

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
        if event == "Fetch.requestPaused":
            self.paused.append(params)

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

    def open(self, url, scripts=True, held=""):
        self.paused = []
        self.attach()
        if not scripts:
            self.send("Emulation.setScriptExecutionDisabled", value=True)
        if held:  # The browser asks for it and never gets an answer.
            self.send("Fetch.enable", patterns=[{"urlPattern": held}])
        self.send("Page.navigate", url=url)

    def visit(self, url):
        self.open(url)
        self.wait_to_react()

    def wait_to_react(self):
        """The server's HTML looks the same before the form runs."""
        deadline = time.monotonic() + 10
        while not self.run("!!document.querySelector('[data-bw-hydrated]')"):
            if time.monotonic() > deadline:
                raise SystemExit(f"The form does not react. Errors: {self.errors}")
            time.sleep(0.02)

    def wait_until(self, condition):
        deadline = time.monotonic() + 10
        while not self.run(f"!!({condition})"):
            expect(condition, time.monotonic() < deadline, True)
            time.sleep(0.02)

    def point(self, element):
        """Gives a function that clicks where the pointer is now."""
        x, y = json.loads(self.run(f"(() => {{ const r = document.querySelector('{element}').getBoundingClientRect(); return JSON.stringify([r.x + r.width / 2, r.y + r.height / 2]) }})()"))
        self.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
        return lambda: [self.send("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1) for kind in ("mousePressed", "mouseReleased")]

    def press(self, name, code, text=""):
        for kind in ("keyDown", "keyUp"):
            self.send("Input.dispatchKeyEvent", type=kind, key=name, windowsVirtualKeyCode=code,
                      text=text if kind == "keyDown" else "")

    def focused_field(self):
        """Name, whether it is marked as wrong, and the explanation, as a screen reader gets them."""
        for node in self.send("Accessibility.getFullAXTree")["nodes"]:
            seen = {p["name"]: p["value"].get("value") for p in node.get("properties", [])}
            if node.get("role", {}).get("value") == "textbox" and seen.get("focused"):
                return node["name"]["value"], seen["invalid"], node.get("description", {}).get("value", "")

    def save(self, street, city):
        self.run(FILL % (json.dumps(street), json.dumps(city)))
        self.run(SUBMIT)


def check_keyboard(chrome, origin):
    """Save an address without a mouse, and check what a screen reader is told."""
    def enter(text):
        chrome.send("Input.insertText", text=text)

    def submit():
        chrome.press("Enter", 13, "\r")

    chrome.visit(origin)
    chrome.wait_for("1 Main St, Ankara")
    expect("requests for a list that the page had", chrome.run(
        "performance.getEntriesByType('resource').filter(e => e.name.endsWith('/v1/addresses')).length"), 0)
    expect("visible labels", chrome.run("[...document.querySelectorAll('label')].map(e => e.innerText.trim()).join()"), "Street,City")
    expect("live status before a change", chrome.run("document.querySelector('[role=status]')?.textContent"), "")
    chrome.run("window.live = document.querySelector('[role=status]')")
    for name in ("Form", "Directory", "Cities"):
        chrome.press("Tab", 9)
        expect("link before the form", chrome.run("document.activeElement.innerText"), name)
    chrome.press("Tab", 9)
    expect("first field", chrome.focused_field(), ("Street", "false", ""))
    enter("2 Side St")
    submit()
    chrome.wait_for("Enter a city.")
    expect("alert", chrome.run("document.querySelector('[role=alert]')?.textContent"), "Enter a city.")
    expect("live status is still the same element", chrome.run("window.live === document.querySelector('[role=status]')"), True)
    expect("field to correct", chrome.focused_field(), ("City", "true", "Enter a city."))
    enter("Izmir")
    submit()
    chrome.wait_for("Saved 2 Side St, Izmir.")
    expect("status", chrome.run("document.querySelector('[role=status]').textContent"), "Saved 2 Side St, Izmir.")
    expect("live status after the alert", chrome.run("window.live === document.querySelector('[role=status]')"), True)
    expect("field for the next address", chrome.focused_field(), ("Street", "false", ""))


def check_lost_answer(chrome):
    """The API stores an address, but Chrome drops its answer."""
    chrome.send("Fetch.enable", patterns=[{"urlPattern": "*/v1/addresses", "requestStage": "Response"}])
    chrome.save("3 Lost St", "Ankara")
    while True:
        chrome.run("0")
        if chrome.paused:
            answer = chrome.paused.pop(0)
            if answer["request"]["method"] != "OPTIONS":
                break
            chrome.send("Fetch.continueRequest", requestId=answer["requestId"])
    expect("answer of the API", (answer["request"]["method"], answer.get("responseStatusCode")), ("POST", 201))
    chrome.send("Fetch.failRequest", requestId=answer["requestId"], errorReason="ConnectionReset")
    chrome.send("Fetch.disable")
    chrome.wait_for("That did not save. Try again.")
    chrome.run(SUBMIT)
    chrome.wait_for("Saved 3 Lost St, Ankara.")
    chrome.wait_for("\n3 Lost St, Ankara")
    chrome.save("3 Lost St", "Ankara")
    chrome.wait_for("This address is already saved.")


def check_links(chrome, origin, log):
    """The page behind a link is requested before the click."""
    def requested():
        return log.read_text().count('"path":"/cities"')

    before = requested()
    chrome.open(f"{origin}/directory")
    chrome.wait_for("Directory")
    time.sleep(1)  # The browser uses the rules a moment after it has them, and tells nobody.
    click = chrome.point('nav a[href="/cities"]')
    deadline = time.monotonic() + 5
    while requested() == before:
        expect("page requested before the click", time.monotonic() < deadline, True)
        time.sleep(0.05)
    click()
    chrome.wait_for("Ankara:")
    expect("way of the page", chrome.run("performance.getEntriesByType('navigation')[0].deliveryType"), "navigational-prefetch")


def check_picture(chrome, origin):
    """Each screen gets the width that fits it, and nothing moves when the picture arrives after the list."""
    got = {}
    for screen, (width, dots, wanted, shown) in {"phone": (360, 2, 800, 328), "small phone": (320, 1, 400, 288), "large screen": (1280, 2, 1200, 544)}.items():
        chrome.open("about:blank", held="*/assets/hills.*")
        chrome.send("Emulation.setDeviceMetricsOverride", width=width, height=800, deviceScaleFactor=dots, mobile=dots > 1)
        chrome.send("Page.enable")
        chrome.send("Page.addScriptToEvaluateOnNewDocument", source="window.moved = 0; new PerformanceObserver(l => l.getEntries().forEach(e => moved += e.value)).observe({ type: 'layout-shift', buffered: true })")
        chrome.send("Page.navigate", url=f"{origin}/cities")
        chrome.wait_for("Ankara:")
        chrome.wait_until("document.fonts.status === 'loaded' && performance.getEntriesByName('first-contentful-paint').length")
        asked = chrome.paused.pop()
        chrome.send("Fetch.continueRequest", requestId=asked["requestId"])
        chrome.wait_until("document.querySelector('img').complete")
        chrome.run("requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => window.drawn = true, 100)))")
        chrome.wait_until("window.drawn")
        expect(f"moves on a {screen}", chrome.run("moved"), 0)
        expect(f"width of the picture on a {screen}", chrome.run("document.querySelector('img').getBoundingClientRect().width"), shown)
        expect(f"file for a {screen}", chrome.run(f"document.querySelector('img').srcset.includes({json.dumps(asked['request']['url'].removeprefix(origin) + f' {wanted}w')})"), True)
        got[screen] = chrome.run("performance.getEntriesByType('resource').find(e => e.name.includes('/hills.')).encodedBodySize")
    print(f"picture in bytes: {got}", file=sys.stderr)


def check_font(chrome, origin):
    """The heading is there before its font, and has the same size after it."""
    size = "JSON.stringify((() => { const r = document.createRange(); r.selectNodeContents(document.querySelector('h1')); const b = r.getBoundingClientRect(); return [b.width, b.height] })())"
    chrome.open("about:blank", held="*/assets/figtree.*")
    chrome.send("Page.navigate", url=f"{origin}/cities")
    chrome.wait_for("Ankara:")
    chrome.wait_until("performance.getEntriesByName('first-contentful-paint').length")
    expect("font before its file", chrome.run("[...document.fonts].map(f => f.family + ' ' + f.status).join()"), "Figtree loading,Figtree-until-loaded loaded")
    # A longer text shows a wrong number better than "Cities" does.
    chrome.run("(h => { h.textContent = 'The quick brown fox jumps over the lazy dog'; h.style.whiteSpace = 'nowrap' })(document.querySelector('h1'))")
    before = json.loads(chrome.run(size))
    chrome.send("Fetch.continueRequest", requestId=chrome.paused.pop()["requestId"])
    chrome.wait_until("[...document.fonts].every(f => f.status === 'loaded')")
    after = json.loads(chrome.run(size))
    print(f"heading before and after its font: {before} {after}", file=sys.stderr)
    expect("height of the heading", abs(after[1] - before[1]) <= 1, True)
    expect("width of the heading", abs(after[0] - before[0]) < 0.01 * after[0], True)


def check_upload(chrome, origin):
    """A visitor without scripts chooses a picture, and the page then shows it."""
    chrome.open(f"{origin}/pictures/Ankara", scripts=False)
    chrome.wait_for("There is none yet.")
    field = chrome.send("DOM.querySelector", nodeId=chrome.send("DOM.getDocument")["root"]["nodeId"], selector="input[type=file]")["nodeId"]
    chrome.send("DOM.setFileInputFiles", nodeId=field, files=[str(ROOT / "examples/addresses/server/hills.jpg")])
    chrome.run(SUBMIT)
    chrome.wait_until("document.querySelector('img')?.naturalWidth === 1200")
    expect("address after the upload", chrome.run("location.pathname"), "/pictures/Ankara")


def check_sign_in(chrome, folder):
    """A visitor signs in, saves with the form, loses the session and signs out."""
    page_port, api_port = free_port(), free_port()
    origin, settings = f"http://localhost:{page_port}", {"SIGN_IN": "on", "DATABASE_PATH": f"{folder}/sign-in.db"}

    def password_for(name):
        return subprocess.run([f"{folder}/api", "add-visitor", name], env={**os.environ, **settings}, check=True, capture_output=True, text=True, timeout=5).stdout.strip()

    def sign_in(password):
        chrome.wait_for("Password")
        chrome.run(FILL % ('"ömer"', json.dumps(password)))
        chrome.run(SUBMIT)

    running = []
    try:
        password = password_for("ömer")
        for name, port in (("api", api_port), ("page", page_port)):
            running.append(start(f"{folder}/{name}", port, stderr=subprocess.DEVNULL, API_URL=f"http://localhost:{api_port}", PUBLIC_URL=origin, **settings))
        chrome.open(origin)
        sign_in("wrong")
        chrome.wait_for("The name or the password is wrong.")
        sign_in(password)
        chrome.wait_to_react()
        expect("cookie that a script can read", chrome.run("document.cookie"), "")
        chrome.save("6 Own St", "Ankara")
        chrome.wait_for("6 Own St, Ankara")
        password = password_for("ömer")  # Ends the session.
        chrome.save("7 Own St", "Ankara")
        chrome.wait_for("Load the page again to sign in.")
        chrome.open(origin)
        sign_in(password)
        chrome.wait_to_react()
        chrome.run("location = '/directory'")
        chrome.wait_for("Signed in as ömer")
        chrome.run("document.querySelector('[data-part] a').click()")
        chrome.wait_for("You are signed in as ömer.")
        chrome.run("history.back()")
        chrome.wait_for("Signed in as ömer")
        chrome.run("history.forward()")
        chrome.wait_for("You are signed in as ömer.")
        chrome.run(SUBMIT)
        chrome.wait_for("Password")
        chrome.send("Fetch.enable", patterns=[{"urlPattern": "*/session/visitor"}])
        chrome.run("history.go(-2)")
        chrome.wait_until("location.pathname == '/directory'")
        expect("name on the kept page after the sign-out", chrome.run("document.querySelector('[data-part]').innerText"), "Sign in")
        chrome.run("history.forward()")
        time.sleep(0.3)
        expect("name after the sign-out", chrome.run("document.body.innerText.includes('ömer')"), False)
    finally:
        for server in running:
            server.kill()
            server.wait()


def check_filter(chrome, origin):
    """The form of a page without scripts leads to an address with the city."""
    chrome.open(f"{origin}/directory")
    chrome.wait_for("1 Main St, Ankara")
    chrome.run("document.querySelector('[name=city]').value = 'izmir'; document.querySelector('[type=submit]').click()")
    chrome.wait_for("Addresses in izmir")
    chrome.wait_for("2 Side St, Izmir")
    expect("address and field", chrome.run("location.pathname + location.search + ' ' + document.querySelector('[name=city]').value"), "/search?city=izmir izmir")
    expect("another city", chrome.run("document.body.innerText.includes('Ankara')"), False)


def check_without_island(chrome, origin, street, **how):
    """The browser sends the form itself, and the page service saves it."""
    def wait_until_loaded():
        # Before blood-web's script runs, the browser would send the form in any case.
        ready = "document.readyState === 'complete'" + (" && !!document.querySelector('[data-bw-island]')?.__bwBooting" if "held" in how else "")
        deadline = time.monotonic() + 10
        while not chrome.run(ready):
            expect("page loaded", time.monotonic() < deadline, True)
            time.sleep(0.02)

    chrome.open(origin, **how)
    chrome.wait_for("1 Main St, Ankara")
    wait_until_loaded()
    chrome.save(street, "Ankara")
    chrome.wait_for(f"{street}, Ankara")
    wait_until_loaded()
    chrome.save(street, "Ankara")
    chrome.wait_for("You can find it in the list.")
    chrome.run("history.back()")
    chrome.wait_for("Add address")
    expect("text after going back", chrome.run("document.querySelector('form input').value"), street)


def find_chrome():
    wanted = os.environ.get("CHROME")
    return next(filter(None, map(shutil.which, [wanted] if wanted else NAMES)), None) or sys.exit("Chrome was not found. Set CHROME to its path.")


def build(compiler, folder, *mode):
    """Like the image, except that `brotli` may be missing."""
    Path(folder, "target").mkdir()
    list(ThreadPoolExecutor().map(
        lambda args: subprocess.run([compiler, "build", *args], cwd=ROOT, check=True, stdout=sys.stderr, timeout=300),
        [("address_page.bw_call", "-o", f"{folder}/target/page.wasm", *WASM),
         ("address_server.main", *mode, "-o", f"{folder}/page"),
         ("address_api.main", *mode, "-o", f"{folder}/api")]))
    if shutil.which("brotli"):
        subprocess.run(["brotli", f"{folder}/target/page.wasm"], check=True)


def main(compiler):
    binary = find_chrome()
    tmp = tempfile.mkdtemp()
    try:
        build(compiler, tmp, "--dev")
        page_port, api_port = free_port(), free_port()
        origin = f"http://localhost:{page_port}"
        # A read from a hung Chrome would never end.
        signal.signal(signal.SIGALRM, lambda *_: sys.exit("The browser test took over 60 seconds"))
        signal.alarm(60)
        log = Path(tmp, "log")
        running = [start(f"{tmp}/page", page_port, stderr=log.open("w"), API_URL=f"http://localhost:{api_port}")]
        try:
            chrome = Chrome(binary, f"{tmp}/profile")
            running.append(chrome.process)
            chrome.visit(origin)
            chrome.wait_for("The list did not load.")
            chrome.save("1 Main St", "Ankara")
            chrome.wait_for("That did not save. Try again.")
            running.append(start(f"{tmp}/api", api_port, WEB_ORIGIN=origin))
            chrome.run("[...document.querySelectorAll('button')].find(b => b.innerText === 'Load the list again').click()")
            deadline = time.monotonic() + 5
            while chrome.run("!document.querySelector('ul')"):
                expect("list loaded again", time.monotonic() < deadline, True)
            expect("text kept in the form", chrome.run("document.querySelector('form input').value"), "1 Main St")
            chrome.run(SUBMIT)
            chrome.wait_for("1 Main St, Ankara")
            if chrome.run("!!document.querySelector('[role=alert]')"):
                raise SystemExit("the error stayed after the address was saved")
            chrome.save("1 Main St", "Ankara")
            chrome.wait_for("This address is already saved.")
            check_lost_answer(chrome)
            check_keyboard(chrome, origin)
            check_links(chrome, origin, log)
            check_filter(chrome, origin)
            check_picture(chrome, origin)
            check_font(chrome, origin)
            check_upload(chrome, origin)
            check_sign_in(chrome, tmp)
            if chrome.errors:
                raise SystemExit(f"errors on the page: {chrome.errors}")
            check_without_island(chrome, origin, "4 Plain St", scripts=False)
            check_without_island(chrome, origin, "5 Early St", held="*.wasm")
        finally:
            signal.alarm(0)
            print(log.read_text(), file=sys.stderr)
            for process in running:
                process.kill()
                process.wait()
    finally:
        # Chrome may still be writing to its profile.
        shutil.rmtree(tmp, ignore_errors=True)
    print("The form works in a browser")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
