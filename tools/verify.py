"""Test, build and run the page and the API as separate services, then check both over real sockets."""
import base64
import contextlib
import gzip
import hashlib
import html
import http.client
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import struct
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
import zlib
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
WASM = ["--emit", "cdylib", "--target", "wasm32-unknown-unknown", "--opt", "z", "--lto", "full"]
WASM_BYTES, WASM_LIMIT = 179_822, 180_000  # Update both when a larger download is worth it.
MAIN_ST = {"street": "1 Main St", "city": "Ankara"}
ADDED = {"id": 1, **MAIN_ST}


def request(port, method, path, body=None, kind="application/json", **headers):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    if body:
        headers["Content-Type"] = kind
    client.request(method, path, body if isinstance(body, bytes) else json.dumps(body) if body else None, headers)
    response = client.getresponse()
    data = response.read()
    client.close()
    return response.status, response.headers, data


def expect(name, seen, wanted):
    if seen != wanted:
        raise SystemExit(f"{name}: expected {wanted}, got {seen}")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def build_tool(compiler, folder):
    """Our command line tool, and the variables with which it finds the compiler."""
    subprocess.run([compiler, "build", "veinlet.cli.main", "-o", f"{folder}/veinlet"], cwd=ROOT / "cli", check=True, stdout=sys.stderr, timeout=300)
    return f"{folder}/veinlet", {**os.environ, "PATH": f"{Path(compiler).parent}{os.pathsep}{os.environ['PATH']}"}


def start(binary, port, folder=None, stderr=None, **env):
    server = subprocess.Popen([binary], cwd=folder or Path(binary).parent, env={**os.environ, "FILES": str(ROOT / "examples/addresses/server"), "PORT": str(port), **env}, stderr=stderr)
    deadline = time.monotonic() + 5
    while True:
        try:
            expect("health", request(port, "GET", "/healthz")[0], 200)
            return server
        except OSError:
            if server.poll() is not None or time.monotonic() > deadline:
                server.kill()
                raise SystemExit(f"{binary} did not start")
            time.sleep(0.01)


def stop(server):
    server.send_signal(signal.SIGTERM)
    expect("clean stop", server.wait(timeout=10), 0)


def check_size(size):
    change = f"page.wasm is {size} bytes, {size - WASM_BYTES:+} against the recorded {WASM_BYTES}"
    print(change, file=sys.stderr)
    if size > WASM_LIMIT:
        raise SystemExit(f"page.wasm is over the limit of {WASM_LIMIT} bytes")


def island(page):
    link, = re.findall(r'data-bw-src="([^"]+)"', page.decode())
    # Any other attributes would make the browser download the file twice.
    expect("early requests", re.findall(r'<link rel="preload"[^>]+>', page.decode()), [f'<link rel="preload" href="{link}" as="fetch" crossorigin>'])
    return link


def check_update(port, folder):
    """A page service of the next version runs side by side with this one."""
    wasm = (folder / "target/page.wasm").read_bytes() + b"\0\2\1x"  # An empty custom section named "x".
    (folder / "next/target").mkdir(parents=True)
    shutil.copy(folder / "page", folder / "next")
    (folder / "next/target/page.wasm").write_bytes(wasm)
    next_port = free_port()
    newer = start(folder / "next/page", next_port)
    try:
        old, new = (island(request(p, "GET", "/")[2]) for p in (port, next_port))
        expect("new file", request(next_port, "GET", new)[2] == wasm, True)
        for p, link in ((port, new), (next_port, old)):
            status, headers, _ = request(p, "GET", link)
            expect("file of the other version", (status, headers["Cache-Control"]), (404, "no-store"))
        stop(newer)
    finally:
        newer.kill()


def check_store(folder):
    """With a shared folder, each version also sends the files of the other, even after that one stopped."""
    store, link = folder / "store", folder / "store-link"
    store.mkdir()
    link.symlink_to(store)
    ports, running, links = [free_port(), free_port()], [], []
    try:
        for wrong in ({"PUBLIC_URL": "example.com"}, {"API_URL": "http://api.example; x"}):
            refused = subprocess.run([folder / "page"], cwd=folder, env={**os.environ, "FILES": str(ROOT / "examples/addresses/server"), "PORT": str(ports[0]), **wrong}, stderr=subprocess.DEVNULL, timeout=10)
            expect(f"start with {wrong}", refused.returncode != 0, True)
        running.append(start(folder / "page", ports[0], API_URL="", API_INTERNAL_URL="http://localhost:1"))
        expect("policy for an API at the same address", "connect-src 'self';" in request(ports[0], "GET", "/")[1]["Content-Security-Policy"], True)
        stop(running.pop())
        for port, home in zip(ports, (folder, folder / "next")):
            running.append(start(home / "page", port, ASSET_STORE=str(link)))
            links.append(island(request(port, "GET", "/")[2]))
        for path in ("/robots.txt", "/sitemap.xml"):  # These two do not know their own address.
            expect_problem(ports[0], path, 404, "Page not found")
        expect("no address without PUBLIC_URL", b"canonical" in request(ports[0], "GET", "/")[2], False)
        script, = re.findall(r'<script[^>]* src="/assets/([^"]+)"', request(ports[0], "GET", "/")[2].decode())
        expect("shared script", (store / script).read_bytes() == request(ports[0], "GET", f"/assets/{script}")[2], True)
        (folder / "secret").write_text("x")
        (store / ".hidden").write_text("x")
        (store / "blood-boot.000000000000.js").write_text("x")
        for picture in re.findall(r'/assets/((?:hills|figtree)[^ ")]+)[ ")]', request(ports[0], "GET", "/cities")[2].decode()):
            shutil.copy(store / picture, store / re.sub("hills|figtree", "older", picture))
        for port, other, home in ((ports[0], links[1], "next/"), (ports[1], links[0], "")):
            status, headers, data = request(port, "GET", other)
            expect("shared file", (status, headers.get_content_type(), data == (folder / home / "target/page.wasm").read_bytes()),
                   (200, "application/wasm", True))
            expect("shared file is kept", "immutable" in headers["Cache-Control"], True)
            for name in ("page.0000000000000000.wasm", "..%2Fsecret", "%2E%2E%2Fsecret", ".hidden", ""):
                status, headers, _ = request(port, "GET", f"/assets/{name}")
                expect(f"no file {name!r}", (status >= 400, "immutable" in (headers["Cache-Control"] or "")), (True, False))
            status, headers, data = request(port, "GET", "/assets/blood-boot.000000000000.js")
            expect("script of another version", (status, headers.get_content_type(), data), (200, "text/javascript", b"x"))
            older = [request(port, "GET", f"/assets/{file.name}") for file in sorted(store.glob("older.*"), key=lambda file: file.suffix)]
            expect("pictures and font of another version", [(status, headers.get_content_type(), "immutable" in headers["Cache-Control"]) for status, headers, _ in older], [(200, "image/jpeg", True)] * 3 + [(200, "font/woff2", True)])
        stop(running[0])
        # Root may write anywhere, so this shows something only for other users.
        store.chmod(0o555)
        running[0] = start(folder / "page", ports[0], ASSET_STORE=str(link))
        store.chmod(0o755)
        stop(running[0])
        expect("file of a stopped version", request(ports[1], "GET", links[0])[0], 200)
        stop(running[1])
    finally:
        for server in running:
            server.kill()


def expect_links(headers, page, path):
    """Every page leads to the others, marks itself, and lets the browser load the next one early."""
    links = re.findall(r'<a href="([^"]+)"( aria-current="page")?>', re.search(r"<nav>(.*?)</nav>", page.decode())[1])
    expect(f"links of {path}", links, [(to, ' aria-current="page"' if to == path else "") for to in ("/", "/directory", "/cities")])
    expect(f"rules of {path}", headers.get_all("Speculation-Rules"), ['"/speculation-rules.json"'])


