# YouTube Video Intelligence MCP Server (`yt-intel-mcp`)

## 1. Cover and Summary

* **Course:** Software Engineering Lab, Semester 5, IIIT Bangalore
* **Team Name:** Team Whatsup
* **Members:** Madire Shiva Reddy (`BT2024218`, `@Shiva0025`), Molleti Tatwik Sai (`BT2024200`, `@tatwiksai080207`), Mohammed Farhan (`BT2024140`, `@farhan4599`)
* **Repository:** `https://github.com/tatwiksai080207/Youtube-Intelligence-Playlist-MCP`
* **Baseline Specification:** `Final_SRS_Submission.pdf` (Version 1.0)

YouTube search and recommendation feeds are optimized for watch time and clicks, which regularly pulls learners toward sensational titles instead of clear instructional material. Building a focused study playlist manually means opening dozens of tabs, guessing whether tutorials fit an available time block, checking spoken audio language, and removing weak matches.

`yt-intel-mcp` is a local Model Context Protocol server over `stdio` that connects an AI client host (such as Claude Desktop, Claude Code, or VS Code) to the official YouTube Data API v3. Every ranking score is computed locally from objective metadata (`title`, `tags`, `description`, `category_id`, `duration_seconds`, channel topics, and `defaultAudioLanguage`). View counts, like counts, and subscriber counts are never requested or used for ranking. The server enforces both daily YouTube API budgets in SQLite, stores OAuth tokens encrypted on the local machine, and blocks playlist creation until a human approves the draft through a trusted confirmation path outside the model chat stream.

---

## 2. Scope and Functional Requirement Status

Scope exclusions from SRS Section 1.2 were maintained across the repository: no web scraping or unofficial APIs, no watch history access, no downloading or audio or visual analysis of video content, no editing or deleting existing playlists, and no extra Google Cloud projects to multiply quota.

| ID | Area | Status | Notes and Repository Evidence |
|---|---|---|---|
| `FR-1` | Similar videos (`get_video_details`, `get_similar_videos`) | **Done** | Implemented with strict input validation, metadata chapter parsing, TF IDF cosine scoring with weight redistribution when fields are missing, MMR diversity, and zero popularity metrics (`similarity/videos.py`, `ST_FR1`, `UT_SIM`, `NT_VID`). |
| `FR-2` | Similar channels (`get_similar_channels`) | **Done** | Resolves `UC...` IDs, `@handle`, and channel URLs (`G-01`: `INVALID_ARGUMENT`), scores topic overlap, channel keywords, and up to 10 recent uploads (`similarity/channels.py`, `ST_FR2`). Note: missing runtime wiring in `server.py` was caught and tracked under defect Issue `#110`. |
| `FR-3` | Personalized recommendations (`get_recommendations`) | **Done** | Builds a user interest profile with a half life decay of 90 days across explicit likes, subscriptions, and playlists (fixed neutral weight `0.5` for undated or `first_observed` items), excludes saved items, and attaches explanations (`analysis/profile.py`, `ST_FR3`, `NT_SIG`). |
| `FR-4` | Engagement analytics (`analyze_engagement`, `youtube://user/context`) | **Done** | Computes duration buckets (`<4m`, `4m to 20m`, `>20m`), comparisons against an equal preceding period with zero baseline guards and a minimum threshold of 5 dated events, and aggregate responses without personal IDs (`analysis/engagement.py`, `ST_FR4`, `SEC_PII`). |
| `FR-5` | Constrained playlist curation (`draft_curated_playlist`, `create_curated_playlist`) | **Done** | Hybrid exact solver enforces `[T * (1 - tol), T]` without silent relaxation, checks `defaultAudioLanguage`, freezes drafts for 10 minutes, enforces MCP elicitation or `127.0.0.1` confirmation tokens, checks staleness, writes with zero retries, and reports `COMPLETE` or `PARTIAL` outcomes (`playlist/`, `confirmation/`, `ST_FR5`, `ST_FR5_CONFIRM`, `NT_HITL`). |
| `FR-6` | Dual quota management (`get_quota_status`, `youtube://metrics/quota`) | **Done** | WAL SQLite ledger tracks both `10,000` units/day and `100` `search.list` calls/day with midnight `America/Los_Angeles` resets, preflight blocking, and TTL metadata caching (`store.py`, `quota/ledger.py`, `cache.py`, `QT_1..3`, `IT_CACHE`). |
| `FR-7` | OAuth authorization and channel check (`get_auth_status`) | **Partial** | PKCE login (`youtube.readonly`), separate `youtube.force-ssl` write consent, channel verification (`CHANNEL_REQUIRED`), silent refresh error mapping, and OS keyring or `AES-256-GCM` file storage are implemented and verified against mocked OAuth endpoints (`auth/`, `SEC_OAUTH`, `NT_AUTH`). Interactive browser login against a live Google Cloud consent screen has not yet been executed in CI. |
| `FR-8` | Provider interface and fixtures (`YouTubeProvider`) | **Partial** | `YouTubeProvider` protocol, `FixtureYouTubeProvider`, `LiveYouTubeProvider`, fixture scrubber, and AST import checks pass (`provider/`, `test_import_lint.py`). Scheduled workflow `.github/workflows/live.yml` is wired and capped (`<= 300` units, `<= 10` searches), though its live test skipped (`run 46426082923`) because `YOUTUBE_API_KEY` is not provisioned in GitHub Actions secrets. |
| `SK-1..5` | Agent Skills (`video-to-playlist`, `local-check`, `brain-*`) | **Done** | All 5 skills pass `validate_skills.py`, `local_check.py`, and recorded evaluations in `docs/testing/skill-evals.md`. |
| `NFR-9` | MCP host compatibility | **Partial** | Verified live over `stdio` via Python `mcp` SDK `ClientSession` and `local_check.py`. Local `claude.exe` was unauthenticated and `gemini` CLI `0.70.0` failed startup due to upstream deprecation (`docs/testing/host-compatibility.md`). |

