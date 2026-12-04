# Developer Architecture Guide (SE-2, SE-7, NFR-9)

This document describes the architectural design, component topology, and critical invariants of the YouTube Video Intelligence MCP Server (`yt-intel-mcp`).

## 1. Architectural Baseline and Invariants

The implementation is bound by the system requirements in `Final_SRS_Submission.pdf` (version 1.0) and architectural decisions recorded under `docs/adr/`.

### Core Architectural Invariants
- **Provider Interface Isolation (SE-6, FR-8.1):** All external YouTube Data API v3 calls are strictly mediated by the abstract `YouTubeProvider` interface (`src/yt_intel_mcp/provider/base.py`). Domain modules (similarity scoring, recommendations, engagement analysis, playlist curation, quota management, and MCP tool handlers) never import HTTP client packages or Google client libraries directly.
- **Deterministic Server:** The server executes local metadata ranking, TF IDF scoring, and constraint satisfaction solving locally. It never invokes upstream LLMs or nondeterministic external AI services.
- **Objective Metadata Only (FR-1.3, FR-2.2, INV-01):** Popularity metrics (view counts, like counts, subscriber counts, and comment counts) never influence similarity scoring, recommendation ranking, or channel discovery. The server never requests the YouTube `statistics` part.
- **Trusted Confirmation for Side Effects (FR-5.4, NFR-6):** Creating a YouTube playlist requires explicit, out of band human approval. Approval is gathered via MCP elicitation (Channel A) or a local loopback `127.0.0.1` confirmation page (Channel B). Chat text, tool arguments, or video metadata can never authorize writes.
- **Persistent Dual Quota Enforcement (FR-6, C-2):** The server tracks both daily units (10,000 units per day) and daily search calls (100 `search.list` calls per day) in a persistent SQLite ledger, resetting daily at 00:00 Pacific Time. Every live tool preflights budget before dispatching calls.

## 2. Component Dependency Topology

The server follows a layered architecture with explicit, unidirectional dependencies:

```text
+--------------------------------------------------------------------------+
|                            MCP Server Layer                              |
|   src/yt_intel_mcp/server.py, __main__.py, setup_wizard.py, tools/*      |
+------------------------------------+-------------------------------------+
                                     |
                                     v
+--------------------------------------------------------------------------+
|                           Domain Modules                                 |
|   similarity/  analysis/  playlist/  confirmation/  validation/  quota/  |
+------------------------------------+-------------------------------------+
                                     |
                                     v
+--------------------------------------------------------------------------+
|                    Cached YouTube Provider Layer                         |
|   src/yt_intel_mcp/cache.py (MetadataCache / CachedYouTubeProvider)      |
+------------------------------------+-------------------------------------+
                                     |
                                     v
+--------------------------------------------------------------------------+
|                  YouTubeProvider Interface (SE-6)                        |
|   src/yt_intel_mcp/provider/base.py                                      |
+------------------+-----------------------------------+-------------------+
                   |                                   |
                   v                                   v
+-------------------------------------+ +----------------------------------+
|      Fixture Provider               | |        Live Provider             |
|  src/yt_intel_mcp/provider/         | |  src/yt_intel_mcp/provider/      |
|  fixture.py                         | |  live.py (Direct HTTPS REST)     |
+-------------------------------------+ +----------------------------------+
```

## 3. Runtime Lifecycle and Assembly (`server.py`)

The server runtime is assembled in `src/yt_intel_mcp/server.py` via `build_server_runtime(...)` (while `src/yt_intel_mcp/__main__.py` routes explicit `setup`, `login`, `logout`, and `--help` CLI subcommands to `src/yt_intel_mcp/setup_wizard.py` and defaults to starting the `stdio` server with `webbrowser.open` fallback unless `YT_INTEL_NO_BROWSER` is set):

1. **Configuration Loading:** `load_config()` in `src/yt_intel_mcp/config.py` loads `AppConfig` settings from environment variables with safe defaults.
2. **Persistent Store Initialization:** `SQLiteStore.from_config(config)` connects to the local SQLite database in WAL mode and initializes the operational tables (`quota_ledger`, `cache_entries`, `first_observed`).
3. **Quota Ledger Creation:** `PersistentQuotaLedger(store, config.quota)` initializes the dual budget tracking mechanism.
4. **Token and Draft Stores:** `TokenStore.from_config(config)` handles OS keyring and `AES-256-GCM` fallback credentials (`tokens.enc`), while `DraftStore(config=cfg.draft)` and `ConfirmationTokenStore()` manage expiring playlist drafts and single use confirmation tokens in server memory (`ADR-0006`).
5. **Base Provider Selection:** Either `LiveYouTubeProvider` or `FixtureYouTubeProvider` is instantiated based on `config.provider_mode`.
6. **Metadata Caching:** `CachedYouTubeProvider` wraps the base provider with TTL caching for video, channel, search, category, and user list metadata (`FR-6.3`, `NFR-1`).
7. **Tool and Resource Registration:** All 9 MCP tools (`get_video_details`, `get_similar_videos`, `get_similar_channels`, `get_recommendations`, `analyze_engagement`, `draft_curated_playlist`, `create_curated_playlist`, `get_quota_status`, `get_auth_status`) and 2 static resources (`youtube://metrics/quota`, `youtube://user/context`) are registered onto the `MCPServer` instance.

