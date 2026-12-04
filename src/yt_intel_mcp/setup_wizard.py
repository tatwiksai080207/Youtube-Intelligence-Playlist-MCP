"""Interactive and scriptable setup, login, and MCP host configuration wizard."""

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

HOST_CHOICES: tuple[str, ...] = ("antigravity", "claude-desktop", "cursor", "vscode")
VALID_HOST_TOKENS: tuple[str, ...] = (*HOST_CHOICES, "all", "none")
VALID_PROVIDER_MODES: tuple[str, ...] = ("live", "fixture")

__all__ = [
    "HOST_CHOICES",
    "VALID_HOST_TOKENS",
    "VALID_PROVIDER_MODES",
    "McpHostTarget",
    "OAuthClientCredentials",
    "build_server_entry",
    "configure_mcp_hosts",
    "detect_mcp_hosts",
    "find_downloaded_client_secrets",
    "parse_google_client_secret_json",
    "parse_host_targets",
    "print_manual_config_instructions",
    "prompt_oauth_credentials",
    "resolve_host_targets",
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


def _normalize_data_dir(data_dir: Path) -> Path:
    return Path(os.path.abspath(str(data_dir.expanduser())))


def _validate_provider_mode(provider_mode: str) -> str:
    normalized = provider_mode.strip().lower()
    if normalized not in VALID_PROVIDER_MODES:
        raise ValueError(
            f"Unsupported --provider mode {provider_mode!r}. "
            f"Valid choices: {', '.join(VALID_PROVIDER_MODES)}."
        )
    return normalized


def _validate_server_name(server_name: str) -> str:
    cleaned = server_name.strip()
    if not cleaned:
        raise ValueError("--server-name must not be empty.")
    return cleaned


def parse_host_targets(raw_hosts: Sequence[str] | None) -> list[str] | None:
    """Parse repeatable or comma-separated ``--host`` values cleanly."""
    if raw_hosts is None:
        return None

    selected: list[str] = []
    for entry in raw_hosts:
        for piece in entry.split(","):
            token = piece.strip().lower()
            if not token:
                continue
            if token not in VALID_HOST_TOKENS:
                raise ValueError(
                    f"Unsupported --host target {token!r}. "
                    f"Valid choices: {', '.join(VALID_HOST_TOKENS)}."
                )
            if token not in selected:
                selected.append(token)

    if not selected:
        raise ValueError(f"Specify at least one --host target ({', '.join(VALID_HOST_TOKENS)}).")
    if "none" in selected:
        if len(selected) > 1:
            raise ValueError("'none' cannot be combined with other --host targets.")
        return ["none"]
    if "all" in selected:
        return ["all"]
    return selected


def resolve_host_targets(
    candidates: Sequence[McpHostTarget],
    hosts: Sequence[str],
) -> list[McpHostTarget]:
    """Resolve parsed ``--host`` tokens against candidate MCP host targets."""
    normalized = parse_host_targets(hosts)
    if normalized is None or normalized == ["none"]:
        return []
    if normalized == ["all"]:
        return list(candidates)

    by_key = {target.key.lower(): target for target in candidates}
    resolved: list[McpHostTarget] = []
    for key in normalized:
        match = by_key.get(key)
        if match is None:
            available = ", ".join(sorted(by_key))
            raise ValueError(f"Host target {key!r} is unavailable (available: {available}).")
        if match not in resolved:
            resolved.append(match)
    return resolved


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
    client_secret_path: Path | None = None,
    yes: bool = False,
    input_fn: Callable[[str], str] = input,
    secret_fn: Callable[[str], str] = getpass.getpass,
    print_fn: Callable[[str], None] = print,
    downloads_dir: Path | None = None,
) -> OAuthClientCredentials:
    """Obtain Google OAuth credentials from a file flag, Downloads, or interactive prompt."""
    if client_secret_path is not None:
        creds = parse_google_client_secret_json(client_secret_path)
        print_fn(f"Using Google OAuth file: {client_secret_path.expanduser()}")
        return creds

    candidates = find_downloaded_client_secrets(downloads_dir=downloads_dir)
    if yes:
        if not candidates:
            raise ValueError(
                "No client_secret_*.json found in Downloads. "
                "Pass --client-secret <path> or re-run without --yes."
            )
        newest = candidates[0]
        print_fn(f"Using Google OAuth file in Downloads: {newest}")
        return parse_google_client_secret_json(newest)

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
    data_dir: Path | None = None,
    no_browser: bool = False,
    include_type_stdio: bool = False,
) -> dict[str, Any]:
    """Construct the JSON MCP server entry pointing at this Python interpreter."""
    validated_provider = _validate_provider_mode(provider_mode)
    env: dict[str, str] = {"YT_INTEL_PROVIDER": validated_provider}
    if data_dir is not None:
        env["YT_INTEL_DATA_DIR"] = str(_normalize_data_dir(data_dir))
    if no_browser:
        env["YT_INTEL_NO_BROWSER"] = "1"

    entry: dict[str, Any] = {}
    if include_type_stdio:
        entry["type"] = "stdio"
    entry["command"] = python_executable if python_executable is not None else sys.executable
    entry["args"] = ["-m", "yt_intel_mcp"]
    entry["env"] = env
    return entry


