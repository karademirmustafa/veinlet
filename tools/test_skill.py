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

from verify import ROOT, expect, free_port, island, request, start, stop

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
def watching(project, compiler, port, api_url=""):
    """Gives a function that waits for a line of watch.py."""
    watch = subprocess.Popen([sys.executable, "watch.py"], cwd=project, text=True, stdout=subprocess.PIPE,
                             env={**os.environ, "BLOOD": str(compiler), "BLOOD_PKG_ALLOW_LOCAL": "1", "PORT": str(port), "API_URL": api_url})

    def wait(text):
        for line in watch.stdout:
            print(line, end="", file=sys.stderr)
            if text in line:
                return
            if "waiting for a fix" in line:
                break
        raise SystemExit(f"watch.py did not reach: {text}")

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


def check_watch(project, compiler):
    """The page follows a save, and the program ends with its server."""
    wrong = subprocess.run([sys.executable, "watch.py"], cwd=project, text=True, stderr=subprocess.PIPE, timeout=60,
                           env={**os.environ, "BLOOD": str(compiler), "PORT": "65534"})
    expect("port out of range", wrong.stderr, "PORT must be a number from 1 to 65533.\n")
    optimized = (project / "target/page.wasm").read_bytes()
    port = free_ports()
    with watching(project, compiler, port) as wait:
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
        expect("save without a sample", request(port + 1, "POST", "/v1/other", {})[0], 404)
        expect("save of something else", request(port + 1, "POST", "/v1/items", ["Juice"])[0], 400)
        sample.write_text('{"/empty": [], "/object": {}}')
        expect("saves to an empty list", [json.loads(request(port + 1, "POST", "/empty", {"name": "x"})[2])["id"] for _ in range(2)], [1, 2])
        expect("save without a list", request(port + 1, "POST", "/object", {"name": "x"})[0], 405)
        sample.write_text("null")
        expect("wrong sample", request(port + 1, "GET", "/v1/items")[0], 500)
        sample.write_text(good)
        main = project / "site/main.blood"
        main.write_text(main.read_text().replace('v.text("Home")', 'v.text("Changed")'))
        wait("page: tested and running")
        expect("changed page", b"<h1>Changed</h1>" in request(port, "GET", "/")[2], True)
        expect("optimized file is kept", (project / "target/page.wasm").read_bytes() == optimized, True)
    expect_closed(port, port + 1, port + 2)
    with watching(project, compiler, port, "http://api.test") as wait:
        wait("page: tested and running")
        expect_backend(port, "http://api.test")
        expect_closed(port + 1)
    with socket.create_server(("127.0.0.1", port + 1)), watching(project, compiler, port) as wait:
        wait(f"The page asks the program at http://localhost:{port + 1}")
        wait("page: tested and running")
        expect_backend(port, f"http://localhost:{port + 1}")


def check_browser_test(project):
    """It fails when the island does not run, and on a build server also when there is no Chrome."""
    expect("nothing for a commit", (project / "__pycache__").exists(), False)

    def result(**env):
        test = subprocess.run([sys.executable, "browser_test.py"], cwd=project, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env={**os.environ, **env})
        return test.returncode, "'Tea' did not appear" in test.stderr, "Chrome was not found" in test.stderr

    wasm = project / "target/page.wasm"
    built = wasm.read_bytes()
    wasm.write_bytes(built[:-1])
    expect("browser test of a broken island", result(), (1, True, False))
    wasm.write_bytes(built)
    expect("browser test without Chrome", result(CHROME="missing", CI=""), (0, False, True))
    expect("browser test without Chrome on a build server", result(CHROME="missing", CI="true"), (1, False, True))


