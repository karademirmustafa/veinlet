"""Build the skill's template as a project of its own, the way an agent would, and send real requests."""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from verify import ROOT, build_tool, expect, free_port, island, request, start, stop

SKILL = ROOT / "skills/veinlet"


def run(*command, cwd, **env):
    subprocess.run(command, cwd=cwd, check=True, timeout=300, env={**os.environ, "BLOOD_PKG_ALLOW_LOCAL": "1", **env})


def publish(folder):
    """A Git repository with the package as it is now, so that unmerged changes are tested too."""
    shutil.copytree(ROOT / "veinlet", folder / "veinlet")
    run("git", "init", "-q", "-b", "main", cwd=folder)
    run("git", "add", "-A", cwd=folder)
    run("git", "-c", "user.name=test", "-c", "user.email=test@localhost", "commit", "-qm", "test", cwd=folder)


def free_ports():
    """The first of three free ports in a row."""
    while True:
        port = free_port()
        try:
            for near in (port + 1, port + 2):
                with socket.socket() as probe:
                    probe.bind(("127.0.0.1", near))
            return port
        except (OSError, OverflowError):
            continue


@contextmanager
def watching(project, tool, env, port, *options):
    """Gives a function that waits for a line of `veinlet dev`."""
    watch = subprocess.Popen([tool, "dev", "--port", str(port), *options], cwd=project, text=True, stdout=subprocess.PIPE, env=env)

    def wait(text):
        for line in watch.stdout:
            print(line, end="", file=sys.stderr)
            if text in line:
                return
            if "waiting for a fix" in line:
                break
        raise SystemExit(f"veinlet dev did not reach: {text}")

    try:
        yield wait
    finally:
        # Killed at once, it would leave its server behind.
        stop(watch)


def expect_backend(port, url):
    expect(f"{url} in the policy", f"connect-src 'self' {url};" in str(request(port, "GET", "/")[1]), True)


def expect_closed(*ports):
    for port in ports:
        try:
            request(port, "GET", "/healthz")
        except ConnectionRefusedError:
            continue
        raise SystemExit(f"Port {port} is still in use")