def upsert_mcp_config(
    target: McpHostTarget,
    *,
    server_name: str = "yt-intel",
    python_executable: str | None = None,
    provider_mode: str = "live",
    data_dir: Path | None = None,
    no_browser: bool = False,
) -> Path:
    """Safely add or update the MCP server entry while preserving existing servers."""
    cleaned_name = _validate_server_name(server_name)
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

    section[cleaned_name] = build_server_entry(
        python_executable=python_executable,
        provider_mode=provider_mode,
        data_dir=data_dir,
        no_browser=no_browser,
        include_type_stdio=target.include_type_stdio,
    )
    data[target.root_key] = section

    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return cfg_path


def _format_cli_env_flags(flag: str, env_map: Mapping[str, str]) -> str:
    parts: list[str] = []
    for key, value in env_map.items():
        pair = f"{key}={value}"
        if any(ch.isspace() for ch in pair):
            parts.append(f'{flag} "{pair}"')
        else:
            parts.append(f"{flag} {pair}")
    return " ".join(parts)


def _cli_registration_commands(
    *,
    server_name: str,
    python_executable: str,
    provider_mode: str,
    data_dir: Path | None,
    no_browser: bool,
) -> tuple[str, str]:
    env_map: dict[str, str] = {"YT_INTEL_PROVIDER": provider_mode}
    if data_dir is not None:
        env_map["YT_INTEL_DATA_DIR"] = str(_normalize_data_dir(data_dir))
    if no_browser:
        env_map["YT_INTEL_NO_BROWSER"] = "1"

    claude_env = _format_cli_env_flags("--env", env_map)
    gemini_env = _format_cli_env_flags("-e", env_map)
    claude_cmd = (
        f"claude mcp add --transport stdio {server_name} {claude_env} "
        f'-- "{python_executable}" -m yt_intel_mcp'
    )
    gemini_cmd = (
        f"gemini mcp add --scope user --transport stdio --trust "
        f'{gemini_env} {server_name} "{python_executable}" -m yt_intel_mcp'
    )
    return claude_cmd, gemini_cmd


