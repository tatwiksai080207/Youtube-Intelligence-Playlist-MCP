# System Design Documentation (`yt-intel-mcp`)

This document serves as the unified design index for the YouTube Video Intelligence MCP Server (`yt-intel-mcp`) and supplements the modular subsystem architecture files with an overview of our core static abstractions.

## Design Document Components

* **System Overview, Deployment, SQLite ER, Quota and OAuth Sequences:** [`docs/architecture/overview.md`](architecture/overview.md)
* **Similarity, Recommendations, and Engagement Architecture (`FR-1` to `FR-4`):** [`docs/architecture/analysis.md`](architecture/analysis.md)
* **Constrained Playlist Solving, Trusted Confirmation, and Write Flows (`FR-5`):** [`docs/architecture/playlist.md`](architecture/playlist.md)
* **Developer Module Map and Configuration Reference:** [`docs/developer/architecture.md`](developer/architecture.md)
* **Generated MCP Tool and Resource Reference:** [`docs/developer/tool-reference.md`](developer/tool-reference.md)
* **Architecture Decision Records (`ADR-0001` through `ADR-0007`):** [`docs/adr/`](adr/)

## Core Domain Contracts and Abstractions (UML Class View)

```mermaid
classDiagram
    class YouTubeProvider {
        <<Protocol>>
        +get_videos(video_ids) list~VideoMeta~
        +search_videos(query, max_results, video_duration, relevance_language) list~SearchHit~
        +search_channels(query, max_results, relevance_language) list~SearchHit~
        +get_channels(channel_ids) list~ChannelMeta~
        +get_channel_by_handle(handle) ChannelMeta
        +get_my_channel() ChannelMeta
        +list_subscriptions_mine(max_results) list~UserEvent~
        +list_playlists_mine(max_results) list~PlaylistSummary~
        +list_playlist_items(playlist_id, max_results) list~UserEvent~
        +list_liked_videos_rated(max_results) list~VideoMeta~
        +get_video_categories(region_code) dict~str, str~
        +insert_playlist(title, description, privacy_status) CreatedPlaylist
        +insert_playlist_item(playlist_id, video_id, position) str
    }

    class QuotaGuard {
        <<Protocol>>
        +estimate(operation, count) CostEstimate
        +preflight(cost) QuotaStatus
        +charge(cost) QuotaStatus
        +mark_upstream_exhausted(reset_at) QuotaStatus
        +status() QuotaStatus
    }

    class QuotaStatus {
        +int units_used
        +int units_limit
        +int units_remaining
        +int search_calls_used
        +int search_calls_limit
        +int search_calls_remaining
        +datetime reset_at
        +bool upstream_exhausted
    }

    class VideoMeta {
        +str video_id
        +str title
        +str channel_id
        +int duration_seconds
        +str default_audio_language
        +str live_broadcast_content
        +bool is_available
    }

    class ChannelMeta {
        +str channel_id
        +str title
        +tuple topic_categories
        +tuple keywords
        +str uploads_playlist_id
        +str likes_playlist_id
    }

    class PlaylistDraft {
        +str draft_id
        +str title
        +str privacy_status
        +str topic
        +tuple videos
        +int total_duration_seconds
        +datetime expires_at_utc
        +is_expired(now_utc) bool
    }

    class DraftVideo {
        +str video_id
        +str title
        +str channel_id
        +int duration_seconds
        +str audio_language
        +bool is_audio_language_unverified
        +float relevance_score
    }

    class ConfirmationToken {
        +str token_id
        +str channel_id
        +str draft_id
        +tuple ordered_video_ids
        +ConfirmationDecision decision
        +datetime expires_at_utc
        +bool consumed
    }

    YouTubeProvider ..> VideoMeta : returns
    YouTubeProvider ..> ChannelMeta : returns
    QuotaGuard ..> QuotaStatus : produces
    PlaylistDraft "1" *-- "many" DraftVideo : contains
    ConfirmationToken --> PlaylistDraft : bound_to
```
