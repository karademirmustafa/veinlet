#!/bin/sh
# Installs the compiler that tools/toolchain.json pins, after checking its digest: sh tools/install-blood.sh .blood-toolchain
set -eu
[ $# = 1 ] || { echo "Use: sh tools/install-blood.sh DIRECTORY" >&2; exit 1; }
[ ! -e "$1" ] || { echo "$1 exists already. Choose a new directory." >&2; exit 1; }
pin="$(dirname "$0")/toolchain.json"
value() { sed -n "s/^ *\"$1\": \"\(.*\)\",\{0,1\}$/\1/p" "$pin"; }
case "$(uname -s) $(uname -m)" in
    "Linux x86_64") host=linux-x86_64 ;;
    "Linux aarch64") host=linux-arm64 ;;
    "Darwin arm64") host=macos-arm64 ;;
    *) echo "No pinned Blood build for $(uname -s) $(uname -m)" >&2; exit 1 ;;
esac
mkdir -p "$(dirname "$1")"
# Beside the destination, so that the last step only renames it.
work="$(mktemp -d "$1.XXXXXX")"
trap 'rm -rf "$work"' EXIT
# dash does not end with the trap above when a signal stops it.
trap 'exit 1' HUP INT TERM
url="$(value source)blood-$(value version)-$host.tar.gz"
# A connection that ends early counts as an error too.
curl -fsSL --retry 2 --retry-delay 1 --retry-all-errors --connect-timeout 60 --speed-limit 1 --speed-time 60 -o "$work/blood.tar.gz" "$url" || { echo "Download failed. Check network access to $url" >&2; exit 1; }
if command -v sha256sum > /dev/null; then got="$(sha256sum < "$work/blood.tar.gz")"; else got="$(shasum -a 256 < "$work/blood.tar.gz")"; fi
[ "${got%% *}" = "$(value "$host")" ] || { echo "Checksum mismatch. Nothing was installed. Got ${got%% *}" >&2; exit 1; }
mkdir "$work/blood"
tar -xzf "$work/blood.tar.gz" -C "$work/blood"
mv "$work/blood" "$1"
echo "$1/blood"
