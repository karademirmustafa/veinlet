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


def added(text, name, ident):
    """`site/main.blood` with the route of the new page."""
    numbers = [int(n) for n in re.findall(r"^priv const \w+: u32 = (\d+)$", text, re.M)]
    for pattern, line in (
            (r"(?:^priv const \w+: u32 = \d+\n)+", f"priv const {ident.upper()}: u32 = {max(numbers, default=-1) + 1}\n"),
            (r"(?:^        b\.add.*\n)+", f'        b.add_with_plan(.Get, "/{name}", {ident.upper()}, .Worker {{}})?\n'),
            (r"^        match path \{\n(?:            \".*\n)*", f'            "/{name}" => {ident}_page(),\n')):
        places = list(re.finditer(pattern, text, re.M))
        if len(places) != 1:
            raise SystemExit(f"site/main.blood no longer looks like the template, so nothing was changed. Add this line by hand:\n{line}")
        text = text[:places[0].end()] + line + text[places[0].end():]
    return text


def main(name):
    if not re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", name):
        raise SystemExit("A name has small letters, digits and single hyphens, and starts with a letter.")
    ident = name.replace("-", "_")
    main_file, page = SITE / "main.blood", SITE / f"{ident}.blood"
    text = main_file.read_text(encoding="utf-8")
    if page.exists() or f'"/{name}"' in text or f"const {ident.upper()}:" in text:
        raise SystemExit(f"{name} exists already.")
    text = added(text, name, ident)
    content = PAGE.replace("NAME", name).replace("IDENT", ident).replace("TITLE", name.replace("-", " ").capitalize())
    page.write_text(content, encoding="utf-8")
    main_file.write_text(text, encoding="utf-8")
    print(f"/{name} is in site/{page.name}. Run sh check.sh.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
