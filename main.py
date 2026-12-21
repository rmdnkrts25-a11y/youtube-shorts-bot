from __future__ import annotations

import asyncio
import base64
import inspect
import json
import math
import os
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
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageStat

# ==============================================================================
# MIND PARADOX DAILY (V3) — 100% Autonomous High-RPM Psychology & Stoic Engine
# ==============================================================================

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY", "").strip()
FAL_KEY = os.environ.get("FAL_KEY", "").strip()
AMAZON_PARTNER_TAG = os.environ.get("AMAZON_PARTNER_TAG", "").strip()

YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()

MODE = (os.environ.get("MODE") or os.environ.get("VIDEO_MODE") or "short").strip().lower()
DRY_RUN = os.environ.get("DRY_RUN", "false").strip().lower() in {"1", "true", "yes"}

KOKORO_CACHE_DIR = Path(
    os.environ.get("KOKORO_CACHE_DIR", str(Path.home() / ".cache" / "kokoro"))
)

GEMINI_MODELS = [
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
]

# Top-graded documentary narrators from Kokoro-82M (free local CPU inference)
KOKORO_VOICES: list[tuple[str, str]] = [
    ("am_michael", "en-us"),
    ("am_fenrir", "en-us"),
    ("bm_george", "en-gb"),
    ("bm_fable", "en-gb"),
]

# Fallback Edge-TTS voices if Kokoro models are unavailable
EDGE_VOICE_POOL = [
    "en-US-ChristopherNeural",
    "en-US-GuyNeural",
    "en-US-EricNeural",
    "en-US-RogerNeural",
]

SHORT_TITLE_STYLES = [
    "Direct Silent Habit (e.g. 'The Quiet Habit That Weakens Your Mind', 'The 3-Second Trap You Fall Into Daily')",
    "Contrarian Stoic Paradox (e.g. 'Stop Chasing Respect — Do This Instead', 'The Brutal Truth About Being Too Nice')",
    "Second-Person Psychological Hook (e.g. 'Your Brain Is Hiding This From You', 'How People Quietly Lose Control Over You')",
    "Dark Psychology Revelation (e.g. 'The Silent Power Move Nobody Notices', 'This One Mistake Ruins Your Authority')",
]

LONG_TITLE_STYLES = [
    "Carl Jung / Depth Psychology Authority + Pain Point (e.g. 'Carl Jung — Why You Stay Attached to What Hurts You', 'Carl Jung — The Hidden Cost of Being Too Nice')",
    "Stoic Emperor / Roman Authority + Wake-Up Call (e.g. 'Marcus Aurelius — Destroy Your Quiet Weakness', 'Seneca — Why Your Mind Never Feels Satisfied')",
    "Nietzsche / Schopenhauer Paradox + Modern Trap (e.g. 'Nietzsche — Stop Living for People Who Don't See You', 'Schopenhauer — The Brutal Truth About Solitude')",
    "Machiavelli / Dostoevsky / Camus Dark Insight (e.g. 'Dostoevsky — Why Intelligent People Feel Quietly Lost', 'Epictetus — The One Habit That Keeps You Weak', 'Albert Camus — Why Arriving Never Feels Enough')",
]

# Distinct documentary archetypes to pass YouTube's July 2025 "Inauthentic Content" Swap-Test
DOCUMENTARY_ARCHETYPES = [
    {
        "name": "Jungian Shadow & Unconscious Case Analysis",
        "direction": (
            "Frame the documentary as a deep Carl Jung psychological excavation: unconscious shadow patterns, "
            "projection, repressed emotions, and integration into grounded adult wholeness."
        ),
    },
    {
        "name": "Stoic Classical Armor & Philosopher Portrait",
        "direction": (
            "Anchor the essay in ancient Stoic mastery (Marcus Aurelius, Seneca, Epictetus): contrast modern "
            "overstimulation and emotional reactivity with austere, unshakeable inner sovereignty."
        ),
    },
    {
        "name": "Dark Psychology & Manipulation Defense Breakdown",
        "direction": (
            "Examine covert social manipulation, guilt-tripping, silent resentment, or ego traps strictly through "
            "an educational self-defense and psychological boundary-building lens."
        ),
    },
    {
        "name": "Existential Story-Driven Parable",
        "direction": (
            "Weave an intimate narrative arc (inspired by Pursuit of Wonder and Dostoevsky/Nietzsche): trace an "
            "everyday modern human dilemma through philosophical paradoxes into a hauntingly clear transformation."
        ),
    },
]

FALLBACK_ART_QUERIES = [
    "Rembrandt chiaroscuro portrait",
    "Caravaggio dramatic shadow painting",
    "Caspar David Friedrich lone wanderer mist",
    "Francisco Goya dark oil painting",
    "classical Roman marble bust",
    "Turner stormy sea night painting",
    "philosopher candlelight painting",
    "monochrome etching solitude",
]

FALLBACK_BROLL_QUERIES = [
    "rain window night",
    "dark storm clouds",
    "candle flame dark",
    "foggy forest",
    "ocean waves night",
    "clock gears macro",
    "chess pieces dark",
    "hourglass sand",
    "smoke dark",
]

BROLL_TAG_BLACKLIST = {
    "happy", "smile", "smiling", "office", "business", "corporate", "meeting",
    "family", "kids", "child", "baby", "beach", "sunny", "summer", "party",
    "dance", "fitness", "workout", "gym", "food", "cooking", "shopping",
    "wedding", "cartoon", "anime", "comedy", "dog", "cat", "cheerful",
    "bright", "fashion",
}

ROMAN_NUMERALS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]

USED_TOPICS_FILE = Path("used_topics.txt")
VIDEO_HISTORY_FILE = Path("video_history.json")
WORK_DIR = Path(tempfile.mkdtemp(prefix="mind_paradox_"))

_GEMINI_IMAGE_AVAILABLE: Optional[bool] = None
_KOKORO_ENGINE_CACHE: dict[tuple[str, str], Any] = {}