## 4. Subsystem Details

### Similarity and Recommendation Engine (`similarity/`, `analysis/`)
- Uses sublinear TF IDF cosine similarity over objective fields (`title`, `tags`, `description`, plus `category` and `duration` for videos; `topic_categories`, `keywords`, and recent uploads for channels) with dynamic weight redistribution when seed signals are missing (`ADR-0003`).
- Personal recommendations aggregate explicit user signals (`liked_video`, `subscription`, `playlist_item`) with a 90 day exponential half life decay for dated items and fixed `0.5` neutral weight for undated or `first_observed` items (`FR-3.2`, `ADR-0007`).
- Zero popularity bias is enforced: candidate pool selection and ranking never query or use view, like, or subscriber metrics.

### Constraint Satisfaction Playlist Solver (`playlist/`)
- Draft creation solves a cardinality bounded subset selection problem using exact branch and bound for small candidate sets and bucketed DP plus local search (validated against exact integer seconds) for up to 200 candidates within 500 ms, fitting inside `[T * (1 - tolerance), T]` without exceeding target minutes `T`.
- Filters candidates by spoken audio language (`snippet.defaultAudioLanguage` primary subtag only, never `defaultLanguage`), duration bounds, live stream exclusion, and public/available status.
- Yields frozen immutable drafts held in `DraftStore` with unique draft identifiers (`draft_id`), expiring after 10 minutes (`DraftConfig.ttl_seconds = 600` per `FR-5.3`).

### Trusted Human Confirmation Architecture (`confirmation/`)
- Playlist write execution strictly requires a valid single use confirmation token minted server side after trusted human interaction (`ADR-0004`).
- **Channel A (MCP Elicitation):** When the host client supports the MCP `elicitation` capability, an interactive confirmation dialog prompts the user with authenticated account identity, playlist title, privacy setting, ordered videos, total duration, and expiry.
- **Channel B (Loopback Page):** Fallback mechanism binds a temporary one time HTTP server strictly to `127.0.0.1` on an unguessable CSPRNG path (`secrets.token_urlsafe(32)`) and displays a sanitized, HTML escaped confirmation page protected by CSP headers and a CSRF token verified via `secrets.compare_digest`.
- Accepting on either channel instructs `ConfirmationTokenStore` to mint a single use server held `ConfirmationToken` bound to `(channel_id, draft_id, ordered_video_ids, title, privacy_status, expires_at_utc)`, never exposed to the LLM.

### OAuth and Token Management (`auth/`)
- Employs Authorization Code flow with Proof Key for Code Exchange (PKCE, `S256`) per RFC 7636 over an ephemeral `127.0.0.1` callback listener.
- Least privilege scope progression: initial authentication requests read only scope (`youtube.readonly`); write scope (`youtube.force-ssl`) is requested via a separate full consent flow only when creating a playlist (`FR-7.1`, `C-7`).
- Stored credentials are encrypted at rest using OS keyring (primary) with `AES-256-GCM` (`tokens.enc`) fallback (`ADR-0006`) and never enter SQLite, logs, or tool outputs.

## 5. Storage Schema and Data Model

Per `ADR-0006`, non secret operational persistence lives in `<data_dir>/yt_intel.db` (SQLite WAL mode managed by `SQLiteStore` in `src/yt_intel_mcp/store.py`) across three tables:
- `quota_ledger`: Tracks `budget_date` (Pacific Time calendar day), `units_used`, `search_calls_used`, `upstream_exhausted`, `exhausted_until_utc`, and `updated_at_utc`.
- `cache_entries`: Stores serialized objective metadata (`payload_json`), `entry_kind` (`videos`, `channels`, `searches`, `user_lists`, `categories`), `is_personal` flag (for revoke purge), `created_at_utc`, and `expires_at_utc`.
- `first_observed`: Tracks explicit library items `(source, item_id)` and monotonic `first_observed_utc` timestamps for undated items (`ADR-0007`), purged on auth revoke.

OAuth tokens reside strictly outside SQLite inside the OS keyring or `AES-256-GCM` encrypted `tokens.enc`, while expiring `PlaylistDraft` records and `ConfirmationToken` objects live strictly in server memory (`DraftStore`, `ConfirmationTokenStore`).
