# Defect and Regression Log (`TQ-8`)

- **Task:** `MF-06`
- **Owner:** Mohammed Farhan (`@farhan4599`)
- **Reviewer:** Madire Shiva Reddy (`@Shiva0025`)
- **GitHub Issue:** `#36`
- **GitHub PR:** `#37`
- **Requirements:** `TQ-8`, `SE-5`, `NFR-10`, `SB-1`

## 1. Defect Handling Protocol (`TQ-8`)

Whenever a real defect is discovered during integration testing, system testing, host compatibility verification (`TS-15`), CI runs, or manual usage:

1. Never bury a real defect fix inside an unrelated feature Pull Request.
2. Open a dedicated GitHub Issue labelled `type:defect`, `stage:<n>`, and `req:<ID>` using `.github/ISSUE_TEMPLATE/defect.md`.
3. Create a fix branch named `<member>/fix-<issue#>-<short-slug>` from an up to date `main`.
4. Add a dedicated regression test (verified to fail before the fix and pass after the fix).
5. Record the defect below with real GitHub Issue and PR numbers, root cause, affected requirement, and exact regression test identifier.
6. Merge via Pull Request (`Closes #<issue#>`) after CI passes and at least one teammate approves.

## 2. Recorded Defects

| Defect ID / Issue | Date Found | Stage | Found By | Affected Req(s) | Root Cause Summary | Fix Branch & PR | Regression Test (`TQ-8`) | Status |
|---|---|---|---|---|---|---|---|---|
| *(None logged in Stage 1 or Stage 2)* | — | — | — | — | — | — | — | — |
| *(None logged in Stage 3 audit — MF-17)* | 2026-11-28 | Stage 3 | Mohammed Farhan | TQ-8, SDLC | Audit of all 28 Stage 3 tasks (PRs #41 through #95) confirmed clean fixture-based testing and zero reported defect issues at Stage 3 close | — | Verified in PR CI suite | CLOSED |
| `#110` (Coherence Audit Defect) | 2026-12-02 | Stage 4 Coherence Audit | Madire Shiva Reddy & Molleti Tatwik Sai | FR-2.1, SE-7, NFR-9, TQ-8 | `get_similar_channels` (`TS-11`, PR `#101`) merged after `server.py` (`SR-15`) and `docs/user/guide.md` (`TS-16`) without runtime registration or smoke count update; `SR-17` developer docs (`PR #95`), `docs/testing/test-plan.md`, `docs/testing/ci-results.md`, and `stage-3-review.md` contained drifted test/module names, nonexistent error codes/env vars, and nonexistent SQLite tables | `tatwik/fix-coherence-and-report`, `PR #111` | `tests/unit/test_smoke.py`, `tests/unit/test_import_lint.py`, `tests/system/test_harness.py`, `tests/unit/test_tool_reference.py` | FIX IN PR `#111` (Issue `#110`) |

*(Note: Historical Stage 1/2 Windows backslash mismatch in `tests/unit/test_validators.py` noted in `docs/testing/skill-evals.md` and `docs/testing/test-plan.md` has been resolved via `.as_posix()` path normalization; all `50/50` parameterized cases in `test_validators.py` now pass natively on both Windows and Linux.)*

## 3. Defect Entry Template (`TQ-8`)

Copy and fill this block for every new defect entry alongside adding a row to Section 2:

```markdown
### Defect `#<issue-number>` — `<Short Defect Title>`
- **Date Found:** `YYYY-MM-DD`
- **Stage / Found By:** `Stage <1|2|3|4>` / `<Member Full Name>`
- **Affected Requirements & Invariants:** `<FR/NFR/SK/TQ IDs>`, `<INV-xx>`
- **Reproduction:** `<Minimal steps or failing command>`
- **Root Cause:** `<Concise technical explanation>`
- **Fix Branch / PR:** `<member>/fix-<issue#>-<short-slug>` | `PR #<pr-number>`
- **Regression Test:** `<tests/.../test_file.py::test_function_name>` (verified failing before fix, passing after fix)
```