def print_manual_config_instructions(
    *,
    python_executable: str | None = None,
    provider_mode: str = "live",
    data_dir: Path | None = None,
    server_name: str = "yt-intel",
    no_browser: bool = False,
    print_fn: Callable[[str], None] = print,
) -> None:
    """Print complete step-by-step manual setup paths, JSON snippets, and CLI commands."""
    cleaned_name = _validate_server_name(server_name)
    validated_provider = _validate_provider_mode(provider_mode)
    exe = python_executable if python_executable is not None else sys.executable
    normalized_data_dir = _normalize_data_dir(data_dir) if data_dir is not None else None
    effective_data_dir = (
        normalized_data_dir
        if normalized_data_dir is not None
        else load_config({"YT_INTEL_PROVIDER": validated_provider}).data_dir
    )

    standard_json = json.dumps(
        {
            "mcpServers": {
                cleaned_name: build_server_entry(
                    python_executable=exe,
                    provider_mode=validated_provider,
                    data_dir=normalized_data_dir,
                    no_browser=no_browser,
                    include_type_stdio=False,
                )
            }
        },
        indent=2,
    )
    vscode_json = json.dumps(
        {
            "servers": {
                cleaned_name: build_server_entry(
                    python_executable=exe,
                    provider_mode=validated_provider,
                    data_dir=normalized_data_dir,
                    no_browser=no_browser,
                    include_type_stdio=True,
                )
            }
        },
        indent=2,
    )
    claude_cmd, gemini_cmd = _cli_registration_commands(
        server_name=cleaned_name,
        python_executable=exe,
        provider_mode=validated_provider,
        data_dir=normalized_data_dir,
        no_browser=no_browser,
    )

    print_fn("")
    print_fn("Manual MCP Client Configuration Details:")
    print_fn(f"  Server name:        {cleaned_name}")
    print_fn(f"  Provider mode:      {validated_provider}")
    print_fn(f"  Python interpreter: {exe}")
    print_fn(f"  Data directory:     {effective_data_dir}")
    print_fn("")
    print_fn("1. Standard MCP JSON (`mcpServers` for Antigravity, Claude Desktop, Cursor, others):")
    print_fn(standard_json)
    print_fn("")
    print_fn("2. VS Code MCP JSON (`.vscode/mcp.json` uses `servers` + `type: stdio`):")
    print_fn(vscode_json)
    print_fn("")
    print_fn("3. CLI Registration Commands:")
    print_fn(f"  Claude Code: {claude_cmd}")
    print_fn(f"  Gemini CLI:  {gemini_cmd}")
    print_fn("")
    print_fn(
        "4. Save the snippet into your AI app's MCP settings file and "
        "restart or refresh MCP servers."
    )
    if validated_provider == "fixture":
        print_fn(
            "   Note: fixture mode reads scrubbed tests/fixtures data (set YT_INTEL_FIXTURE_DIR "
            "if launching outside the repository folder)."
        )


