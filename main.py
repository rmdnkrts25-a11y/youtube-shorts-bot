from __future__ import annotations

import asyncio
import base64
import inspect
import json
import math
import os
import platform
import random
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageStat

# ==============================================================================
# COSMIC PARADOX (V10) — Anti-Slop 30fps Procedural Sim & Animated Doc Engine
# ==============================================================================

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY", "").strip()
FAL_KEY = os.environ.get("FAL_KEY", "").strip()
AMAZON_PARTNER_TAG = os.environ.get("AMAZON_PARTNER_TAG", "").strip()

YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
UNLIST_VIDEO_IDS = os.environ.get("UNLIST_VIDEO_IDS", "").strip()

_RAW_MODE = (os.environ.get("MODE") or os.environ.get("VIDEO_MODE") or "short").strip().lower()
MODE = "sleep" if _RAW_MODE == "deep" else _RAW_MODE
DRY_RUN = os.environ.get("DRY_RUN", "false").strip().lower() in {"1", "true", "yes"}

KOKORO_CACHE_DIR = Path(
    os.environ.get("KOKORO_CACHE_DIR", str(Path.home() / ".cache" / "kokoro"))
)

GEMINI_MODELS = [
    "gemini-3-flash-preview",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
]
_LAST_GEMINI_CALL_TS = 0.0


def _pace_gemini_call(min_gap: float = 13.0) -> None:
    """Spaces Gemini calls to stay safely under free-tier RPM limits."""
    global _LAST_GEMINI_CALL_TS
    now = time.monotonic()
    elapsed = now - _LAST_GEMINI_CALL_TS
    if _LAST_GEMINI_CALL_TS > 0.0 and elapsed < min_gap:
        time.sleep(min_gap - elapsed)
    _LAST_GEMINI_CALL_TS = time.monotonic()

# Top-graded documentary narrators from Kokoro-82M (free local CPU inference)
KOKORO_VOICES: list[tuple[str, str]] = [
    ("bm_george", "en-gb"),
    ("bm_fable", "en-gb"),
    ("am_michael", "en-us"),
    ("am_fenrir", "en-us"),
]

KOKORO_SLEEP_VOICES: list[tuple[str, str]] = [
    ("bm_george", "en-gb"),
    ("bm_fable", "en-gb"),
]

# Primary: Gemini 3.8 Native Studio TTS ($0 free tier via GEMINI_API_KEY)
GEMINI_TTS_MODELS = [
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
]
GEMINI_TTS_VOICES = ["Charon", "Orus", "Alnilam", "Sadaltager"]
GEMINI_TTS_SLEEP_VOICES = ["Enceladus", "Umbriel", "Schedar"]
GEMINI_IMAGE_MODELS = [
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-lite-image",
]
_GEMINI_TTS_AVAILABLE: Optional[bool] = None
_LAST_TTS_VOICE: str = ""
_LAST_TTS_ENGINE: str = ""

# Fallback: Microsoft Azure Neural Edge-TTS (US neural voices — en-GB-RyanNeural omitted due to ~0.95s dead pauses)
EDGE_VOICE_POOL = [
    "en-US-BrianNeural",
    "en-US-AndrewNeural",
    "en-US-ChristopherNeural",
]
EDGE_SLEEP_VOICE = "en-US-BrianNeural"

SHORT_TITLE_STYLES = [
    "Second-by-Second Cosmic Immersion (e.g. 'What Happens Every Second Inside a Black Hole Star', '1 Second After Falling Into a Neutron Star')",
    "99%-Wrong Cosmic Paradox / Ego Test (e.g. '99% of People Get This Black Hole Question Wrong', 'Why Light From the First Stars Breaks the Rules')",
    "Visceral Physics Limit / Breaking Discovery (e.g. 'Einstein's Gravity Just Hit an Impossible Wall', 'This Ancient Star Has Zero Oxygen Inside It')",
    "Extreme Scale / Survival Shock (e.g. '3 Newly Discovered Objects Too Massive To Exist', 'The Star Powered by a 10-Million-Sun Black Hole')",
]

LONG_TITLE_STYLES = [
    "Impossible Planet Story (e.g. 'The Planet That Breaks Every Law of Physics', 'The World Where It Rains Molten Iron')",
    "Active James Webb Mystery (e.g. 'What James Webb Just Saw at the Edge of Time', 'James Webb Found Galaxies Too Old to Exist')",
    "High-Stakes Cosmic Mystery (e.g. 'What Really Happens Inside a Supermassive Black Hole', 'Why Nothing Exists Inside the Boötes Void')",
    "Hidden Ocean World / Alien Life (e.g. 'What Could Be Alive Under Europa's 15-Mile Ice Shell', 'Trillions of Rogue Worlds Without a Sun')",
]

SLEEP_TITLE_STYLES = [
    "3 Hours of Space Facts to Fall Asleep To — {anchor}",
    "Space Documentary for Sleep (3 Hours) — {anchor}",
    "Fall Asleep Traveling Through {anchor} (3 Hours • Black Screen)",
    "3 Hours of Calm {anchor} Facts for Sleep (Black Screen)",
]

SLEEP_ANCHORS = [
    "Black Holes",
    "Deep Nebulae",
    "Saturn's Rings",
    "the Cosmic Void",
    "Rogue Planets",
    "the Edge of Space",
    "Ancient Starlight",
    "the Milky Way",
]

# 4 distinct editorial archetypes to pass YouTube's Inauthentic Content Swap-Test
SPACE_ARCHETYPES = [
    {
        "name": "Black Hole & Relativistic Physics Deep Dive",
        "direction": (
            "Explore extreme gravity, time dilation, event horizons, and Hawking radiation through vivid "
            "second-person thought experiments backed by real astrophysical scale and observations."
        ),
    },
    {
        "name": "James Webb & Cosmic Anomalies Investigation",
        "direction": (
            "Frame the episode as an investigative science documentary uncovering puzzling observations from "
            "JWST, Hubble, and deep-sky surveys—separating proven physics from haunting unanswered questions."
        ),
    },
    {
        "name": "Hostile Exoplanets & Hidden Ocean Moons",
        "direction": (
            "Transport the viewer across real cataloged alien worlds (hot Jupiters, rogue planets, Europa, "
            "Enceladus, Titan) contrasting brutal atmospheres with fragile pockets of potential habitability."
        ),
    },
    {
        "name": "Deep-Time Cosmic Journey & Scale Perspective",
        "direction": (
            "Trace an awe-inspiring voyage across light-years and billions of years—from Earth's quiet shore "
            "out past the Laniakea supercluster into the vast silence of cosmic expansion."
        ),
    },
]

NASA_FALLBACK_QUERIES = [
    "nebula",
    "galaxy",
    "black hole",
    "saturn",
    "jupiter",
    "supernova",
    "exoplanet",
    "hubble",
    "webb",
    "mars",
    "milky way",
    "star cluster",
]

FALLBACK_BROLL_QUERIES = [
    "nebula space",
    "galaxy stars",
    "planet orbit",
    "cosmos",
    "earth space",
    "solar system",
    "milky way night",
    "supernova",
]

# Reject non-cinematic NASA assets (pressers, people, diagrams, logos, patches, charts)
NASA_TEXT_BLACKLIST = {
    "press", "conference", "briefing", "engineer", "engineers", "technician",
    "technicians", "cleanroom", "clean room", "logo", "emblem", "patch", "badge",
    "insignia", "diagram", "chart", "graph", "plot", "infographic", "poster",
    "illustration chart", "schematic", "blueprint", "annotated", "label", "labels",
    "labeled", "map", "table", "spectrum", "spectroscopy", "meeting", "audience",
    "podium", "administrator", "director", "speech", "ceremony", "portrait of",
    "astronaut poses", "headshot", "selfie", "award", "signing", "panel", "media",
    "interview", "workshop", "classroom", "students", "kids", "building", "facility",
    "office", "laboratory", "lab bench", "truck", "hangar", "warehouse", "control room",
    "launch pad tour", "ribbon", "group photo", "team photo", "staff", "congress",
    "whiteboard", "slide", "presentation", "pdf", "poster", "flyer", "sticker",
    "screenshot", "comparison chart", "wavelength", "histogram",
}

NASA_VIDEO_EXTRA_BLACKLIST = {
    "interview", "talk", "q&a", "explains", "live", "telecon", "update", "brief",
    "webinar", "episode", "podcast", "roundtable", "panel", "news", "media",
    "press", "briefing", "tour", "hangar", "engineer", "astronaut talks",
    "downlink", "conference", "highlight reel", "mission control", "countdown clock",
    "shuttle", "launch", "rocket", "apollo", "discovery", "atlantis", "endeavour",
    "columbia", "challenger", "mission", "crew", "astronaut", "sts", "iss",
    "station", "history", "anniversary", "years of", "1990", "1980", "1970", "1960",
    "documentary", "trailer", "teaser", "caption", "subtitled", "narrated",
    "celebrat", "behind the scenes", "nasa tv", "launch pad", "liftoff", "takeoff",
    "countdown", "landing", "rover", "test", "facility",
}

NASA_VIDEO_REQUIRED_TERMS = {
    "animation", "visualization", "simulation", "flythrough", "fly-through",
    "timelapse", "time-lapse", "3d", "render", "nebula", "galaxy", "black hole",
    "exoplanet", "supernova", "pulsar", "quasar", "milky way",
}

BROLL_TAG_BLACKLIST = {
    "happy", "smile", "smiling", "office", "business", "corporate", "meeting",
    "family", "kids", "child", "baby", "beach", "sunny", "summer", "party",
    "dance", "fitness", "workout", "gym", "food", "cooking", "shopping",
    "wedding", "cartoon", "anime", "comedy", "dog", "cat", "cheerful",
    "fashion", "person", "people", "woman", "man", "girl", "boy",
    "volcano", "lava", "mountain", "forest", "trees", "city", "building",
    "road", "car", "water", "ocean", "sea", "river", "fire", "flame",
    "desert", "clouds", "sky", "sunset", "sunrise", "landscape", "nature",
    "flower", "animal", "bird",
}

BROLL_SPACE_REQUIRED_TAGS = {
    "space", "galaxy", "nebula", "stars", "universe", "cosmos", "planet",
    "astronomy", "milky", "solar", "black", "earth", "astronaut", "moon",
    "mars", "saturn", "jupiter", "supernova", "asteroid", "comet", "orbit",
}

ROMAN_NUMERALS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV"]

import analytics_brain
import blender_engine
import sim_engine

USED_TOPICS_FILE = Path("used_topics.txt")
VIDEO_HISTORY_FILE = Path("video_history.json")
CHANNEL_STRATEGY_FILE = Path("channel_strategy.json")
WORK_DIR = Path(tempfile.mkdtemp(prefix="cosmic_paradox_"))
PREVIEW_FRAMES_DIR = Path("preview_frames")

_GEMINI_IMAGE_AVAILABLE: Optional[bool] = None
_GEMINI_OMNI_AVAILABLE: Optional[bool] = (
    None if os.environ.get("ENABLE_OMNI_VIDEO", "false").strip().lower() in {"1", "true", "yes"} else False
)
_KOKORO_ENGINE_CACHE: dict[tuple[str, str], Any] = {}


def clean_spoken_script(raw_text: str) -> str:
    """Strips markdown, bracketed stage directions, URLs, and non-spoken formatting."""
    text = re.sub(r"\bSagittarius\s+A\*", "Sagittarius A Star", raw_text, flags=re.IGNORECASE)
    text = re.sub(r"\[[^\]]{1,40}\]", " ", text)
    text = re.sub(r"\((?:pause|beat|music|sfx|whisper|sigh)[^)]*\)", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"https?://\S+", " ", text)
    text = (
        text.replace("**", "")
        .replace("##", "")
        .replace("#", "")
        .replace("*", "")
        .replace("_", " ")
    )
    paragraphs = [
        " ".join(line.split())
        for line in re.split(r"\n\s*\n", text)
        if line.strip()
    ]
    return "\n\n".join(paragraphs).strip()


def normalize_spoken_english_for_tts(raw_text: str) -> str:
    """Expands astronomy catalog codes, acronyms, and symbols into crisp natural spoken English."""
    text = clean_spoken_script(raw_text)
    replacements = [
        (r"\bJWST\b", "James Webb Space Telescope"),
        (r"\bBo[öo]tes\b", "Bo-oh-tees"),
        (r"\bTON[\s-]?618\b", "Ton six eighteen"),
        (r"\bWASP[\s-]?(\d+)([a-zA-Z])\b", r"Wasp \1 \2"),
        (r"\bK2[\s-]?(\d+)([a-zA-Z])\b", r"K two \1 \2"),
        (r"\bHD[\s-]?(\d+)([a-zA-Z]?)\b", r"H D \1 \2"),
        (r"\bNGC[\s-]?(\d+)\b", r"N G C \1"),
        (r"\bPSR[\s-]?([A-Z0-9+-]+)\b", r"pulsar \1"),
        (r"\bMPH\b", "miles per hour"),
        (r"\bmph\b", "miles per hour"),
        (r"\bkm/s\b", "kilometers per second"),
        (r"\bkm/h\b", "kilometers per hour"),
        (r"°C\b", " degrees Celsius"),
        (r"°F\b", " degrees Fahrenheit"),
        (r"°K\b", " Kelvin"),
        (r"\b(\d+)\s*Hz\b", r"\1 Hertz"),
        (r"\bAU\b", "astronomical units"),
    ]
    for pattern, repl in replacements:
        text = re.sub(pattern, repl, text)
    text = (
        text.replace("—", ", ")
        .replace("–", ", ")
        .replace("’", "'")
        .replace("‘", "'")
        .replace("“", '"')
        .replace("”", '"')
    )
    text = re.sub(r"\s{2,}", " ", text)
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    return text.strip()


def load_used_topics() -> list[str]:
    if not USED_TOPICS_FILE.exists():
        return []
    return [
        line.strip()
        for line in USED_TOPICS_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def save_used_topic(topic: str) -> None:
    clean_topic = topic.replace("\n", " ").strip()
    if not clean_topic:
        return
    with USED_TOPICS_FILE.open("a", encoding="utf-8") as f:
        f.write(clean_topic + "\n")


def load_video_history() -> list[dict[str, Any]]:
    if not VIDEO_HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(VIDEO_HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_video_history_entry(entry: dict[str, Any]) -> None:
    history = load_video_history()
    history.append(entry)
    history = history[-60:]
    VIDEO_HISTORY_FILE.write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def get_space_long_videos(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Returns only Space-niche long/sleep videos so legacy psychology videos are never linked."""
    return [
        item
        for item in history
        if item.get("niche") == "space"
        and item.get("mode") in {"long", "sleep", "deep"}
        and item.get("video_id")
    ]


def get_latest_long_video(history: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    space_longs = [
        item for item in get_space_long_videos(history)
        if item.get("privacyStatus", "public") != "unlisted"
    ]
    return space_longs[-1] if space_longs else None


def get_featured_watch_hour_video(history: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Prefers latest public High-Craft Animated Long Documentary to drive YPP-safe watch hours."""
    space_longs = [
        item for item in get_space_long_videos(history)
        if item.get("privacyStatus", "public") != "unlisted"
    ]
    long_vids = [item for item in space_longs if item.get("mode") == "long"]
    if long_vids:
        return long_vids[-1]
    return space_longs[-1] if space_longs else None


def load_channel_strategy() -> dict[str, Any]:
    return analytics_brain.load_channel_strategy()


def format_strategy_prompt_block(strategy: dict[str, Any], mode: str = "short") -> str:
    return analytics_brain.format_strategy_prompt_block(strategy, mode=mode)


TREND_SEEDS: dict[str, list[str]] = {
    "sleep": [
        "space documentary for sleep",
        "deep space sleep",
        "universe for sleep",
        "calming space facts",
    ],
    "long": [
        "james webb just",
        "black hole what happens",
        "terrifying exoplanet",
        "voyager 1 just",
        "unexplained space",
    ],
    "short": [
        "terrifying space facts",
        "james webb just",
        "scariest planet in",
        "black hole facts",
        "what happens if you fall into",
    ],
}

TREND_STOP_TERMS = {
    "hindi", "urdu", "tamil", "spanish", "french", "german", "arabic",
    "no ads", "no ai", "asmr", "minecraft", "roblox", "fortnite",
}


def fetch_live_youtube_trends(mode: str = "short") -> list[str]:
    """Fetches real active English YouTube search autocomplete queries (zero API key/cost)."""
    seeds = list(TREND_SEEDS.get(mode, TREND_SEEDS["short"]))
    random.shuffle(seeds)
    results: list[str] = []
    seen: set[str] = set()
    for seed in seeds[:2]:
        try:
            resp = requests.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "firefox", "ds": "yt", "q": seed},
                timeout=10,
            )
            if not resp.ok:
                continue
            payload = resp.json()
            if not isinstance(payload, list) or len(payload) < 2:
                continue
            for item in payload[1]:
                q = str(item).strip()
                ql = q.lower()
                if not q or ql in seen:
                    continue
                if any(bad in ql for bad in TREND_STOP_TERMS):
                    continue
                # Skip non-ASCII scripts to stay cleanly English for Tier-1 US/CA/UK/DE traffic
                if not all(ord(ch) < 128 or ch in "—–’‘“”•" for ch in q):
                    continue
                seen.add(ql)
                results.append(q)
                if len(results) >= 8:
                    return results
        except Exception:
            continue
    return results


# Verified Public-Domain NASA Scientific Visualization Studio (SVS) 1080p/2K CGI MP4 Catalog
NASA_SVS_CGI_CATALOG: dict[str, list[str]] = {
    "black_hole": [
        "https://assets.science.nasa.gov/content/dam/science/cds/svs/a010000/a014500/a014576/14576_BH_Plunge_Rectilinear_2160x1080_30.mp4",
        "https://assets.science.nasa.gov/content/dam/science/cds/svs/a010000/a013800/a013831/13831_BlackHoleBinary_Simulation_1080.mp4",
        "https://assets.science.nasa.gov/content/dam/science/cds/svs/a010000/a013300/a013326/BH_Accretion_Disk_Sim_360_1080.mp4",
    ],
    "moon": [
        "https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/a005100/a005187/phases_2024_fancy_720p30.mp4",
        "https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/a004900/a004955/phases_2022_fancy_720p30.mp4",
    ],
}
_SVS_CACHE: dict[str, Path] = {}

BREAKING_SPACE_RSS_FEEDS: list[tuple[str, str]] = [
    ("ScienceDaily", "https://www.sciencedaily.com/rss/space_time.xml"),
    ("ESAWebb", "https://esawebb.org/news/feed/"),
    ("NASA", "https://www.nasa.gov/news-release/feed/"),
    ("PhysOrg", "https://phys.org/rss-feed/space-news/astronomy/"),
    ("SpaceCom", "https://www.space.com/feeds/all"),
]


def fetch_breaking_space_news(used_topics: list[str], limit: int = 8) -> list[dict[str, str]]:
    """Polls live astronomy/space RSS feeds for real-world breaking discoveries (non-fatal, zero cost)."""
    import xml.etree.ElementTree as ET

    used_tokens_list: list[set[str]] = []
    stop_w = {
        "the", "and", "for", "with", "from", "that", "this", "what", "into",
        "new", "nasa", "space", "black", "hole", "james", "webb", "found",
        "just", "over", "more", "than", "could", "like", "revealed",
        "discovery", "scientists", "astronomers", "about", "after",
    }
    for t in used_topics[-60:]:
        toks = {w for w in re.findall(r"[a-z0-9]{4,}", str(t).lower()) if w not in stop_w}
        if toks:
            used_tokens_list.append(toks)
    # Also guard against overlapping recent Long documentary titles in video_history.json
    for hist_item in load_video_history()[-12:]:
        if hist_item.get("mode") in {"long", "anthology"} and hist_item.get("title"):
            htoks = {w for w in re.findall(r"[a-z0-9]{4,}", str(hist_item["title"]).lower()) if w not in stop_w}
            if htoks:
                used_tokens_list.append(htoks)

    items_out: list[dict[str, str]] = []
    seen_titles: set[str] = set()
    for src_name, url in BREAKING_SPACE_RSS_FEEDS:
        if len(items_out) >= limit:
            break
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 CosmicParadoxBot/11.0"},
                timeout=6,
            )
            if not resp.ok:
                continue
            root = ET.fromstring(resp.content)
            for it in root.findall(".//item")[:5]:
                title = " ".join(re.sub(r"<[^>]+>", " ", (it.findtext("title") or "")).split())
                desc = " ".join(re.sub(r"<[^>]+>", " ", (it.findtext("description") or "")).split())
                if not title or len(title) < 20:
                    continue
                tl = title.lower()
                if tl in seen_titles:
                    continue
                # Skip routine PR/podcast/photo-contest items
                if any(bad in tl for bad in ("apod:", "astrophotos", "podcast", "how to watch", "where to buy", "deals", "spacewalk to replace", "coolest photos", "quiz")):
                    continue
                title_toks = {w for w in re.findall(r"[a-z0-9]{4,}", tl) if w not in stop_w}
                if title_toks and any(len(title_toks & prev) >= 2 for prev in used_tokens_list):
                    continue
                seen_titles.add(tl)
                items_out.append(
                    {
                        "source": src_name,
                        "title": title[:160],
                        "summary": desc[:260],
                        "pub_date": (it.findtext("pubDate") or "")[:16].strip(),
                    }
                )
                if len(items_out) >= limit:
                    break
        except Exception:
            continue
    return items_out


def format_breaking_news_block(used_topics: list[str], limit: int = 6) -> str:
    news = fetch_breaking_space_news(used_topics, limit=limit)
    if not news:
        return ""
    lines = ["BREAKING REAL-WORLD SPACE DISCOVERIES RIGHT NOW (PRIORITIZE one fresh headline below for high Search & Browse urgency!):"]
    for idx, item in enumerate(news, 1):
        lines.append(f"  {idx}. [{item['source']} | {item['pub_date']}] {item['title']} — {item['summary']}")
    return "\n".join(lines)


def download_nasa_svs_cgi_video(query: str, index: int) -> Optional[Path]:
    """Downloads & caches verified public-domain NASA SVS 1080p/2K supercomputer CGI simulations."""
    ql = str(query or "").lower()
    if any(k in ql for k in (
        "black hole", "event horizon", "gravity", "einstein", "singularity",
        "binary", "m87", "sagittarius", "relativ", "time dilation",
        "quasar", "red dot", "black hole star", "accretion", "tidal",
        "spaghett", "photon", "spacetime",
    )):
        cat = "black_hole"
    elif any(k in ql for k in ("moon", "lunar", "apollo", "theia", "regolith")):
        cat = "moon"
    else:
        return None

    urls = NASA_SVS_CGI_CATALOG.get(cat, [])
    if not urls:
        return None
    url = urls[index % len(urls)]
    base_p = _SVS_CACHE.get(url)
    if not (base_p and base_p.exists() and is_valid_video(base_p, min_bytes=200_000)):
        base_p = WORK_DIR / f"svs_raw_{cat}_{index % len(urls)}.mp4"
        try:
            with requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 CosmicParadoxBot/11.0"},
                stream=True,
                timeout=35,
            ) as resp:
                if not resp.ok:
                    return None
                with open(base_p, "wb") as fh:
                    written = 0
                    for chunk in resp.iter_content(chunk_size=256 * 1024):
                        if chunk:
                            fh.write(chunk)
                            written += len(chunk)
                            if written > 65 * 1024 * 1024:
                                return None
            if not is_valid_video(base_p, min_bytes=200_000):
                return None
            _SVS_CACHE[url] = base_p
            print(f"[SVS CGI] NASA süperbilgisayar simülasyonu önbelleğe alındı: {base_p.name} ({base_p.stat().st_size / (1024*1024):.1f} MB)")
        except Exception as err:
            print(f"[SVS CGI] İndirme uyarısı ({cat}): {str(err)[:140]}")
            return None

    # Trim a distinct 14-second sub-window so scenes reuse the cached CGI without visual repetition
    dur = get_media_duration(base_p)
    out_p = WORK_DIR / f"svs_clip_{cat}_{index}.mp4"
    if dur > 18.0:
        max_ss = max(0.0, dur - 14.5)
        ss = (index * 9.7) % max_ss
        try:
            run_ffmpeg(
                ["ffmpeg", "-y", "-ss", f"{ss:.2f}", "-i", str(base_p), "-t", "14", "-c", "copy", "-an", str(out_p)],
                f"trim_svs_{index}",
            )
            if is_valid_video(out_p, min_bytes=80_000):
                return out_p
        except Exception:
            pass
    return base_p


def build_book_reference_line(book_reference: str) -> str:
    clean_book = book_reference.strip() or "Cosmos by Carl Sagan"
    if AMAZON_PARTNER_TAG:
        q = urllib.parse.quote_plus(clean_book)
        return (
            f"Recommended Reading: {clean_book} — "
            f"https://www.amazon.com/s?k={q}&tag={urllib.parse.quote_plus(AMAZON_PARTNER_TAG)}"
        )
    return f"Recommended Astronomy Reading: {clean_book}"


def run_ffmpeg(cmd: list[str], label: str) -> None:
    """Executes FFmpeg and prints trailing stderr diagnostics on failure."""
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or "").splitlines()[-25:])
        raise RuntimeError(f"FFmpeg failed ({label}, exit {proc.returncode}):\n{tail}")


def clean_json_text(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    return text.strip()


def call_gemini_json(prompt: str, max_tokens: int = 8192) -> dict[str, Any]:
    """Calls Gemini API with automatic fallback model and backoff for 503/timeouts."""
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY environment variable is missing.")

    last_err: Optional[Exception] = None
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.85,
            "responseMimeType": "application/json",
            "maxOutputTokens": max_tokens,
        },
    }

    for model in GEMINI_MODELS:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={GEMINI_API_KEY}"
        )
        for attempt in range(1, 4):
            try:
                _pace_gemini_call()
                response = requests.post(url, json=payload, timeout=120)
                if response.status_code == 429:
                    ra = response.headers.get("Retry-After", "")
                    wait_sec = max(int(ra) if ra.isdigit() else 0, attempt * 28)
                    last_err = RuntimeError(f"429 rate limited ({model}, attempt {attempt}/3)")
                    print(f"JSON yanıt uyarısı ({model} - Deneme {attempt}/3): 429, {wait_sec}s bekleniyor...")
                    time.sleep(wait_sec)
                    continue
                if response.status_code == 404:
                    last_err = RuntimeError(f"404 model unavailable ({model})")
                    print(f"JSON model uyarısı ({model}): 404 — sonraki modele geçiliyor.")
                    break
                response.raise_for_status()
                data = response.json()
                candidates = data.get("candidates", [])
                if not candidates:
                    raise ValueError(f"Empty candidates from {model}: {data}")
                raw_text = candidates[0]["content"]["parts"][0]["text"]
                parsed = json.loads(clean_json_text(raw_text))
                print(f"Gemini JSON başarıyla alındı ({model}, Deneme {attempt}/3).")
                return parsed
            except Exception as err:
                last_err = err
                wait_sec = (attempt * 28) if "429" in str(err) else (attempt * 10)
                print(f"JSON yanıt uyarısı ({model} - Deneme {attempt}/3): {err}")
                time.sleep(wait_sec)

    raise last_err if last_err else RuntimeError("Gemini JSON request failed.")


def call_gemini_text(
    prompt: str, min_words: int = 180, max_tokens: int = 8192
) -> str:
    """Calls Gemini API for plain spoken prose with fallback model and backoff."""
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY environment variable is missing.")

    last_err: Optional[Exception] = None
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.82,
            "maxOutputTokens": max_tokens,
        },
    }

    for model in GEMINI_MODELS:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={GEMINI_API_KEY}"
        )
        for attempt in range(1, 4):
            try:
                _pace_gemini_call()
                response = requests.post(url, json=payload, timeout=120)
                if response.status_code == 429:
                    ra = response.headers.get("Retry-After", "")
                    wait_sec = max(int(ra) if ra.isdigit() else 0, attempt * 28)
                    last_err = RuntimeError(f"429 rate limited ({model}, attempt {attempt}/3)")
                    print(f"Metin yanıt uyarısı ({model} - Deneme {attempt}/3): 429, {wait_sec}s bekleniyor...")
                    time.sleep(wait_sec)
                    continue
                if response.status_code == 404:
                    last_err = RuntimeError(f"404 model unavailable ({model})")
                    print(f"Metin model uyarısı ({model}): 404 — sonraki modele geçiliyor.")
                    break
                response.raise_for_status()
                data = response.json()
                candidates = data.get("candidates", [])
                if not candidates:
                    raise ValueError(f"Empty candidates from {model}: {data}")
                raw_text = candidates[0]["content"]["parts"][0]["text"].strip()
                cleaned = clean_spoken_script(raw_text)
                word_count = len(cleaned.split())
                if word_count < min_words:
                    raise ValueError(
                        f"Generated prose too short ({word_count} < {min_words} words)"
                    )
                print(
                    f"Gemini metin başarıyla alındı ({model}, Deneme {attempt}/3, {word_count} kelime)."
                )
                return cleaned
            except Exception as err:
                last_err = err
                wait_sec = (attempt * 28) if "429" in str(err) else (attempt * 10)
                print(f"Metin yanıt uyarısı ({model} - Deneme {attempt}/3): {err}")
                time.sleep(wait_sec)

    raise last_err if last_err else RuntimeError("Gemini text request failed.")


