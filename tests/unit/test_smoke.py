"""SR-01 smoke tests: package imports and the stdio server answers MCP initialize."""

import sys
import webbrowser
from typing import Any

import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.server.mcpserver import MCPServer

import yt_intel_mcp
from yt_intel_mcp import __main__ as entry
from yt_intel_mcp.server import create_base_server, create_server


def test_package_exposes_version() -> None:
    assert yt_intel_mcp.__version__ == "0.1.0"
    assert yt_intel_mcp.SERVER_NAME == "yt-intel-mcp"


def test_create_server_has_identity() -> None:
    server = create_server()
    assert server.name == "yt-intel-mcp"
    assert server.version == yt_intel_mcp.__version__


def test_main_runs_server_over_stdio(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(MCPServer, "run", lambda self, transport="stdio": calls.append(transport))
    entry.main()
    assert calls == ["stdio"]


def test_default_browser_opener_respects_no_browser_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("YT_INTEL_NO_BROWSER", raising=False)
    opened: list[tuple[str, int]] = []
    monkeypatch.setattr(
        webbrowser,
        "open",
        lambda url, new=0: opened.append((url, new)) or True,
    )

    opener = entry._default_browser_opener()
    assert opener is not None
    opener("http://127.0.0.1:8123/confirm_abc")
    assert opened == [("http://127.0.0.1:8123/confirm_abc", 2)]

    monkeypatch.setenv("YT_INTEL_NO_BROWSER", "1")
    assert entry._default_browser_opener() is None


def test_main_wires_default_browser_opener(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict[str, Any]] = []

    class _DummyServer:
        def run(self, transport: str = "stdio") -> None:
            captured.append({"transport": transport})

    def _fake_create_server(**kwargs: Any) -> _DummyServer:
        captured.append(kwargs)
        return _DummyServer()

    monkeypatch.delenv("YT_INTEL_NO_BROWSER", raising=False)
    monkeypatch.setattr(entry, "create_server", _fake_create_server)
    entry.main()
    assert captured[0]["browser_opener"] is not None
    assert captured[1] == {"transport": "stdio"}

    captured.clear()
    monkeypatch.setenv("YT_INTEL_NO_BROWSER", "true")
    entry.main()
    assert captured[0]["browser_opener"] is None


@pytest.mark.anyio
async def test_create_base_server_has_no_tools_yet() -> None:
    assert await create_base_server().list_tools() == []
    assert await create_server(register_tools=False).list_tools() == []


@pytest.mark.anyio
async def test_server_registers_all_tools() -> None:
    server = create_server()
    tools = await server.list_tools()
    tool_names = {tool.name for tool in tools}
    assert tool_names == {
        "get_video_details",
        "get_similar_videos",
        "get_similar_channels",
        "get_recommendations",
        "analyze_engagement",
        "draft_curated_playlist",
        "create_curated_playlist",
        "get_quota_status",
        "get_auth_status",
    }


@pytest.mark.anyio
async def test_stdio_server_handles_initialize() -> None:
    """Launch `python -m yt_intel_mcp` as a subprocess and complete the handshake."""
    params = StdioServerParameters(command=sys.executable, args=["-m", "yt_intel_mcp"])
    async with (
        stdio_client(params) as (read, write),
        ClientSession(read, write) as session,
    ):
        result = await session.initialize()
        assert result.server_info.name == "yt-intel-mcp"
        assert result.server_info.version == yt_intel_mcp.__version__
        tools = await session.list_tools()
        assert len(tools.tools) == 9