def run_login_flow(
    *,
    readonly: bool = False,
    data_dir: Path | None = None,
    client_secret_path: Path | None = None,
    no_browser: bool = False,
    yes: bool = False,
    input_fn: Callable[[str], str] = input,
    secret_fn: Callable[[str], str] = getpass.getpass,
    print_fn: Callable[[str], None] = print,
    downloads_dir: Path | None = None,
    login_fn: Callable[..., TokenBundle] | None = None,
    browser_opener: Callable[[str], Any] | None = None,
    confirm_relogin_when_valid: bool = True,
) -> TokenBundle:
    """Authenticate live YouTube access via local browser PKCE and persist tokens."""
    effective_login_fn = login_with_pkce if login_fn is None else login_fn
    effective_browser_opener = webbrowser.open if browser_opener is None else browser_opener
    env_override: dict[str, str] = {"YT_INTEL_PROVIDER": "live"}
    normalized_data_dir = _normalize_data_dir(data_dir) if data_dir is not None else None
    if normalized_data_dir is not None:
        env_override["YT_INTEL_DATA_DIR"] = str(normalized_data_dir)
    cfg = load_config(env_override)
    store = TokenStore.from_config(cfg)

    preloaded_creds: OAuthClientCredentials | None = None
    if client_secret_path is not None:
        preloaded_creds = parse_google_client_secret_json(client_secret_path)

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
                expiry_str = bundle.expires_at_utc.strftime("%Y-%m-%d %H:%M UTC")
                if yes:
                    print_fn(
                        f"Already signed in to YouTube ({backend}, expires {expiry_str}); "
                        "keeping existing credentials."
                    )
                    return bundle
                reply = input_fn(
                    f"Already signed in to YouTube ({backend}, expires {expiry_str}). "
                    "Sign in again? [y/N]: "
                ).strip()
                if reply.lower() not in {"y", "yes"}:
                    return bundle

    if preloaded_creds is not None:
        creds = preloaded_creds
        assert client_secret_path is not None
        print_fn(f"Using Google OAuth file: {client_secret_path.expanduser()}")
    else:
        creds = prompt_oauth_credentials(
            yes=yes,
            input_fn=input_fn,
            secret_fn=secret_fn,
            print_fn=print_fn,
            downloads_dir=downloads_dir,
        )

    def _cli_browser_opener(url: str) -> None:
        if no_browser:
            print_fn("Open this URL in any browser to sign in with Google:")
            print_fn(f"  {url}")
            return
        try:
            opened = effective_browser_opener(url)
        except Exception as exc:
            print_fn(f"Could not open browser automatically ({exc}).")
            print_fn("Open this URL in any browser to sign in with Google:")
            print_fn(f"  {url}")
            return
        if opened is False:
            print_fn("Could not detect a desktop browser window.")
            print_fn("Open this URL in any browser to sign in with Google:")
            print_fn(f"  {url}")

    if no_browser:
        print_fn("Starting local Google sign in listener (--no-browser)...")
    else:
        print_fn("Opening Google sign in in your browser...")

    bundle = effective_login_fn(
        store,
        client_id=creds.client_id,
        client_secret=creds.client_secret,
        scopes=scopes,
        browser_opener=_cli_browser_opener,
    )
    print_fn(f"YouTube login saved securely at {store.tokens_path}")
    return bundle


def configure_mcp_hosts(
    *,
    targets: Sequence[McpHostTarget] | None = None,
    hosts: Sequence[str] | None = None,
    no_configure: bool = False,
    provider_mode: str = "live",
    data_dir: Path | None = None,
    server_name: str = "yt-intel",
    no_browser: bool = False,
    yes: bool = False,
    python_executable: str | None = None,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
    which_fn: Callable[[str], str | None] | None = None,
) -> list[Path]:
    """Configure selected MCP hosts, or print manual config snippets without editing."""
    effective_which = shutil.which if which_fn is None else which_fn
    cleaned_name = _validate_server_name(server_name)
    validated_provider = _validate_provider_mode(provider_mode)
    normalized_data_dir = _normalize_data_dir(data_dir) if data_dir is not None else None
    parsed_hosts = parse_host_targets(hosts) if hosts is not None else None

    if no_configure or parsed_hosts == ["none"]:
        reason = (
            "Automatic MCP config file updates disabled (--no-configure / --print-config)."
            if no_configure
            else "Skipping automatic MCP config file edits (--host none)."
        )
        print_fn("")
        print_fn(reason)
        print_manual_config_instructions(
            python_executable=python_executable,
            provider_mode=validated_provider,
            data_dir=normalized_data_dir,
            server_name=cleaned_name,
            no_browser=no_browser,
            print_fn=print_fn,
        )
        return []

    candidates = list(targets) if targets is not None else detect_mcp_hosts()
    detected = [target for target in candidates if target.detected]
    pool = detected if detected else candidates

    selected: list[McpHostTarget] = []
    if parsed_hosts is not None:
        selected = resolve_host_targets(candidates, parsed_hosts)
    elif yes:
        selected = detected
        if not detected:
            print_fn("")
            print_fn("No supported AI apps detected automatically; skipping config edits.")
    else:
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
            written_path = upsert_mcp_config(
                target,
                server_name=cleaned_name,
                python_executable=python_executable,
                provider_mode=validated_provider,
                data_dir=normalized_data_dir,
                no_browser=no_browser,
            )
            written.append(written_path)
            print_fn(f"Updated {target.label}: {written_path}")
        except ValueError as exc:
            print_fn(f"Skipped {target.label}: {exc}")

    if not written:
        print_manual_config_instructions(
            python_executable=python_executable,
            provider_mode=validated_provider,
            data_dir=normalized_data_dir,
            server_name=cleaned_name,
            no_browser=no_browser,
            print_fn=print_fn,
        )
        return written

    exe = python_executable if python_executable is not None else sys.executable
    claude_cmd, gemini_cmd = _cli_registration_commands(
        server_name=cleaned_name,
        python_executable=exe,
        provider_mode=validated_provider,
        data_dir=normalized_data_dir,
        no_browser=no_browser,
    )
    if effective_which("claude") is not None:
        print_fn("")
        print_fn(f"Claude Code CLI detected. To register there too, run:\n  {claude_cmd}")
    if effective_which("gemini") is not None:
        print_fn(f"Gemini CLI detected. To register there too, run:\n  {gemini_cmd}")
    return written


