"""Build the skill's template as a project of its own, the way an agent would, and send real requests."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from verify import ROOT, WASM, expect, free_port, island, request, start, stop

SKILL = ROOT / "skills/veinlet"


def run(*command, cwd):
    subprocess.run(command, cwd=cwd, check=True, timeout=300, env={**os.environ, "BLOOD_PKG_ALLOW_LOCAL": "1"})


def publish(folder):
    """A Git repository with the package as it is now, so that unmerged changes are tested too."""
    shutil.copytree(ROOT / "veinlet", folder / "veinlet")
    run("git", "init", "-q", "-b", "main", cwd=folder)
    run("git", "add", "-A", cwd=folder)
    run("git", "-c", "user.name=test", "-c", "user.email=test@localhost", "commit", "-qm", "test", cwd=folder)


def main(compiler):
    version = json.loads((ROOT / "tools/toolchain.json").read_text())["version"]
    expect("pinned compiler", re.findall(r'toolchain: "(.+?)"', (SKILL / "template/workspace.blood").read_text()), [version])
    revisions = [set(re.findall(r'blood-web\.git", rev: "(\w+)"', path.read_text()))
                 for path in (SKILL / "template/site/package.blood", ROOT / "examples/addresses/page/package.blood")]
    expect("blood-web revision", *revisions)
    with tempfile.TemporaryDirectory() as temporary:
        source, project = Path(temporary, "source"), Path(temporary, "project")
        publish(source)
        shutil.copytree(SKILL / "template", project)
        manifest = project / "site/package.blood"
        text = manifest.read_text()
        expect("veinlet sources", text.count("https://github.com/karademirmustafa/veinlet.git"), 1)
        manifest.write_text(text.replace("https://github.com/karademirmustafa/veinlet.git", source.as_uri()))
        for command in (["pkg", "lock"], ["check"], ["lint"], ["test"], ["build", "site.main", "-o", "server"],
                        ["build", "site.bw_call", "-o", "target/page.wasm", *WASM]):
            run(compiler, *command, cwd=project)
        port = free_port()
        server = start(project / "server", port)
        try:
            page = request(port, "GET", "/")[2]
            expect("island", request(port, "GET", island(page))[0], 200)
            kept = request(port, "GET", "/kept")
            expect("kept page", kept[0], 200)
            time.sleep(1.1)  # The page shows the second in which it was rendered.
            expect("same copy", request(port, "GET", "/kept")[2], kept[2])
            stop(server)
        finally:
            server.kill()
    print("The skill's template works as a project of its own")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
