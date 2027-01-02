#!/bin/sh
# Builds `veinlet` for this machine into dist/, from the repository root: tools/release.sh .blood-toolchain
set -eu
toolchain=$(cd "$1" && pwd)
version=$(cat version.txt)
name="veinlet-$(uname -s)-$(uname -m).tar.gz"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

cp -R cli "$work/cli"
sed "s/\"main\"/\"$version\"/" cli/version.blood > "$work/cli/version.blood"
mkdir -p dist "$work/out/licenses/blood"
# It runs on other machines, so it must not use what only this CPU has.
(cd "$work/cli" && BLOOD_CPU=generic "$toolchain/blood" build -o "$work/out/veinlet")
cp LICENSE "$work/out/licenses/"
cp "$toolchain/LICENSE" "$toolchain/THIRD-PARTY-NOTICES.md" "$toolchain/UNICODE-LICENSE.txt" "$work/out/licenses/blood/"
test "$("$work/out/veinlet" --version)" = "$version"
tar -czf "dist/$name" -C "$work/out" veinlet licenses
echo "dist/$name"