def expect_style(headers, page, island=False):
    """The policy allows the style in the page and, on a page without an island, no other."""
    policy = re.search("style-src ([^;]*)", headers["Content-Security-Policy"])[1].split()
    digest = base64.b64encode(hashlib.sha256(re.search(b"<style>(.*?)</style>", page, re.S)[1]).digest()).decode()
    wanted = ["'self'", "'unsafe-inline'"] if island else [f"'sha256-{digest}'"]
    expect("style is allowed", (policy, len(headers.get_all("Content-Security-Policy"))), (wanted, 1))


def check_languages(port):
    """The Turkish pages are kept apart from the English ones and lead to each other."""
    def texts(path):
        page = request(port, "GET", path)[2].decode()
        return re.search('<html lang="(.*?)"', page)[1], re.search("<h1>(.*?)</h1>", page)[1], re.findall('<a href="([^"]*)" lang="(.*?)" hreflang="(.*?)"', page)

    for _ in range(3):  # Also from their copies.
        expect("English list", texts("/directory"), ("en", "Directory", [("/tr/directory", "tr", "tr")]))
        expect("Turkish list", texts("/tr/directory"), ("tr", "Dizin", [("/directory", "en", "en")]))
        expect("Turkish city", texts("/tr/directory/Ankara"), ("tr", "Ankara", [("/directory/Ankara", "en", "en")]))
    expect("Turkish search", texts("/tr/search?city=%C4%B0zmir+%3Cb%3E%26"), ("tr", "İzmir &lt;b&gt;&amp; adresleri", [("/search?city=%C4%B0zmir%20%3Cb%3E%26", "en", "en")]))
    page = request(port, "GET", "/tr/directory")[2].decode()
    expect("Turkish links", re.findall('<a href="([^"]*)"(?: aria-current="(.*?)")?>(.*?)</a>', re.search("<nav>(.*?)</nav>", page)[1]),
           [("/", "", "Form"), ("/tr/directory", "page", "Dizin"), ("/cities", "", "Şehirler")])
    status, headers, body = request(port, "GET", "/tr/directory/Nowhere")
    expect("Turkish error", (status, "Nowhere için adres yok" in body.decode(), b'<html lang="tr"' in body, headers["Cache-Control"]), (404, True, True, "no-store"))


def expect_problem(port, path, status, title):
    """An error page that leads back to the start and that nobody keeps."""
    found, headers, page = request(port, "GET", path)
    expect(f"error page of {path}", (found, headers.get_content_type(), f"<h1>{title}</h1>".encode() in page, "no-store" in headers["Cache-Control"]),
           (status, "text/html", True, True))
    expect_links(headers, page, "")
    expect_style(headers, page)


def check_page(port, api_url, wasm):
    status, headers, page = request(port, "GET", "/")
    expect("page", (status, headers.get_content_type()), (200, "text/html"))
    expect("page may call the API", f"connect-src 'self' {api_url};" in headers["Content-Security-Policy"], True)
    expect_style(headers, page, island=True)
    for path in ("/", "/cities"):
        expect_links(*request(port, "GET", path)[1:], path)
    status, headers, rules = request(port, "GET", "/speculation-rules.json")
    expect("rules", (status, headers.get_content_type(), [*json.loads(rules)]), (200, "application/speculationrules+json", ["prefetch"]))
    # Follow the page's own links, so a broken one fails here and not in a browser.
    status, headers, data = request(port, "GET", island(page))
    expect("wasm", (status, headers.get_content_type(), data == wasm), (200, "application/wasm", True))
    expect("wasm is kept", "immutable" in headers["Cache-Control"], True)
    for accepted, encoding in (("gzip", "gzip"), ("gzip;q=0", None)):
        status, headers, data = request(port, "GET", island(page), **{"Accept-Encoding": accepted})
        expect("wasm encoding", (status, headers["Content-Encoding"], headers["Vary"]), (200, encoding, "Accept-Encoding"))
        expect("wasm bytes", (gzip.decompress(data) if encoding else data) == wasm, True)
        _, head, _ = request(port, "HEAD", island(page), **{"Accept-Encoding": accepted})
        expect("HEAD", (head["Content-Encoding"], head["Content-Length"]), (encoding, str(len(data))))
    script, = re.findall(r'<script[^>]* src="([^"]+)"', page.decode())
    status, headers, _ = request(port, "GET", script)
    expect("script", (status, headers.get_content_type()), (200, "text/javascript"))


def save_form(port, body=b"street=2+Main+St&city=Ankara", site="same-origin"):
    """What a browser does with the form when it runs no scripts."""
    return request(port, "POST", "/", body, "application/x-www-form-urlencoded", **{"Sec-Fetch-Site": site})


def check_picture(port):
    """The page offers each width with its real size, and keeps the place free until the picture is there."""
    page = request(port, "GET", "/cities")[2].decode()
    picture = re.search("<img [^>]*>", page)[0]
    offered = re.findall(r"(/assets/hills\.[0-9a-f]{16}\.jpg) (\d+)w", re.search('srcset="([^"]*)"', picture)[1])
    sizes = []
    for address, width in offered:
        status, headers, data = request(port, "GET", address)
        expect(f"picture of {width}", (status, headers.get_content_type(), data[:3], "immutable" in headers["Cache-Control"]), (200, "image/jpeg", b"\xff\xd8\xff", True))
        sizes.append(len(data))
    expect("widths, from small to large", ([int(width) for _, width in offered], sizes == sorted(set(sizes))), ([400, 800, 1200], True))
    expect("place for the picture", 'width="1200" height="675"' in picture, True)


def check_font(port):
    """The style names the font, and nothing asks for it earlier, which would hold back the page."""
    page = request(port, "GET", "/cities")[2].decode()
    address, = re.findall(r"/assets/figtree\.[0-9a-f]{16}\.woff2", page)
    expect("font in the style", (f"url({address})" in page, 'as="font"' in page), (True, False))
    status, headers, data = request(port, "GET", address)
    expect("font", (status, headers.get_content_type(), data[:4], "immutable" in headers["Cache-Control"]), (200, "font/woff2", b"wOF2", True))
    expect("pages without it", [b"figtree" in request(port, "GET", path)[2] for path in ("/", "/nope")], [False, False])


def check_moved(port):
    """Old addresses lead to the new ones, and what a visitor adds stays part of the path."""
    city = urllib.parse.quote("İzmir <b>&")
    for path, target in (("/list", "/directory"), ("/list?a=1&b=%0d%0a", "/directory?a=1&b=%0d%0a"), (f"/list/{city}", f"/directory/{city}"),
                         ("/list/%0d%0aX-Bad:1", "/directory/%0d%0aX-Bad:1"), ("/list//example.com", "/directory//example.com")):
        status, headers, _ = request(port, "GET", path)
        expect(f"moved {path}", (status, headers["Location"], headers["X-Bad"], headers["Cache-Control"]), (308, target, None, "public, max-age=3600"))
    status, headers, _ = request(port, "GET", "/map")
    expect("moved for now", (status, headers["Location"], headers["Cache-Control"]), (307, "/cities", "no-store"))
    expect("moved for a visitor with a copy", request(port, "GET", "/list", **{"If-None-Match": "*"})[0], 308)
    expect("moved with a backslash", request(port, "GET", "/list/\\example.com")[0], 400)
    expect("moved form", request(port, "POST", "/list")[0], 308)
    expect_problem(port, "/listing", 404, "Page not found")


