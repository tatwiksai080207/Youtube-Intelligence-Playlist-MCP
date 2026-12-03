# Defect Log and Issue Tracking (`yt-intel-mcp`)

Defect tracking follows requirement `TQ-8` (`MF-06`) and enforces a strict rule: every real bug discovered in code, integration, host compatibility, or documentation receives a tracked GitHub Issue (`type:defect`), a defect log entry, and automated regression assertions verified to pass after the fix.

* **Full Defect Log and Regression Matrix:** [`docs/testing/defect-log.md`](testing/defect-log.md)
* **GitHub Issues Tracker:** `https://github.com/tatwiksai080207/Youtube-Intelligence-Playlist-MCP/issues`

## Summary of Tracked Items

* **Stage 1 to Stage 3 Audit (`MF-17`, Issue `#96`, PR `#97`):** Review of PRs `#41` through `#95` completed cleanly against fixture suites; design gap decisions such as `G-01` were resolved transparently through [`Issue #28`](https://github.com/tatwiksai080207/Youtube-Intelligence-Playlist-MCP/issues/28) (`type:decision`, closed in `TS-11`).
* **Stage 4 Pre Submission Coherence Audit (`2026-12-02`, Issue `#110`):** Caught missing runtime registration of `get_similar_channels` in `src/yt_intel_mcp/server.py`, stale developer documentation in `docs/developer/` and `scripts/generate_tool_reference.py` (`SR-17`), and drifted test file paths in `docs/testing/`. Fixes and regression assertions (`test_smoke.py`, `test_import_lint.py`, `test_harness.py`, `test_tool_reference.py`) are tracked under [`Issue #110`](https://github.com/tatwiksai080207/Youtube-Intelligence-Playlist-MCP/issues/110) and [`docs/testing/defect-log.md`](testing/defect-log.md).
