# YouTube Video Intelligence MCP Server (`yt-intel-mcp`)

## 1. Cover and Summary

**Team Whatsup** — Madire Shiva Reddy (`BT2024218`, `@Shiva0025`), Molleti Tatwik Sai (`BT2024200`, `@tatwiksai080207`), Mohammed Farhan (`BT2024140`, `@farhan4599`) | Software Engineering Lab, Semester 5, IIIT Bangalore | Baseline: `Final_SRS_Submission.pdf` (v1.0) | Repository: `https://github.com/tatwiksai080207/Youtube-Intelligence-Playlist-MCP`

Standard YouTube feeds optimize for clicks and watch time rather than focused study playlists. `yt-intel-mcp` is a deterministic local MCP server over `stdio` connecting desktop AI hosts (such as Antigravity, Claude Desktop, Claude Code, Cursor, or VS Code) to the official YouTube Data API v3. It ranks videos and channels strictly using objective metadata (`title`, `tags`, `description`, `category_id`, `duration_seconds`, topics, `defaultAudioLanguage`), never requests popularity counts, tracks daily API budgets in SQLite, stores OAuth tokens encrypted locally, and gates playlist writes behind out of band human confirmation.

---

## 2. Scope and Functional Requirement Status

SRS Section 1.2 exclusions remain enforced across code and schemas: no scraping or unofficial APIs, no watch history access, no downloading or audio or visual analysis, no editing or deleting existing playlists, and no extra Google Cloud projects.

| ID | Area | Status | Notes and Repository Evidence |
|---|---|---|---|
| `FR-1` | Similar videos (`get_video_details`, `get_similar_videos`) | **Done** | Strict ID validation, chapter parsing, TF IDF cosine scoring with missing field redistribution, MMR diversity, zero popularity counts (`similarity/videos.py`, `ST_FR1`, `UT_SIM`, `NT_VID`). |
| `FR-2` | Similar channels (`get_similar_channels`) | **Done** | Resolves `UC...`, `@handle`, and URLs (`G-01`: `INVALID_ARGUMENT`); ranks topic, keyword, and upload metadata (`similarity/channels.py`, `ST_FR2`); upload 404 fix logged under Issue `#112`. |
| `FR-3` | Personalized recommendations (`get_recommendations`) | **Done** | Exponential 90 day half life profile over likes, subscriptions, and playlists (`0.5` neutral weight for undated or `first_observed` items) with library exclusions (`analysis/profile.py`, `ST_FR3`, `NT_SIG`). |
| `FR-4` | Engagement analytics (`analyze_engagement`, `youtube://user/context`) | **Done** | Computes duration buckets (`<4m`, `4m to 20m`, `>20m`), period comparisons with zero baseline and 5 event guards, and aggregate only responses (`analysis/engagement.py`, `ST_FR4`, `SEC_PII`). |
| `FR-5` | Constrained playlist curation (`draft_curated_playlist`, `create_curated_playlist`) | **Done** | Exact knapsack solver inside `[T * (1 - tol), T]`, `defaultAudioLanguage` checks, 10m immutable drafts, MCP elicitation or `127.0.0.1` approval tokens, stale checks, `COMPLETE` / `PARTIAL` reporting (`playlist/`, `confirmation/`, `ST_FR5_CONFIRM`). |
| `FR-6` | Dual quota management (`get_quota_status`, `youtube://metrics/quota`) | **Done** | WAL SQLite ledger tracking `10,000` units/day and `100` `search.list` calls/day with midnight PT resets, preflight rejection, and TTL caching (`store.py`, `quota/ledger.py`, `cache.py`, `QT_1..3`). |
| `FR-7` | OAuth authorization (`get_auth_status`) | **Partial** | PKCE (`youtube.readonly`), separate write consent (`youtube.force-ssl`), channel guard (`CHANNEL_REQUIRED`), OS keyring or `AES-256-GCM` storage verified via mocks and local Antigravity testing; CI has no live OAuth secrets (`auth/`, `SEC_OAUTH`). |
| `FR-8` | Provider interface and fixtures (`YouTubeProvider`) | **Partial** | `FixtureYouTubeProvider`, `LiveYouTubeProvider`, scrubber, and AST import checks pass; `.github/workflows/live.yml` skips without `YOUTUBE_API_KEY` secret in GitHub Actions (`provider/`, `test_import_lint.py`). |
| `SK-1..5` | Agent Skills (`video-to-playlist`, `local-check`, `brain-*`) | **Done** | All 5 skills pass `validate_skills.py`, `local_check.py`, and recorded evals (`docs/testing/skill-evals.md`). |
| `NFR-9` | MCP host compatibility | **Partial** | Verified over `stdio` via Python `ClientSession`, `local_check.py`, and live Antigravity testing (`setup_wizard.py` cross platform setup CLI added in `#112`–`#114`); local `claude.exe` was unauthenticated and `gemini` `0.70.0` deprecated upstream. |