def check_search(port, url):
    """Each page describes itself and names its one address, and the sitemap lists them all. `url` is what the service was told."""
    strange = "/directory/" + urllib.parse.quote("İzmir <b>&")
    for path, own, title, description in (
            ("/", "/", "Addresses", "Save an address and see all of them."),
            ("/cities", "/cities", "Cities", "How many addresses each city has."),
            ("/directory", "/directory", "Directory", "Every saved address."),
            ("/directory/%41nkara", "/directory/Ankara", "Ankara", "Addresses in Ankara."),
            (strange, strange, "İzmir <b>&", "Addresses in İzmir <b>&."),
            ("/tr/directory", "/tr/directory", "Dizin", "Kayıtlı bütün adresler."),
            ("/tr" + strange, "/tr" + strange, "İzmir <b>&", "İzmir <b>& adresleri.")):
        page = request(port, "GET", path)[2].decode()
        head = {name: html.unescape(text) for name, text in re.findall(r'<meta (?:name|property)="([^"]+)" content="([^"]*)">', page)}
        expect(f"description of {path}", [head.get(name) for name in ("description", "og:description", "og:title", "og:url", "twitter:card")],
               [description, description, title, url + own, "summary"])
        expect(f"address of {path}", re.findall(r'<link rel="canonical" href="([^"]*)">', page), [url + own])
        plain = own.removeprefix("/tr")
        expect(f"languages of {path}", re.findall(r'<link rel="alternate" hreflang="([^"]*)" href="([^"]*)">', page),
               [("en", url + plain), ("tr", f"{url}/tr{plain}"), ("x-default", url + plain)] if "directory" in own else [])
    expect("error pages have no address", b"canonical" in request(port, "GET", "/nope")[2], False)
    expect("robots", request(port, "GET", "/robots.txt")[2].decode(), f"User-agent: *\nAllow: /\nSitemap: {url}/sitemap.xml\n")
    status, headers, body = request(port, "GET", "/sitemap.xml")
    expect("sitemap", (status, headers.get_content_type()), (200, "application/xml"))
    listed = [entry.text for entry in ElementTree.fromstring(body).iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    expect("addresses in the sitemap", sorted(listed),
           sorted(url + path for path in ("/", "/cities", *(start + path for start in ("", "/tr") for path in ("/directory", "/directory/Ankara", "/directory/Bursa", "/directory/Izmir", strange)))))
    expect("pages in the sitemap", {request(port, "GET", page.removeprefix(url))[0] for page in listed}, {200})
    # From the second visit on, a copy does not wait for the renders of other pages.
    expect("kept sitemap", request(port, "GET", "/sitemap.xml")[2], body)
    return body


def check_slow_api(port, api_port):
    """A page that waits for the API must not hold up the others."""
    with ThreadPoolExecutor() as pool:
        with socket.create_server(("127.0.0.1", api_port)):
            waiting = pool.submit(request, port, "GET", "/directory")
            time.sleep(0.2)
            expect("health while waiting", request(port, "GET", "/healthz")[0], 200)
            expect("still waiting", waiting.done(), False)
        # The closed socket ends the wait.
        expect("directory without a copy", waiting.result()[0], 503)
    expect_problem(port, "/directory", 503, "Not available")
    expect_problem(port, "/search?city=Ankara", 503, "Not available")
    expect_problem(port, "/pictures/Ankara", 503, "Not available")
    with ThreadingHTTPServer(("127.0.0.1", api_port), BaseHTTPRequestHandler) as api, ThreadPoolExecutor() as pool:
        pool.submit(api.serve_forever)
        try:
            expect_problem(port, "/pictures/Ankara", 503, "Not available")  # This one answers, but with a 501.
        finally:
            api.shutdown()
    form = b'--XX\r\nContent-Disposition: form-data; name="picture"; filename="a"\r\n\r\n\xff\xd8\xff\r\n--XX--'
    answer = request(port, "POST", "/pictures/Ankara", form, "multipart/form-data; boundary=XX", **{"Sec-Fetch-Site": "same-origin"})
    expect("upload without the API", (answer[0], b"before you try again" in answer[2]), (503, True))


def check_slow_save(port, api_port):
    """An application's own route that waits for the API must not hold up the others."""
    with ThreadPoolExecutor() as pool, socket.create_server(("127.0.0.1", api_port)):
        saves = [pool.submit(save_form, port) for _ in range(2)]
        time.sleep(0.2)
        for path in ("/healthz", "/"):
            began = time.monotonic()
            expect("page while saving", (request(port, "GET", path)[0], time.monotonic() - began < 1), (200, True))
        expect("still saving", any(save.done() for save in saves), False)
        for save in saves:
            status, _, page = save.result()
            expect("save without an answer", (status, b"may not be saved" in page), (503, True))


def check_form(port):
    """Changes the list, so it comes before the checks that need an unchanged one."""
    status, headers, _ = save_form(port)
    expect("save", (status, headers["Location"]), (303, "/"))
    expect("saved", b"<li>2 Main St, Ankara</li>" in request(port, "GET", "/")[2], True)
    for body, wanted, why in ((b"street=2+Main+St&city=Ankara", 409, b"<h1>This address is already saved"), (b"street=+&city=Ankara", 422, b"Enter a street")):
        status, headers, page = save_form(port, body)
        expect("not saved", (status, headers["Cache-Control"], why in page), (wanted, "private, no-store", True))
        expect_style(headers, page)
    expect("form of another website", save_form(port, b"street=3+Main+St&city=Ankara", "cross-site")[0], 403)
    page = request(port, "GET", "/")[2]
    expect("nothing else saved", (b"2 Main St" in page, b"3 Main St" in page), (True, False))


def answer(api, body):
    """One reply of a pretended API."""
    reply(api.accept()[0], body)


def reply(connection, body):
    connection.recv(4096)
    connection.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body))
    connection.close()


def check_home(port, api_port):
    """The list is in the first HTML, and a silent API delays the form only briefly."""
    def home():
        began = time.monotonic()
        page = request(port, "GET", "/")[2]
        expect("form", (b"<main><h1>Addresses</h1><div" in page and b"<form" in page, page.endswith(b"</html>")), (True, True))
        return page, time.monotonic() - began

    with socket.create_server(("127.0.0.1", api_port)) as api, ThreadPoolExecutor(30) as pool:
        api.settimeout(5)
        visit = pool.submit(home)
        answer(api, json.dumps([{**ADDED, "street": "<b>"}]).encode())
        expect("list", b"<li>&lt;b&gt;, Ankara</li>" in visit.result()[0], True)
        # More than can wait at a time, so the others get the form at once.
        visits = [v.result() for v in [pool.submit(home) for _ in range(30)]]
        expect("list without the API", any(b"<li>" in page for page, _ in visits), False)
        expect("longest wait under a second", max(wait for _, wait in visits) < 1, True)
        expect("some did not wait", min(wait for _, wait in visits) < 0.3, True)


def check_stream(port, api_port):
    """The heading arrives while the API is silent, and the rest when it answers or fails."""
    def begin(method="GET", **headers):
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        client.request(method, "/cities", headers=headers)
        response = client.getresponse()
        expect("streamed page", (response.status, response.headers.get_content_type()), (200, "text/html"))
        return client, response

    def rest(response):
        data = response.read()
        expect("whole page", data.endswith(b"</main></body></html>"), True)
        return data

    with socket.create_server(("127.0.0.1", api_port)) as api:
        api.settimeout(5)
        client, response = begin()
        first = response.read1()
        expect("first part", b"<main><h1>Cities</h1><img " in first and first.endswith(b">"), True)
        expect_style(response.headers, first)
        answer(api, json.dumps([ADDED, {**ADDED, "id": 2, "street": "2"}, {**ADDED, "id": 3, "city": "<b>"}]).encode())
        expect("rest", b"<li>Ankara: 2</li><li>&lt;b&gt;: 1</li>" in rest(response), True)
        client, response = begin(**{"Accept-Encoding": "gzip"})
        expect("compressed", (response.headers["Content-Encoding"], response.headers["Vary"]), ("gzip", "Accept-Encoding"))
        page = zlib.decompressobj(31)
        expect("compressed first part", b"<main><h1>Cities</h1><img " in page.decompress(response.read1()), True)
        answer(api, json.dumps([ADDED]).encode())
        expect("compressed rest", page.decompress(response.read()).endswith(b"<li>Ankara: 1</li></ul></main></body></html>"), True)
        expect("end of the gzip file", (page.eof, page.unused_data), (True, b""))
        for _ in range(20):  # Each answer comes at another moment of the server's loop.
            client, response = begin()
            answer(api, b"[]")
            expect("rest of an empty list", b"<ul></ul>" in rest(response), True)
        # Eight pages can wait at a time. Those of visitors who left are not loaded.
        waiting, calls = [], []
        for _ in range(8):
            waiting.append(begin())
            calls.append(api.accept()[0])  # The next visitor comes too late to share this one.
        gone = [begin() for _ in range(20)]
        for client, response in gone:
            client.close()
            response.close()
        time.sleep(0.2)
        expect("health while streams wait", request(port, "GET", "/healthz")[0], 200)
        for call in calls:
            reply(call, b"[]")
        for client, response in waiting:
            rest(response)
        for _ in range(8):
            begin("HEAD")[0].close()
        api.settimeout(0.5)
        try:
            api.accept()
            raise SystemExit("the API was asked for a page that nobody reads")
        except TimeoutError:
            pass
    expect("readable without the API", b'<p role="alert">The list is not available.' in rest(begin()[1]), True)


