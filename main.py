from __future__ import annotations

import asyncio
import inspect
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any, Optional

import edge_tts
import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

# ==============================================================================
# MIND PARADOX DAILY — High-RPM Automated YouTube Shorts & Documentary Engine
# ==============================================================================

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY", "").strip()
YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()

MODE = (os.environ.get("MODE") or os.environ.get("VIDEO_MODE") or "short").strip().lower()
DRY_RUN = os.environ.get("DRY_RUN", "false").strip().lower() in {"1", "true", "yes"}

# Primary + Stable Fallback Models (prevents 503 / timeout crashes)
GEMINI_MODELS = [
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
]

# Multi-voice rotation to avoid YouTube "Repetitious Content" flags
VOICE_POOL = [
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
    "Quiet Exhaustion / Relatable Pain (e.g. 'Why Nothing You Achieve Ever Feels Enough', 'The Silent Exhaustion of Overthinking Everything')",
    "Stoic Paradox / Wake-Up Call (e.g. 'The Comfort Trap That Steals Your Best Years', 'Stop Trying to Fix What Is Meant to Break')",
    "Hidden Mental Pattern (e.g. 'How Your Own Mind Sabotages Peace Every Day', 'The Invisible Cage Most Adults Never Escape')",
    "Identity & Self-Mastery Shift (e.g. 'What Happens When You Stop Seeking Approval', 'The Day You Realize Control Was an Illusion')",
]

FALLBACK_VISUAL_QUERIES = [
    "dark ocean waves",
    "storm clouds dramatic",
    "night city fog",
    "misty forest dark",
    "ancient marble statue",
    "chess pieces moody",
    "burning candle dark",
    "clock gears macro",
    "lonely person rain",
    "mirror reflection dark",
]

ROMAN_NUMERALS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]

USED_TOPICS_FILE = Path("used_topics.txt")
WORK_DIR = Path(tempfile.mkdtemp(prefix="mind_paradox_"))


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
                cleaned = (
                    raw_text.replace("**", "")
                    .replace("##", "")
                    .replace("#", "")
                    .replace("*", "")
                    .strip()
                )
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


def generate_short_content(used_topics: list[str]) -> dict[str, Any]:
    recent_ban = ", ".join(used_topics[-60:]) if used_topics else "None yet"
    title_style = random.choice(SHORT_TITLE_STYLES)
    prompt = f"""
You are an elite viral YouTube Shorts scriptwriter for the English channel "MIND PARADOX DAILY"
(dark psychology, stoicism, cognitive biases, silent human habits, mental traps for adults 25-54).

STRICT RULES FOR VIRAL RETENTION & HIGH-RPM AUDIENCE:
1. Length: STRICTLY 68 to 82 words total (targets 25-30 seconds at +8% speech rate).
2. Immediate Opening Hook (First 8-10 Words): Start IMMEDIATELY with a razor-sharp personal shock or paradox. NO greetings, NO channel intros, NO academic definitions.
3. Seamless Loop: The VERY LAST clause must grammatically and logically flow straight into the VERY FIRST word so viewers watch a second loop without realizing the video restarted.
   Example: End with "...and that exact illusion is the reason" -> Start with "you keep trusting people who quietly drain you."
4. Visuals: Provide EXACTLY 10 distinct dark, moody, high-contrast Pixabay stock search queries (2-3 English words each) for rapid ~2.5s scene cuts.
5. Keywords: List 10-14 impactful single words that actually appear in the script.
6. Title Style: Use this style (DO NOT start with "Why You" unless this style demands it; DO NOT include #shorts in the title; under 58 characters):
   {title_style}
7. Plain spoken English ONLY in "script". No markdown, no asterisks, no emojis, no stage directions.
8. Never repeat these previously used topics: [{recent_ban}]

Return STRICT JSON with this exact schema:
{{
  "topic": "Short internal topic name",
  "title": "Compelling Shorts title under 58 chars without #shorts",
  "description": "2-sentence intriguing description without spoilers.",
  "engagement_question": "One sharp reflective question for the comments section.",
  "tags": ["psychology", "dark psychology", "stoicism", "mindset", "human behavior", "shorts"],
  "script": "Full 68-82 word narration script with seamless loop structure.",
  "highlight_words": ["word1", "word2", "word3"],
  "visual_queries": ["dark alley silhouette", "chess pieces moody", "clock ticking macro", "lonely person rain", "shadow hand", "mirror reflection dark", "storm clouds night", "ancient marble statue", "candle flame dark", "city night fog"]
}}
"""
    res = call_gemini_json(prompt, max_tokens=8192)
    raw_title = res.get("title", "The Quiet Mind Trap")
    res["title"] = re.sub(r"\s*#shorts\b", "", raw_title, flags=re.IGNORECASE).strip() or "The Quiet Mind Trap"
    return res


