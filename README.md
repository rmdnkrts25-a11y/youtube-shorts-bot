# Cosmic Paradox — V5 Self-Optimizing $0 NASA 4K Deep Space & Sleep Engine

Fully automated English YouTube channel engine powered by **GitHub Actions (Ubuntu CPU)**, **Gemini AI**, **Kokoro-ONNX**, **NASA's free Public-Domain 4K Library (`images-api.nasa.gov`)**, and a **closed-loop YouTube Analytics & 72h Rescue Brain (`analytics_brain.py`)** — **$0/month operating cost**.

## V5 Closed-Loop Optimization (`analytics_brain.py`)
- **3-Tier Telemetry Collector:** Reads live channel stats & per-video performance via **YouTube Data API v3** + **YouTube Analytics API v2** (4,000 watch-hour progress, AVD, retention %, subscribers gained, US/Tier-1 share), with graceful **public fallback** so uploads and strategy never crash even with upload-only OAuth tokens.
- **Persistent Strategy Feedback (`channel_strategy.json`):** Synthesizes winning/losing topics, hook styles, voice win rates, and breakout sequel candidates, automatically injected into every future `generate_short_content` and `generate_long_content` Gemini prompt.
- **72-Hour Autonomous Rescue Engine:** Detects public Space `long`/`sleep` documentaries that underperform after 72 hours (`<35` views, or `<80` views after 120h; capped at 1 video/run, max 2 rescues/video), crafts a stronger title + vivid fresh NASA 4K thumbnail, and updates YouTube automatically when `youtube.force-ssl` is authorized (otherwise queues recommendations in `pending_rescues`).
- **Flexible OAuth (`scopes=None`):** Zero `invalid_scope` risk — works today with upload-only tokens and upgrades automatically to `level_3_full` the moment the user refreshes `YOUTUBE_REFRESH_TOKEN`.

## V5.1 Maximum Monetization Velocity
- **Live YouTube Search Autocomplete (`fetch_live_youtube_trends`):** Pulls real active English YouTube search suggestions right before writing every `short`, `long`, and `sleep` script (zero cost, non-English/spam filtered).
- **Auto Creator Engagement Comments (`post_creator_engagement_comment`):** Uses `youtube.force-ssl` to post a non-fatal engagement question + direct companion documentary link on every new upload.
- **2x/Day Shorts Velocity (14/week):** Dual US-timezone drops (`17:17 TR` + `01:17 TR`) paired with Wed `long` (18m) and Sun `sleep` (50m) documentaries.
- **Ultrafast 50-Min Sleep Encoding + 10 MB Upload Chunks:** Finishes 45–50m 1080p sleep renders comfortably within GitHub Actions limits.

## Formats & Schedule (GitHub Actions Off-Peak UTC / TR)
- **Self-Optimization (`optimize`):** `11 11 * * 2,5` (Tue & Fri 14:11 TR)
- **Space Shorts — US Morning (`short`, 30–40s):** `17 14 * * *` (Daily 17:17 TR)
- **Space Shorts — US Prime (`short`, 30–40s):** `17 22 * * *` (Daily 01:17 TR)
- **Space Documentary (`long`, 16–20m):** `23 19 * * 3` (Wed 22:23 TR)
- **Space for Sleep (`sleep`, 42–52m):** `23 19 * * 0` (Sun 22:23 TR)

## Setup Guides
- YouTube Studio Brand Kit: [`BRAND_SETUP_GUIDE.md`](BRAND_SETUP_GUIDE.md)
- Seviye 3 OAuth Analytics & Rescue Upgrade: [`docs/oauth_and_secrets_setup.md`](docs/oauth_and_secrets_setup.md)
