# Release

A release is a tag, notes and one archive of `veinlet` for Linux x86-64, Linux arm64 and macOS on Apple silicon, with the license texts of the code inside. The package has no archive: projects fetch it from the tag.

1. Open a PR that sets the version in `version.txt`, at the top, in the install steps and in the upgrade steps of the [README](../README.md#start-your-own-project) and in those of the [skill](../skills/veinlet/SKILL.md), and writes the notes in `CHANGELOG.md` under a heading such as `## 0.1.0`. Headings inside the notes start with `###`, and the notes repeat the install steps. It runs the Release rehearsal workflow, which builds the archives and starts a project with them. Say in the notes what is missing and what may still change.
2. Follow these steps from an empty folder with the archives of that run, on Linux and on a Mac.
3. Merge after review. Never merge a release PR automatically.
4. Run the workflow on main with `draft` enabled. It creates a draft release, which has no tag yet.
5. Publish the draft by hand after the maintainer has seen it and said yes. This creates the tag. Tags cannot be moved or deleted, so a mistake needs a new version.

`tools/release.sh .blood-toolchain` builds the archive for your own machine into `dist/`. That `veinlet` starts projects on the tag of `version.txt`, so it needs that tag, as a released one does. A `veinlet` built with `blood build` uses the main branch.
