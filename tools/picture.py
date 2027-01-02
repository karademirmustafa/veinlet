"""Draw the pictures of the example in the README again, for light and dark pages on GitHub."""
import base64
import os
import shutil
import signal
import sys
import tempfile

from test_browser import Chrome, build, find_chrome
from verify import ROOT, expect, free_port, request, start

ADDRESSES = [("12 Harbour St", "Izmir"), ("4 Station Rd", "Ankara"), ("27 Garden Ln", "Bursa")]


def main(compiler):
    tmp = tempfile.mkdtemp()
    try:
        build(compiler, tmp, "--dev")
        page_port, api_port = free_port(), free_port()
        origin = f"http://localhost:{page_port}"
        signal.signal(signal.SIGALRM, lambda *_: sys.exit("The pictures took over 60 seconds"))
        signal.alarm(60)
        running = [start(f"{tmp}/api", api_port, WEB_ORIGIN=origin),
                   start(f"{tmp}/page", page_port, API_URL=f"http://localhost:{api_port}")]
        try:
            for street, city in ADDRESSES:
                expect("add", request(api_port, "POST", "/v1/addresses", {"street": street, "city": city})[0], 201)
            chrome = Chrome(find_chrome(), f"{tmp}/profile")
            running.append(chrome.process)
            for scheme in ("light", "dark"):
                chrome.visit(origin)
                chrome.send("Emulation.setScrollbarsHidden", hidden=True)
                chrome.send("Emulation.setDeviceMetricsOverride", width=640, height=600, deviceScaleFactor=2, mobile=False)
                chrome.send("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])
                chrome.wait_for(ADDRESSES[-1][0])
                picture = chrome.send("Page.captureScreenshot", format="png")["data"]
                (ROOT / "docs" / f"example-{scheme}.png").write_bytes(base64.b64decode(picture))
        finally:
            signal.alarm(0)
            for process in running:
                process.kill()
                process.wait()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
