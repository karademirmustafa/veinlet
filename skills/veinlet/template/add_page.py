"""Add a kept page with its route and a test: python3 add_page.py opening-hours"""
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent / "site"
PAGE = '''/// `/NAME`: everyone gets the same copy, which is renewed in the background.
namespace site

priv fn IDENT_page() -> http.Response {
    web.http.page(web.Head { title: "TITLE" }, .Static) { v =>
        v.main { v =>
            v.h1 { v => v.text("TITLE") }
            v.p { v => v.link("/") { v => v.text("Home") } }
        }
    }
}

test "/NAME shows its heading" {
    let page = IDENT_page()
    assert page.status == 200
    assert std.text.from_utf8_lossy(page.body.as_bytes()).contains("<h1>TITLE</h1>")
}
'''


def main(name):
    if not re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", name):
        raise SystemExit("A name has small letters, digits and single hyphens, and starts with a letter.")
    ident = name.replace("-", "_")
    # With only the name, a page called `tests` would count as a file of tests, which a build leaves out.
    main_file, page = SITE / "main.blood", SITE / f"{ident}_page.blood"
    text = main_file.read_text(encoding="utf-8")
    if page.exists() or f'"/{name}"' in text:
        raise SystemExit(f"/{name} exists already.")
    routes = [int(n) for n in re.findall(r"^priv const \w+: u32 = (\d+)$", text, re.M)]
    constant = f"{ident.upper()}_PAGE"
    missing = []
    # Each line follows a complete line, so it cannot end up inside something that was edited.
    for place, after, line in (
            ("after the other routes' numbers", r"(?:^priv const \w+: u32 = \d+\n)+", f"priv const {constant}: u32 = {max(routes, default=-1) + 1}"),
            ("in `routes`", r"^    fn routes\(.*\{\n", f'        b.add_with_plan(.Get, "/{name}", {constant}, .Worker {{}})?'),
            ("in `match path` of `render`", r"^        match path \{\n", f'            "/{name}" => {ident}_page(),')):
        places = list(re.finditer(after, text, re.M))
        missing.append(f"{place}:\n{line}")
        if len(places) == 1:
            text = text[:places[0].end()] + line + "\n" + text[places[0].end():]
            missing.pop()
    content = PAGE.replace("NAME", name).replace("IDENT", ident).replace("TITLE", name.replace("-", " ").capitalize())
    page.write_text(content, encoding="utf-8")
    main_file.write_text(text, encoding="utf-8")
    if missing:
        raise SystemExit("\n".join([f"site/{page.name} is ready, but site/main.blood has changed too much. Add to it", *missing]))
    print(f"/{name} is in site/{page.name}. Run sh check.sh.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