def run_setup_wizard(
    *,
    readonly: bool = False,
    data_dir: Path | None = None,
    hosts: Sequence[str] | None = None,
    no_configure: bool = False,
    skip_login: bool = False,
    provider_mode: str = "live",
    client_secret_path: Path | None = None,
    server_name: str = "yt-intel",
    no_browser: bool = False,
    yes: bool = False,
    python_executable: str | None = None,
    input_fn: Callable[[str], str] = input,
    secret_fn: Callable[[str], str] = getpass.getpass,
    print_fn: Callable[[str], None] = print,
    downloads_dir: Path | None = None,
    login_fn: Callable[..., TokenBundle] | None = None,
    browser_opener: Callable[[str], Any] | None = None,
    targets: Sequence[McpHostTarget] | None = None,
    which_fn: Callable[[str], str | None] | None = None,
) -> int:
    """Run the setup wizard (Google OAuth login and/or MCP host configuration)."""
    cleaned_name = _validate_server_name(server_name)
    validated_provider = _validate_provider_mode(provider_mode)
    normalized_data_dir = _normalize_data_dir(data_dir) if data_dir is not None else None
    parsed_hosts = parse_host_targets(hosts) if hosts is not None else None

    print_fn("=== YouTube Intelligence MCP Setup ===")
    print_fn("")
    print_fn("[Step 1/2] Sign in with Google / YouTube")
    if skip_login:
        print_fn("Skipping Google OAuth login (--skip-login).")
    else:
        run_login_flow(
            readonly=readonly,
            data_dir=normalized_data_dir,
            client_secret_path=client_secret_path,
            no_browser=no_browser,
            yes=yes,
            input_fn=input_fn,
            secret_fn=secret_fn,
            print_fn=print_fn,
            downloads_dir=downloads_dir,
            login_fn=login_fn,
            browser_opener=browser_opener,
        )

    print_fn("")
    print_fn("[Step 2/2] Connect your AI app")
    written = configure_mcp_hosts(
        targets=targets,
        hosts=parsed_hosts,
        no_configure=no_configure,
        provider_mode=validated_provider,
        data_dir=normalized_data_dir,
        server_name=cleaned_name,
        no_browser=no_browser,
        yes=yes,
        python_executable=python_executable,
        input_fn=input_fn,
        print_fn=print_fn,
        which_fn=which_fn,
    )
    print_fn("")
    if written:
        print_fn(f"Setup complete. Restart or refresh your AI app to start using {cleaned_name}.")
    else:
        print_fn("Setup complete. Add the configuration above to your MCP client to get started.")
    return 0


