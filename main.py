import asyncio
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import edge_tts
import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

# ==============================================================================
# MIND PARADOX DAILY - Automated YouTube Shorts & Long Documentary Engine
# ==============================================================================

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "")
YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID", "")
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN", "")
MODE = os.environ.get("MODE", "short").strip().lower()  # "short" or "long"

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

USED_TOPICS_FILE = Path("used_topics.txt")
WORK_DIR = Path(tempfile.mkdtemp(prefix="mind_paradox_"))


def load_used_topics() -> list[str]:
    if not USED_TOPICS_FILE.exists():
        return []
    return [line.strip() for line in USED_TOPICS_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]


def save_used_topic(topic: str) -> None:
    clean_topic = topic.replace("\n", " ").strip()
    if not clean_topic:
        return
    with USED_TOPICS_FILE.open("a", encoding="utf-8") as f:
        f.write(clean_topic + "\n")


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


def call_gemini_json(prompt: str) -> dict:
    """Calls Gemini API with automatic fallback model and backoff for 503/timeouts."""
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY environment variable is missing.")

    last_err = None
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.85,
            "responseMimeType": "application/json",
        },
    }

    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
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


def generate_short_content(used_topics: list[str]) -> dict:
    recent = ", ".join(used_topics[-40:]) if used_topics else "None yet"
    prompt = f"""
You are an elite viral YouTube Shorts scriptwriter for the English channel "MIND PARADOX DAILY"
(dark psychology, stoicism, cognitive biases, silent human habits, mental traps).

STRICT RULES FOR VIRAL RETENTION:
1. Length: EXACTLY 65 to 78 words total (targets 25-30 seconds at +8% speech rate).
2. First 3 Seconds Hook: Start IMMEDIATELY with a shocking truth or sharp question. NO greetings, NO "Welcome back", NO slow intros.
3. Seamless Loop: The VERY LAST sentence must grammatically and logically flow directly into the VERY FIRST sentence so viewers rewatch without realizing the video restarted.
   Example: End with "...and that exact trap is the reason why" -> Start with "you keep sabotaging your own peace."
4. Visuals: Provide EXACTLY 8 short Pixabay stock-video search queries (2-4 English words each, dark/moody/cinematic vibe) for fast ~3.3s scene cuts.
5. Keywords: List 8-12 impactful single words from the script that should be highlighted in bright gold in captions.
6. Never repeat these previously used topics: [{recent}]

Return STRICT JSON with this exact schema:
{{
  "topic": "Short internal topic name",
  "title": "Curiosity-driven emotional Shorts title under 65 chars (no academic jargon) #shorts #psychology",
  "description": "2-sentence intriguing description without spoilers.",
  "engagement_question": "One sharp reflective question for the comments section.",
  "tags": ["psychology", "dark psychology", "stoicism", "mindset", "human behavior", "shorts"],
  "script": "Full 65-78 word narration script with seamless loop structure.",
  "highlight_words": ["word1", "word2", "word3"],
  "visual_queries": ["dark alley silhouette", "chess pieces moody", "clock ticking close up", "lonely person rain", "shadow hand", "brain neon dark", "mirror reflection dark", "city night fog"]
}}
"""
    return call_gemini_json(prompt)