---

## 3. Architecture and Key Design Decisions

All safety, quota, and ranking invariants live in deterministic server code rather than LLM prompts:

```text
MCP Client / Host (LLM + Agent Skills)
        |  JSON-RPC 2.0 over stdio
        v
MCPServer Handlers & Draft 2020-12 Schemas (src/yt_intel_mcp/tools/, schemas/)
        |
        +--> Validation & Sanitisation (validation/, sanitize.py)
        +--> Domain Engines (similarity/, analysis/, playlist/, confirmation/)
        +--> QuotaGuard & WAL SQLite (quota/ledger.py, store.py)
        +--> TokenStore (OS keyring / AES-256-GCM tokens.enc)
        v
CachedYouTubeProvider (cache.py) --> <<Protocol>> YouTubeProvider (provider/base.py)
                                          |                    |
                                          v                    v
                             FixtureYouTubeProvider    LiveYouTubeProvider
                               (tests/fixtures/)     (YouTube Data API v3)
```

Domain modules import only the `YouTubeProvider` protocol (`SE-6`); `tests/unit/test_import_lint.py` enforces via AST checks that only `provider/live.py` and `auth/oauth.py` import HTTP libraries, enabling full offline execution under `YT_INTEL_PROVIDER=fixture` with zero upstream LLM calls or popularity statistics (`_FORBIDDEN_CACHE_KEYS`).

| ADR | Key Decision | Rationale and Alternatives Rejected |
|---|---|---|
| `ADR-0001` | Python 3.11+, official `mcp` SDK (`stdio`), `src/yt_intel_mcp/schemas/` (`D-02`, `C-02`) | Kept Python CI continuity over Node.js; placed schemas inside package for clean `hatchling` wheel bundling without `mcp` naming risk. |
| `ADR-0002` | Async `YouTubeProvider`, direct HTTPS via `urllib`, sync `QuotaGuard`, 17 frozen errors | Rejected `google-api-python-client` because dynamic discovery and implicit retries conflict with zero retry writes. |
| `ADR-0003` | Sublinear TF IDF cosine (`0.35/0.25/0.20/0.10/0.10` videos; `0.25/0.20/0.55` channels), MMR | Replaced heavy neural embeddings so 150 candidates score well under 150 ms locally without model dependencies. |
| `ADR-0004` | Dual confirmation (MCP `elicitation` or `127.0.0.1` page), server bound tokens, 9 write steps (`G-02`) | `create_curated_playlist` accepts `draft_id` only (`additionalProperties: false`); chat text cannot confirm or bypass stale/scope checks. |
| `ADR-0005` | Hybrid branch and bound plus bucketed DP solver, paired workflow preflight (`G-03`) | Guarantees exact integer seconds inside `[T * (1 - tol), T]` under 500 ms for 200 candidates without DP rounding drift. |
| `ADR-0006` | OS keyring or `AES-256-GCM` token file separate from WAL SQLite DB | Keeps OAuth secrets out of SQLite; purges personal cache and `first_observed` on revoke while retaining `quota_ledger`. |
| `ADR-0007` | 90 day decay, fixed `0.5` weight for undated/`first_observed` (`G-05`, `G-06`), 5 event guard | Avoids treating old undated likes as fresh `1.0` events or dividing by zero in period comparisons. |

---

## 4. Testing and Quality of Code Generated with AI

CI (`.github/workflows/ci.yml`) runs Gitleaks secret scanning, `ruff check .`, `ruff format --check .`, `mypy src`, `pytest -m "not live" --cov=yt_intel_mcp --cov-fail-under=85`, `validate_skills.py`, `validate_brain.py`, and `generate_tool_reference.py --check` on every PR with zero live quota.

The offline suite achieves **91.94%** combined statement and branch coverage (**512 passed**, 1 deselected live smoke test across `6,379` statements and `1,966` branches), spanning unit tests (`TQ-1`), fixture vs mock live integration (`TQ-2`), `stdio` MCP client harnesses with elicitation toggling (`TQ-3`), adversarial input/quota/auth/stale draft suites (`TQ-4`, `TQ-6`), token encryption and NFKC/bidi security checks (`SEC_OAUTH`, `SEC_PII`, `NFR-6`), and latency benchmarks (`NFR-1`).

