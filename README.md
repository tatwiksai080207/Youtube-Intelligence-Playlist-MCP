# YouTube Video Intelligence MCP Server (`yt-intel-mcp`)

Local Model Context Protocol server for YouTube discovery, engagement analytics, and constrained playlist curation built for IIIT Bangalore Software Engineering Lab (Team Whatsup).

The server communicates with MCP hosts over standard input and output streams (`stdio`), ranks candidates strictly using objective video and channel metadata (never view counts, like counts, or subscriber counts), tracks daily YouTube Data API budgets locally in SQLite, and requires trusted human approval through a separate channel before writing any playlist to a user account.

## Project Team

* **Madire Shiva Reddy** (`BT2024218`, `@Shiva0025`)
* **Molleti Tatwik Sai** (`BT2024200`, `@tatwiksai080207`)
* **Mohammed Farhan** (`BT2024140`, `@farhan4599`)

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

## Quick Offline Verification

Run the server and complete local test suite in fixture mode using zero live YouTube quota:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
YT_INTEL_PROVIDER=fixture pytest -m "not live" --cov=yt_intel_mcp --cov-fail-under=85
python scripts/validate_skills.py
python scripts/validate_brain.py
python scripts/local_check.py
```