def generate_long_content(used_topics: list[str]) -> dict:
    recent = ", ".join(used_topics[-40:]) if used_topics else "None yet"
    prompt = f"""
You are a master documentary scriptwriter for the English channel "MIND PARADOX DAILY"
(dark psychology, stoicism, emotional emptiness, mental loops, self-mastery).

STRICT RULES FOR 10-11 MINUTE HIGH-RETENTION DOCUMENTARIES:
1. Emotion-Focused Title: NO academic or clinical jargon in the title (avoid "Hedonic Treadmill", "Diderot Effect", etc.). Focus directly on the viewer's lived feeling, exhaustion, or silent struggle.
2. High-CTR Thumbnail Hook: Provide a 1 to 2 word punchy uppercase thumbnail phrase (e.g. "NEVER ENOUGH", "MIND TRAP", "SILENT CAGE").
3. Act 1 (First 60 Seconds): NO dry definitions. Drop the viewer straight into a painfully relatable daily scene and make a crystal-clear promise of what will shift in their mind by the end of the video.
4. Structure: Exactly 5 acts totaling ~1,550 to 1,750 words (about 10-11 minutes spoken). Each act must have 300-360 words and 4 dark cinematic Pixabay search queries (20 total scenes).
5. Never repeat these previously used topics: [{recent}]

Return STRICT JSON with this exact schema:
{{
  "topic": "Short internal topic name",
  "title": "Compelling emotional documentary title under 75 chars",
  "thumbnail_text": "TWO WORDS MAX",
  "thumbnail_query": "dark moody silhouette dramatic lighting",
  "description_intro": "2-3 compelling sentences explaining the core emotional shift.",
  "engagement_question": "Thought-provoking question to spark deep comments.",
  "tags": ["psychology documentary", "stoicism", "dark psychology", "self mastery", "mental clarity", "philosophy"],
  "acts": [
    {{
      "chapter_title": "The Hidden Loop",
      "narration": "300-360 words of deep, calm, gripping narration...",
      "visual_queries": ["query 1", "query 2", "query 3", "query 4"]
    }}
  ]
}}
"""
    return call_gemini_json(prompt)


async def synthesize_speech_with_boundaries(
    text: str, voice: str, rate: str, output_mp3: Path
) -> list[dict]:
    """Generates MP3 via Edge-TTS and returns word-level timing boundaries."""
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    boundaries = []
    with output_mp3.open("wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                boundaries.append(
                    {
                        "text": chunk["text"],
                        "start": chunk["offset"] / 10_000_000.0,
                        "end": (chunk["offset"] + chunk["duration"]) / 10_000_000.0,
                    }
                )
    return boundaries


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


def format_ass_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def format_timestamp(seconds: float) -> str:
    total = int(seconds)
    m = total // 60
    s = total % 60
    return f"{m:02d}:{s:02d}"


def build_dynamic_ass_subtitles(
    boundaries: list[dict],
    highlight_words: list[str],
    output_ass: Path,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
) -> None:
    """Creates fast 2-3 word dynamic .ass captions with gold keyword highlights."""
    highlight_set = {re.sub(r"[^a-z]", "", w.lower()) for w in highlight_words if w}

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,78,&H00FFFFFF,&H0000D7FF,&H00000000,&H80000000,-1,0,0,0,100,100,1,0,1,5,2,5,70,70,420,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    chunk_size = 3
    i = 0
    while i < len(boundaries):
        group = boundaries[i : i + chunk_size]
        # Prefer 2-word punchy breaks on punctuation
        if len(group) == 3 and re.search(r"[.,!?;:]$", group[1]["text"]):
            group = group[:2]
            i += 2
        else:
            i += len(group)

        start_ts = format_ass_time(group[0]["start"])
        end_ts = format_ass_time(max(group[-1]["end"], group[0]["start"] + 0.15))

        styled_tokens = []
        for item in group:
            raw_word = item["text"].strip()
            clean = re.sub(r"[^a-z]", "", raw_word.lower())
            display = raw_word.upper()
            if clean in highlight_set:
                styled_tokens.append(f"{{\c&H0000D7FF&}}{display}{{\c&H00FFFFFF&}}")
            else:
                styled_tokens.append(display)

        caption_text = " ".join(styled_tokens)
        lines.append(f"Dialogue: 0,{start_ts},{end_ts},Default,,0,0,0,,{caption_text}\n")

    output_ass.write_text("".join(lines), encoding="utf-8")


