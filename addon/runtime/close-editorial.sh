#!/bin/sh
# Invoked by the opt-in ES MASTER hook after its final XML save succeeds.
set -eu
case "$0" in /*) ;; *) exit 2 ;; esac
exec /usr/bin/python3 -IB "${0%/*}/editorial.py" close