class ListApi(BaseHTTPRequestHandler):
    addresses = [ADDED]

    def do_GET(self):
        body = json.dumps(self.addresses).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def check_https(folder):
    """The page service reads from an https API only if its certificate is trusted and names the host."""
    cert, key, config = folder / "cert.pem", folder / "key.pem", folder / "openssl.cnf"
    # Own settings, because macOS and Linux add different extensions by default.
    config.write_text("[req]\ndistinguished_name=name\nx509_extensions=ext\nprompt=no\n[name]\nCN=localhost\n"
                      "[ext]\nsubjectAltName=DNS:localhost\nbasicConstraints=critical,CA:FALSE\n")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-config", config,
                    "-keyout", key, "-out", cert], check=True, stdout=sys.stderr, timeout=30)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    with ThreadingHTTPServer(("127.0.0.1", 0), ListApi) as api, ThreadPoolExecutor() as pool:
        api.socket = tls.wrap_socket(api.socket, server_side=True)
        pool.submit(api.serve_forever)
        try:
            for name, host, trust, wanted in [
                ("trusted certificate", "localhost", {"SSL_CERT_FILE": str(cert)}, 200),
                ("unknown certificate", "localhost", {}, 503),
                ("certificate of another host", "127.0.0.1", {"SSL_CERT_FILE": str(cert)}, 503),
            ]:
                port = free_port()
                page = start(f"{folder}/page", port, API_INTERNAL_URL=f"https://{host}:{api.server_port}", **trust)
                try:
                    status, _, body = request(port, "GET", "/directory")
                    expect(name, (status, b"Ankara" in body), (wanted, wanted == 200))
                    stop(page)
                finally:
                    page.kill()
        finally:
            api.shutdown()


def check_renewal(folder, api_port):
    """The backend replaces a copy that is still fresh, and only with the key."""
    port = free_port()
    log = Path(folder, "counters")
    page = start(f"{folder}/page", port, stderr=log.open("w"), API_URL=f"http://localhost:{api_port}", RENEW_KEY="secret")
    try:
        expect("first copy", b"Bursa" in request(port, "GET", "/directory")[2], False)
        expect("first copies of cities", [request(port, "GET", f"/directory/{city}")[0] for city in ("Bursa", "%42ursa", "Ankara")], [404, 404, 200])
        expect("add", request(api_port, "POST", "/v1/addresses", {**MAIN_ST, "city": "Bursa"})[0], 201)
        for name, headers, status, renewed in [
            ("no key", {}, 401, False),
            ("wrong key", {"Authorization": "Bearer other"}, 401, False),
            ("right key", {"Authorization": "Bearer secret"}, 204, True),
        ]:
            expect(f"renewal with {name}", request(port, "POST", "/directory", **headers)[0], status)
            expect(f"page after {name}", b"Bursa" in request(port, "GET", "/directory")[2], renewed)
        expect("first Turkish copies", [request(port, "GET", path)[0] for path in ("/tr/directory", "/tr/directory/Bursa")], [200, 200])
        expect("add another", request(api_port, "POST", "/v1/addresses", {**MAIN_ST, "street": "New St 7", "city": "Bursa"})[0], 201)
        key, before = {"Authorization": "Bearer secret"}, log.stat().st_size
        for path, headers, status in (("/renew-pages?shows=addresses", {}, 401), ("/renew-pages", key, 400), ("/renew-pages?shows=addresses&shows=city:Bursa", key, 204), ("/renew-pages?shows=city:Bursa", key, 204)):
            expect(f"renewal by name {path}", request(port, "POST", path, **headers)[0], status)
        for path in ("/directory", "/directory/Bursa", "/tr/directory", "/tr/directory/Bursa"):
            _, headers, body = request(port, "GET", path)
            expect(f"{path} after a renewal by name", (b"New St 7" in body, "Veinlet-Shows" in headers), (True, False))
        expect("search", [request(port, "GET", f"/search?city={n}")[0] for n in range(3)], [200] * 3)
        stop(page)
        expect("pages renewed by name", sorted(line["fields"]["path"] for line in map(json.loads, log.read_text()[before:].splitlines()) if line["msg"] == "render"),
               ["/directory", "/directory/Bursa", "/directory/Bursa", "/tr/directory", "/tr/directory/Bursa", "/tr/directory/Bursa"])
        expect("counters without the searches", [line["fields"] for line in map(json.loads, log.read_text().splitlines()) if line["msg"] == "kept pages"],
               [{"hits": 7, "waited": 0, "refused": 0, "renders": 13, "failures": 0, "dropped": 0}])
    finally:
        page.kill()


def check_password(folder, api_port):
    """One rule closes every kind of page, and also addresses without a page."""
    def basic(text):
        return {"Authorization": "Basic " + base64.b64encode(text.encode()).decode()}

    unreadable = subprocess.run([f"{folder}/page"], cwd=folder, env={**os.environ, "FILES": str(ROOT / "examples/addresses/server"), "PORT": str(free_port()), "SITE_PASSWORD": "\udcff"}, stderr=subprocess.DEVNULL, timeout=5)
    expect("start with an unreadable password", unreadable.returncode == 0, False)
    port, right = free_port(), basic("anyone:geheim:ü")
    page = start(f"{folder}/page", port, stderr=subprocess.DEVNULL, API_URL=f"http://localhost:{api_port}", PUBLIC_URL="https://veinlet.example", RENEW_KEY="key", SITE_PASSWORD="geheim:ü")
    try:
        script = re.search(r"/assets/page\.\w+\.wasm", request(port, "GET", "/", **right)[2].decode())[0]
        pages = ("/", "/cities", "/directory", "/directory/Ankara", "/search?city=Ankara", "/sitemap.xml", script)
        for path in pages * 3:  # From the second visit on, kept pages have a worker of their own.
            expect(f"{path} with the password", request(port, "GET", path, **right)[0], 200)
        kept = request(port, "GET", "/directory", **right)[1]["ETag"]
        expect("scheme in small letters", request(port, "GET", "/", Authorization=right["Authorization"].replace("Basic", "basic"))[0], 200)
        for path in (*pages, "/nothing", "/%64irectory"):
            for method in ("GET", "HEAD", "POST"):
                for headers in ({}, {"If-None-Match": kept}, basic("geheim:ü:"), basic("geheim"), {"Authorization": "Basic ?"}, {"Authorization": "Bearer key"}):
                    status, got, _ = request(port, method, path, **headers)
                    expect(f"{method} {path} with {headers}", (status, got["Cache-Control"], got["WWW-Authenticate"]), (401, "no-store", 'Basic realm="site", charset="UTF-8"'))
        expect_problem(port, "/", 401, "Password needed")
        expect("health without a password", request(port, "GET", "/healthz")[0], 200)
        expect("renewal with its own key", [request(port, "POST", "/renew-pages?shows=addresses", **headers)[0] for headers in ({}, right, {"Authorization": "Bearer key"})], [401, 401, 204])
        stop(page)
    finally:
        page.kill()


