#!/bin/sh
# Create a project from the template, and check that it works: sh new.sh my-site
set -eu
if [ $# -ne 1 ]; then
    echo "usage: sh new.sh NEW_DIRECTORY" >&2
    exit 2
fi
if [ -e "$1" ]; then
    echo "$1 exists already. If its checks failed before, continue there with sh check.sh." >&2
    exit 2
fi
blood=$(command -v "${BLOOD:-blood}") || { echo "Blood was not found. BLOOD can name its path." >&2; exit 1; }
# The project is another directory, where a relative path would not work.
case $blood in /*) ;; *) blood=$PWD/$blood ;; esac
export BLOOD="$blood"
cp -R "$(dirname "$0")/template" "$1"
cd "$1"
echo target/ > .gitignore
sh check.sh
echo "Ready. Start it in $1 with ./target/server, and run sh check.sh after each change."
