# Contribute a small, testable change

Veinlet is at the feasibility stage. Bug reports, reproducible measurements, documentation fixes and work on open issues are all useful now.

**License** · Veinlet uses the [MIT License](LICENSE). Contributions are accepted under the same license.

**Conduct** · Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Choose where to start

| You want to | Start here |
|---|---|
| Report something broken | [Open a bug report](https://github.com/karademirmustafa/veinlet/issues/new?template=bug_report.yml) |
| Suggest a change | [Open a proposal](https://github.com/karademirmustafa/veinlet/issues/new?template=proposal.yml) before writing code |
| Work on an existing task | Pick an [open issue](https://github.com/karademirmustafa/veinlet/issues) without an assignee, comment that you want it and wait for the maintainer to assign it |
| Fix a typo or broken link | Open a pull request directly |
| Report a vulnerability | Follow the [security policy](SECURITY.md), not a public issue |

Titles such as `[VL-002]` come from the [task list](tools/backlog.json). Keep that prefix, because the queue uses it to recognize the task. 27 issues stay open: when one closes, the next task from the list is added. Reports count too and are never closed to reach that number. Maintainers and their agents do not open issues by hand, because that makes more than 27: add a task to the list, at the top if it should come next. A small fix needs no issue.

## Set up a clean checkout

You need the tools listed in [Run it](README.md#run-it). Fork the repository and clone your fork. From its root run:

```sh
git remote add upstream https://github.com/karademirmustafa/veinlet.git
git fetch upstream
git config core.hooksPath .githooks
git switch -c fix/short-description upstream/main
```

`core.hooksPath` turns on this repository's Git hooks, which Git never does by itself. Each commit then runs the fast checks in `.githooks`, and a message with a co-author line or a tool signature is rejected. The slow tests stay in CI.

## Branches

Veinlet uses trunk-based development. `main` is the only long-lived branch and stays releasable.

- Start each change from the latest `main` and keep it small enough to merge within days.
- Name the branch `type/short-description` with a type from the [commit table](#write-the-commit), such as `fix/form-focus`. If your agent's platform requires a prefix such as `claude/` or `codex/`, keep that prefix.
- Merge through a pull request only. It becomes one squashed commit on `main`.
- GitHub deletes a branch in this repository after its merge. Delete the one in your fork yourself, and start the next change on a new branch.
- Releases are `v*` tags on `main`. There are no long-lived develop or release branches.

## Verify the change

Install the compiler as described in [Run it](README.md#run-it), then run from the repository root:

```sh
python3 tools/verify.py .blood-toolchain/blood
(cd tools/checks && ../../.blood-toolchain/blood run -- files)
```

After a change to `cli/`, run `blood check`, `blood lint` and `blood test` there too, then both trials of `cli/trials.blood`. Support any speed claim with a measurement, and record the compiler version and platform.

## Write the commit

Use a [Conventional Commits](https://www.conventionalcommits.org/) title:

| Type | Use it for |
|---|---|
| `feat` | New behavior |
| `fix` | Corrected behavior |
| `docs` | Documentation only |
| `test` | Tests only |
| `perf` | A measured performance change |
| `chore` | Maintenance and tooling |

Leave out `Co-authored-by` lines and tool signatures. CI catches common forms in commit messages and pull request text, but read your own text too. The commit hook catches the same forms. To check existing commits:

```sh
git log --format=%B upstream/main..HEAD | (cd tools/checks && ../../.blood-toolchain/blood run -- message)
```

## Open the pull request

- Change one behavior per pull request and avoid unrelated formatting.
- Link the issue and fill in the template with the commands you ran and their results.
- Include an example for public API changes.
- Keep code lean. Add a short comment only where it explains a reason the code cannot show, and remove dead or commented-out code.
- Write code, documentation and GitHub records in English.
- Keep secrets, private paths and personal data out of patches and logs.

## Review and merge

`main` only accepts pull requests. GitHub enforces these rules for everyone, including the maintainer:

- The `check`, `verify` and `images` checks pass.
- Every review conversation is resolved.
- Pull requests are squashed into one commit.

Use the Conventional Commits format for the pull request title too. Editing the title or description reruns `check`.

The maintainer reviews the latest commit before merging. After a review starts, add new commits instead of force-pushing. If a pull request goes quiet, leave a comment on it.

Release tags (`v*`) cannot be moved or deleted.

## Use a coding agent

Agent-assisted changes are welcome with any tool. All of them share [AGENTS.md](AGENTS.md), so there is nothing to set up for these:

| Tool | How it loads the guide |
|---|---|
| Codex, Cursor, Antigravity, Copilot cloud agent and CLI | Reads `AGENTS.md` directly |
| Claude Code | `CLAUDE.md` imports it |
| Gemini CLI | `.gemini/settings.json` names it |
| Aider | `.aider.conf.yml` loads it |

With any other tool, ask the agent to read `AGENTS.md` first. To support a new tool, add the smallest file that points to `AGENTS.md`. Do not copy the rules.

Read, run and understand the result before you submit it. Answer review questions yourself. Pull requests nobody has checked may be closed without a full review.
