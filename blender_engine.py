"""
COSMIC PARADOX (V15) — Host Orchestrator for Headless Blender 4.5 LTS 3D Renders.

Auto-discovers Blender binary on macOS Apple Silicon (Metal GPU) or Linux CPU
(GitHub Actions), dispatches procedural 3D renders via `blender_scenes.py`,
encodes crisp H.264 MP4s with lanczos upscaling & clean minimal HUD overlays,
and exposes a 3D Cycles thumbnail generator matching `sim_engine.py` API style.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

VALID_BLENDER_SCENES = (
    "scale_showdown",
    "blackhole_dive",
    "gravity_crush",
    "exoplanet_flyby",
    "cosmic_collision",
)

SCRIPT_PATH = Path(__file__).resolve().parent / "blender_scenes.py"

FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Impact.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)


def find_blender_binary() -> Optional[str]:
    env_bin = os.environ.get("BLENDER_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    candidates = [
        Path.home() / ".local/share/blender-4.5.18/Blender.app/Contents/MacOS/Blender",
        Path("/Applications/Blender.app/Contents/MacOS/Blender"),
        Path.home() / ".cache/blender/blender-4.5.18-linux-x64/blender",
        Path("/usr/local/bin/blender"),
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    return shutil.which("blender")


def is_blender_available() -> bool:
    return find_blender_binary() is not None


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in FONT_CANDIDATES:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _create_hud_overlay_png(
    out_png: Path,
    width: int,
    height: int,
    badge: str = "",
    title: str = "",
    subtitle: str = "",
) -> Path:
    """Renders crisp transparent top-only sci-fi telemetry header without obscuring 3D CGI."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    is_vert = height > width

    if badge or title or subtitle:
        # Very subtle top vignette gradient for legibility
        grad_h = int(height * (0.20 if is_vert else 0.16))
        for y in range(grad_h):
            alpha = int(155 * (1.0 - y / grad_h) ** 1.7)
            draw.line([(0, y), (width, y)], fill=(3, 7, 18, alpha))

        cx = width // 2
        y_cur = int(height * (0.068 if is_vert else 0.045))

        if badge:
            bf = _load_font(int(width * (0.026 if is_vert else 0.014)))
            bt = badge.upper().strip()[:36]
            bb = draw.textbbox((0, 0), bt, font=bf)
            bw, bh = bb[2] - bb[0], bb[3] - bb[1]
            pad_x, pad_y = int(width * 0.024), int(bh * 0.55)
            rect = (cx - bw // 2 - pad_x, y_cur, cx + bw // 2 + pad_x, y_cur + bh + pad_y * 2)
            draw.rounded_rectangle(rect, radius=rect[3] - rect[1], fill=(0, 18, 38, 195), outline=(0, 229, 255, 220), width=2)
            draw.text((cx - bw // 2, y_cur + pad_y - bb[1]), bt, font=bf, fill=(108, 240, 255, 255))
            y_cur = rect[3] + int(height * 0.014)

        if title:
            tf = _load_font(int(width * (0.056 if is_vert else 0.028)))
            tt = title.upper().strip()[:34]
            tb = draw.textbbox((0, 0), tt, font=tf)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            tx = cx - tw // 2
            draw.text((tx + 3, y_cur + 4), tt, font=tf, fill=(0, 0, 0, 210))
            draw.text((tx, y_cur), tt, font=tf, fill=(255, 255, 255, 255))
            y_cur += th + int(height * 0.010)

        if subtitle:
            sf = _load_font(int(width * (0.030 if is_vert else 0.016)))
            st = subtitle.upper().strip()[:42]
            sb = draw.textbbox((0, 0), st, font=sf)
            sw = sb[2] - sb[0]
            draw.text((cx - sw // 2 + 2, y_cur + 2), st, font=sf, fill=(0, 0, 0, 195))
            draw.text((cx - sw // 2, y_cur), st, font=sf, fill=(255, 200, 72, 255))

    img.save(out_png)
    return out_png


def _run_blender_spec(spec: dict[str, Any], timeout_sec: int = 2400) -> subprocess.CompletedProcess[str]:
    blender_bin = find_blender_binary()
    if not blender_bin:
        raise RuntimeError("Blender 4.5 binary not found. Set BLENDER_BIN or install Blender 4.5.18 LTS.")
    if not SCRIPT_PATH.is_file():
        raise FileNotFoundError(f"blender_scenes.py missing at {SCRIPT_PATH}")

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(spec, tf, ensure_ascii=False, indent=2)
        spec_file = Path(tf.name)

    try:
        cmd = [
            blender_bin,
            "--background",
            "--factory-startup",
            "--python-exit-code", "1",
            "--python", str(SCRIPT_PATH),
            "--", str(spec_file),
        ]
        # Stream live frame progress lines so cloud logs show real render speed (no silent black box!)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        tail_lines: list[str] = []
        saved_count = 0
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                tail_lines.append(line.rstrip("\n"))
                if len(tail_lines) > 120:
                    tail_lines.pop(0)
                if "[BLENDER]" in line or "Error" in line or "Traceback" in line:
                    print(line.rstrip("\n"), flush=True)
                elif line.startswith("Saved:"):
                    saved_count += 1
                    if saved_count == 1 or saved_count % 20 == 0:
                        print(f"[BLENDER_PROGRESS] #{saved_count} {line.strip()}", flush=True)
            rc = proc.wait(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise RuntimeError(f"Blender render timed out after {timeout_sec}s (saved {saved_count} frames)")
        if rc != 0:
            raise RuntimeError(f"Blender render failed (exit {rc}):\n" + "\n".join(tail_lines[-50:]))
        return subprocess.CompletedProcess(cmd, rc, "\n".join(tail_lines), "")
    finally:
        spec_file.unlink(missing_ok=True)


def render_blender_video(
    spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 24,
    preview_dir: Optional[Path] = None,
    fade_duration: float = 0.0,
    crf: int = 19,
    samples_override: Optional[int] = None,
    render_scale_override: Optional[float] = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """
    Renders a procedural 3D Blender Cycles animation and encodes final H.264 MP4
    with crisp full-resolution HUD overlay & synced SFX cues.
    """
    is_mac = platform.system() == "Darwin"
    scene_type = str(spec.get("scene_type", "scale_showdown")).strip().lower()
    if scene_type not in VALID_BLENDER_SCENES:
        scene_type = "scale_showdown"

    # Internal render resolution & sample tuning:
    # - Local Apple M2 Pro Metal: full native resolution (1080x1920 / 1920x1080) @ 28 samples
    # - Linux CPU GitHub Actions: crisp 0.5x internal scale (540x960 / 960x540) @ 10-12 samples,
    #   frame_step=2 (12 unique 3D fps smoothly interpolated / doubled to 24fps) + lanczos upscale!
    if render_scale_override is not None:
        rscale = float(render_scale_override)
    else:
        rscale = 1.0 if is_mac else 0.40

    rw = max(320, int(round(width * rscale / 2.0)) * 2)
    rh = max(240, int(round(height * rscale / 2.0)) * 2)
    frame_step = int(spec.get("frame_step", 1 if is_mac else 3))
    samples = int(samples_override or spec.get("samples", 28 if is_mac else 4))
    render_fps = max(12, int(fps))

    with tempfile.TemporaryDirectory(prefix="blender_frames_") as tmp:
        tmp_dir = Path(tmp)
        frames_dir = tmp_dir / "frames"
        meta_path = tmp_dir / "meta.json"
        b_spec = dict(spec)
        b_spec.update(
            {
                "scene_type": scene_type,
                "render_mode": "frames",
                "width": rw,
                "height": rh,
                "fps": render_fps,
                "frame_step": frame_step,
                "samples": samples,
                "duration": float(duration),
                "output_dir": str(frames_dir),
                "meta_output": str(meta_path),
            }
        )
        print(
            f"[BLENDER_ENGINE] Rendering {scene_type} ({rw}x{rh} -> {width}x{height}, "
            f"dur={duration:.1f}s, fps={render_fps}, step={frame_step}, samples={samples})..."
        )
        _run_blender_spec(b_spec, timeout_sec=3600)

        pngs = sorted(frames_dir.glob("frame_*.png"))
        if not pngs:
            raise RuntimeError(f"Blender produced 0 frames in {frames_dir}")

        # Build sequential symlink/copy list so ffmpeg handles frame_step cleanly
        seq_dir = tmp_dir / "seq"
        seq_dir.mkdir(exist_ok=True)
        effective_fps = render_fps / float(frame_step)
        for idx, p in enumerate(pngs, start=1):
            os.symlink(p, seq_dir / f"s_{idx:05d}.png")

        # Save optional dry-run preview frames
        if preview_dir is not None:
            preview_dir.mkdir(parents=True, exist_ok=True)
            for tag, pos in (("start", 0), ("mid", len(pngs) // 2), ("end", len(pngs) - 1)):
                shutil.copy2(pngs[pos], preview_dir / f"blender_{scene_type}_{tag}.png")

        # Full-resolution crisp HUD header overlay
        hud_png = _create_hud_overlay_png(
            tmp_dir / "hud.png",
            width=width,
            height=height,
            badge=str(spec.get("badge", "")).strip(),
            title=str(spec.get("title", "")).strip(),
            subtitle=str(spec.get("subtitle", "")).strip(),
        )

        # Encode with lanczos upscale, subtle unsharp, smooth fps output & optional fade
        vf_parts = [f"scale={width}:{height}:flags=lanczos"]
        if rscale < 0.99:
            vf_parts.append("unsharp=5:5:0.45:5:5:0.0")
        vf_parts.append(f"fps={fps}")
        if fade_duration > 0.0:
            vf_parts.append(f"fade=t=in:st=0:d={fade_duration:.2f}")
            vf_parts.append(f"fade=t=out:st={max(0.1, duration - fade_duration):.2f}:d={fade_duration:.2f}")
        vchain = ",".join(vf_parts)

        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg", "-y",
            "-framerate", f"{effective_fps:.4f}",
            "-i", str(seq_dir / "s_%05d.png"),
            "-i", str(hud_png),
            "-filter_complex", f"[0:v]{vchain}[bg];[bg][1:v]overlay=0:0:format=auto[v]",
            "-map", "[v]",
            "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-fps_mode", "cfr", "-r", str(fps),
            "-movflags", "+faststart",
            str(output_mp4),
        ]
        ff = subprocess.run(cmd, capture_output=True, text=True)
        if ff.returncode != 0:
            raise RuntimeError(f"FFmpeg encode failed for Blender frames:\n{ff.stderr[-1500:]}")

        events: list[dict[str, Any]] = []
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                for ev in meta.get("events", []):
                    events.append(
                        {
                            "time": float(ev.get("time_frac", 0.0)) * float(duration),
                            "type": str(ev.get("type", "whoosh")),
                            "intensity": float(ev.get("intensity", 0.7)),
                        }
                    )
            except Exception:
                pass
        return output_mp4, events


def render_blender_thumbnail(
    spec: dict[str, Any],
    output_jpg: Path,
    width: int = 1280,
    height: int = 720,
    thumb_angle: str = "scale_contrast",
    samples_override: Optional[int] = None,
) -> Path:
    """Renders a high-sample 3D Cycles hero still ready for YouTube Thumbnails / A-B testing."""
    is_mac = platform.system() == "Darwin"
    scene_type = str(spec.get("scene_type", "blackhole_dive")).strip().lower()
    if scene_type not in VALID_BLENDER_SCENES:
        scene_type = "blackhole_dive"

    with tempfile.TemporaryDirectory(prefix="blender_thumb_") as tmp:
        out_png = Path(tmp) / "thumb_raw.png"
        b_spec = dict(spec)
        b_spec.update(
            {
                "scene_type": scene_type,
                "render_mode": "still",
                "width": width,
                "height": height,
                "fps": 24,
                "duration": 6.0,
                "still_frame": int(spec.get("still_frame", 80)),
                "thumb_angle": thumb_angle,
                "samples": int(samples_override or (48 if is_mac else 28)),
                "output_dir": tmp,
                "output_path": str(out_png),
            }
        )
        _run_blender_spec(b_spec, timeout_sec=600)
        if not out_png.is_file():
            raise RuntimeError(f"Blender still missing: {out_png}")

        output_jpg.parent.mkdir(parents=True, exist_ok=True)
        img = Image.open(out_png).convert("RGB")
        img.save(output_jpg, quality=95)
        return output_jpg