---

## 3. Architecture and Key Design Decisions

We structured `yt-intel-mcp` around strict architectural boundaries so safety, quota, and metadata rules live in code rather than relying on LLM prompts.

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

First, domain modules depend solely on the `YouTubeProvider` protocol (`SE-6`). Only `provider/live.py` and `auth/oauth.py` may import HTTP libraries, enforced automatically by `tests/unit/test_import_lint.py` via Python AST inspection. That separation lets every unit, integration, negative, quota, and system suite run identically offline against scrubbed fixtures (`YT_INTEL_PROVIDER=fixture`). Second, the server makes zero upstream LLM calls; ranking and playlist selection are deterministic local Python code. Third, `VideoMeta`, `ChannelMeta`, JSON Schemas, and cache validation (`_FORBIDDEN_CACHE_KEYS` in `cache.py`) block `statistics`, view counts, and subscriber counts structurally.

Seven Architecture Decision Records under `docs/adr/` locked key tradeoffs before Stage 3 coding began:

| ADR | Key Decision | Rationale and Alternatives Rejected |
|---|---|---|
| `ADR-0001` | Python 3.11+, official `mcp` SDK over `stdio`, schemas packaged at `src/yt_intel_mcp/schemas/` (`D-02`, `C-02`) | Rejected Node.js after Stage 1 Python CI was already passing; moved schemas inside `yt_intel_mcp` so `hatchling` bundles them cleanly without risking future collisions on the installed `mcp` package. |
| `ADR-0002` | Async `YouTubeProvider` protocol, direct HTTPS REST via `urllib`, synchronous `QuotaGuard`, 17 frozen errors | Rejected `google-api-python-client` because dynamic discovery documents and implicit retries conflict with our zero retry invariant for writes. |
| `ADR-0003` | Sublinear TF IDF cosine weights (`0.35/0.25/0.20/0.10/0.10` videos; `0.25/0.20/0.55` channels), weight redistribution, MMR diversity | Rejected neural embedding models so 150 candidates score well under 150 ms locally without model weights or GPU dependencies. |
| `ADR-0004` | Two channel trusted confirmation (MCP `elicitation` or `127.0.0.1` CSRF page), server held bound tokens, nine write steps (`G-02`) | Accepts `draft_id` only (`additionalProperties: false`). Chat text never mints tokens; staleness checks run before requesting `youtube.force-ssl` write scope. |
| `ADR-0005` | Hybrid branch and bound plus bucketed DP solver validated in exact seconds, paired quota preflight (`G-03`) | Ensures `[T * (1 - tol), T]` window bounds (`6839 s` vs `6840 s`) are never violated by DP rounding while staying under 500 ms for 200 videos. |
| `ADR-0006` | Separate OS keyring or `AES-256-GCM` token store from SQLite WAL DB (`quota_ledger`, `cache_entries`, `first_observed`) | Keeps OAuth secrets out of SQLite; deletes tokens, personal cache entries, and `first_observed` on revoke while preserving `quota_ledger` accuracy. |
| `ADR-0007` | Half life decay of 90 days, fixed weight `0.5` for undated or `first_observed` items (`G-05`, `G-06`), 5 event cadence guard | Prevents treating multi year old likes as fresh `1.0` events when discovered locally, and avoids division by zero in period comparisons. |