def generate_short_content(
    used_topics: list[str], companion_long: Optional[dict[str, Any]] = None
) -> dict[str, Any]:
    recent_ban = ", ".join(used_topics[-60:]) if used_topics else "None yet"
    title_style = random.choice(SHORT_TITLE_STYLES)
    strategy_block = format_strategy_prompt_block(load_channel_strategy(), mode="short")
    breaking_block = format_breaking_news_block(used_topics, limit=5)
    live_trends = fetch_live_youtube_trends("short")
    trends_block = (
        f"\nLIVE YOUTUBE SEARCH DEMAND RIGHT NOW (ride these active viewer searches when relevant): {', '.join(live_trends)}"
        if live_trends
        else ""
    )
    companion_hint = ""
    if companion_long and companion_long.get("topic"):
        companion_hint = (
            f"\nOPTIONAL COMPANION SYNERGY: The channel's latest full space documentary explores "
            f"'{companion_long['topic']}' (titled '{companion_long.get('title', '')}'). "
            f"You may pick a crisp breaking angle or mind-blowing cosmic fact that complements that theme without repeating any used topic."
        )

    prompt = f"""
You are an elite viral YouTube Shorts scriptwriter for the English deep-space channel "COSMIC PARADOX"
(breaking NASA & James Webb discoveries, black holes, extreme exoplanets, cosmic scale shocks, survival physics for adults 25-54).
{companion_hint}
{breaking_block}
{strategy_block}{trends_block}

STRICT RULES FOR VIRAL RETENTION & BREAKING 100K+ VIEWS:
1. Length: STRICTLY 78 to 96 words total (targets the crisp 25-32 second Shorts sweet spot engineered for >110% completion & replay retention).
2. Mandatory 4-Beat Retention Curve + STANDALONE Hook + Serialized Subscribe/Full-Doc CTA:
   - Beat 1 (0-2.5s / First Sentence): Word #1 MUST start a COMPLETE, crystal-clear, scroll-stopping breaking-news or shock hook sentence (e.g. "NASA just opened Moon rocks sealed since nineteen seventy-two." or "99% of people get this space question wrong."). NEVER start with a broken mid-sentence fragment.
   - Beat 2 (2.5-12s): Rapid concrete facts/numbers from the breaking discovery or real astrophysics escalation.
   - Beat 3 (12-18s): Mid-Short PATTERN-INTERRUPT twist (e.g. "Here is the terrifying part..." or "That wasn't even the strangest signal.").
   - Beat 4 (18-30s): Jaw-dropping climax + ONE natural serialized Subscribe & full-doc CTA (e.g. "Subscribe for tomorrow's space update, and tap the full documentary linked right below.").
3. Scientific Accuracy: Stick strictly to verified facts from the breaking news above or real cataloged objects (TON 618, Stephenson 2-18, HD 189733b, Europa, Boötes Void, Voyager 1, neutron stars, JWST, Sagittarius A*, Pluto, Apollo 17).
4. Visuals (NASA Public-Domain Library uses strict keyword matching — keep queries SHORT, 1-2 concrete words!):
   - "hook_banner": 2 to 4 UPPERCASE punchy words with a number or shock (e.g. "SEALED 54 YEARS", "JUST DISCOVERED", "NOT A GALAXY?", "66 BILLION SUNS")
   - "scenes": EXACTLY 8 ordered storyboard beats from opening hook to loop climax, each with:
     - "image_prompt": cinematic vertical 9:16 astrophotography prompt (NO text/labels). CRITICAL: scenes[0] MUST be BRIGHT, luminous, vivid high-contrast cosmic imagery (NO dark empty silhouettes on Frame 0).
     - "nasa_query": SHORT 1-2 word NASA query (e.g. "black hole", "nebula", "saturn")
     - "stat_badge": optional short 2-4 word uppercase stat/milestone badge (e.g. "5,400 MPH", "10,000,000 G", or "")
   - "nasa_queries": EXACTLY 12 short 1-2 word NASA image search terms (e.g. "black hole", "nebula", "saturn", "jupiter", "supernova", "exoplanet", "galaxy", "hubble", "webb", "mars", "sun", "milky way")
   - "broll_queries": EXACTLY 6 short 2-word space motion video queries (e.g. "nebula space", "galaxy stars", "planet orbit", "solar system", "earth space", "cosmos")
5. Keywords: List 10-14 impactful single words that actually appear in the script.
6. Title Style (DO NOT include #shorts in the title; under 58 characters):
   {title_style}
7. Plain spoken English ONLY in "script". Write all astronomy names, abbreviations, and units in natural spoken English (e.g. 'James Webb Space Telescope', 'miles per hour', 'degrees Fahrenheit', 'Ton six eighteen'). Never output bare acronyms like JWST or MPH. No markdown, no asterisks, no emojis, no stage directions.
8. Never repeat these previously used topics: [{recent_ban}]

Return STRICT JSON with this exact schema:
{{
  "topic": "Short internal space topic name",
  "title": "Compelling space Shorts title under 58 chars without #shorts",
  "hook_banner": "66 BILLION SUNS",
  "description": "2-sentence intriguing astronomy summary without spoilers.",
  "engagement_question": "One sharp cosmic curiosity debate question for the comments.",
  "tags": ["space", "astronomy", "universe", "black hole", "cosmos", "shorts", "nasa", "science"],
  "script": "Full 78-96 word narration script with standalone Frame-0 hook, concrete numbers, mid-Short twist, and serialized Subscribe + full-doc CTA.",
  "highlight_words": ["word1", "word2", "word3"],
  "sim_spec": {{
    "sim_type": "spectrum_scanner",
    "title": "JWST NIRSPEC SCAN",
    "subtitle": "SPOT THE MISSING ELEMENT",
    "target_name": "GN-Z11 HEBE",
    "target_style": "pop3_star",
    "peaks": [
      {{"label": "HYDROGEN", "pos": 0.24, "strength": 0.90, "status": "EXTREME PEAK", "color": "#00E5FF"}},
      {{"label": "HELIUM-II", "pos": 0.50, "strength": 0.80, "status": "PRISTINE GAS", "color": "#FFB800"}},
      {{"label": "OXYGEN", "pos": 0.78, "strength": 0.03, "status": "0.00% DETECTED", "color": "#FF3D6B"}}
    ]
  }},
  "scenes": [
    {{
      "image_prompt": "Vertical 9:16 deep space visualization of a glowing golden accretion disk around a black hole",
      "nasa_query": "black hole",
      "stat_badge": "66 BILLION SUNS"
    }}
  ],
  "nasa_queries": ["black hole", "webb", "nebula", "supernova", "galaxy", "saturn", "jupiter", "exoplanet", "hubble", "mars", "milky way", "sun"],
  "broll_queries": ["nebula space", "galaxy stars", "planet orbit", "cosmos", "earth space", "solar system"]
}}
"""
    res: dict[str, Any] = {}
    for attempt in range(1, 3):
        res = call_gemini_json(prompt, max_tokens=8192)
        cleaned_script = clean_spoken_script(str(res.get("script", ""))).replace("\n", " ")
        words = cleaned_script.split()
        if len(words) > 112:
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned_script) if s.strip()]
            kept: list[str] = []
            count = 0
            for sent in sentences:
                sw = len(sent.split())
                if kept and count + sw > 106:
                    break
                kept.append(sent)
                count += sw
            cleaned_script = " ".join(kept) if kept else " ".join(words[:102])
            words = cleaned_script.split()
        res["script"] = cleaned_script
        if len(words) >= 70 or attempt == 2:
            break
        print(f"[SHORT] Senaryo çok kısa ({len(words)} kelime), yeniden üretiliyor...")

    raw_title = res.get("title", "The Universe Is Hiding Something Massive")
    res["title"] = (
        re.sub(r"\s*#shorts\b", "", raw_title, flags=re.IGNORECASE).strip()
        or "The Universe Is Hiding Something Massive"
    )
    return res


def generate_long_content(
    used_topics: list[str],
    mode: str = "long",
    history: Optional[list[dict[str, Any]]] = None,
    custom_spec: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    is_sleep = mode == "sleep"
    recent_ban = ", ".join(used_topics[-60:]) if used_topics else "None yet"
    space_history = get_space_long_videos(history or [])
    recent_titles = [
        str(item.get("title", "")).strip()
        for item in space_history[-5:]
        if item.get("title")
    ]
    recent_titles_str = " | ".join(recent_titles) if recent_titles else "None yet"
    archetype = random.choice(SPACE_ARCHETYPES)
    cs = dict(custom_spec or {})

    is_anthology = mode == "anthology"
    if is_sleep:
        num_acts = 12
        scenes_per_act = 3
        words_range = "420 and 480"
        min_act_words = 310
        target_minutes = "42-52"
        anchor = random.choice(SLEEP_ANCHORS)
        title_style = random.choice(SLEEP_TITLE_STYLES).format(anchor=anchor)
        tone_block = (
            "SLEEP DOCUMENTARY TONE: Unhurried, deeply soothing, poetic, wonder-filled cosmic narration "
            "designed to help listeners unwind and fall asleep in a dark bedroom. ZERO alarming cliffhangers, "
            "ZERO sudden shocks, ZERO loud hype. Smooth gentle transitions between ideas."
        )
    elif is_anthology:
        num_acts = 7
        scenes_per_act = 4
        words_range = "340 and 400"
        min_act_words = 260
        target_minutes = "18-22"
        title_style = random.choice(LONG_TITLE_STYLES)
        tone_block = (
            "V13 MEGA-ANTHOLOGY DOCUMENTARY TONE (18-22 MIN): Deep, authoritative, cinematic science storytelling "
            "(comparable to Astrum, Cool Worlds, and Anton Petrov) designed for massive watch-hours per click, "
            "featuring 7 distinct chapters with escalating mysteries, real peer-reviewed discoveries, and 7 custom 24fps simulations."
        )
    else:
        num_acts = 4
        scenes_per_act = 4
        words_range = "330 and 390"
        min_act_words = 250
        target_minutes = "8.5-10"
        title_style = random.choice(LONG_TITLE_STYLES)
        tone_block = (
            "V11 BREAKING SCIENCE EXPLAINER TONE: Urgent, gripping, intellectually rigorous investigative storytelling "
            "(comparable to Anton Petrov, Astrum, and Fern) built around real NASA / James Webb breaking discoveries, "
            "sharp Net Information Gain, tight pacing (8.5-10 min for maximum AVD + mid-roll ads), and bespoke 24fps simulations."
        )

    total_scenes = num_acts * scenes_per_act
    strategy_block = format_strategy_prompt_block(load_channel_strategy(), mode=mode)
    breaking_block = "" if (is_sleep or cs.get("forced_topic")) else format_breaking_news_block(used_topics, limit=6)
    forced_block = ""
    if cs.get("forced_topic"):
        forced_block = (
            f"\nMANDATORY FLAGSHIP EPISODE BRIEF (DO NOT IGNORE):\n"
            f"- Topic: {cs.get('forced_topic')}\n"
            f"- Title: {cs.get('forced_title', '')}\n"
            f"- Thumbnail text: {cs.get('thumbnail_text', '')}\n"
            f"- Verified scientific facts to cover accurately (do NOT invent fake data):\n{cs.get('forced_facts', '')}\n"
        )
    live_trends = fetch_live_youtube_trends(mode)
    trends_block = (
        f"\nLIVE YOUTUBE SEARCH DEMAND RIGHT NOW (ride these active viewer searches when relevant): {', '.join(live_trends)}"
        if live_trends
        else ""
    )

    sim_blueprint_rule = ""
    sim_json_example = ""
    if not is_sleep:
        sim_blueprint_rule = (
            "6. Bespoke Animated Simulation / Diagram Spec per Act ('sim_spec' — REQUIRED on every act so the documentary "
            "features custom-coded 24fps motion graphics instead of generic slides!):\n"
            "   Choose a DIFFERENT 'sim_type' across acts from: "
            "'gravity_drop', 'time_dilation', 'scale_zoom', 'orbital_nbody', 'survival_gauge', 'telemetry_diagram', 'spectrum_scanner'.\n"
            "   Match the exact schema for the chosen sim_type using REAL scientific numbers from that act:\n"
            "   - gravity_drop: {\"sim_type\":\"gravity_drop\",\"title\":\"...\",\"subtitle\":\"...\",\"drop_height_m\":100,\"worlds\":[{\"name\":\"MOON\",\"g\":1.62,\"style\":\"moon\",\"accent\":\"#B8C7E0\"}, ... (4 worlds)]}\n"
            "   - time_dilation: {\"sim_type\":\"time_dilation\",\"title\":\"...\",\"subtitle\":\"...\",\"object_name\":\"...\",\"left_label\":\"YOUR WATCH\",\"right_label\":\"EARTH CLOCK\",\"milestones\":[{\"earth_years\":1,\"label\":\"1 YEAR\",\"event\":\"...\"}, ... (4 milestones)]}\n"
            "   - scale_zoom: {\"sim_type\":\"scale_zoom\",\"title\":\"...\",\"subtitle\":\"...\",\"bodies\":[{\"name\":\"EARTH\",\"diameter_km\":12742,\"style\":\"earth\",\"fact\":\"12,742 KM\"}, ... (4-5 bodies sorted small->large)]}\n"
            "   - orbital_nbody: {\"sim_type\":\"orbital_nbody\",\"title\":\"...\",\"subtitle\":\"...\",\"scenario\":\"tidal_disruption\"|\"binary_merger\"|\"rogue_flyby\",\"primary_label\":\"...\",\"secondary_label\":\"...\"}\n"
            "   - survival_gauge: {\"sim_type\":\"survival_gauge\",\"title\":\"...\",\"subtitle\":\"...\",\"planet_style\":\"molten\"|\"glass\"|\"diamond\"|\"jupiter\"|\"neutron\"|\"europa\",\"survival_text\":\"0.002 SECONDS\",\"hazards\":[{\"label\":\"TEMP\",\"value\":\"4,350 F\",\"pct\":98,\"color\":\"#FF3D6B\"}, ... (3 hazards)]}\n"
            "   - telemetry_diagram: {\"sim_type\":\"telemetry_diagram\",\"title\":\"...\",\"subtitle\":\"...\",\"chart_type\":\"bar_race\"|\"depth_layers\",\"items\":[{\"label\":\"...\",\"value_num\":5400,\"value_str\":\"5,400 MPH\",\"color\":\"#00E5FF\",\"note\":\"...\"}, ... (4 items)]}\n"
            "   - spectrum_scanner: {\"sim_type\":\"spectrum_scanner\",\"title\":\"JWST NIRSPEC SCAN\",\"subtitle\":\"SPOT THE MISSING ELEMENT\",\"target_name\":\"GN-Z11 HEBE\",\"target_style\":\"pop3_star\",\"peaks\":[{\"label\":\"HYDROGEN\",\"pos\":0.22,\"strength\":0.92,\"status\":\"EXTREME PEAK\",\"color\":\"#00E5FF\"},{\"label\":\"OXYGEN\",\"pos\":0.70,\"strength\":0.03,\"status\":\"0.00% DETECTED\",\"color\":\"#FF3D6B\"}, ... (3-4 peaks)]}\n"
            "   - vs_showdown: {\"sim_type\":\"vs_showdown\",\"title\":\"HUBBLE VS WEBB\",\"subtitle\":\"WHO WINS ROUND 4?\",\"left_name\":\"HUBBLE\",\"left_style\":\"exoplanet\",\"right_name\":\"JAMES WEBB\",\"right_style\":\"pop3_star\",\"rounds\":[{\"stat\":\"MIRROR\",\"left_val\":\"2.4 M\",\"right_val\":\"6.5 M\",\"winner\":\"right\"}, ... (3-4 rounds)]}\n"
            "   Also include 'omni_hook_prompt' at top-level: a 1-sentence photorealistic 16:9 cinema cold-open video prompt (no text/dialogue) depicting the documentary's central cosmic anomaly.\n"
        )
        sim_json_example = (
            '      "sim_spec": {"sim_type": "telemetry_diagram", "title": "EXTREME WINDS", "subtitle": "MEASURED DATA", '
            '"chart_type": "bar_race", "items": [{"label": "EARTH HURRICANE", "value_num": 190, "value_str": "190 MPH", "color": "#4CC9F0", "note": "Cat 5"}, '
            '{"label": "NEPTUNE", "value_num": 1300, "value_str": "1,300 MPH", "color": "#A676FF", "note": "Supersonic"}, '
            '{"label": "HD 189733B", "value_num": 5400, "value_str": "5,400 MPH", "color": "#FF3D6B", "note": "Glass Rain"}]},\n'
        )

    blueprint_prompt = f"""
You are the executive science documentary producer for "COSMIC PARADOX", a prestige English astronomy & deep-space channel for curious adults aged 25-54.

FORMAT: {"SPACE DOCUMENTARY FOR SLEEP" if is_sleep else "HIGH-CTR BREAKING SPACE EXPLAINER (8.5-10 MIN)"}
EPISODE ARCHETYPE: {archetype['name']} — {archetype['direction']}
{tone_block}
{forced_block}
{breaking_block}
{strategy_block}{trends_block}

Previously covered topics (DO NOT repeat): [{recent_ban}]
Recent space documentary titles (DO NOT repeat the same object or opening words): [{recent_titles_str}]

CRITICAL PACKAGING & SCIENTIFIC RULES:
1. Title (under 66 chars — crisp, mobile-safe, zero truncation): Follow this exact style: {title_style}. Anchor it to real astronomy (TON 618, James Webb, Voyager 1, Boötes Void, Europa, Enceladus, Saturn's Rings, Pillars of Creation, Sagittarius A*, Andromeda, Neutron Stars, Rogue Planets, Methuselah Star HD 140283, Oumuamua, Tabby's Star).
2. Thumbnail Hook: "thumbnail_text" MUST be 1 to 2 MASSIVE uppercase words (MAX 13 characters total) creating curiosity contrast with the title using a concrete number or visceral shock (e.g. "6.5B SUNS", "5,000 LY", "NO ESCAPE", "TOO OLD?"). Avoid generic clichés like "TIME STOPS" or "DEEP SPACE".
3. Thumbnail Visual: "thumbnail_query" must be a SHORT 1-2 word NASA query that yields a bright, colorful, high-contrast nebula, planet, black hole, or galaxy (e.g. "carina nebula", "webb nebula", "saturn", "jupiter", "supernova", "hubble galaxy").
4. Book Reference: Include "book_reference" naming ONE classic astronomy/physics book (e.g. "Cosmos by Carl Sagan", "A Brief History of Time by Stephen Hawking", "The Elegant Universe by Brian Greene", "Black Holes and Time Warps by Kip Thorne").
5. Exactly {num_acts} Acts: Each act MUST include:
   - "chapter_title": Evocative chapter title (2-6 words)
   - "focus": Clear scientific & narrative focus for this chapter
   - "cosmic_fact": Optional 8-18 word awe-inspiring real measurement or astronomy fact (or "" on acts where none is needed; include on 3-4 acts)
   - "nasa_queries": {scenes_per_act} SHORT 1-2 word NASA public-domain space search terms (e.g. "nebula", "galaxy", "saturn", "jupiter", "mars", "supernova", "exoplanet", "hubble", "webb", "black hole", "milky way", "star cluster")
   - "broll_queries": 2 short space motion video queries (e.g. "nebula space", "galaxy stars", "planet orbit", "solar system")
   ({scenes_per_act} scenes per act = {total_scenes} total scenes).
{sim_blueprint_rule}

Return STRICT JSON with this exact schema:
{{
  "topic": "Short internal space topic name",
  "title": "Compelling space documentary title under 66 chars",
  "thumbnail_text": "TWO WORDS",
  "thumbnail_query": "webb nebula",
  "omni_hook_prompt": "Continuous cinematic deep-space camera push toward a glowing golden supermassive black hole bending starlight, no dialogue, no text.",
  "book_reference": "Cosmos by Carl Sagan",
  "description_intro": "FIRST SENTENCE MUST open with the exact natural-language search query & catalog names viewers type into YouTube/Google (e.g. 'What are James Webb's Little Red Dots and Black Hole Stars (CW-LRD-z10)?'), followed by 1-2 gripping sentences setting cosmic scale.",
  "engagement_question": "One thoughtful space question for the comments.",
  "tags": ["space documentary", "astrophysics", "deep space", "astronomy", "universe", "nasa", "james webb", "cosmos"],
  "acts": [
    {{
      "chapter_title": "Leaving the Pale Blue Dot",
      "focus": "Intimate opening voyage lifting quietly above Earth into interstellar darkness.",
      "cosmic_fact": "Light from the nearest star takes over four years to reach your eyes.",
{sim_json_example}      "nasa_queries": ["earth space", "milky way", "nebula", "black hole"],
      "broll_queries": ["earth space", "galaxy stars"]
    }}
  ]
}}
"""
    blueprint = call_gemini_json(blueprint_prompt, max_tokens=8192)
    acts = blueprint.get("acts", [])
    if not acts or len(acts) < (8 if is_sleep else 3):
        raise ValueError(f"Gemini space blueprint missing sufficient acts: {len(acts)}")

    # Cleanly bound title to <=70 chars; preserve forced flagship title/topic/thumb when specified
    if cs.get("forced_topic"):
        blueprint["topic"] = str(cs["forced_topic"]).strip()
    if cs.get("forced_title"):
        blueprint["title"] = str(cs["forced_title"]).strip()[:70]
    if cs.get("thumbnail_text"):
        blueprint["thumbnail_text"] = str(cs["thumbnail_text"]).strip()
    if cs.get("thumbnail_badge"):
        blueprint["thumbnail_badge"] = str(cs["thumbnail_badge"]).strip()
    if cs.get("thumbnail_bg_file"):
        blueprint["thumbnail_bg_file"] = str(cs["thumbnail_bg_file"]).strip()

    raw_bt = " ".join(str(blueprint.get("title", "")).split())
    if len(raw_bt) > 72:
        trimmed = raw_bt[:70].rsplit(" ", 1)[0].rstrip(" —-–:|,(")
        if trimmed.count("(") > trimmed.count(")"):
            trimmed = trimmed.rsplit("(", 1)[0].rstrip(" —-–:|,")
        blueprint["title"] = trimmed or raw_bt[:70]

    print(
        f"[{mode.upper()}] Konu: {blueprint.get('topic')} | Arketip: {archetype['name']} | "
        f"Başlık: {blueprint.get('title')} ({len(acts)} bölüm)"
    )

    enriched_acts: list[dict[str, Any]] = []
    total_acts = len(acts)
    for idx, act in enumerate(acts):
        ch_title = act.get("chapter_title", f"Part {idx + 1}")
        ch_focus = act.get("focus", "Deep-space scientific storytelling.")
        fact = str(act.get("cosmic_fact", "")).strip()

        if is_sleep:
            if idx == 0:
                pacing_rule = (
                    "OPENING SLEEP CHAPTER RULE: Gently invite the listener to exhale, close their eyes, "
                    "and leave the noise of the day behind as we drift slowly out past Earth's atmosphere. "
                    "Near the 25-second mark, include ONE soft, unhurried sentence gently inviting listeners who enjoy "
                    "falling asleep to the cosmos to subscribe before they drift off. "
                    "Maintain a tranquil, rhythmic, soothing bedside-documentary tone."
                )
            elif idx < total_acts - 1:
                pacing_rule = (
                    "MID-SLEEP CHAPTER RULE: Continue drifting smoothly through real astronomical wonders, "
                    "exact gentle measurements, star nurseries, and vast silent distances. Zero sudden excitement, "
                    "no rhetorical shouting, soft meditative sentence cadence."
                )
            else:
                pacing_rule = (
                    "FINAL SLEEP CHAPTER RULE: Gradually slow the imagery toward pure quiet starlight and "
                    "peaceful darkness, wishing the listener deep, restful sleep beneath the ancient stars."
                )
        else:
            if idx == 0:
                pacing_rule = (
                    "CRITICAL ACT 1 RULE (BREAKING COLD OPEN — BEAT 0:51 DROP-OFF): Deliver the exact breaking "
                    "discovery headline and why scientists are shocked in the VERY FIRST 2 sentences (ZERO slow "
                    "scenic preamble, ZERO textbook definitions). Preview the exact visual proof coming in the next "
                    "9 minutes. Around 0:40-0:50 (~100-125 words in), plant an explicit open-loop curiosity bridge "
                    "('Wait until you see what the chemical readings actually revealed...') carrying viewers straight "
                    "past the 1-minute mark."
                )
            elif idx < total_acts - 1:
                pacing_rule = (
                    "PATTERN-INTERRUPT RE-HOOK RULE: Open with a surprising observation, paradox, or "
                    "real measurement that deepens the mystery. Blend rigorous astrophysics with crystal-clear pacing."
                )
            else:
                pacing_rule = (
                    "FINAL ACT RULE: Bring the discovery to a breathtaking synthesis, connect it back to Earth's "
                    "origin and humanity, and end with ONE sharp serialized Subscribe reason "
                    "('We track every follow-up NASA and James Webb paper each week — subscribe so you don't miss Part 2.') "
                    "plus a quiet nudge to click the next documentary on screen."
                )

        fact_instruction = (
            f'Naturally weave this real scientific fact into the narration: "{fact}".'
            if fact
            else ""
        )

        act_prompt = f"""
You are narrating Act {idx + 1} of {total_acts} of a {target_minutes} minute English space documentary titled "{blueprint.get('title', 'Journey Through Deep Space')}".
Episode Archetype: {archetype['name']}

Current Chapter: {ch_title}
Chapter Focus: {ch_focus}
{pacing_rule}
{fact_instruction}

Write between {words_range} words of rich, accurate, hypnotic spoken English narration.
Strict Rules:
- Output ONLY spoken narration paragraphs. NO titles, NO headers, NO "Act 1", NO bullet points, NO stage directions.
- Plain spoken English ONLY. Write all astronomy names, abbreviations, and units in natural spoken English (e.g. 'James Webb Space Telescope', 'miles per hour', 'degrees Fahrenheit', 'Ton six eighteen'). Never output bare acronyms like JWST or MPH. No asterisks, no markdown, no emojis.
- Use natural spoken numbers and smooth sentence rhythm for neural TTS.
- Do NOT repeat identical phrasing or filler intros from previous chapters.
"""
        narration = call_gemini_text(act_prompt, min_words=min_act_words, max_tokens=8192)
        nasa_qs = list(act.get("nasa_queries", []))
        broll_qs = list(act.get("broll_queries", []))
        enriched_acts.append(
            {
                "chapter_title": ch_title,
                "focus": ch_focus,
                "cosmic_fact": fact,
                "narration": narration,
                "sim_spec": act.get("sim_spec") if isinstance(act.get("sim_spec"), dict) else None,
                "nasa_queries": nasa_qs if nasa_qs else NASA_FALLBACK_QUERIES[:scenes_per_act],
                "broll_queries": broll_qs if broll_qs else FALLBACK_BROLL_QUERIES[:2],
            }
        )

    blueprint["acts"] = enriched_acts
    blueprint["archetype"] = archetype["name"]
    total_words = sum(len(a["narration"].split()) for a in enriched_acts)
    print(f"[{mode.upper()}] Uzay belgeseli senaryosu tamamlandı: Toplam {total_words} kelime.")
    return blueprint


def split_into_goldilocks_chunks(
    text: str,
    target_min_words: int = 22,
    target_max_words: int = 45,
    base_pause: float = 0.34,
    dramatic_pause: float = 0.62,
    final_pause: float = 0.25,
) -> list[tuple[str, float]]:
    """Splits narration into natural TTS chunks with tuned pause durations."""
    paragraphs = [p.strip() for p in re.split(r"\n+", text.strip()) if p.strip()]
    chunks: list[tuple[str, float]] = []

    def _break_long_sentence(sent: str) -> list[str]:
        words = sent.split()
        if len(words) <= target_max_words:
            return [sent]
        parts = re.split(r"(?<=[,;:])\s+", sent)
        sub_chunks: list[str] = []
        buf: list[str] = []
        for part in parts:
            pw = part.split()
            if buf and len(buf) + len(pw) > target_max_words:
                sub_chunks.append(" ".join(buf))
                buf = list(pw)
            else:
                buf.extend(pw)
            while len(buf) > target_max_words:
                sub_chunks.append(" ".join(buf[:target_max_words]))
                buf = buf[target_max_words:]
        if buf:
            sub_chunks.append(" ".join(buf))
        return sub_chunks

    for p_idx, para in enumerate(paragraphs):
        raw_sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", para) if s.strip()]
        sentences: list[str] = []
        for s in raw_sentences:
            sentences.extend(_break_long_sentence(s))

        current_words: list[str] = []
        for s_idx, sent in enumerate(sentences):
            sw = sent.split()
            if current_words and len(current_words) + len(sw) > target_max_words:
                joined = " ".join(current_words)
                pause = dramatic_pause if joined.endswith("?") else base_pause
                chunks.append((joined, pause))
                current_words = list(sw)
            else:
                current_words.extend(sw)

            if len(current_words) >= target_min_words or s_idx == len(sentences) - 1:
                joined = " ".join(current_words)
                is_para_end = s_idx == len(sentences) - 1 and p_idx < len(paragraphs) - 1
                pause = dramatic_pause if (joined.endswith("?") or is_para_end) else base_pause
                chunks.append((joined, pause))
                current_words = []

    if chunks:
        last_txt, _ = chunks[-1]
        chunks[-1] = (last_txt, final_pause)
    return chunks


def _resolve_kokoro_paths() -> Optional[tuple[Path, Path]]:
    candidates = [
        (KOKORO_CACHE_DIR / "kokoro-v1.0.onnx", KOKORO_CACHE_DIR / "voices-v1.0.bin"),
        (Path("kokoro-v1.0.onnx"), Path("voices-v1.0.bin")),
    ]
    for model_p, voices_p in candidates:
        try:
            if (
                model_p.exists()
                and voices_p.exists()
                and model_p.stat().st_size > 50_000_000
                and voices_p.stat().st_size > 10_000_000
            ):
                return model_p, voices_p
        except OSError:
            continue
    return None


def synthesize_speech_kokoro(
    text: str,
    voice: str,
    lang: str,
    speed: float,
    output_wav: Path,
    mode: str,
) -> tuple[list[dict[str, Any]], float]:
    """Generates natural Kokoro-ONNX narration with cached ONNX session and zero-drift word timings."""
    paths = _resolve_kokoro_paths()
    if not paths:
        raise FileNotFoundError("Valid Kokoro ONNX model/voices files not found in cache.")

    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    model_p, voices_p = paths
    cache_key = (str(model_p.resolve()), str(voices_p.resolve()))
    kokoro = _KOKORO_ENGINE_CACHE.get(cache_key)
    if kokoro is None:
        kokoro = Kokoro(str(model_p), str(voices_p))
        _KOKORO_ENGINE_CACHE[cache_key] = kokoro

    if mode == "sleep":
        chunks = split_into_goldilocks_chunks(
            text, target_min_words=22, target_max_words=44,
            base_pause=0.52, dramatic_pause=0.95, final_pause=0.80,
        )
        sent_p, clause_p = 0.30, 0.14
    elif mode == "long":
        chunks = split_into_goldilocks_chunks(
            text, target_min_words=22, target_max_words=45,
            base_pause=0.34, dramatic_pause=0.62, final_pause=0.28,
        )
        sent_p, clause_p = 0.20, 0.08
    else:
        chunks = split_into_goldilocks_chunks(
            text, target_min_words=12, target_max_words=24,
            base_pause=0.02, dramatic_pause=0.06, final_pause=0.02,
        )
        sent_p, clause_p = 0.03, 0.02

    if not chunks:
        raise ValueError("Empty narration text for Kokoro TTS.")

    extra_kwargs: dict[str, Any] = {}
    try:
        create_params = inspect.signature(kokoro.create).parameters
        if "sentence_pause" in create_params:
            extra_kwargs["sentence_pause"] = sent_p
        if "clause_pause" in create_params:
            extra_kwargs["clause_pause"] = clause_p
    except Exception:
        pass

    audio_segments: list[Any] = []
    boundaries: list[dict[str, Any]] = []
    cursor = 0.0
    sample_rate = 24000

    for chunk_text, pause_sec in chunks:
        samples, sr = kokoro.create(
            chunk_text, voice=voice, speed=speed, lang=lang, **extra_kwargs
        )
        sample_rate = int(sr)
        samples_arr = np.asarray(samples, dtype=np.float32)
        # 15 ms cosine fade-in/out removes hard chunk boundary clicks/pops
        ramp_n = min(len(samples_arr) // 4, int(0.015 * sample_rate))
        if ramp_n > 8:
            ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, ramp_n, dtype=np.float32))
            samples_arr[:ramp_n] *= ramp
            samples_arr[-ramp_n:] *= ramp[::-1]
        chunk_dur = len(samples_arr) / float(sample_rate)

        words = [w for w in chunk_text.split() if w]
        if words and chunk_dur > 0.0:
            total_chars = sum(max(1, len(w)) for w in words)
            w_cur = cursor
            for w_idx, w in enumerate(words):
                share = chunk_dur * (max(1, len(w)) / total_chars)
                w_end = (cursor + chunk_dur) if w_idx == len(words) - 1 else min(cursor + chunk_dur, w_cur + share)
                boundaries.append(
                    {"text": w, "start": w_cur, "end": max(w_cur + 0.05, w_end)}
                )
                w_cur = w_end

        audio_segments.append(samples_arr)
        cursor += chunk_dur

        if pause_sec > 0.0:
            pause_samples = int(round(pause_sec * sample_rate))
            if pause_samples > 0:
                audio_segments.append(np.zeros(pause_samples, dtype=np.float32))
                cursor += pause_samples / float(sample_rate)

    full_audio = np.concatenate(audio_segments)
    sf.write(str(output_wav), full_audio, sample_rate, subtype="PCM_16")
    return boundaries, cursor


