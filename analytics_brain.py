from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

CHANNEL_STRATEGY_FILE = Path("channel_strategy.json")
VIDEO_HISTORY_FILE = Path("video_history.json")

SEO_PLAYLISTS: dict[str, dict[str, str]] = {
    "sleep": {
        "title": "Space Documentaries to Fall Asleep To | Deep Cosmos & Black Screen",
        "description": (
            "Calm, uninterrupted deep-space documentaries featuring NASA imagery, 432 Hz cosmic ambience, "
            "and black-screen sleep endings. Leave autoplay on for peaceful overnight listening."
        ),
    },
    "long": {
        "title": "Deep Space Mysteries & James Webb Discoveries | Full Documentaries",
        "description": (
            "Cinematic deep-space investigations covering black holes, James Webb Telescope paradoxes, "
            "hostile exoplanets, and the largest structures in the observable universe."
        ),
    },
    "short": {
        "title": "Mind-Blowing Space Shorts | Cosmic Paradox",
        "description": (
            "Fast, jaw-dropping space facts, alien worlds, black hole physics, and James Webb discoveries "
            "in under 30 seconds."
        ),
    },
}

LOCALIZATION_LANGS: dict[str, str] = {
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "pt": "Portuguese",
    "ja": "Japanese",
    "ko": "Korean",
}


def ensure_seo_playlists(youtube: Any) -> dict[str, str]:
    """Ensures all 3 SEO autoplay playlists exist on the channel and returns {mode: playlist_id}."""
    found: dict[str, str] = {}
    try:
        resp = youtube.playlists().list(part="snippet", mine=True, maxResults=50).execute()
        existing_by_title = {
            str(it.get("snippet", {}).get("title", "")).strip().lower(): str(it["id"])
            for it in (resp.get("items") or [])
            if it.get("id")
        }
        for mode_key, meta in SEO_PLAYLISTS.items():
            target_title = meta["title"]
            existing_id = existing_by_title.get(target_title.lower())
            if existing_id:
                found[mode_key] = existing_id
                continue
            created = youtube.playlists().insert(
                part="snippet,status",
                body={
                    "snippet": {
                        "title": target_title,
                        "description": meta["description"],
                        "defaultLanguage": "en",
                    },
                    "status": {"privacyStatus": "public"},
                },
            ).execute()
            if created.get("id"):
                found[mode_key] = str(created["id"])
                print(f"[PLAYLIST] Oluşturuldu ({mode_key}): {target_title} -> {created['id']}")
    except Exception as err:
        print(f"[PLAYLIST] Uyarı (atlanıyor): {err}")
    return found


def add_video_to_playlist(youtube: Any, playlist_id: str, video_id: str) -> bool:
    """Adds video_id to playlist_id if not already present (duplicate-safe, non-fatal)."""
    if not playlist_id or not video_id:
        return False
    try:
        existing_ids: set[str] = set()
        page_token: Optional[str] = None
        for _ in range(3):
            params: dict[str, Any] = {
                "part": "contentDetails",
                "playlistId": playlist_id,
                "maxResults": 50,
            }
            if page_token:
                params["pageToken"] = page_token
            resp = youtube.playlistItems().list(**params).execute()
            for it in resp.get("items") or []:
                vid = it.get("contentDetails", {}).get("videoId")
                if vid:
                    existing_ids.add(str(vid))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        if video_id in existing_ids:
            return True
        youtube.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": video_id},
                }
            },
        ).execute()
        print(f"[PLAYLIST] Video eklendi: {video_id} -> {playlist_id}")
        return True
    except Exception as err:
        print(f"[PLAYLIST] Video ekleme uyarısı ({video_id}): {err}")
        return False


def localize_video_metadata(
    youtube: Any, video_id: str, title: str, description: str
) -> bool:
    """Translates title & description into 6 high-RPM global markets (de, fr, es, pt, ja, ko) via YouTube API."""
    if not video_id or not title or not os.environ.get("GEMINI_API_KEY", "").strip():
        return False
    import main as engine

    lang_desc = ", ".join(f"{code}={name}" for code, name in LOCALIZATION_LANGS.items())
    prompt = f"""
Translate this YouTube space video title and description naturally and idiomatically into 6 high-RPM languages: {lang_desc}.
Preserve ALL URLs (https://...), chapter timestamps (00:00), and proper astronomy names (James Webb, WASP-76b, K2-18b, TON 618, Pluto, NASA, CW-LRD-z10).
Keep every translated title under 95 characters and punchy for high CTR.

English Title: {title[:95]}
English Description:
{description[:2200]}

Return STRICT JSON with exact top-level keys "de", "fr", "es", "pt", "ja", "ko":
{{
  "de": {{"title": "...", "description": "..."}},
  "fr": {{"title": "...", "description": "..."}},
  "es": {{"title": "...", "description": "..."}},
  "pt": {{"title": "...", "description": "..."}},
  "ja": {{"title": "...", "description": "..."}},
  "ko": {{"title": "...", "description": "..."}}
}}
"""
    try:
        translated = engine.call_gemini_json(prompt, max_tokens=4096)
        loc_payload: dict[str, dict[str, str]] = {}
        for code in LOCALIZATION_LANGS:
            entry = translated.get(code)
            if isinstance(entry, dict) and entry.get("title"):
                loc_payload[code] = {
                    "title": str(entry["title"]).strip()[:98],
                    "description": str(entry.get("description") or description).strip()[:4800],
                }
        if not loc_payload:
            return False

        # Ensure defaultLanguage is set on snippet before updating localizations
        v_resp = youtube.videos().list(part="snippet,localizations", id=video_id).execute()
        items = v_resp.get("items") or []
        if not items:
            return False
        snippet = items[0]["snippet"]
        merged_locs = dict(items[0].get("localizations") or {})
        merged_locs.update(loc_payload)
        if not snippet.get("defaultLanguage"):
            snippet["defaultLanguage"] = "en"
            youtube.videos().update(
                part="snippet,localizations",
                body={"id": video_id, "snippet": snippet, "localizations": merged_locs},
            ).execute()
        else:
            youtube.videos().update(
                part="localizations",
                body={"id": video_id, "localizations": merged_locs},
            ).execute()
        print(f"[LOCALIZE] {len(loc_payload)} dil eklendi ({', '.join(loc_payload.keys())}): {video_id}")
        return True
    except Exception as err:
        print(f"[LOCALIZE] Uyarı ({video_id}): {err}")
        return False


