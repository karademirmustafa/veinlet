#!/bin/sh
# Create a project from the template, and check that it works: sh new.sh my-site
set -eu
if [ $# -ne 1 ] || [ -e "$1" ]; then
    echo "usage: sh new.sh NEW_DIRECTORY" >&2
    exit 2
fi
cp -R "$(dirname "$0")/template" "$1"
cd "$1"
printf "server\ntarget/\n" > .gitignore
"${BLOOD:-blood}" pkg lock
sh check.sh
echo "Ready. Start it in $1 with ./server, and run sh check.sh after each change."
