# YouTube Video Intelligence MCP Server (`yt-intel-mcp`)

Local Model Context Protocol server for YouTube discovery, engagement analytics, and constrained playlist curation built for IIIT Bangalore Software Engineering Lab (Team Whatsup).

The server communicates with MCP hosts over standard input and output streams (`stdio`), ranks candidates strictly using objective video and channel metadata (never view counts, like counts, or subscriber counts), tracks daily YouTube Data API budgets locally in SQLite, and requires trusted human approval through a separate channel before writing any playlist to a user account.

## Project Team

* **Madire Shiva Reddy** (`BT2024218`, `@Shiva0025`)
* **Molleti Tatwik Sai** (`BT2024200`, `@tatwiksai080207`)
* **Mohammed Farhan** (`BT2024140`, `@farhan4599`)

---

## Quick Setup for Live YouTube Use

Most users only need **two things** installed on their computer before starting:

1. **Python `3.11` or newer:** [Download Python](https://www.python.org/downloads/) *(On Windows, check **Add python.exe to PATH** before clicking Install Now.)*
2. **One AI app on your computer with MCP support:** [Antigravity](https://antigravity.google/download), [Claude Desktop](https://claude.ai/download), [Cursor](https://www.cursor.com/), [VS Code](https://code.visualstudio.com/), [Claude Code](https://claude-code.mintlify.site/docs/overview), or [Gemini CLI](https://github.com/google-gemini/gemini-cli).
   *(No **YouTube API Key** is needed. Live YouTube access uses a free Google Desktop sign in file created in Step 1 below.)*

---

### Step 1: Download Your Google Sign In File (Once, ~2 Minutes)

Google requires each live user's own OAuth approval so your YouTube reads and playlists stay under your own account and Testing allowlist.

1. Open [Google Cloud Console](https://console.cloud.google.com/) and sign in with your Google account.
2. Select an existing project at the top, or click **New Project** and create one *(team coursework contributors: reuse the shared project per [`AGENTS.md`](AGENTS.md) instead of creating extra projects)*.
3. Open **APIs & Services -> Library**, search **YouTube Data API v3**, and click **Enable**.
4. Open **APIs & Services -> OAuth consent screen** *(or **Google Auth platform**)*:
   * Set User Type to **External** and leave Publishing status as **Testing** *(no Google review needed)*.
   * Under **Audience** (or **Test users**), click **+ Add users**, enter your Gmail address, and click **Save**.
   * Under **Data Access** (or **Scopes**), add `https://www.googleapis.com/auth/youtube.readonly` and `https://www.googleapis.com/auth/youtube.force-ssl`, then click **Save**.
5. Open **APIs & Services -> Credentials** (or **Clients**) -> **+ Create Credentials -> OAuth client ID**:
   * Set **Application type** to **`Desktop app`**.
   * Click **Create**, then click **Download JSON**. Leave the `client_secret_....json` file inside your **`Downloads`** folder.

---

### Step 2: Run the One Command Installer and Setup Wizard

Download this project either by clicking **Code -> Download ZIP** on GitHub and extracting the folder (Git is not required), or by running:

```bash
git clone https://github.com/tatwiksai080207/Youtube-Intelligence-Playlist-MCP.git
```

Open **PowerShell** (Windows) or **Terminal** (macOS / Linux) inside the `Youtube-Intelligence-Playlist-MCP` folder and run **one command**:

* **Windows (PowerShell):**

  ```powershell
  powershell -ExecutionPolicy Bypass -File .\setup.ps1
  ```

* **macOS / Linux (Terminal):**

  ```bash
  bash setup.sh
  ```

**What this script handles automatically:**
1. Creates an isolated `.venv` environment and installs `yt-intel-mcp`.
2. Finds the newest `client_secret_*.json` in your `Downloads` folder (just press **`Enter`** to confirm).
3. Opens Google Sign In in your browser and saves encrypted OAuth tokens locally inside `~/.yt-intel-mcp` (never inside the repository).
4. Detects **Antigravity**, **Claude Desktop**, **Cursor**, or **VS Code** on your PC and adds `yt-intel` cleanly in **live** mode without overwriting your other tools.

*(Want read only access without playlist creation? Pass `--readonly` at the end of the setup command.)*

---

### Step 3: Restart Your AI App and Start Asking Questions

1. **Antigravity:** Open chat **`...` (Additional Options) -> MCP Servers -> Refresh** (or press **`Ctrl+Shift+P` -> `Developer: Reload Window`**), then click **`+`** to start a **New Conversation**.
2. **Claude Desktop / Cursor / VS Code:** Fully quit and reopen the app (or click **Start** inside `.vscode/mcp.json`).

Try any of these prompts right away:

* **Find similar videos without popularity bias:**
  > Using `yt-intel`, summarize `https://www.youtube.com/watch?v=kqtD5dpn9C8` and find 5 similar videos.
* **Discover similar channels:**
  > Using `yt-intel`, find 3 channels similar to `@3blue1brown` without using subscriber counts.
* **Recommendations and viewing analytics from your account:**
  > Using `yt-intel`, give me 5 video recommendations and analyze my engagement over the last 90 days.
* **Build and save a real private playlist:**
  > Using `yt-intel` (`draft_curated_playlist` then `create_curated_playlist`), curate a ~60 minute beginner Python playlist around `https://www.youtube.com/watch?v=kqtD5dpn9C8` and save it. *(Inside the repo workspace you can also say: follow `skills/video-to-playlist/SKILL.md`.)*
  * When playlist creation triggers, either confirm inside your AI app dialog or use the local `127.0.0.1` confirmation page that opens automatically in Chrome/Edge (click **`Approve Playlist Creation`** or **`Decline`** within 120 seconds).

---

## Everyday Commands and Troubleshooting

Run these single line helpers from inside your `Youtube-Intelligence-Playlist-MCP` folder:

| Task | Windows (PowerShell) | macOS / Linux |
|---|---|---|
| Refresh expired Google login (needed every 7 days in Testing mode) | `.\.venv\Scripts\python.exe -m yt_intel_mcp login` | `.venv/bin/python -m yt_intel_mcp login` |
| Reconfigure detected AI apps | `.\.venv\Scripts\python.exe -m yt_intel_mcp setup` | `.venv/bin/python -m yt_intel_mcp setup` |
| Sign out and wipe saved tokens and personal cache | `.\.venv\Scripts\python.exe -m yt_intel_mcp logout` | `.venv/bin/python -m yt_intel_mcp logout` |

* **What about browser based AI websites (`chatgpt.com`, `gemini.google.com`, `claude.ai`)?** Pure cloud websites running inside a browser cannot launch a local Python process on your computer or open local `127.0.0.1` approval pages (`SRS Section 3.3`). Use one of the desktop AI apps above on your computer, or launch **MCP Inspector** ([requires Node.js](https://nodejs.org/)) to interact with all 9 tools in your browser on localhost:
  ```bash
  # Windows: npx @modelcontextprotocol/inspector -e YT_INTEL_PROVIDER=live -- .\.venv\Scripts\python.exe -m yt_intel_mcp
  npx @modelcontextprotocol/inspector -e YT_INTEL_PROVIDER=live -- ./.venv/bin/python -m yt_intel_mcp
  ```
* **Playlist creation appears to wait without a popup:** Look at your Windows taskbar or browser window; `yt-intel-mcp` opens a `127.0.0.1` approval page in your default browser and waits 120 seconds when the AI client lacks interactive dialog support.
* **`AUTH_REAUTHORIZATION_REQUIRED` error:** Google Cloud Testing mode expires refresh tokens after 7 days; run the `login` command in the table above to sign in again cleanly.

<details>
<summary>Manual Configuration Reference and Environment Variables (for custom MCP hosts)</summary>

### Manual JSON Config (`mcpServers`)

If your MCP host was not updated automatically, point it to your virtual environment Python interpreter (on Windows inside JSON use double backslashes `\\`):

```json
{
  "mcpServers": {
    "yt-intel": {
      "command": "<PATH_TO_VENV_PYTHON>",
      "args": ["-m", "yt_intel_mcp"],
      "env": {
        "YT_INTEL_PROVIDER": "live"
      }
    }
  }
}
```

For **VS Code** (`.vscode/mcp.json`), use `"servers"` as the root key and add `"type": "stdio"` inside the `yt-intel` object. For **Claude Code CLI**, run `claude mcp add --transport stdio yt-intel --env YT_INTEL_PROVIDER=live -- "<PATH_TO_VENV_PYTHON>" -m yt_intel_mcp`. For **Gemini CLI**, run `gemini mcp add --scope user --transport stdio --trust -e YT_INTEL_PROVIDER=live yt-intel "<PATH_TO_VENV_PYTHON>" -m yt_intel_mcp`.

### Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `YT_INTEL_PROVIDER` | `fixture` | `live` for real YouTube Data API v3 or `fixture` for zero quota scrubbed test fixtures |
| `YT_INTEL_DATA_DIR` | `~/.yt-intel-mcp` | Directory storing SQLite (`yt_intel.db`), encrypted fallback `tokens.enc`, and `.token_key` |
| `YT_INTEL_FIXTURE_DIR` | `tests/fixtures` | Fixture JSON folder used when `YT_INTEL_PROVIDER=fixture` |
| `YT_INTEL_QUOTA_DAILY_UNITS` | `10000` | Daily unit limit resetting at midnight `America/Los_Angeles` |
| `YT_INTEL_QUOTA_DAILY_SEARCHES` | `100` | Daily `search.list` call limit resetting at midnight `America/Los_Angeles` |
| `YT_INTEL_SEARCH_UNIT_COST` | `0` | Optional per search unit deduction (`0` or `100`) |
| `YT_INTEL_NO_BROWSER` | unset | Set to `1`, `true`, or `yes` in headless environments to log the confirmation URL to `stderr` instead of opening a browser window |

</details>

---

## Key Repository Entry Points

* **Final Project Report:** [`docs/report.md`](docs/report.md)
* **Software Requirements Specification:** [`Final_SRS_Submission.pdf`](Final_SRS_Submission.pdf)
* **Agent Rules and Boundaries:** [`AGENTS.md`](AGENTS.md)
* **Design Documentation and UML/ER Diagrams:** [`docs/design.md`](docs/design.md) indexing [`docs/architecture/overview.md`](docs/architecture/overview.md), [`docs/architecture/analysis.md`](docs/architecture/analysis.md), [`docs/architecture/playlist.md`](docs/architecture/playlist.md)
* **Architecture Decision Records (`ADR-0001` to `ADR-0007`):** [`docs/adr/`](docs/adr/)
* **Development Plan and Decision Register:** [`docs/plan/development-plan.md`](docs/plan/development-plan.md)
* **Traceability Matrix:** [`docs/traceability.md`](docs/traceability.md)
* **Second Brain Knowledge Vault:** [`brain/index.md`](brain/index.md) and [`brain/log.md`](brain/log.md)
* **Agent Skills (flat `skills/<name>/SKILL.md` layout per SRS Section 4.9 and `agentskills.io`):** [`skills/video-to-playlist/SKILL.md`](skills/video-to-playlist/SKILL.md), [`skills/local-check/SKILL.md`](skills/local-check/SKILL.md), [`skills/brain-ingest/SKILL.md`](skills/brain-ingest/SKILL.md), [`skills/brain-refine/SKILL.md`](skills/brain-refine/SKILL.md), [`skills/brain-query/SKILL.md`](skills/brain-query/SKILL.md)
* **Testing Plan, Results, and Skill Evals:** [`docs/testing.md`](docs/testing.md) indexing [`docs/testing/test-plan.md`](docs/testing/test-plan.md), [`docs/testing/ci-results.md`](docs/testing/ci-results.md), [`docs/testing/skill-evals.md`](docs/testing/skill-evals.md), [`docs/testing/host-compatibility.md`](docs/testing/host-compatibility.md)
* **Defect Log and GitHub Issues:** [`docs/defects.md`](docs/defects.md) and [`docs/testing/defect-log.md`](docs/testing/defect-log.md)
* **User and Developer Guides:** [`docs/user/guide.md`](docs/user/guide.md), [`docs/developer/setup.md`](docs/developer/setup.md), [`docs/developer/architecture.md`](docs/developer/architecture.md), [`docs/developer/tool-reference.md`](docs/developer/tool-reference.md)

## Quick Offline Verification (Developers)

Run the complete automated test and validation suite in offline `fixture` mode using zero live YouTube quota:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
YT_INTEL_PROVIDER=fixture pytest -m "not live" --cov=yt_intel_mcp --cov-fail-under=85
python scripts/validate_skills.py
python scripts/validate_brain.py
python scripts/generate_tool_reference.py --check
python scripts/local_check.py
```
