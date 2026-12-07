#!/usr/bin/env sh
set -eu
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$SCRIPT_DIR/../.."
DAEMON_FLAG="--daemon"
for arg in "$@"; do
    if [ "$arg" = "--foreground" ]; then
        DAEMON_FLAG=""
        break
    fi
done
if [ -n "${SCADA_PYTHON:-}" ]; then
    PYTHON_BIN="$SCADA_PYTHON"
elif [ -x "$PWD/.venv/bin/python" ]; then
    PYTHON_BIN="$PWD/.venv/bin/python"
else
    PYTHON_BIN="python3"
fi
if [ -n "$DAEMON_FLAG" ]; then
    exec "$PYTHON_BIN" -B -m scdfe_d.web.server "$DAEMON_FLAG" "$@"
else
    exec "$PYTHON_BIN" -B -m scdfe_d.web.server "$@"
fi
