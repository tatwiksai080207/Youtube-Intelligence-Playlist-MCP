"""stdio and CLI entry point: ``python -m yt_intel_mcp`` (SRS §3.3, MCP over stdio)."""

from __future__ import annotations

import logging
import os
import sys
import webbrowser
from collections.abc import Callable, Sequence

from yt_intel_mcp.server import create_server
from yt_intel_mcp.setup_wizard import run_cli_command

logger = logging.getLogger(__name__)
_CLI_COMMANDS = frozenset({"setup", "login", "logout", "-h", "--help"})


def _open_confirmation_url(url: str) -> None:
    """Open a localhost confirmation URL in the user's desktop browser."""
    logger.info("Opening trusted confirmation page in browser: %s", url)
    try:
        opened = webbrowser.open(url, new=2)
    except Exception as exc:
        logger.warning("Failed to launch desktop browser (%s); open manually: %s", exc, url)
        return
    if not opened:
        logger.warning("Browser launcher returned False; open manually: %s", url)


def _default_browser_opener() -> Callable[[str], None] | None:
    """Return the browser opener unless disabled via ``YT_INTEL_NO_BROWSER``."""
    suppress = os.environ.get("YT_INTEL_NO_BROWSER", "").strip().lower()
    if suppress in {"1", "true", "yes"}:
        return None
    return _open_confirmation_url


def _run_stdio_server() -> None:
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    create_server(browser_opener=_default_browser_opener()).run(transport="stdio")


def main(argv: Sequence[str] | None = None) -> None:
    """Run the MCP stdio server (default) or an explicit CLI subcommand."""
    args = list(argv) if argv is not None else sys.argv[1:]
    # Only intercept known CLI commands when reading implicit sys.argv so test harnesses
    # calling entry.main() without arguments inside pytest continue launching stdio cleanly.
    if (argv is not None and args) or (argv is None and args and args[0] in _CLI_COMMANDS):
        raise SystemExit(run_cli_command(args))
    _run_stdio_server()


if __name__ == "__main__":
    main()
