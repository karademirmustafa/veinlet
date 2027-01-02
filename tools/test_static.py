"""Compare the headers of a running static site with the `_headers` file of its build.

SITE_ORIGIN=https://example.com blood run static_site.main && python3 tools/test_static.py http://localhost:8080"""
import re
import sys
import urllib.error
import urllib.request

from verify import ROOT, expect


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def get(url, redirects=True, **headers):
    opener = urllib.request.build_opener(*([] if redirects else [Stay]))
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=10) as answer:
            return answer.status, answer.headers, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()


def main(origin):
    wanted, path = {}, None
    for line in (ROOT / "target/site/_headers").read_text().splitlines():
        if line.startswith("/"):
            path = line
        elif line:
            wanted.setdefault(path, {}).update([line.strip().split(": ", 1)])
    expect("a policy for all pages", "default-src 'none'" in wanted["/*"]["Content-Security-Policy"], True)
    status, headers, page = get(f"{origin}/")
    expect("page", (status, headers.get_content_type(), page), (200, "text/html", (ROOT / "target/site/index.html").read_bytes()))
    expect("headers of the page", {name: headers[name] for name in wanted["/*"]}, wanted["/*"])
    expect("the browser asks for the page each time", bool(re.search("no-cache|max-age=0", headers["Cache-Control"])), True)
    # A weak ETag means the same for a page.
    again = get(f"{origin}/", **{"If-None-Match": headers["ETag"]})
    expect("the same page is not sent again", (again[0], again[2]), (304, b""))
    style, = re.findall(r'href="(/assets/[^"]+\.css)"', page.decode())
    status, headers, _ = get(origin + style)
    both = {**wanted["/*"], **wanted["/assets/*"]}
    expect("headers of a file with a hash", (status, {name: headers[name] for name in both}), (200, both))
    _, headers, _ = get(origin + style, **{"Accept-Encoding": "gzip"})
    # Cloudflare's local server leaves `Vary` out.
    if headers["Server"] == "nginx":
        expect("a cache keeps compressed files apart", (headers["Content-Encoding"], headers["Vary"]), ("gzip", "Accept-Encoding"))
    status, headers, body = get(f"{origin}/assets/missing.css")
    expect("a missing file is not kept", (status, b"Not found" in body, "immutable" in (headers["Cache-Control"] or "")), (404, True, False))
    expect("headers of a missing file", {name: headers[name] for name in wanted["/*"]}, wanted["/*"])
    # A redirect here would give readers and search engines an address that is not the one of the page.
    feed = get(f"{origin}/feed.xml")[2].decode()
    for link in re.findall(r"<item>.*?<link>https://example\.com(.*?)</link>", feed) or [None]:
        status, _, page = get(f"{origin}{link}", redirects=False)
        expect(f"post {link}", (status, f'rel="canonical" href="https://example.com{link}"' in page.decode()), (200, True))
    print(f"{origin} sends the headers of the build")


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"))
