#!/bin/sh
set -eu
[ "${AGENTSIGHT_CAPTURE_OPT_IN:-no}" = isolated-linux-vm ] || exit 64
case "${TARGET_PID:-}" in ''|*[!0-9]*) exit 64;; esac
[ "$TARGET_PID" -gt 1 ] || exit 64
# debug trace permits process-only capture; record defaults also enable TLS.
exec /app/agentsight debug trace --ssl false --ssl-http false --process true \
    --pid "$TARGET_PID" --db /evidence/capture.db --quiet
