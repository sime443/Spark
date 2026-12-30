#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -x "$base/.venv/bin/python" ] && [ -f "$base/.venv/.spark-runtime" ]; then
    exec "$base/.venv/bin/python" -I -B "$base/spark.py" "$@"
fi
exec python3 -I -B "$base/spark.py" "$@"