def check_sign_in(folder, open_port):
    """Only somebody with a session may write, and nobody sees the page of another visitor."""
    database = {"DATABASE_PATH": f"{folder}/sign-in.db", "SIGN_IN": "on"}

    def password_for(name):
        return subprocess.run([f"{folder}/api", "add-visitor", name], env={**os.environ, **database}, check=True, capture_output=True, text=True, timeout=5).stdout.strip()

    for name, settings in (*((name, {"SIGN_IN": value}) for name in ("api", "page") for value in ("true", "\udcff")), *(("api", {"SESSION_SECONDS": value}) for value in ("0", "-1", str(2**63 - 1)))):
        mistyped = subprocess.run([f"{folder}/{name}"], cwd=folder, env={**os.environ, **database, "FILES": str(ROOT / "examples/addresses/server"), "PORT": str(free_port()), **settings}, stderr=subprocess.DEVNULL, timeout=5)
        expect(f"start of the {name} with {settings}", mistyped.returncode == 0, False)
    for names in ((), ("",), ("Ada", "Lovelace")):
        expect(f"visitors {names}", subprocess.run([f"{folder}/api", "add-visitor", *names], env={**os.environ, **database}, stderr=subprocess.DEVNULL, timeout=5).returncode == 0, False)
    port, secure_port, api_port = free_port(), free_port(), free_port()
    origin = f"http://localhost:{port}"
    own, strange = {"Origin": f"http://127.0.0.1:{port}"}, {"Origin": "http://other.test"}
    passwords = {name: password_for(name) for name in ("ada <b>&", "ömer")}
    api = start(f"{folder}/api", api_port, stderr=subprocess.DEVNULL, **database)
    settings = {"API_URL": f"http://localhost:{api_port}", "SIGN_IN": "on", "stderr": subprocess.DEVNULL}
    page, secure = start(f"{folder}/page", port, PUBLIC_URL=origin, **settings), start(f"{folder}/page", secure_port, **settings)

    def sign_in(name, password, headers=own, at=port):
        status, got, body = request(at, "POST", "/session", urllib.parse.urlencode({"name": name, "password": password}).encode(), "application/x-www-form-urlencoded", **headers)
        return status, got["Set-Cookie"], body.decode()

    def add(street, **headers):
        status, got, _ = request(port, "POST", "/api/v1/addresses", {"street": street, "city": "Ankara"}, **headers)
        return status, got["Set-Cookie"]

    def streets():
        return [a["street"] for a in json.loads(request(api_port, "GET", "/v1/addresses")[2])]

    for method, path in (("GET", "/session"), ("POST", "/session"), ("POST", "/session/end"), ("GET", "/mine"), ("GET", "/api/v1/addresses"), ("POST", "/api/v1/addresses")):
        expect(f"{method} {path} without the setting", request(open_port, method, path)[0], 404)
    cleared = "session=; Path=/; Max-Age=0; SameSite=Lax; HttpOnly"
    try:
        # The API itself refuses, whoever asks.
        for headers in ({}, {"Authorization": "Bearer "}, {"Authorization": f"Bearer {passwords['ömer']}"}):
            expect("address without a session", request(api_port, "POST", "/v1/addresses", MAIN_ST, **headers)[0], 401)
            expect("picture without a session", request(api_port, "PUT", "/v1/pictures/Ankara", b"x", "image/png", **headers)[0], 401)
            expect("visitor without a session", request(api_port, "GET", "/v1/session", **headers)[0], 401)
            expect("own addresses without a session", request(api_port, "GET", "/v1/session/addresses", **headers)[0], 401)
        for path in ("/", "/mine"):
            status, headers, _ = request(port, "GET", path)
            expect(f"{path} without a session", (status, headers["Location"], headers["Cache-Control"]), (303, "/session", "no-store"))
        expect("list without a session", request(port, "GET", "/api/v1/addresses")[0], 200)
        expect("address through the page without a session", add("1 Main St", **own)[0], 401)
        expect("sign-in from another website", sign_in("ömer", passwords["ömer"], strange)[:2], (403, None))
        for name, password in (("ömer", "wrong"), ("nobody", passwords["ömer"]), ("", "")):
            status, cookie, body = sign_in(name, password)
            expect(f"sign-in as {name!r}", (status, cookie, "The name or the password is wrong." in body), (401, None, True))
        visitors = {}
        for name, password in passwords.items():
            status, cookie, _ = sign_in(name, password)
            expect("cookie", (status, re.sub("=[-_\\w]{43};", "=token;", cookie)), (303, "session=token; Path=/; Max-Age=43200; SameSite=Lax; HttpOnly"))
            visitors[name] = {"Cookie": f"other=1; {cookie.split(';')[0]}"}
        cookie = sign_in("ömer", passwords["ömer"], {"Origin": f"http://127.0.0.1:{secure_port}"}, secure_port)[1]
        expect("cookie behind https", (cookie.startswith("__Host-session="), "; Secure" in cookie), (True, True))

        def own_page(name):
            status, headers, body = request(port, "GET", "/session", **visitors[name])
            return status, headers["Cache-Control"], re.search("signed in as (.*?)\\.</p>", body.decode())[1]

        with ThreadPoolExecutor(8) as pool:
            names = [*visitors] * 20
            expect("own page", list(pool.map(own_page, names)), [(200, "no-store", html.escape(name)) for name in names])
        for path in ("/", "/directory", "/cities"):
            answers = [request(port, "GET", path, **visitors[name]) for name in visitors]
            expect(f"{path} is the same for everyone", (answers[0][2], [a[0] for a in answers], [a[1]["Set-Cookie"] for a in answers]), (answers[1][2], [200, 200], [None, None]))

        ada, omer = visitors.values()
        expect("address with a session", add("1 Main St", **own, **ada), (201, None))
        expect("address from another website", add("2 Main St", **strange, **ada)[0], 403)
        expect("address from a page that hides its origin", add("2 Main St", **ada)[0], 403)
        plain = urllib.parse.urlencode({"street": "3 Main St", "city": "Ankara"}).encode(), "application/x-www-form-urlencoded"
        expect("form without JavaScript", [request(port, "POST", "/", *plain, **headers)[0] for headers in (own, {**strange, **ada}, {**own, **ada})], [401, 403, 303])
        expect("saved", streets(), ["1 Main St", "3 Main St"])

        boundary = "multipart/form-data; boundary=x"
        picture = b'--x\r\nContent-Disposition: form-data; name="picture"; filename="a.png"\r\n\r\n\x89PNG\r\n\x1a\n\r\n--x--\r\n'
        for path, body, kind in (("/", *plain), ("/pictures/Ankara", picture, boundary)):
            status, headers, text = request(port, "POST", path, body, kind, **own, Cookie="session=x")
            expect(f"{path} with a made-up token", (status, headers["Set-Cookie"], b'href="/session"' in text), (401, cleared, True))
        expect("picture", [request(port, "POST", "/pictures/Ankara", picture, boundary, **headers)[0] for headers in ({**strange, **ada}, {**own, **ada})], [403, 303])

        def mine(name):
            status, headers, body = request(port, "GET", "/mine", **visitors[name])
            return status, headers["Cache-Control"], re.findall("<li>(.*?)</li>", body.decode())

        expect("address of the other visitor", add("5 Side St", **own, **omer)[0], 201)
        expect("address that somebody else added", add("1 Main St", **own, **omer)[0], 409)
        # Many at once, for the same path.
        with ThreadPoolExecutor(40) as pool:
            wanted = {"ada <b>&": ["1 Main St, Ankara", "3 Main St, Ankara"], "ömer": ["5 Side St, Ankara"]}
            expect("own addresses", list(pool.map(mine, names)), [(200, "private, no-store", wanted[name]) for name in names])

        expect("sign-out from another website", request(port, "POST", "/session/end", **strange, **ada)[0], 403)
        status, headers, _ = request(port, "POST", "/session/end", **own, **ada)
        expect("sign-out", (status, headers["Location"], headers["Set-Cookie"]), (303, "/session", cleared))
        expect("token after the sign-out", add("4 Main St", **own, **ada), (401, cleared))
        with contextlib.closing(sqlite3.connect(database["DATABASE_PATH"])) as db, db:
            expect("no token in the database", omer["Cookie"][-43:] in str(db.execute("SELECT * FROM sessions").fetchall()), False)
            db.execute("UPDATE sessions SET ends_at = ?", (int(time.time()),))
        expect("token after its time", add("4 Main St", **own, **omer), (401, cleared))
        status, headers, body = request(port, "GET", "/session", **omer)
        expect("page after its time", (status, headers["Set-Cookie"], b"Your session is over." in body), (200, cleared, True))
        status, headers, body = request(port, "GET", "/mine", **omer)
        expect("own addresses after its time", (status, b"Your session is over." in body, b'href="/session"' in body, b"<li>" in body), (200, True, True, False))
        again = {"Cookie": sign_in("ömer", passwords["ömer"])[1].split(";")[0]}
        password_for("ömer")
        expect("token after a new password", add("4 Main St", **own, **again)[0], 401)
        expect("old password", sign_in("ömer", passwords["ömer"])[0], 401)
        expect("nothing else saved", streets(), ["1 Main St", "3 Main St", "5 Side St"])
        stop(api)
        for method, path in (("GET", "/session"), ("POST", "/session/end"), ("POST", "/api/v1/addresses")):
            status, headers, _ = request(port, method, path, **own, **again)
            expect(f"{method} {path} without the API", (status, headers["Set-Cookie"]), (503, None))
        stop(page)
        stop(secure)
    finally:
        for server in (api, page, secure):
            server.kill()