def generate_long_content(used_topics: list[str]) -> dict[str, Any]:
    recent_ban = ", ".join(used_topics[-60:]) if used_topics else "None yet"
    companion_hints = ", ".join(used_topics[-10:]) if used_topics else "emotional exhaustion, mental loops, inner peace"
    title_style = random.choice(LONG_TITLE_STYLES)

    blueprint_prompt = f"""
You are the lead documentary producer for "MIND PARADOX DAILY", a prestigious English psychology & stoic philosophy channel for adults aged 25-54 (similar in depth to Aperture, Einzelganger, and Pursuit of Wonder).

Previously covered topics (DO NOT repeat): [{recent_ban}]
Recent channel themes (good inspiration for deep companion essays): [{companion_hints}]

Select ONE deeply relatable adult psychological struggle (ambition burnout, quiet resentment, emotional exhaustion, self-sabotage, control loops, fear of stillness, social masks) for a 10-12 minute documentary.

CRITICAL CTR & RETENTION RULES:
1. Title (under 62 chars, NO academic jargon, follow this angle): {title_style}
2. Thumbnail Hook: "thumbnail_text" MUST be 1 to 2 MASSIVE uppercase words (MAX 13 characters total, e.g. "NEVER ENOUGH", "SILENT CAGE", "MIND TRAP", "LET GO") that COMPLEMENT the title instead of repeating words from it.
3. Thumbnail Visual: "thumbnail_query" must describe ONE dramatic, high-contrast iconic subject (e.g. "stoic marble statue dramatic spotlight dark", "lone silhouette glowing doorway dark", "chess king spotlight dark moody").
4. 5 Acts: Each act must have a compelling chapter_title, clear narrative focus, and EXACTLY 6 distinct 2-3 word dark cinematic Pixabay search queries (30 total scenes).

Return STRICT JSON with this exact schema:
{{
  "topic": "Short internal topic name",
  "title": "Compelling documentary title under 62 chars",
  "thumbnail_text": "TWO WORDS MAX",
  "thumbnail_query": "stoic marble statue dramatic lighting dark",
  "description_intro": "2-3 compelling sentences explaining the core emotional shift.",
  "engagement_question": "Deep, personal reflection question for the comments.",
  "tags": ["psychology documentary", "stoicism", "dark psychology", "self mastery", "mental clarity", "philosophy"],
  "acts": [
    {{
      "chapter_title": "The Quiet Trap",
      "focus": "Intimate opening scene + explicit promise of what shifts by the end.",
      "visual_queries": ["query 1", "query 2", "query 3", "query 4", "query 5", "query 6"]
    }}
  ]
}}
"""
    blueprint = call_gemini_json(blueprint_prompt, max_tokens=8192)
    acts = blueprint.get("acts", [])
    if not acts or len(acts) < 3:
        raise ValueError(f"Gemini long-form blueprint missing acts: {blueprint}")

    print(
        f"[LONG] Konu: {blueprint.get('topic')} | Başlık: {blueprint.get('title')} ({len(acts)} bölüm)"
    )

    enriched_acts: list[dict[str, Any]] = []
    total_acts = len(acts)
    for idx, act in enumerate(acts):
        ch_title = act.get("chapter_title", f"Part {idx + 1}")
        ch_focus = act.get("focus", "Deep psychological insight and human behavior.")

        if idx == 0:
            pacing_rule = (
                "CRITICAL ACT 1 RULE (FIRST 60 SECONDS): Do NOT open with dry definitions or textbook history. "
                "Drop the viewer straight into an intimate, vivid second-person ('you') daily moment they instantly recognize, "
                "and open a compelling curiosity loop promising how the final act will rewire this pattern."
            )
        elif idx < total_acts - 1:
            pacing_rule = (
                "PATTERN-INTERRUPT RE-HOOK RULE: Open this act with a sharp counter-intuitive question or surprising pivot "
                "to pull viewers past the 2-minute drop-off zone. Blend concrete psychology/neuroscience or Stoic thinkers "
                "(e.g. Marcus Aurelius, Seneca, Carl Jung, real behavioral studies) with relatable modern adult life."
            )
        else:
            pacing_rule = (
                "FINAL ACT RULE: Synthesize everything into a practical 3-step Stoic mental shift the viewer can apply tonight, "
                "close with a hauntingly memorable final line, and include one brief, grounded invitation to subscribe for deeper clarity."
            )

        act_prompt = f"""
You are narrating Act {idx + 1} of {total_acts} of a 10-12 minute YouTube documentary titled "{blueprint.get('title', 'The Quiet Mind Trap')}".

Current Chapter: {ch_title}
Chapter Focus: {ch_focus}
{pacing_rule}

Write between 335 and 385 words of calm, hypnotic, emotionally resonant spoken English narration.
Strict Rules:
- Output ONLY spoken narration paragraphs. NO titles, NO headers, NO "Act 1", NO bullet points, NO stage directions.
- Plain spoken English ONLY. No asterisks, no markdown, no emojis.
- Flow naturally as a continuous philosophical documentary essay for intelligent adults (25-54).
"""
        narration = call_gemini_text(act_prompt, min_words=220, max_tokens=8192)
        enriched_acts.append(
            {
                "chapter_title": ch_title,
                "focus": ch_focus,
                "narration": narration,
                "visual_queries": act.get("visual_queries", FALLBACK_VISUAL_QUERIES[:6]),
            }
        )

    blueprint["acts"] = enriched_acts
    total_words = sum(len(a["narration"].split()) for a in enriched_acts)
    print(f"[LONG] Belgesel senaryosu tamamlandı: Toplam {total_words} kelime.")
    return blueprint


