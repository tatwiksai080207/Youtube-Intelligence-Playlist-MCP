"""Unit tests for the setup, login, logout, and MCP host configuration wizard."""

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
    parse_host_targets,
    prompt_oauth_credentials,
    run_cli_command,
    run_login_flow,
    run_logout_command,
    run_setup_wizard,
    upsert_mcp_config,
)


def _write_installed_secret(path: Path, cid: str = "cid-123", secret: str = "sec-456") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"installed": {"client_id": cid, "client_secret": secret}}),
        encoding="utf-8",
    )
    return path


def _make_targets(tmp_path: Path, *, detected_keys: set[str] | None = None) -> list[McpHostTarget]:
    detected = detected_keys or set()
    return [
        McpHostTarget(
            key="antigravity",
            label="Antigravity",
            config_path=tmp_path / "antigravity" / "mcp_config.json",
            detected="antigravity" in detected,
        ),
        McpHostTarget(
            key="claude-desktop",
            label="Claude Desktop",
            config_path=tmp_path / "claude" / "claude_desktop_config.json",
            detected="claude-desktop" in detected,
        ),
        McpHostTarget(
            key="cursor",
            label="Cursor",
            config_path=tmp_path / "cursor" / "mcp.json",
            detected="cursor" in detected,
        ),
        McpHostTarget(
            key="vscode",
            label="VS Code",
            config_path=tmp_path / "vscode" / "mcp.json",
            detected="vscode" in detected,
            root_key="servers",
            include_type_stdio=True,
        ),
    ]


def _make_fake_login(
    captured_calls: list[dict[str, Any]],
    *,
    auth_url: str = "https://accounts.google.com/o/oauth2/v2/auth?state=test-state",
) -> Any:
    def _fake_login(
        store: TokenStore,
        *,
        client_id: str,
        client_secret: str | None = None,
        scopes: tuple[str, ...],
        browser_opener: Any = None,
    ) -> TokenBundle:
        if browser_opener is not None:
            browser_opener(auth_url)
        captured_calls.append(
            {
                "client_id": client_id,
                "secret": client_secret,
                "scopes": scopes,
                "tokens_path": store.tokens_path,
            }
        )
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

    return _fake_login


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


def test_parse_host_targets_validation() -> None:
    assert parse_host_targets(None) is None
    assert parse_host_targets(["antigravity"]) == ["antigravity"]
    assert parse_host_targets(["antigravity, cursor", "cursor", "vscode"]) == [
        "antigravity",
        "cursor",
        "vscode",
    ]
    assert parse_host_targets(["ALL"]) == ["all"]
    assert parse_host_targets(["none"]) == ["none"]

    with pytest.raises(ValueError, match="Unsupported --host target"):
        parse_host_targets(["unknown-app"])
    with pytest.raises(ValueError, match="cannot be combined"):
        parse_host_targets(["none", "cursor"])
    with pytest.raises(ValueError, match="Specify at least one"):
        parse_host_targets([" , "])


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

    # 4. Direct --client-secret skips prompts completely.
    explicit = _write_installed_secret(tmp_path / "explicit.json", cid="exp-id", secret="exp-sec")
    creds_explicit = prompt_oauth_credentials(
        client_secret_path=explicit,
        input_fn=lambda _p: pytest.fail("Should not prompt when client_secret_path is given"),
        secret_fn=lambda _p: pytest.fail("Should not prompt for secret"),
        print_fn=lambda _m: None,
        downloads_dir=empty_dl,
    )
    assert creds_explicit == OAuthClientCredentials(client_id="exp-id", client_secret="exp-sec")

    # 5. --yes uses newest Downloads file without prompting.
    creds_yes = prompt_oauth_credentials(
        yes=True,
        input_fn=lambda _p: pytest.fail("Should not prompt when yes=True"),
        secret_fn=lambda _p: pytest.fail("Should not prompt for secret"),
        print_fn=lambda _m: None,
        downloads_dir=dl_dir,
    )
    assert creds_yes.client_id == "auto-id"

    # 6. --yes fails cleanly when Downloads has no client_secret file.
    with pytest.raises(ValueError, match="Pass --client-secret"):
        prompt_oauth_credentials(yes=True, downloads_dir=empty_dl, print_fn=lambda _m: None)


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


