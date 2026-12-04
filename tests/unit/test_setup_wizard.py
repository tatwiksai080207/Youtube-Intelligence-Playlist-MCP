"""Unit tests for the interactive setup, login, logout, and MCP config wizard."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from yt_intel_mcp import __main__ as entry
from yt_intel_mcp.auth.token_store import (
    YOUTUBE_FORCE_SSL_SCOPE,
    YOUTUBE_READONLY_SCOPE,
    TokenBundle,
    TokenStore,
)
from yt_intel_mcp.setup_wizard import (
    McpHostTarget,
    OAuthClientCredentials,
    build_server_entry,
    configure_mcp_hosts,
    detect_mcp_hosts,
    find_downloaded_client_secrets,
    parse_google_client_secret_json,
    prompt_oauth_credentials,
    run_cli_command,
    run_login_flow,
    run_logout_command,
    run_setup_wizard,
    upsert_mcp_config,
)


def _write_installed_secret(path: Path, cid: str = "cid-123", secret: str = "sec-456") -> Path:
    path.write_text(
        json.dumps({"installed": {"client_id": cid, "client_secret": secret}}),
        encoding="utf-8",
    )
    return path


def test_parse_google_client_secret_json_variants(tmp_path: Path) -> None:
    good = _write_installed_secret(tmp_path / "client_secret_123.json")
    creds = parse_google_client_secret_json(good)
    assert creds == OAuthClientCredentials(client_id="cid-123", client_secret="sec-456")
    assert "sec-456" not in repr(creds)

    web = tmp_path / "web.json"
    web.write_text(json.dumps({"web": {"client_id": "a", "client_secret": "b"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="Desktop app"):
        parse_google_client_secret_json(web)

    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="Could not read JSON"):
        parse_google_client_secret_json(broken)

    missing_fields = tmp_path / "empty_installed.json"
    missing_fields.write_text(json.dumps({"installed": {"client_id": ""}}), encoding="utf-8")
    with pytest.raises(ValueError, match="missing 'client_id'"):
        parse_google_client_secret_json(missing_fields)

    with pytest.raises(ValueError, match="not found"):
        parse_google_client_secret_json(tmp_path / "nope.json")


def test_find_downloaded_client_secrets_newest_first(tmp_path: Path) -> None:
    older = _write_installed_secret(tmp_path / "client_secret_old.json", cid="old")
    newer = _write_installed_secret(tmp_path / "client_secret_new.json", cid="new")
    os.utime(older, (1000, 1000))
    os.utime(newer, (2000, 2000))
    (tmp_path / "unrelated.json").write_text("{}", encoding="utf-8")

    found = find_downloaded_client_secrets(downloads_dir=tmp_path)
    assert found == [newer, older]


def test_prompt_oauth_credentials_uses_downloaded_file_and_manual_fallback(tmp_path: Path) -> None:
    dl_dir = tmp_path / "Downloads"
    dl_dir.mkdir()
    _write_installed_secret(dl_dir / "client_secret_auto.json", cid="auto-id", secret="auto-sec")

    # 1. Press Enter accepts newest file in Downloads.
    creds_auto = prompt_oauth_credentials(
        input_fn=lambda _p: "",
        secret_fn=lambda _p: "",
        print_fn=lambda _m: None,
        downloads_dir=dl_dir,
    )
    assert creds_auto.client_id == "auto-id"

    # 2. Choosing M switches to manual ID/secret entry.
    prompts_iter = iter(["M", "manual-id"])
    creds_manual = prompt_oauth_credentials(
        input_fn=lambda _p: next(prompts_iter),
        secret_fn=lambda _p: "manual-sec",
        print_fn=lambda _m: None,
        downloads_dir=dl_dir,
    )
    assert creds_manual == OAuthClientCredentials(client_id="manual-id", client_secret="manual-sec")

    # 3. Quoted drag-and-drop path when Downloads is empty.
    custom = _write_installed_secret(tmp_path / "custom.json", cid="drag-id", secret="drag-sec")
    empty_dl = tmp_path / "EmptyDownloads"
    empty_dl.mkdir()
    creds_drag = prompt_oauth_credentials(
        input_fn=lambda _p: f'"{custom}"',
        secret_fn=lambda _p: "",
        print_fn=lambda _m: None,
        downloads_dir=empty_dl,
    )
    assert creds_drag.client_id == "drag-id"


def test_detect_mcp_hosts_cross_platform(tmp_path: Path) -> None:
    (tmp_path / ".gemini").mkdir()
    (tmp_path / "AppData" / "Roaming" / "Claude").mkdir(parents=True)
    (tmp_path / "repo" / ".vscode").mkdir(parents=True)

    win_hosts = {
        h.key: h
        for h in detect_mcp_hosts(
            home_dir=tmp_path,
            cwd=tmp_path / "repo",
            platform_name="win32",
            environ={"APPDATA": str(tmp_path / "AppData" / "Roaming")},
        )
    }
    assert win_hosts["antigravity"].detected is True
    assert win_hosts["claude-desktop"].detected is True
    assert win_hosts["cursor"].detected is False
    assert win_hosts["vscode"].detected is True
    assert win_hosts["vscode"].root_key == "servers"
    assert win_hosts["vscode"].include_type_stdio is True

    mac_hosts = {
        h.key: h
        for h in detect_mcp_hosts(home_dir=tmp_path, cwd=tmp_path / "repo", platform_name="darwin")
    }
    mac_path = mac_hosts["claude-desktop"].config_path.as_posix()
    assert "Library/Application Support/Claude" in mac_path


def test_upsert_mcp_config_preserves_existing_servers_and_supports_vscode(tmp_path: Path) -> None:
    cfg_file = tmp_path / ".gemini" / "config" / "mcp_config.json"
    cfg_file.parent.mkdir(parents=True)
    cfg_file.write_text(
        json.dumps({"mcpServers": {"github": {"command": "gh", "args": ["mcp"]}}}),
        encoding="utf-8",
    )

    target = McpHostTarget(
        key="antigravity",
        label="Antigravity",
        config_path=cfg_file,
        detected=True,
    )
    upsert_mcp_config(target, python_executable="/venv/bin/python")
    parsed = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert parsed["mcpServers"]["github"] == {"command": "gh", "args": ["mcp"]}
    assert parsed["mcpServers"]["yt-intel"] == {
        "command": "/venv/bin/python",
        "args": ["-m", "yt_intel_mcp"],
        "env": {"YT_INTEL_PROVIDER": "live"},
    }

    vs_target = McpHostTarget(
        key="vscode",
        label="VS Code",
        config_path=tmp_path / ".vscode" / "mcp.json",
        detected=True,
        root_key="servers",
        include_type_stdio=True,
    )
    upsert_mcp_config(vs_target, python_executable="/venv/bin/python")
    vs_parsed = json.loads(vs_target.config_path.read_text(encoding="utf-8"))
    assert vs_parsed["servers"]["yt-intel"] == build_server_entry(
        python_executable="/venv/bin/python",
        include_type_stdio=True,
    )


def test_upsert_mcp_config_refuses_corrupt_json(tmp_path: Path) -> None:
    broken = tmp_path / "mcp_config.json"
    broken.write_text("{invalid", encoding="utf-8")
    target = McpHostTarget(
        key="antigravity",
        label="Antigravity",
        config_path=broken,
        detected=True,
    )
    with pytest.raises(ValueError, match="not valid JSON"):
        upsert_mcp_config(target)


def test_run_setup_wizard_and_logout_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dl_dir = tmp_path / "Downloads"
    dl_dir.mkdir()
    _write_installed_secret(dl_dir / "client_secret_test.json", cid="cid-wizard", secret="sec-wiz")
    data_dir = tmp_path / "data"
    cfg_path = tmp_path / "antigravity" / "mcp_config.json"
    target = McpHostTarget(
        key="antigravity",
        label="Antigravity",
        config_path=cfg_path,
        detected=True,
    )

    captured_calls: list[dict[str, Any]] = []

    def _fake_login(
        store: TokenStore,
        *,
        client_id: str,
        client_secret: str | None = None,
        scopes: tuple[str, ...],
        browser_opener: Any = None,
    ) -> TokenBundle:
        del browser_opener
        captured_calls.append({"client_id": client_id, "secret": client_secret, "scopes": scopes})
        now = datetime.now(UTC)
        bundle = TokenBundle(
            access_token="tok-access",
            refresh_token="tok-refresh",
            scopes=scopes,
            expires_at_utc=now + timedelta(hours=1),
            issued_at_utc=now,
            channel_id="UC_WIZARD",
            has_channel=True,
        )
        store.save_bundle(bundle)
        return bundle

    # Force AES-256-GCM fallback in temp data_dir so CI never touches OS keyring.
    monkeypatch.setattr("yt_intel_mcp.auth.token_store.load_system_keyring", lambda: None)

    inputs = iter(["", "1"])
    messages: list[str] = []
    exit_code = run_setup_wizard(
        data_dir=data_dir,
        python_executable="C:/repo/.venv/Scripts/python.exe",
        input_fn=lambda _p: next(inputs),
        secret_fn=lambda _p: "",
        print_fn=messages.append,
        downloads_dir=dl_dir,
        login_fn=_fake_login,
        targets=[target],
        which_fn=lambda _cmd: None,
    )
    assert exit_code == 0
    assert captured_calls[0]["scopes"] == (YOUTUBE_READONLY_SCOPE, YOUTUBE_FORCE_SSL_SCOPE)
    written = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert written["mcpServers"]["yt-intel"]["env"] == {"YT_INTEL_PROVIDER": "live"}
    assert any("Setup complete" in m for m in messages)

    # Re-running login with valid token keeps existing credentials when user chooses N.
    re_bundle = run_login_flow(
        data_dir=data_dir,
        input_fn=lambda _p: "n",
        print_fn=lambda _m: None,
        downloads_dir=dl_dir,
        login_fn=_fake_login,
    )
    assert re_bundle.channel_id == "UC_WIZARD"
    assert len(captured_calls) == 1

    # Logout clears encrypted tokens cleanly.
    logout_msgs: list[str] = []
    assert run_logout_command(data_dir=data_dir, print_fn=logout_msgs.append) == 0
    assert any("encrypted_file_deleted=True" in m for m in logout_msgs)


def test_configure_mcp_hosts_skip_prints_json_and_cli_hints(tmp_path: Path) -> None:
    target = McpHostTarget(
        key="antigravity",
        label="Antigravity",
        config_path=tmp_path / "mcp_config.json",
        detected=False,
    )
    out: list[str] = []
    written = configure_mcp_hosts(
        targets=[target],
        python_executable="/py",
        input_fn=lambda _p: "S",
        print_fn=out.append,
        which_fn=lambda name: f"/bin/{name}",
    )
    assert written == []
    joined = "\n".join(out)
    assert '"command": "/py"' in joined
    assert "claude mcp add" in joined
    assert "gemini mcp add" in joined


def test_cli_dispatch_help_and_setup_from_main(monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_cli_command([]) == 0
    called: list[bool] = []
    monkeypatch.setattr(
        "yt_intel_mcp.setup_wizard.run_setup_wizard",
        lambda *, readonly=False: called.append(readonly) or 0,
    )
    with pytest.raises(SystemExit) as exc_info:
        entry.main(["setup", "--readonly"])
    assert exc_info.value.code == 0
    assert called == [True]