---

## 4. Testing and Quality of Code Generated with AI

Our CI workflow (`.github/workflows/ci.yml`) runs Gitleaks secret scanning, `ruff check .`, `ruff format --check .`, `mypy src`, `pytest -m "not live" --cov=yt_intel_mcp --cov-fail-under=85`, `validate_skills.py`, `validate_brain.py`, and `generate_tool_reference.py --check` on every pull request with zero live YouTube quota.

As of December 2, the offline suite (`490 passed`, `1 deselected` optional live smoke test) achieves `91.73%` combined statement and branch coverage across `5,908` statements and `1,796` branches in `54` source files. Coverage spans unit suites (`TQ-1`), fixture vs mock live provider, cache TTL, and partial writer integration suites (`TQ-2`), `anyio` memory stream and subprocess `stdio` MCP client flows including elicitation toggling (`TQ-3`), adversarial ID, video state, missing signal, language mismatch, expired/reused/stale draft, quota, and OAuth negative suites (`TQ-4`, `TQ-6`), security suites covering token encryption, fixture scrubbing, and NFKC/bidi sanitization (`SEC_OAUTH`, `SEC_PII`, `NFR-6`), plus `time.perf_counter()` benchmarks verifying `150 ms` similarity and `500 ms` knapsack targets (`NFR-1`).

Critically assessing the code generated by AI tools, outputs were sharpest whenever we froze dataclasses, JSON Schemas, and error enums first (`SR-04`, `TS-04`, `MF-04`). Under strict `mypy`, `ruff`, and frozen dataclasses, domain modules such as `constraints.py`, `solver.py`, `ledger.py`, and `tokens.py` turned out cleanly typed and modular. Where quality suffered was size and consistency across modules. The codebase reached `54` source files and nearly `6,000` statements for `9` tools because successive PRs introduced generous helper abstractions. Worse, automated tests only verify what assertions check: when standalone tool PRs passed against `create_server()` helpers in tests, CI showed 92% coverage and green builds even while `get_similar_channels` remained unwired in `server.py` and `SR-17` documentation contradicted `store.py`.

---

## 5. Agent Skills and Second Brain Usage

We authored five Agent Skills under `skills/`, each validated automatically by `scripts/validate_skills.py` for naming rules, YAML frontmatter bounds, and citations to `status: distilled` Second Brain notes (`SB-3`):

1. `brain-ingest` (`SK-3`): Standardized adding research notes and `ai-session` logs into `brain/inbox/` with valid SRS requirement IDs from `scripts/srs_ids.txt`, dated sources, wikilinks, and 4 column entries in `brain/log.md`.
2. `brain-refine` (`SK-4`): Executed during Stage 2 (`TS-05`) to consolidate duplicate OAuth notes into `brain/resources/google-oauth-testing-mode.md`, promote seven inbox notes into `brain/resources/` and `brain/projects/` as `distilled`, and fix broken wikilinks across `brain/index.md` and `docs/traceability.md`.
3. `brain-query` (`SK-5`): Grounded SRS and ADR drafting against `status: distilled` vault notes with inline wikilinks and an explicit rule requiring refusal (`Not found in the Second Brain vault`) when evidence is absent (`SE-QRY-04`).
4. `local-check` (`SK-2`): Executes `scripts/local_check.py` in five steps (wheel build, fixture test suite, `stdio` startup, `get_video_details` plus `get_quota_status` call, pass/fail summary) at zero live quota cost.
5. `video-to-playlist` (`SK-1`): Workflow skill guiding an MCP host from metadata summarization (requiring the label *"Summary based on video metadata, not on the video's content"*) through similar video discovery, constrained drafting, trusted confirmation, and `COMPLETE` or `PARTIAL` reporting within `600` quota units.