def test_upsert_mcp_config_preserves_existing_servers_and_supports_custom_env(
    tmp_path: Path,
) -> None:
    cfg_file = tmp_path / ".gemini" / "config" / "mcp_config.json"
    cfg_file.parent.mkdir(parents=True)
    cfg_file.write_text(
        json.dumps({"mcpServers": {"github": {"command": "gh", "args": ["mcp"]}}}),
        encoding="utf-8",
    )
    custom_data = tmp_path / "custom-data"

    target = McpHostTarget(
        key="antigravity",
        label="Antigravity",
        config_path=cfg_file,
        detected=True,
    )
    upsert_mcp_config(
        target,
        server_name="my-yt",
        python_executable="/venv/bin/python",
        provider_mode="fixture",
        data_dir=custom_data,
        no_browser=True,
    )
    parsed = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert parsed["mcpServers"]["github"] == {"command": "gh", "args": ["mcp"]}
    assert parsed["mcpServers"]["my-yt"] == {
        "command": "/venv/bin/python",
        "args": ["-m", "yt_intel_mcp"],
        "env": {
            "YT_INTEL_PROVIDER": "fixture",
            "YT_INTEL_DATA_DIR": str(custom_data),
            "YT_INTEL_NO_BROWSER": "1",
        },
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
    fake_login = _make_fake_login(captured_calls)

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
        login_fn=fake_login,
        targets=[target],
        which_fn=lambda _cmd: None,
    )
    assert exit_code == 0
    assert captured_calls[0]["scopes"] == (YOUTUBE_READONLY_SCOPE, YOUTUBE_FORCE_SSL_SCOPE)
    written = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert written["mcpServers"]["yt-intel"]["env"] == {
        "YT_INTEL_PROVIDER": "live",
        "YT_INTEL_DATA_DIR": str(data_dir),
    }
    assert any("Setup complete" in m for m in messages)

    # Re-running login with valid token keeps existing credentials when user chooses N.
    re_bundle = run_login_flow(
        data_dir=data_dir,
        input_fn=lambda _p: "n",
        print_fn=lambda _m: None,
        downloads_dir=dl_dir,
        login_fn=fake_login,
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
    assert not target.config_path.exists()
    joined = "\n".join(out)
    assert '"command": "/py"' in joined
    assert "mcpServers" in joined
    assert '"servers"' in joined
    assert '"type": "stdio"' in joined
    assert "claude mcp add" in joined
    assert "gemini mcp add" in joined


def test_host_filtering_single_multiple_all_and_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    targets = _make_targets(tmp_path, detected_keys={"antigravity"})
    monkeypatch.setattr("yt_intel_mcp.setup_wizard.detect_mcp_hosts", lambda: targets)
    monkeypatch.setattr("yt_intel_mcp.setup_wizard.shutil.which", lambda _cmd: None)

    # Single host (--host cursor)
    assert run_cli_command(["setup", "--skip-login", "--host", "cursor"]) == 0
    assert targets[2].config_path.is_file()
    assert not targets[0].config_path.exists()
    assert not targets[1].config_path.exists()
    assert not targets[3].config_path.exists()

    # Multiple hosts via repeatable --host and comma-separated values
    targets_multi = _make_targets(tmp_path / "multi")
    monkeypatch.setattr("yt_intel_mcp.setup_wizard.detect_mcp_hosts", lambda: targets_multi)
    assert (
        run_cli_command(
            [
                "setup",
                "--skip-login",
                "--host",
                "antigravity,vscode",
                "--host",
                "claude-desktop",
            ]
        )
        == 0
    )
    assert targets_multi[0].config_path.is_file()
    assert targets_multi[1].config_path.is_file()
    assert not targets_multi[2].config_path.exists()
    assert targets_multi[3].config_path.is_file()

    # --host all configures all 4 targets
    targets_all = _make_targets(tmp_path / "all", detected_keys={"antigravity"})
    monkeypatch.setattr("yt_intel_mcp.setup_wizard.detect_mcp_hosts", lambda: targets_all)
    assert run_cli_command(["setup", "--skip-login", "--host", "all"]) == 0
    assert all(target.config_path.is_file() for target in targets_all)

    # --host none writes zero files and prints manual instructions + paths
    targets_none = _make_targets(tmp_path / "none", detected_keys={"antigravity", "cursor"})
    monkeypatch.setattr("yt_intel_mcp.setup_wizard.detect_mcp_hosts", lambda: targets_none)
    none_msgs: list[str] = []
    written = configure_mcp_hosts(
        targets=targets_none,
        hosts=["none"],
        python_executable="/custom/python",
        data_dir=tmp_path / "custom-dir",
        print_fn=none_msgs.append,
    )
    assert written == []
    assert all(not target.config_path.exists() for target in targets_none)
    none_text = "\n".join(none_msgs)
    assert "/custom/python" in none_text
    assert str(tmp_path / "custom-dir") in none_text
    assert "mcpServers" in none_text
    assert '"servers"' in none_text
    assert "claude mcp add" in none_text
    assert "gemini mcp add" in none_text


def test_no_configure_and_print_config_never_write_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    targets = _make_targets(tmp_path, detected_keys={"antigravity", "claude-desktop", "cursor"})
    monkeypatch.setattr("yt_intel_mcp.setup_wizard.detect_mcp_hosts", lambda: targets)
    monkeypatch.setattr("yt_intel_mcp.auth.token_store.load_system_keyring", lambda: None)

    secret_file = _write_installed_secret(tmp_path / "client_secret_cli.json", cid="cid-nc")
    data_dir = tmp_path / "state"
    captured_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "yt_intel_mcp.setup_wizard.login_with_pkce", _make_fake_login(captured_calls)
    )

    for idx, flag in enumerate(("--no-configure", "--print-config")):
        run_data_dir = data_dir / f"run-{idx}"
        assert (
            run_cli_command(
                [
                    "setup",
                    flag,
                    "--client-secret",
                    str(secret_file),
                    "--data-dir",
                    str(run_data_dir),
                    "--server-name",
                    "yt-custom",
                    "--provider",
                    "fixture",
                    "--no-browser",
                ]
            )
            == 0
        )
        out = capsys.readouterr().out
        assert all(not target.config_path.exists() for target in targets)
        assert '"yt-custom"' in out
        assert '"YT_INTEL_PROVIDER": "fixture"' in out
        assert "YT_INTEL_DATA_DIR" in out
        assert '"YT_INTEL_NO_BROWSER": "1"' in out
        assert str(run_data_dir) in out
        assert "mcpServers" in out
        assert '"servers"' in out
        assert "claude mcp add --transport stdio yt-custom" in out
        assert "gemini mcp add" in out

    assert len(captured_calls) == 2