async def _synthesize_edge_tts_once(
    text: str, voice: str, rate: str, output_mp3: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    import edge_tts

    kwargs: dict[str, Any] = {"text": text, "voice": voice, "rate": rate}
    try:
        sig = inspect.signature(edge_tts.Communicate.__init__)
        if "boundary" in sig.parameters:
            kwargs["boundary"] = "WordBoundary"
    except Exception:
        pass

    communicate = edge_tts.Communicate(**kwargs)
    word_boundaries: list[dict[str, Any]] = []
    sentence_boundaries: list[dict[str, Any]] = []

    with output_mp3.open("wb") as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_file.write(chunk["data"])
            elif ctype == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                end_s = (chunk["offset"] + chunk["duration"]) / 10_000_000.0
                word_boundaries.append(
                    {
                        "text": chunk["text"],
                        "start": start_s,
                        "end": max(end_s, start_s + 0.06),
                    }
                )
            elif ctype == "SentenceBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                end_s = (chunk["offset"] + chunk["duration"]) / 10_000_000.0
                sentence_boundaries.append(
                    {
                        "text": chunk["text"],
                        "start": start_s,
                        "end": max(end_s, start_s + 0.25),
                    }
                )

    return word_boundaries, sentence_boundaries


def ensure_word_boundaries(
    text: str,
    word_boundaries: list[dict[str, Any]],
    sentence_boundaries: list[dict[str, Any]],
    total_duration: float,
) -> list[dict[str, Any]]:
    """Guarantees valid monotonic word-level timings even if Edge-TTS omits WordBoundary."""
    if word_boundaries:
        cleaned: list[dict[str, Any]] = []
        for item in word_boundaries:
            token = str(item.get("text", "")).strip()
            if not token:
                continue
            start = max(0.0, float(item.get("start", 0.0)))
            end = max(start + 0.05, float(item.get("end", start + 0.1)))
            if cleaned and start < cleaned[-1]["start"]:
                start = cleaned[-1]["start"]
                end = max(end, start + 0.05)
            cleaned.append({"text": token, "start": start, "end": end})
        if cleaned:
            return cleaned

    if sentence_boundaries:
        synthesized: list[dict[str, Any]] = []
        for sent in sentence_boundaries:
            words = [w for w in str(sent.get("text", "")).split() if w]
            if not words:
                continue
            s_start = max(0.0, float(sent.get("start", 0.0)))
            s_end = max(s_start + 0.15, float(sent.get("end", s_start + 0.5)))
            total_chars = sum(max(1, len(w)) for w in words)
            cur = s_start
            for idx, w in enumerate(words):
                share = (s_end - s_start) * (max(1, len(w)) / total_chars)
                nxt = s_end if idx == len(words) - 1 else min(s_end, cur + share)
                synthesized.append({"text": w, "start": cur, "end": max(cur + 0.05, nxt)})
                cur = nxt
        if synthesized:
            return synthesized

    words = [w for w in text.split() if w]
    if not words:
        return []
    safe_dur = max(total_duration, 0.5)
    total_chars = sum(max(1, len(w)) for w in words)
    cur = 0.0
    fallback: list[dict[str, Any]] = []
    for idx, w in enumerate(words):
        share = safe_dur * (max(1, len(w)) / total_chars)
        nxt = safe_dur if idx == len(words) - 1 else min(safe_dur, cur + share)
        fallback.append({"text": w, "start": cur, "end": max(cur + 0.05, nxt)})
        cur = nxt
    return fallback


def synthesize_speech_edge_fallback(
    text: str, voice: str, rate: str, output_wav: Path
) -> tuple[list[dict[str, Any]], float]:
    temp_mp3 = output_wav.with_suffix(".mp3")
    last_err: Optional[Exception] = None
    for attempt in range(1, 4):
        try:
            wb, sb = asyncio.run(_synthesize_edge_tts_once(text, voice, rate, temp_mp3))
            if not temp_mp3.exists() or temp_mp3.stat().st_size < 1024:
                raise RuntimeError("Generated Edge-TTS MP3 file is empty.")
            dur = get_media_duration(temp_mp3)
            run_ffmpeg(
                ["ffmpeg", "-y", "-i", str(temp_mp3), "-ar", "24000", "-ac", "1", str(output_wav)],
                f"edge_to_wav_{output_wav.stem}",
            )
            return ensure_word_boundaries(text, wb, sb, dur), dur
        except Exception as err:
            last_err = err
            print(f"Edge-TTS uyarısı (Deneme {attempt}/3): {err}")
            time.sleep(attempt * 3)
    raise last_err if last_err else RuntimeError("Edge-TTS synthesis failed.")


def _extract_gemini_audio_bytes(data: dict[str, Any]) -> Optional[tuple[bytes, str]]:
    """Extracts base64 audio payload & mime_type from Gemini 3.8 TTS Interactions response."""
    last_audio: Optional[tuple[bytes, str]] = None
    for step in data.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for item in step.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "audio" and item.get("data"):
                mime = str(item.get("mime_type") or "")
                last_audio = (base64.b64decode(item["data"]), mime)
    if last_audio is not None:
        return last_audio

    out_aud = data.get("output_audio")
    if isinstance(out_aud, dict) and out_aud.get("data"):
        return (base64.b64decode(out_aud["data"]), str(out_aud.get("mime_type") or ""))

    for item in data.get("outputs") or []:
        if isinstance(item, dict) and item.get("type") == "audio" and item.get("data"):
            last_audio = (base64.b64decode(item["data"]), str(item.get("mime_type") or ""))
    return last_audio


def synthesize_speech_gemini_tts(
    text: str, voice: str, mode: str, output_wav: Path
) -> tuple[list[dict[str, Any]], float]:
    """Tier 1: Gemini 3.8 Native Studio TTS via Interactions API (v1beta, $0 free tier)."""
    global _GEMINI_TTS_AVAILABLE
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY missing for Gemini TTS.")
    if _GEMINI_TTS_AVAILABLE is False:
        raise RuntimeError("Gemini TTS marked unavailable in this run.")

    if mode == "short":
        style = (
            "crisp, magnetic, fast-paced science documentary narrator, tight continuous cadence "
            "with very brief natural transitions and no long pauses, clear American English"
        )
    elif mode == "sleep":
        style = (
            "deep, warm, calm, unhurried late-night space documentary narrator, "
            "soft velvety voice for sleep"
        )
    else:
        style = (
            "rich, cinematic, authoritative space documentary narrator, "
            "smooth engaging rhythm, clear American English"
        )

    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    headers = {
        "x-goog-api-key": GEMINI_API_KEY,
        "Content-Type": "application/json",
    }
    fatal_auth_or_schema_count = 0
    last_err: Optional[Exception] = None
    temp_raw = output_wav.with_suffix(".gemini.raw")

    for tts_model in GEMINI_TTS_MODELS:
        payload = {
            "model": tts_model,
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [{"type": "speech_metadata", "style": style}],
                        }
                    ],
                }
            ],
            "response_format": {"type": "audio"},
            "generation_config": {
                "speech_config": [{"voice": voice}],
            },
        }
        for attempt in range(1, 3):
            try:
                _pace_gemini_call(min_gap=13.0)
                resp = requests.post(url, headers=headers, json=payload, timeout=120)
                if resp.status_code in {400, 401, 403, 404}:
                    fatal_auth_or_schema_count += 1
                    body_preview = (resp.text or "")[:240].replace("\n", " ")
                    last_err = RuntimeError(
                        f"Gemini TTS HTTP {resp.status_code} ({tts_model}): {body_preview}"
                    )
                    print(f"Gemini TTS uyarısı ({tts_model}): HTTP {resp.status_code} — {body_preview}")
                    break
                if resp.status_code == 429:
                    ra = resp.headers.get("Retry-After", "")
                    wait_sec = max(int(ra) if ra.isdigit() else 0, attempt * 15)
                    last_err = RuntimeError(f"Gemini TTS 429 rate limit ({tts_model})")
                    print(f"Gemini TTS 429 ({tts_model}, deneme {attempt}/2): {wait_sec}s bekleniyor...")
                    if attempt == 1:
                        time.sleep(min(wait_sec, 30))
                        continue
                    break
                resp.raise_for_status()
                extracted = _extract_gemini_audio_bytes(resp.json())
                if not extracted:
                    raise ValueError(f"Gemini TTS returned no audio payload ({tts_model}).")
                audio_bytes, mime_type = extracted
                if len(audio_bytes) < 2048:
                    raise ValueError(f"Gemini TTS audio too small ({len(audio_bytes)} bytes).")
                temp_raw.write_bytes(audio_bytes)
                if audio_bytes[:4] == b"RIFF" or "wav" in mime_type.lower():
                    run_ffmpeg(
                        [
                            "ffmpeg", "-y", "-i", str(temp_raw),
                            "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                            str(output_wav),
                        ],
                        f"gemini_wav_{output_wav.stem}",
                    )
                else:
                    run_ffmpeg(
                        [
                            "ffmpeg", "-y",
                            "-f", "s16le", "-ar", "24000", "-ac", "1",
                            "-i", str(temp_raw),
                            "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                            str(output_wav),
                        ],
                        f"gemini_pcm_{output_wav.stem}",
                    )
                dur = get_media_duration(output_wav)
                if dur < 1.5:
                    raise ValueError(f"Gemini TTS duration too short ({dur:.2f}s).")
                _GEMINI_TTS_AVAILABLE = True
                print(f"Gemini 3.8 TTS başarılı ({tts_model}, ses: {voice}, ham süre: {dur:.2f}s).")
                return [], dur
            except Exception as err:
                last_err = err
                print(f"Gemini TTS deneme uyarısı ({tts_model}, {attempt}/2): {err}")
                if attempt == 1 and "HTTP" not in str(err):
                    time.sleep(3)
            finally:
                temp_raw.unlink(missing_ok=True)

    if fatal_auth_or_schema_count >= len(GEMINI_TTS_MODELS):
        _GEMINI_TTS_AVAILABLE = False
    raise last_err if last_err else RuntimeError("Gemini TTS synthesis failed.")


def _estimate_word_weight(word: str) -> float:
    alpha = re.sub(r"[^a-zA-Z]", "", word).lower()
    if not alpha:
        return 1.4
    syllables = len(re.findall(r"[aeiouy]+", alpha))
    if alpha.endswith("e") and syllables > 1:
        syllables -= 1
    syllables = max(1, syllables)
    return max(1.4, syllables * 1.4 + 0.30 * len(alpha))


def align_words_to_speech_waveform(
    text: str, audio: Any, sr: int
) -> list[dict[str, Any]]:
    """Maps spoken words strictly onto active voiced energy regions in the waveform."""
    import numpy as np

    words = [w for w in text.split() if w.strip()]
    if not words or len(audio) == 0:
        return []

    total_dur = len(audio) / float(sr)
    hop = max(1, int(round(sr * 0.01)))
    n_frames = max(1, int(math.ceil(len(audio) / float(hop))))
    padded = np.zeros(n_frames * hop, dtype=np.float32)
    padded[: len(audio)] = audio
    frames = padded.reshape(n_frames, hop)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)

    p90 = float(np.percentile(rms, 90)) if n_frames > 0 else 0.05
    thresh = max(0.012, p90 * 0.07)
    voiced = (rms >= thresh).astype(np.int32)

    # Bridge micro stop-consonant dips < 60ms (6 frames)
    gap_count = 0
    gap_start = -1
    for i in range(n_frames):
        if voiced[i] == 0:
            if gap_count == 0:
                gap_start = i
            gap_count += 1
        else:
            if 0 < gap_count < 6 and gap_start > 0:
                voiced[gap_start:i] = 1
            gap_count = 0

    frame_dt = hop / float(sr)
    if int(np.sum(voiced)) == 0:
        # Fallback uniform weight distribution
        weights = [_estimate_word_weight(w) for w in words]
        total_w = sum(weights) or 1.0
        cur = 0.0
        out = []
        for idx, (w, wt) in enumerate(zip(words, weights)):
            nxt = total_dur if idx == len(words) - 1 else min(total_dur, cur + total_dur * (wt / total_w))
            out.append({"text": w, "start": cur, "end": max(cur + 0.05, nxt)})
            cur = nxt
        return out

    cum_voiced = np.cumsum(voiced.astype(np.float64)) * frame_dt
    total_voiced = float(cum_voiced[-1])

    weights = [_estimate_word_weight(w) for w in words]
    total_w = sum(weights) or 1.0

    def _voiced_to_time(v_pos: float) -> float:
        idx = int(np.searchsorted(cum_voiced, np.clip(v_pos, 0.0, total_voiced), side="left"))
        return min(total_dur, idx * frame_dt)

    aligned: list[dict[str, Any]] = []
    acc_w = 0.0
    for idx, (w, wt) in enumerate(zip(words, weights)):
        v0 = total_voiced * (acc_w / total_w)
        acc_w += wt
        v1 = total_voiced if idx == len(words) - 1 else total_voiced * (acc_w / total_w)
        s = _voiced_to_time(v0)
        e = _voiced_to_time(v1)
        if aligned and s < aligned[-1]["start"]:
            s = aligned[-1]["start"]
        e = max(s + 0.05, min(total_dur, e))
        aligned.append({"text": w, "start": s, "end": e})
    return aligned


def tighten_and_normalize_voice_wav(
    wav_path: Path,
    boundaries: list[dict[str, Any]],
    text: str,
    mode: str,
) -> tuple[list[dict[str, Any]], float, dict[str, float]]:
    """Caps dead-air pauses with 12ms cosine crossfades, remaps timings, and RMS-normalizes."""
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(str(wav_path), dtype="float32")
    if data.ndim > 1:
        audio = np.mean(data, axis=1).astype(np.float32)
    else:
        audio = np.asarray(data, dtype=np.float32)
    sr = int(sr)
    raw_len = len(audio)
    raw_dur = raw_len / float(sr) if sr > 0 else 0.0
    if raw_len == 0 or sr <= 0:
        raise ValueError(f"Empty WAV file for tightening: {wav_path}")

    if mode == "short":
        lead_cap, trail_cap, max_internal_gap, pad = 0.02, 0.04, 0.14, 0.025
    elif mode == "sleep":
        lead_cap, trail_cap, max_internal_gap, pad = 0.20, 0.60, 0.70, 0.055
    else:
        lead_cap, trail_cap, max_internal_gap, pad = 0.10, 0.25, 0.38, 0.045

    hop = max(1, int(round(sr * 0.01)))

    # Step 1: Broadcast RMS normalization FIRST (active voiced frames -> -16 dBFS + soft limiter)
    # so silence detection and FFmpeg silencedetect=-35dB share the exact same absolute floor.
    n_init = max(1, int(math.ceil(raw_len / float(hop))))
    i_pad = np.zeros(n_init * hop, dtype=np.float32)
    i_pad[:raw_len] = audio
    i_rms = np.sqrt(np.mean(i_pad.reshape(n_init, hop) ** 2, axis=1) + 1e-12)
    i_p90 = float(np.percentile(i_rms, 90))
    i_thresh = max(0.010, i_p90 * 0.07)
    i_active = i_rms >= i_thresh
    if np.any(i_active):
        init_active_rms = float(np.sqrt(np.mean(i_rms[i_active] ** 2)))
    else:
        init_active_rms = float(np.sqrt(np.mean(audio ** 2) + 1e-12))
    if init_active_rms > 1e-4:
        gain = min(12.0, 0.1585 / init_active_rms)
        audio = audio * gain
    abs_a = np.abs(audio)
    over_a = abs_a > 0.85
    if np.any(over_a):
        audio[over_a] = np.sign(audio[over_a]) * (
            0.85 + 0.08 * np.tanh((abs_a[over_a] - 0.85) / 0.08)
        )
    audio = np.clip(audio, -0.95, 0.95).astype(np.float32)

    # Step 2: Detect silences on the normalized waveform using fixed -35 dBFS (0.0178) floor
    # (exact match to FFmpeg silencedetect=noise=-35dB).
    n_frames = max(1, int(math.ceil(raw_len / float(hop))))
    padded = np.zeros(n_frames * hop, dtype=np.float32)
    padded[:raw_len] = audio
    frames = padded.reshape(n_frames, hop)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
    thresh = 0.0178

    silent_mask = rms < thresh
    sil_spans: list[tuple[float, float]] = []
    in_sil = False
    s_idx = 0
    for i in range(n_frames):
        if silent_mask[i] and not in_sil:
            in_sil = True
            s_idx = i
        elif not silent_mask[i] and in_sil:
            in_sil = False
            sil_spans.append((s_idx * hop / float(sr), i * hop / float(sr)))
    if in_sil:
        sil_spans.append((s_idx * hop / float(sr), raw_dur))

    def _snap_hop(sample_idx: int) -> int:
        return max(0, min(raw_len, (sample_idx // hop) * hop))

    # Build removal intervals (snapped to 10ms hop boundaries so frame phase never shifts)
    removals: list[tuple[int, int]] = []
    for sp_start, sp_end in sil_spans:
        is_lead = sp_start <= 0.015
        is_trail = sp_end >= raw_dur - 0.015
        if is_lead and is_trail:
            # Completely silent file — leave untouched so QC catches it cleanly
            continue
        if is_lead:
            keep_end = sp_end - pad
            trim_start = 0
            trim_end = _snap_hop(int(round((keep_end - lead_cap) * sr)))
            if trim_end > trim_start + hop:
                removals.append((trim_start, min(raw_len, trim_end)))
        elif is_trail:
            keep_start = sp_start + pad
            trim_start = _snap_hop(int(round((keep_start + trail_cap) * sr)))
            trim_end = raw_len
            if trim_end > trim_start + hop:
                removals.append((max(0, trim_start), trim_end))
        else:
            dur = sp_end - sp_start
            if dur > max_internal_gap:
                # Trim from the middle of the silent span so both consonant tails & attacks stay safe
                safe_inner_s = sp_start + pad
                safe_inner_e = sp_end - pad
                usable = safe_inner_e - safe_inner_s
                target_mid_keep = max(0.0, max_internal_gap - 2.0 * pad)
                if usable > target_mid_keep + 0.01:
                    excess = usable - target_mid_keep
                    center = 0.5 * (safe_inner_s + safe_inner_e)
                    r0 = _snap_hop(int(round((center - 0.5 * excess) * sr)))
                    r1 = _snap_hop(int(round((center + 0.5 * excess) * sr)))
                    if r1 > r0 + hop:
                        removals.append((max(0, r0), min(raw_len, r1)))

    # Merge overlapping/adjacent removals and invert into kept chunks
    kept_ranges: list[tuple[int, int]] = []
    cur = 0
    for r0, r1 in sorted(removals):
        if r0 > cur:
            kept_ranges.append((cur, r0))
        cur = max(cur, r1)
    if cur < raw_len:
        kept_ranges.append((cur, raw_len))
    if not kept_ranges:
        kept_ranges = [(0, raw_len)]

    # Assemble tightened audio with 12ms cosine crossfade across cut joins + exact sample map
    xfade_n = max(8, int(round(sr * 0.012)))
    sample_map: list[tuple[float, float, float]] = []
    assembled: Optional[np.ndarray] = None
    out_cursor = 0

    for idx, (k0, k1) in enumerate(kept_ranges):
        seg = audio[k0:k1].copy()
        if len(seg) == 0:
            continue
        if assembled is None:
            sample_map.append((k0 / float(sr), k1 / float(sr), 0.0))
            assembled = seg
            out_cursor = len(seg)
        else:
            ov = min(xfade_n, len(assembled) // 3, len(seg) // 3)
            if ov > 4:
                fade_out = 0.5 + 0.5 * np.cos(np.linspace(0.0, np.pi, ov, dtype=np.float32))
                fade_in = 1.0 - fade_out
                assembled[-ov:] = assembled[-ov:] * fade_out + seg[:ov] * fade_in
                new_start_s = (out_cursor - ov) / float(sr)
                sample_map.append((k0 / float(sr), k1 / float(sr), new_start_s))
                assembled = np.concatenate([assembled, seg[ov:]])
                out_cursor = len(assembled)
            else:
                new_start_s = out_cursor / float(sr)
                sample_map.append((k0 / float(sr), k1 / float(sr), new_start_s))
                assembled = np.concatenate([assembled, seg])
                out_cursor = len(assembled)

    tightened = assembled if assembled is not None else audio.copy()
    tightened = np.clip(tightened, -0.95, 0.95).astype(np.float32)
    tight_dur = len(tightened) / float(sr)

    # Remap existing WordBoundary timings deterministically, or align via waveform energy
    def _remap_time(t_orig: float) -> float:
        if not sample_map:
            return min(tight_dur, max(0.0, t_orig))
        for o0, o1, ns in sample_map:
            if t_orig < o0:
                return min(tight_dur, max(0.0, ns))
            if o0 <= t_orig <= o1:
                return min(tight_dur, max(0.0, ns + (t_orig - o0)))
        return tight_dur

    if boundaries:
        new_boundaries: list[dict[str, Any]] = []
        for item in boundaries:
            tok = str(item.get("text", "")).strip()
            if not tok:
                continue
            ns = _remap_time(float(item.get("start", 0.0)))
            ne = _remap_time(float(item.get("end", float(item.get("start", 0.0)) + 0.08)))
            if new_boundaries and ns < new_boundaries[-1]["start"]:
                ns = new_boundaries[-1]["start"]
            ne = max(ns + 0.05, min(tight_dur, ne))
            new_boundaries.append({"text": tok, "start": ns, "end": ne})
    else:
        new_boundaries = align_words_to_speech_waveform(text, tightened, sr)

    sf.write(str(wav_path), tightened, sr, subtype="PCM_16")

    # Measure final silence & level QC metrics directly on the written waveform at -35 dBFS
    n_q = max(1, int(math.ceil(len(tightened) / float(hop))))
    q_pad = np.zeros(n_q * hop, dtype=np.float32)
    q_pad[: len(tightened)] = tightened
    q_rms = np.sqrt(np.mean(q_pad.reshape(n_q, hop) ** 2, axis=1) + 1e-12)
    q_thresh = 0.0178  # exact -35 dBFS floor matching FFmpeg silencedetect=noise=-35dB
    q_sil = q_rms < q_thresh

    gap_spans: list[tuple[float, float]] = []
    cur_g = 0
    g_start = 0
    for idx_q, val in enumerate(q_sil):
        if val:
            if cur_g == 0:
                g_start = idx_q
            cur_g += 1
        elif cur_g > 0:
            gap_spans.append((cur_g * hop / float(sr), g_start * hop / float(sr)))
            cur_g = 0
    if cur_g > 0:
        gap_spans.append((cur_g * hop / float(sr), g_start * hop / float(sr)))

    max_gap = max((g for g, _ in gap_spans), default=0.0)
    gaps_over_025 = sum(1 for g, _ in gap_spans if g > 0.25)
    top_spans = sorted((s for s in gap_spans if s[0] >= 0.12), key=lambda x: x[0], reverse=True)[:3]
    top_gaps_str = "[" + ", ".join(f"{g:.2f}s@{st:.2f}s" for g, st in top_spans) + "]"
    q_active = q_rms >= q_thresh
    final_active_rms = float(np.sqrt(np.mean(q_rms[q_active] ** 2))) if np.any(q_active) else float(np.sqrt(np.mean(tightened ** 2) + 1e-12))
    active_rms_db = 20.0 * math.log10(max(1e-6, final_active_rms))
    peak_db = 20.0 * math.log10(max(1e-6, float(np.max(np.abs(tightened)))))

    qc: dict[str, Any] = {
        "raw_dur": raw_dur,
        "tight_dur": tight_dur,
        "removed_silence": max(0.0, raw_dur - tight_dur),
        "max_gap": max_gap,
        "gaps_over_025": float(gaps_over_025),
        "active_rms_db": active_rms_db,
        "peak_db": peak_db,
        "top_gaps_str": top_gaps_str,
    }
    return new_boundaries, tight_dur, qc


def audit_final_mp4_audio(mp4_path: Path, mode: str) -> dict[str, Any]:
    """Runs FFmpeg silencedetect + volumedetect on final rendered MP4 and logs exact QC metrics."""
    cmd = [
        "ffmpeg", "-hide_banner",
        "-i", str(mp4_path),
        "-vn",
        "-af", "silencedetect=noise=-35dB:d=0.25,volumedetect",
        "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    stderr = proc.stderr or ""
    silences = [float(m) for m in re.findall(r"silence_duration:\s*([0-9.]+)", stderr)]
    mean_m = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", stderr)
    max_m = re.search(r"max_volume:\s*([-\d.]+)\s*dB", stderr)
    mean_db = float(mean_m.group(1)) if mean_m else 0.0
    max_db = float(max_m.group(1)) if max_m else 0.0
    max_sil = max(silences) if silences else 0.0
    codec_info = ""
    try:
        codec_info = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=codec_name,sample_rate,channels",
                "-of", "csv=p=0", str(mp4_path),
            ],
            text=True,
        ).strip()
    except Exception:
        pass
    print(
        f"[AUDIO QC - FINAL MP4] mode={mode} | stream={codec_info} | silences>=0.25s={len(silences)} | "
        f"max_silence={max_sil:.2f}s | mean_volume={mean_db:.1f}dB | max_volume={max_db:.1f}dB"
    )
    return {
        "silence_count": len(silences),
        "max_silence": max_sil,
        "mean_volume": mean_db,
        "max_volume": max_db,
    }


def synthesize_narration(
    text: str,
    kokoro_voice: tuple[str, str],
    edge_voice: str,
    mode: str,
    output_wav: Path,
    gemini_voice: Optional[str] = None,
    allow_gemini: bool = True,
) -> tuple[list[dict[str, Any]], float]:
    """Tier 1: Gemini 3.8 Studio TTS -> Tier 2: US Edge-TTS -> Tier 3: Kokoro-ONNX + Universal Silence Tightener."""
    global _LAST_TTS_VOICE, _LAST_TTS_ENGINE
    spoken_text = normalize_spoken_english_for_tts(text)

    if mode == "sleep":
        edge_rate = "-8%"
        kokoro_speed = 0.92
    elif mode == "long":
        edge_rate = "-2%"
        kokoro_speed = 0.96
    else:
        edge_rate = "+8%"
        kokoro_speed = 1.02

    wb: list[dict[str, Any]] = []
    engine_label = ""
    chosen_voice = ""

    # Tier 1: Gemini 3.8 Native Studio TTS for short & long (keep sleep 100% consistent on Edge-TTS across 12 acts)
    if (
        allow_gemini
        and mode in {"short", "long"}
        and GEMINI_API_KEY
        and _GEMINI_TTS_AVAILABLE is not False
    ):
        g_voice = gemini_voice or random.choice(GEMINI_TTS_VOICES)
        try:
            wb, _ = synthesize_speech_gemini_tts(spoken_text, g_voice, mode, output_wav)
            engine_label = f"gemini-3.8-tts:{g_voice}"
            chosen_voice = f"gemini:{g_voice}"
        except Exception as err:
            print(f"Gemini TTS kullanılamadı ({err}), US Edge-TTS yedeğine geçiliyor...")

    # Tier 2: Microsoft Azure US Neural Edge-TTS
    if not engine_label:
        try:
            wb, _ = synthesize_speech_edge_fallback(spoken_text, edge_voice, edge_rate, output_wav)
            engine_label = f"edge-tts:{edge_voice}"
            chosen_voice = edge_voice
        except Exception as err:
            print(f"Edge-TTS kullanılamadı ({err}), Kokoro-ONNX yedeğine geçiliyor...")

    # Tier 3: Local Kokoro-ONNX fallback
    if not engine_label:
        wb, _ = synthesize_speech_kokoro(
            spoken_text, kokoro_voice[0], kokoro_voice[1], kokoro_speed, output_wav, mode
        )
        engine_label = f"kokoro:{kokoro_voice[0]}"
        chosen_voice = f"kokoro:{kokoro_voice[0]}"

    _LAST_TTS_ENGINE = engine_label
    _LAST_TTS_VOICE = chosen_voice

    wb_tight, tight_dur, qc = tighten_and_normalize_voice_wav(output_wav, wb, spoken_text, mode)
    print(
        f"[AUDIO QC - VOICE] engine={engine_label} | raw={qc['raw_dur']:.2f}s -> tight={qc['tight_dur']:.2f}s "
        f"(removed {qc['removed_silence']:.2f}s) | max_gap={qc['max_gap']:.2f}s | "
        f"gaps>0.25s={int(qc['gaps_over_025'])} | top_gaps={qc.get('top_gaps_str', '[]')} | "
        f"rms={qc['active_rms_db']:.1f}dB | peak={qc['peak_db']:.1f}dB"
    )
    if mode == "short" and qc["max_gap"] > 0.32:
        raise RuntimeError(
            f"Short voice QC FAILED: max_gap={qc['max_gap']:.2f}s > 0.32s (engine={engine_label})"
        )
    return wb_tight, tight_dur


def get_media_duration(path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return float(out)


def is_valid_video(path: Path, min_duration: float = 1.0, min_bytes: int = 25_000) -> bool:
    try:
        return (
            path.exists()
            and path.stat().st_size > min_bytes
            and get_media_duration(path) >= min_duration
        )
    except Exception:
        return False


def is_valid_image(path: Path) -> bool:
    try:
        if not path.exists() or path.stat().st_size < 5_000:
            return False
        with Image.open(path) as img:
            img.verify()
        return True
    except Exception:
        return False


def is_cosmic_editorial_image(
    path: Path,
    min_width: int = 640,
    min_luma: float = 10.0,
    max_luma: float = 190.0,
) -> bool:
    """Validates cosmic photos and rejects white-background diagrams, tiny icons, or solid black frames."""
    if not is_valid_image(path):
        return False
    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            if w < min_width or h < 360:
                return False
            gray = rgb.convert("L")
            mean_luma = ImageStat.Stat(gray).mean[0]
            if mean_luma < min_luma or mean_luma > max_luma:
                return False

            bx = max(4, int(w * 0.06))
            by = max(4, int(h * 0.06))
            strips = [
                gray.crop((0, 0, w, by)),
                gray.crop((0, h - by, w, h)),
                gray.crop((0, 0, bx, h)),
                gray.crop((w - bx, 0, w, h)),
            ]
            border_luma = sum(ImageStat.Stat(s).mean[0] for s in strips) / 4.0
            if border_luma > 180.0:
                return False
        return True
    except Exception:
        return False


def is_cosmic_thumbnail_image(path: Path) -> bool:
    """Requires vivid, colorful, high-contrast NASA space photography (rejects flat starfields & B&W line shots)."""
    if not is_cosmic_editorial_image(path, min_width=640, min_luma=26.0, max_luma=185.0):
        return False
    try:
        import numpy as np
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            gray = rgb.convert("L")
            stddev = ImageStat.Stat(gray).stddev[0]
            if stddev < 26.0:
                return False
            arr = np.asarray(rgb.resize((160, 90)), dtype=np.float32)
            chroma = float(np.mean(np.max(arr, axis=2) - np.min(arr, axis=2)))
            return chroma >= 20.0
    except Exception:
        return False


def is_calm_sleep_thumbnail_image(path: Path) -> bool:
    """Requires serene, low-glare deep-space photography (rejects bright blinding galaxy cores)."""
    if not is_cosmic_editorial_image(path, min_width=640, min_luma=16.0, max_luma=115.0):
        return False
    try:
        with Image.open(path) as img:
            gray = img.convert("L")
            stddev = ImageStat.Stat(gray).stddev[0]
            return stddev >= 18.0
    except Exception:
        return False


def is_scroll_stopper_frame0(path: Path) -> bool:
    """Requires bright, vivid, high-contrast space photography for Short Frame-0 scroll-stopping."""
    if not is_cosmic_editorial_image(path, min_width=640, min_luma=40.0, max_luma=190.0):
        return False
    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            r_m, g_m, b_m = ImageStat.Stat(rgb).mean[:3]
            color_spread = max(r_m, g_m, b_m) - min(r_m, g_m, b_m)
            sat_mean = ImageStat.Stat(rgb.convert("HSV")).mean[1]
            return color_spread >= 24.0 or sat_mean >= 35.0
    except Exception:
        return False


def is_safe_atmospheric_tags(tags_str: str) -> bool:
    tokens = {
        tok.strip().lower()
        for tok in re.split(r"[,;\s]+", tags_str or "")
        if tok.strip()
    }
    if tokens & BROLL_TAG_BLACKLIST:
        return False
    return bool(tokens & BROLL_SPACE_REQUIRED_TAGS)


def is_dark_space_clip(path: Path, min_duration: float = 1.5) -> bool:
    if not is_valid_video(path, min_duration=min_duration):
        return False
    sample_jpg = path.with_suffix(".probe.jpg")
    try:
        run_ffmpeg(
            [
                "ffmpeg", "-y",
                "-ss", "0.6",
                "-i", str(path),
                "-frames:v", "1",
                str(sample_jpg),
            ],
            f"probe_{path.name}",
        )
        if not sample_jpg.exists():
            return False
        with Image.open(sample_jpg) as img:
            luma = ImageStat.Stat(img.convert("L")).mean[0]
        return 8.0 <= luma <= 175.0
    except Exception:
        return False
    finally:
        sample_jpg.unlink(missing_ok=True)


def normalize_nasa_url(url: str) -> str:
    """Upgrades NASA asset URLs to HTTPS and safely percent-encodes spaces in paths."""
    raw = url.strip()
    if raw.startswith("http://"):
        raw = "https://" + raw[len("http://"):]
    parsed = urllib.parse.urlsplit(raw)
    safe_path = urllib.parse.quote(urllib.parse.unquote(parsed.path), safe="/~._-(),")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, safe_path, parsed.query, parsed.fragment))


def _nasa_text_is_clean(item: dict[str, Any], extra_blacklist: Optional[set[str]] = None) -> bool:
    data = (item.get("data") or [{}])[0]
    parts = [
        str(data.get("title", "")),
        str(data.get("description", ""))[:500],
        " ".join(str(k) for k in (data.get("keywords") or [])),
    ]
    blob = " ".join(parts).lower()
    blacklist = NASA_TEXT_BLACKLIST | (extra_blacklist or set())
    for term in blacklist:
        if " " in term:
            if term in blob:
                return False
        elif re.search(rf"\b{re.escape(term)}\b", blob):
            return False
    return True


def _sanitize_nasa_queries(query: str) -> list[str]:
    cleaned = re.sub(r"[^a-zA-Z0-9\s-]", " ", query or "").strip()
    tokens = [t for t in cleaned.split() if len(t) >= 3]
    candidates: list[str] = []
    if len(tokens) >= 2:
        candidates.append(" ".join(tokens[:2]))
    if tokens:
        candidates.append(tokens[0])
        if len(tokens) >= 2 and tokens[1] != tokens[0]:
            candidates.append(tokens[1])
    return candidates or ["nebula"]


def format_ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def sanitize_ass_text(text: str) -> str:
    return (
        text.replace("{", "")
        .replace("}", "")
        .replace("\r", " ")
        .replace("\n", " ")
        .strip()
    )


def format_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000.0)))
    h = ms_total // 3_600_000
    m = (ms_total % 3_600_000) // 60_000
    s = (ms_total % 60_000) // 1000
    ms = ms_total % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt_from_boundaries(
    boundaries: list[dict[str, Any]], output_srt: Path, words_per_cue: int = 8
) -> Path:
    """Generates clean English SRT transcript for YouTube Data API SEO indexing."""
    cues: list[str] = []
    idx = 1
    i = 0
    n = len(boundaries)
    while i < n:
        chunk = boundaries[i : i + words_per_cue]
        words = [str(item.get("text", "")).replace("\n", " ").strip() for item in chunk]
        words = [w for w in words if w]
        if words:
            st = float(chunk[0].get("start", 0.0))
            en = max(st + 0.35, float(chunk[-1].get("end", st + 0.5)))
            cues.append(f"{idx}\n{format_srt_time(st)} --> {format_srt_time(en)}\n{' '.join(words)}\n")
            idx += 1
        i += words_per_cue
    output_srt.write_text("\n".join(cues), encoding="utf-8")
    return output_srt


