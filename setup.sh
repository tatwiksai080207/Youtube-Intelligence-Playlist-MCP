#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_ROOT"

PYTHON_BIN=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        if "$candidate" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >/dev/null 2>&1; then
            PYTHON_BIN="$candidate"
            break
        fi
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    echo "Python 3.11 or newer was not found."
    echo "Install Python 3.11+ from https://www.python.org/downloads/ and run this script again."
    exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
    echo "Creating virtual environment in .venv..."
    if ! "$PYTHON_BIN" -m venv .venv; then
        echo "Failed to create .venv. On Ubuntu or Debian Linux, run: sudo apt install python3-venv"
        exit 1
    fi
fi

echo "Installing yt-intel-mcp runtime dependencies..."
.venv/bin/python -m pip install --upgrade pip --quiet
.venv/bin/python -m pip install -e . --quiet

echo
exec .venv/bin/python -m yt_intel_mcp setup "$@"