def test_skip_login_provider_fixture_server_name_data_dir_and_no_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    targets = _make_targets(tmp_path, detected_keys={"antigravity", "vscode"})
    custom_data = tmp_path / "custom data dir"

    monkeypatch.setattr("yt_intel_mcp.setup_wizard.detect_mcp_hosts", lambda: targets)
    monkeypatch.setattr(
        "yt_intel_mcp.setup_wizard.login_with_pkce",
        lambda *a, **k: pytest.fail("login_with_pkce must not run when --skip-login is set"),
    )

    rc = run_cli_command(
        [
            "setup",
            "--skip-login",
            "--host",
            "antigravity,vscode",
            "--provider",
            "fixture",
            "--data-dir",
            str(custom_data),
            "--server-name",
            "lab-yt",
            "--no-browser",
        ]
    )
    assert rc == 0

    anti = json.loads(targets[0].config_path.read_text(encoding="utf-8"))
    assert anti["mcpServers"]["lab-yt"]["env"] == {
        "YT_INTEL_PROVIDER": "fixture",
        "YT_INTEL_DATA_DIR": str(custom_data),
        "YT_INTEL_NO_BROWSER": "1",
    }

    vs = json.loads(targets[3].config_path.read_text(encoding="utf-8"))
    assert vs["servers"]["lab-yt"]["type"] == "stdio"
    assert vs["servers"]["lab-yt"]["env"] == {
        "YT_INTEL_PROVIDER": "fixture",
        "YT_INTEL_DATA_DIR": str(custom_data),
        "YT_INTEL_NO_BROWSER": "1",
    }


def test_no_browser_and_browser_failure_print_auth_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret_file = _write_installed_secret(tmp_path / "client_secret_nb.json")
    data_dir = tmp_path / "data"
    monkeypatch.setattr("yt_intel_mcp.auth.token_store.load_system_keyring", lambda: None)

    captured: list[dict[str, Any]] = []
    opened_urls: list[str] = []
    printed: list[str] = []
    fake_url = "https://accounts.google.com/o/oauth2/v2/auth?client_id=test-nb"

    # With no_browser=True, browser_opener is NOT called, and auth URL IS printed clearly.
    run_login_flow(
        data_dir=data_dir,
        client_secret_path=secret_file,
        no_browser=True,
        print_fn=printed.append,
        login_fn=_make_fake_login(captured, auth_url=fake_url),
        browser_opener=lambda url: opened_urls.append(url) or True,
        confirm_relogin_when_valid=False,
    )
    assert opened_urls == []
    assert any(fake_url in msg for msg in printed)

    # Without no_browser, if browser launcher returns False (headless), auth URL is printed.
    headless_msgs: list[str] = []
    run_login_flow(
        data_dir=data_dir,
        client_secret_path=secret_file,
        no_browser=False,
        print_fn=headless_msgs.append,
        login_fn=_make_fake_login(captured, auth_url=fake_url),
        browser_opener=lambda _url: False,
        confirm_relogin_when_valid=False,
    )
    assert any(fake_url in msg for msg in headless_msgs)