def build_long_srt(
    act_entries: list[tuple[str, float, float, list[dict[str, Any]], str]],
    output_srt: Path,
    words_per_cue: int = 10,
) -> Path:
    """Generates full documentary English SRT transcript across all acts."""
    shifted: list[dict[str, Any]] = []
    for _, offset, _, boundaries, _ in act_entries:
        for b in boundaries:
            shifted.append(
                {
                    "text": b.get("text", ""),
                    "start": offset + float(b.get("start", 0.0)),
                    "end": offset + float(b.get("end", float(b.get("start", 0.0)) + 0.1)),
                }
            )
    return build_srt_from_boundaries(shifted, output_srt, words_per_cue=words_per_cue)


def build_shorts_kinetic_ass(
    boundaries: list[dict[str, Any]],
    highlight_words: list[str],
    output_ass: Path,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    hook_banner: str = "",
    total_duration: float = 0.0,
    stage_badges: Optional[list[dict[str, Any]]] = None,
    caption_position: str = "center",
) -> None:
    """Builds Frame-0 HookBanner, top retention ProgressBar, StageBadges & kinetic gold/cyan captions."""
    _ = {re.sub(r"[^a-z]", "", w.lower()) for w in highlight_words if w}

    if caption_position == "lower":
        # Safe lower-third zone below 30fps sim arena (y<=1280) and above YouTube Shorts UI (y>=1650)
        default_style = "Style: Default,DejaVu Sans,68,&H00FFFFFF,&H00F8BD38,&H00000000,&HB0000000,-1,0,0,0,100,100,1,0,1,6,3,2,70,70,350,1"
    else:
        default_style = "Style: Default,DejaVu Sans,74,&H00FFFFFF,&H00F8BD38,&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,7,3,5,90,90,420,1"

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{default_style}
Style: HookBanner,DejaVu Sans,60,&H0015CCFA,&H00FFFFFF,&H00000000,&HC0000000,-1,0,0,0,100,100,2,0,1,7,3,8,90,90,220,1
Style: StageBadge,DejaVu Sans,44,&H00F8BD38,&H00FFFFFF,&H00000000,&HC0000000,-1,0,0,0,100,100,2,0,1,6,2,8,70,70,315,1
Style: ProgressBar,DejaVu Sans,10,&H00F8BD38,&H00F8BD38,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    if total_duration > 0.2:
        dur_ms = max(200, int(round(total_duration * 1000.0)))
        lines.append(
            f"Dialogue: 2,0:00:00.00,{format_ass_time(total_duration)},ProgressBar,,0,0,0,,"
            + r"{\an7\pos(0,0)\p1\c&H00F8BD38&\bord0\shad0\clip(0,0,0,10)\t(0,"
            + str(dur_ms)
            + r",\clip(0,0,1080,10))}m 0 0 l 1080 0 l 1080 10 l 0 10{\p0}"
            + "\n"
        )

    clean_banner = sanitize_ass_text(hook_banner).upper()
    if clean_banner:
        banner_words = clean_banner.split()[:5]
        lines.append(
            "Dialogue: 1,0:00:00.00,0:00:02.60,HookBanner,,0,0,0,,"
            + r"{\fscx114\fscy114\t(0,220,\fscx100\fscy100)\fad(0,220)}"
            + " ".join(banner_words)
            + "\n"
        )

    for badge in (stage_badges or []):
        b_txt = sanitize_ass_text(str(badge.get("text", ""))).upper()
        b_start = max(0.0, float(badge.get("start", 0.0)))
        b_end = float(badge.get("end", b_start + 1.8))
        if b_txt and b_end > b_start + 0.35:
            lines.append(
                f"Dialogue: 1,{format_ass_time(b_start)},{format_ass_time(b_end)},StageBadge,,0,0,0,,"
                + r"{\fscx108\fscy108\t(0,160,\fscx100\fscy100)\fad(80,150)}"
                + b_txt
                + "\n"
            )

    i = 0
    n = len(boundaries)
    while i < n:
        group = boundaries[i : i + 3]
        if len(group) == 3 and re.search(r"[.,!?;:]$", str(group[1]["text"])):
            group = group[:2]
            i += 2
        elif len(group) == 3 and sum(len(str(x["text"])) for x in group) > 19:
            group = group[:2]
            i += 2
        else:
            i += len(group)

        next_group_start = (
            float(boundaries[i]["start"]) if i < n else float(group[-1]["end"]) + 0.08
        )
        clean_words = [sanitize_ass_text(str(item["text"])).upper() for item in group]
        clean_words = [w for w in clean_words if w]
        if not clean_words:
            continue

        for active_idx in range(len(group)):
            w_start = float(group[active_idx]["start"])
            if active_idx + 1 < len(group):
                w_end = max(w_start + 0.06, float(group[active_idx + 1]["start"]))
            else:
                natural_end = max(float(group[active_idx]["end"]), w_start + 0.12)
                w_end = min(natural_end, max(w_start + 0.08, next_group_start))

            tokens = []
            for idx, word_txt in enumerate(clean_words):
                if idx == active_idx:
                    # Highlight numbers in electric cyan, power words in solar gold (ASS is BGR)
                    color = r"&H00F8BD38&" if any(c.isdigit() for c in word_txt) else r"&H0015CCFA&"
                    tokens.append(
                        r"{\fscx112\fscy112\c" + color + "}"
                        + word_txt
                        + r"{\fscx100\fscy100\c&H00FFFFFF&}"
                    )
                else:
                    tokens.append(word_txt)

            lines.append(
                f"Dialogue: 0,{format_ass_time(w_start)},{format_ass_time(w_end)},Default,,0,0,0,,{' '.join(tokens)}\n"
            )

    output_ass.write_text("".join(lines), encoding="utf-8")


def build_long_documentary_ass(
    act_entries: list[tuple[str, float, float, list[dict[str, Any]], str]],
    output_ass: Path,
    play_res_x: int = 1920,
    play_res_y: int = 1080,
    sleep_mode: bool = False,
) -> None:
    """Combines LongSub, ChapterCard, and FactCard; uses dimmed low-glare colors in sleep mode."""
    if sleep_mode:
        # Soft silver-blue dimmed palette for dark bedrooms (ASS BGR)
        sub_style = "Style: LongSub,DejaVu Sans,34,&H00BDA89A,&H00D8B89A,&H00000000,&H60000000,0,0,0,0,100,100,0.4,0,1,2,1,2,180,180,48,1"
        ch_style = "Style: ChapterCard,DejaVu Sans,38,&H00D8B89A,&H00BDA89A,&H00000000,&H70000000,0,0,0,0,100,100,2,0,1,2.5,1,8,140,140,64,1"
        fact_style = "Style: FactCard,DejaVu Serif,40,&H00C8B8AA,&H00D8B89A,&H00000000,&H80000000,0,-1,0,0,100,100,0.6,0,1,2,1,5,240,240,180,1"
    else:
        sub_style = "Style: LongSub,DejaVu Sans,42,&H00F4F6FA,&H00F8BD38,&H00000000,&H80000000,-1,0,0,0,100,100,0.5,0,1,2.5,1.5,2,140,140,52,1"
        ch_style = "Style: ChapterCard,DejaVu Sans,44,&H00F8BD38,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,2,0,1,3.5,2,8,120,120,68,1"
        fact_style = "Style: FactCard,DejaVu Serif,46,&H0015CCFA,&H00FFFFFF,&H00000000,&HA0000000,0,-1,0,0,100,100,0.8,0,1,3,2,5,220,220,180,1"

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{sub_style}
{ch_style}
{fact_style}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    for act_idx, (chapter_title, offset, act_dur, boundaries, cosmic_fact) in enumerate(act_entries):
        roman = ROMAN_NUMERALS[act_idx] if act_idx < len(ROMAN_NUMERALS) else str(act_idx + 1)
        clean_title = sanitize_ass_text(chapter_title).upper()
        # Act 0 in V10 Long mode opens directly with a frosted-glass procedural sim header (avoid colliding overlay)
        if sleep_mode or act_idx > 0:
            card_start = offset + (1.0 if sleep_mode else 0.35)
            card_dur = 5.5 if sleep_mode else 4.3
            card_end = min(offset + act_dur, card_start + card_dur)
            if card_end > card_start + 0.5:
                fade = r"{\fad(900,1200)}" if sleep_mode else r"{\fad(450,650)}"
                lines.append(
                    f"Dialogue: 1,{format_ass_time(card_start)},{format_ass_time(card_end)},ChapterCard,,0,0,0,,"
                    f"{fade}PART {roman}  •  {clean_title}\n"
                )

        clean_fact = sanitize_ass_text(cosmic_fact)
        if clean_fact and act_dur > 24.0 and not sleep_mode:
            # Place FactCard inside Scene 2 (62% of act) so it never overlaps Scene 1's procedural simulation
            f_start = offset + min(act_dur * 0.62, max(8.0, act_dur - 9.0))
            f_end = min(offset + act_dur - 1.2, f_start + 5.8)
            if f_end > f_start + 1.5:
                lines.append(
                    f"Dialogue: 2,{format_ass_time(f_start)},{format_ass_time(f_end)},FactCard,,0,0,0,,"
                    + r"{\fad(550,700)}"
                    + f"{clean_fact}\n"
                )

        i = 0
        n = len(boundaries)
        while i < n:
            chunk = boundaries[i : i + 9]
            cut = len(chunk)
            for j in range(3, len(chunk)):
                if re.search(r"[.!?;:]$", str(chunk[j]["text"])):
                    cut = j + 1
                    break
            chunk = chunk[:cut]
            i += len(chunk)

            words = [sanitize_ass_text(str(item["text"])) for item in chunk]
            words = [w for w in words if w]
            if not words:
                continue

            sub_start = offset + float(chunk[0]["start"])
            sub_end = offset + max(float(chunk[-1]["end"]), float(chunk[0]["start"]) + 0.4)
            if i < n:
                next_start = offset + float(boundaries[i]["start"])
                sub_end = min(sub_end, max(sub_start + 0.25, next_start - 0.02))

            lines.append(
                f"Dialogue: 0,{format_ass_time(sub_start)},{format_ass_time(sub_end)},LongSub,,0,0,0,,{' '.join(words)}\n"
            )

    output_ass.write_text("".join(lines), encoding="utf-8")


def _download_file(url: str, dest: Path, timeout: int = 45, max_bytes: int = 45_000_000) -> bool:
    headers = {"User-Agent": "CosmicParadoxBot/4.0 (https://github.com/rmdnkrts25-a11y/youtube-shorts-bot)"}
    with requests.get(url, headers=headers, stream=True, timeout=timeout) as r:
        r.raise_for_status()
        cl = r.headers.get("Content-Length")
        if cl and cl.isdigit() and int(cl) > max_bytes:
            return False
        written = 0
        with dest.open("wb") as f:
            for chunk in r.iter_content(chunk_size=131_072):
                if not chunk:
                    continue
                written += len(chunk)
                if written > max_bytes:
                    dest.unlink(missing_ok=True)
                    return False
                f.write(chunk)
    return dest.exists() and dest.stat().st_size > 0


def _extract_gemini_image_bytes(data: dict[str, Any]) -> Optional[bytes]:
    last_img: Optional[bytes] = None
    for step in data.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for item in step.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "image" and item.get("data"):
                last_img = base64.b64decode(item["data"])
    if last_img is not None:
        return last_img
    out_img = data.get("output_image")
    if isinstance(out_img, dict) and out_img.get("data"):
        return base64.b64decode(out_img["data"])
    for item in data.get("outputs", []):
        if isinstance(item, dict) and item.get("type") == "image" and item.get("data"):
            return base64.b64decode(item["data"])
    return None


def generate_ai_image_tier1(prompt_text: str, index: int, vertical: bool) -> Optional[Path]:
    """Tier 1: Optional FAL FLUX Schnell or cached-probe Gemini Image API (zero cost when absent)."""
    global _GEMINI_IMAGE_AVAILABLE

    if FAL_KEY:
        try:
            resp = requests.post(
                "https://fal.run/fal-ai/flux/schnell",
                headers={"Authorization": f"Key {FAL_KEY}", "Content-Type": "application/json"},
                json={
                    "prompt": f"ultra detailed deep space NASA astrophotography, {prompt_text}, glowing cosmic nebula, cinematic 8k, no text",
                    "image_size": "portrait_16_9" if vertical else "landscape_16_9",
                    "num_inference_steps": 4,
                },
                timeout=45,
            )
            if resp.ok:
                images = resp.json().get("images", [])
                if images and images[0].get("url"):
                    out_p = WORK_DIR / f"fal_{index}.jpg"
                    if _download_file(images[0]["url"], out_p, timeout=30) and is_valid_image(out_p):
                        return out_p
        except Exception as err:
            print(f"FAL AI görsel uyarısı: {err}")

    if GEMINI_API_KEY and _GEMINI_IMAGE_AVAILABLE is not False:
        aspect_hint = "vertical 9:16 portrait" if vertical else "cinematic 16:9 widescreen"
        hard_fail_count = 0
        rate_limited_count = 0
        for img_model in GEMINI_IMAGE_MODELS:
            try:
                _pace_gemini_call(min_gap=13.0)
                resp = requests.post(
                    "https://generativelanguage.googleapis.com/v1beta/interactions",
                    headers={
                        "x-goog-api-key": GEMINI_API_KEY,
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": img_model,
                        "input": [
                            {
                                "type": "user_input",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": (
                                            f"Create a breathtaking {aspect_hint} deep-space astrophotography cinema frame depicting: "
                                            f"{prompt_text}. James Webb and Interstellar IMAX style luminous nebula, dark obsidian shadows, "
                                            f"zero text, zero letters, zero watermarks, zero UI."
                                        ),
                                    }
                                ],
                            }
                        ],
                        "response_format": {
                            "type": "image",
                            "aspect_ratio": "9:16" if vertical else "16:9",
                        },
                    },
                    timeout=55,
                )
                if resp.status_code in {401, 403}:
                    _GEMINI_IMAGE_AVAILABLE = False
                    return None
                if resp.status_code == 429:
                    rate_limited_count += 1
                    print(f"Nano Banana ({img_model}) 429 — sonraki yedek model deneniyor.")
                    continue
                if resp.status_code in {400, 404}:
                    hard_fail_count += 1
                    continue
                resp.raise_for_status()
                img_bytes = _extract_gemini_image_bytes(resp.json())
                if img_bytes:
                    out_p = WORK_DIR / f"gemini_space_{index}.png"
                    out_p.write_bytes(img_bytes)
                    if is_valid_image(out_p):
                        _GEMINI_IMAGE_AVAILABLE = True
                        return out_p
            except Exception as err:
                print(f"Nano Banana ({img_model}) görsel uyarısı: {err}")
        if (hard_fail_count + rate_limited_count) >= len(GEMINI_IMAGE_MODELS):
            _GEMINI_IMAGE_AVAILABLE = False

    return None


def generate_omni_video_hook(
    prompt_text: str,
    aspect_ratio: str = "16:9",
    duration_sec: int = 6,
    output_mp4: Optional[Path] = None,
) -> Optional[Path]:
    """Optional Tier-0 real AI cinema video cold-open via gemini-omni-1.2-flash (auto circuit-breaker)."""
    global _GEMINI_OMNI_AVAILABLE
    if not GEMINI_API_KEY or _GEMINI_OMNI_AVAILABLE is False:
        return None
    try:
        from google import genai
        from google.genai import errors as genai_errors, types as genai_types
    except Exception:
        _GEMINI_OMNI_AVAILABLE = False
        return None

    clean_prompt = (
        f"In a single unbroken cinematic shot, {str(prompt_text).strip()}. "
        "Photorealistic deep-space IMAX astrophotography, luminous cosmic detail, no dialogue, no text, no watermarks."
    )
    dur = max(3, min(10, int(duration_sec)))
    out_p = output_mp4 or (WORK_DIR / f"omni_hook_{int(time.time())}.mp4")
    print(f"[OMNI] gemini-omni-1.2-flash video kancası deneniyor ({dur}s, {aspect_ratio})...", flush=True)
    try:
        client = genai.Client(
            api_key=GEMINI_API_KEY,
            http_options=genai_types.HttpOptions(timeout=90_000),
        )
        interaction = client.interactions.create(
            model="gemini-omni-1.2-flash",
            input=[{"type": "text", "text": clean_prompt}],
            response_format={
                "type": "video",
                "delivery": "uri",
                "aspect_ratio": aspect_ratio,
                "duration": f"{dur}s",
                "resolution": "720p",
            },
        )
        out_vid = getattr(interaction, "output_video", None)
        if not out_vid or not getattr(out_vid, "uri", None):
            print("[OMNI] Video çıktısı boş döndü — procedural simülasyona geçiliyor.")
            return None
        vid_bytes = client.files.download(file=out_vid.uri)
        out_p.write_bytes(vid_bytes)
        if is_valid_video(out_p, min_bytes=60_000):
            _GEMINI_OMNI_AVAILABLE = True
            print(f"[OMNI] gemini-omni-1.2-flash gerçek hareketli kanca üretildi ({dur}s, {aspect_ratio}).")
            return out_p
    except genai_errors.APIError as err:
        code = getattr(err, "code", None)
        print(f"[OMNI] gemini-omni-1.2-flash kapalı/kotalı (code={code}) — procedural simülasyon kullanılacak.")
        if code in {400, 401, 403, 404, 429}:
            _GEMINI_OMNI_AVAILABLE = False
    except Exception as err:
        print(f"[OMNI] gemini-omni-1.2-flash uyarısı (procedural simülasyon devrede): {str(err)[:220]}")
        _GEMINI_OMNI_AVAILABLE = False
    return None


def download_nasa_space_image(
    query: str,
    index: int,
    seen_ids: set[str],
    validator: Optional[Any] = None,
    preserve_rank: bool = False,
) -> Optional[Path]:
    """Tier 2: Free public-domain NASA 4K space photography (images-api.nasa.gov, zero API key)."""
    check_fn = validator or is_cosmic_editorial_image
    for q in _sanitize_nasa_queries(query):
        try:
            resp = requests.get(
                "https://images-api.nasa.gov/search",
                params={"q": q, "media_type": "image", "page_size": 18},
                timeout=20,
            )
            if not resp.ok:
                continue
            items = resp.json().get("collection", {}).get("items", [])
            if not items:
                continue
            if preserve_rank:
                head = items[:4]
                tail = items[4:12]
                random.shuffle(head)
                items = head + tail
            else:
                random.shuffle(items)
            for item in items[:12]:
                data = (item.get("data") or [{}])[0]
                nasa_id = str(data.get("nasa_id") or "")
                aid = f"nasa_img_{nasa_id}"
                if nasa_id and aid in seen_ids:
                    continue
                if not _nasa_text_is_clean(item):
                    continue
                href = item.get("href", "")
                if not href:
                    continue
                ar = requests.get(normalize_nasa_url(href), timeout=15)
                if not ar.ok:
                    continue
                assets = ar.json()
                if not isinstance(assets, list):
                    continue
                # Prefer ~large.jpg -> ~medium.jpg (avoid massive ~orig.tif files)
                jpg_large = [u for u in assets if isinstance(u, str) and u.lower().endswith("~large.jpg")]
                jpg_med = [u for u in assets if isinstance(u, str) and u.lower().endswith("~medium.jpg")]
                jpg_any = [
                    u for u in assets
                    if isinstance(u, str) and u.lower().endswith(".jpg") and "~thumb" not in u.lower()
                ]
                chosen_list = jpg_large or jpg_med or jpg_any
                if not chosen_list:
                    continue
                img_url = normalize_nasa_url(chosen_list[0])
                out_p = WORK_DIR / f"nasa_{index}.jpg"
                if _download_file(img_url, out_p, timeout=30, max_bytes=20_000_000) and check_fn(out_p):
                    if nasa_id:
                        seen_ids.add(aid)
                    return out_p
        except Exception as err:
            print(f"NASA görsel uyarısı ({q}): {err}")
    return None