def backfill_playlists_and_localizations(
    history: list[dict[str, Any]], dry_run: bool = False
) -> tuple[dict[str, str], int, int]:
    """Ensures 3 SEO playlists exist and retroactively adds + localizes up to 6 Space videos."""
    playlists: dict[str, str] = {}
    pl_count = 0
    loc_count = 0
    if dry_run:
        return playlists, 0, 0
    try:
        creds = get_oauth_credentials()
        youtube = build("youtube", "v3", credentials=creds)
        playlists = ensure_seo_playlists(youtube)
        dirty = False
        processed = 0
        for item in history:
            if item.get("niche") != "space" or not item.get("video_id"):
                continue
            if item.get("privacyStatus") == "unlisted":
                continue
            need_pl = not item.get("playlist_added")
            need_loc = not item.get("localized")
            if not (need_pl or need_loc):
                continue
            if processed >= 6:
                break
            vid = str(item["video_id"])
            mode = str(item.get("mode", "short"))
            pl_key = "sleep" if mode in {"sleep", "deep"} else ("long" if mode == "long" else "short")
            if need_pl and playlists.get(pl_key):
                if add_video_to_playlist(youtube, playlists[pl_key], vid):
                    item["playlist_added"] = True
                    pl_count += 1
                    dirty = True
            if need_loc:
                try:
                    vr = youtube.videos().list(part="snippet", id=vid).execute()
                    v_items = vr.get("items") or []
                    if v_items:
                        sn = v_items[0]["snippet"]
                        if localize_video_metadata(youtube, vid, str(sn.get("title", "")), str(sn.get("description", ""))):
                            item["localized"] = True
                            loc_count += 1
                            dirty = True
                except Exception as err:
                    print(f"[BACKFILL] Video metadata okuma uyarısı ({vid}): {err}")
            processed += 1
        if dirty:
            _save_video_history(history)
    except Exception as err:
        print(f"[BACKFILL] Uyarı: {err}")
    return playlists, pl_count, loc_count


def _parse_iso_utc(value: str) -> Optional[datetime]:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _hours_since(iso_ts: str, now: Optional[datetime] = None) -> float:
    dt = _parse_iso_utc(iso_ts)
    if not dt:
        return 0.0
    ref = now or datetime.now(timezone.utc)
    return max(0.0, (ref - dt).total_seconds() / 3600.0)


def get_oauth_credentials() -> Credentials:
    """Builds OAuth creds with scopes=None so both upload-only and Seviye 3 tokens work cleanly."""
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not (client_id and client_secret and refresh_token):
        raise RuntimeError("YouTube OAuth secrets are missing.")
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=None,
    )
    creds.refresh(Request())
    return creds