def clean_spoken_script(raw_text: str) -> str:
    """Strips markdown, bracketed stage directions, URLs, and non-spoken formatting."""
    text = re.sub(r"\[[^\]]{1,40}\]", " ", raw_text)
    text = re.sub(r"\((?:pause|beat|music|sfx|whisper|sigh)[^)]*\)", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"https?://\S+", " ", text)
    text = (
        text.replace("**", "")
        .replace("##", "")
        .replace("#", "")
        .replace("*", "")
        .replace("_", " ")
    )
    # Normalize spaces while preserving paragraph breaks
    paragraphs = [
        " ".join(line.split())
        for line in re.split(r"\n\s*\n", text)
        if line.strip()
    ]
    return "\n\n".join(paragraphs).strip()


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
    history = history[-50:]
    VIDEO_HISTORY_FILE.write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def get_latest_long_video(history: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    for item in reversed(history):
        if item.get("mode") in {"long", "deep"} and item.get("video_id"):
            return item
    return None


def build_book_reference_line(book_reference: str) -> str:
    clean_book = book_reference.strip() or "Meditations by Marcus Aurelius"
    if AMAZON_PARTNER_TAG:
        q = urllib.parse.quote_plus(clean_book)
        return (
            f"📖 Recommended Reading: {clean_book} — "
            f"https://www.amazon.com/s?k={q}&tag={urllib.parse.quote_plus(AMAZON_PARTNER_TAG)}"
        )
    return f"📖 Primary Philosophical Reference: {clean_book}"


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
                response = requests.post(url, json=payload, timeout=120)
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
                wait_sec = attempt * 10
                print(f"JSON yanıt uyarısı ({model} - Deneme {attempt}/3): {err}")
                time.sleep(wait_sec)

    raise last_err if last_err else RuntimeError("Gemini JSON request failed.")


def call_gemini_text(
    prompt: str, min_words: int = 150, max_tokens: int = 8192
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
                response = requests.post(url, json=payload, timeout=120)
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
                wait_sec = attempt * 10
                print(f"Metin yanıt uyarısı ({model} - Deneme {attempt}/3): {err}")
                time.sleep(wait_sec)

    raise last_err if last_err else RuntimeError("Gemini text request failed.")


def generate_short_content(
    used_topics: list[str], companion_long: Optional[dict[str, Any]] = None
) -> dict[str, Any]:
    recent_ban = ", ".join(used_topics[-60:]) if used_topics else "None yet"
    title_style = random.choice(SHORT_TITLE_STYLES)
    companion_hint = ""
    if companion_long and companion_long.get("topic"):
        companion_hint = (
            f"\nOPTIONAL COMPANION SYNERGY: The channel's latest full documentary explores "
            f"'{companion_long['topic']}' (titled '{companion_long.get('title', '')}'). "
            f"You may craft a sharp, fresh companion psychological hook that complements that theme without repeating any used topic."
        )

    prompt = f"""
You are an elite viral YouTube Shorts scriptwriter for the English channel "MIND PARADOX DAILY"
(dark psychology, stoicism, cognitive biases, silent human habits, mental traps for adults 25-54).
{companion_hint}

STRICT RULES FOR VIRAL RETENTION & HIGH-RPM AUDIENCE:
1. Length: STRICTLY 68 to 82 words total (targets 25-30 seconds).
2. Immediate Opening Hook (First 8-10 Words): Start IMMEDIATELY with a razor-sharp personal shock or paradox. NO greetings, NO channel intros, NO academic definitions.
3. Seamless Loop: The VERY LAST clause must grammatically and logically flow straight into the VERY FIRST word so viewers watch a second loop without realizing the video restarted.
4. Visuals: Provide:
   - "hook_banner": 2 to 4 UPPERCASE punchy words for the opening 2.2s visual hook (e.g. "STOP BEING TOO NICE", "THE SILENT TRAP")
   - "art_queries": EXACTLY 9 classical fine-art / dramatic painting / marble sculpture search queries (2-4 words, e.g. "Rembrandt dark portrait", "Goya dark painting", "Roman marble bust", "stormy sea oil painting")
   - "broll_queries": EXACTLY 5 concrete dark physical atmosphere video queries (2-3 words ONLY from physical atmospheric subjects like "rain window night", "candle flame dark", "foggy forest", "dark storm clouds", "clock gears macro", "ocean waves night")
5. Keywords: List 10-14 impactful single words that actually appear in the script.
6. Title Style: Use this style (DO NOT include #shorts in the title; under 58 characters):
   {title_style}
7. Plain spoken English ONLY in "script". No markdown, no asterisks, no emojis, no stage directions.
8. Never repeat these previously used topics: [{recent_ban}]

Return STRICT JSON with this exact schema:
{{
  "topic": "Short internal topic name",
  "title": "Compelling Shorts title under 58 chars without #shorts",
  "hook_banner": "THREE WORDS MAX",
  "description": "2-sentence intriguing description without spoilers.",
  "engagement_question": "One sharp reflective question for the comments section.",
  "tags": ["psychology", "dark psychology", "stoicism", "mindset", "human behavior", "shorts"],
  "script": "Full 68-82 word narration script with seamless loop structure.",
  "highlight_words": ["word1", "word2", "word3"],
  "art_queries": ["Rembrandt dark portrait", "Caspar David Friedrich mist", "Caravaggio shadow painting", "Roman marble bust", "Goya night painting", "Turner storm sea", "philosopher candlelight painting", "antique hourglass painting", "solitary shadow figure"],
  "broll_queries": ["rain window night", "candle flame dark", "foggy forest", "dark storm clouds", "clock gears macro"]
}}
"""
    res: dict[str, Any] = {}
    for attempt in range(1, 3):
        res = call_gemini_json(prompt, max_tokens=8192)
        cleaned_script = clean_spoken_script(str(res.get("script", ""))).replace("\n", " ")
        words = cleaned_script.split()
        if len(words) > 95:
            # Trim cleanly at the last sentence boundary <= 90 words
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned_script) if s.strip()]
            kept: list[str] = []
            count = 0
            for sent in sentences:
                sw = len(sent.split())
                if kept and count + sw > 90:
                    break
                kept.append(sent)
                count += sw
            cleaned_script = " ".join(kept) if kept else " ".join(words[:85])
            words = cleaned_script.split()
        res["script"] = cleaned_script
        if len(words) >= 45 or attempt == 2:
            break
        print(f"[SHORT] Senaryo çok kısa ({len(words)} kelime), yeniden üretiliyor...")

    raw_title = res.get("title", "The Quiet Mind Trap")
    res["title"] = (
        re.sub(r"\s*#shorts\b", "", raw_title, flags=re.IGNORECASE).strip()
        or "The Quiet Mind Trap"
    )
    return res


