#!/bin/sh
# Use from the existing restricted ES launcher with a private staging profile.
set -eu
test "${MASQELEC_C13_ROLE:-}" = MASTER
test "$#" -gt 0
case "$0" in /*) ;; *) exit 2 ;; esac
export MASQELEC_C13_MASTER_HOOK="${0%/*}/close-editorial.sh"
export MASQELEC_C13_EDITORIAL_DELTA
/usr/bin/python3 -IB "${0%/*}/editorial.py" prepare
exec "$@"