def download_pixabay_clip(query: str, index: int, vertical: bool) -> Path | None:
    """Downloads a dark atmospheric stock clip or image from Pixabay."""
    if not PIXABAY_API_KEY:
        return None
    try:
        video_url = "https://pixabay.com/api/videos/"
        params = {
            "key": PIXABAY_API_KEY,
            "q": query,
            "per_page": 6,
            "safesearch": "true",
        }
        resp = requests.get(video_url, params=params, timeout=25)
        if resp.ok:
            hits = resp.json().get("hits", [])
            if hits:
                choice = random.choice(hits[:5])
                videos = choice.get("videos", {})
                candidate = videos.get("medium") or videos.get("small") or videos.get("large")
                if candidate and candidate.get("url"):
                    out_path = WORK_DIR / f"clip_{index}.mp4"
                    with requests.get(candidate["url"], stream=True, timeout=60) as r:
                        r.raise_for_status()
                        with out_path.open("wb") as f:
                            shutil.copyfileobj(r.raw, f)
                    return out_path
    except Exception as err:
        print(f"Pixabay video uyarısı ({query}): {err}")

    # Fallback to Pixabay image
    try:
        img_url = "https://pixabay.com/api/"
        params = {
            "key": PIXABAY_API_KEY,
            "q": query,
            "image_type": "photo",
            "orientation": "vertical" if vertical else "horizontal",
            "per_page": 5,
            "safesearch": "true",
        }
        resp = requests.get(img_url, params=params, timeout=25)
        if resp.ok:
            hits = resp.json().get("hits", [])
            if hits:
                choice = random.choice(hits[:5])
                dl_url = choice.get("largeImageURL") or choice.get("webformatURL")
                if dl_url:
                    out_path = WORK_DIR / f"img_{index}.jpg"
                    with requests.get(dl_url, stream=True, timeout=45) as r:
                        r.raise_for_status()
                        with out_path.open("wb") as f:
                            shutil.copyfileobj(r.raw, f)
                    return out_path
    except Exception as err:
        print(f"Pixabay görsel uyarısı ({query}): {err}")

    return None


def create_fallback_dark_image(index: int, width: int, height: int) -> Path:
    img = Image.new("RGB", (width, height), (12, 14, 18))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        shade = int(10 + 18 * (1 - abs((y / height) - 0.5) * 2))
        draw.line([(0, y), (width, y)], fill=(shade, shade + 2, shade + 6))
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
) -> None:
    """Normalizes video/image into exact target resolution, duration, and dark grading."""
    is_image = media_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"eq=contrast={contrast:.2f}:brightness=-0.06:saturation={saturation:.2f},"
        f"vignette=PI/4,fps=30,format=yuv420p"
    )
    if is_image:
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1",
            "-i", str(media_path),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-an",
            str(output_mp4),
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-i", str(media_path),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-an",
            str(output_mp4),
        ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def generate_ambient_drone(duration: float, output_wav: Path) -> None:
    """Creates a unique subtle dark ambient frequency bed for each video."""
    base_freq = random.uniform(54.0, 68.0)
    harmonic_freq = base_freq * 1.5
    filter_complex = (
        f"sine=frequency={base_freq:.2f}:duration={duration:.2f}[a];"
        f"sine=frequency={harmonic_freq:.2f}:duration={duration:.2f}[b];"
        f"[a][b]amix=inputs=2:duration=longest,lowpass=f=180,volume=0.06"
    )
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"anullsrc=r=44100:cl=stereo:d={duration:.2f}",
        "-filter_complex", filter_complex,
        "-t", f"{duration:.2f}",
        str(output_wav),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def create_high_ctr_thumbnail(query: str, hook_text: str, output_jpg: Path) -> Path:
    """Generates a minimalist high-contrast 1280x720 thumbnail with giant 1-2 word text."""
    bg_path = download_pixabay_clip(query, 999, vertical=False)
    if bg_path and bg_path.suffix.lower() in {".jpg", ".jpeg", ".png"}:
        img = Image.open(bg_path).convert("RGB").resize((1280, 720))
    else:
        img = Image.new("RGB", (1280, 720), (10, 12, 16))

    img = ImageEnhance.Brightness(img).enhance(0.45)
    img = ImageEnhance.Contrast(img).enhance(1.35)
    img = img.filter(ImageFilter.GaussianBlur(radius=1.2))

    draw = ImageDraw.Draw(img)
    text = " ".join(hook_text.upper().split()[:2]) or "MIND TRAP"

    font = None
    for font_path in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]:
        if os.path.exists(font_path):
            font = ImageFont.truetype(font_path, 150)
            break
    if font is None:
        font = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = (1280 - tw) // 2
    y = (720 - th) // 2

    # Heavy black outline + bold gold fill
    for ox in range(-6, 7, 2):
        for oy in range(-6, 7, 2):
            draw.text((x + ox, y + oy), text, font=font, fill=(0, 0, 0))
    draw.text((x, y), text, font=font, fill=(255, 205, 56))

    img.save(output_jpg, "JPEG", quality=92)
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
    thumbnail_path: Path | None = None,
) -> str:
    youtube = get_youtube_service()
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:4900],
            "tags": tags[:15],
            "categoryId": "27",  # Education
            "defaultLanguage": "en",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    video_id = response["id"]
    print(f"YouTube yüklemesi tamamlandı! Video ID: {video_id}")

    if thumbnail_path and thumbnail_path.exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg"),
            ).execute()
            print("Kapak fotoğrafı (thumbnail) başarıyla yüklendi.")
        except Exception as err:
            print(f"Thumbnail yükleme uyarısı (hesap doğrulaması gerekebilir): {err}")

    return video_id


