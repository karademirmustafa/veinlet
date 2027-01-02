"""Add a kept page with its route, its link and a test: python3 add_page.py opening-hours"""
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent / "site"
PAGE = '''/// `/NAME`: everyone gets the same copy, which is renewed in the background.
namespace site

priv fn IDENT_page() -> http.Response {
    web.http.page(web.Head { title: "TITLE" }, .Static) { v =>
        layout(mut v, "/NAME") { v => v.h1 { v => v.text("TITLE") } }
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
    title = name.replace("-", " ").capitalize()
    page = SITE / f"{ident}_page.blood"
    try:
        texts = {file: (SITE / file).read_text(encoding="utf-8") for file in ("main.blood", "layout.blood")}
    except FileNotFoundError as error:
        raise SystemExit(f"{error.filename} is missing. Every page needs it.")
    if page.exists() or f'"/{name}"' in texts["main.blood"]:
        raise SystemExit(f"/{name} exists already.")
    routes = [int(n) for n in re.findall(r"^priv const \w+: u32 = (\d+)$", texts["main.blood"], re.M)]
    constant = f"{ident.upper()}_PAGE"
    missing = []
    # Each line follows a complete line, so it cannot end up inside something that was edited.
    for file, place, after, line in (
            ("main.blood", "after the other routes' numbers", r"(?:^priv const \w+: u32 = \d+\n)+", f"priv const {constant}: u32 = {max(routes, default=-1) + 1}"),
            ("main.blood", "in `routes`", r"^    fn routes\(.*\{\n", f'        b.add_with_plan(.Get, "/{name}", {constant}, .Worker {{}})?'),
            ("main.blood", "in `match path` of `render`", r"^        match path \{\n", f'            "/{name}" => {ident}_page(),'),
            ("layout.blood", "in `navigation`", r'(?:^        \("/[^"]*", "[^"]*"\),\n)+', f'        ("/{name}", "{title}"),')):
        text = texts[file]
        if file == "layout.blood" and f'"/{name}"' in text:
            continue  # Somebody added the link before, perhaps with another name.
        places = list(re.finditer(after, text, re.M))
        if len(places) == 1:
            texts[file] = text[:places[0].end()] + line + "\n" + text[places[0].end():]
        else:
            missing.append(f"site/{file}, {place}:\n{line}")
    page.write_text(PAGE.replace("NAME", name).replace("IDENT", ident).replace("TITLE", title), encoding="utf-8")
    for file, text in texts.items():
        (SITE / file).write_text(text, encoding="utf-8")
    if missing:
        raise SystemExit("\n".join([f"site/{page.name} is ready, but other files have changed too much. Add to", *missing]))
    print(f"/{name} is in site/{page.name}. Run sh check.sh.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