def download_nasa_space_video(
    query: str, index: int, seen_ids: set[str]
) -> Optional[Path]:
    """Tier 2 Motion: Real public-domain NASA .mp4 space animations & telescope flythroughs."""
    for q in _sanitize_nasa_queries(query):
        try:
            resp = requests.get(
                "https://images-api.nasa.gov/search",
                params={"q": q, "media_type": "video", "page_size": 12},
                timeout=20,
            )
            if not resp.ok:
                continue
            items = resp.json().get("collection", {}).get("items", [])
            if not items:
                continue
            random.shuffle(items)
            for item in items[:6]:
                data = (item.get("data") or [{}])[0]
                nasa_id = str(data.get("nasa_id") or "")
                vid_id = f"nasa_vid_{nasa_id}"
                if nasa_id and vid_id in seen_ids:
                    continue
                if not _nasa_text_is_clean(item, extra_blacklist=NASA_VIDEO_EXTRA_BLACKLIST):
                    continue
                meta_blob = " ".join([
                    str(data.get("title", "")),
                    str(data.get("description", ""))[:500],
                    " ".join(str(k) for k in (data.get("keywords") or [])),
                ]).lower()
                if re.search(r"\b(?:in\s+)?19[5-9]\d\b", meta_blob) or "anniversary" in meta_blob or "launched" in meta_blob:
                    continue
                if not any(term in meta_blob for term in NASA_VIDEO_REQUIRED_TERMS):
                    continue
                href = item.get("href", "")
                if not href:
                    continue
                ar = requests.get(normalize_nasa_url(href), timeout=15)
                if not ar.ok:
                    continue
                assets = ar.json()
                if not isinstance(assets, list):
                    continue
                mp4_med = [u for u in assets if isinstance(u, str) and u.lower().endswith("~medium.mp4")]
                mp4_small = [u for u in assets if isinstance(u, str) and u.lower().endswith("~small.mp4")]
                chosen = mp4_med or mp4_small
                if not chosen:
                    continue
                vid_url = normalize_nasa_url(chosen[0])
                out_p = WORK_DIR / f"nasa_vid_{index}.mp4"
                if _download_file(vid_url, out_p, timeout=55, max_bytes=40_000_000) and is_dark_space_clip(out_p, min_duration=3.0):
                    if nasa_id:
                        seen_ids.add(vid_id)
                    return out_p
                out_p.unlink(missing_ok=True)
        except Exception as err:
            print(f"NASA video uyarısı ({q}): {err}")
    return None


def download_atmospheric_broll(
    query: str, index: int, vertical: bool, seen_ids: set[str]
) -> Optional[Path]:
    """Tier 3: Strictly tag-filtered space B-roll video (Pixabay / Pexels fallback)."""
    if PIXABAY_API_KEY:
        try:
            resp = requests.get(
                "https://pixabay.com/api/videos/",
                params={"key": PIXABAY_API_KEY, "q": query, "per_page": 12, "safesearch": "true"},
                timeout=25,
            )
            if resp.ok:
                hits = resp.json().get("hits", [])
                random.shuffle(hits)
                for hit in hits:
                    hid = f"pxv_{hit.get('id')}"
                    if hid in seen_ids:
                        continue
                    if not is_safe_atmospheric_tags(str(hit.get("tags", ""))):
                        continue
                    videos = hit.get("videos", {})
                    candidate = videos.get("medium") or videos.get("large") or videos.get("small")
                    if candidate and candidate.get("url"):
                        out_p = WORK_DIR / f"broll_{index}.mp4"
                        if _download_file(candidate["url"], out_p, timeout=55, max_bytes=40_000_000) and is_dark_space_clip(out_p):
                            seen_ids.add(hid)
                            return out_p
                        out_p.unlink(missing_ok=True)
        except Exception as err:
            print(f"Pixabay B-roll uyarısı ({query}): {err}")

    if PEXELS_API_KEY:
        try:
            resp = requests.get(
                "https://api.pexels.com/videos/search",
                headers={"Authorization": PEXELS_API_KEY},
                params={
                    "query": query,
                    "orientation": "portrait" if vertical else "landscape",
                    "per_page": 8,
                },
                timeout=25,
            )
            if resp.ok:
                for vid in resp.json().get("videos", []):
                    hid = f"pxl_{vid.get('id')}"
                    if hid in seen_ids:
                        continue
                    mp4s = [
                        f for f in vid.get("video_files", [])
                        if f.get("file_type") == "video/mp4" and f.get("link")
                    ]
                    if mp4s:
                        out_p = WORK_DIR / f"pexels_{index}.mp4"
                        if _download_file(mp4s[0]["link"], out_p, timeout=55, max_bytes=40_000_000) and is_dark_space_clip(out_p):
                            seen_ids.add(hid)
                            return out_p
                        out_p.unlink(missing_ok=True)
        except Exception as err:
            print(f"Pexels B-roll uyarısı ({query}): {err}")

    return None


def create_fallback_cosmic_image(index: int, width: int, height: int) -> Path:
    """Tier 4: Procedural deep-space indigo/cyan/amber nebula glow with crisp pinpoint stars."""
    rng = random.Random(1000 + index)
    img = Image.new("RGB", (width, height), (3, 5, 14))
    draw = ImageDraw.Draw(img)

    # Twin nebula glows (cool cyan-indigo + subtle warm amber)
    clouds = [
        (int(width * rng.uniform(0.28, 0.52)), int(height * rng.uniform(0.32, 0.58)), (18, 72, 130)),
        (int(width * rng.uniform(0.55, 0.78)), int(height * rng.uniform(0.40, 0.68)), (96, 48, 118)),
        (int(width * rng.uniform(0.35, 0.68)), int(height * rng.uniform(0.38, 0.62)), (140, 78, 28)),
    ]
    max_r = int(min(width, height) * 0.62)
    for cx, cy, (cr, cg, cb) in clouds:
        for s in range(36, 0, -1):
            ratio = s / 36.0
            r = int(max_r * ratio)
            glow = ((1.0 - ratio) ** 2.2) * 0.45
            draw.ellipse(
                [(cx - r, cy - r), (cx + r, cy + r)],
                fill=(min(255, int(4 + cr * glow)), min(255, int(6 + cg * glow)), min(255, int(14 + cb * glow))),
            )

    # Crisp pinpoint starfield
    star_count = int((width * height) / 4800)
    for _ in range(star_count):
        sx = rng.randint(0, width - 1)
        sy = rng.randint(0, height - 1)
        bright = rng.randint(145, 255)
        tint = rng.choice([(bright, bright, bright), (bright - 25, bright - 10, bright), (bright, bright - 15, bright - 35)])
        size = 2 if rng.random() > 0.92 else 1
        draw.ellipse([(sx, sy), (sx + size, sy + size)], fill=tint)

    out_path = WORK_DIR / f"cosmic_fallback_{index}.png"
    img.save(out_path)
    return out_path


def _topic_matched_fallbacks(query: str) -> list[str]:
    """Returns topic-coherent NASA fallback search terms so black-hole videos never show Saturn/Mars."""
    ql = str(query or "").lower()
    if any(k in ql for k in ("black hole", "gravity", "einstein", "quasar", "event horizon", "lrd", "red dot", "singularity")):
        return ["black hole", "quasar", "active galaxy", "gravitational lens", "cygnus x-1", "galaxy core"]
    if any(k in ql for k in ("webb", "jwst", "first star", "pop", "population", "galaxy", "early universe", "big bang", "nebula", "hebe", "lap1")):
        return ["webb deep field", "carina nebula", "tarantula nebula", "pillars creation", "stephan quintet", "hubble ultra deep"]
    if any(k in ql for k in ("star", "supernova", "neutron", "pulsar", "magnetar")):
        return ["supernova", "crab nebula", "cassiopeia a", "pulsar", "star cluster", "eta carinae"]
    if any(k in ql for k in ("voyager", "heliopause", "solar", "sun")):
        return ["solar flare", "heliosphere", "coronal mass", "milky way", "interstellar", "sun"]
    return ["exoplanet", "carina nebula", "europa", "spiral galaxy", "supernova", "deep field"]


def resolve_scene_media(
    nasa_query: str,
    broll_query: str,
    scene_idx: int,
    vertical: bool,
    seen_ids: set[str],
    prefer_motion: bool = False,
    allow_ai: bool = True,
    ai_prompt: str = "",
    preserve_rank: bool = False,
    prefer_bright_frame0: bool = False,
) -> Path:
    """Fetches AI hero art, NASA 4K photography & real space animations with stock B-roll & nebula fallbacks."""
    if allow_ai:
        ai_art = generate_ai_image_tier1(ai_prompt or nasa_query, scene_idx, vertical)
        if ai_art:
            return ai_art

    if prefer_motion:
        svs_vid = download_nasa_svs_cgi_video(nasa_query, scene_idx)
        if svs_vid:
            return svs_vid
        nasa_vid = download_nasa_space_video(nasa_query, scene_idx, seen_ids)
        if nasa_vid:
            return nasa_vid
        broll = download_atmospheric_broll(broll_query, scene_idx, vertical, seen_ids)
        if broll:
            return broll

    if prefer_bright_frame0:
        bright_img = download_nasa_space_image(
            nasa_query, scene_idx, seen_ids,
            validator=is_scroll_stopper_frame0,
            preserve_rank=preserve_rank,
        )
        if bright_img:
            return bright_img

    nasa_img = download_nasa_space_image(
        nasa_query, scene_idx, seen_ids, preserve_rank=preserve_rank
    )
    if nasa_img:
        return nasa_img

    # Topic-clustered NASA fallback keywords (prevents Saturn/Mars appearing in black hole or JWST videos)
    topic_fbs = _topic_matched_fallbacks(nasa_query)
    for fb_i in range(2):
        fb_q = topic_fbs[(scene_idx + fb_i) % len(topic_fbs)]
        fb_img = download_nasa_space_image(fb_q, 2000 + scene_idx * 10 + fb_i, seen_ids)
        if fb_img:
            return fb_img

    if not prefer_motion:
        broll = download_atmospheric_broll(broll_query, scene_idx, vertical, seen_ids)
        if broll:
            return broll

    w, h = (1080, 1920) if vertical else (1920, 1080)
    return create_fallback_cosmic_image(scene_idx, w, h)


def _fit_cover_image(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    src_w, src_h = img.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w, new_h = int(round(src_w * scale)), int(round(src_h * scale))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _prepare_overscan_image(
    media_path: Path, width: int, height: int, scale_factor: float = 1.16
) -> Path:
    over_w = int(round(width * scale_factor))
    over_h = int(round(height * scale_factor))
    if over_w % 2:
        over_w += 1
    if over_h % 2:
        over_h += 1
    tag = "z" if scale_factor > 1.25 else "p"
    out_p = WORK_DIR / f"over_{tag}_{media_path.stem}.jpg"
    with Image.open(media_path) as img:
        fitted = _fit_cover_image(img.convert("RGB"), over_w, over_h)
        fitted.save(out_p, "JPEG", quality=92)
    return out_p


def camera_crop_expression(
    width: int, height: int, duration: float, scene_index: int
) -> tuple[str, str]:
    """Returns smooth linear, wobble-free Ken Burns crop X/Y expressions rotating across 5 glides."""
    d = max(0.5, duration)
    mode = scene_index % 5
    if mode == 0:
        return (f"(iw-{width})*(t/{d:.3f})", f"(ih-{height})/2")
    if mode == 1:
        return (f"(iw-{width})*(1-t/{d:.3f})", f"(ih-{height})/2")
    if mode == 2:
        return (f"(iw-{width})/2", f"(ih-{height})*(t/{d:.3f})")
    if mode == 3:
        return (f"(iw-{width})/2", f"(ih-{height})*(1-t/{d:.3f})")
    return (f"(iw-{width})*(t/{d:.3f})", f"(ih-{height})*(t/{d:.3f})")


def render_scene_segment(
    media_path: Path,
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    contrast: float,
    saturation: float,
    scene_index: int,
    fps: int = 24,
    fade_duration: float = 0.0,
    brightness: float = 0.0,
    preset: str = "veryfast",
    crf: int = 21,
    camera_mode: str = "pan",
) -> None:
    """Renders normalized space scene with smooth linear Ken Burns pans or zoompan cinema moves."""
    is_image = media_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    fade_filters = ""
    if fade_duration > 0.0 and duration > fade_duration * 2.2:
        fade_out_st = max(0.05, duration - fade_duration)
        fade_filters = (
            f",fade=t=in:st=0:d={fade_duration:.2f},"
            f"fade=t=out:st={fade_out_st:.2f}:d={fade_duration:.2f}"
        )

    if is_image:
        if camera_mode in {"hook_zoom_in", "zoom_in", "zoom_out"}:
            overscan_p = _prepare_overscan_image(media_path, width, height, scale_factor=1.40)
            frames = max(15, int(round(duration * fps)))
            if camera_mode == "hook_zoom_in":
                z_expr = f"min(1.26,1+0.26*(1-pow(1-min(1,on/{frames}),2)))"
            elif camera_mode == "zoom_in":
                z_expr = f"min(1.20,1+0.20*(on/{frames}))"
            else:
                z_expr = f"max(1.0,1.20-0.20*(on/{frames}))"
            vf = (
                f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s={width}x{height}:fps={fps},"
                f"eq=contrast={contrast:.2f}:brightness={brightness:.2f}:saturation={saturation:.2f},"
                f"vignette=PI/4.5{fade_filters},format=yuv420p"
            )
            cmd = [
                "ffmpeg", "-y",
                "-i", str(overscan_p),
                "-t", f"{duration:.3f}",
                "-vf", vf,
                "-r", str(fps),
                "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-an",
                str(output_mp4),
            ]
        else:
            overscan_p = _prepare_overscan_image(media_path, width, height, scale_factor=1.16)
            x_expr, y_expr = camera_crop_expression(width, height, duration, scene_index)
            vf = (
                f"crop={width}:{height}:'{x_expr}':'{y_expr}',"
                f"eq=contrast={contrast:.2f}:brightness={brightness:.2f}:saturation={saturation:.2f},"
                f"vignette=PI/4.5{fade_filters},fps={fps},format=yuv420p"
            )
            cmd = [
                "ffmpeg", "-y",
                "-loop", "1",
                "-i", str(overscan_p),
                "-t", f"{duration:.3f}",
                "-vf", vf,
                "-r", str(fps),
                "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-an",
                str(output_mp4),
            ]
    else:
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},"
            f"eq=contrast={contrast:.2f}:brightness={brightness:.2f}:saturation={saturation:.2f},"
            f"vignette=PI/4.5{fade_filters},fps={fps},format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-i", str(media_path),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-r", str(fps),
            "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-an",
            str(output_mp4),
        ]

    run_ffmpeg(cmd, f"render_scene_{output_mp4.name}")


def compose_cosmic_ambient_wav(
    duration: float,
    output_wav: Path,
    chapter_offsets: Optional[list[float]] = None,
    fade_out_duration: float = 2.5,
    hook_impact: bool = False,
    cut_offsets: Optional[list[float]] = None,
    sleep_mode: bool = False,
    sound_events: Optional[list[dict[str, Any]]] = None,
) -> None:
    """Streams memory-safe 60s chunks of original stereo cosmic ambience / brown noise (<50 MB RAM)."""
    try:
        import numpy as np
    except ImportError:
        base_f = random.uniform(52.0, 62.0)
        fade_st = max(0.0, duration - fade_out_duration)
        expr = (
            f"(0.12*sin(2*PI*{base_f:.2f}*t)+0.08*sin(2*PI*{base_f*1.5:.2f}*t))"
            f"*(0.86+0.14*sin(2*PI*0.05*t))"
        )
        run_ffmpeg(
            [
                "ffmpeg", "-y", "-f", "lavfi",
                "-i", f"aevalsrc='{expr}':s=48000:c=stereo:d={duration:.2f}",
                "-af", f"lowpass=f=220,afade=t=in:st=0:d=2.0,afade=t=out:st={fade_st:.2f}:d={fade_out_duration:.2f},volume=0.08",
                "-t", f"{duration:.2f}",
                str(output_wav),
            ],
            "compose_cosmic_fallback",
        )
        return

    sr = 48000
    total_samples = max(sr, int(round(duration * sr)))
    chunk_samples = sr * 60  # 60-second streaming chunks keep RAM under ~50 MB even for 60-min sleep audio
    rng = np.random.default_rng(2026)

    if sleep_mode:
        # 432 Hz-referenced deep cosmic drone harmonics (exact sub-octaves: 108/162/216/81 Hz)
        progressions = [
            [(108.00, 162.00, 216.00), (81.00, 121.50, 162.00), (96.00, 144.00, 216.00), (86.40, 129.60, 172.80)],
            [(108.00, 144.00, 216.00), (81.00, 108.00, 162.00), (96.00, 162.00, 216.00), (108.00, 162.00, 192.00)],
        ]
        chord_len = 24.0
    else:
        # Interstellar expansive minor/sus pad progressions (smooth continuous bed, zero pure-tone spikes)
        progressions = [
            [(146.83, 220.00, 261.63), (116.54, 174.61, 220.00), (130.81, 196.00, 261.63), (110.00, 164.81, 220.00)],
            [(130.81, 196.00, 233.08), (103.83, 155.56, 207.65), (116.54, 174.61, 233.08), (98.00, 146.83, 196.00)],
            [(110.00, 164.81, 196.00), (87.31, 130.81, 174.61), (98.00, 146.83, 220.00), (82.41, 123.47, 164.81)],
        ]
        chord_len = 16.0

    prog = random.choice(progressions)
    fade_in_sec = 0.08 if hook_impact else (3.0 if sleep_mode else 1.5)
    fade_in_n = min(total_samples // 4, int(fade_in_sec * sr))
    fade_out_n = min(total_samples // 3, int(fade_out_duration * sr))

    # Persistent continuous phase accumulators (eliminates chord-boundary clicks/pops)
    ph_l = [0.0, 0.0, 0.0, 0.0]
    ph_r = [0.0, 0.0, 0.0, 0.0]
    # Pre-built Hann lowpass kernel for velvety bounded brown-noise ambience (zero clipping/buzz)
    lp_kernel = np.hanning(64).astype(np.float32)
    lp_kernel /= float(np.sum(lp_kernel))

    _ = chapter_offsets
    # Filter tactile IMAX air-whoosh transition offsets (Shorts only; max 6 spaced >=2.8s)
    selected_whooshes: list[float] = []
    if not sleep_mode and hook_impact and cut_offsets:
        last_w = -99.0
        for off in sorted(float(x) for x in cut_offsets):
            if 1.8 <= off <= (duration - 1.5) and (off - last_w) >= 2.8:
                selected_whooshes.append(off)
                last_w = off
                if len(selected_whooshes) >= 6:
                    break
    whoosh_half_n = int(round(0.11 * sr))
    whoosh_k_narrow = np.hanning(18).astype(np.float32)
    whoosh_k_narrow /= float(np.sum(whoosh_k_narrow))
    whoosh_k_wide = np.hanning(110).astype(np.float32)
    whoosh_k_wide /= float(np.sum(whoosh_k_wide))
    whoosh_env = np.hanning(whoosh_half_n * 2).astype(np.float32)

    with wave.open(str(output_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)

        for start in range(0, total_samples, chunk_samples):
            end = min(total_samples, start + chunk_samples)
            n = end - start
            t = (np.arange(start, end, dtype=np.float64) / float(sr)).astype(np.float32)

            # Smooth frequency interpolation across chord transitions (continuous phase, zero clicks)
            pos_f = t / chord_len
            c_idx = np.floor(pos_f).astype(np.int32) % len(prog)
            n_idx = (c_idx + 1) % len(prog)
            frac = np.clip((np.mod(t, chord_len) - (chord_len - 2.5)) / 2.5, 0.0, 1.0)
            p_arr = np.array(prog, dtype=np.float64)
            f1 = p_arr[c_idx, 0] * (1.0 - frac) + p_arr[n_idx, 0] * frac
            f2 = p_arr[c_idx, 1] * (1.0 - frac) + p_arr[n_idx, 1] * frac
            f3 = p_arr[c_idx, 2] * (1.0 - frac) + p_arr[n_idx, 2] * frac

            dt_scale = (2.0 * np.pi) / float(sr)
            freqs_l = [f1 * 0.5, f1, f2 * 1.0012, f3 * 0.9988]
            freqs_r = [f1 * 0.5005, f1 * 0.9995, f2 * 0.9988, f3 * 1.0012]
            weights = [0.42, 0.26, 0.18, 0.14]

            pad_l = np.zeros(n, dtype=np.float32)
            pad_r = np.zeros(n, dtype=np.float32)
            for k in range(4):
                inc_l = freqs_l[k] * dt_scale
                ang_l = ph_l[k] + np.cumsum(inc_l)
                ph_l[k] = float(ang_l[-1] % (2.0 * np.pi))
                pad_l += (weights[k] * np.sin(ang_l)).astype(np.float32)

                inc_r = freqs_r[k] * dt_scale
                ang_r = ph_r[k] + np.cumsum(inc_r)
                ph_r[k] = float(ang_r[-1] % (2.0 * np.pi))
                pad_r += (weights[k] * np.sin(ang_r)).astype(np.float32)

            lfo = (0.88 + 0.12 * np.sin(2.0 * np.pi * (0.04 if sleep_mode else 0.08) * t)).astype(np.float32)
            gain = 0.16 if sleep_mode else 0.20
            if not sleep_mode and hook_impact and duration > 8.0:
                # Subtle mid-Short tension swell lifting the twist beat
                swell = 0.05 * np.exp(-0.5 * ((t - 0.52 * duration) / 2.5) ** 2)
                left = pad_l * lfo * (gain + swell)
                right = pad_r * lfo * (gain + swell)
            else:
                left = pad_l * lfo * gain
                right = pad_r * lfo * gain

            if not sleep_mode and hook_impact:
                # Frame-0 Sub-Bass Impact: smooth 68Hz -> 28Hz cosine-enveloped drop (0.00..0.55s)
                if start == 0:
                    imp_n = min(n, int(round(0.55 * sr)))
                    t_imp = np.arange(imp_n, dtype=np.float64) / float(sr)
                    f_imp = 68.0 - 40.0 * (t_imp / 0.55)
                    ph_imp = 2.0 * np.pi * np.cumsum(f_imp) / float(sr)
                    env_imp = 0.5 * (1.0 + np.cos(np.pi * np.clip(t_imp / 0.55, 0.0, 1.0)))
                    sub_drop = (0.25 * env_imp * np.sin(ph_imp)).astype(np.float32)
                    left[:imp_n] += sub_drop
                    right[:imp_n] += sub_drop

                # Filtered Cosmic Air-Whooshes on major scene cuts
                for w_off in selected_whooshes:
                    w_center = int(round(w_off * sr))
                    w_s = w_center - whoosh_half_n
                    w_e = w_center + whoosh_half_n
                    ov_s = max(start, w_s)
                    ov_e = min(end, w_e)
                    if ov_e <= ov_s:
                        continue
                    raw_noise = rng.normal(0.0, 1.0, whoosh_half_n * 2).astype(np.float32)
                    hp_lo = np.convolve(raw_noise, whoosh_k_narrow, mode="same") - np.convolve(raw_noise, whoosh_k_wide, mode="same")
                    peak_w = float(np.max(np.abs(hp_lo)) + 1e-6)
                    whoosh = (hp_lo / peak_w) * whoosh_env * 0.075
                    left[ov_s - start : ov_e - start] += whoosh[ov_s - w_s : ov_e - w_s]
                    right[ov_s - start : ov_e - start] += whoosh[ov_s - w_s : ov_e - w_s]

            if sleep_mode:
                # Silky bounded double-Hann lowpass rumble (zero DC drift, zero clipping, zero buzz)
                wl = rng.normal(0.0, 1.0, n).astype(np.float32)
                wr = rng.normal(0.0, 1.0, n).astype(np.float32)
                bl = np.convolve(np.convolve(wl, lp_kernel, mode="same"), lp_kernel, mode="same")
                br = np.convolve(np.convolve(wr, lp_kernel, mode="same"), lp_kernel, mode="same")
                rms_l = float(np.sqrt(np.mean(bl * bl)) + 1e-6)
                rms_r = float(np.sqrt(np.mean(br * br)) + 1e-6)
                left += np.clip(bl * (0.045 / rms_l), -0.14, 0.14)
                right += np.clip(br * (0.045 / rms_r), -0.14, 0.14)

            # Frame-accurate V10 procedural simulation SFX (impacts, chronometer ticks, booms, swells)
            if not sleep_mode and sound_events:
                for ev in sound_events:
                    ev_t = float(ev.get("time", -1.0))
                    ev_type = str(ev.get("type", "impact")).lower()
                    ev_int = max(0.15, min(1.0, float(ev.get("intensity", 0.7))))
                    ev_s = int(round(ev_t * sr))
                    if ev_type == "tick":
                        ev_len = int(round(0.032 * sr))
                    elif ev_type == "swell":
                        ev_len = int(round(0.45 * sr))
                    elif ev_type == "whoosh":
                        ev_len = whoosh_half_n * 2
                    else:
                        ev_len = int(round(0.36 * sr))
                    ev_e = ev_s + ev_len
                    ov_s = max(start, ev_s)
                    ov_e = min(end, ev_e)
                    if ov_e <= ov_s:
                        continue
                    loc = np.arange(ov_s - ev_s, ov_e - ev_s, dtype=np.float64) / float(sr)
                    if ev_type == "tick":
                        sig = (
                            0.14 * ev_int * np.exp(-loc / 0.007)
                            * (np.sin(2.0 * np.pi * 1380.0 * loc) + 0.45 * np.sin(2.0 * np.pi * 2760.0 * loc))
                        ).astype(np.float32)
                    elif ev_type == "swell":
                        env_sw = np.sin(np.pi * np.clip(loc / 0.45, 0.0, 1.0)) ** 1.5
                        f_sw = 95.0 + 140.0 * (loc / 0.45)
                        sig = (0.14 * ev_int * env_sw * np.sin(2.0 * np.pi * f_sw * loc)).astype(np.float32)
                    elif ev_type == "whoosh":
                        raw_n = rng.normal(0.0, 1.0, ev_len).astype(np.float32)
                        hp = np.convolve(raw_n, whoosh_k_narrow, mode="same") - np.convolve(raw_n, whoosh_k_wide, mode="same")
                        pk = float(np.max(np.abs(hp)) + 1e-6)
                        full_w = (hp / pk) * whoosh_env * (0.08 * ev_int)
                        sig = full_w[ov_s - ev_s : ov_e - ev_s]
                    else:
                        # Crisp physics impact / sub-bass boom
                        f0 = 92.0 if ev_type == "boom" else 135.0
                        f1 = 26.0 if ev_type == "boom" else 42.0
                        f_inst = f0 - (f0 - f1) * np.clip(loc / 0.36, 0.0, 1.0)
                        env_im = np.exp(-loc / (0.13 if ev_type == "boom" else 0.085)) * np.clip(loc / 0.004, 0.0, 1.0)
                        amp = (0.28 if ev_type == "boom" else 0.20) * ev_int
                        sig = (amp * env_im * np.sin(2.0 * np.pi * f_inst * loc)).astype(np.float32)
                    left[ov_s - start : ov_e - start] += sig
                    right[ov_s - start : ov_e - start] += sig

            # Global fade-in
            if start < fade_in_n and fade_in_n > 0:
                fi_end = min(end, fade_in_n)
                fi = np.linspace(start / float(fade_in_n), fi_end / float(fade_in_n), fi_end - start, dtype=np.float32)
                left[: fi_end - start] *= fi
                right[: fi_end - start] *= fi

            # Global fade-out
            fo_start_idx = total_samples - fade_out_n
            if end > fo_start_idx and fade_out_n > 0:
                fo_s = max(start, fo_start_idx)
                fo = np.linspace(
                    (total_samples - fo_s) / float(fade_out_n),
                    (total_samples - end) / float(fade_out_n),
                    end - fo_s,
                    dtype=np.float32,
                )
                left[fo_s - start :] *= fo
                right[fo_s - start :] *= fo

            stereo = np.stack([np.clip(left, -0.92, 0.92), np.clip(right, -0.92, 0.92)], axis=1)
            pcm16 = (stereo * 32767.0).astype(np.int16)
            wf.writeframes(pcm16.tobytes())


def mix_master_audio_48k_wav(
    voice_wav: Path,
    score_wav: Path,
    output_wav: Path,
    music_gain: float = 0.14,
) -> dict[str, Any]:
    """Pure-Python 60s-chunk streaming 48kHz stereo PCM_16 mixer (zero FFmpeg filter_complex/AAC bugs)."""
    import numpy as np
    import soundfile as sf

    voice_48k = output_wav.with_name(f"{output_wav.stem}_v48k.wav")
    run_ffmpeg(
        [
            "ffmpeg", "-y", "-i", str(voice_wav),
            "-af", "highpass=f=75",
            "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le",
            str(voice_48k),
        ],
        f"voice_to_48k_{output_wav.stem}",
    )

    chunk_frames = 48000 * 60
    max_zero_run = 0
    cur_zero_run = 0
    sum_sq = 0.0
    total_samples = 0
    peak_abs = 0.0
    sr = 48000

    try:
        with (
            sf.SoundFile(str(voice_48k), mode="r") as vf,
            sf.SoundFile(str(score_wav), mode="r") as sf_bg,
            sf.SoundFile(str(output_wav), mode="w", samplerate=sr, channels=2, subtype="PCM_16") as out_f,
        ):
            while True:
                v_chunk = vf.read(chunk_frames, dtype="float32", always_2d=True)
                if len(v_chunk) == 0:
                    break
                n = len(v_chunk)
                v_mono = np.mean(v_chunk, axis=1)
                bg_chunk = sf_bg.read(n, dtype="float32", always_2d=True)
                if len(bg_chunk) < n:
                    pad_bg = np.zeros((n, 2), dtype="float32")
                    if len(bg_chunk) > 0:
                        if bg_chunk.shape[1] == 1:
                            pad_bg[: len(bg_chunk), :] = bg_chunk
                        else:
                            pad_bg[: len(bg_chunk), :] = bg_chunk[:, :2]
                    bg_stereo = pad_bg
                else:
                    bg_stereo = bg_chunk[:, :2] if bg_chunk.shape[1] >= 2 else np.repeat(bg_chunk[:, :1], 2, axis=1)

                mix = np.stack([v_mono, v_mono], axis=1) + bg_stereo * float(music_gain)
                if not np.all(np.isfinite(mix)):
                    mix = np.nan_to_num(mix, nan=0.0, posinf=0.92, neginf=-0.92)
                assert np.all(np.isfinite(mix)), "Non-finite samples detected in master mix!"

                # Transparent soft-knee tanh ceiling above 0.82 -> strictly <= 0.92
                abs_m = np.abs(mix)
                over = abs_m > 0.82
                if np.any(over):
                    mix[over] = np.sign(mix[over]) * (0.82 + 0.08 * np.tanh((abs_m[over] - 0.82) / 0.08))
                mix = np.clip(mix, -0.92, 0.92).astype(np.float32)

                out_f.write(mix)

                # Audit exact written PCM_16 sample values for digital-zero dropouts
                pcm_check = np.abs(np.round(mix.mean(axis=1) * 32767.0)) <= 2.0
                if np.any(pcm_check):
                    padded_z = np.concatenate(([False], pcm_check, [False]))
                    diff_z = np.diff(padded_z.astype(np.int8))
                    starts = np.where(diff_z == 1)[0]
                    ends = np.where(diff_z == -1)[0]
                    if starts[0] == 0:
                        run0 = cur_zero_run + int(ends[0] - starts[0])
                        if run0 > max_zero_run:
                            max_zero_run = run0
                        starts_mid = starts[1:]
                        ends_mid = ends[1:]
                    else:
                        starts_mid = starts
                        ends_mid = ends
                    if len(starts_mid) > 0:
                        mid_max = int(np.max(ends_mid - starts_mid))
                        if mid_max > max_zero_run:
                            max_zero_run = mid_max
                    if ends[-1] == n:
                        cur_zero_run = (cur_zero_run + int(ends[-1] - starts[-1])) if (len(starts) == 1 and starts[0] == 0) else int(ends[-1] - starts[-1])
                    else:
                        cur_zero_run = 0
                else:
                    cur_zero_run = 0

                flat = mix.reshape(-1)
                sum_sq += float(np.sum(flat.astype(np.float64) ** 2))
                total_samples += flat.size
                c_peak = float(np.max(abs_m))
                if c_peak > peak_abs:
                    peak_abs = c_peak
    finally:
        voice_48k.unlink(missing_ok=True)

    dur = (total_samples / 2.0) / float(sr) if total_samples > 0 else 0.0
    max_zero_run_sec = max_zero_run / float(sr)
    mean_rms = math.sqrt(sum_sq / max(1, total_samples))
    mean_rms_db = 20.0 * math.log10(max(1e-6, mean_rms))
    peak_db = 20.0 * math.log10(max(1e-6, peak_abs))
    print(
        f"[AUDIO QC - MASTER WAV] dur={dur:.2f}s | max_zero_run={max_zero_run_sec:.3f}s | "
        f"rms={mean_rms_db:.1f}dB | peak={peak_db:.1f}dB"
    )
    if max_zero_run_sec >= 0.05:
        raise RuntimeError(
            f"Master WAV QC FAILED: digital zero run {max_zero_run_sec:.3f}s >= 0.05s"
        )
    return {
        "duration": dur,
        "max_zero_run_sec": max_zero_run_sec,
        "mean_rms_db": mean_rms_db,
        "peak_db": peak_db,
    }


def create_high_ctr_thumbnail(
    query: str,
    hook_text: str,
    output_jpg: Path,
    is_sleep: bool = False,
    bg_override: Optional[Path] = None,
    badge_override: Optional[str] = None,
) -> Path:
    """Vivid NASA 4K or bespoke 16:9 split-composition 1280x720 thumbnail with optional Sleep badge."""
    seen_thumb: set[str] = set()
    if bg_override and bg_override.exists() and is_valid_image(bg_override):
        bg_path: Optional[Path] = bg_override
    else:
        thumb_validator = is_calm_sleep_thumbnail_image if is_sleep else is_cosmic_thumbnail_image
        ai_bg = None if is_sleep else generate_ai_image_tier1(query, 999, vertical=False)
        bg_path = (
            ai_bg
            or download_nasa_space_image(query, 999, seen_thumb, validator=thumb_validator)
            or download_nasa_space_image("carina nebula", 998, seen_thumb, validator=thumb_validator)
            or download_nasa_space_image("webb nebula", 997, seen_thumb, validator=thumb_validator)
            or download_nasa_space_image("saturn", 996, seen_thumb, validator=thumb_validator)
            or download_nasa_space_image("hubble galaxy", 995, seen_thumb, validator=thumb_validator)
        )
    if bg_path and is_valid_image(bg_path):
        with Image.open(bg_path) as raw_img:
            img = _fit_cover_image(raw_img.convert("RGB"), 1280, 720)
    else:
        # Procedural high-contrast 3D-shaded cosmic hero thumbnail (guaranteed vivid CTR!)
        canvas = sim_engine._build_cosmic_backdrop(1280, 720, accent_a=(18, 56, 134), accent_b=(112, 34, 62), seed=777, show_grid=False)
        hero_style = "black_hole" if ("hole" in query.lower() or "void" in query.lower()) else ("saturn" if "saturn" in query.lower() else "hypergiant")
        hero_sp = sim_engine._make_planet_sprite(hero_style, 410)
        sim_engine._paste_sprite(canvas, hero_sp, 920.0, 360.0)
        img = canvas.convert("RGB")

    # Calmer deep cosmic palette for Sleep thumbnails vs vivid solar-gold high-CTR for Long docs
    if is_sleep:
        img = ImageEnhance.Brightness(img).enhance(1.02)
        img = ImageEnhance.Contrast(img).enhance(1.16)
        img = ImageEnhance.Color(img).enhance(1.08)
        img = ImageEnhance.Sharpness(img).enhance(1.15)
        accent = (125, 211, 252)  # soft ice-cyan
        word1_color = (228, 238, 250)  # calm silver-white
        stroke_px = 4
    else:
        img = ImageEnhance.Brightness(img).enhance(1.14)
        img = ImageEnhance.Contrast(img).enhance(1.28)
        img = ImageEnhance.Color(img).enhance(1.22)
        img = ImageEnhance.Sharpness(img).enhance(1.22)
        accent = (250, 204, 21)  # solar gold
        word1_color = (255, 255, 255)
        stroke_px = 6

    overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    scrim_end = int(1280 * (0.60 if is_sleep else 0.56))
    for x in range(scrim_end):
        ratio = x / float(scrim_end)
        alpha = int((228 if is_sleep else 218) * ((1.0 - ratio) ** 1.35))
        ov_draw.line([(x, 0), (x, 720)], fill=(3, 6, 18, alpha))

    ov_draw.rectangle([(4, 4), (1275, 715)], outline=(accent[0], accent[1], accent[2], 145 if is_sleep else 165), width=3 if is_sleep else 4)
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    allowed_punct = set(".,%?!-+:'/")
    raw_words = [
        "".join(ch for ch in w.upper() if ch.isalnum() or ch in allowed_punct)
        for w in hook_text.split()
    ]
    tokens = [w for w in raw_words if w][:4]
    if not tokens:
        words = ["DEEP", "SLEEP"] if is_sleep else ["COSMIC", "ABYSS"]
    elif len(tokens) <= 2:
        words = tokens
    elif len(tokens) == 3:
        pair_a = f"{tokens[0]} {tokens[1]}"
        pair_b = f"{tokens[1]} {tokens[2]}"
        if len(pair_a) <= len(pair_b):
            words = [pair_a, tokens[2]]
        else:
            words = [tokens[0], pair_b]
    else:
        words = [f"{tokens[0]} {tokens[1]}", f"{tokens[2]} {tokens[3]}"]

    font_path = None
    for candidate in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]:
        if os.path.exists(candidate):
            font_path = candidate
            break

    max_line_w = 640
    line_fonts: list[Any] = []
    line_sizes: list[tuple[int, int]] = []
    for word in words:
        chosen_font: Any = ImageFont.load_default()
        if font_path:
            for fs in range(160, 68, -8):
                tf = ImageFont.truetype(font_path, fs)
                bb = draw.textbbox((0, 0), word, font=tf)
                if (bb[2] - bb[0]) <= max_line_w:
                    chosen_font = tf
                    break
        bb = draw.textbbox((0, 0), word, font=chosen_font)
        line_fonts.append(chosen_font)
        line_sizes.append((bb[2] - bb[0], bb[3] - bb[1]))

    show_badge = is_sleep or bool(badge_override)
    if show_badge:
        badge_font: Any = ImageFont.truetype(font_path, 26) if font_path else ImageFont.load_default()
        badge_txt = badge_override or "3 HOURS  •  BLACK SCREEN"
        bb = draw.textbbox((0, 0), badge_txt, font=badge_font)
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        bx0, by0 = 56, (54 if is_sleep else 48)
        badge_fill = (8, 18, 36) if is_sleep else (24, 10, 18)
        draw.rounded_rectangle(
            [(bx0, by0), (bx0 + bw + 44, by0 + bh + 22)],
            radius=24,
            fill=badge_fill,
            outline=accent,
            width=2,
        )
        draw.text((bx0 + 22, by0 + 9), badge_txt, font=badge_font, fill=accent)

    line_gap = 26
    total_h = sum(h for _, h in line_sizes) + line_gap * (len(words) - 1)
    y_center_shift = 20 if is_sleep else (28 if badge_override else 0)
    min_y = 145 if show_badge else 135
    y_cur = max(min_y, min(555 - total_h, (720 - total_h) // 2 + y_center_shift))
    text_x = 84

    bar_top = max(125 if show_badge else 84, y_cur - 12)
    bar_bottom = min(615, y_cur + total_h + 16)
    draw.rounded_rectangle([(56, bar_top), (64, bar_bottom)], radius=4, fill=accent)

    for idx, word in enumerate(words):
        font = line_fonts[idx]
        _, lh = line_sizes[idx]
        fill_color = word1_color if (len(words) == 2 and idx == 0) else accent
        draw.text((text_x + 5, y_cur + 6), word, font=font, fill=(0, 0, 0))
        for ox in range(-stroke_px, stroke_px + 1, 2):
            for oy in range(-stroke_px, stroke_px + 1, 2):
                draw.text((text_x + ox, y_cur + oy), word, font=font, fill=(0, 0, 0))
        draw.text((text_x, y_cur), word, font=font, fill=fill_color)
        y_cur += lh + line_gap

    if is_sleep:
        sub_font: Any = ImageFont.truetype(font_path, 22) if font_path else ImageFont.load_default()
        draw.text((58, 648), "432 HZ  •  CALM SPACE NARRATION", font=sub_font, fill=(176, 198, 224))

    img.save(output_jpg, "JPEG", quality=94)
    return output_jpg


def get_youtube_service():
    if not (YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET and YOUTUBE_REFRESH_TOKEN):
        raise RuntimeError("YouTube OAuth secrets are missing.")
    # scopes=None works cleanly for both upload-only and upgraded Seviye 3 tokens
    creds = Credentials(
        token=None,
        refresh_token=YOUTUBE_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=YOUTUBE_CLIENT_ID,
        client_secret=YOUTUBE_CLIENT_SECRET,
        scopes=None,
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def post_creator_engagement_comment(
    youtube: Any, video_id: str, comment_text: str
) -> bool:
    """Posts an engagement / companion-link comment automatically via youtube.force-ssl (non-fatal)."""
    clean_text = (comment_text or "").strip()
    if not clean_text or not video_id:
        return False
    try:
        youtube.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {
                        "snippet": {"textOriginal": clean_text[:9500]}
                    },
                }
            },
        ).execute()
        print("Otomatik etkileşim yorumu başarıyla eklendi.")
        return True
    except Exception as err:
        print(f"Etkileşim yorumu uyarısı (yükleme başarılı, yorum atlandı): {err}")
        return False


def upload_youtube_captions(
    youtube: Any,
    video_id: str,
    srt_path: Path,
    language: str = "en",
    name: str = "English",
) -> bool:
    """Uploads clean English SRT transcript via captions.insert for instant Search SEO indexing (non-fatal)."""
    if not video_id or not srt_path or not srt_path.exists() or srt_path.stat().st_size < 10:
        return False
    try:
        body = {
            "snippet": {
                "videoId": video_id,
                "language": language,
                "name": name,
            }
        }
        media = MediaFileUpload(str(srt_path), mimetype="application/octet-stream", resumable=True)
        youtube.captions().insert(part="snippet", body=body, media_body=media).execute()
        print(f"[CAPTIONS] İngilizce SRT altyazı yüklendi: {video_id}")
        return True
    except Exception as err:
        print(f"[CAPTIONS] Altyazı yükleme uyarısı (yükleme başarılı, atlandı): {err}")
        return False


def upload_to_youtube(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    thumbnail_path: Optional[Path] = None,
    comment_text: str = "",
    mode: str = "short",
    srt_path: Optional[Path] = None,
    contains_synthetic_media: bool = False,
) -> tuple[str, bool, bool]:
    youtube = get_youtube_service()
    status_obj: dict[str, Any] = {
        "privacyStatus": "public",
        "selfDeclaredMadeForKids": False,
    }
    if contains_synthetic_media:
        status_obj["containsSyntheticMedia"] = True
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:4900],
            "tags": tags[:15],
            "categoryId": "28",  # Science & Technology
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": status_obj,
    }
    upload_mime = "video/quicktime" if video_path.suffix.lower() == ".mov" else "video/mp4"
    media = MediaFileUpload(
        str(video_path),
        chunksize=10 * 1024 * 1024,
        resumable=True,
        mimetype=upload_mime,
    )
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    retries = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"Yükleme ilerlemesi: %{int(status.progress() * 100)}")
        except Exception as err:
            retries += 1
            if retries > 3:
                raise
            print(f"Yükleme chunk uyarısı (Deneme {retries}/3): {err}")
            time.sleep(retries * 5)

    video_id = response["id"]
    print(f"YouTube yüklemesi tamamlandı! Video ID: {video_id}")

    if thumbnail_path and thumbnail_path.exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg"),
            ).execute()
            print("Özel uzay kapağı (thumbnail) başarıyla yüklendi.")
        except Exception as err:
            print(f"Thumbnail yükleme uyarısı: {err}")

    if srt_path and srt_path.exists():
        upload_youtube_captions(youtube, video_id, srt_path, language="en", name="English")

    if comment_text:
        post_creator_engagement_comment(youtube, video_id, comment_text)

    # Non-fatal V6 SEO Autoplay Playlist + 4-Language Tier-1 Localization
    playlist_added = False
    try:
        pl_key = "sleep" if mode in {"sleep", "deep"} else ("long" if mode in {"long", "anthology"} else "short")
        playlists = analytics_brain.ensure_seo_playlists(youtube)
        if playlists.get(pl_key):
            playlist_added = analytics_brain.add_video_to_playlist(youtube, playlists[pl_key], video_id)
    except Exception as err:
        print(f"[PLAYLIST] Yükleme sonrası uyarı: {err}")

    localized = False
    try:
        localized = analytics_brain.localize_video_metadata(youtube, video_id, title, description)
    except Exception as err:
        print(f"[LOCALIZE] Yükleme sonrası uyarı: {err}")

    return video_id, playlist_added, localized