Assessing AI generated code quality, strict frozen contracts (`dataclasses`, JSON Schemas, `ErrorCode` enums) and static checks kept core modules (`constraints.py`, `solver.py`, `ledger.py`, `tokens.py`) tight and well typed. However, incremental PRs expanded the package to `55` source files with verbose helper layers, and component tests initially masked missing server wiring and stale docs until end to end checks caught them.

---

## 5. Agent Skills and Second Brain Usage

Five Agent Skills under `skills/` are validated by `scripts/validate_skills.py` and cite `status: distilled` Second Brain notes (`SB-3`):
1. `brain-ingest` (`SK-3`): Standardizes `brain/inbox/` notes and `ai-session` logs with valid SRS IDs and 4 column `brain/log.md` entries.
2. `brain-refine` (`SK-4`): Consolidated duplicate OAuth notes, promoted Stage 1 research into `distilled` PARA folders, and repaired wikilinks.
3. `brain-query` (`SK-5`): Grounds architecture drafting in `distilled` notes and refuses unsupported claims (`SE-QRY-04`).
4. `local-check` (`SK-2`): Runs `scripts/local_check.py` (wheel build, fixture tests, `stdio` handshake, read fetch) with zero live quota.
5. `video-to-playlist` (`SK-1`): Guides hosts through metadata labeled summarization, similarity search, constrained drafting, and trusted creation under `600` units.

The Obsidian PARA vault (`brain/`) spans `inbox/`, `projects/`, `areas/`, `resources/`, and `archive/`. While PARA prevented early design mistakes by grounding ADRs in API research (such as upload timestamps and desktop OAuth limits), generating mandatory `ai-session` files for routine Stage 3 PRs eventually became repetitive compliance overhead.

---

## 6. AI Assisted Development

Antigravity and Codex accelerated repetitive boilerplate (9 JSON Schemas, bidi sanitization suites, PKCE cryptography, encrypted token replacement, and MCP `ClientSession` harnesses) once contracts were locked. Five failures stood out where AI outputs were wrong:

1. **Fabricated API rules (`SR-02`, `MF-03`):** Research notes invented a 600 unit reserve, a 7 day category TTL, and exposing approval HMACs to the LLM.
2. **Broken contract defaults (`SR-04`, PR `#26`):** Generated code defaulted `QuotaConfig.search_unit_cost` to `100`, dropped `ChannelMeta.keywords` and `duration_weight`, and omitted `get_channel_by_handle`.
3. **False PEP 420 claim (`ADR-0001`, PR `#22`):** The AI argued `src/mcp/schemas/` would shadow the `mcp` SDK under PEP 420.
4. **Hallucinated developer docs (`SR-17`, PR `#95`):** Generated guides cited nonexistent `AppConfig.from_env()`, bogus env vars/errors, and a fake `oauth_tokens` SQLite table contradicting `ADR-0006`.
5. **Unwired server tool (`TS-11` vs `SR-15`):** `get_similar_channels` passed standalone tests while remaining absent from `server.py` until Issue `#110` fixed startup registration and added live count assertions.

**Clear Instance of Human Need:** In `PR #22`, Mohammed Farhan ran a minimal local import test proving `mcp/__init__.py` prevents PEP 420 shadowing, replacing the bogus rationale with the real `hatchling` packaging reason. In `PR #26`, Molleti Tatwik Sai manually recomputed the `NFR-2` workflow budget (`958 > 600` units) to catch the wrong `search_unit_cost = 100` default before downstream tasks relied on it.

---

## 7. Team Process

Team Whatsup split the 54 baseline roadmap tasks evenly (`18` each) across Issues `#1`–`#108` (plus post release Issues `#110`, `#112`, `#114`), short lived branches, peer reviewed PRs, Decision Register logs, and a November 28 demo rehearsal:

