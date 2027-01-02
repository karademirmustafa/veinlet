# Changelog

## 0.1.0-alpha.1

The first version to build your own pages on. It is a preview: names may still change before 0.1.0, also Veinlet's own.

### Install

You need Git, curl, Clang and `wasm-ld`: `sudo apt install clang curl git lld` on Ubuntu, `brew install llvm lld` on a Mac.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
blood toolchain install 0.0.30
```

```sh
(
  set -e
  file="veinlet-$(uname -s)-$(uname -m).tar.gz"
  from=https://github.com/karademirmustafa/veinlet/releases/download/v0.1.0-alpha.1
  cd "$(mktemp -d)"
  curl -fsSLO "$from/$file" -O "$from/SHA256SUMS"
  grep "$file" SHA256SUMS | shasum -a 256 -c
  tar -xzf "$file" -C ~/.blood/bin veinlet
)
```

Then run `veinlet new my-site`, and `veinlet dev` in that folder. [Start your own project](https://github.com/karademirmustafa/veinlet/blob/v0.1.0-alpha.1/README.md#start-your-own-project) explains the rest.

### What works

- `veinlet new` starts a site, `veinlet dev` rebuilds and reloads it after each save, `veinlet add` adds a page, and `veinlet check` tests all of it, in Chrome too if there is one.
- Pages rendered on the server, streamed, generated at build time, kept and renewed (ISR), and parts that run in the browser as WebAssembly.
- Any backend that speaks HTTP. Until you have one, `veinlet dev` answers from a file with samples.
- A Dockerfile and a GitHub workflow in each new project.

Tested on Linux x86-64 and on macOS with Apple silicon. The Linux arm64 program is built and tried there, but not by all tests. Needs macOS 15, or a Linux with glibc 2.34 such as Debian 12, or newer.

### Missing until 0.1.0

- Forms bound to a type, with their rules
- A library of ready parts

A page can have only one part that runs in the browser.

[Features compared with other frameworks](https://github.com/karademirmustafa/veinlet/blob/v0.1.0-alpha.1/docs/FEATURES.md) lists what else is missing.

### Good to know

- Projects need Blood 0.0.30, and `blood` on the PATH. Windows is not tested.
- Veinlet builds on blood-web, which its authors call experimental. It is pinned to one commit.
