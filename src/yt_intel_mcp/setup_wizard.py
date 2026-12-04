"""Interactive setup, login, and MCP host configuration wizard for live users."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import sys
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from yt_intel_mcp.auth.oauth import login_with_pkce, revoke_tokens
from yt_intel_mcp.auth.token_store import (
    YOUTUBE_FORCE_SSL_SCOPE,
    YOUTUBE_READONLY_SCOPE,
    TokenBundle,
    TokenStore,
)
from yt_intel_mcp.config import load_config
from yt_intel_mcp.store import SQLiteStore

__all__ = [
    "McpHostTarget",
    "OAuthClientCredentials",
    "build_server_entry",
    "configure_mcp_hosts",
    "detect_mcp_hosts",
    "find_downloaded_client_secrets",
    "parse_google_client_secret_json",
    "prompt_oauth_credentials",
    "run_cli_command",
    "run_login_flow",
    "run_logout_command",
    "run_setup_wizard",
    "upsert_mcp_config",
]


@dataclass(frozen=True, slots=True)
class OAuthClientCredentials:
    """Google OAuth Desktop application client ID and secret (kept in memory only)."""

    client_id: str
    client_secret: str

    def __repr__(self) -> str:
        return f"OAuthClientCredentials(client_id={self.client_id!r}, client_secret='[REDACTED]')"


@dataclass(frozen=True, slots=True)
class McpHostTarget:
    """Candidate MCP desktop or IDE configuration target on the local machine."""

    key: str
    label: str
    config_path: Path
    detected: bool
    root_key: str = "mcpServers"
    include_type_stdio: bool = False


def _strip_quotes(raw: str) -> str:
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
        return cleaned[1:-1].strip()
    return cleaned


def parse_google_client_secret_json(json_path: Path) -> OAuthClientCredentials:
    """Parse a Google Cloud Console Desktop app OAuth JSON file."""
    expanded = json_path.expanduser()
    if not expanded.is_file():
        raise ValueError(f"OAuth JSON file not found: {expanded}")

    try:
        payload = json.loads(expanded.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read JSON file {expanded}: {exc}") from exc

    if not isinstance(payload, dict):
        raise ValueError("Invalid Google OAuth JSON structure (expected a JSON object).")

    if "installed" in payload and isinstance(payload["installed"], dict):
        block = payload["installed"]
    elif "web" in payload:
        raise ValueError(
            "This file is a 'Web application' OAuth client. Create a 'Desktop app' "
            "OAuth client ID in Google Cloud Console and download that JSON instead."
        )
    else:
        raise ValueError("JSON file is missing the 'installed' Desktop app OAuth section.")

    client_id = str(block.get("client_id", "")).strip()
    client_secret = str(block.get("client_secret", "")).strip()
    if not client_id or not client_secret:
        raise ValueError("OAuth JSON file is missing 'client_id' or 'client_secret'.")
    return OAuthClientCredentials(client_id=client_id, client_secret=client_secret)


def find_downloaded_client_secrets(downloads_dir: Path | None = None) -> list[Path]:
    """Return downloaded ``client_secret*.json`` files sorted newest first."""
    target_dir = downloads_dir if downloads_dir is not None else (Path.home() / "Downloads")
    if not target_dir.is_dir():
        return []
    matches = [p for p in target_dir.glob("client_secret*.json") if p.is_file()]
    return sorted(matches, key=lambda item: item.stat().st_mtime, reverse=True)


def prompt_oauth_credentials(
    *,
    input_fn: Callable[[str], str] = input,
    secret_fn: Callable[[str], str] = getpass.getpass,
    print_fn: Callable[[str], None] = print,
    downloads_dir: Path | None = None,
) -> OAuthClientCredentials:
    """Interactively obtain Google OAuth credentials from JSON download or manual input."""
    candidates = find_downloaded_client_secrets(downloads_dir=downloads_dir)
    if candidates:
        newest = candidates[0]
        print_fn(f"Found Google OAuth file in Downloads: {newest}")
        answer = _strip_quotes(
            input_fn(
                "Press Enter to use this file, paste another JSON path, "
                "or type M for manual entry: "
            )
        )
        lowered = answer.lower()
        if lowered in {"", "y", "yes"}:
            return parse_google_client_secret_json(newest)
        if lowered != "m":
            return parse_google_client_secret_json(Path(answer))
    else:
        answer = _strip_quotes(
            input_fn(
                "Drag and drop your Google client_secret_*.json path here "
                "(or press Enter to paste Client ID and Secret manually): "
            )
        )
        if answer and answer.lower() != "m":
            return parse_google_client_secret_json(Path(answer))

    client_id = input_fn("Google OAuth Desktop Client ID: ").strip()
    client_secret = secret_fn("Google OAuth Client Secret (hidden): ").strip()
    if not client_id or not client_secret:
        raise ValueError("Both Client ID and Client Secret are required.")
    return OAuthClientCredentials(client_id=client_id, client_secret=client_secret)


def detect_mcp_hosts(
    *,
    home_dir: Path | None = None,
    cwd: Path | None = None,
    platform_name: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> list[McpHostTarget]:
    """Discover common MCP host configuration locations for Windows, macOS, and Linux."""
    home = home_dir if home_dir is not None else Path.home()
    workdir = cwd if cwd is not None else Path.cwd()
    plat = platform_name if platform_name is not None else sys.platform
    env = os.environ if environ is None else environ

    if plat.startswith("win"):
        appdata = env.get("APPDATA")
        claude_base = Path(appdata) if appdata else (home / "AppData" / "Roaming")
        claude_cfg = claude_base / "Claude" / "claude_desktop_config.json"
    elif plat == "darwin":
        claude_cfg = (
            home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
        )
    else:
        claude_cfg = home / ".config" / "Claude" / "claude_desktop_config.json"

    antigravity_cfg = home / ".gemini" / "config" / "mcp_config.json"
    cursor_cfg = home / ".cursor" / "mcp.json"
    vscode_cfg = workdir / ".vscode" / "mcp.json"

    return [
        McpHostTarget(
            key="antigravity",
            label="Antigravity",
            config_path=antigravity_cfg,
            detected=(home / ".gemini").exists() or antigravity_cfg.exists(),
        ),
        McpHostTarget(
            key="claude-desktop",
            label="Claude Desktop",
            config_path=claude_cfg,
            detected=claude_cfg.parent.exists() or claude_cfg.exists(),
        ),
        McpHostTarget(
            key="cursor",
            label="Cursor",
            config_path=cursor_cfg,
            detected=(home / ".cursor").exists() or cursor_cfg.exists(),
        ),
        McpHostTarget(
            key="vscode",
            label="VS Code (this workspace .vscode/mcp.json)",
            config_path=vscode_cfg,
            detected=vscode_cfg.parent.is_dir() or vscode_cfg.exists(),
            root_key="servers",
            include_type_stdio=True,
        ),
    ]


def build_server_entry(
    python_executable: str | None = None,
    *,
    provider_mode: str = "live",
    include_type_stdio: bool = False,
) -> dict[str, Any]:
    """Construct the JSON MCP server entry pointing at this Python interpreter."""
    entry: dict[str, Any] = {}
    if include_type_stdio:
        entry["type"] = "stdio"
    entry["command"] = python_executable if python_executable is not None else sys.executable
    entry["args"] = ["-m", "yt_intel_mcp"]
    entry["env"] = {"YT_INTEL_PROVIDER": provider_mode}
    return entry


def upsert_mcp_config(
    target: McpHostTarget,
    *,
    server_name: str = "yt-intel",
    python_executable: str | None = None,
    provider_mode: str = "live",
) -> Path:
    """Safely add or update the yt-intel entry while preserving existing MCP servers."""
    cfg_path = target.config_path
    data: dict[str, Any] = {}

    if cfg_path.exists():
        raw_text = cfg_path.read_text(encoding="utf-8").strip()
        if raw_text:
            try:
                loaded = json.loads(raw_text)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Existing config {cfg_path} is not valid JSON; refusing to overwrite ({exc})."
                ) from exc
            if not isinstance(loaded, dict):
                raise ValueError(
                    f"Expected JSON object in {cfg_path}, got {type(loaded).__name__}."
                )
            data = loaded

    section = data.get(target.root_key)
    if section is None:
        section = {}
    elif not isinstance(section, dict):
        raise ValueError(
            f"Expected JSON object under '{target.root_key}' in {cfg_path}, "
            f"got {type(section).__name__}."
        )

    section[server_name] = build_server_entry(
        python_executable=python_executable,
        provider_mode=provider_mode,
        include_type_stdio=target.include_type_stdio,
    )
    data[target.root_key] = section

    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return cfg_path


def run_login_flow(
    *,
    readonly: bool = False,
    data_dir: Path | None = None,
    input_fn: Callable[[str], str] = input,
    secret_fn: Callable[[str], str] = getpass.getpass,
    print_fn: Callable[[str], None] = print,
    downloads_dir: Path | None = None,
    login_fn: Callable[..., TokenBundle] = login_with_pkce,
    browser_opener: Callable[[str], Any] = webbrowser.open,
    confirm_relogin_when_valid: bool = True,
) -> TokenBundle:
    """Authenticate live YouTube access via local browser PKCE and persist tokens."""
    env_override: dict[str, str] = {"YT_INTEL_PROVIDER": "live"}
    if data_dir is not None:
        env_override["YT_INTEL_DATA_DIR"] = str(data_dir)
    cfg = load_config(env_override)
    store = TokenStore.from_config(cfg)

    scopes: tuple[str, ...] = (
        (YOUTUBE_READONLY_SCOPE,) if readonly else (YOUTUBE_READONLY_SCOPE, YOUTUBE_FORCE_SSL_SCOPE)
    )

    if confirm_relogin_when_valid:
        existing = store.load_bundle()
        if existing is not None:
            bundle, backend = existing
            now = datetime.now(UTC)
            has_requested_scopes = all(scope in bundle.scopes for scope in scopes)
            if bundle.expires_at_utc > now and has_requested_scopes:
                reply = input_fn(
                    f"Already signed in to YouTube ({backend}, expires "
                    f"{bundle.expires_at_utc.strftime('%Y-%m-%d %H:%M UTC')}). "
                    "Sign in again? [y/N]: "
                ).strip()
                if reply.lower() not in {"y", "yes"}:
                    return bundle

    creds = prompt_oauth_credentials(
        input_fn=input_fn,
        secret_fn=secret_fn,
        print_fn=print_fn,
        downloads_dir=downloads_dir,
    )
    print_fn("Opening Google sign in in your browser...")
    bundle = login_fn(
        store,
        client_id=creds.client_id,
        client_secret=creds.client_secret,
        scopes=scopes,
        browser_opener=browser_opener,
    )
    print_fn(f"YouTube login saved securely at {store.tokens_path}")
    return bundle


def configure_mcp_hosts(
    *,
    targets: Sequence[McpHostTarget] | None = None,
    python_executable: str | None = None,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> list[Path]:
    """Let the user choose detected MCP apps to auto-configure cleanly."""
    candidates = list(targets) if targets is not None else detect_mcp_hosts()
    detected = [target for target in candidates if target.detected]
    pool = detected if detected else candidates

    print_fn("")
    if detected:
        print_fn("Detected AI apps on your PC:")
    else:
        print_fn("Choose an AI app config to create (or press S to print JSON instead):")

    for idx, target in enumerate(pool, start=1):
        print_fn(f"  [{idx}] {target.label} -> {target.config_path}")
    if len(pool) > 1:
        print_fn("  [A] All listed apps")
    print_fn("  [S] Skip automatic edit and print JSON snippet only")

    default_choice = "A" if detected and len(detected) > 1 else ("1" if detected else "S")
    choice = input_fn(f"Select option [{default_choice}]: ").strip() or default_choice

    selected: list[McpHostTarget] = []
    if choice.lower() == "a":
        selected = pool
    elif choice.lower() != "s":
        for part in choice.replace(",", " ").split():
            if part.isdigit():
                index = int(part) - 1
                if 0 <= index < len(pool) and pool[index] not in selected:
                    selected.append(pool[index])

    written: list[Path] = []
    for target in selected:
        try:
            written_path = upsert_mcp_config(target, python_executable=python_executable)
            written.append(written_path)
            print_fn(f"Updated {target.label}: {written_path}")
        except ValueError as exc:
            print_fn(f"Skipped {target.label}: {exc}")

    if not written:
        sample = json.dumps(
            {"mcpServers": {"yt-intel": build_server_entry(python_executable=python_executable)}},
            indent=2,
        )
        print_fn("")
        print_fn("Add this server block to your MCP client config:")
        print_fn(sample)

    exe = python_executable if python_executable is not None else sys.executable
    if which_fn("claude") is not None:
        print_fn("")
        print_fn(
            "Claude Code CLI detected. To register there too, run:\n"
            "  claude mcp add --transport stdio yt-intel --env YT_INTEL_PROVIDER=live "
            f'-- "{exe}" -m yt_intel_mcp'
        )
    if which_fn("gemini") is not None:
        print_fn(
            "Gemini CLI detected. To register there too, run:\n"
            "  gemini mcp add --scope user --transport stdio --trust "
            f'-e YT_INTEL_PROVIDER=live yt-intel "{exe}" -m yt_intel_mcp'
        )
    return written


def run_setup_wizard(
    *,
    readonly: bool = False,
    data_dir: Path | None = None,
    python_executable: str | None = None,
    input_fn: Callable[[str], str] = input,
    secret_fn: Callable[[str], str] = getpass.getpass,
    print_fn: Callable[[str], None] = print,
    downloads_dir: Path | None = None,
    login_fn: Callable[..., TokenBundle] = login_with_pkce,
    browser_opener: Callable[[str], Any] = webbrowser.open,
    targets: Sequence[McpHostTarget] | None = None,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> int:
    """Run the complete interactive setup wizard (Google OAuth + MCP app config)."""
    print_fn("=== YouTube Intelligence MCP Setup ===")
    print_fn("")
    print_fn("[Step 1/2] Sign in with Google / YouTube")
    run_login_flow(
        readonly=readonly,
        data_dir=data_dir,
        input_fn=input_fn,
        secret_fn=secret_fn,
        print_fn=print_fn,
        downloads_dir=downloads_dir,
        login_fn=login_fn,
        browser_opener=browser_opener,
    )
    print_fn("")
    print_fn("[Step 2/2] Connect your AI app")
    configure_mcp_hosts(
        targets=targets,
        python_executable=python_executable,
        input_fn=input_fn,
        print_fn=print_fn,
        which_fn=which_fn,
    )
    print_fn("")
    print_fn("Setup complete. Restart or refresh your AI app to start using yt-intel.")
    return 0


def run_logout_command(
    *,
    data_dir: Path | None = None,
    print_fn: Callable[[str], None] = print,
) -> int:
    """Revoke stored OAuth credentials and purge personal local cache."""
    env_override: dict[str, str] = {"YT_INTEL_PROVIDER": "live"}
    if data_dir is not None:
        env_override["YT_INTEL_DATA_DIR"] = str(data_dir)
    cfg = load_config(env_override)
    store = TokenStore.from_config(cfg)
    sqlite_store = SQLiteStore.from_config(cfg)
    result = revoke_tokens(store, sqlite_store=sqlite_store)
    print_fn(
        "Cleared credentials and cached library data "
        f"(keyring_cleared={result.keyring_cleared}, "
        f"encrypted_file_deleted={result.encrypted_file_deleted}, "
        f"personal_cache_deleted={result.personal_cache_deleted})."
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="yt-intel-mcp",
        description=(
            "YouTube Video Intelligence MCP server. "
            "Run with no subcommand to start the MCP stdio server."
        ),
    )
    sub = parser.add_subparsers(dest="command")
    setup_cmd = sub.add_parser("setup", help="Sign in to YouTube and configure your AI app.")
    setup_cmd.add_argument(
        "--readonly",
        action="store_true",
        help="Request read only YouTube access instead of read plus playlist creation.",
    )
    login_cmd = sub.add_parser("login", help="Sign in or refresh your Google OAuth token.")
    login_cmd.add_argument(
        "--readonly",
        action="store_true",
        help="Request read only YouTube access instead of read plus playlist creation.",
    )
    sub.add_parser("logout", help="Revoke stored OAuth tokens and wipe local personal cache.")
    return parser


def run_cli_command(args: Sequence[str]) -> int:
    """Execute explicit CLI setup, login, logout, or help subcommands."""
    parser = _build_parser()
    parsed = parser.parse_args(list(args))

    try:
        if parsed.command == "setup":
            return run_setup_wizard(readonly=bool(parsed.readonly))
        if parsed.command == "login":
            run_login_flow(
                readonly=bool(parsed.readonly),
                confirm_relogin_when_valid=False,
            )
            return 0
        if parsed.command == "logout":
            return run_logout_command()
    except (ValueError, KeyboardInterrupt) as exc:
        print(f"Setup stopped: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 0