def concat_video_segments(segments: list[Path], output_mp4: Path) -> None:
    list_file = WORK_DIR / "concat_list.txt"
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
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_short_pipeline(used_topics: list[str]) -> str:
    content = generate_short_content(used_topics)
    voice = random.choice(VOICE_POOL)
    print(f"[SHORT] Konu: {content.get('topic')} | Ses: {voice}")

    voice_mp3 = WORK_DIR / "voice_short.mp3"
    boundaries = asyncio.run(
        synthesize_speech_with_boundaries(content["script"], voice, "+8%", voice_mp3)
    )
    total_duration = get_media_duration(voice_mp3)

    ass_path = WORK_DIR / "captions.ass"
    build_dynamic_ass_subtitles(
        boundaries, content.get("highlight_words", []), ass_path, 1080, 1920
    )

    queries = content.get("visual_queries", [])[:8]
    while len(queries) < 8:
        queries.append("dark moody shadow cinema")

    scene_dur = total_duration / len(queries)
    contrast = random.uniform(1.06, 1.16)
    saturation = random.uniform(0.75, 0.92)

    segments = []
    for idx, q in enumerate(queries):
        raw = download_pixabay_clip(q, idx, vertical=True) or create_fallback_dark_image(idx, 1080, 1920)
        seg = WORK_DIR / f"seg_{idx}.mp4"
        render_scene_segment(raw, scene_dur, seg, 1080, 1920, contrast, saturation)
        segments.append(seg)

    merged_video = WORK_DIR / "merged_short.mp4"
    concat_video_segments(segments, merged_video)

    drone_wav = WORK_DIR / "drone.wav"
    generate_ambient_drone(total_duration, drone_wav)

    final_mp4 = WORK_DIR / "final_short.mp4"
    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    cmd = [
        "ffmpeg", "-y",
        "-i", str(merged_video),
        "-i", str(voice_mp3),
        "-i", str(drone_wav),
        "-vf", f"ass='{ass_escaped}'",
        "-filter_complex", "[1:a]volume=1.15[v];[2:a]volume=0.85[bg];[v][bg]amix=inputs=2:duration=first[aout]",
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        str(final_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    base_desc = content.get("description", "")
    question = content.get("engagement_question", "Have you ever noticed this pattern in yourself? Comment below.")
    full_description = f"{base_desc}\n\n💬 {question}\n\n#shorts #psychology #mindset #stoicism"

    upload_to_youtube(
        video_path=final_mp4,
        title=content.get("title", "The Hidden Mind Paradox #shorts"),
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

    contrast = random.uniform(1.05, 1.15)
    saturation = random.uniform(0.72, 0.90)

    act_audios = []
    video_segments = []
    timestamps = []
    elapsed = 0.0
    clip_counter = 0

    for act_idx, act in enumerate(acts):
        chapter_title = act.get("chapter_title", f"Part {act_idx + 1}")
        timestamps.append(f"{format_timestamp(elapsed)} {chapter_title}")

        act_mp3 = WORK_DIR / f"act_{act_idx}.mp3"
        asyncio.run(synthesize_speech_with_boundaries(act["narration"], voice, "-4%", act_mp3))
        act_dur = get_media_duration(act_mp3)
        act_audios.append(act_mp3)
        elapsed += act_dur

        queries = act.get("visual_queries", ["dark cinematic fog"])[:4]
        per_clip = act_dur / max(len(queries), 1)
        for q in queries:
            raw = download_pixabay_clip(q, clip_counter, vertical=False) or create_fallback_dark_image(
                clip_counter, 1920, 1080
            )
            seg = WORK_DIR / f"long_seg_{clip_counter}.mp4"
            render_scene_segment(raw, per_clip, seg, 1920, 1080, contrast, saturation)
            video_segments.append(seg)
            clip_counter += 1

    # Merge audio acts
    audio_list = WORK_DIR / "audio_list.txt"
    audio_list.write_text("".join(f"file '{a.resolve()}'\n" for a in act_audios), encoding="utf-8")
    merged_audio = WORK_DIR / "merged_long_voice.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(audio_list), "-c", "copy", str(merged_audio)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    merged_video = WORK_DIR / "merged_long_video.mp4"
    concat_video_segments(video_segments, merged_video)

    total_duration = get_media_duration(merged_audio)
    drone_wav = WORK_DIR / "drone_long.wav"
    generate_ambient_drone(total_duration, drone_wav)

    final_mp4 = WORK_DIR / "final_long.mp4"
    cmd = [
        "ffmpeg", "-y",
        "-i", str(merged_video),
        "-i", str(merged_audio),
        "-i", str(drone_wav),
        "-filter_complex", "[1:a]volume=1.12[v];[2:a]volume=0.80[bg];[v][bg]amix=inputs=2:duration=first[aout]",
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        str(final_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    thumb_jpg = create_high_ctr_thumbnail(
        content.get("thumbnail_query", "dark moody shadow silhouette"),
        content.get("thumbnail_text", "MIND TRAP"),
        WORK_DIR / "thumbnail.jpg",
    )

    # Safe .get() fix preventing KeyError: 'description'
    intro = content.get("description_intro") or content.get("description", "")
    question = content.get("engagement_question", "Which part resonated with you the most? Share your thoughts below.")
    chapters_block = "\n".join(timestamps)
    full_description = (
        f"{intro}\n\n"
        f"⏱️ Chapters:\n{chapters_block}\n\n"
        f"💬 {question}\n\n"
        f"#psychology #stoicism #mindparadox #selfmastery"
    )

    upload_to_youtube(
        video_path=final_mp4,
        title=content.get("title", "Why Your Mind Never Lets You Rest"),
        description=full_description,
        tags=content.get("tags", ["psychology", "stoicism", "documentary"]),
        thumbnail_path=thumb_jpg,
    )
    return content.get("topic", content.get("title", "long-topic"))


def main():
    try:
        used_topics = load_used_topics()
        if MODE == "long":
            new_topic = run_long_pipeline(used_topics)
        else:
            new_topic = run_short_pipeline(used_topics)
        save_used_topic(new_topic)
        print(f"İşlem tamamlandı. Hafızaya eklenen konu: {new_topic}")
    finally:
        shutil.rmtree(WORK_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