def check_add_page(project, compiler, port):
    """Adds pages, one of them partly by hand, and the project still passes its own checks."""
    def add(name):
        return subprocess.run([sys.executable, "add_page.py", name], cwd=project, text=True, stderr=subprocess.PIPE)

    pages = {"opening-hours": "Opening hours", "items": "Items", "tests": "Tests", "match": "Match"}
    main = project / "site/main.blood"
    main.write_text(main.read_text().replace('"/kept" => kept(),', '"/kept" => {\n                kept()\n            },'))
    layout = project / "site/layout.blood"
    written = layout.read_text()
    layout.write_text(written.replace('"Kept"),\n', '"Kept"),\n        ("/match", "This & that"),\n'))
    for name in pages:
        expect(f"add {name}", add(name).returncode, 0)
    expect("add a page per record", add("cities/{name}").returncode, 0)
    files = {path: path.read_bytes() for path in (project / "site").iterdir()}
    for name, why in (("items", "exists already"), ("cities/{name}", "exists already"), ("cities/{id}", "exists already"), ("assets/{file}", "exists already"), ("cities-name", "cities_name_page.blood exists"), ("cities/{name}/more", "A name has"), ("cities/{na-me}", "A name has"), ("kept", "exists already"), ("healthz", "exists already"), ("Two words", "A name has"), ("../out", "A name has")):
        refused = add(name)
        expect(f"add {name}", (refused.returncode, why in refused.stderr), (1, True))
    expect("nothing changed", {path: path.read_bytes() for path in (project / "site").iterdir()} == files, True)
    layout.rename(layout.with_suffix(".away"))
    lost = add("about")
    expect("without the layout", (lost.returncode, "layout.blood is missing" in lost.stderr, "about" in main.read_text()), (1, True, False))
    layout.with_suffix(".away").rename(layout)
    main.write_text(main.read_text().replace("match path {", "match (path) {"))
    layout.write_text(layout.read_text().replace('("/kept", "Kept")', '("/kept", "Kept" )'))
    by_hand = add("about")
    line, link = '            "/about" => about_page(),\n', '        ("/about", "About"),\n'
    expect("lines to add by hand", (by_hand.returncode, line in by_hand.stderr, link in by_hand.stderr, by_hand.stderr.count("priv const")), (1, True, True, 0))
    layout.write_text(layout.read_text().replace('"Kept" ),\n', '"Kept"),\n' + link))
    main.write_text(main.read_text().replace("match (path) {\n", "match path {\n" + line))
    pages |= {"about": "About", "kept": "Kept", "": "Home"}
    linked = {**pages, "match": "This &amp; that"}
    run("sh", "check.sh", cwd=project, BLOOD=str(compiler), CHECK_PORT=str(port))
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
    expect("pinned compiler", re.findall(r'toolchain: "(.+?)"', (SKILL / "template/workspace.blood").read_text()), [version])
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
        # The skill as an agent has it, except for where its template gets Veinlet.
        skill = Path(shutil.copytree(SKILL, Path(temporary, "skill"), ignore=shutil.ignore_patterns("__pycache__")))
        manifest = skill / "template/site/package.blood"
        text = manifest.read_text()
        expect("veinlet sources", text.count("https://github.com/karademirmustafa/veinlet.git"), 1)
        manifest.write_text(text.replace("https://github.com/karademirmustafa/veinlet.git", source.as_uri()))
        port = free_port()
        run("sh", skill / "new.sh", project, cwd=temporary, BLOOD=os.path.relpath(compiler, os.path.realpath(temporary)), CHECK_PORT=str(port))
        check_browser_test(project)
        again = subprocess.run(["sh", skill / "new.sh", project], stderr=subprocess.DEVNULL)
        expect("existing directory", again.returncode, 2)
        lost = subprocess.run(["sh", skill / "new.sh", f"{project}2"], stderr=subprocess.DEVNULL, env={**os.environ, "BLOOD": "missing"})
        expect("missing compiler leaves nothing behind", (lost.returncode, Path(f"{project}2").exists()), (1, False))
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
            busy = subprocess.run(["sh", project / "check.sh"], env={**os.environ, "BLOOD": str(compiler), "BLOOD_PKG_ALLOW_LOCAL": "1", "CHECK_PORT": str(port)},
                                  stderr=subprocess.PIPE, text=True)
            expect("check on a port in use", (busy.returncode, busy.stderr), (1, f"Port {port} is in use. CHECK_PORT can name another.\n"))
            stop(server)
        finally:
            server.kill()
        check_add_page(project, compiler, port)
        check_watch(project, compiler)
    print("The skill's template works as a project of its own")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