Our Obsidian vault (`brain/`) contains `83` Markdown notes (`29` distilled reference, project, skill, and stage review notes plus `54` `ai-session` logs across `inbox/`, `projects/`, `areas/`, `resources/`, and empty `archive/`). During Stage 1 and Stage 2, the PARA structure genuinely prevented design errors: forcing every ADR to cite `distilled` vault notes ensured API quirks (such as `playlistItems.snippet.publishedAt` collaborator behavior and lack of desktop incremental OAuth) were documented before implementation. By Stage 3, however, logging a mandatory `ai-session` file for routine PRs grew repetitive, serving more as a compliance ledger than real engineering synthesis.

---

## 6. AI Assisted Development

Using AI coding assistants (Antigravity and Codex across member laptops) accelerated repetitive implementation once interfaces were fixed. Generating 9 Draft `2020-12` JSON Schemas, exhaustive Unicode bidi test cases in `test_sanitize.py`, RFC 7636 PKCE verifier logic, `AES-256-GCM` encryption with safe temporary file replacement, and the MCP `ClientSession` test harnesses saved substantial manual typing.

Five concrete failures demonstrated where AI assistance went wrong in our repository:

1. **Fabricated API rules during research (`SR-02`, `MF-03`):** Early AI research notes invented a static reserve of 600 quota units and a category cache TTL of 7 days absent from Google documentation, and proposed exposing an approval HMAC to the LLM client in `prompt-injection-defence.md`.
2. **Broken quota defaults in shared contracts (`PR #26`):** In `SR-04`, the generated config set `QuotaConfig.search_unit_cost` to `100` instead of `0`, omitted `ChannelMeta.keywords`, omitted `YouTubeProvider.get_channel_by_handle`, and dropped `duration_weight` from `SimilarityConfig`.
3. **False technical reasoning in `ADR-0001` (`PR #22`):** The AI justified moving JSON Schemas out of `src/mcp/schemas/` by arguing Python's import resolver would shadow the installed `mcp` SDK under PEP 420.
4. **Hallucinated developer documentation (`SR-17`, `PR #95`):** When writing `docs/developer/architecture.md`, `setup.md`, and `scripts/generate_tool_reference.py`, the AI failed to inspect `store.py`, `config.py`, `cache.py`, or `errors.py`. It documented `AppConfig.from_env()`, nonexistent environment variables (`YT_INTEL_DAILY_UNITS`, `YT_INTEL_LOG_LEVEL`), fake error codes (`DRAFT_NOT_FOUND`, `UPSTREAM_ERROR`), a 1 hour draft expiry, and **6 SQLite tables including `oauth_tokens`**, directly contradicting `ADR-0006`, which keeps OAuth secrets out of SQLite.
5. **Missed wiring between separate pull requests (`TS-11` vs `SR-15`):** `get_similar_channels` merged after `server.py` was already wired. Because its system test instantiated `create_server()` and manually registered the tool inside the test file, CI stayed green even while the actual `stdio` server only exposed 8 tools instead of 9.

**Clear Instance of Human Need:**
During `PR #22` (`ADR-0001`), Mohammed Farhan rejected the claimed PEP 420 import shadowing explanation after testing it locally with a temporary `mcp/schemas/` directory without `__init__.py` placed ahead of `site-packages` on `sys.path`. Because the installed SDK provides `mcp/__init__.py` as a regular package, Python imported it normally; the actual rationale to move schemas was `hatchling` wheel packaging and preventing future accidental `__init__.py` collisions. Similarly, in `PR #26`, Molleti Tatwik Sai manually calculated the `NFR-2` workflow budget (`551 + 7 + 4*100 = 958 > 600` units) to catch the wrong `search_unit_cost = 100` default before Stage 3 tasks depended on it. Catching the unwired `get_similar_channels` tool in `server.py` and the fake SQLite tables in `SR-17` likewise required manual comparison across source files that isolated tests never checked.

---

## 7. Team Process

Team Whatsup divided work across three vertical areas matching our 54 roadmap tasks (`18` tasks per member) and tracked every change through GitHub Issues (`#1` through `#108`, all closed, plus coherence defect Issue `#110`), feature branches, and pull requests protected by branch rules:

* **Molleti Tatwik Sai (`tatwiksai080207`):** Repository governance (`AGENTS.md`, templates, branch protection), SRS vault alignment (`TS-01`), `brain-ingest` and `brain-refine`, analysis schemas and `ADR-0003` / `ADR-0007`, video and channel similarity, temporal profiles, recommendations, engagement analytics, user guide, host compatibility checks, and Stage 1 / Stage 4 reviews.
* **Madire Shiva Reddy (`Shiva0025`):** Package skeleton, core contracts (`SR-04`, `ADR-0002`), `ADR-0001`, `ADR-0006`, WAL SQLite store, dual quota ledger, TTL cache, `FixtureYouTubeProvider` and scrubber, `LiveYouTubeProvider`, OAuth PKCE and encrypted token store, `server.py` wiring, `brain-query`, developer guides, live workflow CI, Stage 2 review, and `v1.0.0` release audit.
* **Mohammed Farhan (`farhan4599`):** CI hardening, Gitleaks integration, standalone skill and brain validators, NFKC metadata sanitization, `ADR-0004` / `ADR-0005`, constrained knapsack solver, `defaultAudioLanguage` filtering, MCP elicitation and `127.0.0.1` loopback confirmation, playlist write execution, `video-to-playlist` and `local-check` skills, master test plan, defect protocol, Stage 3 review, and audit verification.

Coordination happened on GitHub Issues, PR review threads (`#10` through `#109`), Decision Register tables in `docs/plan/development-plan.md`, `brain/log.md`, and short team syncs including a live demo rehearsal on November 28. `[CONTRACT]` PRs and stage reviews required approval from both teammates, while regular PRs required at least one peer approval and green CI.

### GitHub and Git Metrics (`origin/main`, 54 Merged PRs)

| Member | Tasks Completed | Merged PRs | Peer Approvals Given | Commits (Total / Code) | Lines Changed (`--no-merges`) | Primary Subsystem Ownership |
|---|---|---|---|---|---|---|
| Madire Shiva Reddy | 18 / 18 (`SR-01`..`SR-18`) | 18 | 24 | 60 / 41 | +15,708 / -1,142 | Infrastructure, Providers, Quota, Cache, OAuth, Release |
| Molleti Tatwik Sai | 18 / 18 (`TS-00`..`TS-17`) | 18 | 25 | 78 / 58 | +11,104 / -630 | Governance, Similarity, Recommendations, Engagement, User Docs |
| Mohammed Farhan | 18 / 18 (`MF-01`..`MF-18`) | 18 | 24 | 49 / 30 | +11,961 / -344 | CI Validators, Security, Solver, Confirmation, Skills |
| **Total** | **54 / 54** | **54** | **73** | **187 / 129** | **+38,773 / -2,116** | *(Coherence fixes submitted under Issue `#110` and PR `#111` on `tatwik/fix-coherence-and-report`)* |

Tatwik's commit count reflects small formatting and `brain/` back link commits pushed incrementally to PR branches, while Shiva and Farhan frequently amended or squashed local fixes prior to pushing. Total commits (`187`) include `58` PR merge commits alongside `129` authored patch commits.

**Disagreements and Resolutions:**
We resolved technical disagreements explicitly in PR reviews and Decision Register entries. Alongside `PR #22` (PEP 420 explanation) and `PR #26` (`search_unit_cost` default), Decision `G-01` (`Issue #28`) debated whether an unknown channel in `get_similar_channels` should return `INVALID_ARGUMENT` or define a new `CHANNEL_UNAVAILABLE` error; we chose `INVALID_ARGUMENT` (`Option A`) to keep the 17 SRS error codes frozen without amending the SRS. In `PR #14`, Farhan blocked Tatwik's timestamp note until collaborative playlist ownership semantics were corrected against YouTube Data API v3 documentation.

---

## 8. Challenges

**Technical Challenges:** Missing YouTube API fields forced careful fallback design. Because the API exposes no watch history and returns no timestamps on `videos.list?myRating=like`, we added local `first_observed` tracking without misusing video upload timestamps or inflating new discoveries to weight `1.0` (`ADR-0007`). Solving a duration constrained knapsack across 200 videos in under 500 ms while respecting exact second boundaries (`6839 s` vs `6840 s`) required pairing bucketed DP with local integer refinement. Windows also exposed environment issues: missing `tzdata` for `ZoneInfo("America/Los_Angeles")` resets, missing `pip` inside fresh `.venv` directories breaking `local_check.py`, and 28 backslash failures in `test_validators.py` fixed via `.as_posix()`. Modifying shared `searches.json` fixtures broke pagination tests (`test_fixture_provider.py`), teaching us to isolate new fixtures in `videos.json` or temporary test directories.

