"""Install the pinned Blood compiler after checking its digest."""
import hashlib
import io
import json
import platform
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PIN = json.loads((ROOT / "tools/toolchain.json").read_text())
HOSTS = {("Linux", "x86_64"): "linux-x86_64", ("Linux", "aarch64"): "linux-arm64",
         ("Darwin", "arm64"): "macos-arm64"}


def host():
    key = (platform.system(), platform.machine())
    if key not in HOSTS:
        raise SystemExit(f"No pinned Blood build for {key[0]} {key[1]}")
    return HOSTS[key]


def verify_digest(path, expected):
    with open(path, "rb") as file:
        digest = hashlib.sha256()
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise SystemExit(f"Checksum mismatch. Nothing was installed. Got {Path(path).stat().st_size} bytes with {digest.hexdigest()}")


def download(url, file):
    """Python reports no error when a connection ends before the whole file is there."""
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as src, open(file, "wb") as out:
                shutil.copyfileobj(src, out)
                wanted = src.headers["Content-Length"]
        except OSError as error:
            raise SystemExit(f"Download failed: {error}\nCheck network access to {url}")
        size = file.stat().st_size
        if wanted is None or size == int(wanted):
            return
        print(f"Got {size} of {wanted} bytes of {url}", file=sys.stderr)
    raise SystemExit("Download failed: the connection ended too early three times")


def install(dest):
    name = host()
    dest = Path(dest).resolve()
    if dest.exists():
        raise SystemExit("Destination already exists. Choose a new directory.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        archive = Path(tmp, "blood.tar.gz")
        url = f"{PIN['source']}blood-{PIN['version']}-{name}.tar.gz"
        download(url, archive)
        verify_digest(archive, PIN["sha256"][name])
        stage = Path(tmp, "stage")
        stage.mkdir()
        with tarfile.open(archive) as tar:
            for item in tar:
                parts = Path(item.name).parts
                if item.name.startswith("/") or ".." in parts or not (item.isfile() or item.isdir()):
                    raise SystemExit("Unexpected archive entry. Nothing was installed.")
            tar.extractall(stage)
        stage.rename(dest)
    print(dest / "blood")


def rejects(message, action, *args):
    try:
        action(*args)
    except SystemExit as error:
        assert message in str(error), error
    else:
        raise AssertionError(f"Expected failure: {message}")


class Answer(io.BytesIO):
    def __init__(self, body, length):
        super().__init__(body)
        self.headers = {"Content-Length": length}


def self_test():
    assert f'toolchain: "{PIN["version"]}"' in (ROOT / "workspace.blood").read_text()
    assert PIN["source"].endswith(f"/v{PIN['version']}/")
    assert re.fullmatch("[0-9a-f]{40}", PIN["tag_commit"])
    assert set(PIN["sha256"]) == set(HOSTS.values())
    assert all(re.fullmatch("[0-9a-f]{64}", v) for v in PIN["sha256"].values())
    with tempfile.TemporaryDirectory() as tmp:
        sample, target = Path(tmp, "sample"), Path(tmp, "install")
        sample.write_bytes(b"blood")
        verify_digest(sample, hashlib.sha256(b"blood").hexdigest())
        rejects("Checksum mismatch", verify_digest, sample, "0" * 64)
        with patch("urllib.request.urlopen", side_effect=OSError("offline")), \
                patch(f"{__name__}.host", return_value="linux-x86_64"):
            rejects("Download failed", install, target)
        assert not target.exists()
        for short in (1, 3):
            sent = [(b"blo", "5")] * short + [(b"blood", "5")]
            with patch("urllib.request.urlopen", side_effect=[Answer(*answer) for answer in sent]):
                if short == 1:
                    download("http://test", sample)
                    assert sample.read_bytes() == b"blood"
                else:
                    rejects("ended too early", download, "http://test", sample)
    print("Toolchain pin checks passed")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "install":
        install(args[1])
    elif args == ["--self-test"]:
        self_test()
    else:
        raise SystemExit("Use install DIR or --self-test")
