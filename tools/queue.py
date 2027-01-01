"""Keep 27 open engineering issues, filled from tools/backlog.json."""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = "repos/karademirmustafa/veinlet/issues"
TARGET = 27
LOW = 8
PAUSE = 3  # GitHub limits rapid content creation.
ROWS = json.loads(Path(__file__).with_name("backlog.json").read_text(encoding="utf-8"))


def plan(items):
    """Return the number of open issues, the tasks to add and the number of unused tasks."""
    issues = [item for item in items if "pull_request" not in item]
    count = sum(item["state"] == "open" for item in issues)
    used = {key for item in issues
            for key in re.findall(r"^\[(VL-\d+)\]|<!-- queue:(VL-\d+) -->", f"{item['title']}\n{item.get('body') or ''}", re.M)
            for key in key if key}
    free = [row for row in ROWS if row[0] not in used]
    return count, free[:max(0, TARGET - count)], len(free)


def body(key, outcome):
    return (f"<!-- queue:{key} -->\n## Outcome\n\n{outcome}\n\n"
            "## Acceptance\n\n- [ ] The outcome is shown by a test, a measurement or a recorded decision.\n"
            "- [ ] Existing functionality in Blood and blood-web was checked first.\n"
            "- [ ] The documentation matches the result.\n\n"
            "Keep the change to this outcome. Start with [AGENTS.md](https://github.com/karademirmustafa/veinlet/blob/main/AGENTS.md) "
            "and [CONTRIBUTING.md](https://github.com/karademirmustafa/veinlet/blob/main/CONTRIBUTING.md).")


def api(path, payload=None):
    args = ["gh", "api", path] + (["--method", "POST", "--input", "-"] if payload else [])
    result = subprocess.run(args, input=json.dumps(payload) if payload else None, text=True, capture_output=True)
    if result.returncode:
        raise SystemExit(f"GitHub request failed: {result.stderr.strip()}\nCheck the open issues before retrying.")
    return json.loads(result.stdout)


def fetch():
    items, page = [], 1
    while True:
        batch = api(f"{REPO}?state=all&sort=created&direction=asc&per_page=100&page={page}")
        items += batch
        if len(batch) < 100:
            return items
        page += 1


def main(apply):
    # Plan once, because later listings can lag behind writes.
    items = fetch()
    count, pending, free = plan(items)
    print(f"Open {count}/{TARGET}, unused tasks {free}, to add {len(pending)}")
    for key, title, outcome in pending:
        if apply:
            api(REPO, {"title": f"[{key}] {title}", "body": body(key, outcome)})
            time.sleep(PAUSE)
        print("Added" if apply else "Would add", key, title, flush=True)
    if free - len(pending) < LOW:
        print("::warning::Add real tasks to tools/backlog.json.")
    if count + len(pending) < TARGET:
        raise SystemExit("The backlog has too few tasks")


def self_test():
    keys = [row[0] for row in ROWS]
    assert len(keys) == len(set(keys)) >= TARGET
    assert all(re.fullmatch(r"VL-\d{3}", key) and title.strip() and outcome.strip() for key, title, outcome in ROWS)
    issues = [{"state": "open", "title": f"[{key}] {title}"} for key, title, _ in ROWS[:TARGET]]
    assert plan([])[1] == ROWS[:TARGET]
    assert plan(issues)[1] == []
    issues[0] = {"state": "closed", "title": "Renamed", "body": body(*ROWS[0][::2])}
    assert plan(issues)[1] == [ROWS[TARGET]]  # A closed task never returns, even after a new title.
    assert plan(issues + [{"state": "open", "title": "A report"}])[1] == []
    assert plan(issues + [{"state": "open", "title": "A change", "pull_request": {}}])[1] == [ROWS[TARGET]]
    print("Backlog checks passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    elif sys.argv[1:] in (["--preview"], ["--apply"]):
        main(sys.argv[1] == "--apply")
    else:
        raise SystemExit("Choose --self-test, --preview or --apply")
