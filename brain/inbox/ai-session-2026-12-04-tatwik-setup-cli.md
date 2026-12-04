---
title: AI Session 2026-12-04 Setup CLI Customization Flags and Manual Setup Docs
type: ai-session
status: inbox
authors:
  - Molleti Tatwik Sai
created: 2026-12-04
updated: 2026-12-04
tags:
  - ai-session
  - setup
  - cli
  - documentation
requirements:
  - NFR-9
  - NFR-6
  - SE-5
  - SB-1
issues:
  - "#114"
prs:
  - "#115"
sources:
  - "Final_SRS_Submission.pdf (version 1.0, checked 2026-12-04)"
  - "README.md (checked 2026-12-04)"
  - "src/yt_intel_mcp/setup_wizard.py (checked 2026-12-04)"
---

# AI Session: Setup CLI Customization Flags and Manual MCP Setup Docs (`2026-12-04`)

## Summary of Work Performed
1. Extended `src/yt_intel_mcp/setup_wizard.py` (`NFR-9`) with scriptable CLI flags (`--host`, `--no-configure` / `--print-config`, `--skip-login`, `--readonly`, `--provider`, `--data-dir`, `--client-secret`, `--server-name`, `--no-browser`, and `-y` / `--yes`) and compatible `login` / `logout` options while keeping interactive defaults unchanged.
2. Updated `setup.ps1` and `setup.sh` to support `--help` / `-h` cleanly without unnecessary installs when `.venv` is absent, and normalized comma separated array values forwarded through PowerShell.
3. Updated `README.md` with a **Setup Flags and Custom Modes** table and a non collapsed **Manual Setup for Any MCP Compatible AI Client** walkthrough covering standard `mcpServers` JSON, VS Code `servers` JSON (`type: stdio`), and `claude mcp add` / `gemini mcp add` snippets.
4. Expanded `tests/unit/test_setup_wizard.py` to 16 unit tests covering every CLI option, non interactive flag path, and manual snippet output without touching user home configurations or secrets (`NFR-6`).

## Verification Status
- Verified `ruff check .`, `ruff format --check .`, strict `mypy src`, `pytest -m "not live" --cov=yt_intel_mcp --cov-fail-under=85` (`512 passed, 1 deselected`, `91.94%` coverage), `scripts/validate_skills.py`, `scripts/validate_brain.py`, `scripts/generate_tool_reference.py --check`, and `scripts/local_check.py` (all PASS).
- Tracked under Issue `#114` and PR `#115` on branch `tatwik/task-114-setup-cli-flags`.

## Related Notes
- [[brain/index|Second Brain Index]]
- [[brain/log|Activity Log]]
- [[brain/inbox/ai-session-2026-12-04-tatwik-live-fixes|AI Session 2026-12-04 Live Fixes and User Setup]]
- [[brain/projects/stage-4-review|Stage 4 Review]]