def load_channel_strategy() -> dict[str, Any]:
    if not CHANNEL_STRATEGY_FILE.exists():
        return {}
    try:
        data = json.loads(CHANNEL_STRATEGY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_channel_strategy(strategy: dict[str, Any]) -> None:
    CHANNEL_STRATEGY_FILE.write_text(
        json.dumps(strategy, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _load_video_history() -> list[dict[str, Any]]:
    if not VIDEO_HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(VIDEO_HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_video_history(history: list[dict[str, Any]]) -> None:
    VIDEO_HISTORY_FILE.write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _fetch_public_video_stats(video_id: str) -> dict[str, Any]:
    """Graceful Level-1 fallback reading public watch-page metrics when API scopes are upload-only."""
    url = f"https://www.youtube.com/watch?v={video_id}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        if not resp.ok:
            return {}
        html = resp.text
        views = 0
        likes = 0
        m_views = re.search(r'"viewCount"\s*:\s*"(\d+)"', html)
        if m_views:
            views = int(m_views.group(1))
        m_likes = re.search(r'"likeCount"\s*:\s*"(\d+)"', html)
        if m_likes:
            likes = int(m_likes.group(1))
        if not likes:
            m_like_lbl = re.search(r'like this video along with ([\d,]+) other', html, re.IGNORECASE)
            if m_like_lbl:
                likes = int(m_like_lbl.group(1).replace(",", ""))
        m_priv = re.search(r'"isUnlisted"\s*:\s*(true|false)', html)
        privacy = "unlisted" if (m_priv and m_priv.group(1) == "true") else "public"
        m_pub = re.search(r'"publishDate"\s*:\s*"([^"]+)"', html)
        pub_date = m_pub.group(1) if m_pub else ""
        return {
            "views": views,
            "likes": likes,
            "comments": 0,
            "privacyStatus": privacy,
            "publishedAt": pub_date,
        }
    except Exception:
        return {}


def _check_http_error_scope(err: Exception) -> bool:
    if isinstance(err, HttpError):
        status = getattr(err.resp, "status", 0)
        return status in {401, 403}
    msg = str(err).lower()
    return "insufficientpermissions" in msg or "forbidden" in msg or "403" in msg


def fetch_channel_telemetry(history: list[dict[str, Any]]) -> dict[str, Any]:
    """3-Tier telemetry collector: Data API v3 + Analytics API v2 + public fallback."""
    space_items = [
        item for item in history
        if item.get("niche") == "space" and item.get("video_id")
    ]
    video_ids = [str(item["video_id"]) for item in space_items]

    channel_stats: dict[str, Any] = {
        "subscribers": None,
        "total_views": None,
        "video_count": None,
        "title": "COSMIC PARADOX",
    }
    analytics_summary: dict[str, Any] = {
        "views_90d": 0,
        "watch_hours_90d": 0.0,
        "avg_view_duration_sec": 0.0,
        "avg_view_pct": 0.0,
        "subs_gained_90d": 0,
        "us_watch_share_pct": 0.0,
        "top_countries": [],
    }
    video_metrics: dict[str, dict[str, Any]] = {}
    has_data_api = False
    has_analytics_api = False
    has_write_scope = False

    creds: Optional[Credentials] = None
    try:
        creds = get_oauth_credentials()
        youtube = build("youtube", "v3", credentials=creds)
        ch_resp = youtube.channels().list(part="statistics,snippet", mine=True).execute()
        items = ch_resp.get("items") or []
        if items:
            ch = items[0]
            st = ch.get("statistics") or {}
            sn = ch.get("snippet") or {}
            channel_stats = {
                "subscribers": int(st.get("subscriberCount", 0)),
                "total_views": int(st.get("viewCount", 0)),
                "video_count": int(st.get("videoCount", 0)),
                "title": sn.get("title", "COSMIC PARADOX"),
            }
            has_data_api = True

        # Batch fetch Space video details (up to 50 IDs per request)
        for start in range(0, len(video_ids), 50):
            batch = video_ids[start : start + 50]
            if not batch:
                continue
            v_resp = youtube.videos().list(
                part="snippet,statistics,contentDetails,status",
                id=",".join(batch),
            ).execute()
            for v in v_resp.get("items") or []:
                vid = str(v["id"])
                st = v.get("statistics") or {}
                sn = v.get("snippet") or {}
                stt = v.get("status") or {}
                video_metrics[vid] = {
                    "video_id": vid,
                    "title": sn.get("title", ""),
                    "publishedAt": sn.get("publishedAt", ""),
                    "privacyStatus": stt.get("privacyStatus", "public"),
                    "views": int(st.get("viewCount", 0)),
                    "likes": int(st.get("likeCount", 0)),
                    "comments": int(st.get("commentCount", 0)),
                    "watch_minutes": 0.0,
                    "avg_view_duration_sec": 0.0,
                    "avg_view_pct": 0.0,
                    "subs_gained": 0,
                }
    except Exception as err:
        if _check_http_error_scope(err):
            print("[OPTIMIZE] YouTube Data API okuma izni henüz eklenmemiş (Seviye 1 genel veri modunda devam ediliyor).")
        else:
            print(f"[OPTIMIZE] YouTube Data API uyarısı: {err}")

    # Tier B: YouTube Analytics API v2 (last 90 days)
    if creds is not None and has_data_api:
        try:
            yta = build("youtubeAnalytics", "v2", credentials=creds)
            end_d = datetime.now(timezone.utc).date()
            start_d = end_d - timedelta(days=90)
            s_str, e_str = start_d.isoformat(), end_d.isoformat()

            ch_an = yta.reports().query(
                ids="channel==MINE",
                startDate=s_str,
                endDate=e_str,
                metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained",
            ).execute()
            rows = ch_an.get("rows") or []
            if rows:
                r = rows[0]
                analytics_summary["views_90d"] = int(r[0] or 0)
                analytics_summary["watch_hours_90d"] = round(float(r[1] or 0.0) / 60.0, 2)
                analytics_summary["avg_view_duration_sec"] = round(float(r[2] or 0.0), 1)
                analytics_summary["avg_view_pct"] = round(float(r[3] or 0.0), 1)
                analytics_summary["subs_gained_90d"] = int(r[4] or 0)

            # Top countries share
            geo_an = yta.reports().query(
                ids="channel==MINE",
                startDate=s_str,
                endDate=e_str,
                dimensions="country",
                metrics="estimatedMinutesWatched,views",
                sort="-estimatedMinutesWatched",
                maxResults=5,
            ).execute()
            geo_rows = geo_an.get("rows") or []
            total_geo_min = sum(float(gr[1] or 0.0) for gr in geo_rows) or 1.0
            top_countries = []
            us_share = 0.0
            for gr in geo_rows:
                cc = str(gr[0])
                share = round((float(gr[1] or 0.0) / total_geo_min) * 100.0, 1)
                top_countries.append({"country": cc, "watch_share_pct": share, "views": int(gr[2] or 0)})
                if cc == "US":
                    us_share = share
            analytics_summary["top_countries"] = top_countries
            analytics_summary["us_watch_share_pct"] = us_share

            # Per-video metrics for Space videos
            if video_ids:
                vid_filter = "video==" + ",".join(video_ids[:50])
                v_an = yta.reports().query(
                    ids="channel==MINE",
                    startDate=s_str,
                    endDate=e_str,
                    dimensions="video",
                    filters=vid_filter,
                    metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained",
                    maxResults=50,
                ).execute()
                for vr in v_an.get("rows") or []:
                    vid = str(vr[0])
                    entry = video_metrics.setdefault(vid, {"video_id": vid})
                    entry["views"] = max(int(entry.get("views", 0)), int(vr[1] or 0))
                    entry["watch_minutes"] = round(float(vr[2] or 0.0), 2)
                    entry["avg_view_duration_sec"] = round(float(vr[3] or 0.0), 1)
                    entry["avg_view_pct"] = round(float(vr[4] or 0.0), 1)
                    entry["subs_gained"] = int(vr[5] or 0)
            has_analytics_api = True
        except Exception as err:
            if _check_http_error_scope(err):
                print("[OPTIMIZE] YouTube Analytics API izni yok veya API etkinleştirilmemiş.")
            else:
                print(f"[OPTIMIZE] YouTube Analytics API uyarısı: {err}")

    # Tier C: Public watch-page fallback for any Space video missing Data API metrics
    for item in space_items:
        vid = str(item["video_id"])
        if vid not in video_metrics:
            pub = _fetch_public_video_stats(vid)
            video_metrics[vid] = {
                "video_id": vid,
                "title": item.get("title", ""),
                "publishedAt": pub.get("publishedAt") or item.get("created_at", ""),
                "privacyStatus": pub.get("privacyStatus", "public"),
                "views": int(pub.get("views", 0)),
                "likes": int(pub.get("likes", 0)),
                "comments": int(pub.get("comments", 0)),
                "watch_minutes": 0.0,
                "avg_view_duration_sec": 0.0,
                "avg_view_pct": 0.0,
                "subs_gained": 0,
            }

    # Check if token likely supports force-ssl updates (non-destructive probe via commentThreads or granted scope info)
    granted_scopes = set(getattr(creds, "scopes", None) or []) if creds else set()
    if "https://www.googleapis.com/auth/youtube.force-ssl" in granted_scopes:
        has_write_scope = True
    elif has_analytics_api:
        # When Analytics + Data API succeed, rescue attempt itself will cleanly verify force-ssl
        has_write_scope = True

    if has_data_api and has_analytics_api and has_write_scope:
        api_level = "level_3_full"
    elif has_data_api and has_analytics_api:
        api_level = "level_2_analytics"
    elif has_data_api:
        api_level = "level_1_data_api"
    else:
        api_level = "level_1_public"

    return {
        "api_level": api_level,
        "has_data_api": has_data_api,
        "has_analytics_api": has_analytics_api,
        "channel_stats": channel_stats,
        "analytics_summary": analytics_summary,
        "video_metrics": video_metrics,
        "space_items": space_items,
    }


def is_rescue_eligible(
    item: dict[str, Any],
    metric: dict[str, Any],
    now: Optional[datetime] = None,
) -> bool:
    """Strict 72h–21d gate so we only rescue public underperforming Space long/sleep documentaries."""
    if item.get("niche") != "space":
        return False
    if item.get("mode") not in {"long", "sleep"}:
        return False
    if metric.get("privacyStatus", "public") != "public":
        return False

    ref_now = now or datetime.now(timezone.utc)
    pub_ts = metric.get("publishedAt") or item.get("created_at", "")
    hours_old = _hours_since(pub_ts, now=ref_now)
    if hours_old < 18.0 or hours_old > 504.0:
        return False

    rescue_count = int(item.get("rescue_count", 0))
    if rescue_count >= 2:
        return False
    last_rescued = item.get("last_rescued_at", "")
    if last_rescued and _hours_since(last_rescued, now=ref_now) < 36.0:
        return False

    views = int(metric.get("views", 0))
    if hours_old >= 18.0 and views < 20:
        return True
    if hours_old >= 48.0 and views < 25:
        return True
    if hours_old >= 72.0 and views < 35:
        return True
    if hours_old >= 120.0 and views < 80:
        return True
    return False


def _score_video(item: dict[str, Any], metric: dict[str, Any], has_analytics: bool) -> float:
    views = int(metric.get("views", 0))
    likes = int(metric.get("likes", 0))
    hours_old = max(1.0, _hours_since(metric.get("publishedAt") or item.get("created_at", "")))
    velocity = views / hours_old
    if has_analytics:
        watch_min = float(metric.get("watch_minutes", 0.0))
        ret_pct = float(metric.get("avg_view_pct", 0.0))
        subs = int(metric.get("subs_gained", 0))
        return round(watch_min * 3.0 + subs * 18.0 + ret_pct * 0.8 + velocity * 5.0 + views * 0.08, 2)
    like_ratio = (likes / views) if views > 0 else 0.0
    return round(views * 1.0 + velocity * 14.0 + like_ratio * 250.0, 2)


def rescue_underperforming_videos(
    telemetry: dict[str, Any],
    history: list[dict[str, Any]],
    dry_run: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Re-packages up to 2 underperforming public Space long/sleep videos per optimization cycle."""
    import main as engine

    video_metrics = telemetry.get("video_metrics", {})
    candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for item in history:
        vid = str(item.get("video_id", ""))
        if not vid:
            continue
        metric = video_metrics.get(vid, {})
        if is_rescue_eligible(item, metric):
            candidates.append((item, metric))

    if not candidates:
        return [], []

    # Pick the oldest eligible underperformers first (up to 2 per cycle)
    candidates.sort(key=lambda pair: pair[0].get("created_at", ""))
    pending_all: list[dict[str, Any]] = []
    completed_all: list[dict[str, Any]] = []

    for target_item, target_metric in candidates[:2]:
        vid = str(target_item["video_id"])
        old_title = str(target_item.get("title", "")).strip()
        mode = str(target_item.get("mode", "long"))
        is_sleep = mode == "sleep"

        print(f"[RESCUE] Aday bulundu: {vid} | '{old_title}' | {target_metric.get('views', 0)} izlenme")

        style_rule = (
            "Must include 'Fall Asleep' or 'Black Screen' and the runtime hours cleanly under 68 chars."
            if is_sleep
            else "Use an active high-curiosity story/mystery hook anchored to real space physics, strictly under 68 chars."
        )
        prompt = f"""
You are a YouTube packaging & CTR optimization expert for the deep-space channel "COSMIC PARADOX".
This published {"Space Documentary for Sleep" if is_sleep else "Deep Space Documentary"} underperformed:
- Current Title: "{old_title}"
- Topic: "{target_item.get('topic', '')}"
- Views so far: {target_metric.get('views', 0)}
- Average View Duration: {target_metric.get('avg_view_duration_sec', 0)} seconds

Produce a DRAMATICALLY stronger, high-CTR replacement package for THIS EXACT VIDEO.
CRITICAL TOPIC-ACCURACY RULE: "new_title", "thumbnail_text", and "thumbnail_query" MUST describe the EXACT planet, star, black hole, or discovery named in Current Title & Topic above! NEVER invent an unrelated object or theme (e.g. never change a molten-iron exoplanet into icy moons or oceans). Keep the video's core subject 100% intact.
{style_rule}
Return STRICT JSON:
{{
  "new_title": "Compelling replacement title STRICTLY under 68 chars (must clearly differ from Current Title)",
  "thumbnail_text": "1 to 2 MASSIVE UPPERCASE words (max 13 chars)",
  "thumbnail_query": "short 1-2 word NASA query for bright vivid space imagery (e.g. carina nebula, webb galaxy, saturn, black hole)"
}}
"""
        try:
            pkg = engine.call_gemini_json(prompt, max_tokens=2048)
        except Exception as err:
            print(f"[RESCUE] Gemini yeni paket üretemedi ({vid}): {err}")
            continue

        new_title = str(pkg.get("new_title", "")).strip()[:68].rstrip(" —-–:|,(")
        thumb_text = str(pkg.get("thumbnail_text", "DEEP SLEEP" if is_sleep else "COSMIC ABYSS")).strip()
        thumb_query = str(pkg.get("thumbnail_query", "carina nebula")).strip()
        if not new_title or new_title.lower() == old_title.lower():
            continue

        pending_entry = {
            "video_id": vid,
            "old_title": old_title,
            "suggested_title": new_title,
            "thumbnail_text": thumb_text,
            "thumbnail_query": thumb_query,
            "views_at_check": int(target_metric.get("views", 0)),
            "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

        if dry_run:
            print(f"[RESCUE][DRY_RUN] Güncelleme simüle edildi: '{old_title}' -> '{new_title}'")
            pending_all.append(pending_entry)
            continue

        try:
            preserve_thumb = bool(target_item.get("preserve_thumbnail"))
            thumb_path = engine.WORK_DIR / f"rescue_{vid}.jpg"
            if not preserve_thumb:
                engine.create_high_ctr_thumbnail(thumb_query, thumb_text, thumb_path, is_sleep=is_sleep)

            creds = get_oauth_credentials()
            youtube = build("youtube", "v3", credentials=creds)
            current_resp = youtube.videos().list(part="snippet", id=vid).execute()
            c_items = current_resp.get("items") or []
            if not c_items:
                pending_all.append(pending_entry)
                continue

            snippet = c_items[0]["snippet"]
            snippet["title"] = new_title
            snippet["categoryId"] = str(snippet.get("categoryId") or "28")
            snippet["defaultLanguage"] = "en"
            snippet["defaultAudioLanguage"] = "en"
            youtube.videos().update(part="snippet", body={"id": vid, "snippet": snippet}).execute()
            if not preserve_thumb:
                youtube.thumbnails().set(
                    videoId=vid,
                    media_body=MediaFileUpload(str(thumb_path), mimetype="image/jpeg"),
                ).execute()

            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            for h_item in history:
                if str(h_item.get("video_id")) == vid:
                    prev = list(h_item.get("previous_titles") or [])
                    prev.append(old_title)
                    h_item["previous_titles"] = prev[-5:]
                    h_item["title"] = new_title
                    h_item["rescue_count"] = int(h_item.get("rescue_count", 0)) + 1
                    h_item["last_rescued_at"] = now_str
                    break
            _save_video_history(history)
            try:
                localize_video_metadata(youtube, vid, new_title, str(snippet.get("description", "")))
            except Exception as loc_err:
                print(f"[RESCUE] Lokalizasyon güncelleme uyarısı: {loc_err}")
            print(f"[RESCUE] BAŞARILI! '{old_title}' -> '{new_title}' (preserve_thumb={preserve_thumb}, lokalizasyon güncellendi).")
            completed_all.append({**pending_entry, "applied_at": now_str})
        except Exception as err:
            if _check_http_error_scope(err):
                print("[RESCUE] Yazma izni (youtube.force-ssl) henüz yok — öneri channel_strategy.json 'pending_rescues' içine kaydedildi.")
            else:
                print(f"[RESCUE] Güncelleme hatası ({vid}): {err}")
            pending_all.append(pending_entry)

    return pending_all, completed_all


def repackage_videos_from_manifest(
    manifest_path: Path, dry_run: bool = False
) -> list[dict[str, Any]]:
    """Applies bespoke Nano Banana thumbnails + <=68-char titles + en language flags from JSON manifest."""
    import main as engine

    if not manifest_path.exists():
        raise FileNotFoundError(f"Repackage manifest not found: {manifest_path}")
    entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("Repackage manifest must be a non-empty JSON list.")

    history = _load_video_history()
    creds = get_oauth_credentials()
    youtube = build("youtube", "v3", credentials=creds)
    results: list[dict[str, Any]] = []
    dirty = False

    for entry in entries:
        vid = str(entry.get("video_id", "")).strip()
        new_title = str(entry.get("new_title", "")).strip()[:95]
        thumb_text = str(entry.get("thumbnail_text", "")).strip()
        bg_file = Path(str(entry.get("bg_file", "")))
        is_sleep = bool(entry.get("is_sleep", False))
        keep_thumbnail = bool(entry.get("keep_thumbnail", False))
        strip_sleep_tags = bool(entry.get("strip_sleep_tags", False))
        badge_text = str(entry.get("badge_text", "")).strip() or None
        if not vid:
            continue

        thumb_path = engine.WORK_DIR / f"repack_{vid}.jpg"
        if not keep_thumbnail:
            engine.create_high_ctr_thumbnail(
                "",
                thumb_text,
                thumb_path,
                is_sleep=is_sleep,
                bg_override=bg_file if bg_file.exists() else None,
                badge_override=badge_text,
            )
        if dry_run:
            print(f"[REPACKAGE][DRY_RUN] {vid} -> '{new_title or '(keep)'}' | keep_thumb={keep_thumbnail} | strip_sleep={strip_sleep_tags}")
            results.append({"video_id": vid, "new_title": new_title, "dry_run": True})
            continue

        current_resp = youtube.videos().list(part="snippet", id=vid).execute()
        c_items = current_resp.get("items") or []
        if not c_items:
            print(f"[REPACKAGE] Video bulunamadı: {vid}")
            continue
        snippet = c_items[0]["snippet"]
        old_title = str(snippet.get("title", "")).strip()
        applied_title = new_title or old_title
        snippet["title"] = applied_title
        snippet["categoryId"] = str(snippet.get("categoryId") or "28")
        snippet["defaultLanguage"] = "en"
        snippet["defaultAudioLanguage"] = "en"
        if strip_sleep_tags and snippet.get("description"):
            desc = str(snippet["description"])
            desc = desc.replace("#spaceforsleep", "#jameswebb #astrophysics")
            desc = desc.replace(
                "and sleep journeys.",
                "and breaking NASA & James Webb investigations.",
            )
            desc = desc.replace("and sleep journeys", "and breaking space investigations")
            desc = desc.replace(
                "Continue Drifting Through Space:",
                "Watch More Breaking Space Documentaries:",
            )
            snippet["description"] = desc
        youtube.videos().update(part="snippet", body={"id": vid, "snippet": snippet}).execute()
        if not keep_thumbnail:
            youtube.thumbnails().set(
                videoId=vid,
                media_body=MediaFileUpload(str(thumb_path), mimetype="image/jpeg"),
            ).execute()
        if not keep_thumbnail or applied_title != old_title:
            try:
                localize_video_metadata(youtube, vid, applied_title, str(snippet.get("description", "")))
            except Exception as loc_err:
                print(f"[REPACKAGE] Lokalizasyon uyarısı ({vid}): {loc_err}")

        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for h_item in history:
            if str(h_item.get("video_id")) == vid:
                prev = list(h_item.get("previous_titles") or [])
                if old_title and old_title not in prev:
                    prev.append(old_title)
                h_item["previous_titles"] = prev[-5:]
                h_item["title"] = applied_title
                if not keep_thumbnail or applied_title != old_title:
                    h_item["rescue_count"] = int(h_item.get("rescue_count", 0)) + 1
                if bool(entry.get("preserve_thumbnail")) or (not keep_thumbnail and bg_file.exists()):
                    h_item["preserve_thumbnail"] = True
                h_item["last_rescued_at"] = now_str
                dirty = True
                break
        print(f"[REPACKAGE] BAŞARILI: {vid} | '{old_title}' -> '{applied_title}' (keep_thumb={keep_thumbnail}, strip_sleep={strip_sleep_tags})")
        results.append({"video_id": vid, "old_title": old_title, "new_title": applied_title})

    if dirty and not dry_run:
        _save_video_history(history)
    return results


def synthesize_strategy(
    telemetry: dict[str, Any],
    history: list[dict[str, Any]],
    pending_rescues: list[dict[str, Any]],
    completed_rescues: list[dict[str, Any]],
) -> dict[str, Any]:
    """Computes composite monetization velocity scores and writes actionable channel_strategy.json."""
    import main as engine

    has_analytics = bool(telemetry.get("has_analytics_api"))
    ch_stats = telemetry.get("channel_stats", {})
    an_sum = telemetry.get("analytics_summary", {})
    v_metrics = telemetry.get("video_metrics", {})

    long_rows: list[dict[str, Any]] = []
    short_rows: list[dict[str, Any]] = []
    voice_scores: dict[str, list[float]] = {}

    for item in telemetry.get("space_items", []):
        vid = str(item.get("video_id", ""))
        metric = v_metrics.get(vid, {})
        if item.get("privacyStatus") == "unlisted" or metric.get("privacyStatus") == "unlisted":
            continue
        score = _score_video(item, metric, has_analytics)
        row = {
            "video_id": vid,
            "title": item.get("title", ""),
            "topic": item.get("topic", ""),
            "mode": item.get("mode", "short"),
            "sim_type": item.get("sim_type", ""),
            "voice": item.get("voice", ""),
            "archetype": item.get("archetype", ""),
            "views": int(metric.get("views", 0)),
            "likes": int(metric.get("likes", 0)),
            "watch_minutes": float(metric.get("watch_minutes", 0.0)),
            "avg_view_pct": float(metric.get("avg_view_pct", 0.0)),
            "subs_gained": int(metric.get("subs_gained", 0)),
            "score": score,
        }
        if row["mode"] in {"long", "sleep"}:
            long_rows.append(row)
        else:
            short_rows.append(row)
        if row["voice"]:
            voice_scores.setdefault(row["voice"], []).append(score)

    long_rows.sort(key=lambda r: r["score"], reverse=True)
    short_rows.sort(key=lambda r: r["score"], reverse=True)

    preferred_voice = ""
    if voice_scores:
        gemini_scores = {k: v for k, v in voice_scores.items() if k.startswith("gemini:")}
        pool = gemini_scores if gemini_scores else {k: v for k, v in voice_scores.items() if "ryan" not in k.lower()}
        if not pool:
            pool = voice_scores
        preferred_voice = max(pool.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))[0]

    top_longs = long_rows[:3]
    bottom_longs = list(reversed(long_rows[-3:])) if len(long_rows) >= 3 else []
    top_shorts = short_rows[:4]
    bottom_shorts = list(reversed(short_rows[-3:])) if len(short_rows) >= 4 else []

    existing = load_channel_strategy()
    prev_completed = list(existing.get("completed_rescues") or [])
    all_completed = (prev_completed + completed_rescues)[-20:]

    strategy: dict[str, Any] = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "api_level": telemetry.get("api_level", "level_1_public"),
        "monetization_progress": {
            "subscribers": ch_stats.get("subscribers"),
            "target_subs": 1000,
            "watch_hours_90d": an_sum.get("watch_hours_90d", 0.0),
            "target_watch_hours": 4000,
            "avg_view_duration_sec": an_sum.get("avg_view_duration_sec", 0.0),
            "avg_view_pct": an_sum.get("avg_view_pct", 0.0),
            "us_watch_share_pct": an_sum.get("us_watch_share_pct", 0.0),
            "top_countries": an_sum.get("top_countries", []),
        },
        "top_longs": top_longs,
        "bottom_longs": bottom_longs,
        "top_shorts": top_shorts,
        "bottom_shorts": bottom_shorts,
        "double_down_topics": [
            "Live 30fps astrophysics simulations (gravity drop races, black hole time dilation, logarithmic scale zoom)",
            "Extreme exoplanets & violent cosmic anomalies (molten iron rain, glass wind, rogue planets, tidal disruption)",
            "High-craft 12-15 minute animated investigative documentaries with Net Information Gain",
        ],
        "avoid_patterns": [
            "Static 3-hour black screen sleep dumps (high YPP Inauthentic Content rejection risk + 0 watch time)",
            "Generic static slideshow Shorts without live motion on Frame 0",
            "Vague poetic titles without a concrete named planet, black hole, or measurable shock",
        ],
        "preferred_short_hooks": [
            "Interactive prediction over live moving physics simulation ('Watch which world wins this 100m drop')",
            "Relativistic visual contrast ('Watch Earth's clock during 60 seconds near a black hole')",
            "Binary quiz/comment trigger to lift like & comment ratio",
        ],
        "preferred_long_hooks": [
            "Named Cosmic Anomaly + Scientific Paradox (<=66 chars, zero truncation)",
            "Investigative Discovery Mystery ('The Star Older Than the Universe', 'Why Nothing Exists Inside...')",
        ],
        "preferred_voice": preferred_voice or "gemini:Charon",
        "sequel_candidate": (top_longs[0] if (top_longs and top_longs[0]["views"] >= 50) else None),
        "weekly_diagnosis": (
            "V10 Anti-Slop Engine active: prioritizing 30fps procedural simulation Shorts + 3x/week animated 12-15m "
            "space documentaries to reach 1,000 subs & 4,000 watch hours safely before the Feb 1, 2027 YPP threshold hike."
        ),
        "pending_rescues": pending_rescues,
        "completed_rescues": all_completed,
    }

    total_space_videos = len(long_rows) + len(short_rows)
    if total_space_videos >= 2 and os.environ.get("GEMINI_API_KEY", "").strip():
        try:
            prompt = f"""
You are the autonomous Chief Growth Strategist for the English deep-space YouTube channel "COSMIC PARADOX".
URGENT MISSION: Reach 1,000 subscribers and 4,000 qualified long-form watch hours BEFORE February 1, 2027 (when YPP doubles to 8,000 hours),
while staying 100% compliant with YouTube's strict "Inauthentic Content" policy (NEVER recommend passive black-screen sleep loops or static slideshows!).
We run V10 30fps procedural astrophysics simulation Shorts (sim_type: gravity_drop, time_dilation, scale_zoom, orbital_nbody, survival_gauge, telemetry_diagram)
and 3x/week high-craft 12-15 minute animated science documentaries.

API Level: {strategy['api_level']}
Monetization Progress: {json.dumps(strategy['monetization_progress'])}
Top Space Long Videos: {json.dumps(top_longs)}
Weak Space Long Videos: {json.dumps(bottom_longs)}
Top Space Shorts: {json.dumps(top_shorts)}
Weak Space Shorts: {json.dumps(bottom_shorts)}

Return STRICT JSON:
{{
  "double_down_topics": ["3-5 specific winning cosmic simulation & investigative documentary topics to prioritize"],
  "avoid_patterns": ["2-4 specific weak patterns to avoid (always include passive black-screen sleep dumps)"],
  "preferred_short_hooks": ["2-3 winning live-simulation Shorts hook formulas that boost >70% stayed-to-watch & likes"],
  "preferred_long_hooks": ["2-3 winning <=66-char investigative documentary title formulas"],
  "weekly_diagnosis": "2 concise plain sentences summarizing what is working and the #1 priority for next week."
}}
"""
            ai_strat = engine.call_gemini_json(prompt, max_tokens=2048)
            for key in [
                "double_down_topics",
                "avoid_patterns",
                "preferred_short_hooks",
                "preferred_long_hooks",
                "weekly_diagnosis",
            ]:
                val = ai_strat.get(key)
                if val:
                    strategy[key] = val
        except Exception as err:
            print(f"[OPTIMIZE] Gemini strateji özeti uyarısı (varsayılan strateji korundu): {err}")

    return strategy


def format_strategy_prompt_block(strategy: dict[str, Any], mode: str = "short") -> str:
    """Formats live channel_strategy.json feedback cleanly for injection into Gemini script prompts."""
    if not strategy:
        return ""
    lines = ["LIVE CHANNEL PERFORMANCE FEEDBACK (follow closely to maximize growth & watch hours):"]
    dd = strategy.get("double_down_topics") or []
    if dd:
        lines.append("- DOUBLE DOWN ON: " + " | ".join(str(x) for x in dd[:4]))
    av = strategy.get("avoid_patterns") or []
    if av:
        lines.append("- AVOID THESE WEAK PATTERNS: " + " | ".join(str(x) for x in av[:3]))
    hooks = strategy.get("preferred_short_hooks" if mode == "short" else "preferred_long_hooks") or []
    if hooks:
        lines.append("- WINNING HOOK STYLES: " + " | ".join(str(x) for x in hooks[:3]))
    seq = strategy.get("sequel_candidate")
    if isinstance(seq, dict) and seq.get("title") and mode in {"long", "sleep"}:
        lines.append(
            f"- BREAKOUT SEQUEL OPPORTUNITY: '{seq['title']}' ({seq.get('views', 0)} views) is performing well — consider a fresh companion angle without repeating the topic."
        )
    return "\n".join(lines)


def generate_community_polls(
    strategy: dict[str, Any], history: list[dict[str, Any]], dry_run: bool = False
) -> list[dict[str, Any]]:
    """Generates 3 ready-to-post YouTube Community Tab Polls/Quizzes to harvest free non-subscriber impressions."""
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        return []
    import main as engine

    longs = [
        x for x in history
        if x.get("niche") == "space" and x.get("mode") == "long" and x.get("privacyStatus", "public") != "unlisted"
    ]
    latest_long = longs[-1] if longs else None
    long_link = f"https://youtu.be/{latest_long['video_id']}" if latest_long else ""
    long_title = latest_long.get("title", "") if latest_long else ""

    prompt = f"""
You are the community growth strategist for the English YouTube space channel "COSMIC PARADOX".
Generate 3 viral YouTube Community Tab Polls / Quizzes designed to trigger massive non-subscriber Home & Shorts feed impressions.
Each poll must have a punchy 1-sentence space curiosity question (quiz or impossible choice), 4 crisp poll options (<=45 chars each),
and a 1-sentence follow-up comment revealing the astonishing answer{f' + naturally referencing our documentary "{long_title}" ({long_link})' if long_link else ''}.

Winning themes: {json.dumps(strategy.get("double_down_topics", []))}

Return STRICT JSON:
{{
  "polls": [
    {{
      "type": "quiz" or "poll",
      "question": "Punchy space question",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "answer_comment": "Mind-blowing explanation + optional video link"
    }}
  ]
}}
"""
    try:
        data = engine.call_gemini_json(prompt, max_tokens=2048)
        polls = list(data.get("polls") or [])[:3]
        if polls and not dry_run:
            Path("community_posts.json").write_text(
                json.dumps(
                    {
                        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "featured_long_video": long_link,
                        "polls": polls,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            print(f"[COMMUNITY] {len(polls)} adet hazır Topluluk Anketi/Quiz community_posts.json dosyasına yazıldı.")
        return polls
    except Exception as err:
        print(f"[COMMUNITY] Anket üretim uyarısı (non-fatal): {err}")
        return []


def ensure_channel_branding_and_storefront(
    youtube: Any,
    history: list[dict[str, Any]],
    strategy: dict[str, Any],
    dry_run: bool = False,
) -> dict[str, Any]:
    """V12 Agent 1: Installs Subscribe watermark via API + sets unsubscribedTrailer & description."""
    result: dict[str, Any] = {
        "channel_id": "",
        "watermark_installed": bool(strategy.get("watermark_installed", False)),
        "trailer_set": "",
        "description_updated": False,
    }
    public_longs = [
        x for x in history
        if x.get("niche") == "space"
        and x.get("mode") == "long"
        and x.get("privacyStatus", "public") != "unlisted"
        and x.get("video_id")
    ]
    featured_long_id = str(public_longs[-1]["video_id"]) if public_longs else ""

    try:
        ch_resp = youtube.channels().list(part="id,brandingSettings", mine=True).execute()
        items = ch_resp.get("items") or []
        if not items:
            return result
        ch_id = str(items[0]["id"])
        result["channel_id"] = ch_id
        branding = dict(items[0].get("brandingSettings") or {})
        ch_cfg = dict(branding.get("channel") or {})

        # 1) Programmatic Subscribe Watermark (150x150 PNG via direct REST multipart upload)
        wm_path = Path("brand/subscribe_watermark.png")
        if wm_path.exists() and not result["watermark_installed"]:
            if dry_run:
                print(f"[BRANDING][DRY_RUN] watermarks.set REST upload simüle edildi: {ch_id}")
            else:
                try:
                    wm_creds = get_oauth_credentials()
                    access_token = wm_creds.token
                    boundary = "cosmic_paradox_wm_boundary_2026"
                    meta_json = json.dumps(
                        {
                            "timing": {"type": "offsetFromStart", "offsetMs": 0},
                            "position": {"type": "corner", "cornerPosition": "bottomRight"},
                        }
                    ).encode("utf-8")
                    wm_bytes = wm_path.read_bytes()
                    mp_body = (
                        f"--{boundary}\r\n"
                        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
                    ).encode("utf-8") + meta_json + (
                        f"\r\n--{boundary}\r\n"
                        "Content-Type: image/png\r\n\r\n"
                    ).encode("utf-8") + wm_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
                    wm_resp = requests.post(
                        f"https://www.googleapis.com/upload/youtube/v3/watermarks/set?channelId={ch_id}&uploadType=multipart",
                        headers={
                            "Authorization": f"Bearer {access_token}",
                            "Content-Type": f"multipart/related; boundary={boundary}",
                        },
                        data=mp_body,
                        timeout=30,
                    )
                    wm_resp.raise_for_status()
                    result["watermark_installed"] = True
                    strategy["watermark_installed"] = True
                    print(f"[BRANDING] Subscribe video filigranı REST API ile yüklendi (HTTP {wm_resp.status_code}, Tüm video): {ch_id}")
                except Exception as wm_err:
                    print(f"[BRANDING] Filigran REST uyarısı (non-fatal): {wm_err}")

        # 2) Programmatic unsubscribedTrailer + channel description (never touch country!)
        changed = False
        if featured_long_id and ch_cfg.get("unsubscribedTrailer") != featured_long_id:
            ch_cfg["unsubscribedTrailer"] = featured_long_id
            changed = True
            result["trailer_set"] = featured_long_id
        cur_desc = str(ch_cfg.get("description") or "").strip()
        if len(cur_desc) < 60:
            ch_cfg["description"] = (
                "Breaking NASA & James Webb Space Telescope discoveries, live 30fps astrophysics simulations, "
                "and deep-space documentaries exploring black holes, extreme exoplanets, and cosmic anomalies. "
                "New Shorts daily & full investigations 4x/week."
            )
            changed = True
            result["description_updated"] = True
        if changed:
            branding["channel"] = ch_cfg
            if dry_run:
                print(f"[BRANDING][DRY_RUN] unsubscribedTrailer={featured_long_id} simüle edildi.")
            else:
                try:
                    youtube.channels().update(
                        part="brandingSettings",
                        body={"id": ch_id, "brandingSettings": branding},
                    ).execute()
                    print(f"[BRANDING] Kanal fragmanı güncellendi -> {featured_long_id}")
                except Exception as br_err:
                    print(f"[BRANDING] brandingSettings uyarısı (non-fatal): {br_err}")
    except Exception as err:
        print(f"[BRANDING] Kanal okuma uyarısı (non-fatal): {err}")
    return result


def reply_to_viewer_comments(
    youtube: Any,
    ch_id: str,
    history: list[dict[str, Any]],
    strategy: dict[str, Any],
    dry_run: bool = False,
) -> int:
    """V12 Agent 2: Replies warmly and scientifically to up to 5 unanswered viewer comments."""
    if not ch_id or not os.environ.get("GEMINI_API_KEY", "").strip():
        return 0
    import main as engine

    public_longs = [
        x for x in history
        if x.get("niche") == "space"
        and x.get("mode") == "long"
        and x.get("privacyStatus", "public") != "unlisted"
        and x.get("video_id")
    ]
    featured_long_id = str(public_longs[-1]["video_id"]) if public_longs else ""
    long_ids = {str(x["video_id"]) for x in public_longs}
    replied_ids = set(str(x) for x in (strategy.get("replied_comment_ids") or []))

    try:
        resp = youtube.commentThreads().list(
            allThreadsRelatedToChannelId=ch_id,
            part="snippet,replies",
            maxResults=25,
            order="time",
        ).execute()
    except Exception as err:
        print(f"[COMMENTS] Yorum okuma uyarısı (non-fatal): {err}")
        return 0

    pending: list[dict[str, str]] = []
    for thread in resp.get("items") or []:
        sn = thread.get("snippet") or {}
        top = sn.get("topLevelComment") or {}
        top_id = str(top.get("id") or "")
        top_sn = top.get("snippet") or {}
        author_ch = str((top_sn.get("authorChannelId") or {}).get("value") or "")
        vid = str(sn.get("videoId") or "")
        text = str(top_sn.get("textOriginal") or top_sn.get("textDisplay") or "").strip()
        if not top_id or not text or author_ch == ch_id or top_id in replied_ids:
            continue
        existing_replies = (thread.get("replies") or {}).get("comments") or []
        if any(
            str(((r.get("snippet") or {}).get("authorChannelId") or {}).get("value") or "") == ch_id
            for r in existing_replies
        ):
            continue
        pending.append(
            {
                "id": top_id,
                "video_id": vid,
                "is_short": "true" if vid not in long_ids else "false",
                "comment": text[:280],
            }
        )
        if len(pending) >= 5:
            break

    if not pending:
        return 0

    prompt = f"""
You are the thoughtful, enthusiastic astrophysicist host of the YouTube channel "COSMIC PARADOX".
Write concise, warm, scientifically sharp replies (1-2 sentences, strictly <=220 chars each, zero clichés, zero spam, no hashtags)
to these real viewer comments. If is_short=="true" and a reply naturally invites deeper curiosity, you may append:
"Full 9-min breakdown: https://youtu.be/{featured_long_id}" (only if relevant!).

Viewer comments:
{json.dumps(pending, ensure_ascii=False)}

Return STRICT JSON:
{{
  "replies": [
    {{"id": "<comment id>", "reply": "<concise reply>"}}
  ]
}}
"""
    try:
        data = engine.call_gemini_json(prompt, max_tokens=2048)
        reply_map = {
            str(r.get("id")): str(r.get("reply") or "").strip()[:260]
            for r in (data.get("replies") or [])
            if isinstance(r, dict) and r.get("id") and r.get("reply")
        }
    except Exception as err:
        print(f"[COMMENTS] Gemini yanıt üretim uyarısı (non-fatal): {err}")
        return 0

    posted = 0
    new_replied_list = list(strategy.get("replied_comment_ids") or [])
    for item in pending:
        cid = item["id"]
        r_txt = reply_map.get(cid, "")
        if not r_txt:
            continue
        if dry_run:
            print(f"[COMMENTS][DRY_RUN] {cid}: {r_txt}")
            posted += 1
            continue
        try:
            youtube.comments().insert(
                part="snippet",
                body={"snippet": {"parentId": cid, "textOriginal": r_txt}},
            ).execute()
            new_replied_list.append(cid)
            posted += 1
            print(f"[COMMENTS] Yanıtlandı ({cid}): {r_txt[:80]}")
        except Exception as post_err:
            print(f"[COMMENTS] Yanıt gönderme uyarısı ({cid}): {post_err}")

    if not dry_run and posted:
        strategy["replied_comment_ids"] = new_replied_list[-200:]
    return posted


def sync_shorts_funnel_links(
    youtube: Any,
    history: list[dict[str, Any]],
    featured_long_id: str,
    featured_long_title: str,
    dry_run: bool = False,
) -> int:
    """V12 Agent 3: Heals missing or unlisted Long links inside the 10 most recent public Space Shorts."""
    if not featured_long_id:
        return 0
    unlisted_ids = {
        str(x.get("video_id"))
        for x in history
        if x.get("privacyStatus") == "unlisted" and x.get("video_id")
    }
    unlisted_ids.update({"y54OcLPVHzQ", "1pQCW7LFvEI"})

    recent_shorts = [
        x for x in history
        if x.get("niche") == "space"
        and x.get("mode") == "short"
        and x.get("privacyStatus", "public") != "unlisted"
        and x.get("video_id")
    ][-10:]

    healed = 0
    for item in reversed(recent_shorts):
        if healed >= 4:
            break
        vid = str(item["video_id"])
        try:
            vr = youtube.videos().list(part="snippet", id=vid).execute()
            v_items = vr.get("items") or []
            if not v_items:
                continue
            snippet = v_items[0]["snippet"]
            desc = str(snippet.get("description") or "")
            has_dead = any(uid in desc for uid in unlisted_ids)
            has_any_link = "https://youtu.be/" in desc
            if has_any_link and not has_dead:
                continue
            new_desc = desc
            for uid in unlisted_ids:
                if uid in new_desc:
                    new_desc = new_desc.replace(uid, featured_long_id)
            if not has_any_link:
                footer = (
                    f"\n\nWatch the Full Space Documentary ({featured_long_title}): "
                    f"https://youtu.be/{featured_long_id}"
                )
                new_desc = (new_desc.rstrip() + footer)[:4850]
            if dry_run:
                print(f"[FUNNEL][DRY_RUN] Short açıklaması iyileştirilecek: {vid} -> {featured_long_id}")
                healed += 1
                continue
            snippet["description"] = new_desc
            snippet["categoryId"] = str(snippet.get("categoryId") or "28")
            snippet["defaultLanguage"] = snippet.get("defaultLanguage") or "en"
            snippet["defaultAudioLanguage"] = snippet.get("defaultAudioLanguage") or "en"
            youtube.videos().update(part="snippet", body={"id": vid, "snippet": snippet}).execute()
            healed += 1
            print(f"[FUNNEL] Short açıklama bağlantısı güncellendi: {vid} -> {featured_long_id}")
        except Exception as err:
            print(f"[FUNNEL] Uyarı ({vid}): {err}")
    return healed


def run_optimization_cycle(dry_run: bool = False) -> dict[str, Any]:
    """Full V12 autonomous growth cycle: telemetry -> branding/watermark/trailer -> comments -> funnel healing -> playlists/localization -> 18h rescue -> strategy -> polls."""
    history = _load_video_history()
    existing = load_channel_strategy()
    telemetry = fetch_channel_telemetry(history)
    print(
        f"[OPTIMIZE] API Seviyesi: {telemetry['api_level']} | "
        f"Takip edilen Uzay videosu: {len(telemetry['space_items'])} | "
        f"90g İzlenme Saati: {telemetry['analytics_summary'].get('watch_hours_90d', 0.0)}"
    )

    branding_status: dict[str, Any] = {}
    comments_replied = 0
    funnels_healed = 0
    public_longs = [
        x for x in history
        if x.get("niche") == "space"
        and x.get("mode") == "long"
        and x.get("privacyStatus", "public") != "unlisted"
        and x.get("video_id")
    ]
    featured_long_id = str(public_longs[-1]["video_id"]) if public_longs else ""
    featured_long_title = str(public_longs[-1].get("title", "Deep Space Documentary")) if public_longs else ""

    try:
        creds = get_oauth_credentials()
        youtube = build("youtube", "v3", credentials=creds)
        branding_status = ensure_channel_branding_and_storefront(
            youtube, history, existing, dry_run=dry_run
        )
        ch_id = str(branding_status.get("channel_id") or "")
        if ch_id:
            comments_replied = reply_to_viewer_comments(
                youtube, ch_id, history, existing, dry_run=dry_run
            )
        funnels_healed = sync_shorts_funnel_links(
            youtube, history, featured_long_id, featured_long_title, dry_run=dry_run
        )
    except Exception as v12_err:
        print(f"[OPTIMIZE][V12] Otonom büyüme ajanları uyarısı (non-fatal): {v12_err}")

    playlists, pl_added, localized = backfill_playlists_and_localizations(history, dry_run=dry_run)
    pending_rescues, completed_rescues = rescue_underperforming_videos(
        telemetry, history, dry_run=dry_run
    )
    strategy = synthesize_strategy(telemetry, history, pending_rescues, completed_rescues)
    strategy["playlists"] = playlists or dict(existing.get("playlists") or {})
    if existing.get("watermark_installed"):
        strategy["watermark_installed"] = True
    if existing.get("replied_comment_ids"):
        strategy["replied_comment_ids"] = list(existing["replied_comment_ids"])[-200:]
    polls = generate_community_polls(strategy, history, dry_run=dry_run)

    if dry_run:
        print("[OPTIMIZE][DRY_RUN] channel_strategy.json dosyasına yazılmadı.")
    else:
        save_channel_strategy(strategy)
        print(f"[OPTIMIZE] channel_strategy.json güncellendi ({strategy['api_level']}).")

    return {
        "api_level": strategy["api_level"],
        "space_videos": len(telemetry["space_items"]),
        "watermark_installed": bool(strategy.get("watermark_installed", False)),
        "trailer_set": branding_status.get("trailer_set", ""),
        "comments_replied": comments_replied,
        "funnels_healed": funnels_healed,
        "playlists": len(strategy["playlists"]),
        "playlists_backfilled": pl_added,
        "localized_backfilled": localized,
        "pending_rescues": len(pending_rescues),
        "completed_rescues": len(completed_rescues),
        "community_polls_generated": len(polls),
        "watch_hours_90d": strategy["monetization_progress"].get("watch_hours_90d", 0.0),
    }
