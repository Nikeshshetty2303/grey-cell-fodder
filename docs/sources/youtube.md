# YouTube (`youtube`)

## Phase 0: channel RSS, no key, no quota

```
GET https://www.youtube.com/feeds/videos.xml?channel_id=UC...
```

Returns the latest ~15 uploads per channel as Atom. Fields: `yt:videoId`, `yt:channelId`,
`media:title`, `published`, `media:statistics views`, `media:starRating count` (likes),
`media:group/media:description`.

## Phase 1+: YouTube Data API v3

For history beyond the last ~15 videos, likes on older items, or comments. Quota is 10,000
units/day; `videos.list` is 1 unit per call (up to 50 ids); `search.list` is 100 units —
**never use search**, use pinned channel IDs and the uploads playlist.

## Mapping

- `external_id` = `yt:videoId`
- `canonical_url` = `https://www.youtube.com/watch?v={videoId}`
- `published_at` = `published`
- metrics: `views`, `likes` (from RSS when present; otherwise from `videos.list`)

## Quirks

- **Verify the RSS fields on day 1** against a recorded fixture. YouTube has quietly removed
  statistics from this feed before. If `media:statistics` or `media:starRating` is absent, do
  not guess: fall back to `videos.list` for stats only (1 unit per 50 ids).
- The feed is undocumented and can change or rate-limit without notice. Isolate it in
  `sources/youtube.py` and keep a fixture test.
- RSS returns ~15 videos regardless of publication date; a channel that posts rarely needs a
  cursor based on `published`, not a count.
- Transcripts are out of scope for Phase 0 (`youtube-transcript-api`, then `yt-dlp` subtitles,
  then Whisper as fallbacks).
