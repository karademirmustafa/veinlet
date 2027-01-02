"""Measure the memory of both services while 50 visitors send a picture of 2 MB at once. Needs Linux."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from test_browser import build
from verify import MAIN_ST, ROOT, expect, free_port, request, start

VISITORS, LIMIT = 50, {"page": 200, "api": 100}  # Megabytes.


def megabytes(process, field):
    with open(f"/proc/{process.pid}/status") as status:
        return round(int(re.search(rf"{field}:\s+(\d+)", status.read())[1]) / 1024, 1)


def main(compiler):
    picture = (ROOT / "examples/addresses/server/hills.jpg").read_bytes().ljust(2_000_000)
    form = b'--XX\r\nContent-Disposition: form-data; name="picture"; filename="a.jpg"\r\n\r\n' + picture + b"\r\n--XX--\r\n"
    tmp, running = tempfile.mkdtemp(), {}
    try:
        build(compiler, tmp)
        page_port, api_port = free_port(), free_port()
        running["page"] = start(f"{tmp}/page", page_port, stderr=subprocess.DEVNULL, API_URL=f"http://localhost:{api_port}")
        running["api"] = start(f"{tmp}/api", api_port, stderr=subprocess.DEVNULL)
        expect("add", request(api_port, "POST", "/v1/addresses", MAIN_ST)[0], 201)
        before = {name: megabytes(process, "VmRSS") for name, process in running.items()}
        began = time.monotonic()
        answers = list(ThreadPoolExecutor(VISITORS).map(lambda _: request(
            page_port, "POST", "/pictures/Ankara", form, "multipart/form-data; boundary=XX", **{"Sec-Fetch-Site": "same-origin"})[0], range(VISITORS)))
        seconds = round(time.monotonic() - began, 2)
        expect("answers", answers, [303] * VISITORS)
        most = {name: megabytes(process, "VmHWM") for name, process in running.items()}
    finally:
        for process in running.values():
            process.kill()
            process.wait()
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({"uploads": VISITORS, "seconds": seconds, "memory_mb": {"before": before, "most": most}}))
    expect("memory within its limit", all(most[name] <= LIMIT[name] for name in LIMIT), True)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