def run_logout_command(
    *,
    data_dir: Path | None = None,
    print_fn: Callable[[str], None] = print,
) -> int:
    """Revoke stored OAuth credentials and purge personal local cache."""
    env_override: dict[str, str] = {"YT_INTEL_PROVIDER": "live"}
    if data_dir is not None:
        env_override["YT_INTEL_DATA_DIR"] = str(_normalize_data_dir(data_dir))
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
        "--host",
        action="append",
        default=None,
        metavar="TARGETS",
        help=(
            "Target MCP host(s), repeatable or comma-separated: "
            "antigravity, claude-desktop, cursor, vscode, all, none."
        ),
    )
    setup_cmd.add_argument(
        "--no-configure",
        "--print-config",
        dest="no_configure",
        action="store_true",
        help=(
            "Never edit AI app config files; print ready-to-paste JSON, CLI commands, "
            "Python interpreter path, and data directory path instead."
        ),
    )
    setup_cmd.add_argument(
        "--skip-login",
        action="store_true",
        help="Skip Google OAuth login (useful when updating configs or configuring fixture mode).",
    )
    setup_cmd.add_argument(
        "--readonly",
        action="store_true",
        help="Request read only YouTube access instead of read plus playlist creation.",
    )
    setup_cmd.add_argument(
        "--provider",
        choices=VALID_PROVIDER_MODES,
        default="live",
        help="Set YT_INTEL_PROVIDER in generated or written MCP configs (default: live).",
    )
    setup_cmd.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Store OAuth tokens and SQLite state in a custom directory.",
    )
    setup_cmd.add_argument(
        "--client-secret",
        type=Path,
        default=None,
        help="Path to downloaded Google Desktop client_secret_*.json (non-interactive).",
    )
    setup_cmd.add_argument(
        "--server-name",
        default="yt-intel",
        help="MCP server key name in host configs and snippets (default: yt-intel).",
    )
    setup_cmd.add_argument(
        "--no-browser",
        action="store_true",
        help=(
            "Set YT_INTEL_NO_BROWSER=1 in MCP server config and avoid launching a browser; "
            "prints Google login URL directly."
        ),
    )
    setup_cmd.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Accept defaults automatically (newest Downloads OAuth JSON and detected hosts).",
    )

    login_cmd = sub.add_parser("login", help="Sign in or refresh your Google OAuth token.")
    login_cmd.add_argument(
        "--readonly",
        action="store_true",
        help="Request read only YouTube access instead of read plus playlist creation.",
    )
    login_cmd.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Store OAuth tokens in a custom directory.",
    )
    login_cmd.add_argument(
        "--client-secret",
        type=Path,
        default=None,
        help="Path to downloaded Google Desktop client_secret_*.json (non-interactive).",
    )
    login_cmd.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open a browser automatically; print the Google sign in URL instead.",
    )
    login_cmd.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Accept defaults automatically (use newest client_secret_*.json in Downloads).",
    )

    logout_cmd = sub.add_parser(
        "logout", help="Revoke stored OAuth tokens and wipe local personal cache."
    )
    logout_cmd.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Custom data directory containing tokens and SQLite cache.",
    )
    return parser


def run_cli_command(args: Sequence[str]) -> int:
    """Execute explicit CLI setup, login, logout, or help subcommands."""
    parser = _build_parser()
    parsed = parser.parse_args(list(args))

    try:
        if parsed.command == "setup":
            return run_setup_wizard(
                readonly=bool(parsed.readonly),
                data_dir=parsed.data_dir,
                hosts=parse_host_targets(parsed.host) if parsed.host is not None else None,
                no_configure=bool(parsed.no_configure),
                skip_login=bool(parsed.skip_login),
                provider_mode=str(parsed.provider),
                client_secret_path=parsed.client_secret,
                server_name=str(parsed.server_name),
                no_browser=bool(parsed.no_browser),
                yes=bool(parsed.yes),
            )
        if parsed.command == "login":
            run_login_flow(
                readonly=bool(parsed.readonly),
                data_dir=parsed.data_dir,
                client_secret_path=parsed.client_secret,
                no_browser=bool(parsed.no_browser),
                yes=bool(parsed.yes),
                confirm_relogin_when_valid=False,
            )
            return 0
        if parsed.command == "logout":
            return run_logout_command(data_dir=parsed.data_dir)
    except (ValueError, KeyboardInterrupt) as exc:
        print(f"Setup stopped: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 0
