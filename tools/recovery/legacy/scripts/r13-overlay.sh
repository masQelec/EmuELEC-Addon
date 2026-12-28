#!/bin/sh
# Stage R13 runtime additions into a new private overlay, independently of any release.
set -eu
test "$#" -eq 1
output=$1
case "$output" in /*) ;; *) exit 2 ;; esac
lab=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
addon="$lab/build/r13-addon/r13"
umask 077
mkdir -- "$output"
install -m 755 "$lab/runtime/prototype/supervisor.py" "$output/supervisor.py"
mkdir -- "$output/r13"
install -m 755 "$addon/close-editorial.sh" "$addon/launch-master.sh" "$output/r13/"
install -m 644 "$addon/master.py" "$addon/client.py" "$addon/storage.py" "$addon/path_trust.py" "$output/r13/"
install -m 644 "$addon/gaming_v1.py" "$output/"
cp -R -- "$addon/kodi/resources" "$output/resources"