def test_yes_flag_non_interactive_setup_and_detected_hosts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dl_dir = tmp_path / "Downloads"
    _write_installed_secret(dl_dir / "client_secret_yes.json", cid="cid-yes", secret="sec-yes")
    data_dir = tmp_path / "data"
    targets = _make_targets(tmp_path, detected_keys={"antigravity", "cursor"})
    captured: list[dict[str, Any]] = []

    monkeypatch.setattr("yt_intel_mcp.auth.token_store.load_system_keyring", lambda: None)
    monkeypatch.setattr("yt_intel_mcp.setup_wizard.detect_mcp_hosts", lambda: targets)

    # First run with --yes picks newest Downloads file + writes detected hosts without prompting.
    rc = run_setup_wizard(
        data_dir=data_dir,
        yes=True,
        downloads_dir=dl_dir,
        targets=targets,
        input_fn=lambda _p: pytest.fail("Should never prompt when --yes is set"),
        secret_fn=lambda _p: pytest.fail("Should never prompt for secret when --yes is set"),
        print_fn=lambda _m: None,
        login_fn=_make_fake_login(captured),
        which_fn=lambda _cmd: None,
    )
    assert rc == 0
    assert len(captured) == 1
    assert targets[0].config_path.is_file()
    assert not targets[1].config_path.exists()
    assert targets[2].config_path.is_file()
    assert not targets[3].config_path.exists()

    # Second run with --yes when token is already valid skips re-login prompt too.
    rc_again = run_setup_wizard(
        data_dir=data_dir,
        yes=True,
        downloads_dir=dl_dir,
        targets=targets,
        input_fn=lambda _p: pytest.fail("Should not prompt for relogin when --yes is set"),
        print_fn=lambda _m: None,
        login_fn=_make_fake_login(captured),
        which_fn=lambda _cmd: None,
    )
    assert rc_again == 0
    assert len(captured) == 1

    # When 0 hosts are detected, --yes skips writes safely without prompting.
    undetected_targets = _make_targets(tmp_path / "empty-hosts", detected_keys=set())
    written_none = configure_mcp_hosts(
        targets=undetected_targets,
        yes=True,
        input_fn=lambda _p: pytest.fail("Should not prompt when --yes is set"),
        print_fn=lambda _m: None,
    )
    assert written_none == []
    assert all(not target.config_path.exists() for target in undetected_targets)


def test_login_and_logout_cli_flags_and_error_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret_file = _write_installed_secret(tmp_path / "client_secret_log.json", cid="cid-login")
    data_dir = tmp_path / "login-data"
    captured: list[dict[str, Any]] = []

    monkeypatch.setattr("yt_intel_mcp.auth.token_store.load_system_keyring", lambda: None)
    monkeypatch.setattr("yt_intel_mcp.setup_wizard.login_with_pkce", _make_fake_login(captured))
    monkeypatch.setattr("yt_intel_mcp.setup_wizard.webbrowser.open", lambda _url: False)

    assert (
        run_cli_command(
            [
                "login",
                "--readonly",
                "--data-dir",
                str(data_dir),
                "--client-secret",
                str(secret_file),
                "--no-browser",
                "-y",
            ]
        )
        == 0
    )
    assert len(captured) == 1
    assert captured[0]["client_id"] == "cid-login"
    assert captured[0]["scopes"] == (YOUTUBE_READONLY_SCOPE,)
    assert captured[0]["tokens_path"] == data_dir / "tokens.enc"

    assert run_cli_command(["logout", "--data-dir", str(data_dir)]) == 0
    assert not (data_dir / "tokens.enc").exists()

    # Invalid host combination and empty server-name return exit code 1 cleanly.
    assert run_cli_command(["setup", "--skip-login", "--host", "none,cursor"]) == 1
    assert run_cli_command(["setup", "--skip-login", "--server-name", "   "]) == 1


def test_cli_dispatch_help_and_setup_from_main(monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_cli_command([]) == 0
    called: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "yt_intel_mcp.setup_wizard.run_setup_wizard",
        lambda **kwargs: called.append(kwargs) or 0,
    )
    with pytest.raises(SystemExit) as exc_info:
        entry.main(["setup", "--readonly", "--skip-login", "--server-name", "custom-yt"])
    assert exc_info.value.code == 0
    assert called == [
        {
            "readonly": True,
            "data_dir": None,
            "hosts": None,
            "no_configure": False,
            "skip_login": True,
            "provider_mode": "live",
            "client_secret_path": None,
            "server_name": "custom-yt",
            "no_browser": False,
            "yes": False,
        }
    ]