def create_sleep_black_screen_image(width: int = 1920, height: int = 1080) -> Path:
    """OLED-friendly dark obsidian canvas with ~65 faint peaceful stars for overnight sleep."""
    img = Image.new("RGB", (width, height), (2, 3, 8))
    draw = ImageDraw.Draw(img)
    rng = random.Random(432)
    for _ in range(65):
        sx = rng.randint(40, width - 40)
        sy = rng.randint(40, height - 40)
        b = rng.randint(36, 92)
        draw.ellipse([(sx, sy), (sx + 1, sy + 1)], fill=(b, b + 4, min(255, b + 16)))
    out_p = WORK_DIR / "sleep_black_screen.png"
    img.save(out_p, "PNG")
    return out_p


def append_sleep_black_screen_tail(
    narrated_mp4: Path, output_mp4: Path, tail_seconds: float = 6000.0
) -> None:
    """Appends 100 minutes of ultra-dark 432 Hz cosmic drone + brown noise using matching codec params."""
    tail_wav = WORK_DIR / "sleep_tail_432hz.wav"
    tail_mp4 = WORK_DIR / "sleep_tail_black.mp4"
    black_img = create_sleep_black_screen_image(1920, 1080)

    compose_cosmic_ambient_wav(
        tail_seconds, tail_wav, fade_out_duration=10.0, sleep_mode=True
    )
    fade_out_st = max(1.0, tail_seconds - 10.0)
    run_ffmpeg(
        [
            "ffmpeg", "-y",
            "-loop", "1", "-framerate", "24", "-i", str(black_img),
            "-i", str(tail_wav),
            "-t", f"{tail_seconds:.1f}",
            "-vf", "format=yuv420p",
            "-af", f"volume=0.85,afade=t=in:st=0:d=3.0,afade=t=out:st={fade_out_st:.1f}:d=10.0",
            "-c:v", "libx264", "-profile:v", "main", "-level", "4.1",
            "-video_track_timescale", "24000", "-preset", "ultrafast", "-crf", "28", "-g", "240",
            "-c:a", "libmp3lame", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-shortest",
            str(tail_mp4),
        ],
        "encode_sleep_black_tail",
    )
    tail_wav.unlink(missing_ok=True)

    list_file = WORK_DIR / "concat_sleep_final.txt"
    list_file.write_text(
        f"file '{narrated_mp4.resolve()}'\nfile '{tail_mp4.resolve()}'\n",
        encoding="utf-8",
    )
    run_ffmpeg(
        [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(list_file),
            "-c", "copy",
            "-movflags", "+faststart",
            str(output_mp4),
        ],
        "concat_sleep_with_black_screen",
    )
    tail_mp4.unlink(missing_ok=True)


def concat_video_segments(segments: list[Path], output_mp4: Path) -> None:
    list_file = WORK_DIR / f"concat_list_{output_mp4.stem}.txt"
    list_file.write_text(
        "".join(f"file '{seg.resolve()}'\n" for seg in segments),
        encoding="utf-8",
    )
    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(list_file),
        "-c", "copy",
        str(output_mp4),
    ]
    run_ffmpeg(cmd, f"concat_{output_mp4.name}")


def build_short_description(
    content: dict[str, Any], companion_long: Optional[dict[str, Any]]
) -> str:
    base_desc = content.get("description", "").strip()
    question = content.get(
        "engagement_question",
        "Which corner of the universe fascinates you most? Share below.",
    ).strip()
    parts = [base_desc]
    if companion_long and companion_long.get("video_id"):
        parts.append(
            f"Watch the Full Space Documentary ({companion_long.get('title', 'Deep Space')}): "
            f"https://youtu.be/{companion_long['video_id']}"
        )
    parts.append(question)
    parts.append(
        "Custom procedural astrophysics simulation & NASA / ESA / STScI public-domain data.\n"
        "Subscribe to COSMIC PARADOX for live space simulations & deep-space documentaries.\n"
        "#shorts #space #astronomy #physics #simulation #universe #cosmos"
    )
    return "\n\n".join(p for p in parts if p)


def build_long_description(
    content: dict[str, Any],
    timestamps: list[str],
    history: list[dict[str, Any]],
    is_sleep: bool = False,
) -> str:
    intro = (content.get("description_intro") or content.get("description", "")).strip()
    question = content.get(
        "engagement_question",
        "Which cosmic discovery should we investigate next? Share below.",
    ).strip()
    chapters_block = "\n".join(timestamps)
    book_line = build_book_reference_line(str(content.get("book_reference", "")))

    recent_space_longs = [
        item for item in reversed(get_space_long_videos(history))
        if item.get("privacyStatus", "public") != "unlisted"
        and (is_sleep or item.get("mode") == "long")
    ][:3]
    playlists = (load_channel_strategy().get("playlists") or {})
    long_pl = playlists.get("long")
    sleep_pl = playlists.get("sleep")

    parts = [intro, question, f"Chapters:\n{chapters_block}", book_line]
    if is_sleep and sleep_pl:
        parts.append(f"Full Deep Space Sleep Playlist: https://www.youtube.com/playlist?list={sleep_pl}")
    elif long_pl:
        parts.append(f"Full Deep Space Documentaries Playlist (Binge Watch): https://www.youtube.com/playlist?list={long_pl}")
    elif sleep_pl:
        parts.append(f"Full Deep Space Playlist: https://www.youtube.com/playlist?list={sleep_pl}")
    if recent_space_longs:
        links = "\n".join(
            f"- {item.get('title', 'Space Documentary')}: https://youtu.be/{item['video_id']}"
            for item in recent_space_longs
        )
        heading = "Continue Drifting Through Space:" if is_sleep else "Watch More Breaking Space Documentaries:"
        parts.append(f"{heading}\n{links}")

    if is_sleep:
        parts.append(
            "All imagery sourced from public-domain space agency archives (NASA / ESA / STScI).\n"
            "Subscribe to COSMIC PARADOX for deep-space documentaries and sleep journeys.\n"
            "#space #spacedocumentary #spaceforsleep #astronomy #universe #nasa #cosmos"
        )
    else:
        parts.append(
            "All imagery sourced from public-domain space agency archives (NASA / ESA / STScI).\n"
            "Subscribe to COSMIC PARADOX for breaking NASA & James Webb space documentaries and live physics simulations.\n"
            "#space #spacedocumentary #jameswebb #nasa #astronomy #astrophysics #cosmos"
        )
    return "\n\n".join(p for p in parts if p)


def _find_phrase_start_time(
    boundaries: list[dict[str, Any]], phrase: str, fallback: float
) -> float:
    """Finds exact start timestamp (in seconds) of a spoken phrase inside WordBoundary timings."""
    target_toks = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in phrase.split()]
    target_toks = [t for t in target_toks if t]
    if not target_toks or not boundaries:
        return fallback
    b_toks = [re.sub(r"[^a-z0-9]", "", str(item.get("text", "")).lower()) for item in boundaries]
    t_len = len(target_toks)
    for i in range(len(b_toks) - t_len + 1):
        if b_toks[i : i + t_len] == target_toks:
            return max(0.0, float(boundaries[i]["start"]))
    # Fallback: match first 2 tokens if punctuation/spelling varied slightly
    if t_len >= 2:
        for i in range(len(b_toks) - 1):
            if b_toks[i : i + 2] == target_toks[:2]:
                return max(0.0, float(boundaries[i]["start"]))
    return fallback


