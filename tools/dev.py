"""Run the page and the API of the example with the development loop that a new project gets."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/veinlet/template"))
sys.dont_write_bytecode = True  # New projects are copies of that folder.
import watch  # noqa: E402

PROJECT = watch.Project(ROOT, "examples/addresses/contract", {
    "page": watch.Service(8082, ["veinlet", "examples/addresses/page", "examples/addresses/server"], {
        "page": ["address_server.main", "--dev"], "page.wasm": ["address_page.bw_call", *watch.WASM]}),
    "api": watch.Service(8081, ["examples/addresses/api"], {"api": ["address_api.main", "--dev"]})})

if __name__ == "__main__":
    watch.main(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "blood", PROJECT)