def check_upload(port, api_port):
    """A file reaches the API as the visitor sent it, or the visitor reads what is wrong with it."""
    limit = 2_000_000
    def send(data, path="/pictures/Ankara", kind="multipart/form-data; boundary=XX", site="same-origin", name="picture"):
        body = b'--XX\r\nContent-Disposition: form-data; name="%s"; filename="a.jpg"\r\nContent-Type: image/jpeg\r\n\r\n%s\r\n--XX--\r\n' % (name.encode(), data)
        return request(port, "POST", path, body, kind, **{"Sec-Fetch-Site": site})

    picture = (ROOT / "examples/addresses/server/hills.jpg").read_bytes()
    expect("no picture yet", b"There is none yet." in request(port, "GET", "/pictures/Ankara")[2], True)
    for name, status, text, answer in (
            ("text", 415, b"not a JPEG, PNG or WebP", send(b"<script>alert(1)</script>")),
            ("nothing", 422, b"Choose a file.", send(b"")),
            ("another field", 422, b"Choose a file.", send(picture, name="other")),
            ("too much", 413, b"too large", send(picture.ljust(limit + 1))),
            ("half a form", 400, b"did not arrive whole", request(port, "POST", "/pictures/Ankara", b"--XX\r\nContent-Disposition", "multipart/form-data; boundary=XX", **{"Sec-Fetch-Site": "same-origin"})),
            ("another website", 403, b"another website", send(picture, site="cross-site")),
            ("unknown city", 404, b"Save an address in Nowhere first.", send(picture, path="/pictures/Nowhere"))):
        expect(f"upload of {name}", (answer[0], text in answer[2], "no-store" in answer[1]["Cache-Control"]), (status, True, True))
    expect("a photo from a phone", send(picture.ljust(4 * limit))[0], 413)
    head = b"POST /pictures/Ankara HTTP/1.1\r\nHost: x\r\nSec-Fetch-Site: same-origin\r\nContent-Type: multipart/form-data; boundary=XX\r\nContent-Length: %d\r\n\r\n"
    form = b'--XX\r\nContent-Disposition: form-data; name="picture"; filename="a"\r\n\r\n\x89PNG\r\n\x1a\n\r\n--XX--'
    for name, pieces, answer in (("far beyond the limit", [head % (5 * limit + 1)], b"HTTP/1.1 413 "),
                                 ("in small pieces", [head % len(form), *(form[n:n + 3] for n in range(0, len(form), 3))], b"HTTP/1.1 303 ")):
        with socket.create_connection(("127.0.0.1", port), timeout=5) as visitor:
            visitor.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            for piece in pieces:
                visitor.sendall(piece)
                time.sleep(0.001)
            expect(f"upload {name}", visitor.recv(13), answer)
    for data, kind in ((picture.ljust(limit), "image/jpeg"), (b"\x89PNG\r\n\x1a\n\r\n--X", "image/png"), (b"RIFF\x04\0\0\0WEBPVP8 ", "image/webp")):
        status, headers, _ = send(data)
        expect(f"saved {kind}", (status, headers["Location"]), (303, "/pictures/Ankara"))
        page = request(port, "GET", "/pictures/Ankara")
        address = re.search(r'<img src="(http://[^/"]*)(/v1/pictures/Ankara)"', page[2].decode())
        expect("policy for the picture", address[1] in re.search("img-src ([^;]*)", page[1]["Content-Security-Policy"])[1].split(), True)
        status, headers, got = request(api_port, "GET", address[2])
        expect(f"stored {kind}", (status, headers.get_content_type(), headers["X-Content-Type-Options"], got == data), (200, kind, "nosniff", True))
    city = "İzmir <b>&"
    path = "/pictures/" + urllib.parse.quote(city)
    status, headers, _ = send(picture, path)
    expect("upload for a name with other letters", (status, headers["Location"]), (303, path))
    page = request(port, "GET", path)[2].decode()
    expect("page for it", (f"<h1>Picture of {html.escape(city)}</h1>" in page, f'action="{path}"' in page, f'/v1{path}"' in page), (True, True, True))
    expect("stored for it", request(api_port, "GET", f"/v1{path}")[2] == picture, True)
    for name, status, data in (("text", 415, b"text"), ("too much", 413, picture.ljust(limit + 1))):
        expect(f"API with {name}", request(api_port, "PUT", "/v1/pictures/Ankara", data, "image/jpeg")[0], status)
    expect("API from another website", request(api_port, "PUT", "/v1/pictures/Ankara", picture, "image/jpeg", Origin="https://example.com")[0], 403)
    expect("link to the picture", b'href="/pictures/Ankara"' in request(port, "GET", "/directory/Ankara")[2], True)


