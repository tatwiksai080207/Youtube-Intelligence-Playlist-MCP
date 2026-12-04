# Testing Plan, Execution Results, and Skill Evaluations (`yt-intel-mcp`)

This index consolidates all testing specifications, CI execution snapshots, Agent Skill evaluations, and host compatibility records for `yt-intel-mcp`.

## Testing Artifact Map

* **Master Test Plan, SRS Test ID Mapping, and Performance Protocol:** [`docs/testing/test-plan.md`](testing/test-plan.md)
* **CI Runs, Coverage Breakdown, and Latest Verification Snapshot:** [`docs/testing/ci-results.md`](testing/ci-results.md)
* **Agent Skill Evaluations (`SK-1` through `SK-5`):** [`docs/testing/skill-evals.md`](testing/skill-evals.md)
* **MCP Host Compatibility Record (`NFR-9`):** [`docs/testing/host-compatibility.md`](testing/host-compatibility.md)
* **Developer Test Runner and Fixture Rules:** [`docs/developer/testing.md`](developer/testing.md) and [`docs/developer/fixtures.md`](developer/fixtures.md)

## Test Suite Inventory (`513` Collected Tests Under `tests/`, `512` Non Live + `1` Opt In Live)

All offline suites execute against scrubbed public and synthetic fixtures (`YT_INTEL_PROVIDER=fixture`) with zero live YouTube quota:

| Suite Folder | Test Count | Purpose and SRS Coverage |
|---|---|---|
| `tests/unit/` | 312 | Domain math, schemas, contracts, validators, `local_check.py`, `video-to-playlist` checks, server smoke, `setup_wizard.py` CLI, AST import boundary (`TQ-1`) |
| `tests/integration/` | 30 | Fixture provider, mocked live provider retries/error mapping, SQLite TTL cache, playlist writer partial failure recovery (`TQ-2`; includes `1` opt in `-m live` test) |
| `tests/system/` | 37 | End to end MCP `ClientSession` flows over memory streams and `stdio` covering `FR-1` through `FR-5`, candidate 404 resilience (`#112`), and trusted confirmation fallback (`TQ-3`) |
| `tests/negative/` | 94 | Invalid IDs, unavailable videos, conflicting audio language, altered/expired/reused/stale confirmations, upstream quota exhaustion, OAuth errors (`TQ-4`) |
| `tests/security/` | 33 | PKCE, OS keyring / `AES-256-GCM` storage, revoke purge, scrubbed fixtures, NFKC/bidi metadata sanitization (`SEC_OAUTH`, `SEC_PII`, `NFR-6`) |
| `tests/quota/` | 5 | Dual budget preflight blocking across read and write workflows (`QT_1`..`QT_3`, `TQ-6`) |
| `tests/perf/` | 2 | Local scoring (`<= 150 ms` for 150 candidates) and playlist selection (`<= 500 ms` for 200 candidates) benchmarks (`NFR-1`) |
