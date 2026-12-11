# YouTube (`youtube`)

The app uses the YouTube Data API v3 with `YOUTUBE_API_KEY`. The channel RSS feed from the
original Phase 0 plan was dropped, so the notes below describe the endpoints the code calls.

## Endpoints in use

- **Channel targets:** `channels.list` (`forHandle`, `part=contentDetails`, 1 unit) to find the
  uploads playlist, then `playlistItems.list` (1 unit) for the latest uploads.
- **Concept searches:** `search.list` (100 units per call) with `type=video`, `publishedAfter`
  set to 30 days ago, and `order` set from the concept: `relevance` by default, `viewCount`
  when the concept asks for Most viewed (ADR 0016, ADR 0019).
- **Stats and duration:** `videos.list` (`statistics,contentDetails`) in batches of up to 50 IDs
  (1 unit per call) for every candidate, before ranking. Duration drops Shorts and clips under
  the domain's `min_video_seconds`. Counts are not archived (ADR 0018, ADR 0021).

## Quota

Quota is 10,000 units per day. A run with the three default concept searches costs about 300
units for search, plus a few units for channel lookups and stats. The per-run query budget
(ADR 0016) is what keeps this bounded. Check it before raising the number of searches.

## Mapping

- `external_id` = `videoId`
- `canonical_url` = `https://www.youtube.com/watch?v={videoId}`
- `published_at` = `publishedAt` (snippet or `contentDetails.videoPublishedAt`)
- `cover_url` = the high-quality thumbnail; `snippet` = the video description
- `youtube_statistics` = `view_count`, `like_count`, `comment_count` from `videos.list`. These
  are display data only and are omitted from stored runs and bookmarks.

## Quirks

- `search.list` is the expensive call. Concept searches are the only place it is used.
- Missing or unavailable stats leave the cards usable.
- A channel target fetches only its most recent uploads (up to `fetch_limit`, capped at 50 per
  page). Older videos are not backfilled.
- Transcripts are out of scope for now (`youtube-transcript-api`, then `yt-dlp` subtitles, then
  Whisper as fallbacks).