async def _synthesize_edge_tts_once(
    text: str, voice: str, rate: str, output_mp3: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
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


def synthesize_speech_reliable(
    text: str, voice: str, rate: str, output_mp3: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Runs Edge-TTS with retry backoff for transient WebSocket issues."""
    last_err: Optional[Exception] = None
    for attempt in range(1, 4):
        try:
            wb, sb = asyncio.run(_synthesize_edge_tts_once(text, voice, rate, output_mp3))
            if not output_mp3.exists() or output_mp3.stat().st_size < 1024:
                raise RuntimeError("Generated TTS MP3 file is empty.")
            return wb, sb
        except Exception as err:
            last_err = err
            print(f"Edge-TTS uyarısı (Deneme {attempt}/3): {err}")
            time.sleep(attempt * 3)
    raise last_err if last_err else RuntimeError("Edge-TTS synthesis failed.")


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
) -> None:
    """Builds 2-3 word kinetic active-word karaoke .ass captions avoiding Shorts UI overlays."""
    _ = {re.sub(r"[^a-z]", "", w.lower()) for w in highlight_words if w}

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,82,&H00FFFFFF,&H0000D7FF,&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,6,3,5,80,150,380,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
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

        # Emit one timed Dialogue line per spoken word so the active word pops in gold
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
                    tokens.append(r"{\c&H0000D7FF&}" + word_txt + r"{\c&H00FFFFFF&}")
                else:
                    tokens.append(word_txt)

            caption_text = " ".join(tokens)
            lines.append(
                f"Dialogue: 0,{format_ass_time(w_start)},{format_ass_time(w_end)},Default,,0,0,0,,{caption_text}\n"
            )

    output_ass.write_text("".join(lines), encoding="utf-8")


def build_long_documentary_ass(
    act_entries: list[tuple[str, float, float, list[dict[str, Any]]]],
    output_ass: Path,
    play_res_x: int = 1920,
    play_res_y: int = 1080,
) -> None:
    """Combines subtle bottom-center subtitles with sleek fading chapter title cards."""
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: LongSub,DejaVu Sans,44,&H00F2F4F8,&H0000D7FF,&H00000000,&H80000000,-1,0,0,0,100,100,0.5,0,1,2.5,1.5,2,140,140,55,1
Style: ChapterCard,DejaVu Sans,46,&H0000D7FF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,2,0,1,3.5,2,8,120,120,70,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    for act_idx, (chapter_title, offset, act_dur, boundaries) in enumerate(act_entries):
        roman = ROMAN_NUMERALS[act_idx] if act_idx < len(ROMAN_NUMERALS) else str(act_idx + 1)
        clean_title = sanitize_ass_text(chapter_title).upper()
        card_start = offset + 0.3
        card_end = min(offset + act_dur, card_start + 4.2)
        if card_end > card_start + 0.5:
            card_text = r"{\fad(450,650)}" + f"PART {roman}  •  {clean_title}"
            lines.append(
                f"Dialogue: 1,{format_ass_time(card_start)},{format_ass_time(card_end)},ChapterCard,,0,0,0,,{card_text}\n"
            )

        i = 0
        n = len(boundaries)
        while i < n:
            chunk = boundaries[i : i + 8]
            # Break naturally at punctuation after >= 4 words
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
    headers = {"User-Agent": "Mozilla/5.0"}
    with requests.get(url, headers=headers, stream=True, timeout=timeout) as r:
        r.raise_for_status()
        with dest.open("wb") as f:
            shutil.copyfileobj(r.raw, f)
    return dest.exists()


def download_scene_media(
    query: str, index: int, vertical: bool, seen_ids: set[str]
) -> Optional[Path]:
    """Fetches deduplicated visual media: Pixabay Video -> Pixabay Photo -> Pexels -> Pollinations AI."""
    # 1. Pixabay Video
    if PIXABAY_API_KEY:
        try:
            resp = requests.get(
                "https://pixabay.com/api/videos/",
                params={
                    "key": PIXABAY_API_KEY,
                    "q": query,
                    "per_page": 12,
                    "safesearch": "true",
                },
                timeout=25,
            )
            if resp.ok:
                hits = resp.json().get("hits", [])
                random.shuffle(hits)
                for hit in hits:
                    hid = f"pxv_{hit.get('id')}"
                    if hid in seen_ids:
                        continue
                    videos = hit.get("videos", {})
                    candidate = (
                        videos.get("medium") or videos.get("large") or videos.get("small")
                    )
                    if candidate and candidate.get("url"):
                        out_path = WORK_DIR / f"clip_{index}.mp4"
                        if _download_file(candidate["url"], out_path, timeout=60) and is_valid_video(out_path):
                            seen_ids.add(hid)
                            return out_path
        except Exception as err:
            print(f"Pixabay video uyarısı ({query}): {err}")

        # 2. Pixabay Photo
        try:
            resp = requests.get(
                "https://pixabay.com/api/",
                params={
                    "key": PIXABAY_API_KEY,
                    "q": query,
                    "image_type": "photo",
                    "orientation": "vertical" if vertical else "horizontal",
                    "per_page": 10,
                    "safesearch": "true",
                },
                timeout=25,
            )
            if resp.ok:
                hits = resp.json().get("hits", [])
                random.shuffle(hits)
                for hit in hits:
                    hid = f"pxi_{hit.get('id')}"
                    if hid in seen_ids:
                        continue
                    dl_url = hit.get("largeImageURL") or hit.get("webformatURL")
                    if dl_url:
                        out_path = WORK_DIR / f"img_{index}.jpg"
                        if _download_file(dl_url, out_path, timeout=45) and is_valid_image(out_path):
                            seen_ids.add(hid)
                            return out_path
        except Exception as err:
            print(f"Pixabay görsel uyarısı ({query}): {err}")

    # 3. Optional Pexels Video fallback if PEXELS_API_KEY is configured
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
                    files = vid.get("video_files", [])
                    mp4s = [f for f in files if f.get("file_type") == "video/mp4" and f.get("link")]
                    if mp4s:
                        out_path = WORK_DIR / f"pexels_{index}.mp4"
                        if _download_file(mp4s[0]["link"], out_path, timeout=60) and is_valid_video(out_path):
                            seen_ids.add(hid)
                            return out_path
        except Exception as err:
            print(f"Pexels video uyarısı ({query}): {err}")

    # 4. Pollinations AI dark moody scene fallback
    try:
        w, h = (1080, 1920) if vertical else (1920, 1080)
        prompt_str = (
            f"dark moody cinematic photography of {query}, chiaroscuro lighting, "
            "stoic atmosphere, ultra realistic, no text"
        )
        seed = random.randint(1000, 999_999)
        ai_url = (
            f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt_str)}"
            f"?width={w}&height={h}&nologo=true&seed={seed}"
        )
        out_path = WORK_DIR / f"ai_{index}.jpg"
        if _download_file(ai_url, out_path, timeout=45) and is_valid_image(out_path):
            return out_path
    except Exception as err:
        print(f"AI sahne görseli uyarısı ({query}): {err}")

    return None


def download_thumbnail_image(query: str) -> Optional[Path]:
    """Dedicated image-only fetcher for thumbnails (never downloads .mp4)."""
    if PIXABAY_API_KEY:
        try:
            resp = requests.get(
                "https://pixabay.com/api/",
                params={
                    "key": PIXABAY_API_KEY,
                    "q": query,
                    "image_type": "photo",
                    "orientation": "horizontal",
                    "min_width": 1280,
                    "order": "popular",
                    "per_page": 8,
                    "safesearch": "true",
                },
                timeout=25,
            )
            if resp.ok:
                hits = resp.json().get("hits", [])
                for hit in hits[:5]:
                    dl_url = hit.get("largeImageURL") or hit.get("webformatURL")
                    if dl_url:
                        out_path = WORK_DIR / "thumb_bg_pixabay.jpg"
                        if _download_file(dl_url, out_path, timeout=45) and is_valid_image(out_path):
                            return out_path
        except Exception as err:
            print(f"Thumbnail Pixabay uyarısı ({query}): {err}")

    try:
        prompt_str = (
            f"minimalist high-contrast dramatic editorial artwork of {query}, "
            "single glowing golden rim light in deep obsidian shadow, stark contrast, 8k, no text"
        )
        seed = random.randint(1000, 999_999)
        ai_url = (
            f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt_str)}"
            f"?width=1280&height=720&nologo=true&seed={seed}"
        )
        out_path = WORK_DIR / "thumb_bg_ai.jpg"
        if _download_file(ai_url, out_path, timeout=45) and is_valid_image(out_path):
            return out_path
    except Exception as err:
        print(f"Thumbnail AI uyarısı ({query}): {err}")

    return None


def create_fallback_dark_image(index: int, width: int, height: int) -> Path:
    """Creates a subtle radial dark gradient background if all external media fails."""
    img = Image.new("RGB", (width, height), (10, 12, 16))
    draw = ImageDraw.Draw(img)
    cx, cy = width // 2, height // 2
    max_r = int((width ** 2 + height ** 2) ** 0.5 / 2)
    steps = 40
    for s in range(steps, 0, -1):
        ratio = s / steps
        r = int(max_r * ratio)
        tone = int(12 + 28 * (1 - ratio))
        draw.ellipse(
            [(cx - r, cy - r), (cx + r, cy + r)],
            fill=(tone, tone + 2, tone + 8),
        )
    out_path = WORK_DIR / f"fallback_{index}.png"
    img.save(out_path)
    return out_path


def render_scene_segment(
    media_path: Path,
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    contrast: float,
    saturation: float,
    fade_duration: float = 0.0,
) -> None:
    """Normalizes video/image with smooth Ken Burns drift for stills and zero-delay Shorts start."""
    is_image = media_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    fade_filters = ""
    if fade_duration > 0.0 and duration > fade_duration * 2.2:
        fade_out_st = max(0.05, duration - fade_duration)
        fade_filters = (
            f",fade=t=in:st=0:d={fade_duration:.2f},"
            f"fade=t=out:st={fade_out_st:.2f}:d={fade_duration:.2f}"
        )

    if is_image:
        overscan_w = int(width * 1.12)
        overscan_h = int(height * 1.12)
        vf = (
            f"scale={overscan_w}:{overscan_h}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}:"
            f"'((iw-ow)/2)+((iw-ow)/3)*sin(t/3.2)':"
            f"'((ih-oh)/2)+((ih-oh)/3)*cos(t/3.2)',"
            f"eq=contrast={contrast:.2f}:brightness=-0.05:saturation={saturation:.2f},"
            f"vignette=PI/4{fade_filters},fps=30,format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1",
            "-i", str(media_path),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-r", "30",
            "-c:v", "libx264", "-preset", "veryfast", "-an",
            str(output_mp4),
        ]
    else:
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},"
            f"eq=contrast={contrast:.2f}:brightness=-0.05:saturation={saturation:.2f},"
            f"vignette=PI/4{fade_filters},fps=30,format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-i", str(media_path),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-r", "30",
            "-c:v", "libx264", "-preset", "veryfast", "-an",
            str(output_mp4),
        ]

    run_ffmpeg(cmd, f"render_scene_{output_mp4.name}")


def generate_ambient_drone(
    duration: float, output_wav: Path, fade_out_duration: float = 1.0
) -> None:
    """Creates a warm, breathing dark-ambient harmonic bed unique to each video."""
    base_f = random.uniform(55.0, 66.0)
    fifth_f = base_f * 1.5
    oct_f = base_f * 2.0
    sub_f = base_f * 0.5
    fade_out_st = max(0.0, duration - fade_out_duration)

    expr = (
        f"(0.12*sin(2*PI*{base_f:.2f}*t)"
        f"+0.08*sin(2*PI*{fifth_f:.2f}*t)"
        f"+0.05*sin(2*PI*{oct_f:.2f}*t)"
        f"+0.04*sin(2*PI*{sub_f:.2f}*t))"
        f"*(0.85+0.15*sin(2*PI*0.07*t))"
    )
    af = (
        f"lowpass=f=240,"
        f"afade=t=in:st=0:d=1.5,"
        f"afade=t=out:st={fade_out_st:.2f}:d={fade_out_duration:.2f},"
        f"volume=0.07"
    )
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"aevalsrc='{expr}':s=44100:c=stereo:d={duration:.2f}",
        "-af", af,
        "-t", f"{duration:.2f}",
        str(output_wav),
    ]
    run_ffmpeg(cmd, "generate_ambient_drone")


def _fit_cover_image(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    src_w, src_h = img.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w, new_h = int(round(src_w * scale)), int(round(src_h * scale))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def create_high_ctr_thumbnail(
    query: str, hook_text: str, output_jpg: Path
) -> Path:
    """Generates a 1280x720 high-CTR thumbnail with upper-center two-tone typography (never obscured by duration badge)."""
    bg_path = download_thumbnail_image(query)
    if bg_path and is_valid_image(bg_path):
        with Image.open(bg_path) as raw_img:
            img = _fit_cover_image(raw_img.convert("RGB"), 1280, 720)
    else:
        fallback = create_fallback_dark_image(999, 1280, 720)
        with Image.open(fallback) as fb_img:
            img = fb_img.convert("RGB")

    img = ImageEnhance.Brightness(img).enhance(0.65)
    img = ImageEnhance.Contrast(img).enhance(1.32)
    img = img.filter(ImageFilter.GaussianBlur(radius=0.8))

    # Add upper-center dark scrim + subtle edge vignette so text pops on YouTube Dark Mode
    overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    for y in range(720):
        # Stronger scrim around upper-center text band (y = 140..360)
        if 110 <= y <= 380:
            dist = abs(y - 245) / 135.0
            alpha = int(150 * (1 - dist * 0.55))
        else:
            alpha = 45
        ov_draw.line([(0, y), (1280, y)], fill=(6, 8, 12, alpha))

    # Subtle gold frame border so thumbnail pops against dark UI
    ov_draw.rectangle([(4, 4), (1275, 715)], outline=(255, 208, 47, 130), width=4)

    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    raw_words = [
        "".join(ch for ch in w.upper() if ch.isalnum() or ch == "'")
        for w in hook_text.split()
    ]
    words = [w for w in raw_words if w][:2] or ["MIND", "TRAP"]
    full_text = " ".join(words)

    font_path = None
    for candidate in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]:
        if os.path.exists(candidate):
            font_path = candidate
            break

    font: Any = ImageFont.load_default()
    font_size = 168
    if font_path:
        while font_size >= 72:
            test_font = ImageFont.truetype(font_path, font_size)
            bbox = draw.textbbox((0, 0), full_text, font=test_font)
            if (bbox[2] - bbox[0]) <= 1080:
                font = test_font
                break
            font_size -= 8

    # Measure total width & position in upper-center (y ~ 28%-42%), clear of bottom-right duration badge
    space_w = draw.textbbox((0, 0), " ", font=font)[2]
    word_boxes = [draw.textbbox((0, 0), w, font=font) for w in words]
    word_widths = [b[2] - b[0] for b in word_boxes]
    total_w = sum(word_widths) + space_w * (len(words) - 1)
    max_h = max(b[3] - b[1] for b in word_boxes)

    start_x = (1280 - total_w) // 2
    y = int(720 * 0.30) - (max_h // 2)

    # Warm gold accent bar above text
    bar_w = min(220, max(120, total_w // 3))
    bar_x = (1280 - bar_w) // 2
    bar_y = max(36, y - 28)
    draw.rounded_rectangle(
        [(bar_x, bar_y), (bar_x + bar_w, bar_y + 8)],
        radius=4,
        fill=(255, 208, 47),
    )

    cur_x = start_x
    for idx, word in enumerate(words):
        fill_color = (
            (255, 255, 255)
            if (len(words) == 2 and idx == 0)
            else (255, 208, 47)
        )
        # Drop shadow + thick black outline
        draw.text((cur_x + 6, y + 8), word, font=font, fill=(0, 0, 0))
        for ox in range(-6, 7, 2):
            for oy in range(-6, 7, 2):
                draw.text((cur_x + ox, y + oy), word, font=font, fill=(0, 0, 0))
        draw.text((cur_x, y), word, font=font, fill=fill_color)
        cur_x += word_widths[idx] + space_w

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


def run_short_pipeline(used_topics: list[str]) -> str:
    content = generate_short_content(used_topics)
    voice = random.choice(VOICE_POOL)
    print(f"[SHORT] Konu: {content.get('topic')} | Başlık: {content.get('title')} | Ses: {voice}")

    voice_mp3 = WORK_DIR / "voice_short.mp3"
    wb, sb = synthesize_speech_reliable(content["script"], voice, "+8%", voice_mp3)
    total_duration = get_media_duration(voice_mp3)
    boundaries = ensure_word_boundaries(content["script"], wb, sb, total_duration)

    ass_path = WORK_DIR / "captions.ass"
    build_shorts_kinetic_ass(
        boundaries, content.get("highlight_words", []), ass_path, 1080, 1920
    )

    queries = list(content.get("visual_queries", []))[:10]
    while len(queries) < 10:
        queries.append(FALLBACK_VISUAL_QUERIES[len(queries) % len(FALLBACK_VISUAL_QUERIES)])

    scene_dur = total_duration / len(queries)
    contrast = random.uniform(1.08, 1.18)
    saturation = random.uniform(0.78, 0.94)
    seen_ids: set[str] = set()

    segments = []
    for idx, q in enumerate(queries):
        raw = download_scene_media(q, idx, vertical=True, seen_ids=seen_ids) or create_fallback_dark_image(
            idx, 1080, 1920
        )
        seg = WORK_DIR / f"seg_{idx}.mp4"
        render_scene_segment(
            raw, scene_dur, seg, 1080, 1920, contrast, saturation, fade_duration=0.0
        )
        segments.append(seg)

    merged_video = WORK_DIR / "merged_short.mp4"
    concat_video_segments(segments, merged_video)

    drone_wav = WORK_DIR / "drone.wav"
    generate_ambient_drone(total_duration, drone_wav, fade_out_duration=0.8)

    final_mp4 = WORK_DIR / "final_short.mp4"
    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    filter_complex = (
        f"[0:v]ass='{ass_escaped}'[vout];"
        f"[1:a]volume=1.18[v];"
        f"[2:a]volume=0.82[bg];"
        f"[v][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]"
    )
    cmd = [
        "ffmpeg", "-y",
        "-i", str(merged_video),
        "-i", str(voice_mp3),
        "-i", str(drone_wav),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "21",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        str(final_mp4),
    ]
    run_ffmpeg(cmd, "final_short_render")

    base_desc = content.get("description", "")
    question = content.get(
        "engagement_question",
        "Have you ever noticed this pattern in yourself? Share your thoughts below.",
    )
    full_description = (
        f"{base_desc}\n\n"
        f"💬 {question}\n\n"
        f"Subscribe for daily psychological breakdowns and stoic clarity.\n"
        f"#shorts #psychology #darkpsychology #mindset #stoicism"
    )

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


def run_long_pipeline(used_topics: list[str]) -> str:
    content = generate_long_content(used_topics)
    voice = random.choice(VOICE_POOL)
    print(f"[LONG] Konu: {content.get('topic')} | Ses: {voice}")

    acts = content.get("acts", [])
    if not acts:
        raise ValueError("Gemini long-form response missing 'acts'.")

    contrast = random.uniform(1.06, 1.15)
    saturation = random.uniform(0.75, 0.92)
    seen_ids: set[str] = set()

    act_audios: list[Path] = []
    act_entries: list[tuple[str, float, float, list[dict[str, Any]]]] = []
    video_segments: list[Path] = []
    timestamps: list[str] = []
    elapsed = 0.0
    clip_counter = 0

    for act_idx, act in enumerate(acts):
        chapter_title = act.get("chapter_title", f"Part {act_idx + 1}")
        timestamps.append(f"{format_timestamp(elapsed)} {chapter_title}")

        act_mp3 = WORK_DIR / f"act_{act_idx}.mp3"
        wb, sb = synthesize_speech_reliable(act["narration"], voice, "-3%", act_mp3)
        act_dur = get_media_duration(act_mp3)
        boundaries = ensure_word_boundaries(act["narration"], wb, sb, act_dur)

        act_audios.append(act_mp3)
        act_entries.append((chapter_title, elapsed, act_dur, boundaries))
        elapsed += act_dur

        queries = list(act.get("visual_queries", []))[:6]
        while len(queries) < 6:
            queries.append(FALLBACK_VISUAL_QUERIES[(clip_counter + len(queries)) % len(FALLBACK_VISUAL_QUERIES)])

        per_clip = act_dur / len(queries)
        for q in queries:
            raw = download_scene_media(
                q, clip_counter, vertical=False, seen_ids=seen_ids
            ) or create_fallback_dark_image(clip_counter, 1920, 1080)
            seg = WORK_DIR / f"long_seg_{clip_counter}.mp4"
            render_scene_segment(
                raw, per_clip, seg, 1920, 1080, contrast, saturation, fade_duration=0.35
            )
            video_segments.append(seg)
            clip_counter += 1

    # Re-encode concatenated acts to clean PCM WAV so audio stays sample-accurate across 11 minutes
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
    drone_wav = WORK_DIR / "drone_long.wav"
    generate_ambient_drone(total_duration, drone_wav, fade_out_duration=3.5)

    long_ass_path = WORK_DIR / "long_captions.ass"
    build_long_documentary_ass(act_entries, long_ass_path, 1920, 1080)
    ass_escaped = str(long_ass_path.resolve()).replace("\\", "/").replace(":", "\\:")

    final_mp4 = WORK_DIR / "final_long.mp4"
    filter_complex = (
        f"[0:v]ass='{ass_escaped}'[vout];"
        f"[1:a]volume=1.18[v];"
        f"[2:a]volume=0.80[bg];"
        f"[v][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]"
    )
    cmd = [
        "ffmpeg", "-y",
        "-i", str(merged_video),
        "-i", str(merged_audio_wav),
        "-i", str(drone_wav),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        str(final_mp4),
    ]
    run_ffmpeg(cmd, "final_long_render")

    thumb_jpg = create_high_ctr_thumbnail(
        content.get("thumbnail_query", "stoic marble statue dramatic lighting dark"),
        content.get("thumbnail_text", "MIND TRAP"),
        WORK_DIR / "thumbnail.jpg",
    )

    intro = content.get("description_intro") or content.get("description", "")
    question = content.get(
        "engagement_question",
        "Which moment in this documentary hit closest to home? Share your thoughts below.",
    )
    chapters_block = "\n".join(timestamps)
    full_description = (
        f"{intro}\n\n"
        f"💬 Reflection Question: {question}\n\n"
        f"⏱️ Chapters:\n{chapters_block}\n\n"
        f"Subscribe to MIND PARADOX DAILY for deep psychological & stoic documentaries.\n"
        f"#psychology #stoicism #mindparadox #selfmastery #documentary"
    )

    if DRY_RUN:
        print(f"[DRY_RUN] Long render tamamlandı ({total_duration / 60:.1f} dk), YouTube yüklemesi atlandı.")
    else:
        upload_to_youtube(
            video_path=final_mp4,
            title=content.get("title", "Why Nothing You Achieve Ever Feels Enough"),
            description=full_description,
            tags=content.get("tags", ["psychology", "stoicism", "documentary"]),
            thumbnail_path=thumb_jpg,
        )
    return content.get("topic", content.get("title", "long-topic"))


def main() -> None:
    try:
        used_topics = load_used_topics()
        if MODE == "long":
            new_topic = run_long_pipeline(used_topics)
        else:
            new_topic = run_short_pipeline(used_topics)
        if DRY_RUN:
            print(f"[DRY_RUN] Konu hafızaya eklenmedi: {new_topic}")
        else:
            save_used_topic(new_topic)
            print(f"İşlem tamamlandı. Hafızaya eklenen konu: {new_topic}")
    finally:
        shutil.rmtree(WORK_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
