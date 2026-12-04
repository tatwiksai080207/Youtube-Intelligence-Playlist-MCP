#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_ROOT"

print_help() {
    cat <<'EOF'
Usage: bash setup.sh [OPTIONS]

Create or reuse .venv, install yt-intel-mcp runtime dependencies, sign in to
Google / YouTube, and configure MCP host apps (or print manual setup details).

Options passed to yt-intel-mcp setup:
  -h, --help                 Show this help message and exit
  --host TARGETS             Configure specific host(s), repeatable or comma-separated:
                             antigravity, claude-desktop, cursor, vscode, all, none
  --no-configure, --print-config
                             Never edit AI app configs; print JSON and CLI snippets
  --skip-login               Skip Google OAuth browser sign in
  --readonly                 Request read-only YouTube scope (no playlist creation)
  --provider {live,fixture}  Set YT_INTEL_PROVIDER in generated configs (default: live)
  --data-dir PATH            Store OAuth tokens and SQLite state in a custom folder
  --client-secret PATH       Path to downloaded Google client_secret_*.json file
  --server-name NAME         Customize MCP server key name (default: yt-intel)
  --no-browser               Add YT_INTEL_NO_BROWSER=1 to config and print auth URL
  -y, --yes                  Accept defaults automatically without prompts
EOF
}

for arg in "$@"; do
    case "$arg" in
        -h|--help)
            if [ -x ".venv/bin/python" ] && .venv/bin/python -c "import yt_intel_mcp" >/dev/null 2>&1; then
                exec .venv/bin/python -m yt_intel_mcp setup "$@"
            fi
            print_help
            exit 0
            ;;
    esac
done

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