**Team and Coordination Challenges:** Across 54 tasks, `brain/index.md`, `brain/log.md`, and `docs/traceability.md` edited shared tables on almost every PR, causing merge conflicts until we standardized immediate back link commits after opening PRs. Early momentum also pushed our first five commits (`3ba2de4` through `3a2c24c`) directly to `main` before branch protection was turned on, and CI Gitleaks scanning hit HTTP 403 until `pull-requests: read` and `fetch-depth: 0` were added in `PR #10`. Later, merging `TS-11` after `SR-15` left `get_similar_channels` unregistered on the live server until our final audit. Shared Google Cloud test secrets and authenticated local Claude/Gemini host sessions were also unavailable, leaving live cloud runs partial.

**AI Challenges:** Our hardest AI challenge was confident writing masking subtle factual errors: invented quota reserves in Stage 1 research, wrong PEP 420 claims in `ADR-0001`, fake SQLite table schemas in `docs/developer/architecture.md`, and mismatched env vars in `setup.md`. Once fixture tests pass with high coverage, human reviewers are easily lulled into skimming generated documentation. Requiring `ai-session` notes on every minor PR also produced routine documentation fatigue during Stage 3.

---

## 9. Learnings and Individual Reflections

Across the team, our main takeaway is that AI assistants amplify strong contracts and weak boundaries equally. Locking data types, schemas, ADRs, and AST import checks before implementing features prevented drift across 54 PRs. Conversely, letting AI write developer docs without verifying symbol names line by line introduced doc drift (`SR-17`), and passing unit suites did not catch missing runtime wiring (`server.py`).

**Madire Shiva Reddy (`BT2024218`):** Implementing the `YouTubeProvider` boundary, quota ledger, and encrypted token storage taught me how much reliability rests on failure accounting rather than happy paths. Charging failed API requests inside SQLite `BEGIN IMMEDIATE` transactions, forbidding automatic retries on `playlistItems.insert`, and testing Pacific Time DST resets sharpened my defensive coding instincts. My main lesson came when auditing `SR-17` and seeing that `docs/developer/architecture.md` contradicted `store.py` and `cache.py` because I trusted generated documentation without verifying every symbol.

**Molleti Tatwik Sai (`BT2024200`):** Setting up governance rules, the Second Brain workflow, and the similarity, recommendation, and engagement modules taught me how subtle provenance bugs distort analytics. Separating video upload dates from user event times, and later discovering during `TS-15` and our final audit that `get_similar_channels` passed component tests while missing registration in `server.py`, showed why startup smoke assertions must test the real server entrypoint.

**Mohammed Farhan (`BT2024140`):** Designing Unicode sanitization, the knapsack playlist solver, trusted confirmation channels, and Stage 3 quality gates showed why security invariants and consent cannot live inside LLM prompts. Stripping invisible bidi overrides, binding confirmation tokens on the server to exact `(channel_id, draft_id, video_ids)` tuples, and proving locally in `PR #22` that PEP 420 does not shadow `mcp` taught me to verify technical explanations with small experiments instead of trusting plausible prose.

---

## 10. Limitations and Future Work

* **Live API CI and OAuth Consent Testing:** `.github/workflows/live.yml` currently skips its live smoke check (`run 46426082923`) because `YOUTUBE_API_KEY` is absent from GitHub Actions secrets, and browser OAuth consent plus interactive MCP `elicitation` remain tested via local loopback mocks and `ClientSession` harnesses rather than a desktop session signed into Google Cloud Testing mode (`Guide D` and `Guide E`). Provisioning scoped test credentials with a 7 day reauthorization checklist is the immediate operational next step.
* **Ephemeral Memory for Drafts and Tokens:** `DraftStore` (TTL of 10 minutes) and `ConfirmationTokenStore` hold state in server memory (`server.py`), so restarting the local `stdio` process discards unconfirmed drafts. Persisting active drafts in SQLite if longer sessions require crash recovery would be a small extension.
* **Single User Local Scope:** `yt-intel-mcp` runs solely over local `stdio` with `127.0.0.1` loopback redirects and browser callbacks; supporting remote deployments for multiple users would require streamable HTTP transport and session isolation.
* **Pure Metadata Similarity Without Semantics:** Ranking uses local sparse TF IDF over titles, tags, descriptions, and categories without semantic embeddings or video transcripts (excluded under `SRS Section 1.2`), so conceptually related videos using disjoint vocabulary score lower. Adding an optional offline embedding model inside `similarity/` would improve recall while preserving our guarantee to rank solely on objective metadata.
