"""Check that links in the documentation lead to files and headings of this repository, and that its shell commands name
scripts, options, images and variables that exist. It compares names only: other sites are not opened and no command is run."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
# [text](target) and, on a line of its own, [name]: target
LINK = re.compile(r"(?:\]\(|^ {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*)<?([^)\s>]+)", re.M)
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1[`~]*[ \t]*$", re.M | re.S)
# The skill is installed elsewhere, so it links to this repository by address.
OWN = re.compile(r"https://github\.com/karademirmustafa/veinlet/(?:blob|tree)/main/?")


def prose(text):
    """Without code, where brackets are not links."""
    return re.sub(r"`[^`\n]*`", "", FENCE.sub("", text))


def anchors(text):
    """The names GitHub gives to headings."""
    seen, names = {}, set()
    for heading in re.findall(r"^#{1,6} +(.+?)\s*#*$", FENCE.sub("", text), re.M):
        heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        name = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        count = seen[name] = seen.get(name, -1) + 1
        names.add(f"{name}-{count}" if count else name)
    return names


def broken(root, files):
    for file in files:
        for link in LINK.findall(prose((root / file).read_text(encoding="utf-8"))):
            own = OWN.match(link)
            if not own and re.match(r"[a-z][a-z0-9+.-]*:", link, re.I):
                continue
            path, _, anchor = (link[own.end():] if own else link).partition("#")
            base = root if own or path.startswith("/") else (root / file).parent
            target = (base / unquote(path).lstrip("/")).resolve() if path else root if own else root / file
            page = target / "README.md" if target.is_dir() else target
            if not target.exists() or target != root and root not in target.parents:
                yield f"{file}: {link} does not exist"
            elif anchor and page.suffix == ".md" and (not page.exists() or unquote(anchor) not in anchors(page.read_text(encoding="utf-8"))):
                yield f"{file}: {link} has no such heading"


def stale(root, files):
    """What the shell blocks name that is gone. verify.yml runs most of the commands themselves."""
    docker = (root / "Dockerfile").read_text()
    sources = "".join(f.read_text() for f in (root / "examples").rglob("*.blood"))
    for file in files:
        images = []
        for block in re.findall(r"^ *```(?:sh|bash|shell) *\n(.*?)^ *```", (root / file).read_text(encoding="utf-8"), re.M | re.S):
            for line in re.sub(r" +#.*", "", block.replace("\\\n", " ")).splitlines():
                for script, options in re.findall(r"python3 ([^\s;&|]+\.py)([^;&|]*)", line):
                    # A new project has the files of the template.
                    found = [p / script for p in (root, root / "skills/veinlet/template") if (p / script).exists()]
                    code = found[0].read_text() if found else ""
                    if not code:
                        yield f"{file}: {script} does not exist"
                    yield from (f"{file}: {script} has no {o}" for o in re.findall(r"--[\w-]+", options) if code and f'"{o}"' not in code)
                if "docker build" in line:
                    yield from (f"{file}: Dockerfile has no {t}" for t in re.findall(r"--target[ =](\S+)", line) if not re.search(rf" AS {re.escape(t)}$", docker, re.M))
                    images += re.findall(r" -t (\S+)", line)
                if "docker run" in line:
                    if not set(images) & set(line.split()):
                        yield f"{file}: no command builds the image of {line}"
                    yield from (f"{file}: no example reads {v}" for v in re.findall(r" (?:-e|--env)[ =](\w+)", line) if f'"{v}"' not in sources)


def self_test():
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary).resolve() / "repository"
        (root / "docs").mkdir(parents=True)
        (root.parent / "outside.md").write_text("")
        (root / "docs/b.md").write_text("# One `two`, three!\n## Same\n## Same\n```sh\n# not a heading\n```\n")
        good = "[a](docs/b.md#one-two-three) [b](docs/b.md#same-1) [c](#top) [![d](docs)](docs) [e](https://example.com/x) `[f](gone)`\n[^1]: See this\n"
        own = "https://github.com/karademirmustafa/veinlet/blob/main/"
        (root / "a.md").write_text(f"# Top\n{good}```\n[g](gone)\n```\n- x\n  ```\n  [i](gone)\n  ```\n[h]({own}docs/b.md#same)\n[j]: docs/b.md\n")
        assert list(broken(root, ["a.md", "docs/b.md"])) == []
        wrong = ["gone.md", "docs/b.md#not-a-heading", "#nowhere", "../outside.md", own + "gone.md", own + "docs/b.md#gone"]
        (root / "a.md").write_text("# Top\n" + "\n".join(f"[![x](docs)]({link})" for link in wrong) + "\n[y]: gone-too.md\n")
        found = list(broken(root, ["a.md"]))
        assert [line.split()[1] for line in found] == [*wrong, "gone-too.md"], found
        for path, text in (("Dockerfile", "FROM x AS api\n"), ("examples/a.blood", 'env("PORT")'), ("tools/a.py", '"--fast"'), ("skills/veinlet/template/d.py", "x")):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text)
        commands = "```sh\npython3 tools/%s.py --%s x && cat --other   # --comment\ndocker build --target %s -t y .\ndocker run \\\n  -e %s=1 y\n```\n"
        (root / "a.md").write_text(commands % ("a", "fast", "api", "PORT") + "```sh\npython3 d.py\n```\n")
        assert list(stale(root, ["a.md"])) == []
        (root / "a.md").write_text(commands % ("a", "slow", "ap", "POR") + commands % ("b", "fast", "api", "PORT"))
        assert [line.split()[-1] for line in stale(root, ["a.md"])] == ["--slow", "ap", "POR", "exist"]
        (root / "a.md").write_text("  ```bash\n  docker run --env=NO z\n  ls; python3 tools/c.py\n  ```\n")
        assert [line.split()[-1] for line in stale(root, ["a.md"])] == ["z", "NO", "exist"]


if __name__ == "__main__":
    self_test()
    listed = subprocess.run(["git", "ls-files", "-z", "*.md"], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    # Git still lists a file whose deletion is not staged.
    files = [file for file in listed.split("\0")[:-1] if (ROOT / file).exists()]
    problems = [*broken(ROOT, files), *stale(ROOT, files)]
    if problems:
        sys.exit("\n".join(problems))
    print("Documentation links and commands passed")