def run_short_pipeline(
    used_topics: list[str],
    history: list[dict[str, Any]],
    custom_spec: Optional[dict[str, Any]] = None,
) -> str:
    companion_long = get_featured_watch_hour_video(history)
    content = dict(custom_spec) if custom_spec else generate_short_content(used_topics, companion_long=companion_long)
    k_voice = random.choice(KOKORO_VOICES)
    e_voice = random.choice(EDGE_VOICE_POOL)
    g_voice = str(content.get("voice_gemini") or "").strip() or random.choice(GEMINI_TTS_VOICES)
    print(f"[SHORT] Konu: {content.get('topic')} | Başlık: {content.get('title')} | Ses: gemini:{g_voice} (yedek: {e_voice})")

    voice_wav = WORK_DIR / "voice_short.wav"
    boundaries, total_duration = synthesize_narration(
        content["script"], k_voice, e_voice, mode="short", output_wav=voice_wav,
        gemini_voice=g_voice, allow_gemini=True,
    )
    used_voice = _LAST_TTS_VOICE or e_voice

    local_scenes = list(content.get("local_scenes") or [])
    ordered_scenes = list(content.get("scenes") or [])
    stage_badges: list[dict[str, Any]] = []
    segments: list[Path] = []
    cut_offsets: list[float] = []
    short_sound_events: list[dict[str, Any]] = []
    use_lower_captions = False

    if local_scenes:
        # Bespoke flagship mode: lock every cinema frame & HUD stage badge to exact spoken phrase
        starts: list[float] = []
        for idx, sc in enumerate(local_scenes):
            if idx == 0:
                starts.append(0.0)
            else:
                fb = (total_duration * idx) / float(len(local_scenes))
                t_st = _find_phrase_start_time(boundaries, str(sc.get("trigger_phrase", "")), fb)
                if t_st <= starts[-1] + 0.6:
                    t_st = min(total_duration - 0.5, starts[-1] + max(1.0, (total_duration - starts[-1]) / float(len(local_scenes) - idx + 1)))
                starts.append(t_st)

        print(f"[FLAGSHIP] Sahne zamanlamaları ({len(local_scenes)} sahne, {total_duration:.2f}s): " + ", ".join(f"S{i}@{s:.2f}s" for i, s in enumerate(starts)))

        for idx, sc in enumerate(local_scenes):
            s_start = starts[idx]
            s_end = starts[idx + 1] if idx + 1 < len(local_scenes) else total_duration + 0.14
            seg_dur = max(0.8, s_end - s_start)
            if idx > 0:
                cut_offsets.append(s_start)

            badge_txt = str(sc.get("badge", "")).strip()
            if badge_txt and idx > 0:
                b_end = min(s_end - 0.15, s_start + 2.2)
                if b_end > s_start + 0.45:
                    stage_badges.append({"text": badge_txt, "start": s_start, "end": b_end})
            elif badge_txt and idx == 0:
                b_end = min(s_end - 0.15, 2.5)
                if b_end > 0.5:
                    stage_badges.append({"text": badge_txt, "start": 0.15, "end": b_end})

            img_p = Path(str(sc["file"]))
            if not img_p.exists():
                raise FileNotFoundError(f"Flagship scene asset missing: {img_p}")
            cam_mode = str(sc.get("camera") or ("hook_zoom_in" if idx == 0 else ("zoom_out" if idx % 2 == 0 else "zoom_in")))
            seg = WORK_DIR / f"seg_{idx}.mp4"
            render_scene_segment(
                img_p, seg_dur, seg, 1080, 1920,
                contrast=(1.18 if idx == 0 else 1.11),
                saturation=(1.24 if idx == 0 else 1.14),
                scene_index=idx, fps=30, fade_duration=0.0,
                brightness=(0.06 if idx == 0 else 0.01),
                preset="veryfast", crf=20,
                camera_mode=cam_mode,
            )
            segments.append(seg)
    else:
        nasa_qs = list(content.get("nasa_queries") or content.get("art_queries") or [])
        broll_qs = list(content.get("broll_queries", []))
        seen_ids: set[str] = set()
        mid_sim_spec = content.get("sim_spec") if isinstance(content.get("sim_spec"), dict) else None
        embed_mid_sim = bool(mid_sim_spec and total_duration >= 18.0)

        def _render_cinema_cut(cut_idx: int, seg_dur: float, start_t: float, is_frame0: bool = False) -> None:
            if cut_idx > 0 and cut_idx % 2 == 1:
                cut_offsets.append(start_t)
            if ordered_scenes:
                ord_item = ordered_scenes[min(len(ordered_scenes) - 1, cut_idx % len(ordered_scenes))]
                nq = str(ord_item.get("nasa_query") or (nasa_qs[cut_idx % len(nasa_qs)] if nasa_qs else _topic_matched_fallbacks(content.get("topic", ""))[0]))
                ai_p = str(ord_item.get("image_prompt", ""))
                badge_txt = str(ord_item.get("stat_badge", "")).strip()
                if badge_txt and cut_idx > 0 and (not embed_mid_sim or start_t >= 14.5):
                    stage_badges.append({"text": badge_txt, "start": start_t, "end": min(total_duration, start_t + 1.9)})
                preserve = True
            else:
                nq = nasa_qs[cut_idx % len(nasa_qs)] if nasa_qs else _topic_matched_fallbacks(content.get("topic", ""))[cut_idx % 6]
                ai_p = ""
                preserve = False
            bq = broll_qs[cut_idx % len(broll_qs)] if broll_qs else FALLBACK_BROLL_QUERIES[cut_idx % len(FALLBACK_BROLL_QUERIES)]
            raw = resolve_scene_media(
                nq, bq, cut_idx, vertical=True, seen_ids=seen_ids,
                prefer_motion=(is_frame0 or cut_idx % 3 == 2),
                allow_ai=(cut_idx < 3),
                ai_prompt=ai_p,
                preserve_rank=preserve,
                prefer_bright_frame0=is_frame0,
            )
            cam_mode = "hook_zoom_in" if is_frame0 else ("zoom_out" if cut_idx % 2 == 1 else "zoom_in")
            seg = WORK_DIR / f"seg_{cut_idx}.mp4"
            render_scene_segment(
                raw, seg_dur, seg, 1080, 1920,
                contrast=(1.18 if is_frame0 else 1.13),
                saturation=(1.24 if is_frame0 else 1.16),
                scene_index=cut_idx, fps=30, fade_duration=0.0,
                brightness=(0.06 if is_frame0 else 0.01),
                preset="veryfast", crf=20,
                camera_mode=cam_mode,
            )
            segments.append(seg)

        if embed_mid_sim and mid_sim_spec is not None:
            # V13 Hybrid Breaking Short: 3 fast opening cinema cuts (0..6.6s) -> 8s LIVE 30fps Physics Sim (6.6..14.6s) -> 4 closing cuts
            open_end = 6.6
            sim_dur = 8.0
            close_start = open_end + sim_dur
            for i in range(3):
                _render_cinema_cut(i, open_end / 3.0, i * (open_end / 3.0), is_frame0=(i == 0))
            sim_seg = WORK_DIR / "seg_mid_sim.mp4"
            try:
                _, evs = sim_engine.render_procedural_simulation(
                    mid_sim_spec, duration=sim_dur, output_mp4=sim_seg,
                    width=1080, height=1920, fps=30, fade_duration=0.0, crf=20,
                )
                for ev in evs:
                    short_sound_events.append({
                        "time": open_end + float(ev.get("time", 0.0)),
                        "type": ev.get("type", "tick"),
                        "intensity": float(ev.get("intensity", 0.72)),
                    })
                segments.append(sim_seg)
                use_lower_captions = True
                print(f"[SHORT][HYBRID] 8.0s 30fps {mid_sim_spec.get('sim_type')} canlı simülasyon gömüldü @ {open_end:.1f}s!")
            except Exception as sim_err:
                print(f"[SHORT][HYBRID] Simülasyon uyarısı (sinema kesmelerine dönülüyor): {sim_err}")
                for j in range(2):
                    _render_cinema_cut(10 + j, sim_dur / 2.0, open_end + j * (sim_dur / 2.0))
            close_rem = max(2.0, (total_duration + 0.14) - close_start)
            close_each = close_rem / 4.0
            for k in range(4):
                _render_cinema_cut(3 + k, close_each, close_start + k * close_each)
        else:
            num_scenes = 16 if ordered_scenes else 22
            scene_dur = total_duration / float(num_scenes)
            for idx in range(num_scenes):
                seg_dur = scene_dur + (0.14 if idx == num_scenes - 1 else 0.0)
                _render_cinema_cut(idx, seg_dur, idx * scene_dur, is_frame0=(idx == 0))

    ass_path = WORK_DIR / "captions.ass"
    srt_path = WORK_DIR / "captions.srt"
    build_srt_from_boundaries(boundaries, srt_path, words_per_cue=7)
    banner_text = content.get("hook_banner") or content.get("topic") or ""
    build_shorts_kinetic_ass(
        boundaries, content.get("highlight_words", []), ass_path, 1080, 1920,
        hook_banner=str(banner_text),
        total_duration=total_duration,
        stage_badges=stage_badges,
        caption_position=("lower" if use_lower_captions else "center"),
    )

    merged_video = WORK_DIR / "merged_short.mp4"
    concat_video_segments(segments, merged_video)

    score_wav = WORK_DIR / "score_short.wav"
    compose_cosmic_ambient_wav(
        total_duration + 0.25, score_wav, fade_out_duration=0.18,
        hook_impact=True, cut_offsets=cut_offsets, sleep_mode=False,
        sound_events=(short_sound_events or None),
    )

    master_wav = WORK_DIR / "master_short_48k.wav"
    mix_master_audio_48k_wav(voice_wav, score_wav, master_wav, music_gain=0.14)

    final_video = WORK_DIR / "final_short.mov"
    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    cmd = [
        "ffmpeg", "-y",
        "-i", str(merged_video),
        "-i", str(master_wav),
        "-vf", f"ass='{ass_escaped}'",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p", "-fps_mode", "cfr", "-r", "30",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
        str(final_video),
    ]
    run_ffmpeg(cmd, "final_short_render")
    audit_final_mp4_audio(final_video, mode="short")

    full_description = build_short_description(content, companion_long)
    title = content.get("title", "The Universe Is Hiding Something Massive")
    short_q = str(
        content.get("engagement_question")
        or "Which planet or cosmic mystery should we explore next?"
    ).strip()
    if companion_long and companion_long.get("video_id"):
        auto_comment = (
            f"{short_q}\n\n"
            f"Watch the full Deep Space Journey here -> https://youtu.be/{companion_long['video_id']}"
        )
    else:
        auto_comment = short_q

    if DRY_RUN:
        print(f"[DRY_RUN] Space Short render tamamlandı ({total_duration:.1f}s), YouTube yüklemesi atlandı.")
    else:
        video_id, playlist_added, localized = upload_to_youtube(
            video_path=final_video,
            title=title,
            description=full_description,
            tags=content.get("tags", ["space", "astronomy", "shorts", "nasa"]),
            comment_text=auto_comment,
            mode="short",
            srt_path=srt_path,
        )
        save_video_history_entry(
            {
                "video_id": video_id,
                "title": title,
                "topic": content.get("topic", title),
                "mode": "short",
                "niche": "space",
                "voice": used_voice,
                "rescue_count": 0,
                "playlist_added": playlist_added,
                "localized": localized,
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )
    return content.get("topic", title)


SHORT_SIM_TYPES = ("gravity_drop", "vs_showdown", "time_dilation", "scale_zoom", "orbital_nbody", "spectrum_scanner")


def _pick_next_sim_type(history: list[dict[str, Any]]) -> str:
    """Rotates cleanly across the 4 high-motion visual simulation engines for Shorts without repeats."""
    recent_sims = [
        str(item.get("sim_type", "")).strip().lower()
        for item in history[-4:]
        if item.get("sim_type")
    ]
    candidates = [s for s in SHORT_SIM_TYPES if s not in recent_sims[:2]]
    if not candidates:
        candidates = [s for s in SHORT_SIM_TYPES if not recent_sims or s != recent_sims[-1]]
    return random.choice(candidates or list(SHORT_SIM_TYPES))


def generate_sim_short_content(
    used_topics: list[str],
    history: list[dict[str, Any]],
    companion_long: Optional[dict[str, Any]] = None,
    forced_sim_type: Optional[str] = None,
) -> dict[str, Any]:
    """Generates a V10 Anti-Slop 30fps procedural physics/astronomy simulation Short spec."""
    sim_type = (
        forced_sim_type
        if forced_sim_type in sim_engine.VALID_SIM_TYPES
        else _pick_next_sim_type(history)
    )
    recent_ban = ", ".join(used_topics[-65:]) if used_topics else "None yet"
    strategy_block = format_strategy_prompt_block(load_channel_strategy(), mode="short")
    companion_hint = ""
    if companion_long and companion_long.get("topic"):
        companion_hint = (
            f"\nOPTIONAL COMPANION SYNERGY: Latest full documentary is '{companion_long.get('title', '')}'. "
            "You can choose a thrilling companion physics simulation angle without repeating used topics."
        )

    sim_schema_guides = {
        "gravity_drop": (
            'SIMULATION TYPE: "gravity_drop" — Live side-by-side freefall drop race from a height (100m or 1000m) across 4-5 real worlds.\n'
            'Exact sim_spec schema:\n'
            '{"sim_type":"gravity_drop","title":"100M GRAVITY DROP","subtitle":"WHO HITS THE FLOOR FIRST?","drop_height_m":100,'
            '"worlds":[{"name":"MOON","g":1.62,"style":"moon","accent":"#B8C7E0"},{"name":"MARS","g":3.72,"style":"mars","accent":"#FF7A48"},'
            '{"name":"EARTH","g":9.81,"style":"earth","accent":"#00E5FF"},{"name":"JUPITER","g":24.79,"style":"jupiter","accent":"#FFB800"},'
            '{"name":"SUN","g":274.0,"style":"sun","accent":"#FF3D6B"}]}\n'
            'Allowed planet styles: moon, mars, earth, jupiter, saturn, neptune, uranus, venus, europa, titan, molten, glass, diamond, sun, hypergiant, neutron, exoplanet.\n'
            'Make the lineup fresh & surprising (e.g. Pluto vs Moon vs Earth vs Jupiter vs White Dwarf, or Titan vs Venus vs Saturn vs Sun).'
        ),
        "time_dilation": (
            'SIMULATION TYPE: "time_dilation" — Live split-screen relativistic dual clocks showing Your Watch (1x) vs Earth Clock spinning exponentially faster near an extreme gravity well or near light speed.\n'
            'Exact sim_spec schema:\n'
            '{"sim_type":"time_dilation","title":"1 MINUTE NEAR A BLACK HOLE","subtitle":"WATCH THE RIGHT CLOCK","'
            'object_name":"SAGITTARIUS A*","left_label":"YOUR WATCH","right_label":"EARTH CLOCK",'
            '"milestones":[{"earth_years":1.0,"label":"1 YEAR","event":"ORBITING THE PHOTON SPHERE"},'
            '{"earth_years":100.0,"label":"100 YEARS","event":"EVERY HUMAN ALIVE TODAY IS GONE"},'
            '{"earth_years":100000.0,"label":"100,000 YEARS","event":"CONSTELLATIONS UNRECOGNIZABLE"},'
            '{"earth_years":5000000000.0,"label":"5 BILLION YEARS","event":"THE SUN EXPANDS OVER EARTH"}]}'
        ),
        "scale_zoom": (
            'SIMULATION TYPE: "scale_zoom" — Smooth 30fps logarithmic zoom-out size comparison across 5 real cosmic objects sorted strictly from smallest to largest diameter_km.\n'
            'Exact sim_spec schema:\n'
            '{"sim_type":"scale_zoom","title":"TRUE SCALE OF THE COSMOS","subtitle":"WAIT FOR THE FINAL GIANT",'
            '"bodies":[{"name":"EARTH","diameter_km":12742,"style":"earth","fact":"12,742 KM"},'
            '{"name":"JUPITER","diameter_km":139820,"style":"jupiter","fact":"11x EARTH"},'
            '{"name":"THE SUN","diameter_km":1392700,"style":"sun","fact":"1.3M EARTHS"},'
            '{"name":"BETELGEUSE","diameter_km":1060000000,"style":"hypergiant","fact":"764x SUN"},'
            '{"name":"PHOENIX A","diameter_km":590000000000,"style":"black_hole","fact":"100 BILLION SUNS"}]}'
        ),
        "orbital_nbody": (
            'SIMULATION TYPE: "orbital_nbody" — Live 30fps RK4/Verlet gravitational N-body simulation with dynamically warping spacetime grid.\n'
            'Choose scenario: "tidal_disruption" (black hole shreds a passing star), "binary_merger" (two black holes inspiral & emit gravitational waves), or "rogue_flyby" (rogue planet ejects Earth into interstellar darkness).\n'
            'Exact sim_spec schema:\n'
            '{"sim_type":"orbital_nbody","title":"WHEN A BLACK HOLE EATS A STAR","subtitle":"WATCH GRAVITY TEAR IT APART",'
            '"scenario":"tidal_disruption","primary_label":"BLACK HOLE","secondary_label":"PASSING STAR"}'
        ),
        "survival_gauge": (
            'SIMULATION TYPE: "survival_gauge" — Live 30fps hostile alien planet stress-test HUD with Suit Integrity countdown (100% -> 0%), animated atmospheric hazard streaks, and 3-4 live telemetry bars.\n'
            'Exact sim_spec schema:\n'
            '{"sim_type":"survival_gauge","title":"SURVIVING ON HD 189733B","subtitle":"CAN YOU SURVIVE 1 SECOND?",'
            '"planet_style":"glass","survival_text":"0.004 SECONDS",'
            '"hazards":[{"label":"GLASS WIND","value":"5,400 MPH","pct":98,"color":"#00E5FF"},'
            '{"label":"SURFACE TEMP","value":"1,800 F","pct":89,"color":"#FFB800"},'
            '{"label":"PRESSURE","value":"CRUSHING","pct":94,"color":"#FF3D6B"}]}'
        ),
        "telemetry_diagram": (
            'SIMULATION TYPE: "telemetry_diagram" — Fern/Kurzgesagt style 30fps animated astrophysical data comparison ("bar_race") or planetary depth cross-section scanner ("depth_layers") with 4-5 real measurements.\n'
            'Exact sim_spec schema:\n'
            '{"sim_type":"telemetry_diagram","title":"FASTEST WINDS IN SPACE","subtitle":"SPOT THE RECORD BREAKER",'
            '"chart_type":"bar_race","items":[{"label":"EARTH CATEGORY 5","value_num":190,"value_str":"190 MPH","color":"#4CC9F0","note":"Peak Hurricane"},'
            '{"label":"JUPITER RED SPOT","value_num":400,"value_str":"400 MPH","color":"#FFB800","note":"300-Year Storm"},'
            '{"label":"NEPTUNE JET","value_num":1300,"value_str":"1,300 MPH","color":"#A676FF","note":"Supersonic Ice"},'
            '{"label":"HD 189733B","value_num":5400,"value_str":"5,400 MPH","color":"#FF3D6B","note":"Sideways Molten Glass"}]}'
        ),
        "spectrum_scanner": (
            'SIMULATION TYPE: "spectrum_scanner" — Live 30fps JWST NIRSpec spectroscopic emission/absorption scanner locking onto chemical peaks & missing elements.\n'
            'Exact sim_spec schema:\n'
            '{"sim_type":"spectrum_scanner","title":"JWST NIRSPEC CHEMICAL SCAN","subtitle":"SPOT THE MISSING ELEMENT",'
            '"target_name":"GN-Z11 HEBE (z = 10.6)","target_style":"pop3_star",'
            '"peaks":[{"label":"HYDROGEN (H-ALPHA)","pos":0.22,"strength":0.92,"status":"EXTREME PEAK","color":"#00E5FF"},'
            '{"label":"HELIUM-II (1640 A)","pos":0.46,"strength":0.84,"status":"PRISTINE GAS","color":"#FFB800"},'
            '{"label":"OXYGEN [O III]","pos":0.70,"strength":0.03,"status":"0.00% DETECTED","color":"#FF3D6B"},'
            '{"label":"HEAVY METALS","pos":0.88,"strength":0.02,"status":"ZERO METALS","color":"#FF3D6B"}]}'
        ),
        "vs_showdown": (
            'SIMULATION TYPE: "vs_showdown" — Live 30fps head-to-head cosmic stat battle with animated round reveals, score counters & winner flash.\n'
            'Exact sim_spec schema:\n'
            '{"sim_type":"vs_showdown","title":"SUN VS STEPHENSON 2-18","subtitle":"WHO WINS ROUND 4?",'
            '"left_name":"THE SUN","left_style":"sun","right_name":"STEPHENSON 2-18","right_style":"hypergiant",'
            '"rounds":[{"stat":"DIAMETER","left_val":"1.39M KM","right_val":"3.0 BILLION KM","winner":"right"},'
            '{"stat":"SURFACE TEMP","left_val":"5,500 C","right_val":"3,200 C","winner":"left"},'
            '{"stat":"LUMINOSITY","left_val":"1x SUN","right_val":"440,000x SUN","winner":"right"},'
            '{"stat":"VOLUME","left_val":"1.3M EARTHS","right_val":"10 BILLION SUNS","winner":"right"}]}'
        ),
    }

    prompt = f"""
You are the lead physics-simulation director & viral scriptwriter for "COSMIC PARADOX", an English deep-space YouTube channel.
We are creating a 100% LIVE 30FPS PROCEDURAL SIMULATION SHORT (ZERO static slideshow — viewers watch a live physics/data simulation unfold in real time!).
{companion_hint}
{strategy_block}

{sim_schema_guides[sim_type]}

CRITICAL VIRAL SHORTS RULES (ENGINEERED FOR >75% STAYED-TO-WATCH + HIGH LIKES & COMMENTS):
1. Length: STRICTLY 64 to 82 words total (~21 to 27 seconds — tight, addictive, engineered for >130% replay retention).
2. Frame-0 Scroll-Stopper Hook (First 5 words!): The VERY FIRST 5 words MUST command attention + stakes right on screen (e.g. "Watch the right clock explode." / "99% guess the wrong planet." / "Earth disappears in three seconds." / "Can you survive one second?"). Zero throat-clearing! Also set sim_spec.subtitle to a punchy 3-5 word viewer challenge (e.g. "WHO HITS THE FLOOR FIRST?", "WATCH THE RIGHT CLOCK", "WAIT FOR THE FINAL GIANT", "CAN YOU SURVIVE 1 SECOND?") — NEVER sterile lab jargon like "LIVE TELEMETRY".
3. Mid-Short Twist (10-16s): Deliver the mind-bending real physics surprise with concrete numbers matching your sim_spec!
4. Binary Comment + Like Trigger (Final sentence): End with ONE natural, punchy prompt that sparks comments & likes (e.g. "Comment which planet broke your brain, and hit like if your guess lost.") — NO robotic begging, keep it punchy!
5. Plain Spoken English ONLY in "script": Spell out units/acronyms naturally ("miles per hour", "degrees Fahrenheit", "meters per second squared", "James Webb Space Telescope"). Zero emojis, zero markdown, zero asterisks.
6. STRICT TITLE ACCURACY RULE: "title" (under 56 characters, NO #shorts) MUST accurately describe the EXACT live simulation shown on screen (e.g. "1000m Gravity Drop: Pluto vs Neutron Star", "1 Minute Near a Black Hole (Live Clock)", "True Size of the Universe Compared"). NEVER invent unrelated clickbait like "James Webb Just Saw..." unless James Webb is literally the focus of the simulation!
7. Never repeat previously used topics: [{recent_ban}]

Return STRICT JSON:
{{
  "topic": "Short unique internal topic name",
  "title": "High-CTR simulation Short title under 56 chars",
  "description": "2 crisp intriguing sentences summarizing the physics simulation.",
  "engagement_question": "Short binary debate question for pinned comment.",
  "tags": ["space", "physics", "simulation", "astronomy", "universe", "science", "shorts", "cosmos"],
  "script": "64-82 word crisp narration synced to the live simulation.",
  "highlight_words": ["word1", "word2", "word3", "word4"],
  "sim_spec": {{ ... exact schema for {sim_type} ... }}
}}
"""
    res: dict[str, Any] = {}
    for attempt in range(1, 3):
        res = call_gemini_json(prompt, max_tokens=6144)
        cleaned = clean_spoken_script(str(res.get("script", ""))).replace("\n", " ")
        words = cleaned.split()
        if len(words) > 92:
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
            kept: list[str] = []
            wc = 0
            for s in sents:
                sw = len(s.split())
                if kept and wc + sw > 86:
                    break
                kept.append(s)
                wc += sw
            cleaned = " ".join(kept) if kept else " ".join(words[:82])
            words = cleaned.split()
        res["script"] = cleaned
        if len(words) >= 52 or attempt == 2:
            break
        print(f"[SIM_SHORT] Senaryo çok kısa ({len(words)} kelime), yeniden üretiliyor...")

    spec = res.get("sim_spec") if isinstance(res.get("sim_spec"), dict) else {}
    spec["sim_type"] = sim_type
    res["sim_spec"] = spec
    raw_title = str(res.get("title") or "Live Space Physics Simulation")
    res["title"] = re.sub(r"\s*#shorts\b", "", raw_title, flags=re.IGNORECASE).strip() or "Live Space Physics Simulation"
    return res


def run_sim_short_pipeline(
    used_topics: list[str],
    history: list[dict[str, Any]],
    forced_sim_type: Optional[str] = None,
) -> str:
    """V10 Anti-Slop 100% Live 30fps Procedural Astrophysics Simulation Short pipeline."""
    companion_long = get_featured_watch_hour_video(history)
    content = generate_sim_short_content(
        used_topics, history, companion_long=companion_long, forced_sim_type=forced_sim_type
    )
    sim_spec = dict(content.get("sim_spec") or {})
    sim_type = str(sim_spec.get("sim_type") or "gravity_drop")

    k_voice = random.choice(KOKORO_VOICES)
    e_voice = random.choice(EDGE_VOICE_POOL)
    g_voice = random.choice(GEMINI_TTS_VOICES)
    print(
        f"[SIM_SHORT] Motor: {sim_type} | Konu: {content.get('topic')} | "
        f"Başlık: {content.get('title')} | Ses: gemini:{g_voice}"
    )

    voice_wav = WORK_DIR / "voice_sim_short.wav"
    boundaries, total_duration = synthesize_narration(
        content["script"], k_voice, e_voice, mode="short", output_wav=voice_wav,
        gemini_voice=g_voice, allow_gemini=True,
    )
    used_voice = _LAST_TTS_VOICE or e_voice

    sim_mp4 = WORK_DIR / f"sim_{sim_type}.mp4"
    preview_dir = PREVIEW_FRAMES_DIR if DRY_RUN else None
    _, sound_events = sim_engine.render_procedural_simulation(
        sim_spec,
        duration=total_duration + 0.16,
        output_mp4=sim_mp4,
        width=1080,
        height=1920,
        fps=30,
        preview_dir=preview_dir,
        fade_duration=0.0,
        crf=19,
    )

    ass_path = WORK_DIR / "sim_captions.ass"
    srt_path = WORK_DIR / "sim_captions.srt"
    build_srt_from_boundaries(boundaries, srt_path, words_per_cue=7)
    # Lower-third kinetic captions sit cleanly below the 30fps sim arena (y<=1280) and above Shorts UI
    build_shorts_kinetic_ass(
        boundaries,
        content.get("highlight_words", []),
        ass_path,
        1080,
        1920,
        hook_banner="",
        total_duration=total_duration,
        stage_badges=[],
        caption_position="lower",
    )

    score_wav = WORK_DIR / "score_sim_short.wav"
    compose_cosmic_ambient_wav(
        total_duration + 0.25,
        score_wav,
        fade_out_duration=0.18,
        hook_impact=True,
        cut_offsets=[],
        sleep_mode=False,
        sound_events=sound_events,
    )

    master_wav = WORK_DIR / "master_sim_short_48k.wav"
    mix_master_audio_48k_wav(voice_wav, score_wav, master_wav, music_gain=0.16)

    final_video = WORK_DIR / "final_sim_short.mov"
    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    cmd = [
        "ffmpeg", "-y",
        "-i", str(sim_mp4),
        "-i", str(master_wav),
        "-vf", f"ass='{ass_escaped}'",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-pix_fmt", "yuv420p", "-fps_mode", "cfr", "-r", "30",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
        str(final_video),
    ]
    run_ffmpeg(cmd, "final_sim_short_render")
    audit_final_mp4_audio(final_video, mode="short")

    if DRY_RUN:
        PREVIEW_FRAMES_DIR.mkdir(parents=True, exist_ok=True)
        for idx, ts in enumerate([0.3, total_duration * 0.38, total_duration * 0.72, max(0.5, total_duration - 0.8)]):
            out_png = PREVIEW_FRAMES_DIR / f"burned_sim_short_{idx}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(final_video), "-vframes", "1", str(out_png)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )

    full_description = build_short_description(content, companion_long)
    title = content.get("title", "Live Space Physics Simulation")
    short_q = str(
        content.get("engagement_question")
        or "Which planet or physics simulation should we run next?"
    ).strip()
    if companion_long and companion_long.get("video_id"):
        auto_comment = (
            f"{short_q}\n\n"
            f"Watch our full animated Space Documentary -> https://youtu.be/{companion_long['video_id']}"
        )
    else:
        auto_comment = short_q

    if DRY_RUN:
        print(f"[DRY_RUN] V10 Procedural Sim Short tamamlandı ({sim_type}, {total_duration:.1f}s), YouTube yüklemesi atlandı.")
    else:
        video_id, playlist_added, localized = upload_to_youtube(
            video_path=final_video,
            title=title,
            description=full_description,
            tags=content.get("tags", ["space", "physics", "simulation", "astronomy", "shorts"]),
            comment_text=auto_comment,
            mode="short",
            srt_path=srt_path,
            contains_synthetic_media=False,
        )
        save_video_history_entry(
            {
                "video_id": video_id,
                "title": title,
                "topic": content.get("topic", title),
                "mode": "short",
                "sim_type": sim_type,
                "engine_version": "v10.5_sim",
                "niche": "space",
                "voice": used_voice,
                "rescue_count": 0,
                "playlist_added": playlist_added,
                "localized": localized,
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )
    return content.get("topic", title)


def _pick_next_blender_scene(history: list[dict[str, Any]]) -> str:
    """Rotates cleanly across the 5 procedural 3D Blender CGI scenes without repeating."""
    recent = [
        str(item.get("blender_scene", "")).strip().lower()
        for item in history[-5:]
        if item.get("blender_scene")
    ]
    candidates = [s for s in blender_engine.VALID_BLENDER_SCENES if s not in recent[:2]]
    if not candidates:
        candidates = [s for s in blender_engine.VALID_BLENDER_SCENES if not recent or s != recent[-1]]
    return random.choice(candidates or list(blender_engine.VALID_BLENDER_SCENES))


def generate_blender_short_content(
    used_topics: list[str],
    history: list[dict[str, Any]],
    companion_long: Optional[dict[str, Any]] = None,
    forced_scene_type: Optional[str] = None,
) -> dict[str, Any]:
    """Generates a V15 AAA 3D Blender Cycles CGI Short script + scene spec."""
    scene_type = (
        forced_scene_type
        if forced_scene_type in blender_engine.VALID_BLENDER_SCENES
        else _pick_next_blender_scene(history)
    )
    recent_ban = ", ".join(used_topics[-65:]) if used_topics else "None yet"
    strategy_block = format_strategy_prompt_block(load_channel_strategy(), mode="short")
    companion_hint = ""
    if companion_long and companion_long.get("topic"):
        companion_hint = (
            f"\nOPTIONAL COMPANION SYNERGY: Latest full documentary is '{companion_long.get('title', '')}'. "
            "Make the 3D scene tease or complement it without repeating used topics."
        )

    scene_guides = {
        "scale_showdown": (
            '3D BLENDER SCENE: "scale_showdown" — MetaBallStudios-style photoreal 3D lineup on a dark obsidian mirror grid floor.\n'
            'Exact blender_spec schema (4 escalating celestial bodies from small to colossal):\n'
            '{"scene_type":"scale_showdown","badge":"3D SCALE SIMULATION","title":"TRUE COSMIC SCALE","subtitle":"WAIT FOR THE FINAL GIANT",'
            '"bodies":[{"name":"EARTH","style":"earth","radius":0.72},{"name":"SATURN","style":"saturn","radius":1.65},'
            '{"name":"THE SUN","style":"sun","radius":3.45},{"name":"GARGANTUA","style":"black_hole","radius":4.95}]}\n'
            'Allowed styles: earth, jupiter, saturn, neptune, crimson, emerald, lava, ice, sun, hypergiant, blue_star, neutron, black_hole, quasar.'
        ),
        "blackhole_dive": (
            '3D BLENDER SCENE: "blackhole_dive" — Interstellar Gargantua 3D black hole with blazing accretion disk & doomed blue star diving past the photon ring.\n'
            'Exact blender_spec schema:\n'
            '{"scene_type":"blackhole_dive","badge":"3D EVENT HORIZON","title":"INSIDE A BLACK HOLE","subtitle":"WATCH THE BLUE STAR VANISH","color_mode":"gargantua"}\n'
            'Allowed color_mode: gargantua (molten gold/orange) or cyan_quasar (electric blue/violet).'
        ),
        "gravity_crush": (
            '3D BLENDER SCENE: "gravity_crush" — 3D titanium spacecraft probe dropped onto a glowing impact pedestal, pancaking into molten shockwave debris!\n'
            'Exact blender_spec schema:\n'
            '{"scene_type":"gravity_crush","badge":"3D CRUSH TEST","title":"NEUTRON STAR GRAVITY","subtitle":"WATCH TITANIUM DISINTEGRATE"}'
        ),
        "exoplanet_flyby": (
            '3D BLENDER SCENE: "exoplanet_flyby" — Dramatic 3D orbital flyby past a crescent alien exoplanet with asteroids & blazing host star peeking over the limb.\n'
            'Exact blender_spec schema:\n'
            '{"scene_type":"exoplanet_flyby","badge":"3D ORBITAL FLYBY","title":"HELL WORLD DETECTED","subtitle":"NOTHING SURVIVES THIS SURFACE","planet_style":"lava"}\n'
            'Allowed planet_style: lava, ice, crimson, emerald, neptune, jupiter, saturn.'
        ),
        "cosmic_collision": (
            '3D BLENDER SCENE: "cosmic_collision" — Two 3D cosmic giants slam together across the Roche limit, unleashing a fiery plasma shockwave ring & ejecta.\n'
            'Exact blender_spec schema:\n'
            '{"scene_type":"cosmic_collision","badge":"3D IMPACT MODEL","title":"EARTH VS NEUTRON STAR","subtitle":"WAIT FOR THE SHOCKWAVE","left_style":"earth","right_style":"neutron"}\n'
            'Allowed styles: earth, jupiter, saturn, lava, ice, sun, hypergiant, neutron, black_hole.'
        ),
    }

    prompt = f"""
You are the lead 3D VFX director & viral Shorts writer for "COSMIC PARADOX", an English deep-space YouTube channel.
We are rendering a REAL 3D BLENDER CYCLES CGI SHORT (photoreal planets, black holes, mirror reflections, particle shockwaves — ZERO static images, ZERO 2D charts!).
{companion_hint}
{strategy_block}

{scene_guides[scene_type]}

CRITICAL VIRAL SHORTS RULES (TARGET >75% STAYED-TO-WATCH):
1. Length: STRICTLY 58 to 78 words total (~20 to 26 seconds — tight, hypnotic, loopable!).
2. Frame-0 Hook (First 5 words): Hit the viewer with visceral stakes + concrete curiosity immediately (e.g. "Our Sun vanishes beside this." / "Watch titanium turn to pancakes." / "One second here destroys Earth."). Zero intros!
3. Synced Reveal: Match the spoken escalating facts directly to the 3D scene unfolding on screen.
4. Comment + Like Ending: Close with ONE short punchy challenge that sparks debates or guesses (zero robotic begging).
5. Plain Spoken English ONLY in "script": Spell out units naturally. Zero emojis, zero markdown, zero asterisks.
6. STRICT TITLE ACCURACY: "title" (under 55 chars, NO #shorts) MUST match the exact 3D scene shown on screen.
7. Never repeat previously used topics: [{recent_ban}]

Return STRICT JSON:
{{
  "topic": "Short unique internal topic name",
  "title": "Punchy accurate title under 55 chars",
  "description": "2 crisp intriguing sentences about the 3D simulation.",
  "engagement_question": "Short debate question for pinned comment.",
  "tags": ["space", "3d animation", "blender", "astrophysics", "universe", "cosmos", "shorts"],
  "script": "58-78 word narration synced to the 3D Blender scene.",
  "highlight_words": ["word1", "word2", "word3", "word4"],
  "blender_spec": {{ ... exact schema for {scene_type} ... }}
}}
"""
    res: dict[str, Any] = {}
    for attempt in range(1, 3):
        res = call_gemini_json(prompt, max_tokens=6144)
        cleaned = clean_spoken_script(str(res.get("script", ""))).replace("\n", " ")
        words = cleaned.split()
        if len(words) > 88:
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
            kept: list[str] = []
            wc = 0
            for s in sents:
                sw = len(s.split())
                if kept and wc + sw > 82:
                    break
                kept.append(s)
                wc += sw
            cleaned = " ".join(kept) if kept else " ".join(words[:78])
            words = cleaned.split()
        res["script"] = cleaned
        if len(words) >= 48 or attempt == 2:
            break

    bspec = res.get("blender_spec") if isinstance(res.get("blender_spec"), dict) else {}
    bspec["scene_type"] = scene_type
    res["blender_spec"] = bspec
    raw_title = str(res.get("title") or "3D Space Scale Comparison")
    res["title"] = re.sub(r"\s*#shorts\b", "", raw_title, flags=re.IGNORECASE).strip() or "3D Space Scale Comparison"
    return res


def run_blender_short_pipeline(
    used_topics: list[str],
    history: list[dict[str, Any]],
    forced_scene_type: Optional[str] = None,
) -> str:
    """V15 Real 3D Blender Cycles CGI Short pipeline (falls back to sim_engine only if Blender missing)."""
    if not blender_engine.is_blender_available():
        print("[BLENDER_SHORT] Blender binary bulunamadı — V14 sim_engine yedeğine geçiliyor.")
        return run_sim_short_pipeline(used_topics, history)

    companion_long = get_featured_watch_hour_video(history)
    content = generate_blender_short_content(
        used_topics, history, companion_long=companion_long, forced_scene_type=forced_scene_type
    )
    bspec = dict(content.get("blender_spec") or {})
    scene_type = str(bspec.get("scene_type") or "scale_showdown")

    k_voice = random.choice(KOKORO_VOICES)
    e_voice = random.choice(EDGE_VOICE_POOL)
    g_voice = random.choice(GEMINI_TTS_VOICES)
    print(
        f"[BLENDER_SHORT] Sahne: {scene_type} | Konu: {content.get('topic')} | "
        f"Başlık: {content.get('title')} | Ses: gemini:{g_voice}"
    )

    voice_wav = WORK_DIR / "voice_blender_short.wav"
    boundaries, total_duration = synthesize_narration(
        content["script"], k_voice, e_voice, mode="short", output_wav=voice_wav,
        gemini_voice=g_voice, allow_gemini=True,
    )
    used_voice = _LAST_TTS_VOICE or e_voice

    raw_3d_mp4 = WORK_DIR / f"blender_{scene_type}.mp4"
    preview_dir = PREVIEW_FRAMES_DIR if DRY_RUN else None
    _, sound_events = blender_engine.render_blender_video(
        bspec,
        duration=total_duration + 0.16,
        output_mp4=raw_3d_mp4,
        width=1080,
        height=1920,
        fps=24,
        preview_dir=preview_dir,
        fade_duration=0.0,
        crf=19,
    )

    ass_path = WORK_DIR / "blender_captions.ass"
    srt_path = WORK_DIR / "blender_captions.srt"
    build_srt_from_boundaries(boundaries, srt_path, words_per_cue=7)
    build_shorts_kinetic_ass(
        boundaries,
        content.get("highlight_words", []),
        ass_path,
        1080,
        1920,
        hook_banner="",
        total_duration=total_duration,
        stage_badges=[],
        caption_position="lower",
    )

    score_wav = WORK_DIR / "score_blender_short.wav"
    compose_cosmic_ambient_wav(
        total_duration + 0.25,
        score_wav,
        fade_out_duration=0.18,
        hook_impact=True,
        cut_offsets=[],
        sleep_mode=False,
        sound_events=sound_events,
    )

    master_wav = WORK_DIR / "master_blender_short_48k.wav"
    mix_master_audio_48k_wav(voice_wav, score_wav, master_wav, music_gain=0.17)

    final_video = WORK_DIR / "final_blender_short.mov"
    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    cmd = [
        "ffmpeg", "-y",
        "-i", str(raw_3d_mp4),
        "-i", str(master_wav),
        "-vf", f"ass='{ass_escaped}'",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-pix_fmt", "yuv420p", "-fps_mode", "cfr", "-r", "24",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
        str(final_video),
    ]
    run_ffmpeg(cmd, "final_blender_short_render")
    audit_final_mp4_audio(final_video, mode="short")

    if DRY_RUN:
        PREVIEW_FRAMES_DIR.mkdir(parents=True, exist_ok=True)
        for idx, ts in enumerate([0.3, total_duration * 0.40, total_duration * 0.72, max(0.5, total_duration - 0.8)]):
            out_png = PREVIEW_FRAMES_DIR / f"burned_blender_short_{idx}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(final_video), "-vframes", "1", str(out_png)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )

    full_description = build_short_description(content, companion_long)
    title = content.get("title", "3D Space Scale Comparison")
    short_q = str(
        content.get("engagement_question")
        or "Which cosmic object should we render in 3D next?"
    ).strip()
    if companion_long and companion_long.get("video_id"):
        auto_comment = (
            f"{short_q}\n\n"
            f"Watch our full 3D Space Documentary -> https://youtu.be/{companion_long['video_id']}"
        )
    else:
        auto_comment = short_q

    if DRY_RUN:
        print(f"[DRY_RUN] V15 3D Blender Short tamamlandı ({scene_type}, {total_duration:.1f}s), YouTube yüklemesi atlandı.")
    else:
        video_id, playlist_added, localized = upload_to_youtube(
            video_path=final_video,
            title=title,
            description=full_description,
            tags=content.get("tags", ["space", "3d animation", "blender", "astronomy", "shorts"]),
            comment_text=auto_comment,
            mode="short",
            srt_path=srt_path,
            contains_synthetic_media=False,
        )
        save_video_history_entry(
            {
                "video_id": video_id,
                "title": title,
                "topic": content.get("topic", title),
                "mode": "short",
                "blender_scene": scene_type,
                "engine_version": "v15_blender_3d",
                "niche": "space",
                "voice": used_voice,
                "rescue_count": 0,
                "playlist_added": playlist_added,
                "localized": localized,
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )
    return content.get("topic", title)


def run_long_pipeline(
    used_topics: list[str],
    history: list[dict[str, Any]],
    mode: str = "long",
    custom_spec: Optional[dict[str, Any]] = None,
) -> str:
    is_sleep = mode == "sleep"
    content = generate_long_content(used_topics, mode=mode, history=history, custom_spec=custom_spec)
    k_voice = random.choice(KOKORO_SLEEP_VOICES if is_sleep else KOKORO_VOICES)
    e_voice = EDGE_SLEEP_VOICE if is_sleep else random.choice(EDGE_VOICE_POOL)
    g_voice = random.choice(GEMINI_TTS_SLEEP_VOICES if is_sleep else GEMINI_TTS_VOICES)
    allow_gemini = not is_sleep
    used_long_voice = e_voice
    print(f"[{mode.upper()}] Konu: {content.get('topic')} | Ses: {'gemini:' + g_voice if allow_gemini else e_voice} (yedek: {e_voice})")

    acts = content.get("acts", [])
    if not acts:
        raise ValueError("Gemini space response missing 'acts'.")

    scenes_per_act = 3 if is_sleep else 4
    contrast = 1.06 if is_sleep else 1.12
    saturation = 1.05 if is_sleep else 1.14
    brightness = -0.04 if is_sleep else 0.01
    seg_preset = "ultrafast" if is_sleep else "veryfast"
    seg_crf = 23 if is_sleep else 21
    fade_d = 1.0 if is_sleep else 0.35

    seen_ids: set[str] = set()
    act_audios: list[Path] = []
    act_entries: list[tuple[str, float, float, list[dict[str, Any]], str]] = []
    chapter_offsets: list[float] = []
    long_sound_events: list[dict[str, Any]] = []
    video_segments: list[Path] = []
    timestamps: list[str] = []
    elapsed = 0.0
    clip_counter = 0
    used_ai_visual = False

    for act_idx, act in enumerate(acts):
        chapter_title = act.get("chapter_title", f"Part {act_idx + 1}")
        act_start = elapsed
        timestamps.append(f"{format_timestamp(act_start)} {chapter_title}")
        chapter_offsets.append(act_start)

        act_wav = WORK_DIR / f"act_{act_idx}.wav"
        boundaries, act_dur = synthesize_narration(
            act["narration"], k_voice, e_voice, mode=mode, output_wav=act_wav,
            gemini_voice=g_voice, allow_gemini=allow_gemini,
        )
        # Lock engine after Act 0 so all acts share the exact same narrator voice
        if act_idx == 0 and allow_gemini and not _LAST_TTS_ENGINE.startswith("gemini-"):
            allow_gemini = False
        used_long_voice = _LAST_TTS_VOICE or e_voice
        act_audios.append(act_wav)
        act_entries.append(
            (chapter_title, act_start, act_dur, boundaries, str(act.get("cosmic_fact", "")))
        )
        elapsed += act_dur

        nasa_qs = list(act.get("nasa_queries") or act.get("art_queries") or [])
        broll_qs = list(act.get("broll_queries", []))
        act_sim_spec = act.get("sim_spec") if (not is_sleep and isinstance(act.get("sim_spec"), dict)) else None

        # V10.5 Dynamic Cinema Cut Rhythm (eliminates 0:51 drop-off wall in Long docs!)
        if is_sleep:
            cut_durations = [act_dur / float(scenes_per_act)] * scenes_per_act
            sim_slot = -1
        elif act_idx == 0 and act_dur >= 45.0:
            rem_each = max(2.5, (act_dur - 31.0) / 7.0)
            cut_durations = [6.5, 6.5, 18.0] + [rem_each] * 7
            sim_slot = 2
        elif act_idx >= 1 and act_dur >= 48.0:
            rem_each = max(2.5, (act_dur - 38.0) / 5.0)
            cut_durations = [18.0, 20.0] + [rem_each] * 5
            sim_slot = 1
        else:
            cut_durations = [act_dur / float(scenes_per_act)] * scenes_per_act
            sim_slot = 0 if act_idx == 0 else 1

        seg_cursor = act_start
        for s_i, base_dur in enumerate(cut_durations):
            seg = WORK_DIR / f"long_seg_{clip_counter}.mp4"
            is_last_seg = act_idx == len(acts) - 1 and s_i == len(cut_durations) - 1
            seg_dur = base_dur + (0.6 if is_last_seg else 0.0)
            seg_global_start = seg_cursor
            seg_cursor += base_dur

            # V10.5 Anti-Slop Visual Architecture for Long Docs:
            # - Act 0: Cut 0 (6.5s bright hook_zoom_in) -> Cut 1 (6.5s zoom_out) -> Cut 2 (18s 24fps sim proof) -> 7 fast cuts
            # - Acts 1..4: Cut 0 (18s NASA + ChapterCard) -> Cut 1 (20s 24fps sim) -> 5 fast cuts (~20s each)
            used_custom_segment = False
            if not is_sleep and act_idx == 0 and s_i == 0 and content.get("omni_hook_prompt"):
                omni_raw = generate_omni_video_hook(
                    str(content["omni_hook_prompt"]), aspect_ratio="16:9", duration_sec=8
                )
                if omni_raw is not None:
                    render_scene_segment(
                        omni_raw, seg_dur, seg, 1920, 1080,
                        contrast=1.08, saturation=1.10, scene_index=clip_counter,
                        fps=24, fade_duration=fade_d, brightness=0.0,
                        preset=seg_preset, crf=seg_crf, camera_mode="pan",
                    )
                    used_custom_segment = True
                    used_ai_visual = True

            # V15 AAA 3D Blender Hero Cold-Open (0:00-0:07) + Rotating 3D Establishing Clips/Stills per Act!
            if not used_custom_segment and not is_sleep and blender_engine.is_blender_available() and (
                (act_idx == 0 and s_i == 0) or (act_idx >= 1 and s_i == 0)
            ):
                try:
                    bl_scene = blender_engine.VALID_BLENDER_SCENES[act_idx % len(blender_engine.VALID_BLENDER_SCENES)]
                    is_mac_host = platform.system() == "Darwin"
                    use_full_3d_anim = is_mac_host or (act_idx in (0, 2))
                    if use_full_3d_anim:
                        bl_dur = min((7.5 if is_mac_host else 5.5), max(4.5, seg_dur))
                        bl_spec = {
                            "scene_type": bl_scene,
                            "badge": f"CHAPTER {act_idx + 1}",
                            "title": chapter_title[:30].upper() if act_idx >= 1 else "",
                            "subtitle": "",
                        }
                        bl_raw = WORK_DIR / f"bl_act_{act_idx}_{bl_scene}.mp4"
                        _, bl_evs = blender_engine.render_blender_video(
                            bl_spec,
                            duration=bl_dur,
                            output_mp4=bl_raw,
                            width=1920,
                            height=1080,
                            fps=24,
                            preview_dir=(PREVIEW_FRAMES_DIR if (DRY_RUN and act_idx < 2) else None),
                            fade_duration=fade_d,
                            crf=seg_crf,
                        )
                        if seg_dur > bl_dur + 0.5:
                            render_scene_segment(
                                bl_raw, seg_dur, seg, 1920, 1080,
                                contrast=1.06, saturation=1.08, scene_index=clip_counter,
                                fps=24, fade_duration=fade_d, brightness=0.0,
                                preset=seg_preset, crf=seg_crf, camera_mode="pan",
                            )
                        else:
                            shutil.copy2(bl_raw, seg)
                        for ev in bl_evs:
                            long_sound_events.append(
                                {
                                    "time": seg_global_start + float(ev.get("time", 0.0)),
                                    "type": ev.get("type", "whoosh"),
                                    "intensity": float(ev.get("intensity", 0.65)) * 0.8,
                                }
                            )
                        used_custom_segment = True
                        print(f"[LONG][BLENDER_3D] Act {act_idx+1} Scene {s_i+1}: 3D anim {bl_scene} render edildi ({bl_dur:.1f}s).")
                    else:
                        # Fast Linux CPU budget: 1 high-res 1920x1080 Cycles establishing still with smooth cinema pan/zoom
                        bl_still_jpg = WORK_DIR / f"bl_act_{act_idx}_{bl_scene}_still.jpg"
                        blender_engine.render_blender_thumbnail(
                            {"scene_type": bl_scene, "still_frame": 75},
                            bl_still_jpg,
                            width=1920,
                            height=1080,
                            thumb_angle=("close_dramatic" if act_idx % 2 == 1 else "scale_contrast"),
                            samples_override=12,
                        )
                        render_scene_segment(
                            bl_still_jpg, seg_dur, seg, 1920, 1080,
                            contrast=1.06, saturation=1.08, scene_index=clip_counter,
                            fps=24, fade_duration=fade_d, brightness=0.0,
                            preset=seg_preset, crf=seg_crf,
                            camera_mode=("zoom_in" if act_idx % 2 == 1 else "zoom_out"),
                        )
                        used_custom_segment = True
                        print(f"[LONG][BLENDER_3D] Act {act_idx+1} Scene {s_i+1}: 1080p 3D Cycles still ({bl_scene}) render edildi.")
                except Exception as bl_err:
                    print(f"[LONG][BLENDER_3D] 3D sahne uyarısı (yedek hatta geçiliyor): {bl_err}")

            if not used_custom_segment and not is_sleep and act_sim_spec and s_i == sim_slot:
                try:
                    sim_preview = (PREVIEW_FRAMES_DIR if (DRY_RUN and act_idx < 2) else None)
                    _, evs = sim_engine.render_procedural_simulation(
                        act_sim_spec,
                        duration=seg_dur,
                        output_mp4=seg,
                        width=1920,
                        height=1080,
                        fps=24,
                        preview_dir=sim_preview,
                        fade_duration=fade_d,
                        crf=seg_crf,
                    )
                    for ev in evs:
                        long_sound_events.append(
                            {
                                "time": seg_global_start + float(ev.get("time", 0.0)),
                                "type": ev.get("type", "tick"),
                                "intensity": float(ev.get("intensity", 0.55)) * 0.72,
                            }
                        )
                    used_custom_segment = True
                    print(f"[LONG][SIM] Act {act_idx+1} Scene {s_i+1}: 24fps {act_sim_spec.get('sim_type')} render edildi ({seg_dur:.1f}s @ {seg_global_start:.1f}s).")
                except Exception as sim_err:
                    print(f"[LONG][SIM] Procedural sahne uyarısı (NASA 4K yedeğine geçiliyor): {sim_err}")

            if not used_custom_segment:
                nq = (
                    nasa_qs[s_i % len(nasa_qs)]
                    if nasa_qs
                    else NASA_FALLBACK_QUERIES[(clip_counter + s_i) % len(NASA_FALLBACK_QUERIES)]
                )
                bq = (
                    broll_qs[s_i % len(broll_qs)]
                    if broll_qs
                    else FALLBACK_BROLL_QUERIES[(clip_counter + s_i) % len(FALLBACK_BROLL_QUERIES)]
                )
                is_frame0_hook = (not is_sleep) and act_idx == 0 and s_i == 0
                prefer_motion = (not is_sleep) and (is_frame0_hook or s_i % 2 == 1)
                raw = resolve_scene_media(
                    nq, bq, clip_counter, vertical=False, seen_ids=seen_ids,
                    prefer_motion=prefer_motion,
                    allow_ai=False,
                    prefer_bright_frame0=is_frame0_hook,
                )
                if not is_sleep and act_idx == 0:
                    cam_mode = "hook_zoom_in" if s_i == 0 else ("zoom_out" if s_i % 2 == 1 else ("zoom_in" if s_i % 3 == 0 else "pan"))
                else:
                    cam_mode = "pan"
                render_scene_segment(
                    raw, seg_dur, seg, 1920, 1080,
                    contrast=(1.18 if is_frame0_hook else contrast),
                    saturation=(1.22 if is_frame0_hook else saturation),
                    scene_index=clip_counter, fps=24, fade_duration=(0.15 if is_frame0_hook else fade_d),
                    brightness=(0.04 if is_frame0_hook else brightness),
                    preset=seg_preset, crf=seg_crf,
                    camera_mode=cam_mode,
                )
            video_segments.append(seg)
            clip_counter += 1

    audio_list = WORK_DIR / "audio_list.txt"
    audio_list.write_text(
        "".join(f"file '{a.resolve()}'\n" for a in act_audios),
        encoding="utf-8",
    )
    merged_audio_wav = WORK_DIR / "merged_long_voice.wav"
    run_ffmpeg(
        [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(audio_list),
            "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "1",
            str(merged_audio_wav),
        ],
        "concat_long_audio_wav",
    )

    merged_video = WORK_DIR / "merged_long_video.mp4"
    concat_video_segments(video_segments, merged_video)

    total_duration = get_media_duration(merged_audio_wav)
    score_wav = WORK_DIR / "score_long.wav"
    compose_cosmic_ambient_wav(
        total_duration + 0.6, score_wav,
        chapter_offsets=(None if is_sleep else chapter_offsets),
        fade_out_duration=(5.0 if is_sleep else 3.5),
        sleep_mode=is_sleep,
        sound_events=(None if is_sleep else long_sound_events),
    )

    master_wav = WORK_DIR / "master_long_48k.wav"
    mix_master_audio_48k_wav(
        merged_audio_wav, score_wav, master_wav, music_gain=(0.12 if is_sleep else 0.14)
    )

    long_ass_path = WORK_DIR / "long_captions.ass"
    long_srt_path = WORK_DIR / "long_captions.srt"
    build_long_srt(act_entries, long_srt_path, words_per_cue=10)
    build_long_documentary_ass(
        act_entries, long_ass_path, 1920, 1080, sleep_mode=is_sleep
    )
    ass_escaped = str(long_ass_path.resolve()).replace("\\", "/").replace(":", "\\:")

    final_narrated_path = WORK_DIR / "final_long_narrated.mp4" if is_sleep else WORK_DIR / "final_long.mov"
    final_path = WORK_DIR / "final_long.mp4" if is_sleep else WORK_DIR / "final_long.mov"
    final_preset = "ultrafast" if is_sleep else "veryfast"
    end_fade_v = f",fade=t=out:st={max(1.0, total_duration - 3.0):.2f}:d=3.0" if is_sleep else ""
    codec_match = (
        ["-profile:v", "main", "-level", "4.1", "-video_track_timescale", "24000", "-g", "240"]
        if is_sleep
        else []
    )
    audio_args = (
        ["-c:a", "libmp3lame", "-b:a", "256k", "-ar", "48000", "-ac", "2"]
        if is_sleep
        else ["-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]
    )
    cmd = [
        "ffmpeg", "-y",
        "-i", str(merged_video),
        "-i", str(master_wav),
        "-vf", f"ass='{ass_escaped}'{end_fade_v}",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", *codec_match, "-preset", final_preset, "-crf", str(seg_crf),
        "-pix_fmt", "yuv420p", "-fps_mode", "cfr", "-r", "24",
        *audio_args,
        "-movflags", "+faststart",
        "-shortest",
        str(final_narrated_path),
    ]
    run_ffmpeg(cmd, "final_long_render")
    audit_final_mp4_audio(final_narrated_path, mode=mode)

    if is_sleep:
        timestamps.append(
            f"{format_timestamp(total_duration)} Deep Space Black Screen Ambience (432 Hz & Brown Noise)"
        )
        sleep_tail_sec = max(7800.0, 10860.0 - float(total_duration))
        append_sleep_black_screen_tail(final_narrated_path, final_path, tail_seconds=sleep_tail_sec)
        final_narrated_path.unlink(missing_ok=True)
        total_duration += sleep_tail_sec

    bg_override_path: Optional[Path] = None
    if content.get("thumbnail_bg_file"):
        cand_bg = Path(str(content["thumbnail_bg_file"]))
        if cand_bg.exists() and is_valid_image(cand_bg):
            bg_override_path = cand_bg
    if bg_override_path is None and not is_sleep and blender_engine.is_blender_available():
        try:
            q_low = str(content.get("thumbnail_query", "") + " " + content.get("title", "")).lower()
            th_scene = "blackhole_dive" if ("hole" in q_low or "void" in q_low or "horizon" in q_low) else "scale_showdown"
            bl_thumb_jpg = WORK_DIR / "blender_thumb_bg.jpg"
            blender_engine.render_blender_thumbnail(
                {"scene_type": th_scene},
                bl_thumb_jpg,
                width=1280,
                height=720,
                thumb_angle=("close_dramatic" if th_scene == "blackhole_dive" else "scale_contrast"),
            )
            if bl_thumb_jpg.exists() and is_valid_image(bl_thumb_jpg):
                bg_override_path = bl_thumb_jpg
                print(f"[LONG][BLENDER_3D] Bespoke 3D Cycles thumbnail hazırlandı ({th_scene}).")
        except Exception as bt_err:
            print(f"[LONG][BLENDER_3D] Thumbnail uyarısı (NASA/AI yedeğine geçiliyor): {bt_err}")

    thumb_jpg = create_high_ctr_thumbnail(
        content.get("thumbnail_query", "carina nebula"),
        content.get("thumbnail_text", "DEEP SLEEP" if is_sleep else "SEALED 54 YRS"),
        WORK_DIR / "thumbnail.jpg",
        is_sleep=is_sleep,
        bg_override=bg_override_path,
        badge_override=str(content.get("thumbnail_badge", "")).strip() or None,
    )

    if DRY_RUN:
        PREVIEW_FRAMES_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(thumb_jpg, PREVIEW_FRAMES_DIR / "long_thumbnail.jpg")
        for idx, ts in enumerate([4.0, min(total_duration - 2.0, total_duration * 0.25), min(total_duration - 2.0, total_duration * 0.55)]):
            out_png = PREVIEW_FRAMES_DIR / f"burned_long_{idx}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{max(0.5, ts):.2f}", "-i", str(final_path), "-vframes", "1", str(out_png)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )

    full_description = build_long_description(content, timestamps, history, is_sleep=is_sleep)
    title = content.get("title", "Deep Space Documentary")
    auto_comment = str(
        content.get("engagement_question")
        or "Which cosmic anomaly should we simulate and investigate next? Drop it below."
    ).strip()

    if DRY_RUN:
        print(f"[DRY_RUN] {mode.upper()} render tamamlandı ({total_duration / 60:.1f} dk), YouTube yüklemesi atlandı.")
    else:
        video_id, playlist_added, localized = upload_to_youtube(
            video_path=final_path,
            title=title,
            description=full_description,
            tags=content.get("tags", ["space documentary", "astrophysics", "astronomy", "nasa"]),
            thumbnail_path=thumb_jpg,
            comment_text=auto_comment,
            mode=mode,
            srt_path=long_srt_path,
            contains_synthetic_media=used_ai_visual,
        )
        save_video_history_entry(
            {
                "video_id": video_id,
                "title": title,
                "topic": content.get("topic", title),
                "mode": ("sleep" if is_sleep else "long"),
                "engine_version": "v9_sleep" if is_sleep else ("v14_anthology_doc" if mode == "anthology" else "v14_breaking_doc"),
                "preserve_thumbnail": bool(bg_override_path is not None),
                "niche": "space",
                "voice": used_long_voice,
                "archetype": content.get("archetype", ""),
                "rescue_count": 0,
                "playlist_added": playlist_added,
                "localized": localized,
                "book_reference": content.get("book_reference", ""),
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )
    return content.get("topic", title)


def unlist_youtube_videos(video_ids: list[str], dry_run: bool = False) -> list[str]:
    """Sets specified YouTube videos to unlisted without deleting any history or used_topics records."""
    youtube = get_youtube_service()
    unlisted: list[str] = []
    for vid in video_ids:
        resp = youtube.videos().list(part="status,snippet", id=vid).execute()
        items = resp.get("items") or []
        if not items:
            print(f"[UNLIST] Bulunamadı: {vid}")
            continue
        item = items[0]
        title = str((item.get("snippet") or {}).get("title", "")).strip()
        status = dict(item.get("status") or {})
        current_priv = status.get("privacyStatus", "")
        if current_priv == "unlisted":
            print(f"[UNLIST] Zaten liste dışı: {vid} ({title})")
            unlisted.append(vid)
            continue
        status["privacyStatus"] = "unlisted"
        if dry_run:
            print(f"[DRY_RUN][UNLIST] {vid} ({title}) -> unlisted ({current_priv} -> unlisted)")
            unlisted.append(vid)
        else:
            youtube.videos().update(
                part="status",
                body={"id": vid, "status": status},
            ).execute()
            print(f"[UNLIST] {vid} ({title}) -> unlisted")
            unlisted.append(vid)

    if unlisted and not dry_run and VIDEO_HISTORY_FILE.exists():
        history = load_video_history()
        changed = False
        unlisted_set = set(unlisted)
        for entry in history:
            if entry.get("video_id") in unlisted_set:
                entry["privacyStatus"] = "unlisted"
                changed = True
        if changed:
            VIDEO_HISTORY_FILE.write_text(
                json.dumps(history, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
    return unlisted


def main() -> None:
    try:
        if MODE == "optimize":
            summary = analytics_brain.run_optimization_cycle(dry_run=DRY_RUN)
            print(f"[OPTIMIZE] Tamamlandı: {json.dumps(summary, ensure_ascii=False)}")
            return
        if MODE == "unlist":
            ids = [tok.strip() for tok in re.split(r"[\s,;]+", UNLIST_VIDEO_IDS) if tok.strip()]
            if not ids:
                raise ValueError("UNLIST_VIDEO_IDS is empty.")
            done = unlist_youtube_videos(ids, dry_run=DRY_RUN)
            print(f"[UNLIST] Tamamlandı ({len(done)}/{len(ids)}): {', '.join(done)}")
            return
        if MODE == "repackage":
            repacked = analytics_brain.repackage_videos_from_manifest(
                Path("repackage_manifest.json"), dry_run=DRY_RUN
            )
            print(f"[REPACKAGE] Tamamlandı ({len(repacked)} video).")
            return

        used_topics = load_used_topics()
        history = load_video_history()
        forced_sim = os.environ.get("SIM_TYPE", "").strip().lower() or None
        forced_blender = os.environ.get("BLENDER_SCENE", "").strip().lower() or None
        if MODE == "flagship":
            spec_path = Path("flagship_short.json")
            if not spec_path.exists():
                raise FileNotFoundError("flagship_short.json not found for MODE=flagship.")
            custom_spec = json.loads(spec_path.read_text(encoding="utf-8"))
            new_topic = run_short_pipeline(used_topics, history, custom_spec=custom_spec)
        elif MODE == "flagship_long":
            spec_path = Path("flagship_long.json")
            if not spec_path.exists():
                raise FileNotFoundError("flagship_long.json not found for MODE=flagship_long.")
            custom_spec = json.loads(spec_path.read_text(encoding="utf-8"))
            new_topic = run_long_pipeline(used_topics, history, mode="long", custom_spec=custom_spec)
        elif MODE == "flagship_anthology":
            spec_path = Path("flagship_long.json")
            if not spec_path.exists():
                raise FileNotFoundError("flagship_long.json not found for MODE=flagship_anthology.")
            custom_spec = json.loads(spec_path.read_text(encoding="utf-8"))
            new_topic = run_long_pipeline(used_topics, history, mode="anthology", custom_spec=custom_spec)
        elif MODE == "blender_short":
            new_topic = run_blender_short_pipeline(used_topics, history, forced_scene_type=forced_blender)
        elif MODE == "blender_long":
            new_topic = run_long_pipeline(used_topics, history, mode="long")
        elif MODE == "legacy_short":
            new_topic = run_short_pipeline(used_topics, history)
        elif MODE == "sim_short":
            new_topic = run_sim_short_pipeline(used_topics, history, forced_sim_type=forced_sim)
        elif MODE in {"long", "anthology", "sleep"}:
            new_topic = run_long_pipeline(used_topics, history, mode=MODE)
        else:
            # V15 Quality-First Default: Real 3D Blender CGI whenever Blender is installed!
            if blender_engine.is_blender_available():
                new_topic = run_blender_short_pipeline(used_topics, history, forced_scene_type=forced_blender)
            elif forced_sim:
                new_topic = run_sim_short_pipeline(used_topics, history, forced_sim_type=forced_sim)
            elif len(history) % 3 != 2:
                top_sim = random.choice(["gravity_drop", "vs_showdown", "time_dilation", "scale_zoom"])
                new_topic = run_sim_short_pipeline(used_topics, history, forced_sim_type=top_sim)
            else:
                new_topic = run_short_pipeline(used_topics, history)
        if DRY_RUN:
            print(f"[DRY_RUN] Konu hafızaya eklenmedi: {new_topic}")
        else:
            save_used_topic(new_topic)
            print(f"İşlem tamamlandı. Hafızaya eklenen konu: {new_topic}")
    finally:
        shutil.rmtree(WORK_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