def check_dev(project, tool, env):
    """The page follows a save, and the program ends with its server."""
    wrong = subprocess.run([tool, "dev", "--port", "65534"], cwd=project, text=True, stderr=subprocess.PIPE, timeout=60)
    expect("port out of range", wrong.stderr, "--port must be a number from 1 to 65533\n")
    optimized = (project / "target/page.wasm").read_bytes()
    port = free_ports()
    with watching(project, tool, env, port) as wait:
        wait("page: tested and running")
        expect("reload script", b"/__dev/reload.js" in request(port, "GET", "/")[2], True)
        expect_backend(port, f"http://localhost:{port + 1}")
        sample = project / "sample_api.json"
        good = sample.read_text()
        sample.write_text(good.replace("Coffee", "Milk"))
        status, headers, items = request(port + 1, "GET", "/v1/items")
        expect("sample API", (status, headers["Access-Control-Allow-Origin"], [i["name"] for i in json.loads(items)]), (200, "*", ["Tea", "Milk"]))
        expect("path without a sample", request(port + 1, "GET", "/v1/other")[0], 404)
        status, headers, _ = request(port + 1, "OPTIONS", "/v1/items", **{"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
        expect("question before a save", (status, headers["Access-Control-Allow-Origin"], headers["Access-Control-Allow-Methods"], headers["Access-Control-Allow-Headers"]),
               (204, "*", "GET, POST", "content-type"))
        status, _, saved = request(port + 1, "POST", "/v1/items", {"name": "Juice"})
        expect("save", (status, json.loads(saved)), (201, {"id": 3, "name": "Juice"}))
        expect("saved", [i["name"] for i in json.loads(request(port + 1, "GET", "/v1/items")[2])], ["Tea", "Milk", "Juice"])
        sample.write_text("null")
        expect("wrong sample", request(port + 1, "GET", "/v1/items")[0], 500)
        sample.write_text(good)
        main = project / "site/main.blood"
        main.write_text(main.read_text().replace('v.text("Home")', 'v.text("Changed")'))
        wait("page: tested and running")
        expect("changed page", b"<h1>Changed</h1>" in request(port, "GET", "/")[2], True)
        expect("optimized file is kept", (project / "target/page.wasm").read_bytes() == optimized, True)
    expect_closed(port, port + 1, port + 2)
    with watching(project, tool, env, port, "--api", "http://api.test") as wait:
        wait("page: tested and running")
        expect_backend(port, "http://api.test")
        expect_closed(port + 1)
    with socket.create_server(("127.0.0.1", port + 1)), watching(project, tool, env, port) as wait:
        wait(f"The page asks the program at http://localhost:{port + 1}")
        wait("page: tested and running")
        expect_backend(port, f"http://localhost:{port + 1}")


def check_refusals(project, tool, env):
    """`veinlet check` fails when the pages show something else, and on a build server also when there is no Chrome."""
    def result(**more):
        done = subprocess.run([tool, "check"], cwd=project, text=True, stdout=sys.stderr, stderr=subprocess.PIPE, env={**env, **more}, timeout=300)
        return done.returncode, done.stderr

    steps = project / "browser.txt"
    good = steps.read_text()
    steps.write_text("open /\nsee Milk\n")
    code, why = result()
    expect("a text that is not there", (code, "browser.txt:2: see Milk:" in why, "\nTea\n" in why), (1, True, True))
    steps.write_text("open /\nopen /nowhere\n")
    code, why = result()
    expect("a page that is not there", (code, "browser.txt:2: the server does not answer /nowhere with 200" in why), (1, True))
    steps.write_text(good)
    for ci, wanted in ("", 0), ("true", 1):
        code, why = result(CHROME="missing", CI=ci)
        expect(f"check without Chrome, CI={ci}", (code, "Chrome was not found" in why), (wanted, True))


def check_add(project, tool, env):
    """Adds pages, one of them partly by hand, and the project still passes its own checks."""
    def add(name):
        return subprocess.run([tool, "add", name], cwd=project, text=True, stderr=subprocess.PIPE)

    pages = {"opening-hours": "Opening hours", "items": "Items", "tests": "Tests", "match": "Match"}
    main = project / "site/main.blood"
    main.write_text(main.read_text().replace('"/kept" => kept(),', '"/kept" => {\n                kept()\n            },'))
    layout = project / "site/layout.blood"
    layout.write_text(layout.read_text().replace('"Kept"),\n', '"Kept"),\n        ("/match", "This & that"),\n'))
    for name in (*pages, "cities/{name}"):
        expect(f"add {name}", add(name).returncode, 0)
    pages |= {"kept": "Kept", "": "Home"}
    linked = {**pages, "match": "This &amp; that"}
    subprocess.run([tool, "check"], cwd=project, check=True, env=env, timeout=300)
    port = free_port()
    server = start(project / "target/server", port, folder=project)
    try:
        for name, title in pages.items():
            status, _, page = request(port, "GET", f"/{name}")
            expect(name, (status, f"<h1>{title}</h1>".encode() in page, f'href="/{name}" aria-current="page">{linked[name]}</a>'.encode() in page, b"<footer>" in page), (200, True, True, True))
        for name, wanted, title in (("example", 200, "example"), ("%65xample", 200, "example"), ("nobody", 404, "Not found"), ("%3Cb%3E%ff", 404, "Not found")):
            status, _, page = request(port, "GET", f"/cities/{name}")
            expect(f"record {name}", (status, f"<h1>{title}</h1>".encode() in page), (wanted, True))
        home = request(port, "GET", "/")[2]
        expect("links of the first page", [f'href="/{name}">{title}</a>'.encode() in home for name, title in linked.items() if name], [True] * (len(linked) - 1))
        stop(server)
    finally:
        server.kill()


def main(compiler):
    version = json.loads((ROOT / "tools/toolchain.json").read_text())["version"]
    for file in (SKILL / "template/workspace.blood", ROOT / "cli/package.blood"):
        expect(f"pinned compiler in {file.name}", re.findall(r'toolchain: "(.+?)"', file.read_text()), [version])
    pin = json.loads((ROOT / "tools/toolchain.json").read_text())
    docker = (SKILL / "template/Dockerfile").read_text()
    expect("compiler in the image", [f"{pin['source']}blood-{version}-linux-" in docker, *(pin["sha256"][f"linux-{cpu}"] in docker for cpu in ("x86_64", "arm64"))], [True] * 3)
    expect("base images", re.findall(r"^FROM (\S+@\S+)", docker, re.M), re.findall(r"^FROM ((?:ubuntu|gcr)\S+)", (ROOT / "Dockerfile").read_text(), re.M))
    workflow = (SKILL / "template/.github/workflows/check.yml").read_text()
    expect("compiler in the workflow", (f"{pin['source']}blood-{version}-linux-x86_64" in workflow, pin["sha256"]["linux-x86_64"] in workflow), (True, True))
    expect("checkout action", {*re.findall(r"actions/checkout@\w+", workflow)}, {*re.findall(r"actions/checkout@\w+", (ROOT / ".github/workflows/verify.yml").read_text())})
    revisions = [set(re.findall(r'blood-web\.git", rev: "(\w+)"', path.read_text()))
                 for path in (SKILL / "template/site/package.blood", ROOT / "examples/addresses/page/package.blood")]
    expect("blood-web revision", *revisions)
    with tempfile.TemporaryDirectory() as temporary:
        source, project = Path(temporary, "source"), Path(temporary, "project")
        publish(source)
        port = free_port()
        tool, env = build_tool(compiler, temporary)
        env["BLOOD_PKG_ALLOW_LOCAL"] = "1"

        def new(name, **more):
            return subprocess.run([tool, "new", name, "--modules", source.as_uri()], cwd=temporary, text=True, stderr=subprocess.PIPE, env={**env, **more}, timeout=300)

        made = new("project")
        print(made.stderr, end="", file=sys.stderr)
        expect("new project", (made.returncode, made.stderr.startswith("Ready.")), (0, True))
        again = new("project")
        expect("existing directory", (again.returncode, "exists already" in again.stderr), (1, True))
        lost = new("lost", PATH="")
        expect("missing compiler leaves nothing behind", (lost.returncode, Path(temporary, "lost").exists()), (1, False))
        check_refusals(project, tool, env)
        refused = subprocess.run([project / "target/server"], cwd=project, env={**os.environ, "PORT": str(port), "API_URL": "http://api.example,"}, stderr=subprocess.DEVNULL, timeout=10)
        expect("start with an address that the policy drops", refused.returncode != 0, True)
        server = start(project / "target/server", port, folder=project, API_URL="http://localhost:8081/")
        try:
            _, headers, page = request(port, "GET", "/")
            policies = headers.get_all("Content-Security-Policy")
            expect("the page may call the backend", [p.count("connect-src 'self' http://localhost:8081;") for p in policies], [1])
            expect("island", request(port, "GET", island(page))[0], 200)
            kept = request(port, "GET", "/kept")
            expect("kept page", kept[0], 200)
            time.sleep(1.1)  # The page shows the second in which it was rendered.
            expect("same copy", request(port, "GET", "/kept")[2], kept[2])
            stop(server)
        finally:
            server.kill()
        check_add(project, tool, env)
        check_dev(project, tool, env)
    print("The skill's template works as a project of its own")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