* **Molleti Tatwik Sai (`tatwiksai080207`):** Governance (`AGENTS.md`, templates), Second Brain alignment (`TS-01`, `brain-ingest`/`refine`), similarity, profiles, recommendations, engagement analytics, user/setup UX, host compatibility, Stage 1/4 reviews.
* **Madire Shiva Reddy (`Shiva0025`):** Contracts (`SR-04`, `ADR-0001`/`0002`/`0006`), SQLite store, quota ledger, TTL cache, fixture/live providers, OAuth PKCE & token store, `server.py` wiring, `brain-query`, live workflow CI, `v1.0.0` release audit.
* **Mohammed Farhan (`farhan4599`):** CI/Gitleaks gates, standalone validators, sanitization, `ADR-0004`/`0005`, knapsack solver, language filters, elicitation and `127.0.0.1` confirmation, playlist writer, `SK-1`/`SK-2`, test/defect plans, Stage 3 audit.

| Member | Stage 1–4 Tasks | Stage 1–4 PRs | Peer Reviews | Commits (Total / Code) | Lines Changed (`--no-merges`) |
|---|---|---|---|---|---|
| Madire Shiva Reddy | `18 / 18` (`SR-01`..`18`) | 18 | 24 | `60 / 41` | `+15,708 / -1,142` |
| Molleti Tatwik Sai | `18 / 18` (`TS-00`..`17`) | 18 | 25 | `78 / 58` | `+11,104 / -630` |
| Mohammed Farhan | `18 / 18` (`MF-01`..`18`) | 18 | 24 | `49 / 30` | `+11,961 / -344` |
| **Total** | **54 / 54** | **54** | **73** | **187 / 129** | **`+38,773 / -2,116`** |

*(Post release fixes and setup enhancements followed under Issues `#110`, `#112`, and `#114`.)* Technical disagreements were resolved explicitly in PR reviews and `docs/plan/development-plan.md`, including locking `G-01` Option A (`INVALID_ARGUMENT` over a new error code) and enforcing YouTube playlist ownership timestamp semantics in `PR #14`.

---

## 8. Challenges

* **Technical Challenges:** YouTube omits watch history and rating timestamps on `videos.list?myRating=like`, requiring `first_observed` tracking without inflating weights (`ADR-0007`). Enforcing exact second knapsack bounds in `<500 ms` required pairing bucketed DP with local refinement. Windows environment differences exposed missing `tzdata` and `cryptography` packaging, `WindowsApps` Python alias traps, and `.as_posix()` test path mismatches.
* **Team and Coordination Challenges:** Shared index/log tables caused merge conflicts until immediate PR back link commits became standard. Five early Stage 1 commits landed before branch protection, `TS-11` merged without `server.py` registration (`#110`), and shared CI YouTube secrets remained unprovisioned.
* **AI Challenges:** Plausible AI prose repeatedly hid factual bugs across research notes, architecture tables, and config defaults, making line by line verification essential alongside automated coverage checks.

---

## 9. Learnings and Individual Reflections

Our central lesson is that AI tools multiply both strong contracts and weak verification: frozen schemas and AST gates held across dozens of PRs, while unchecked prose and isolated tests still let doc drift and missing server wiring slip through.

* **Madire Shiva Reddy (`BT2024218`):** Building the provider boundary, quota ledger, and token store reinforced that reliability depends on accounting for failure paths (`BEGIN IMMEDIATE` quota charges on errors, zero write retries) and verifying generated documentation against real symbols (`SR-17`).
* **Molleti Tatwik Sai (`BT2024200`):** Implementing objective similarity, temporal profiling, live setup workflows, and coherence audits taught me how easily missing provenance metadata skews analytics and why integration checks must test the live server entrypoint directly.
* **Mohammed Farhan (`BT2024140`):** Designing sanitization, constrained optimization, and out of band confirmation proved why security invariants cannot live in prompts and why plausible technical claims (`PR #22` PEP 420) must be tested with minimal experiments.

---

## 10. Limitations and Future Work

* **Live CI Automation:** `.github/workflows/live.yml` skips until a scoped `YOUTUBE_API_KEY` secret is provisioned; Google Cloud Testing mode still requires manual OAuth refresh every 7 days.
* **In Memory Draft State:** `DraftStore` (10m TTL) and `ConfirmationTokenStore` reside in process memory, so restarting `stdio` clears unconfirmed drafts; persisting them in SQLite would enable crash recovery.
* **Single User Local Scope:** `yt-intel-mcp` targets local `stdio` and `127.0.0.1` loopback callbacks; remote multi tenant hosting would need streamable HTTP transport and session isolation.
* **Lexical Similarity Only:** Sparse TF IDF over objective metadata avoids embeddings and transcripts per `SRS Section 1.2`, which lowers recall on synonym rich queries and could be extended with a local offline embedding model.
