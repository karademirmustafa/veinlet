"""Measure requests per second, waiting time and memory of the page service. Needs https://github.com/hatoo/oha."""
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile

from test_browser import build
from verify import expect, free_port, request, start

RUNS, SECONDS, CONNECTIONS = 3, "3s", "32"
STEADY = "2000"  # Requests per second, far below the limit, so waiting time does not include a queue.
ADDRESSES = 100


def fire(oha, url, *options):
    done = subprocess.run([oha, "--no-tui", "--output-format", "json", "-c", CONNECTIONS, "-z", SECONDS, *options,
                           "-H", "Accept-Encoding: gzip", url], check=True, stdout=subprocess.PIPE, timeout=30)
    result = json.loads(done.stdout)
    expect(f"statuses of {url}", list(result["statusCodeDistribution"]), ["200"])
    expect(f"errors of {url}", set(result["errorDistribution"]) - {"aborted due to deadline"}, set())
    return result


def megabytes(pid, field):
    with open(f"/proc/{pid}/status") as status:
        return round(int(re.search(rf"{field}:\s+(\d+)", status.read())[1]) / 1024, 1)


def output(*command):
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def main(compiler, oha):
    with open("/proc/cpuinfo") as info:
        processor = re.search(r"model name\s*:\s*(.+)", info.read())
    setup = {"compiler": output(compiler, "--version"), "oha": output(oha, "--version"),
             "processor": processor[1] if processor else platform.machine(), "cores": os.cpu_count()}
    tmp, running = tempfile.mkdtemp(), []
    try:
        build(compiler, tmp)
        page_port, api_port = free_port(), free_port()
        origin = f"http://127.0.0.1:{page_port}"
        page = start(f"{tmp}/page", page_port, API_URL=f"http://localhost:{api_port}")
        running.append(page)
        without_list = len(request(page_port, "GET", "/")[2])
        running.append(start(f"{tmp}/api", api_port, WEB_ORIGIN=origin))
        for n in range(ADDRESSES):
            expect("add", request(api_port, "POST", "/v1/addresses", {"street": f"{n} Main St", "city": "Ankara"})[0], 201)
        home = request(page_port, "GET", "/")[2].decode()
        with_list = len(request(page_port, "GET", "/", **{"Accept-Encoding": "gzip"})[2])
        paths = {"with_list": "/", "kept": "/directory", "file": re.search(r"/assets/page\.\w+\.wasm", home)[0]}

        def share(result):
            """Percent of the home pages that had the list. The others were sent while all threads were busy, and not compressed."""
            return 100 * (result["summary"]["sizePerRequest"] - without_list) / (with_list - without_list)

        memory = {"start": megabytes(page.pid, "VmRSS")}
        most, p99, lists = {name: [] for name in paths}, {name: [] for name in paths}, {"most": [], "steady": []}
        for _ in range(RUNS):
            for name, path in paths.items():
                fast = fire(oha, origin + path)
                most[name].append(fast["summary"]["requestsPerSec"])
                steady = fire(oha, origin + path, "-q", STEADY, "--latency-correction")
                p99[name].append(steady["latencyPercentiles"]["p99"] * 1000)
                if path == "/":
                    lists["most"].append(share(fast))
                    lists["steady"].append(share(steady))
        memory["peak"] = megabytes(page.pid, "VmHWM")
    finally:
        for process in running:
            process.kill()
            process.wait()
        shutil.rmtree(tmp, ignore_errors=True)

    def spread(values, digits=None):
        return {"median": round(statistics.median(values), digits), "lowest": round(min(values), digits),
                "highest": round(max(values), digits)}

    print(json.dumps({"setup": setup, "requests_per_second": {name: spread(v) for name, v in most.items()},
                      "p99_ms": {name: spread(v, 2) for name, v in p99.items()},
                      "percent_with_list": {name: spread(v, 1) for name, v in lists.items()}, "memory_mb": memory}, indent=2))


if __name__ == "__main__":
    tools = [shutil.which(tool) for tool in sys.argv[1:]]
    if len(tools) != 2 or None in tools:
        sys.exit("Usage: python3 tools/load.py path/to/blood path/to/oha")
    main(*map(os.path.abspath, tools))