def generate_long_content(
    used_topics: list[str],
    mode: str = "long",
    history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    recent_ban = ", ".join(used_topics[-60:]) if used_topics else "None yet"
    companion_hints = (
        ", ".join(used_topics[-10:])
        if used_topics
        else "emotional exhaustion, mental loops, inner peace"
    )
    recent_titles = [
        str(item.get("title", "")).strip()
        for item in (history or [])[-5:]
        if item.get("title")
    ]
    recent_titles_str = " | ".join(recent_titles) if recent_titles else "None yet"
    title_style = random.choice(LONG_TITLE_STYLES)
    archetype = random.choice(DOCUMENTARY_ARCHETYPES)

    if mode == "deep":
        num_acts = 8
        scenes_per_act = 5
        words_range = "365 and 420"
        target_minutes = "21-26"
    else:
        num_acts = 6
        scenes_per_act = 6
        words_range = "345 and 395"
        target_minutes = "14-17"

    total_scenes = num_acts * scenes_per_act

    blueprint_prompt = f"""
You are the lead documentary producer for "MIND PARADOX DAILY", a prestigious English psychology & stoic philosophy channel for adults aged 25-54 (comparable in craft to Einzelganger, Academy of Ideas, and Pursuit of Wonder).

ARCHETYPE FOR THIS EPISODE (follow strictly so every video feels structurally distinct):
{archetype['name']} — {archetype['direction']}

Previously covered topics (DO NOT repeat): [{recent_ban}]
Recent channel themes (inspiration for deep companion essays): [{companion_hints}]
Recent documentary titles (DO NOT repeat the same opening phrase or the exact same philosopher from the most recent title): [{recent_titles_str}]

Select ONE deeply relatable adult psychological struggle (ambition burnout, quiet resentment, emotional exhaustion, self-sabotage, control loops, fear of stillness, social masks) for a {target_minutes} minute documentary.

CRITICAL CTR & RETENTION RULES:
1. MANDATORY AUTHORITY TITLE (under 62 chars, NO academic jargon): Anchor the title directly to ONE recognizable thinker (Carl Jung, Nietzsche, Marcus Aurelius, Seneca, Schopenhauer, Dostoevsky, Machiavelli, Epictetus, or Albert Camus) paired with a raw modern pain point, following this style: {title_style}. Format like "Thinker — Sharp Emotional Promise". NEVER repeat the opening words of recent titles!
2. Thumbnail Hook: "thumbnail_text" MUST be 1 to 2 MASSIVE uppercase words (MAX 13 characters total, e.g. "NEVER ENOUGH", "SILENT CAGE", "SHADOW SELF", "LET GO") that COMPLEMENT the title instead of repeating words from it.
3. Thumbnail Visual: "thumbnail_query" must describe ONE bright, dramatic, high-contrast classical portrait, human face, or marble sculpture (e.g. "Rembrandt dramatic portrait", "Caravaggio portrait", "classical Roman marble bust", "Renaissance portrait face"). Avoid empty dark landscapes!
4. Book Citation: Include "book_reference" naming ONE classic philosophical/psychological book that genuinely anchors this topic (e.g. "Meditations by Marcus Aurelius", "Man and His Symbols by Carl Jung", "Letters from a Stoic by Seneca").
5. Exactly {num_acts} Acts: Each act MUST have:
   - "chapter_title": Compelling chapter title
   - "focus": Clear narrative purpose
   - "philosopher_quote": Optional 8-18 word profound quote from a real thinker (or "" if none fits this act; provide quotes on 2-3 key acts, NOT all acts)
   - "art_queries": {scenes_per_act - 2} classical fine-art / oil painting / marble sculpture queries (e.g. "Caravaggio dramatic painting", "Goya Saturn oil painting", "Caspar David Friedrich sea fog", "Rembrandt philosopher dark")
   - "broll_queries": 2 concrete dark physical atmosphere motion queries (ONLY from dark physical imagery like "rain window night", "candle flame dark", "dark storm clouds", "foggy forest", "ocean waves night", "clock gears macro")
   ({scenes_per_act} scenes per act = {total_scenes} total scenes).

Return STRICT JSON with this exact schema:
{{
  "topic": "Short internal topic name",
  "title": "Compelling documentary title under 62 chars",
  "thumbnail_text": "TWO WORDS MAX",
  "thumbnail_query": "Rembrandt chiaroscuro dark portrait",
  "book_reference": "Meditations by Marcus Aurelius",
  "description_intro": "2-3 compelling sentences explaining the core emotional shift.",
  "engagement_question": "Deep, personal reflection question for the comments.",
  "tags": ["psychology documentary", "stoicism", "dark psychology", "carl jung", "self mastery", "philosophy"],
  "acts": [
    {{
      "chapter_title": "The Quiet Trap",
      "focus": "Intimate opening scene + explicit open loop promising what shifts by the end.",
      "philosopher_quote": "",
      "art_queries": ["Rembrandt chiaroscuro portrait", "Caspar David Friedrich mist", "classical marble bust", "Goya night painting"],
      "broll_queries": ["rain window night", "candle flame dark"]
    }}
  ]
}}
"""
    blueprint = call_gemini_json(blueprint_prompt, max_tokens=8192)
    acts = blueprint.get("acts", [])
    if not acts or len(acts) < 4:
        raise ValueError(f"Gemini long-form blueprint missing sufficient acts: {blueprint}")

    print(
        f"[{mode.upper()}] Konu: {blueprint.get('topic')} | Arketip: {archetype['name']} | Başlık: {blueprint.get('title')} ({len(acts)} bölüm)"
    )

    enriched_acts: list[dict[str, Any]] = []
    total_acts = len(acts)
    for idx, act in enumerate(acts):
        ch_title = act.get("chapter_title", f"Part {idx + 1}")
        ch_focus = act.get("focus", "Deep psychological insight and human behavior.")
        quote = str(act.get("philosopher_quote", "")).strip()

        if idx == 0:
            pacing_rule = (
                "CRITICAL ACT 1 RULE (FIRST 60 SECONDS): Do NOT open with dry definitions or textbook history. "
                "Drop the viewer straight into an intimate, vivid second-person ('you') daily moment they instantly recognize, "
                "and open a compelling curiosity loop promising how the final act will rewire this pattern."
            )
        elif idx < total_acts - 1:
            pacing_rule = (
                "PATTERN-INTERRUPT RE-HOOK RULE: Open this act with a sharp counter-intuitive question or surprising paradox "
                "so viewers stay hooked past the early drop-off zone. Weave Stoic/Jungian insight or real psychological findings "
                "into concrete everyday adult life."
            )
        else:
            pacing_rule = (
                "FINAL ACT RULE: Synthesize everything into a practical 3-step Stoic/Jungian mental shift the viewer can apply tonight, "
                "close with a hauntingly memorable final line, and include one subtle invitation to watch the linked documentary below."
            )

        quote_instruction = (
            f'Include or naturally illuminate this idea in the narration: "{quote}".'
            if quote
            else ""
        )

        act_prompt = f"""
You are narrating Act {idx + 1} of {total_acts} of a {target_minutes} minute YouTube documentary titled "{blueprint.get('title', 'The Quiet Mind Trap')}".
Episode Archetype: {archetype['name']}

Current Chapter: {ch_title}
Chapter Focus: {ch_focus}
{pacing_rule}
{quote_instruction}

Write between {words_range} words of calm, hypnotic, emotionally resonant spoken English narration.
Strict Rules:
- Output ONLY spoken narration paragraphs. NO titles, NO headers, NO "Act 1", NO bullet points, NO stage directions.
- Plain spoken English ONLY. No asterisks, no markdown, no emojis.
- Write rhythmic, varied sentences (mix short punchy observations with reflective passages) so neural TTS breathes naturally.
- Target intelligent adults (25-54).
"""
        narration = call_gemini_text(act_prompt, min_words=230, max_tokens=8192)
        art_qs = list(act.get("art_queries", []))
        broll_qs = list(act.get("broll_queries", []))
        enriched_acts.append(
            {
                "chapter_title": ch_title,
                "focus": ch_focus,
                "philosopher_quote": quote,
                "narration": narration,
                "art_queries": art_qs if art_qs else FALLBACK_ART_QUERIES[:4],
                "broll_queries": broll_qs if broll_qs else FALLBACK_BROLL_QUERIES[:2],
            }
        )

    blueprint["acts"] = enriched_acts
    total_words = sum(len(a["narration"].split()) for a in enriched_acts)
    print(f"[{mode.upper()}] Belgesel senaryosu tamamlandı: Toplam {total_words} kelime.")
    return blueprint


def split_into_goldilocks_chunks(
    text: str,
    target_min_words: int = 22,
    target_max_words: int = 45,
    base_pause: float = 0.34,
    dramatic_pause: float = 0.62,
    final_pause: float = 0.25,
) -> list[tuple[str, float]]:
    """Splits narration into 100-200 token Goldilocks chunks with tuned pause durations."""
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
    is_long: bool,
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

    if is_long:
        chunks = split_into_goldilocks_chunks(
            text, target_min_words=22, target_max_words=45,
            base_pause=0.34, dramatic_pause=0.62, final_pause=0.25,
        )
    else:
        chunks = split_into_goldilocks_chunks(
            text, target_min_words=14, target_max_words=28,
            base_pause=0.16, dramatic_pause=0.28, final_pause=0.12,
        )
    if not chunks:
        raise ValueError("Empty narration text for Kokoro TTS.")

    extra_kwargs: dict[str, Any] = {}
    try:
        create_params = inspect.signature(kokoro.create).parameters
        if "sentence_pause" in create_params:
            extra_kwargs["sentence_pause"] = 0.20 if is_long else 0.12
        if "clause_pause" in create_params:
            extra_kwargs["clause_pause"] = 0.08 if is_long else 0.05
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


def synthesize_narration(
    text: str,
    kokoro_voice: tuple[str, str],
    edge_voice: str,
    is_long: bool,
    output_wav: Path,
) -> tuple[list[dict[str, Any]], float]:
    """Primary: free local Kokoro-ONNX (8.5/10 realism). Fallback: Edge-TTS."""
    speed = 0.95 if is_long else 1.06
    try:
        wb, dur = synthesize_speech_kokoro(
            text, kokoro_voice[0], kokoro_voice[1], speed, output_wav, is_long
        )
        return wb, dur
    except Exception as err:
        print(f"Kokoro-ONNX kullanılamadı ({err}), Edge-TTS yedeğine geçiliyor...")
        rate = "-2%" if is_long else "+8%"
        return synthesize_speech_edge_fallback(text, edge_voice, rate, output_wav)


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


def is_valid_video(path: Path) -> bool:
    try:
        return path.exists() and path.stat().st_size > 20_000 and get_media_duration(path) > 0.5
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


def is_moody_editorial_image(
    path: Path, min_width: int = 600, min_luma: float = 0.0
) -> bool:
    """Validates image dimensions and rejects bright white museum borders, washed-out photos, or pitch-black frames."""
    if not is_valid_image(path):
        return False
    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            if w < min_width or h < 360:
                return False
            gray = rgb.convert("L")
            overall_luma = ImageStat.Stat(gray).mean[0]
            if overall_luma > 185.0 or overall_luma < min_luma:
                return False

            # Check 6% outer border luminance to catch museum catalog scans on white backgrounds
            bx = max(4, int(w * 0.06))
            by = max(4, int(h * 0.06))
            strips = [
                gray.crop((0, 0, w, by)),
                gray.crop((0, h - by, w, h)),
                gray.crop((0, 0, bx, h)),
                gray.crop((w - bx, 0, w, h)),
            ]
            border_luma = sum(ImageStat.Stat(s).mean[0] for s in strips) / 4.0
            if border_luma > 215.0:
                return False
        return True
    except Exception:
        return False


def is_thumbnail_worthy_image(path: Path) -> bool:
    """Ensures thumbnails have balanced mid-tone visibility (rejects pitch-black canvases)."""
    return is_moody_editorial_image(path, min_width=600, min_luma=38.0)


def is_safe_atmospheric_tags(tags_str: str) -> bool:
    tokens = {
        tok.strip().lower()
        for tok in re.split(r"[,;\s]+", tags_str or "")
        if tok.strip()
    }
    return not bool(tokens & BROLL_TAG_BLACKLIST)


def is_dark_video_clip(path: Path) -> bool:
    if not is_valid_video(path):
        return False
    sample_jpg = path.with_suffix(".probe.jpg")
    try:
        run_ffmpeg(
            [
                "ffmpeg", "-y",
                "-ss", "0.5",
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
        return luma <= 158.0
    except Exception:
        return False
    finally:
        sample_jpg.unlink(missing_ok=True)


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
    m = total // 60
    s = total % 60
    return f"{m:02d}:{s:02d}"


def sanitize_ass_text(text: str) -> str:
    return (
        text.replace("{", "")
        .replace("}", "")
        .replace("\r", " ")
        .replace("\n", " ")
        .strip()
    )


def build_shorts_kinetic_ass(
    boundaries: list[dict[str, Any]],
    highlight_words: list[str],
    output_ass: Path,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    hook_banner: str = "",
) -> None:
    """Builds Frame-0 HookBanner + 2-3 word kinetic scale-pop karaoke .ass captions avoiding Shorts UI."""
    _ = {re.sub(r"[^a-z]", "", w.lower()) for w in highlight_words if w}

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,82,&H00FFFFFF,&H0000D7FF,&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,6,3,5,80,150,380,1
Style: HookBanner,DejaVu Sans,68,&H0000D7FF,&H00FFFFFF,&H00000000,&HC0000000,-1,0,0,0,100,100,2,0,1,7,3,8,90,140,240,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    clean_banner = sanitize_ass_text(hook_banner).upper()
    if clean_banner:
        banner_words = clean_banner.split()[:5]
        lines.append(
            "Dialogue: 1,0:00:00.00,0:00:02.30,HookBanner,,0,0,0,,"
            + r"{\fad(0,250)}"
            + " ".join(banner_words)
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
                    tokens.append(
                        r"{\fscx112\fscy112\c&H0000D7FF&}"
                        + word_txt
                        + r"{\fscx100\fscy100\c&H00FFFFFF&}"
                    )
                else:
                    tokens.append(word_txt)

            caption_text = " ".join(tokens)
            lines.append(
                f"Dialogue: 0,{format_ass_time(w_start)},{format_ass_time(w_end)},Default,,0,0,0,,{caption_text}\n"
            )

    output_ass.write_text("".join(lines), encoding="utf-8")


def build_long_documentary_ass(
    act_entries: list[tuple[str, float, float, list[dict[str, Any]], str]],
    output_ass: Path,
    play_res_x: int = 1920,
    play_res_y: int = 1080,
) -> None:
    """Combines bottom-center LongSub, ChapterCard banners, and centered philosopher QuoteCard overlays."""
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: LongSub,DejaVu Sans,42,&H00F2F4F8,&H0000D7FF,&H00000000,&H80000000,-1,0,0,0,100,100,0.5,0,1,2.5,1.5,2,140,140,52,1
Style: ChapterCard,DejaVu Sans,44,&H0000D7FF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,2,0,1,3.5,2,8,120,120,68,1
Style: QuoteCard,DejaVu Serif,50,&H00EAE6DC,&H0000D7FF,&H00000000,&HA0000000,0,-1,0,0,100,100,1,0,1,3,2,5,220,220,180,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    for act_idx, (chapter_title, offset, act_dur, boundaries, quote) in enumerate(act_entries):
        roman = ROMAN_NUMERALS[act_idx] if act_idx < len(ROMAN_NUMERALS) else str(act_idx + 1)
        clean_title = sanitize_ass_text(chapter_title).upper()
        card_start = offset + 0.35
        card_end = min(offset + act_dur, card_start + 4.3)
        if card_end > card_start + 0.5:
            card_text = r"{\fad(450,650)}" + f"PART {roman}  •  {clean_title}"
            lines.append(
                f"Dialogue: 1,{format_ass_time(card_start)},{format_ass_time(card_end)},ChapterCard,,0,0,0,,{card_text}\n"
            )

        clean_quote = sanitize_ass_text(quote)
        if clean_quote and act_dur > 18.0:
            q_start = offset + min(act_dur * 0.48, max(7.0, act_dur - 8.5))
            q_end = min(offset + act_dur - 1.0, q_start + 5.8)
            if q_end > q_start + 1.5:
                q_display = f'"{clean_quote}"' if not clean_quote.startswith('"') else clean_quote
                lines.append(
                    f"Dialogue: 2,{format_ass_time(q_start)},{format_ass_time(q_end)},QuoteCard,,0,0,0,,"
                    + r"{\fad(500,600)}"
                    + f"{q_display}\n"
                )

        i = 0
        n = len(boundaries)
        while i < n:
            chunk = boundaries[i : i + 8]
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


def _download_file(url: str, dest: Path, timeout: int = 45) -> bool:
    headers = {"User-Agent": "MindParadoxBot/1.0 (https://github.com/rmdnkrts25-a11y/youtube-shorts-bot)"}
    with requests.get(url, headers=headers, stream=True, timeout=timeout) as r:
        r.raise_for_status()
        with dest.open("wb") as f:
            shutil.copyfileobj(r.raw, f)
    return dest.exists()


def _extract_gemini_image_bytes(data: dict[str, Any]) -> Optional[bytes]:
    out_img = data.get("output_image")
    if isinstance(out_img, dict) and out_img.get("data"):
        return base64.b64decode(out_img["data"])
    for item in data.get("outputs", []):
        if isinstance(item, dict) and item.get("type") == "image" and item.get("data"):
            return base64.b64decode(item["data"])
    return None


def generate_ai_image_tier1(prompt_text: str, index: int, vertical: bool) -> Optional[Path]:
    """Tier 1: Optional FAL FLUX Schnell or cached-probe Gemini Image API (zero wasted retries)."""
    global _GEMINI_IMAGE_AVAILABLE

    if FAL_KEY:
        try:
            resp = requests.post(
                "https://fal.run/fal-ai/flux/schnell",
                headers={"Authorization": f"Key {FAL_KEY}", "Content-Type": "application/json"},
                json={
                    "prompt": f"dark chiaroscuro classical oil painting, {prompt_text}, stoic atmosphere, moody shadow, no text",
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
        try:
            aspect_hint = "vertical 9:16 portrait" if vertical else "cinematic 16:9 widescreen"
            resp = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={
                    "x-goog-api-key": GEMINI_API_KEY,
                    "Content-Type": "application/json",
                    "Api-Revision": "2026-05-20",
                },
                json={
                    "model": "gemini-2.5-flash-image",
                    "input": [
                        {
                            "type": "text",
                            "text": (
                                f"Create a {aspect_hint} moody chiaroscuro dark fine-art painting depicting: "
                                f"{prompt_text}. Deep charcoal shadows, warm muted gold rim lighting, no text or letters."
                            ),
                        }
                    ],
                },
                timeout=45,
            )
            if resp.status_code in {400, 401, 403, 404, 429}:
                _GEMINI_IMAGE_AVAILABLE = False
                return None
            resp.raise_for_status()
            img_bytes = _extract_gemini_image_bytes(resp.json())
            if img_bytes:
                out_p = WORK_DIR / f"gemini_art_{index}.png"
                out_p.write_bytes(img_bytes)
                if is_valid_image(out_p):
                    _GEMINI_IMAGE_AVAILABLE = True
                    return out_p
            _GEMINI_IMAGE_AVAILABLE = False
        except Exception:
            _GEMINI_IMAGE_AVAILABLE = False

    return None


def download_classical_art_image(
    query: str,
    index: int,
    seen_ids: set[str],
    validator: Optional[Any] = None,
) -> Optional[Path]:
    """Tier 2: Verified $0 CC0 Classical Fine Art from Cleveland Museum of Art & Met v1.1."""
    check_fn = validator or is_moody_editorial_image
    # 1. Cleveland Museum of Art Open Access CC0 Paintings
    try:
        resp = requests.get(
            "https://openaccess-api.clevelandart.org/api/artworks/",
            params={"q": query, "cc0": 1, "has_image": 1, "type": "Painting", "limit": 10},
            timeout=20,
        )
        if resp.ok:
            items = resp.json().get("data", [])
            random.shuffle(items)
            for item in items:
                aid = f"cma_{item.get('id')}"
                if aid in seen_ids:
                    continue
                img_url = (item.get("images") or {}).get("web", {}).get("url")
                if img_url:
                    out_p = WORK_DIR / f"cma_{index}.jpg"
                    if _download_file(img_url, out_p, timeout=30) and check_fn(out_p):
                        seen_ids.add(aid)
                        return out_p
    except Exception as err:
        print(f"CMA CC0 sanat uyarısı ({query}): {err}")

    # 2. Metropolitan Museum of Art v1.1 Public Domain Paintings
    try:
        resp = requests.get(
            "https://collectionapi.metmuseum.org/public/collection/v1.1/search",
            params={"hasImages": "true", "isPublicDomain": "true", "medium": "Paintings", "q": query},
            timeout=20,
        )
        if resp.ok:
            obj_ids = resp.json().get("objectIDs") or []
            random.shuffle(obj_ids)
            for oid in obj_ids[:8]:
                mid = f"met_{oid}"
                if mid in seen_ids:
                    continue
                obj_r = requests.get(
                    f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{oid}",
                    timeout=15,
                )
                if not obj_r.ok:
                    continue
                obj = obj_r.json()
                img_url = obj.get("primaryImageSmall") or obj.get("primaryImage")
                if img_url:
                    out_p = WORK_DIR / f"met_{index}.jpg"
                    if _download_file(img_url, out_p, timeout=30) and check_fn(out_p):
                        seen_ids.add(mid)
                        return out_p
    except Exception as err:
        print(f"Met CC0 sanat uyarısı ({query}): {err}")

    return None


def download_atmospheric_broll(
    query: str, index: int, vertical: bool, seen_ids: set[str]
) -> Optional[Path]:
    """Tier 3: Strictly tag-filtered and luminance-checked dark atmospheric B-roll video."""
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
                        if _download_file(candidate["url"], out_p, timeout=60) and is_dark_video_clip(out_p):
                            seen_ids.add(hid)
                            return out_p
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
                        if _download_file(mp4s[0]["link"], out_p, timeout=60) and is_dark_video_clip(out_p):
                            seen_ids.add(hid)
                            return out_p
        except Exception as err:
            print(f"Pexels B-roll uyarısı ({query}): {err}")

    return None


def create_fallback_dark_image(index: int, width: int, height: int) -> Path:
    """Tier 4: Chiaroscuro radial warm-amber spotlight canvas with organic grain."""
    img = Image.new("RGB", (width, height), (8, 9, 13))
    draw = ImageDraw.Draw(img)
    cx, cy = width // 2, int(height * 0.44)
    max_r = int((width ** 2 + height ** 2) ** 0.5 / 2)
    steps = 45
    for s in range(steps, 0, -1):
        ratio = s / steps
        r = int(max_r * ratio)
        glow = max(0.0, (1 - ratio) ** 1.7)
        red = int(10 + 34 * glow)
        green = int(10 + 26 * glow)
        blue = int(14 + 18 * glow)
        draw.ellipse([(cx - r, cy - r), (cx + r, cy + r)], fill=(red, green, blue))
    out_path = WORK_DIR / f"fallback_{index}.png"
    img.save(out_path)
    return out_path


def resolve_scene_media(
    art_query: str,
    broll_query: str,
    scene_idx: int,
    vertical: bool,
    seen_ids: set[str],
    prefer_broll_override: Optional[bool] = None,
) -> Path:
    """Alternates Classical Fine Art / AI Art with dark atmospheric motion B-roll."""
    prefer_broll = (
        prefer_broll_override if prefer_broll_override is not None else (scene_idx % 3 == 2)
    )

    if prefer_broll:
        broll = download_atmospheric_broll(broll_query, scene_idx, vertical, seen_ids)
        if broll:
            return broll

    ai_art = generate_ai_image_tier1(art_query, scene_idx, vertical)
    if ai_art:
        return ai_art

    fine_art = download_classical_art_image(art_query, scene_idx, seen_ids)
    if fine_art:
        return fine_art

    if not prefer_broll:
        broll = download_atmospheric_broll(broll_query, scene_idx, vertical, seen_ids)
        if broll:
            return broll

    # Try safe fallback fine-art queries before procedural chiaroscuro canvas
    for fb_idx in range(2):
        fb_q = FALLBACK_ART_QUERIES[(scene_idx + fb_idx) % len(FALLBACK_ART_QUERIES)]
        fine_fb = download_classical_art_image(fb_q, 1000 + scene_idx * 10 + fb_idx, seen_ids)
        if fine_fb:
            return fine_fb

    w, h = (1080, 1920) if vertical else (1920, 1080)
    return create_fallback_dark_image(scene_idx, w, h)


def _fit_cover_image(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    src_w, src_h = img.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w, new_h = int(round(src_w * scale)), int(round(src_h * scale))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _prepare_overscan_image(media_path: Path, width: int, height: int) -> Path:
    over_w = int(round(width * 1.16))
    over_h = int(round(height * 1.16))
    if over_w % 2:
        over_w += 1
    if over_h % 2:
        over_h += 1
    out_p = WORK_DIR / f"over_{media_path.stem}.jpg"
    with Image.open(media_path) as img:
        fitted = _fit_cover_image(img.convert("RGB"), over_w, over_h)
        fitted.save(out_p, "JPEG", quality=92)
    return out_p


def camera_crop_expression(
    width: int, height: int, duration: float, scene_index: int
) -> tuple[str, str]:
    """Returns linear, wobble-free Ken Burns crop X/Y expressions rotating across 5 glides."""
    d = max(0.5, duration)
    mode = scene_index % 5
    if mode == 0:  # Slow push left-to-right
        return (f"(iw-{width})*(t/{d:.3f})", f"(ih-{height})/2")
    if mode == 1:  # Slow push right-to-left
        return (f"(iw-{width})*(1-t/{d:.3f})", f"(ih-{height})/2")
    if mode == 2:  # Slow tilt top-to-bottom
        return (f"(iw-{width})/2", f"(ih-{height})*(t/{d:.3f})")
    if mode == 3:  # Slow reveal bottom-to-top
        return (f"(iw-{width})/2", f"(ih-{height})*(1-t/{d:.3f})")
    # Diagonal drift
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
    brightness: float = -0.05,
) -> None:
    """Renders normalized scene with 5-mode linear Ken Burns glides and subtle 35mm cinema grain."""
    is_image = media_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    fade_filters = ""
    if fade_duration > 0.0 and duration > fade_duration * 2.2:
        fade_out_st = max(0.05, duration - fade_duration)
        fade_filters = (
            f",fade=t=in:st=0:d={fade_duration:.2f},"
            f"fade=t=out:st={fade_out_st:.2f}:d={fade_duration:.2f}"
        )

    if is_image:
        overscan_p = _prepare_overscan_image(media_path, width, height)
        x_expr, y_expr = camera_crop_expression(width, height, duration, scene_index)
        vf = (
            f"crop={width}:{height}:'{x_expr}':'{y_expr}',"
            f"eq=contrast={contrast:.2f}:brightness={brightness:.2f}:saturation={saturation:.2f},"
            f"noise=alls=4:allf=t+u,"
            f"vignette=PI/4{fade_filters},fps={fps},format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1",
            "-i", str(overscan_p),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-r", str(fps),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-an",
            str(output_mp4),
        ]
    else:
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},"
            f"eq=contrast={contrast:.2f}:brightness={brightness:.2f}:saturation={saturation:.2f},"
            f"noise=alls=3:allf=t+u,"
            f"vignette=PI/4{fade_filters},fps={fps},format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-i", str(media_path),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-r", str(fps),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-an",
            str(output_mp4),
        ]

    run_ffmpeg(cmd, f"render_scene_{output_mp4.name}")


def compose_cinematic_score_wav(
    duration: float,
    output_wav: Path,
    chapter_offsets: Optional[list[float]] = None,
    fade_out_duration: float = 2.0,
    hook_impact: bool = False,
    cut_offsets: Optional[list[float]] = None,
) -> None:
    """Synthesizes an original stereo neoclassical dark-ambient score + chapter/hook SFX (100% Content-ID immune)."""
    try:
        import numpy as np
    except ImportError:
        # Pure FFmpeg fallback if numpy unavailable
        base_f = random.uniform(55.0, 66.0)
        fade_st = max(0.0, duration - fade_out_duration)
        expr = (
            f"(0.12*sin(2*PI*{base_f:.2f}*t)+0.08*sin(2*PI*{base_f*1.5:.2f}*t))"
            f"*(0.85+0.15*sin(2*PI*0.07*t))"
        )
        run_ffmpeg(
            [
                "ffmpeg", "-y", "-f", "lavfi",
                "-i", f"aevalsrc='{expr}':s=44100:c=stereo:d={duration:.2f}",
                "-af", f"lowpass=f=240,afade=t=in:st=0:d=1.5,afade=t=out:st={fade_st:.2f}:d={fade_out_duration:.2f},volume=0.07",
                "-t", f"{duration:.2f}",
                str(output_wav),
            ],
            "compose_score_fallback",
        )
        return

    sr = 44100
    n_samples = max(sr, int(round(duration * sr)))
    t = np.arange(n_samples, dtype=np.float32) / float(sr)

    # Minor neoclassical progressions (frequencies in Hz)
    progressions = [
        [(146.83, 174.61, 220.00), (116.54, 146.83, 174.61), (98.00, 116.54, 146.83), (110.00, 146.83, 164.81)],  # Dm
        [(130.81, 155.56, 196.00), (103.83, 130.81, 155.56), (116.54, 146.83, 174.61), (98.00, 123.47, 146.83)],  # Cm
        [(110.00, 130.81, 164.81), (87.31, 110.00, 130.81), (98.00, 123.47, 146.83), (82.41, 110.00, 123.47)],    # Am
        [(123.47, 146.83, 185.00), (98.00, 123.47, 146.83), (110.00, 138.59, 164.81), (92.50, 116.54, 138.59)],   # Bm
    ]
    prog = random.choice(progressions)
    chord_len = 15.0
    fade_len = 2.5

    pad_l = np.zeros(n_samples, dtype=np.float32)
    pad_r = np.zeros(n_samples, dtype=np.float32)

    num_chords = int(math.ceil(duration / chord_len)) + 1
    for c_idx in range(num_chords):
        c_start_s = c_idx * chord_len
        c_end_s = min(duration, c_start_s + chord_len + fade_len)
        s0 = max(0, int(c_start_s * sr))
        s1 = min(n_samples, int(c_end_s * sr))
        if s1 <= s0:
            continue
        seg_t = t[s0:s1] - c_start_s
        seg_dur = (s1 - s0) / float(sr)

        env = np.ones_like(seg_t)
        fade_n = min(int(fade_len * sr), len(env) // 2)
        if fade_n > 0:
            env[:fade_n] = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
            env[-fade_n:] = np.linspace(1.0, 0.0, fade_n, dtype=np.float32)

        f1, f2, f3 = prog[c_idx % len(prog)]
        # Warm cello/string pad with gentle stereo chorus detune
        w_l = (
            0.40 * np.sin(2.0 * np.pi * (f1 * 0.5) * seg_t)
            + 0.25 * np.sin(2.0 * np.pi * f1 * seg_t)
            + 0.20 * np.sin(2.0 * np.pi * (f2 * 1.002) * seg_t)
            + 0.15 * np.sin(2.0 * np.pi * (f3 * 0.998) * seg_t)
        )
        w_r = (
            0.40 * np.sin(2.0 * np.pi * (f1 * 0.501) * seg_t)
            + 0.25 * np.sin(2.0 * np.pi * (f1 * 0.999) * seg_t)
            + 0.20 * np.sin(2.0 * np.pi * (f2 * 0.998) * seg_t)
            + 0.15 * np.sin(2.0 * np.pi * (f3 * 1.002) * seg_t)
        )
        lfo = 0.85 + 0.15 * np.sin(2.0 * np.pi * 0.09 * seg_t)
        pad_l[s0:s1] += w_l * env * lfo * 0.16
        pad_r[s0:s1] += w_r * env * lfo * 0.16

    # Sparse felt-piano minor notes every ~4.0 seconds
    piano_l = np.zeros(n_samples, dtype=np.float32)
    piano_r = np.zeros(n_samples, dtype=np.float32)
    step_s = 4.0
    note_t = 1.2
    while note_t < duration - 2.0:
        chord = prog[int(note_t // chord_len) % len(prog)]
        freq = random.choice(chord) * random.choice([1.0, 2.0])
        s0 = int(note_t * sr)
        n_dur = min(n_samples - s0, int(3.4 * sr))
        if n_dur > 200:
            nt = np.arange(n_dur, dtype=np.float32) / float(sr)
            attack = np.minimum(1.0, nt / 0.025)
            decay = np.exp(-nt * 1.65)
            tone = (
                0.75 * np.sin(2.0 * np.pi * freq * nt)
                + 0.20 * np.sin(2.0 * np.pi * (freq * 2.0) * nt)
            ) * attack * decay * 0.11
            pan = random.uniform(0.35, 0.65)
            piano_l[s0 : s0 + n_dur] += tone * (1.0 - pan * 0.3)
            piano_r[s0 : s0 + n_dur] += tone * (0.7 + pan * 0.3)
        note_t += step_s + random.uniform(-0.4, 0.7)

    # Subtle 0.42s stereo echo on felt piano
    delay_n = int(0.42 * sr)
    if n_samples > delay_n:
        piano_l[delay_n:] += piano_r[:-delay_n] * 0.32
        piano_r[delay_n:] += piano_l[:-delay_n] * 0.32

    left = pad_l + piano_l
    right = pad_r + piano_r

    # Chapter transition sub-boom & airy swell SFX
    if chapter_offsets:
        for ch_t in chapter_offsets:
            if ch_t <= 0.1 or ch_t >= duration - 1.5:
                continue
            s0 = int(ch_t * sr)
            sfx_len = min(n_samples - s0, int(1.8 * sr))
            if sfx_len > 500:
                st = np.arange(sfx_len, dtype=np.float32) / float(sr)
                # Smooth descending sub-boom (78 Hz -> 38 Hz)
                freq_sweep = 38.0 + 40.0 * np.exp(-st * 3.5)
                boom = np.sin(2.0 * np.pi * freq_sweep * st) * np.minimum(1.0, st / 0.04) * np.exp(-st * 2.4)
                left[s0 : s0 + sfx_len] += boom * 0.26
                right[s0 : s0 + sfx_len] += boom * 0.26

    # Frame-0 swipe-stop impact boom for Shorts
    if hook_impact and n_samples > int(0.7 * sr):
        imp_len = min(n_samples, int(0.65 * sr))
        it = np.arange(imp_len, dtype=np.float32) / float(sr)
        imp_sweep = 42.0 + 68.0 * np.exp(-it * 6.0)
        imp_boom = (
            np.sin(2.0 * np.pi * imp_sweep * it)
            * np.minimum(1.0, it / 0.012)
            * np.exp(-it * 4.5)
        )
        left[:imp_len] += imp_boom * 0.28
        right[:imp_len] += imp_boom * 0.28

    # Subtle micro-whoosh tick SFX on scene transitions to reset short-form attention
    if cut_offsets:
        rng = np.random.default_rng(42)
        for cut_t in cut_offsets:
            if cut_t <= 0.4 or cut_t >= duration - 0.5:
                continue
            s0 = int(cut_t * sr)
            w_len = min(n_samples - s0, int(0.16 * sr))
            if w_len > 200:
                wt = np.arange(w_len, dtype=np.float32) / float(sr)
                noise_burst = rng.normal(0.0, 1.0, w_len).astype(np.float32)
                # Soft resonant tick envelope
                env_w = np.sin(np.pi * (wt / (w_len / float(sr)))) ** 2
                tick = (noise_burst * 0.035 + 0.05 * np.sin(2.0 * np.pi * 160.0 * wt)) * env_w
                left[s0 : s0 + w_len] += tick
                right[s0 : s0 + w_len] += tick

    # Global fade-in and fade-out (instant start when hook_impact is active)
    fi_sec = 0.05 if hook_impact else 1.5
    fi_n = min(n_samples // 4, int(fi_sec * sr))
    if fi_n > 0:
        fi = np.linspace(0.0, 1.0, fi_n, dtype=np.float32)
        left[:fi_n] *= fi
        right[:fi_n] *= fi

    fo_n = min(n_samples // 3, int(fade_out_duration * sr))
    if fo_n > 0:
        fo = np.linspace(1.0, 0.0, fo_n, dtype=np.float32)
        left[-fo_n:] *= fo
        right[-fo_n:] *= fo

    stereo = np.stack([np.clip(left, -0.95, 0.95), np.clip(right, -0.95, 0.95)], axis=1)
    pcm16 = (stereo * 32767.0).astype(np.int16)

    with wave.open(str(output_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())


def create_high_ctr_thumbnail(
    query: str, hook_text: str, output_jpg: Path
) -> Path:
    """Generates a bright split-composition 1280x720 thumbnail: vivid portrait on right, stacked bold text on left."""
    seen_thumb: set[str] = set()
    bg_path = (
        generate_ai_image_tier1(query, 999, vertical=False)
        or download_classical_art_image(query, 999, seen_thumb, validator=is_thumbnail_worthy_image)
        or download_classical_art_image("Caravaggio dramatic portrait", 998, seen_thumb, validator=is_thumbnail_worthy_image)
        or download_classical_art_image("Rembrandt portrait", 997, seen_thumb, validator=is_thumbnail_worthy_image)
        or download_classical_art_image("ancient marble bust", 996, seen_thumb, validator=is_thumbnail_worthy_image)
    )
    if bg_path and is_valid_image(bg_path):
        with Image.open(bg_path) as raw_img:
            img = _fit_cover_image(raw_img.convert("RGB"), 1280, 720)
    else:
        fallback = create_fallback_dark_image(999, 1280, 720)
        with Image.open(fallback) as fb_img:
            img = fb_img.convert("RGB")

    # Keep classical artwork bright, sharp, and vivid so it stands out on YouTube Dark Mode
    img = ImageEnhance.Brightness(img).enhance(1.12)
    img = ImageEnhance.Contrast(img).enhance(1.26)
    img = ImageEnhance.Sharpness(img).enhance(1.20)

    # Horizontal left-side dark gradient scrim ONLY across x = 0..60% so the right portrait pops cleanly
    overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    scrim_end = int(1280 * 0.60)
    for x in range(scrim_end):
        ratio = x / float(scrim_end)
        alpha = int(218 * ((1.0 - ratio) ** 1.35))
        ov_draw.line([(x, 0), (x, 720)], fill=(6, 8, 12, alpha))

    # Subtle warm gold frame border so thumbnail pops against dark UI
    ov_draw.rectangle([(4, 4), (1275, 715)], outline=(255, 208, 47, 150), width=4)
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    raw_words = [
        "".join(ch for ch in w.upper() if ch.isalnum() or ch == "'")
        for w in hook_text.split()
    ]
    words = [w for w in raw_words if w][:2] or ["MIND", "TRAP"]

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
            for fs in range(164, 68, -8):
                tf = ImageFont.truetype(font_path, fs)
                bb = draw.textbbox((0, 0), word, font=tf)
                if (bb[2] - bb[0]) <= max_line_w:
                    chosen_font = tf
                    break
        bb = draw.textbbox((0, 0), word, font=chosen_font)
        line_fonts.append(chosen_font)
        line_sizes.append((bb[2] - bb[0], bb[3] - bb[1]))

    line_gap = 28
    total_h = sum(h for _, h in line_sizes) + line_gap * (len(words) - 1)
    y_cur = max(120, min(540 - total_h, (720 - total_h) // 2))
    text_x = 84

    # Vertical gold accent bar on the left margin
    bar_top = max(84, y_cur - 12)
    bar_bottom = min(636, y_cur + total_h + 16)
    draw.rounded_rectangle([(56, bar_top), (66, bar_bottom)], radius=4, fill=(255, 208, 47))

    for idx, word in enumerate(words):
        font = line_fonts[idx]
        _, lh = line_sizes[idx]
        fill_color = (255, 255, 255) if (len(words) == 2 and idx == 0) else (255, 208, 47)
        # Drop shadow + heavy crisp black outline
        draw.text((text_x + 6, y_cur + 8), word, font=font, fill=(0, 0, 0))
        for ox in range(-6, 7, 2):
            for oy in range(-6, 7, 2):
                draw.text((text_x + ox, y_cur + oy), word, font=font, fill=(0, 0, 0))
        draw.text((text_x, y_cur), word, font=font, fill=fill_color)
        y_cur += lh + line_gap

    img.save(output_jpg, "JPEG", quality=94)
    return output_jpg


def get_youtube_service():
    if not (YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET and YOUTUBE_REFRESH_TOKEN):
        raise RuntimeError("YouTube OAuth secrets are missing.")
    creds = Credentials(
        token=None,
        refresh_token=YOUTUBE_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=YOUTUBE_CLIENT_ID,
        client_secret=YOUTUBE_CLIENT_SECRET,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def upload_to_youtube(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    thumbnail_path: Optional[Path] = None,
) -> str:
    youtube = get_youtube_service()
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:4900],
            "tags": tags[:15],
            "categoryId": "27",  # Education
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(
        str(video_path),
        chunksize=5 * 1024 * 1024,
        resumable=True,
        mimetype="video/mp4",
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
            print("Özel kapak fotoğrafı (thumbnail) başarıyla yüklendi.")
        except Exception as err:
            print(f"Thumbnail yükleme uyarısı (hesap doğrulaması gerekebilir): {err}")

    return video_id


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
        "Have you ever noticed this pattern in yourself? Share your thoughts below.",
    ).strip()
    parts = [base_desc]
    if companion_long and companion_long.get("video_id"):
        parts.append(
            f"▶ Watch the Full Documentary ({companion_long.get('title', 'Deep Dive')}): "
            f"https://youtu.be/{companion_long['video_id']}"
        )
    parts.append(f"💬 {question}")
    parts.append(
        "Subscribe for daily psychological breakdowns and stoic clarity.\n"
        "#shorts #psychology #darkpsychology #mindset #stoicism"
    )
    return "\n\n".join(p for p in parts if p)


def build_long_description(
    content: dict[str, Any],
    timestamps: list[str],
    history: list[dict[str, Any]],
) -> str:
    intro = (content.get("description_intro") or content.get("description", "")).strip()
    question = content.get(
        "engagement_question",
        "Which moment in this documentary hit closest to home? Share your thoughts below.",
    ).strip()
    chapters_block = "\n".join(timestamps)
    book_line = build_book_reference_line(str(content.get("book_reference", "")))

    recent_longs = [
        item for item in reversed(history)
        if item.get("mode") in {"long", "deep"} and item.get("video_id")
    ][:3]

    parts = [intro, f"💬 Reflection Question: {question}", f"⏱️ Chapters:\n{chapters_block}", book_line]
    if recent_longs:
        links = "\n".join(
            f"• {item.get('title', 'Documentary')}: https://youtu.be/{item['video_id']}"
            for item in recent_longs
        )
        parts.append(f"▶ Continue Your Deep Dive:\n{links}")

    parts.append(
        "Subscribe to MIND PARADOX DAILY for deep psychological & stoic documentaries.\n"
        "#psychology #stoicism #mindparadox #selfmastery #documentary"
    )
    return "\n\n".join(p for p in parts if p)


def run_short_pipeline(
    used_topics: list[str], history: list[dict[str, Any]]
) -> str:
    companion_long = get_latest_long_video(history)
    content = generate_short_content(used_topics, companion_long=companion_long)
    k_voice = random.choice(KOKORO_VOICES)
    e_voice = random.choice(EDGE_VOICE_POOL)
    print(f"[SHORT] Konu: {content.get('topic')} | Başlık: {content.get('title')} | Ses: {k_voice[0]}")

    voice_wav = WORK_DIR / "voice_short.wav"
    boundaries, total_duration = synthesize_narration(
        content["script"], k_voice, e_voice, is_long=False, output_wav=voice_wav
    )

    ass_path = WORK_DIR / "captions.ass"
    banner_text = content.get("hook_banner") or content.get("topic") or ""
    build_shorts_kinetic_ass(
        boundaries, content.get("highlight_words", []), ass_path, 1080, 1920,
        hook_banner=str(banner_text),
    )

    art_qs = list(content.get("art_queries", []))
    broll_qs = list(content.get("broll_queries", []))
    num_scenes = 14
    scene_pairs: list[tuple[str, str]] = []
    for idx in range(num_scenes):
        aq = art_qs[idx % len(art_qs)] if art_qs else FALLBACK_ART_QUERIES[idx % len(FALLBACK_ART_QUERIES)]
        bq = broll_qs[idx % len(broll_qs)] if broll_qs else FALLBACK_BROLL_QUERIES[idx % len(FALLBACK_BROLL_QUERIES)]
        scene_pairs.append((aq, bq))

    scene_dur = total_duration / len(scene_pairs)
    contrast = random.uniform(1.08, 1.18)
    saturation = random.uniform(0.76, 0.92)
    seen_ids: set[str] = set()

    segments = []
    cut_offsets: list[float] = []
    for idx, (aq, bq) in enumerate(scene_pairs):
        if idx > 0 and idx % 2 == 1:
            cut_offsets.append(idx * scene_dur)
        # Frame 0 opens on a bright, sharp classical portrait; scenes 1,4,7,10,13 bring dark motion B-roll
        raw = resolve_scene_media(
            aq, bq, idx, vertical=True, seen_ids=seen_ids,
            prefer_broll_override=(idx % 3 == 1),
        )
        seg = WORK_DIR / f"seg_{idx}.mp4"
        seg_dur = scene_dur + (0.18 if idx == len(scene_pairs) - 1 else 0.0)
        render_scene_segment(
            raw, seg_dur, seg, 1080, 1920, contrast, saturation,
            scene_index=idx, fps=30, fade_duration=0.0,
            brightness=(0.02 if idx == 0 else -0.05),
        )
        segments.append(seg)

    merged_video = WORK_DIR / "merged_short.mp4"
    concat_video_segments(segments, merged_video)

    score_wav = WORK_DIR / "score_short.wav"
    compose_cinematic_score_wav(
        total_duration + 0.35, score_wav, fade_out_duration=0.6,
        hook_impact=True, cut_offsets=cut_offsets,
    )

    final_mp4 = WORK_DIR / "final_short.mp4"
    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    filter_complex = (
        f"[0:v]ass='{ass_escaped}'[vout];"
        f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.15,asplit=2[v][v_sc];"
        f"[2:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.05[music];"
        f"[music][v_sc]sidechaincompress=threshold=0.02:ratio=5:attack=60:release=450[bg];"
        f"[v][bg]amix=inputs=2:duration=first:dropout_transition=2,volume=1.85,alimiter=limit=0.93[aout]"
    )
    cmd = [
        "ffmpeg", "-y",
        "-i", str(merged_video),
        "-i", str(voice_wav),
        "-i", str(score_wav),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "21",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        str(final_mp4),
    ]
    run_ffmpeg(cmd, "final_short_render")

    full_description = build_short_description(content, companion_long)

    if DRY_RUN:
        print(f"[DRY_RUN] Short render tamamlandı ({total_duration:.1f}s), YouTube yüklemesi atlandı.")
    else:
        upload_to_youtube(
            video_path=final_mp4,
            title=content.get("title", "The Quiet Mind Trap"),
            description=full_description,
            tags=content.get("tags", ["psychology", "shorts", "stoicism"]),
        )
    return content.get("topic", content.get("title", "short-topic"))


def run_long_pipeline(
    used_topics: list[str], history: list[dict[str, Any]], mode: str = "long"
) -> str:
    content = generate_long_content(used_topics, mode=mode, history=history)
    k_voice = random.choice(KOKORO_VOICES)
    e_voice = random.choice(EDGE_VOICE_POOL)
    print(f"[{mode.upper()}] Konu: {content.get('topic')} | Ses: {k_voice[0]}")

    acts = content.get("acts", [])
    if not acts:
        raise ValueError("Gemini long-form response missing 'acts'.")

    contrast = random.uniform(1.06, 1.15)
    saturation = random.uniform(0.74, 0.90)
    seen_ids: set[str] = set()
    scenes_per_act = 5 if mode == "deep" else 6

    act_audios: list[Path] = []
    act_entries: list[tuple[str, float, float, list[dict[str, Any]], str]] = []
    chapter_offsets: list[float] = []
    video_segments: list[Path] = []
    timestamps: list[str] = []
    elapsed = 0.0
    clip_counter = 0

    for act_idx, act in enumerate(acts):
        chapter_title = act.get("chapter_title", f"Part {act_idx + 1}")
        timestamps.append(f"{format_timestamp(elapsed)} {chapter_title}")
        chapter_offsets.append(elapsed)

        act_wav = WORK_DIR / f"act_{act_idx}.wav"
        boundaries, act_dur = synthesize_narration(
            act["narration"], k_voice, e_voice, is_long=True, output_wav=act_wav
        )

        act_audios.append(act_wav)
        act_entries.append(
            (chapter_title, elapsed, act_dur, boundaries, str(act.get("philosopher_quote", "")))
        )
        elapsed += act_dur

        art_qs = list(act.get("art_queries", []))
        broll_qs = list(act.get("broll_queries", []))
        per_clip = act_dur / float(scenes_per_act)

        for s_i in range(scenes_per_act):
            aq = (
                art_qs[s_i % len(art_qs)]
                if art_qs
                else FALLBACK_ART_QUERIES[(clip_counter + s_i) % len(FALLBACK_ART_QUERIES)]
            )
            bq = (
                broll_qs[s_i % len(broll_qs)]
                if broll_qs
                else FALLBACK_BROLL_QUERIES[(clip_counter + s_i) % len(FALLBACK_BROLL_QUERIES)]
            )
            raw = resolve_scene_media(aq, bq, clip_counter, vertical=False, seen_ids=seen_ids)
            seg = WORK_DIR / f"long_seg_{clip_counter}.mp4"
            is_last_seg = act_idx == len(acts) - 1 and s_i == scenes_per_act - 1
            seg_dur = per_clip + (0.45 if is_last_seg else 0.0)
            render_scene_segment(
                raw, seg_dur, seg, 1920, 1080, contrast, saturation,
                scene_index=clip_counter, fps=24, fade_duration=0.35,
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
            "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
            str(merged_audio_wav),
        ],
        "concat_long_audio_wav",
    )

    merged_video = WORK_DIR / "merged_long_video.mp4"
    concat_video_segments(video_segments, merged_video)

    total_duration = get_media_duration(merged_audio_wav)
    score_wav = WORK_DIR / "score_long.wav"
    compose_cinematic_score_wav(
        total_duration + 0.45, score_wav, chapter_offsets=chapter_offsets, fade_out_duration=3.5
    )

    long_ass_path = WORK_DIR / "long_captions.ass"
    build_long_documentary_ass(act_entries, long_ass_path, 1920, 1080)
    ass_escaped = str(long_ass_path.resolve()).replace("\\", "/").replace(":", "\\:")

    final_mp4 = WORK_DIR / "final_long.mp4"
    filter_complex = (
        f"[0:v]ass='{ass_escaped}'[vout];"
        f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.15,asplit=2[v][v_sc];"
        f"[2:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.05[music];"
        f"[music][v_sc]sidechaincompress=threshold=0.02:ratio=5:attack=60:release=450[bg];"
        f"[v][bg]amix=inputs=2:duration=first:dropout_transition=2,volume=1.85,alimiter=limit=0.93[aout]"
    )
    cmd = [
        "ffmpeg", "-y",
        "-i", str(merged_video),
        "-i", str(merged_audio_wav),
        "-i", str(score_wav),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        str(final_mp4),
    ]
    run_ffmpeg(cmd, "final_long_render")

    thumb_jpg = create_high_ctr_thumbnail(
        content.get("thumbnail_query", "Rembrandt chiaroscuro portrait"),
        content.get("thumbnail_text", "MIND TRAP"),
        WORK_DIR / "thumbnail.jpg",
    )

    full_description = build_long_description(content, timestamps, history)
    title = content.get("title", "Why Nothing You Achieve Ever Feels Enough")

    if DRY_RUN:
        print(f"[DRY_RUN] {mode.upper()} render tamamlandı ({total_duration / 60:.1f} dk), YouTube yüklemesi atlandı.")
    else:
        video_id = upload_to_youtube(
            video_path=final_mp4,
            title=title,
            description=full_description,
            tags=content.get("tags", ["psychology", "stoicism", "documentary"]),
            thumbnail_path=thumb_jpg,
        )
        save_video_history_entry(
            {
                "video_id": video_id,
                "title": title,
                "topic": content.get("topic", title),
                "mode": mode,
                "book_reference": content.get("book_reference", ""),
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )
    return content.get("topic", title)


def main() -> None:
    try:
        used_topics = load_used_topics()
        history = load_video_history()
        if MODE in {"long", "deep"}:
            new_topic = run_long_pipeline(used_topics, history, mode=MODE)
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
