"""Measure requests per second, waiting time and memory of the page service. Needs https://github.com/hatoo/oha.

With a number of megabytes as the last argument, the service runs in a container with that much memory and one
processor core, and everything else runs on the other cores. Needs Linux and Docker."""
import base64
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from test_browser import build
from verify import ROOT, expect, free_port, request, start

RUNS, SECONDS, CONNECTIONS = 3, "3s", os.environ.get("CONNECTIONS", "32")
STEADY = "2000"  # Requests per second, far below the limit, so waiting time does not include a queue.
ADDRESSES = 100
IMAGE = "ubuntu:24.04"


# With SITE_PASSWORD, the service asks for it, which shows what one rule for all pages costs.
PASSWORD = {"Authorization": "Basic " + base64.b64encode(f"load:{secret}".encode()).decode()} if (secret := os.environ.get("SITE_PASSWORD")) else {}


def fire(oha, url, *options):
    done = subprocess.run([oha, "--no-tui", "--output-format", "json", "-c", CONNECTIONS, "-z", SECONDS, *options,
                           "-H", "Accept-Encoding: gzip", *(part for name, value in PASSWORD.items() for part in ("-H", f"{name}: {value}")), url], check=True, stdout=subprocess.PIPE, timeout=30)
    result = json.loads(done.stdout)
    expect(f"statuses of {url}", list(result["statusCodeDistribution"]), ["200"])
    expect(f"errors of {url}", set(result["errorDistribution"]) - {"aborted due to deadline"}, set())
    return result


def megabytes(pid, field):
    with open(f"/proc/{pid}/status") as status:
        return round(int(re.search(rf"{field}:\s+(\d+)", status.read())[1]) / 1024, 1)


def output(*command):
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def start_small(name, folder, port, api_url, memory):
    """Gives the client of the container and the process id of the service in it."""
    output("docker", "pull", "--quiet", IMAGE)
    client = Path(folder, "small")
    client.write_text(f"""#!/bin/sh
exec docker run --rm --name {name} --network host --log-driver none --cpuset-cpus 0 --memory {memory}m --memory-swap {memory}m \\
    -e PORT -e API_URL -e SITE_PASSWORD -e PICTURES=/pictures -v "{ROOT}/examples/addresses/server:/pictures:ro" -v "{folder}:/app:ro" -w /app {IMAGE} /app/page""")
    client.chmod(0o755)
    page = start(client, port, stderr=subprocess.DEVNULL, API_URL=api_url)
    return page, int(output("docker", "inspect", "--format", "{{.State.Pid}}", name))


def main(compiler, oha, limit=None):
    with open("/proc/cpuinfo") as info:
        processor = re.search(r"model name\s*:\s*(.+)", info.read())
    setup = {"compiler": output(compiler, "--version"), "oha": output(oha, "--version"),
             "processor": processor[1] if processor else platform.machine(), "cores": os.cpu_count()}
    tmp, running = tempfile.mkdtemp(), []
    try:
        build(compiler, tmp)
        page_port, api_port = free_port(), free_port()
        origin = f"http://127.0.0.1:{page_port}"
        api_url = f"http://localhost:{api_port}"
        if limit:
            setup.update(cores=1, memory_mb=limit)
            os.sched_setaffinity(0, os.sched_getaffinity(0) - {0})
            page, pid = start_small(f"veinlet-load-{os.getpid()}", tmp, page_port, api_url, limit)
        else:
            page = start(f"{tmp}/page", page_port, stderr=subprocess.DEVNULL, API_URL=api_url)
            pid = page.pid
        running.append(page)
        without_list = len(request(page_port, "GET", "/", **PASSWORD)[2])
        running.append(start(f"{tmp}/api", api_port, WEB_ORIGIN=origin))
        for n in range(ADDRESSES):
            expect("add", request(api_port, "POST", "/v1/addresses", {"street": f"{n} Main St", "city": "Ankara"})[0], 201)
        for _ in range(3):  # The crowd then finds the page in memory. Only 64 may wait for its first render.
            request(page_port, "GET", "/directory", **PASSWORD)
        home = request(page_port, "GET", "/", **PASSWORD)[2].decode()
        with_list = len(request(page_port, "GET", "/", **{"Accept-Encoding": "gzip"}, **PASSWORD)[2])
        paths = {"with_list": "/", "kept": "/directory", "file": re.search(r"/assets/page\.\w+\.wasm", home)[0]}

        def share(result):
            """Percent of the home pages that had the list. The others were sent while all threads were busy, and not compressed."""
            return 100 * (result["summary"]["sizePerRequest"] - without_list) / (with_list - without_list)

        memory = {"start": megabytes(pid, "VmRSS")}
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
        memory["peak"] = megabytes(pid, "VmHWM")
    finally:
        if limit:
            # Ending its client does not end a container. It is gone already if the service ran out of memory.
            subprocess.run(["docker", "rm", "--force", f"veinlet-load-{os.getpid()}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
    if len(sys.argv) not in (3, 4) or None in (tools := [shutil.which(tool) for tool in sys.argv[1:3]]):
        sys.exit("Usage: python3 tools/load.py path/to/blood path/to/oha [megabytes]")
    main(*map(os.path.abspath, tools), *map(int, sys.argv[3:]))