def check_log(folder):
    """Each request and each render has one line, without the query, and each failure a cause."""
    port, api_port = free_port(), free_port()

    def send(path):
        visitor = socket.create_connection(("127.0.0.1", port), timeout=10)
        visitor.sendall(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
        return visitor

    def written():
        """The end of the last whole line, from which `lines` can read on."""
        return (folder / "log").read_bytes().rfind(b"\n") + 1

    def lines(wanted, start="/"):
        """At least `wanted` new lines of Veinlet for paths with this start, and the pages whose request to the API was refused."""
        deadline, mine = time.monotonic() + 10, []
        while len(mine) < wanted and time.monotonic() < deadline:
            time.sleep(0.05)
            # The last line may still be half written.
            new = [json.loads(line) for line in (folder / "log").read_bytes()[seen:].split(b"\n")[:-1]]
            mine = [line for line in new if line["kind"] == "event" and line["msg"] != "kept pages"
                    and line["fields"]["path"].startswith(start) and line["fields"]["path"] != "/healthz"]
        return ([(line["msg"], *(line["fields"].get(name) for name in ("path", "status", "cause"))) for line in mine],
                [line["fields"]["path"] for line in new if "refused" in line["fields"].get("cause", "")], mine)

    with open(folder / "log", "w") as log:
        page = start(folder / "page", port, stderr=log, API_URL=f"http://localhost:{api_port}", RENEW_KEY="key")
        try:
            seen = 0
            for method, path in (("GET", "/"), ("HEAD", "/"), ("GET", "/directory?secret=1"), ("GET", "/directory"), ("POST", "/directory"), ("GET", "/nope?secret=1")):
                request(port, method, path)
            mine, causes, _ = lines(7)
            expect("log", sorted(mine, key=str), [
                ("render", "/directory", 503, None), ("request", "/", 200, None), ("request", "/", 200, None),
                ("request", "/directory", 401, None), ("request", "/directory", 503, "no copy to serve"), ("request", "/directory", 503, None),
                ("request", "/nope", 404, None)])
            expect("refused by the API", causes, ["/", "/directory"])
            expect("log without the query", "secret" in (folder / "log").read_text(), False)
            with socket.create_server(("127.0.0.1", api_port), backlog=200):  # Accepts and never answers.
                seen = written()
                request(port, "GET", "/")
                left = send("/cities")
                left.recv(1)
                left.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # A reset, not a polite end.
                left.close()
                mine, _, (slow, _) = lines(2)
                expect("log of a slow page", (mine[0], slow["fields"]["ms"] >= 450), (("request", "/", 200, None), True))
                expect("log of a visitor who left", mine[1][:3] + ((mine[1][3] or "").startswith("cut off: "),), ("request", "/cities", 200, True))
                # 64 pages can wait for a worker.
                seen = written()
                visitors = [send(f"/directory/{n}") for n in range(72)]
                mine, _, _ = lines(8, "/directory/")
                expect("log when busy", sum((line[0], *line[2:]) == ("request", 503, "all workers are busy") for line in mine) >= 8, True)
                for visitor in visitors:
                    visitor.close()
        finally:
            page.kill()


def check_crowd(port):
    """A page that is already there is not refused to anybody."""
    deadline = time.monotonic() + 8  # A render that failed while there was no API is not repeated at once.
    while request(port, "GET", "/directory")[0] != 200 and time.monotonic() < deadline:
        time.sleep(0.1)
    request(port, "GET", "/directory")
    visitors = [socket.create_connection(("127.0.0.1", port), timeout=10) for _ in range(150)]  # macOS allows 256 open files.
    try:
        for _ in range(10):
            for visitor in visitors:
                visitor.sendall(b"GET /directory HTTP/1.1\r\nHost: localhost\r\n\r\n")
            for visitor in visitors:
                answer = http.client.HTTPResponse(visitor)
                answer.begin()
                answer.read()
                expect("status in a crowd", answer.status, 200)
    finally:
        for visitor in visitors:
            visitor.close()


def check_filter(port):
    """The query chooses what the page shows, and whatever is in it stays text."""
    for query, title, shown in (
            ("", "Search", ["Ankara", "Izmir"]), ("?city=Ankara", "Addresses in Ankara", ["Ankara"]), ("?a=1&city=+iZMIR%20&city=x", "Addresses in iZMIR", ["Izmir"]),
            ("?city=%3Cb%3E%22%26", "Addresses in &lt;b&gt;&quot;&amp;", []), ("?city=%FF", "Addresses in %FF", []), ("?city=" + "x" * 1000, "Addresses in " + "x" * 1000, [])):
        status, headers, page = request(port, "GET", f"/search{query}")
        text = page.decode()
        expect(f"search{query[:30]}", (status, re.search("<h1>(.*?)</h1>", text)[1], [city for city in ("Ankara", "Izmir") if f"1 Main St, {city}<" in text], "Nobody has" in text),
               (200, title, shown, not shown))
        expect("markup in the field", 'value="&lt;b&gt;&quot;' in text, "%3Cb" in query)
        expect("nobody keeps it", (headers["Cache-Control"], headers["ETag"]), ("no-store", None))
        expect_style(headers, page)


def check_directory(port, api, api_port, page):
    """Regenerates after the API changed, then serves the last copy at once while the API hangs."""
    def wait_for(text, path="/directory"):
        deadline = time.monotonic() + 8
        while text not in request(port, "GET", path)[2]:
            if time.monotonic() > deadline:
                raise SystemExit(f"{path} does not show {text}")
            time.sleep(0.1)

    wait_for(b"1 Main St, Ankara")
    _, headers, body = request(port, "GET", "/directory")
    expect_style(headers, body)
    expect_links(headers, body, "/directory")
    etag = headers["ETag"]
    known = {"If-None-Match": etag}
    status, headers, body = request(port, "GET", "/directory", **known)
    expect("same copy", (status, headers["ETag"], headers["Cache-Control"], body), (304, etag, "no-cache", b""))
    for method, tags in (("HEAD", etag), ("GET", "*"), ("GET", f'"other", W/{etag}')):
        expect(f"{method} {tags}", request(port, method, "/directory", **{"If-None-Match": tags})[0], 304)
    expect("add", request(api_port, "POST", "/v1/addresses", {**MAIN_ST, "city": "Izmir"})[0], 201)
    wait_for(b"1 Main St, Izmir")
    expect("new copy", request(port, "GET", "/directory", **known)[0], 200)
    for city in ("Izmir", "%49zmir"):
        status, _, body = request(port, "GET", f"/directory/{city}")
        expect(f"directory of {city}", (status, b"<title>Izmir</title>" in body, b"1 Main St, Izmir" in body, b"Ankara" in body),
               (200, True, True, False))
    check_filter(port)
    check_languages(port)
    strange = "/directory/" + urllib.parse.quote("İzmir <b>&")
    expect_problem(port, strange, 404, "No addresses in İzmir &lt;b&gt;&amp;")
    expect_problem(port, "/nope", 404, "Page not found")
    status, headers, body = request(port, "HEAD", "/nope")
    expect("only the head", (status, headers.get_content_type(), body), (404, "text/html", b""))
    status, headers, _ = request(port, "DELETE", "/directory")
    expect("another method", (status, headers["Allow"] is not None), (405, True))
    expect("add", request(api_port, "POST", "/v1/addresses", {**MAIN_ST, "city": "İzmir <b>&"})[0], 201)
    wait_for("<title>İzmir &lt;b&gt;&amp;</title>".encode(), strange)
    expect("markup in a city", b"<b>" in request(port, "GET", strange)[2], False)
    check_upload(port, api_port)
    for city in ("A/B", "Washington D.C.", "Ankara "):  # No address leads to a page of these.
        expect("add", request(api_port, "POST", "/v1/addresses", {**MAIN_ST, "city": city})[0], 201)
    sitemap = check_search(port, f"http://localhost:{port}")
    stop(api)
    time.sleep(1.1)
    with socket.create_server(("127.0.0.1", api_port)) as hanging, ThreadPoolExecutor() as pool:
        for _ in range(4):  # Everyone who can wait for a first render does.
            pool.submit(request, port, "GET", "/directory/new")
        time.sleep(0.2)
        for _ in range(2):
            began = time.monotonic()
            status, _, body = request(port, "GET", "/directory")
            expect("directory without the API", (status, b"1 Main St, Ankara" in body), (200, True))
            expect("sitemap without the API", request(port, "GET", "/sitemap.xml")[2], sitemap)
            expect("no wait for the API", time.monotonic() - began < 1, True)
        hanging.settimeout(5)
        renders = [hanging.accept()[0] for _ in range(2)]  # The first render and one in the background.
        stop(page)
        for render in renders:
            render.close()


def check_api(port, origin):
    """What every backend of version 1 keeps, older ones too. Check additions to the contract separately."""
    def api(method, body=None):
        status, headers, data = request(port, method, "/v1/addresses", body, Origin=origin)
        expect("CORS", headers["Access-Control-Allow-Origin"], origin)
        return status, json.loads(data)

    _, headers, _ = request(port, "OPTIONS", "/v1/addresses", Origin=origin, **{
        "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    expect("preflight origin", headers["Access-Control-Allow-Origin"], origin)
    expect("preflight method", "POST" in headers["Access-Control-Allow-Methods"], True)
    expect("preflight header", headers["Access-Control-Allow-Headers"].lower(), "content-type")
    status, headers, _ = request(port, "POST", "/v1/addresses", MAIN_ST, Origin="http://other.test")
    expect("other website", (status, headers["Access-Control-Allow-Origin"]), (403, None))
    expect("not JSON", request(port, "POST", "/v1/addresses", MAIN_ST, "text/plain")[0], 415)
    expect("empty list", api("GET"), (200, []))
    expect("add", api("POST", MAIN_ST), (201, ADDED))
    expect("duplicate", api("POST", MAIN_ST), (409, "Duplicate"))
    expect("missing street", api("POST", {**MAIN_ST, "street": " "}), (422, {"Missing": {"field": "street"}}))
    # 41 characters, but 82 bytes.
    expect("long city", api("POST", {**MAIN_ST, "city": "ş" * 41}), (422, {"TooLong": {"field": "city", "max": 80}}))
    expect("list", api("GET"), (200, [ADDED]))


def check_busy_stop(folder):
    """A stop with a silent API and a crowd ends within the 10 s that Docker gives, and nobody gets half a page."""
    with socket.create_server(("127.0.0.1", 0), backlog=100) as api, ThreadPoolExecutor(72) as pool, open(f"{folder}/stop.log", "w+") as log:
        port = free_port()
        page = start(f"{folder}/page", port, stderr=log, API_URL=f"http://localhost:{api.getsockname()[1]}")
        try:
            # Eight loads at a time. The others wait together for the next one.
            visits = [pool.submit(request, port, "GET", "/cities") for _ in range(8)]
            time.sleep(0.2)
            visits += [pool.submit(request, port, "GET", "/cities") for _ in range(64)]
            time.sleep(1)
            stop(page)
            for visit in visits:
                status, _, data = visit.result()
                expect("page during a stop", (status, b'<p role="alert">' in data, data.endswith(b"</html>")), (200, True, True))
        finally:
            page.kill()
        log.seek(0)
        loads = log.read().count('"kind":"span_end"')
        expect("at most nine loads for 72 visitors", 2 <= loads <= 9, True)


def check_trace(folder):
    """A page without its list leads to the failed statement in the API's log, which has none of the values."""
    port, api_port, database = free_port(), free_port(), f"{folder}/broken.db"
    with open(f"{folder}/api.log", "w+") as api_log, open(f"{folder}/page.log", "w+") as page_log:
        api = start(f"{folder}/api", api_port, stderr=api_log, DATABASE_PATH=database)
        page = start(f"{folder}/page", port, stderr=page_log, API_URL=f"http://localhost:{api_port}")
        visitor = {"traceparent": f"00-{'ab' * 16}-{'cd' * 8}-01"}
        forged = {"traceparent": '00-1"}\t{"msg":"forged"'}
        try:
            with contextlib.closing(sqlite3.connect(database)) as other:
                other.execute("DROP TABLE addresses")
            expect("page without a table", b'role="alert"' in request(port, "GET", "/cities", **visitor)[2], True)
            expect("save without a table", save_form(port)[0], 503)
            expect("forged ID", request(api_port, "GET", "/v1/addresses", **forged)[0], 500)
            stop(page)
            stop(api)
        finally:
            page.kill()
            api.kill()
        logs = []
        for log in (page_log, api_log):
            log.seek(0)
            logs.append([json.loads(line) for line in log])
    asked = [line for line in logs[0] if line["msg"] == "backend" and line["kind"] == "span_end"]
    expect("pages that asked", [line["fields"]["path"] for line in asked], ["/cities", "/"])
    failed = [line for line in logs[1] if line["msg"] == "database"]
    expect("causes", [(line["fields"]["error"], line["fields"]["sql"]) for line in failed], [
        ("Error.Usage", "SELECT id, street, city FROM addresses ORDER BY id"),
        ("Error.Usage", "INSERT INTO addresses (street, city) VALUES (?, ?) RETURNING id"),
        ("Error.Usage", "SELECT id, street, city FROM addresses ORDER BY id")])
    expect("the same IDs in both logs", [line["trace_id"] for line in failed[:2]], [line["trace_id"] for line in asked])
    expect("an ID of a visitor", "ab" * 16 in str(logs), False)
    expect("new ID instead of a forged one", re.fullmatch("[0-9a-f]{32}", failed[2]["trace_id"]) is not None, True)
    expect("no forged line", "forged" in str(logs[1]), False)


def check_booking(folder):
    """The same type, rules and words for a form that the browser sends and for the API."""
    port = free_port()
    server = start(f"{folder}/booking", port, VEINLET_TARGET=f"{folder}/target")
    good = {"title": "Ali", "email": "a@b.co", "day": "2027-02-03", "tables": 3, "room": "Cellar"}
    def send(form, **headers):
        status, _, page = request(port, "POST", "/", urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded", **{"Sec-Fetch-Site": "same-origin", **headers})
        return status, page.decode()
    def problems(booking):
        status, _, body = request(port, "POST", "/api/bookings", booking)
        return status, [(e["pointer"], e["detail"]) for e in json.loads(body)["errors"]]
    try:
        expect("booked", send(good)[0], 303)
        expect("another website", send(good, **{"Sec-Fetch-Site": "cross-site"})[0], 403)
        status, page = send({"title": "<b>", "email": "x", "day": "", "tables": "13", "room": "Cellar"})
        expect("refused form", status, 422)
        for text in ("Email must be an email address", "Day must not be empty.", "Tables must be 12 or less.", 'value="&lt;b&gt;"', 'value="13"'):
            expect(text, text in page, True)
        status, page = send({"title": "Ali", "forms.add": "guests"})
        expect("new row", (status, "Name of guest 1" in page, "must not" in page), (200, True, False))
        expect("taken, sent by the browser", "Title is already taken." in send({**good, "title": "Party"})[1], True)
        expect("taken, sent to the API", problems({**good, "title": "Party", "guests": []}), (422, [("#/title", "is already taken")]))
        expect("refused by the API", problems({**good, "guests": [{"name": " ", "vegan": False}]}), (422, [("#/guests/0/name", "must not be empty")]))
    finally:
        stop(server)


def main(compiler):
    def run(*args):
        subprocess.run([compiler, *args], cwd=ROOT, check=True, stdout=sys.stderr, timeout=300)

    run("test")
    run("run", "static_site.main")
    expect("static list", "<li>1 Main St, Ankara</li>" in (ROOT / "target/site/index.html").read_text(), True)
    with tempfile.TemporaryDirectory() as tmp:
        wasm = Path(tmp, "target/page.wasm")
        wasm.parent.mkdir()
        list(ThreadPoolExecutor().map(lambda args: run("build", *args), [
            ("address_page.bw_call", "-o", str(wasm), *WASM),
            ("address_server.main", "--dev", "-o", f"{tmp}/page"),
            ("address_api.main", "--dev", "-o", f"{tmp}/api"),
            ("booking.main", "--dev", "-o", f"{tmp}/booking"),
            ("booking.bw_call", "-o", f"{tmp}/target/booking.wasm", *WASM),
        ]))
        check_size(wasm.stat().st_size)
        check_booking(tmp)
        check_https(Path(tmp))
        check_log(Path(tmp))
        check_busy_stop(tmp)
        check_trace(tmp)
        page_port, api_port = free_port(), free_port()
        origin, api_url = f"http://localhost:{page_port}", f"http://localhost:{api_port}"
        # Neither service needs the other to start, answer or stop.
        page = start(f"{tmp}/page", page_port, API_URL=f"{api_url}/", PUBLIC_URL=f"{origin}/", DIRECTORY_FRESH_SECONDS="1")
        try:
            check_page(page_port, api_url, wasm.read_bytes())
            check_update(page_port, Path(tmp))
            check_store(Path(tmp))
            check_picture(page_port)
            check_font(page_port)
            check_moved(page_port)
            check_slow_api(page_port, api_port)
            check_slow_save(page_port, api_port)
            check_home(page_port, api_port)
            check_stream(page_port, api_port)
            api = start(f"{tmp}/api", api_port, WEB_ORIGIN=f"{origin}/")
            try:
                check_api(api_port, origin)
                check_renewal(tmp, api_port)
                check_password(tmp, api_port)
                check_sign_in(tmp, page_port)
                check_form(page_port)
                check_crowd(page_port)
                check_directory(page_port, api, api_port, page)
            finally:
                api.kill()
        finally:
            page.kill()
        print(json.dumps({"passed": True, "wasm_bytes": wasm.stat().st_size}))


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood")
