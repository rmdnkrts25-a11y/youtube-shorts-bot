"""
COSMIC PARADOX V10 — Procedural 30fps Astrophysics Simulation & Motion-Graphics Engine.

Renders mathematically accurate, zero-slop 30fps animations (both 9:16 Shorts and 16:9
Long Documentaries) using vectorized NumPy + Pillow + raw-pipe FFmpeg on standard CPU ($0/mo).

Supported simulation engines:
  1. gravity_drop       — Live multi-world vacuum freefall race (y = 0.5 * g * t^2)
  2. time_dilation      — Relativistic dual-clock black hole / near-lightspeed warp
  3. scale_zoom         — Continuous logarithmic cosmic size comparator
  4. orbital_nbody      — Live RK4/Verlet gravitational N-body & spacetime curvature grid
  5. survival_gauge     — Extreme exoplanet atmosphere hazard & survival telemetry HUD
  6. telemetry_diagram  — Fern/Kurzgesagt animated data charts & planetary cross-sections
"""

from __future__ import annotations

import math
import random
import re
import subprocess
from pathlib import Path
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

VALID_SIM_TYPES = (
    "gravity_drop",
    "time_dilation",
    "scale_zoom",
    "orbital_nbody",
    "survival_gauge",
    "telemetry_diagram",
    "spectrum_scanner",
    "vs_showdown",
)

# High-contrast modern telemetry palette
BG_DEEP = (5, 8, 18)
CYAN = (0, 229, 255)
AMBER = (255, 184, 0)
CRIMSON = (255, 61, 107)
EMERALD = (100, 245, 155)
VIOLET = (166, 118, 255)
WHITE = (242, 247, 255)
MUTED = (145, 165, 198)
GLASS_BG = (11, 18, 34, 212)
GLASS_BORDER = (56, 189, 248, 130)

_FONT_CACHE: dict[tuple[bool, int], ImageFont.FreeTypeFont] = {}
_SPRITE_CACHE: dict[tuple[str, int], Image.Image] = {}


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    key = (bold, max(10, int(size)))
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                f = ImageFont.truetype(path, key[1])
                _FONT_CACHE[key] = f
                return f
            except Exception:
                continue
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def _parse_float(val: Any, default: float = 1.0) -> float:
    """Safely parses numbers even if LLM outputs commas, units, or suffixes (e.g. '5,400 MPH', '98%')."""
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else default
    s = str(val or "").strip().replace(",", "")
    m = re.search(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", s)
    if not m:
        return default
    try:
        v = float(m.group(0))
        return v if math.isfinite(v) else default
    except ValueError:
        return default


def _hex_to_rgb(hex_color: str, default: tuple[int, int, int] = CYAN) -> tuple[int, int, int]:
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return default


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _ease_in_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    if x < 0.5:
        return 4.0 * x * x * x
    return 1.0 - ((-2.0 * x + 2.0) ** 3) / 2.0


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_size: int,
    min_size: int = 16,
    bold: bool = True,
) -> tuple[ImageFont.FreeTypeFont, str]:
    clean = " ".join(str(text or "").split())
    for sz in range(max_size, min_size - 1, -2):
        f = _load_font(sz, bold=bold)
        bbox = draw.textbbox((0, 0), clean, font=f)
        if (bbox[2] - bbox[0]) <= max_width:
            return f, clean
    f = _load_font(min_size, bold=bold)
    while len(clean) > 4:
        bbox = draw.textbbox((0, 0), clean + "…", font=f)
        if (bbox[2] - bbox[0]) <= max_width:
            return f, clean + "…"
        clean = clean[:-1].rstrip()
    return f, clean


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    cx: float,
    y: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, ...],
    shadow: bool = True,
) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = int(round(cx - tw / 2.0))
    ty = int(round(y))
    if shadow:
        draw.text((tx + 2, ty + 2), text, font=font, fill=(0, 0, 0, 190))
    draw.text((tx, ty), text, font=font, fill=fill)
    return tw, th


def _build_cosmic_backdrop(
    width: int,
    height: int,
    accent_a: tuple[int, int, int] = (14, 52, 108),
    accent_b: tuple[int, int, int] = (68, 22, 92),
    seed: int = 2026,
    show_grid: bool = True,
) -> Image.Image:
    """Vectorized procedural deep-space backdrop with nebula blooms, stars, and telemetry grid."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    xn = xx / float(width)
    yn = yy / float(height)

    # Smooth multi-center radial nebula glow
    d1 = ((xn - 0.24) ** 2 + (yn - 0.28) ** 2) / 0.22
    d2 = ((xn - 0.78) ** 2 + (yn - 0.56) ** 2) / 0.28
    d3 = ((xn - 0.50) ** 2 + (yn - 0.42) ** 2) / 0.40
    g1 = np.exp(-d1)
    g2 = np.exp(-d2)
    g3 = np.exp(-d3)

    # Radial vignette to keep edges sleek and readable
    vig = np.clip(1.0 - 0.58 * ((xn - 0.5) ** 2 * 1.9 + (yn - 0.5) ** 2 * 1.5), 0.35, 1.0)

    r = (BG_DEEP[0] + accent_a[0] * g1 * 0.95 + accent_b[0] * g2 * 0.85 + 14.0 * g3) * vig
    g = (BG_DEEP[1] + accent_a[1] * g1 * 0.95 + accent_b[1] * g2 * 0.85 + 24.0 * g3) * vig
    b = (BG_DEEP[2] + accent_a[2] * g1 * 1.05 + accent_b[2] * g2 * 0.90 + 46.0 * g3) * vig

    arr = np.stack(
        [np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255)],
        axis=2,
    ).astype(np.uint8)

    img = Image.fromarray(arr, mode="RGB").convert("RGBA")

    # Crisp subtle scientific telemetry grid
    if show_grid:
        grid_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grid_layer)
        step = 90 if width <= 1200 else 100
        for gx in range(step, width, step):
            gd.line([(gx, 0), (gx, height)], fill=(70, 145, 220, 18), width=1)
        for gy in range(step, height, step):
            gd.line([(0, gy), (width, gy)], fill=(70, 145, 220, 18), width=1)
        img = Image.alpha_composite(img, grid_layer)

    # Crisp multi-tier procedural starfield
    star_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    sd = ImageDraw.Draw(star_layer)
    rng = random.Random(seed)
    n_stars = 210 if width <= 1200 else 280
    for _ in range(n_stars):
        sx = rng.randint(8, width - 8)
        sy = rng.randint(8, height - 8)
        tier = rng.random()
        if tier > 0.94:
            rad = 2
            col = rng.choice([(210, 240, 255, 225), (255, 232, 190, 215)])
            sd.ellipse([sx - 4, sy - 4, sx + 4, sy + 4], fill=(col[0], col[1], col[2], 42))
            sd.ellipse([sx - rad, sy - rad, sx + rad, sy + rad], fill=col)
        elif tier > 0.72:
            sd.ellipse([sx - 1, sy - 1, sx + 1, sy + 1], fill=(205, 226, 255, 165))
        else:
            sd.point((sx, sy), fill=(175, 200, 240, 110))
    img = Image.alpha_composite(img, star_layer)
    return img


def _make_planet_sprite(style: str, diameter: int) -> Image.Image:
    """Renders a 3D ray-shaded procedural celestial sprite with atmospheric limb bloom."""
    st = (style or "earth").strip().lower()
    d = max(24, min(640, int(diameter)))
    key = (st, d)
    if key in _SPRITE_CACHE:
        return _SPRITE_CACHE[key]

    pad = int(round(d * 0.42))
    size = d + pad * 2
    cx = cy = size / 2.0
    rad = d / 2.0

    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dx = (xx - cx) / max(1.0, rad)
    dy = (yy - cy) / max(1.0, rad)
    r2 = dx * dx + dy * dy
    dist = np.sqrt(r2)
    inside = r2 <= 1.0
    nz = np.sqrt(np.clip(1.0 - r2, 0.0, 1.0))

    # Directional studio rim + key lighting (top-left key, cool subtle ambient)
    lx, ly, lz = -0.48, -0.45, 0.75
    diff = np.clip(dx * lx + dy * ly + nz * lz, 0.0, 1.0)
    rim = np.power(np.clip(1.0 - nz, 0.0, 1.0), 2.8)

    # Procedural longitude/latitude texture bands without heavy noise loops
    lat = np.arcsin(np.clip(dy, -1.0, 1.0))
    lon = np.arctan2(dx, nz + 1e-4)
    band_wave = (
        0.5
        + 0.30 * np.sin(lat * 9.0 + 0.6 * np.sin(lon * 3.0))
        + 0.20 * np.cos(lat * 19.0 - 0.8 * np.cos(lon * 5.0))
    )
    swirl = 0.5 + 0.5 * np.sin(lon * 4.0 + lat * 6.0 + 1.2 * np.sin(lat * 11.0))

    # Style palettes: (base_rgb, band_rgb, glow_rgb, is_self_luminous)
    palettes: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], bool]] = {
        "earth": ((24, 118, 224), (66, 198, 128), (64, 196, 255), False),
        "mars": ((196, 78, 46), (235, 134, 82), (255, 120, 72), False),
        "moon": ((156, 164, 178), (212, 218, 228), (190, 206, 235), False),
        "jupiter": ((214, 156, 98), (242, 220, 184), (255, 190, 125), False),
        "saturn": ((228, 196, 126), (248, 232, 184), (255, 214, 135), False),
        "neptune": ((38, 92, 238), (94, 178, 255), (72, 160, 255), False),
        "uranus": ((110, 218, 232), (176, 244, 250), (112, 234, 248), False),
        "venus": ((228, 172, 86), (252, 218, 146), (255, 196, 108), False),
        "europa": ((196, 222, 240), (138, 182, 215), (120, 216, 255), False),
        "titan": ((214, 146, 58), (245, 188, 92), (255, 176, 74), False),
        "molten": ((218, 52, 24), (255, 178, 48), (255, 96, 36), True),
        "glass": ((38, 142, 244), (168, 235, 255), (0, 229, 255), False),
        "diamond": ((78, 118, 248), (192, 232, 255), (140, 206, 255), False),
        "sun": ((255, 156, 28), (255, 236, 140), (255, 182, 52), True),
        "hypergiant": ((255, 86, 26), (255, 196, 72), (255, 108, 34), True),
        "neutron": ((110, 232, 255), (242, 252, 255), (0, 229, 255), True),
        "pop3_star": ((95, 195, 255), (235, 248, 255), (60, 180, 255), True),
        "black_hole": ((4, 5, 10), (8, 10, 16), (255, 172, 46), True),
        "exoplanet": ((132, 74, 224), (224, 106, 188), (186, 98, 255), False),
    }
    base_c, band_c, glow_c, self_lit = palettes.get(st, palettes["exoplanet"])

    rgba = np.zeros((size, size, 4), dtype=np.float32)

    # Outer atmospheric / coronal bloom glow
    halo = np.exp(-np.clip((dist - 0.92) / 0.34, 0.0, 10.0) ** 2) * (dist >= 0.85)
    if st == "black_hole":
        # Bright golden photon ring + glowing tilted relativistic accretion halo (smooth edge taper prevents box clipping)
        edge_fade = np.clip((1.72 - np.maximum(np.abs(dx), np.abs(dy))) / 0.34, 0.0, 1.0)
        photon = np.exp(-((dist - 1.04) / 0.08) ** 2)
        disk_dist = np.sqrt((dx / 1.62) ** 2 + (dy / 0.38) ** 2)
        acc_disk = np.exp(-((disk_dist - 1.0) / 0.32) ** 2) * (dist > 0.95) * edge_fade
        doppler = np.clip(1.0 - 0.35 * (dx / 1.6), 0.55, 1.45)
        glow_strength = np.clip(photon * 1.25 + acc_disk * 0.95 * doppler + halo * 0.35 * edge_fade, 0.0, 1.35)
        rgba[..., 0] = np.clip(glow_c[0] * glow_strength + 255 * photon * 0.55, 0, 255)
        rgba[..., 1] = np.clip(glow_c[1] * glow_strength + 225 * photon * 0.45, 0, 255)
        rgba[..., 2] = np.clip(glow_c[2] * glow_strength + 130 * photon * 0.35, 0, 255)
        rgba[..., 3] = np.clip(glow_strength * 235.0, 0, 255)
        # Pitch-black shadow core
        rgba[inside, 0] = 3
        rgba[inside, 1] = 4
        rgba[inside, 2] = 9
        rgba[inside, 3] = 255
        # Front-crossing lensed accretion band across center
        front_band = np.exp(-((dy - 0.06 * np.cos(dx * 1.4)) / 0.11) ** 2) * np.exp(-((dx / 1.48) ** 2)) * edge_fade
        fb_m = front_band > 0.04
        rgba[fb_m, 0] = np.clip(rgba[fb_m, 0] + 255 * front_band[fb_m] * 0.95, 0, 255)
        rgba[fb_m, 1] = np.clip(rgba[fb_m, 1] + 210 * front_band[fb_m] * 0.85, 0, 255)
        rgba[fb_m, 2] = np.clip(rgba[fb_m, 2] + 125 * front_band[fb_m] * 0.65, 0, 255)
        rgba[fb_m, 3] = np.clip(np.maximum(rgba[fb_m, 3], front_band[fb_m] * 255), 0, 255)
    else:
        rgba[..., 0] = glow_c[0]
        rgba[..., 1] = glow_c[1]
        rgba[..., 2] = glow_c[2]
        rgba[..., 3] = np.clip(halo * (195.0 if self_lit else 115.0), 0, 255)

        mix = swirl if st in {"earth", "europa", "molten", "sun", "hypergiant"} else band_wave
        mix = np.clip(mix, 0.0, 1.0)
        sr = base_c[0] * (1.0 - mix) + band_c[0] * mix
        sg = base_c[1] * (1.0 - mix) + band_c[1] * mix
        sb = base_c[2] * (1.0 - mix) + band_c[2] * mix

        if self_lit:
            # Limb darkening for hot stars + blazing center
            limb = 0.68 + 0.42 * np.power(nz, 0.55)
            sr = sr * limb + 38.0 * np.power(nz, 2.0)
            sg = sg * limb + 34.0 * np.power(nz, 2.0)
            sb = sb * limb + 24.0 * np.power(nz, 2.0)
        else:
            shade = 0.14 + 0.92 * diff
            sr = sr * shade + glow_c[0] * rim * 0.55
            sg = sg * shade + glow_c[1] * rim * 0.55
            sb = sb * shade + glow_c[2] * rim * 0.55

        # Soft antialiased sphere boundary
        edge_alpha = np.clip((1.0 - dist) * (rad * 0.85), 0.0, 1.0)
        rgba[..., 0] = np.where(inside, np.clip(sr, 0, 255), rgba[..., 0])
        rgba[..., 1] = np.where(inside, np.clip(sg, 0, 255), rgba[..., 1])
        rgba[..., 2] = np.where(inside, np.clip(sb, 0, 255), rgba[..., 2])
        rgba[..., 3] = np.where(inside, np.maximum(rgba[..., 3], edge_alpha * 255.0), rgba[..., 3])

        # Saturn rings overlay
        if st == "saturn":
            # Tilted elliptical ring with front/back occlusion
            ang = -0.26
            rx = dx * math.cos(ang) - dy * math.sin(ang)
            ry = dx * math.sin(ang) + dy * math.cos(ang)
            r_ring = np.sqrt((rx / 1.95) ** 2 + (ry / 0.48) ** 2)
            in_ring = (r_ring >= 0.66) & (r_ring <= 1.02) & (~(inside & (ry < 0)))
            ring_tex = 0.65 + 0.35 * np.sin(r_ring * 38.0)
            ring_alpha = np.where(in_ring, np.clip(ring_tex * 210.0, 0, 230), 0.0)
            # Blend ring over sprite
            a_f = ring_alpha / 255.0
            rgba[..., 0] = rgba[..., 0] * (1.0 - a_f) + 240.0 * ring_tex * a_f
            rgba[..., 1] = rgba[..., 1] * (1.0 - a_f) + 216.0 * ring_tex * a_f
            rgba[..., 2] = rgba[..., 2] * (1.0 - a_f) + 162.0 * ring_tex * a_f
            rgba[..., 3] = np.clip(np.maximum(rgba[..., 3], ring_alpha), 0, 255)

    sprite = Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), mode="RGBA")
    if len(_SPRITE_CACHE) > 96:
        _SPRITE_CACHE.clear()
    _SPRITE_CACHE[key] = sprite
    return sprite


def _paste_sprite(canvas: Image.Image, sprite: Image.Image, cx: float, cy: float, target_d: Optional[int] = None) -> None:
    sp = sprite
    if target_d is not None:
        # Sprite includes 0.42*d padding on each side -> total = 1.84 * d
        scale_sz = max(12, int(round(target_d * 1.84)))
        if abs(scale_sz - sp.width) > 3:
            sp = sp.resize((scale_sz, scale_sz), Image.Resampling.BILINEAR)
    x0 = int(round(cx - sp.width / 2.0))
    y0 = int(round(cy - sp.height / 2.0))
    # Safely clip sprites overhanging any canvas edge (alpha_composite requires non-negative dest)
    src_x0 = max(0, -x0)
    src_y0 = max(0, -y0)
    dst_x0 = max(0, x0)
    dst_y0 = max(0, y0)
    src_x1 = min(sp.width, canvas.width - x0)
    src_y1 = min(sp.height, canvas.height - y0)
    if src_x1 <= src_x0 or src_y1 <= src_y0:
        return
    canvas.alpha_composite(sp, dest=(dst_x0, dst_y0), source=(src_x0, src_y0, src_x1, src_y1))


def _draw_hud_header(
    canvas: Image.Image,
    title: str,
    subtitle: str,
    width: int,
    height: int,
    accent: tuple[int, int, int] = CYAN,
) -> int:
    """Draws sleek frosted glass top telemetry HUD; returns bottom Y coordinate of header."""
    is_vert = height > width
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    if is_vert:
        margin_x = 46
        top_y = 104
        box_h = 152
        title_max = 52
        sub_sz = 24
    else:
        margin_x = 76
        top_y = 38
        box_h = 104
        title_max = 42
        sub_sz = 20

    x0, y0, x1, y1 = margin_x, top_y, width - margin_x, top_y + box_h
    d.rounded_rectangle([x0, y0, x1, y1], radius=22, fill=GLASS_BG, outline=(accent[0], accent[1], accent[2], 150), width=2)
    # Glowing accent bar on top edge
    d.rounded_rectangle([x0 + 28, y0, x1 - 28, y0 + 5], radius=3, fill=(accent[0], accent[1], accent[2], 235))

    t_font, t_clean = _fit_text(d, title.upper(), (x1 - x0) - 56, max_size=title_max, min_size=24, bold=True)
    _draw_centered_text(d, width / 2.0, y0 + (22 if is_vert else 14), t_clean, t_font, WHITE)

    s_font, s_clean = _fit_text(d, subtitle.upper(), (x1 - x0) - 64, max_size=sub_sz, min_size=15, bold=True)
    _draw_centered_text(d, width / 2.0, y0 + (96 if is_vert else 66), s_clean, s_font, (255, 200, 48, 245))

    canvas.alpha_composite(overlay)
    return y1


def _pipe_frames_to_mp4(
    frame_iter,
    width: int,
    height: int,
    fps: int,
    output_mp4: Path,
    preview_dir: Optional[Path] = None,
    preview_prefix: str = "sim",
    total_frames: int = 1,
    fade_duration: float = 0.0,
    crf: int = 19,
) -> Path:
    """Streams PIL RGBA/RGB frames directly into FFmpeg H.264 MP4 without writing temp PNGs."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)
    capture_indices = {
        0,
        max(1, int(total_frames * 0.25)),
        max(2, int(total_frames * 0.58)),
        max(3, int(total_frames * 0.88)),
    }

    dur_sec = total_frames / float(max(1, fps))
    vf_args: list[str] = []
    if fade_duration > 0.0 and dur_sec > fade_duration * 2.2:
        fo_st = max(0.05, dur_sec - fade_duration)
        vf_args = ["-vf", f"fade=t=in:st=0:d={fade_duration:.2f},fade=t=out:st={fo_st:.2f}:d={fade_duration:.2f}"]

    cmd = [
        "ffmpeg", "-y",
        "-loglevel", "error",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-s", f"{width}x{height}",
        "-pix_fmt", "rgb24",
        "-r", str(fps),
        "-i", "-",
        *vf_args,
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-an",
        str(output_mp4),
    ]
    err_log = output_mp4.with_suffix(".ffmpeg.err.log")
    with open(err_log, "wb") as err_fh:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_fh)
        assert proc.stdin is not None
        try:
            for idx, frame in enumerate(frame_iter):
                rgb = frame.convert("RGB") if frame.mode != "RGB" else frame
                if preview_dir is not None and idx in capture_indices:
                    rgb.save(preview_dir / f"{preview_prefix}_f{idx:04d}.png", "PNG")
                proc.stdin.write(rgb.tobytes())
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass
        rc = proc.wait()
    stderr_text = err_log.read_text(encoding="utf-8", errors="ignore") if err_log.exists() else ""
    err_log.unlink(missing_ok=True)
    if rc != 0:
        raise RuntimeError(f"sim_engine ffmpeg failed (rc={rc}): {stderr_text[-800:]}")
    return output_mp4


# ==============================================================================
# 1. GRAVITY DROP SIMULATOR (30fps Freefall Physics Race)
# ==============================================================================

def _render_gravity_drop(
    spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    fps: int,
    preview_dir: Optional[Path] = None,
) -> tuple[Path, list[dict[str, Any]]]:
    is_vert = height > width
    title = str(spec.get("title") or "100M GRAVITY DROP RACE")
    subtitle = str(spec.get("subtitle") or "VACUUM FREEFALL • LIVE TELEMETRY")
    drop_m = max(10.0, _parse_float(spec.get("drop_height_m"), 100.0))

    raw_worlds = list(spec.get("worlds") or [])
    if len(raw_worlds) < 3:
        raw_worlds = [
            {"name": "MOON", "g": 1.62, "style": "moon", "accent": "#B8C7E0"},
            {"name": "MARS", "g": 3.72, "style": "mars", "accent": "#FF7A48"},
            {"name": "EARTH", "g": 9.81, "style": "earth", "accent": "#00E5FF"},
            {"name": "JUPITER", "g": 24.79, "style": "jupiter", "accent": "#FFB800"},
            {"name": "SUN", "g": 274.0, "style": "sun", "accent": "#FF3D6B"},
        ]
    worlds = raw_worlds[:5]
    n_lanes = len(worlds)

    # Pre-compute true physical fall times: t = sqrt(2h / g)
    for idx_w, w in enumerate(worlds):
        w["name"] = str(w.get("name") or f"WORLD {idx_w + 1}")
        g_val = max(0.05, _parse_float(w.get("g"), 9.81))
        w["g"] = g_val
        w["t_hit"] = math.sqrt(2.0 * drop_m / g_val)
        w["v_hit_kmh"] = math.sqrt(2.0 * g_val * drop_m) * 3.6
        w["rgb"] = _hex_to_rgb(str(w.get("accent") or ""), CYAN)

    # Map real simulation time across ~82% of clip duration so slow worlds finish dramatically
    max_phys_t = max(w["t_hit"] for w in worlds)
    # Cap simulation clock so ultra-slow asteroids don't starve fast worlds
    sim_span = min(max_phys_t * 1.06, max(12.0, max_phys_t * 1.04))
    launch_delay = 0.0
    active_window = max(2.0, duration - launch_delay - 1.2)
    time_scale = sim_span / active_window

    # Pre-collect exact impact audio events (offset -0.18s to match instant Frame-0 launch!)
    sound_events: list[dict[str, Any]] = [{"time": 0.04, "type": "whoosh", "intensity": 0.78}]
    for w in worlds:
        vid_hit_t = max(0.08, (w["t_hit"] / max(1e-6, time_scale)) - 0.18)
        if 0.08 <= vid_hit_t < duration - 0.15:
            intensity = 1.0 if w["g"] >= 20.0 else (0.78 if w["g"] >= 8.0 else 0.58)
            sound_events.append({"time": vid_hit_t, "type": "boom" if w["g"] >= 80.0 else "impact", "intensity": intensity})

    backdrop = _build_cosmic_backdrop(width, height, accent_a=(12, 58, 122), accent_b=(92, 26, 78), seed=4101)
    hud_bottom = _draw_hud_header(backdrop, title, subtitle, width, height, accent=CYAN)

    # Arena layout (respecting Shorts caption zone at bottom!)
    arena_top = hud_bottom + (58 if is_vert else 36)
    arena_bottom = (1265 if is_vert else 915)
    left_pad = 104 if is_vert else 145
    right_pad = 54 if is_vert else 95
    lane_w = (width - left_pad - right_pad) / float(n_lanes)
    drop_top = arena_top + (164 if is_vert else 130)
    drop_bot = arena_bottom - (105 if is_vert else 85)
    drop_px = max(120.0, drop_bot - drop_top)

    # Draw static arena frame, height markers & planet headers onto cached backdrop
    static_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    sd = ImageDraw.Draw(static_layer)
    # Height ruler on left
    f_ruler = _load_font(20 if is_vert else 18, bold=True)
    sd.line([(left_pad - 24, drop_top), (left_pad - 24, drop_bot)], fill=(120, 175, 235, 130), width=2)
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        ry = int(round(drop_top + frac * drop_px))
        h_label = f"{int(round(drop_m * (1.0 - frac)))}m"
        sd.line([(left_pad - 32, ry), (width - right_pad, ry)], fill=(70, 130, 210, 38 if frac not in (0.0, 1.0) else 155), width=2 if frac == 1.0 else 1)
        sd.text((16 if is_vert else 46, ry - 11), h_label, font=f_ruler, fill=(165, 200, 240, 210))

    # Glowing ground impact bar
    sd.rounded_rectangle([left_pad - 12, drop_bot, width - right_pad + 12, drop_bot + 10], radius=5, fill=(0, 229, 255, 195))

    for i, w in enumerate(worlds):
        lx0 = int(round(left_pad + i * lane_w + 8))
        lx1 = int(round(left_pad + (i + 1) * lane_w - 8))
        lcx = (lx0 + lx1) / 2.0
        col = w["rgb"]
        inner_w = max(60, (lx1 - lx0) - 16)
        sd.rounded_rectangle([lx0, arena_top, lx1, arena_bottom], radius=16, fill=(10, 17, 32, 138), outline=(col[0], col[1], col[2], 78), width=2)
        sprite = _make_planet_sprite(str(w.get("style") or w["name"].lower()), 64 if is_vert else 56)
        _paste_sprite(backdrop, sprite, lcx, arena_top + (44 if is_vert else 36))
        nf, nc = _fit_text(sd, str(w["name"]).upper(), inner_w, max_size=25 if is_vert else 23, min_size=14, bold=True)
        _draw_centered_text(sd, lcx, arena_top + (82 if is_vert else 66), nc, nf, WHITE)
        gv = w["g"]
        if gv >= 1e9:
            g_str = f"{gv / 1e9:.1f}B m/s²"
        elif gv >= 1e6:
            g_str = f"{gv / 1e6:.1f}M m/s²"
        elif gv >= 1000:
            g_str = f"{gv / 1e3:.1f}K m/s²"
        elif gv >= 100:
            g_str = f"{gv:,.0f} m/s²"
        else:
            g_str = f"{gv:.2f} m/s²"
        gf, gc = _fit_text(sd, g_str, inner_w, max_size=19 if is_vert else 17, min_size=13, bold=False)
        _draw_centered_text(sd, lcx, arena_top + (112 if is_vert else 93), gc, gf, (col[0], col[1], col[2], 235))
        w["cx"] = lcx
        w["lx0"] = lx0
        w["lx1"] = lx1

    backdrop = Image.alpha_composite(backdrop, static_layer)
    total_frames = max(15, int(round(duration * fps)))
    f_timer = _load_font(24 if is_vert else 22, bold=True)
    f_stat = _load_font(20 if is_vert else 18, bold=True)
    f_clock = _load_font(28 if is_vert else 24, bold=True)

    def _gen():
        for fi in range(total_frames):
            vt = fi / float(fps)
            sim_t = (vt + 0.18) * time_scale
            frame = backdrop.copy()
            ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov)

            # Live global simulation stopwatch pill at top-right of arena
            clk_txt = f"T + {sim_t:05.2f}s"
            dr.rounded_rectangle([width - right_pad - 210, hud_bottom + 10, width - right_pad, hud_bottom + 48], radius=12, fill=(12, 22, 42, 220), outline=(0, 229, 255, 165), width=2)
            _draw_centered_text(dr, width - right_pad - 105, hud_bottom + 15, clk_txt, f_clock, CYAN, shadow=False)

            for w in worlds:
                cx = w["cx"]
                col = w["rgb"]
                t_hit = w["t_hit"]
                if sim_t <= 0.0:
                    frac = 0.0
                    cur_v = 0.0
                    hit = False
                    since_hit = -1.0
                elif sim_t < t_hit:
                    frac = min(1.0, (0.5 * w["g"] * sim_t * sim_t) / drop_m)
                    cur_v = w["g"] * sim_t * 3.6
                    hit = False
                    since_hit = -1.0
                else:
                    frac = 1.0
                    cur_v = w["v_hit_kmh"]
                    hit = True
                    since_hit = ((vt + 0.18) - (t_hit / max(1e-6, time_scale)))

                ball_r = 22 if is_vert else 17
                by = drop_top + frac * (drop_px - ball_r)

                # Glowing velocity motion trail (fades out cleanly within 0.45s after impact)
                trail_fade = 1.0 if not hit else max(0.0, 1.0 - (since_hit / 0.45))
                if frac > 0.01 and trail_fade > 0.02:
                    trail_len = min(by - drop_top, max(24.0, (by - drop_top) * 0.45)) * trail_fade
                    steps = 8
                    for st_i in range(steps):
                        a_t = int(175 * (1.0 - st_i / float(steps)) * trail_fade)
                        y_a = by - (st_i / float(steps)) * trail_len
                        y_b = by - ((st_i + 1) / float(steps)) * trail_len
                        w_t = max(2, int(ball_r * 1.15 * (1.0 - st_i / float(steps))))
                        dr.line([(cx, y_a), (cx, y_b)], fill=(col[0], col[1], col[2], a_t), width=w_t)

                # Impact shockwave flash ring
                if hit and 0.0 <= since_hit <= 0.65:
                    p = since_hit / 0.65
                    ring_r = int(round(ball_r + p * (lane_w * 0.44)))
                    ring_a = int(round(240 * (1.0 - p)))
                    dr.ellipse([cx - ring_r, drop_bot - ring_r * 0.45, cx + ring_r, drop_bot + ring_r * 0.45], outline=(col[0], col[1], col[2], ring_a), width=4)
                    if since_hit < 0.18:
                        fa = int(round(110 * (1.0 - since_hit / 0.18)))
                        dr.rounded_rectangle([w["lx0"] + 2, drop_top, w["lx1"] - 2, drop_bot], radius=10, fill=(col[0], col[1], col[2], fa))

                # Glowing test sphere
                dr.ellipse([cx - ball_r - 10, by - ball_r - 10, cx + ball_r + 10, by + ball_r + 10], fill=(col[0], col[1], col[2], 95))
                dr.ellipse([cx - ball_r, by - ball_r, cx + ball_r, by + ball_r], fill=col, outline=WHITE, width=2)
                dr.ellipse([cx - ball_r * 0.45, by - ball_r * 0.55, cx, by - ball_r * 0.1], fill=(255, 255, 255, 200))

                # Bottom telemetry readout per lane
                if hit:
                    t_lbl = f"{t_hit:.4f}s" if t_hit < 0.05 else f"{t_hit:.2f}s"
                    v_lbl = f"{cur_v:,.0f} km/h" if cur_v < 1e6 else f"{cur_v / 1.079e9:.2f}c"
                    _draw_centered_text(dr, cx, drop_bot + 20, t_lbl, f_timer, EMERALD)
                    _draw_centered_text(dr, cx, drop_bot + 54, v_lbl, f_stat, (215, 232, 255, 235))
                else:
                    v_lbl = f"{cur_v:,.0f} km/h"
                    _draw_centered_text(dr, cx, drop_bot + 22, f"{sim_t:.2f}s", f_timer, WHITE)
                    _draw_centered_text(dr, cx, drop_bot + 54, v_lbl, f_stat, (col[0], col[1], col[2], 215))

            frame.alpha_composite(ov)
            yield frame

    _pipe_frames_to_mp4(_gen(), width, height, fps, output_mp4, preview_dir=preview_dir, preview_prefix="gravity_drop", total_frames=total_frames)
    return output_mp4, sound_events


# ==============================================================================
# 2. TIME DILATION SIMULATOR (30fps Relativistic Dual Clock)
# ==============================================================================

def _render_time_dilation(
    spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    fps: int,
    preview_dir: Optional[Path] = None,
) -> tuple[Path, list[dict[str, Any]]]:
    is_vert = height > width
    title = str(spec.get("title") or "1 MINUTE NEAR A BLACK HOLE")
    subtitle = str(spec.get("subtitle") or "GRAVITATIONAL TIME DILATION • LIVE")
    left_label = str(spec.get("left_label") or "YOUR WATCH").upper()
    right_label = str(spec.get("right_label") or "EARTH CLOCK").upper()
    object_name = str(spec.get("object_name") or "EVENT HORIZON").upper()
    milestones = list(spec.get("milestones") or [])
    if len(milestones) < 3:
        milestones = [
            {"earth_years": 1.0, "label": "1 YEAR ON EARTH", "event": "APPROACHING PHOTON SPHERE"},
            {"earth_years": 85.0, "label": "85 YEARS ON EARTH", "event": "EVERYONE YOU KNOW GROWS OLD"},
            {"earth_years": 10000.0, "label": "10,000 YEARS", "event": "EMPIRES & LANGUAGES VANISH"},
            {"earth_years": 5000000000.0, "label": "5 BILLION YEARS", "event": "THE SUN SWALLOWS EARTH"},
        ]
    max_log_yrs = math.log10(max(10.0, _parse_float(milestones[-1].get("earth_years"), 1e9)))

    sound_events: list[dict[str, Any]] = []
    # Crisp accelerating relativistic clock ticks + milestone swells
    for sec in range(1, int(duration)):
        if sec % 2 == 1:
            sound_events.append({"time": float(sec), "type": "tick", "intensity": 0.45})
    for m_i in range(len(milestones)):
        mt = duration * ((m_i + 0.8) / float(len(milestones) + 0.5))
        sound_events.append({"time": mt, "type": "boom" if m_i == len(milestones) - 1 else "swell", "intensity": 0.85})

    backdrop = _build_cosmic_backdrop(width, height, accent_a=(66, 28, 112), accent_b=(110, 52, 16), seed=4202)
    hud_bottom = _draw_hud_header(backdrop, title, subtitle, width, height, accent=AMBER)
    bh_sprite = _make_planet_sprite("black_hole", 340 if is_vert else 290)

    total_frames = max(15, int(round(duration * fps)))
    f_lbl = _load_font(26 if is_vert else 24, bold=True)
    f_big = _load_font(44 if is_vert else 40, bold=True)
    f_sub = _load_font(22 if is_vert else 20, bold=True)
    f_ev = _load_font(28 if is_vert else 26, bold=True)

    def _fmt_earth_time(yrs: float) -> str:
        if yrs < 1.0 / 365.0:
            return f"{yrs * 8760.0:.1f} HRS"
        if yrs < 1.0:
            return f"{yrs * 365.0:.0f} DAYS"
        if yrs < 1_000.0:
            return f"{yrs:,.1f} YRS"
        if yrs < 1_000_000.0:
            return f"{yrs / 1_000.0:,.1f}K YRS"
        if yrs < 1_000_000_000.0:
            return f"{yrs / 1_000_000.0:,.2f}M YRS"
        return f"{yrs / 1_000_000_000.0:,.2f}B YRS"

    def _gen():
        for fi in range(total_frames):
            vt = fi / float(fps)
            p = min(1.0, vt / max(0.5, duration))
            frame = backdrop.copy()
            ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov)

            # Animated Black Hole + spacetime lensing rings in upper arena
            bh_cx = width / 2.0
            bh_cy = (hud_bottom + 216) if is_vert else (hud_bottom + 175)
            # Pulsing gravitational lensing waves
            for wi in range(4):
                phase = (vt * 0.65 + wi * 0.25) % 1.0
                rr = int(round(125 + phase * (185 if is_vert else 145)))
                ra = int(round(120 * (1.0 - phase)))
                dr.ellipse([bh_cx - rr, bh_cy - rr * 0.72, bh_cx + rr, bh_cy + rr * 0.72], outline=(255, 184, 0, ra), width=2)

            # Subtle rotation shimmer by compositing black hole sprite
            _paste_sprite(frame, bh_sprite, bh_cx, bh_cy)

            # Approaching glowing cyan probe spiraling closer to event horizon (instant Frame-0 momentum!)
            p_eff = min(1.0, (vt + 2.2) / max(1.0, duration + 2.2))
            ang = (vt + 1.4) * 3.1
            orbit_r = (210 if is_vert else 180) * (1.0 - 0.56 * _ease_in_out_cubic(p_eff))
            px = bh_cx + math.cos(ang) * orbit_r
            py = bh_cy + math.sin(ang) * orbit_r * 0.45
            dr.ellipse([px - 14, py - 14, px + 14, py + 14], fill=(0, 229, 255, 95))
            dr.ellipse([px - 6, py - 6, px + 6, py + 6], fill=CYAN, outline=WHITE, width=2)
            _draw_centered_text(dr, bh_cx, bh_cy + (202 if is_vert else 124), f"{object_name}  •  DILATION: {10.0 ** (p_eff * max_log_yrs):,.0f}x", f_sub, AMBER)

            # Dual Relativistic Clock Panels
            if is_vert:
                panel_y = hud_bottom + 465
                panel_h = 370
                gap = 26
                pw = (width - 92 - gap) // 2
                lx0, rx0 = 46, 46 + pw + gap
            else:
                panel_y = hud_bottom + 330
                panel_h = 295
                gap = 48
                pw = (width - 152 - gap) // 2
                lx0, rx0 = 76, 76 + pw + gap

            # Left Panel — Your Watch (Steady 1x)
            dr.rounded_rectangle([lx0, panel_y, lx0 + pw, panel_y + panel_h], radius=22, fill=GLASS_BG, outline=(0, 229, 255, 165), width=2)
            _draw_centered_text(dr, lx0 + pw / 2.0, panel_y + 20, left_label, f_lbl, CYAN)
            # Analog clock face left
            c_rad = 78 if is_vert else 66
            lcx, lcy = lx0 + pw / 2.0, panel_y + (165 if is_vert else 142)
            dr.ellipse([lcx - c_rad, lcy - c_rad, lcx + c_rad, lcy + c_rad], outline=(0, 229, 255, 190), width=4)
            for ti in range(12):
                a_m = ti * math.pi / 6.0
                dr.line([(lcx + math.sin(a_m) * (c_rad - 12), lcy - math.cos(a_m) * (c_rad - 12)), (lcx + math.sin(a_m) * (c_rad - 3), lcy - math.cos(a_m) * (c_rad - 3))], fill=(140, 220, 255, 180), width=2)
            sec_ang = (vt / 60.0) * 2.0 * math.pi
            dr.line([(lcx, lcy), (lcx + math.sin(sec_ang) * (c_rad - 16), lcy - math.cos(sec_ang) * (c_rad - 16))], fill=CYAN, width=5)
            dr.ellipse([lcx - 6, lcy - 6, lcx + 6, lcy + 6], fill=WHITE)
            _draw_centered_text(dr, lcx, panel_y + (278 if is_vert else 236), f"00:{int(vt):02d}.{int((vt % 1)*100):02d}", f_big, WHITE)

            # Right Panel — Earth Clock (Exponential Acceleration — already whipping on Frame 0!)
            earth_yrs = 10.0 ** (max(0.0, p_eff * max_log_yrs)) - 1.0
            dr.rounded_rectangle([rx0, panel_y, rx0 + pw, panel_y + panel_h], radius=22, fill=(28, 12, 22, 218), outline=(255, 61, 107, 195), width=2)
            _draw_centered_text(dr, rx0 + pw / 2.0, panel_y + 20, right_label, f_lbl, CRIMSON)
            rcx, rcy = rx0 + pw / 2.0, panel_y + (165 if is_vert else 142)
            dr.ellipse([rcx - c_rad, rcy - c_rad, rcx + c_rad, rcy + c_rad], outline=(255, 61, 107, 210), width=4)
            # Blurring spinning clock hands showing relativistic acceleration
            spin = ((vt + 1.8) ** 2.4) * 4.5
            for trail_k in range(5):
                ta = spin - trail_k * 0.28
                al = max(35, 235 - trail_k * 45)
                dr.line([(rcx, rcy), (rcx + math.sin(ta) * (c_rad - 14), rcy - math.cos(ta) * (c_rad - 14))], fill=(255, 184, 0, al), width=5 - trail_k // 2)
            dr.ellipse([rcx - 6, rcy - 6, rcx + 6, rcy + 6], fill=AMBER)
            e_txt = _fmt_earth_time(max(0.001, earth_yrs))
            ef, ec = _fit_text(dr, e_txt, pw - 28, max_size=42 if is_vert else 38, min_size=24)
            _draw_centered_text(dr, rcx, panel_y + (278 if is_vert else 236), ec, ef, AMBER)

            # Active cosmic epoch milestone bar below clocks
            m_idx = min(len(milestones) - 1, int(p * len(milestones)))
            cur_m = milestones[m_idx]
            bar_y = panel_y + panel_h + (26 if is_vert else 22)
            bar_h = 104 if is_vert else 82
            dr.rounded_rectangle([lx0, bar_y, rx0 + pw, bar_y + bar_h], radius=18, fill=(14, 22, 44, 225), outline=(255, 184, 0, 170), width=2)
            ev_font, ev_clean = _fit_text(dr, str(cur_m.get("event") or cur_m.get("label") or "").upper(), (rx0 + pw - lx0) - 44, max_size=30 if is_vert else 26, min_size=18)
            _draw_centered_text(dr, width / 2.0, bar_y + (18 if is_vert else 12), f"EPOCH: {str(cur_m.get('label') or '').upper()}", f_sub, AMBER)
            _draw_centered_text(dr, width / 2.0, bar_y + (54 if is_vert else 42), ev_clean, ev_font, WHITE)

            frame.alpha_composite(ov)
            yield frame

    _pipe_frames_to_mp4(_gen(), width, height, fps, output_mp4, preview_dir=preview_dir, preview_prefix="time_dilation", total_frames=total_frames)
    return output_mp4, sound_events


# ==============================================================================
# 3. LOGARITHMIC SCALE ZOOM SIMULATOR (30fps Universe Size Comparison)
# ==============================================================================

def _render_scale_zoom(
    spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    fps: int,
    preview_dir: Optional[Path] = None,
) -> tuple[Path, list[dict[str, Any]]]:
    is_vert = height > width
    title = str(spec.get("title") or "TRUE COSMIC SCALE COMPARISON")
    subtitle = str(spec.get("subtitle") or "EXACT LOGARITHMIC DIAMETER")
    raw_bodies = list(spec.get("bodies") or [])
    if len(raw_bodies) < 3:
        raw_bodies = [
            {"name": "EARTH", "diameter_km": 12742, "style": "earth", "fact": "12,742 KM"},
            {"name": "JUPITER", "diameter_km": 139820, "style": "jupiter", "fact": "11x EARTH"},
            {"name": "THE SUN", "diameter_km": 1392700, "style": "sun", "fact": "109x EARTH"},
            {"name": "UY SCUTI", "diameter_km": 2376000000, "style": "hypergiant", "fact": "1,700x SUN"},
            {"name": "TON 618", "diameter_km": 390000000000, "style": "black_hole", "fact": "66 BILLION SUNS"},
        ]
    bodies = sorted(raw_bodies[:6], key=lambda b: max(1.0, _parse_float(b.get("diameter_km"), 1000.0)))
    for idx_b, b in enumerate(bodies):
        b["name"] = str(b.get("name") or f"OBJECT {idx_b + 1}")
        b["d_km"] = max(1.0, _parse_float(b.get("diameter_km"), 12742.0))
        b["log_d"] = math.log10(b["d_km"])
        b["sprite"] = _make_planet_sprite(str(b.get("style") or "exoplanet"), 360)

    n = len(bodies)
    sound_events: list[dict[str, Any]] = []
    for bi in range(1, n):
        bt = duration * (bi / float(n))
        sound_events.append({"time": bt, "type": "boom" if bi == n - 1 else "whoosh", "intensity": 0.9 if bi == n - 1 else 0.7})

    backdrop = _build_cosmic_backdrop(width, height, accent_a=(18, 42, 108), accent_b=(96, 34, 48), seed=4303)
    hud_bottom = _draw_hud_header(backdrop, title, subtitle, width, height, accent=CYAN)

    arena_cy = (hud_bottom + 505) if is_vert else (hud_bottom + 365)
    base_hero_px = 420.0 if is_vert else 380.0
    total_frames = max(15, int(round(duration * fps)))
    f_name = _load_font(44 if is_vert else 40, bold=True)
    f_fact = _load_font(28 if is_vert else 24, bold=True)
    f_small = _load_font(22 if is_vert else 19, bold=True)

    def _gen():
        for fi in range(total_frames):
            vt = fi / float(fps)
            # Smooth stage progression starting with two bodies in immediate Frame-0 scale contrast
            prog = min(float(n - 1), 0.22 + (vt / max(0.5, duration * 0.92)) * max(0.5, float(n - 1) - 0.22))
            idx = min(n - 2, int(math.floor(prog)))
            local_t = _ease_in_out_cubic(prog - idx)

            # Camera viewport diameter (km) smoothly zooms out on a log10 scale
            cam_log_km = bodies[idx]["log_d"] * (1.0 - local_t) + bodies[idx + 1]["log_d"] * local_t
            cam_km = 10.0 ** cam_log_km

            frame = backdrop.copy()
            ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov)

            # Expanding reference rings to visualize zoom motion cleanly
            frac_log = cam_log_km - math.floor(cam_log_km)
            for rk in range(-1, 3):
                ring_px = int(round(base_hero_px * (0.28 * (2.6 ** (rk - frac_log)))))
                if 28 < ring_px < int(width * 0.92):
                    ra = int(round(65 * math.exp(-((ring_px - base_hero_px * 0.65) / 260.0) ** 2)))
                    dr.ellipse([width / 2.0 - ring_px, arena_cy - ring_px, width / 2.0 + ring_px, arena_cy + ring_px], outline=(0, 229, 255, max(12, ra)), width=1)

            # Draw active bodies at mathematically exact relative proportions!
            focus_idx = idx if local_t < 0.45 else idx + 1
            for bi in range(max(0, idx - 1), min(n, idx + 3)):
                b = bodies[bi]
                ratio = b["d_km"] / max(1e-6, cam_km)
                px_d = base_hero_px * ratio
                if px_d < 3.0 or px_d > width * 2.4:
                    continue
                # Offset horizontally slightly during transitions so both bodies are cleanly comparable
                rel_offset = (bi - prog) * (width * 0.36)
                bx = width / 2.0 + rel_offset
                if px_d >= 16.0:
                    max_d = int(min(width, height) * 0.92)
                    _paste_sprite(frame, b["sprite"], bx, arena_cy, target_d=int(min(px_d, max_d)))
                else:
                    # Tiny pinpoint indicator + leader arrow so viewer sees how microscopic Earth became!
                    dr.ellipse([bx - 5, arena_cy - 5, bx + 5, arena_cy + 5], fill=CYAN)
                    dr.line([(bx, arena_cy - 8), (bx, arena_cy - 54)], fill=CYAN, width=2)
                    _draw_centered_text(dr, bx, arena_cy - 84, b["name"].upper(), f_small, CYAN)

            # Hero telemetry card for the currently dominant cosmic object
            hero = bodies[focus_idx]
            card_y = (hud_bottom + 820) if is_vert else (hud_bottom + 615)
            card_h = 152 if is_vert else 120
            cx0, cx1 = (54 if is_vert else 240), (width - 54 if is_vert else width - 240)
            dr.rounded_rectangle([cx0, card_y, cx1, card_y + card_h], radius=20, fill=GLASS_BG, outline=(0, 229, 255, 175), width=2)
            _draw_centered_text(dr, width / 2.0, card_y + (16 if is_vert else 12), str(hero["name"]).upper(), f_name, WHITE)
            fact_str = str(hero.get("fact") or f"{hero['d_km']:,.0f} KM")
            _draw_centered_text(dr, width / 2.0, card_y + (76 if is_vert else 62), f"{fact_str}  •  DIAMETER: {cam_km:,.0f} KM", f_fact, AMBER)

            # Logarithmic progress bar
            bar_x0, bar_x1 = cx0 + 28, cx1 - 28
            bar_y = card_y + card_h - 20
            dr.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 8], radius=4, fill=(40, 62, 96, 180))
            fill_x = int(round(bar_x0 + (bar_x1 - bar_x0) * (prog / max(1.0, float(n - 1)))))
            dr.rounded_rectangle([bar_x0, bar_y, max(bar_x0 + 10, fill_x), bar_y + 8], radius=4, fill=CYAN)

            frame.alpha_composite(ov)
            yield frame

    _pipe_frames_to_mp4(_gen(), width, height, fps, output_mp4, preview_dir=preview_dir, preview_prefix="scale_zoom", total_frames=total_frames)
    return output_mp4, sound_events


# ==============================================================================
# 4. ORBITAL N-BODY & SPACETIME CURVATURE SIMULATOR (30fps Real Gravity Physics)
# ==============================================================================

def _render_orbital_nbody(
    spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    fps: int,
    preview_dir: Optional[Path] = None,
) -> tuple[Path, list[dict[str, Any]]]:
    is_vert = height > width
    scenario = str(spec.get("scenario") or "tidal_disruption").strip().lower()
    title = str(spec.get("title") or "BLACK HOLE TIDAL DISRUPTION")
    subtitle = str(spec.get("subtitle") or "LIVE N-BODY GRAVITY SIMULATION")
    primary_lbl = str(spec.get("primary_label") or "SUPERMASSIVE BLACK HOLE").upper()
    secondary_lbl = str(spec.get("secondary_label") or "PASSING STAR").upper()

    total_frames = max(15, int(round(duration * fps)))
    backdrop = _build_cosmic_backdrop(width, height, accent_a=(18, 48, 118), accent_b=(92, 22, 68), seed=4404, show_grid=False)
    hud_bottom = _draw_hud_header(backdrop, title, subtitle, width, height, accent=CYAN)

    cx = width / 2.0
    cy = (hud_bottom + 495) if is_vert else (hud_bottom + 365)
    scale_px = 390.0 if is_vert else 360.0

    # Pre-simulate particle/body trajectories deterministically with Leapfrog physics!
    rng = np.random.default_rng(4404)
    n_particles = 140
    sound_events: list[dict[str, Any]] = [
        {"time": 0.25, "type": "whoosh", "intensity": 0.7},
        {"time": duration * 0.52, "type": "swell", "intensity": 0.85},
        {"time": duration * 0.78, "type": "boom", "intensity": 0.95},
    ]

    bh_sprite = _make_planet_sprite("black_hole", 180 if is_vert else 155)
    star_sprite = _make_planet_sprite("sun", 84 if is_vert else 74)
    earth_sprite = _make_planet_sprite("earth", 52 if is_vert else 46)
    rogue_sprite = _make_planet_sprite("molten", 96 if is_vert else 84)

    # Setup initial particle cloud for tidal disruption
    p_ang = rng.uniform(0, 2 * np.pi, n_particles)
    p_rad = rng.uniform(0.01, 0.14, n_particles)
    px = -0.82 + p_rad * np.cos(p_ang)
    py = -0.52 + p_rad * np.sin(p_ang)
    vx = np.full(n_particles, 0.88) + rng.normal(0, 0.04, n_particles)
    vy = np.full(n_particles, 0.22) + rng.normal(0, 0.04, n_particles)
    GM = 0.42
    dt = 0.018

    # Pre-built spacetime mesh coordinates in normalized [-1.15..1.15]
    grid_n = 15
    gx_vals = np.linspace(-1.15, 1.15, grid_n)
    gy_vals = np.linspace(-1.05, 1.05, grid_n)

    f_tag = _load_font(23 if is_vert else 20, bold=True)
    f_stat = _load_font(26 if is_vert else 22, bold=True)
    trail_hist: list[tuple[float, float]] = []

    def _draw_spacetime_grid(dr: ImageDraw.ImageDraw, wells: list[tuple[float, float, float]], wave_t: float = 0.0) -> None:
        pts = np.zeros((grid_n, grid_n, 2), dtype=np.float32)
        for iy, yv in enumerate(gy_vals):
            for ix, xv in enumerate(gx_vals):
                wx, wy = xv, yv
                dip = 0.0
                for (mx, my, strength) in wells:
                    dx = wx - mx
                    dy = wy - my
                    r2 = dx * dx + dy * dy + 0.045
                    pull = strength / r2
                    wx -= dx * min(0.45, pull * 0.09)
                    wy -= dy * min(0.45, pull * 0.09)
                    dip += min(0.42, pull * 0.14)
                if wave_t > 0.0:
                    rr = math.hypot(xv, yv)
                    dip += 0.03 * math.sin(rr * 18.0 - wave_t * 10.0) * math.exp(-rr * 0.8)
                # Perspective tilt
                sx = cx + wx * scale_px
                sy = cy + (wy * 0.68 + dip) * scale_px
                pts[iy, ix, 0] = sx
                pts[iy, ix, 1] = sy
        for iy in range(grid_n):
            line_pts = [(float(pts[iy, ix, 0]), float(pts[iy, ix, 1])) for ix in range(grid_n)]
            dr.line(line_pts, fill=(40, 155, 245, 58), width=1)
        for ix in range(grid_n):
            line_pts = [(float(pts[iy, ix, 0]), float(pts[iy, ix, 1])) for iy in range(grid_n)]
            dr.line(line_pts, fill=(40, 155, 245, 58), width=1)

    # Pre-step tidal disruption Leapfrog physics so Frame 0 immediately shows dramatic plasma stretching
    if scenario == "tidal_disruption":
        for _ in range(28):
            r2 = px * px + py * py + 0.012
            inv_r3 = 1.0 / (r2 * np.sqrt(r2))
            vx += (-GM * px * inv_r3) * dt
            vy += (-GM * py * inv_r3) * dt
            px += vx * dt
            py += vy * dt

    def _gen():
        nonlocal px, py, vx, vy
        for fi in range(total_frames):
            vt = fi / float(fps)
            p = min(1.0, vt / max(0.5, duration))
            frame = backdrop.copy()
            ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov)

            if scenario == "binary_merger":
                # Two black holes inspiraling -> merging at p_eff=0.78 -> gravitational wave ringdown!
                p_eff = min(1.0, 0.14 + 0.86 * p)
                merge_p = min(1.0, p_eff / 0.78)
                sep = 0.62 * ((1.0 - merge_p) ** 0.55)
                ang = 18.0 * (1.0 - (1.0 - merge_p) ** 0.65)
                b1x, b1y = sep * math.cos(ang), sep * math.sin(ang) * 0.72
                b2x, b2y = -b1x, -b1y
                _draw_spacetime_grid(dr, [(b1x, b1y, 0.35), (b2x, b2y, 0.35)], wave_t=vt * (1.5 + 2.5 * merge_p))
                # Expanding gravitational wave rings
                for wi in range(5):
                    wp = (vt * (0.7 + 0.8 * merge_p) + wi * 0.2) % 1.0
                    rr = int(round(50 + wp * scale_px * 1.15))
                    ra = int(round(135 * (1.0 - wp)))
                    dr.ellipse([cx - rr, cy - rr * 0.68, cx + rr, cy + rr * 0.68], outline=(0, 229, 255, ra), width=3)
                if p_eff < 0.78:
                    _paste_sprite(frame, bh_sprite, cx + b1x * scale_px, cy + b1y * scale_px * 0.68, target_d=96)
                    _paste_sprite(frame, bh_sprite, cx + b2x * scale_px, cy + b2y * scale_px * 0.68, target_d=88)
                    status_txt = f"INSPIRAL VELOCITY: {0.18 + 0.52 * merge_p:.2f}c  •  FREQ: {int(35 + 280 * merge_p)} Hz"
                else:
                    ring_p = (p_eff - 0.78) / 0.22
                    flash_r = int(round(80 + ring_p * 420))
                    dr.ellipse([cx - flash_r, cy - flash_r * 0.7, cx + flash_r, cy + flash_r * 0.7], outline=(255, 220, 120, int(230 * (1.0 - ring_p))), width=8)
                    _paste_sprite(frame, bh_sprite, cx, cy, target_d=152)
                    status_txt = "MERGER COMPLETE  •  3 SOLAR MASSES CONVERTED TO PURE ENERGY"
            elif scenario == "rogue_flyby":
                # Rogue giant slices past the Sun & ejects Earth from habitable orbit!
                rx = -1.1 + 2.25 * p
                ry = -0.35 + 0.70 * p
                _draw_spacetime_grid(dr, [(0.0, 0.0, 0.38), (rx, ry, 0.48)])
                # Original circular Earth orbit dashed ring
                er_px = int(round(0.48 * scale_px))
                dr.ellipse([cx - er_px, cy - er_px * 0.68, cx + er_px, cy + er_px * 0.68], outline=(0, 229, 255, 95), width=2)
                if p < 0.45:
                    ea = p * 7.5
                    ex, ey = 0.48 * math.cos(ea), 0.48 * math.sin(ea)
                    temp_c = 15
                else:
                    ep = (p - 0.45) / 0.55
                    ea = 0.45 * 7.5
                    ex = 0.48 * math.cos(ea) + ep * 1.15
                    ey = 0.48 * math.sin(ea) - ep * 0.65
                    temp_c = int(15 - 255 * _ease_out_cubic(ep))
                trail_hist.append((cx + ex * scale_px, cy + ey * scale_px * 0.68))
                if len(trail_hist) > 4:
                    dr.line(trail_hist[-55:], fill=(0, 229, 255, 190), width=4)
                _paste_sprite(frame, star_sprite, cx, cy, target_d=88)
                _paste_sprite(frame, earth_sprite, cx + ex * scale_px, cy + ey * scale_px * 0.68, target_d=46)
                _paste_sprite(frame, rogue_sprite, cx + rx * scale_px, cy + ry * scale_px * 0.68, target_d=94)
                status_txt = f"EARTH SURFACE TEMP: {temp_c:+d}°C  •  {'ORBIT STABLE' if p < 0.45 else 'EJECTED INTO INTERSTELLAR VOID'}"
            else:
                # Default: Tidal Disruption (Spaghettification of a star by a supermassive black hole)
                for _ in range(2):
                    r2 = px * px + py * py + 0.012
                    inv_r3 = 1.0 / (r2 * np.sqrt(r2))
                    ax = -GM * px * inv_r3
                    ay = -GM * py * inv_r3
                    vx += ax * dt
                    vy += ay * dt
                    px += vx * dt
                    py += vy * dt
                    # Slight energy dissipation near event horizon to form glowing accretion vortex
                    r_cur = np.sqrt(px * px + py * py)
                    near = r_cur < 0.28
                    vx[near] *= 0.992
                    vy[near] *= 0.992

                _draw_spacetime_grid(dr, [(0.0, 0.0, 0.55)])
                # Render glowing tidal stream particles
                for k in range(n_particles):
                    sx = cx + float(px[k]) * scale_px
                    sy = cy + float(py[k]) * scale_px * 0.68
                    if 0 <= sx < width and 0 <= sy < height:
                        dist_c = math.hypot(float(px[k]), float(py[k]))
                        if dist_c < 0.14:
                            continue
                        col = (255, 220, 120, 230) if dist_c < 0.36 else (255, 122, 48, 210)
                        rad_p = 5 if dist_c < 0.38 else 4
                        dr.ellipse([sx - rad_p - 3, sy - rad_p - 3, sx + rad_p + 3, sy + rad_p + 3], fill=(col[0], col[1], col[2], 55))
                        dr.ellipse([sx - rad_p, sy - rad_p, sx + rad_p, sy + rad_p], fill=col)

                _paste_sprite(frame, bh_sprite, cx, cy, target_d=148)
                if p < 0.25:
                    status_txt = f"{secondary_lbl} APPROACHING ROCHE LIMIT"
                elif p < 0.68:
                    status_txt = "TIDAL SHEAR ACTIVE  •  STAR STRETCHING INTO PLASMA STREAM"
                else:
                    status_txt = "ACCRETION FLARE PEAK  •  OUTSHINING 10 BILLION SUNS"

            # Bottom Live Telemetry Bar (above Shorts captions zone!)
            bar_y = (hud_bottom + 845) if is_vert else (hud_bottom + 650)
            bx0, bx1 = (46 if is_vert else 120), (width - 46 if is_vert else width - 120)
            dr.rounded_rectangle([bx0, bar_y, bx1, bar_y + (110 if is_vert else 86)], radius=18, fill=GLASS_BG, outline=(0, 229, 255, 165), width=2)
            _draw_centered_text(dr, width / 2.0, bar_y + (14 if is_vert else 10), f"{primary_lbl}  VS  {secondary_lbl}", f_tag, CYAN)
            sf, sc = _fit_text(dr, status_txt, (bx1 - bx0) - 40, max_size=26 if is_vert else 22, min_size=16)
            _draw_centered_text(dr, width / 2.0, bar_y + (56 if is_vert else 44), sc, sf, AMBER)

            frame.alpha_composite(ov)
            yield frame

    _pipe_frames_to_mp4(_gen(), width, height, fps, output_mp4, preview_dir=preview_dir, preview_prefix="orbital_nbody", total_frames=total_frames)
    return output_mp4, sound_events


# ==============================================================================
# 5. SURVIVAL GAUGE & EXTREME PLANET STRESS-TEST (30fps Hostile Physics HUD)
# ==============================================================================

def _render_survival_gauge(
    spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    fps: int,
    preview_dir: Optional[Path] = None,
) -> tuple[Path, list[dict[str, Any]]]:
    is_vert = height > width
    title = str(spec.get("title") or "SURVIVAL TEST: WASP-76B")
    subtitle = str(spec.get("subtitle") or "EXTREME EXOPLANET TELEMETRY")
    planet_style = str(spec.get("planet_style") or "molten")
    survival_text = str(spec.get("survival_text") or "0.002 SECONDS").upper()
    hazards = list(spec.get("hazards") or [])
    if len(hazards) < 3:
        hazards = [
            {"label": "TEMPERATURE", "value": "4,350 °F", "pct": 98, "color": "#FF3D6B"},
            {"label": "IRON WIND", "value": "10,000 MPH", "pct": 94, "color": "#FFB800"},
            {"label": "RADIATION", "value": "LETHAL X-RAY", "pct": 91, "color": "#00E5FF"},
        ]
    hazards = hazards[:4]

    sound_events = [
        {"time": 0.2, "type": "whoosh", "intensity": 0.75},
        {"time": duration * 0.45, "type": "swell", "intensity": 0.8},
        {"time": duration * 0.72, "type": "boom", "intensity": 1.0},
    ]

    backdrop = _build_cosmic_backdrop(width, height, accent_a=(98, 20, 38), accent_b=(18, 42, 92), seed=4505)
    hud_bottom = _draw_hud_header(backdrop, title, subtitle, width, height, accent=CRIMSON)
    p_sprite = _make_planet_sprite(planet_style, 260 if is_vert else 240)

    # Pre-seed high-velocity atmospheric hazard particles
    rng = random.Random(4505)
    particles = [
        {
            "x": rng.uniform(0, width),
            "y": rng.uniform(hud_bottom, height * 0.72),
            "vx": rng.uniform(520, 1180),
            "vy": rng.uniform(180, 420),
            "len": rng.uniform(28, 72),
            "col": _hex_to_rgb(str(hazards[rng.randint(0, len(hazards) - 1)].get("color") or "#FF3D6B"), CRIMSON),
        }
        for _ in range(75)
    ]

    total_frames = max(15, int(round(duration * fps)))
    f_big = _load_font(48 if is_vert else 42, bold=True)
    f_lbl = _load_font(24 if is_vert else 21, bold=True)
    f_val = _load_font(26 if is_vert else 23, bold=True)

    def _gen():
        for fi in range(total_frames):
            vt = fi / float(fps)
            p = min(1.0, vt / max(0.5, duration))
            frame = backdrop.copy()
            ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov)

            # High-velocity hazard particle streaks (molten iron / glass rain / diamond wind)
            for pt in particles:
                px = (pt["x"] + pt["vx"] * vt) % (width + 120) - 60
                py = hud_bottom + ((pt["y"] - hud_bottom + pt["vy"] * vt) % (height * 0.62))
                c = pt["col"]
                dr.line([(px, py), (px - pt["len"], py - pt["len"] * 0.35)], fill=(c[0], c[1], c[2], 140), width=3)

            if is_vert:
                # Planet + Survival Integrity Ring side-by-side in upper arena
                p_cx, p_cy = width * 0.30, hud_bottom + 225
                r_cx, r_cy = width * 0.72, hud_bottom + 225
                ring_r = 122
                bar_top = hud_bottom + 465
                bx0, bx1 = 56, width - 56
                row_h = 112
            else:
                p_cx, p_cy = width * 0.22, hud_bottom + 250
                r_cx, r_cy = width * 0.22, hud_bottom + 555
                ring_r = 102
                bar_top = hud_bottom + 145
                bx0, bx1 = int(width * 0.42), width - 85
                row_h = 126

            _paste_sprite(frame, p_sprite, p_cx, p_cy)

            # Animated Survival Integrity Gauge (100% -> 0% at p=0.72)
            integrity = max(0.0, 1.0 - _ease_in_out_cubic(min(1.0, p / 0.72)))
            ring_col = EMERALD if integrity > 0.55 else (AMBER if integrity > 0.22 else CRIMSON)
            dr.ellipse([r_cx - ring_r - 12, r_cy - ring_r - 12, r_cx + ring_r + 12, r_cy + ring_r + 12], fill=(10, 16, 30, 200))
            dr.arc([r_cx - ring_r, r_cy - ring_r, r_cx + ring_r, r_cy + ring_r], start=0, end=360, fill=(45, 62, 90, 160), width=16)
            if integrity > 0.01:
                dr.arc([r_cx - ring_r, r_cy - ring_r, r_cx + ring_r, r_cy + ring_r], start=-90, end=-90 + int(360 * integrity), fill=ring_col, width=16)
            _draw_centered_text(dr, r_cx, r_cy - 36, f"{int(round(integrity * 100))}%", f_big, ring_col)
            _draw_centered_text(dr, r_cx, r_cy + 26, "SUIT INTEGRITY", f_lbl, MUTED)

            # Survival time stamp banner once failure hits
            if p >= 0.70:
                pulse = 0.7 + 0.3 * math.sin(vt * 14.0)
                alert_y = (hud_bottom + 382) if is_vert else (hud_bottom + 688)
                dr.rounded_rectangle([bx0, alert_y, bx1, alert_y + 64], radius=14, fill=(140, 18, 42, int(225 * pulse)), outline=CRIMSON, width=2)
                _draw_centered_text(dr, (bx0 + bx1) / 2.0, alert_y + 15, f"MAX SURVIVAL TIME: {survival_text}", f_val, WHITE)

            # Animated Hazard Telemetry Bars
            for hi, hz in enumerate(hazards):
                ry = bar_top + hi * row_h
                c = _hex_to_rgb(str(hz.get("color") or "#FF3D6B"), CRIMSON)
                delay = hi * 0.14
                hp = _ease_out_cubic(min(1.0, max(0.0, (p - delay) / 0.42)))
                target_pct = max(0.08, min(1.0, _parse_float(hz.get("pct"), 85.0) / 100.0))
                cur_pct = target_pct * hp

                dr.rounded_rectangle([bx0, ry, bx1, ry + row_h - 18], radius=16, fill=GLASS_BG, outline=(c[0], c[1], c[2], 125), width=2)
                dr.text((bx0 + 22, ry + 14), str(hz.get("label") or "HAZARD").upper(), font=f_lbl, fill=WHITE)
                v_str = str(hz.get("value") or "EXTREME").upper()
                vb = dr.textbbox((0, 0), v_str, font=f_val)
                dr.text((bx1 - 22 - (vb[2] - vb[0]), ry + 12), v_str, font=f_val, fill=c)

                track_x0, track_x1 = bx0 + 22, bx1 - 22
                track_y = ry + (56 if is_vert else 62)
                dr.rounded_rectangle([track_x0, track_y, track_x1, track_y + 20], radius=10, fill=(28, 42, 68, 200))
                fill_x = int(round(track_x0 + (track_x1 - track_x0) * cur_pct))
                if fill_x > track_x0 + 8:
                    dr.rounded_rectangle([track_x0, track_y, fill_x, track_y + 20], radius=10, fill=c)
                    dr.ellipse([fill_x - 10, track_y - 2, fill_x + 10, track_y + 22], fill=WHITE)

            frame.alpha_composite(ov)
            yield frame

    _pipe_frames_to_mp4(_gen(), width, height, fps, output_mp4, preview_dir=preview_dir, preview_prefix="survival_gauge", total_frames=total_frames)
    return output_mp4, sound_events


# ==============================================================================
# 6. FERN / KURZGESAGT ANIMATED TELEMETRY DIAGRAM (Bar Race / Planetary Depth)
# ==============================================================================

def _render_telemetry_diagram(
    spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    fps: int,
    preview_dir: Optional[Path] = None,
) -> tuple[Path, list[dict[str, Any]]]:
    is_vert = height > width
    title = str(spec.get("title") or "COSMIC EXTREMES DATA BREAKDOWN")
    subtitle = str(spec.get("subtitle") or "VERIFIED ASTROPHYSICAL MEASUREMENTS")
    chart_type = str(spec.get("chart_type") or "bar_race").strip().lower()
    items = list(spec.get("items") or [])
    if len(items) < 3:
        items = [
            {"label": "EARTH HURRICANE", "value_num": 190, "value_str": "190 MPH", "color": "#4CC9F0", "note": "Category 5"},
            {"label": "JUPITER RED SPOT", "value_num": 400, "value_str": "400 MPH", "color": "#FFB800", "note": "300-Year Storm"},
            {"label": "NEPTUNE JET STREAM", "value_num": 1300, "value_str": "1,300 MPH", "color": "#A676FF", "note": "Supersonic"},
            {"label": "HD 189733B GLASS WIND", "value_num": 5400, "value_str": "5,400 MPH", "color": "#FF3D6B", "note": "7x Speed of Sound"},
        ]
    items = items[:5]

    use_log = False
    nums = [max(1e-3, _parse_float(it.get("value_num"), 10.0)) for it in items]
    if max(nums) / max(1e-3, min(nums)) > 60.0:
        use_log = True
    log_min = math.log10(min(nums)) - 0.35
    log_max = math.log10(max(nums))
    lin_max = max(nums)

    sound_events = [
        {"time": duration * ((i + 0.5) / float(len(items) + 1)), "type": "tick" if i < len(items) - 1 else "boom", "intensity": 0.65 if i < len(items) - 1 else 0.92}
        for i in range(len(items))
    ]

    backdrop = _build_cosmic_backdrop(width, height, accent_a=(14, 56, 114), accent_b=(32, 24, 96), seed=4606)
    hud_bottom = _draw_hud_header(backdrop, title, subtitle, width, height, accent=CYAN)

    total_frames = max(15, int(round(duration * fps)))
    f_lbl = _load_font(26 if is_vert else 25, bold=True)
    f_val = _load_font(30 if is_vert else 28, bold=True)
    f_note = _load_font(20 if is_vert else 19, bold=False)

    bx0 = 52 if is_vert else 110
    bx1 = width - (52 if is_vert else 110)
    top_y = hud_bottom + (52 if is_vert else 48)
    avail_h = (1245 - top_y) if is_vert else (935 - top_y)
    row_h = min(176 if is_vert else 148, avail_h // max(1, len(items)))

    def _gen():
        for fi in range(total_frames):
            vt = fi / float(fps)
            p = min(1.0, vt / max(0.5, duration))
            frame = backdrop.copy()
            ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov)

            if chart_type == "depth_layers":
                # Animated cross-section depth scanner descending through layers
                probe_y = top_y + _ease_in_out_cubic(p) * (row_h * len(items) - 20)
                for i, it in enumerate(items):
                    ry0 = top_y + i * row_h
                    ry1 = ry0 + row_h - 10
                    col = _hex_to_rgb(str(it.get("color") or "#00E5FF"), CYAN)
                    active = ry0 <= probe_y <= ry1
                    dr.rounded_rectangle(
                        [bx0, ry0, bx1, ry1], radius=16,
                        fill=(col[0] // 5, col[1] // 5, col[2] // 4, 215 if active else 155),
                        outline=(col[0], col[1], col[2], 245 if active else 110),
                        width=3 if active else 2,
                    )
                    dr.text((bx0 + 28, ry0 + 18), str(it.get("label") or f"LAYER {i+1}").upper(), font=f_lbl, fill=WHITE)
                    dr.text((bx0 + 28, ry0 + 58), str(it.get("note") or ""), font=f_note, fill=MUTED)
                    vs = str(it.get("value_str") or "")
                    vb = dr.textbbox((0, 0), vs, font=f_val)
                    dr.text((bx1 - 28 - (vb[2] - vb[0]), ry0 + 30), vs, font=f_val, fill=col)
                # Glowing descending depth laser beam
                dr.line([(bx0 - 14, probe_y), (bx1 + 14, probe_y)], fill=(0, 229, 255, 220), width=4)
                dr.ellipse([bx0 - 22, probe_y - 8, bx0 - 6, probe_y + 8], fill=WHITE, outline=CYAN, width=2)
            else:
                # Sequential animated telemetry bar chart (auto-log scaling when spanning orders of magnitude)
                for i, it in enumerate(items):
                    ry0 = top_y + i * row_h
                    ry1 = ry0 + row_h - 18
                    col = _hex_to_rgb(str(it.get("color") or "#00E5FF"), CYAN)
                    start_p = i * (0.62 / float(len(items)))
                    bp = _ease_out_cubic(min(1.0, max(0.0, (p - start_p) / 0.34)))
                    val_n = nums[i]
                    if use_log:
                        frac = max(0.10, (math.log10(val_n) - log_min) / max(0.5, log_max - log_min))
                    else:
                        frac = max(0.08, val_n / max(1e-3, lin_max))
                    bar_frac = frac * bp

                    dr.rounded_rectangle([bx0, ry0, bx1, ry1], radius=18, fill=GLASS_BG, outline=(col[0], col[1], col[2], 130 if bp > 0.05 else 45), width=2)
                    lf, lc = _fit_text(dr, str(it.get("label") or f"ITEM {i+1}").upper(), int((bx1 - bx0) * 0.56), max_size=26 if is_vert else 24, min_size=17)
                    dr.text((bx0 + 24, ry0 + 14), lc, font=lf, fill=WHITE)
                    vs = str(it.get("value_str") or f"{val_n:,.0f}")
                    vb = dr.textbbox((0, 0), vs, font=f_val)
                    dr.text((bx1 - 24 - (vb[2] - vb[0]), ry0 + 12), vs, font=f_val, fill=col if bp > 0.1 else MUTED)

                    tx0, tx1 = bx0 + 24, bx1 - 24
                    ty = ry0 + (58 if is_vert else 54)
                    bar_h = 26 if is_vert else 24
                    dr.rounded_rectangle([tx0, ty, tx1, ty + bar_h], radius=12, fill=(24, 38, 64, 195))
                    fx = int(round(tx0 + (tx1 - tx0) * bar_frac))
                    if fx > tx0 + 10:
                        dr.rounded_rectangle([tx0, ty, fx, ty + bar_h], radius=12, fill=col)
                        dr.ellipse([fx - 12, ty - 2, fx + 12, ty + bar_h + 2], fill=WHITE)
                    note_txt = str(it.get("note") or "").strip()
                    if note_txt and bp > 0.45:
                        dr.text((bx0 + 24, ty + bar_h + 10), note_txt, font=f_note, fill=MUTED)

            frame.alpha_composite(ov)
            yield frame

    _pipe_frames_to_mp4(_gen(), width, height, fps, output_mp4, preview_dir=preview_dir, preview_prefix="telemetry_diagram", total_frames=total_frames)
    return output_mp4, sound_events


# ==============================================================================
# ENGINE 7 — JWST SPECTROSCOPIC CHEMICAL & REDSHIFT SCANNER
# ==============================================================================

def _draw_jwst_hex_mirror(dr: ImageDraw.ImageDraw, cx: float, cy: float, r_tile: float) -> None:
    """Draws a crisp 7-tile golden hexagonal JWST primary mirror cluster."""
    offsets = [(0.0, 0.0)]
    for k in range(6):
        ang = math.radians(k * 60 + 30)
        offsets.append((math.cos(ang) * r_tile * 1.82, math.sin(ang) * r_tile * 1.82))
    for ox, oy in offsets:
        pts = [
            (cx + ox + math.cos(math.radians(a * 60)) * (r_tile * 0.90),
             cy + oy + math.sin(math.radians(a * 60)) * (r_tile * 0.90))
            for a in range(6)
        ]
        fill_c = (242, 184, 34, 240) if (ox, oy) != (0.0, 0.0) else (12, 18, 32, 245)
        out_c = (255, 234, 150, 255) if (ox, oy) != (0.0, 0.0) else (250, 204, 21, 220)
        dr.polygon(pts, fill=fill_c, outline=out_c)


def _render_spectrum_scanner(
    spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    fps: int,
    preview_dir: Optional[Path] = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """Renders an animated JWST NIRSpec 0.6-5.3 um emission/absorption scanner locking onto chemical peaks."""
    is_vert = height > width
    title = str(spec.get("title") or "JWST NIRSPEC CHEMICAL SCAN").upper()
    subtitle = str(spec.get("subtitle") or "SPOT THE MISSING ELEMENT").upper()
    target_name = str(spec.get("target_name") or "GN-Z11 HEBE (z = 10.6)").upper()
    target_style = str(spec.get("target_style") or "pop3_star").lower()
    peaks = list(spec.get("peaks") or [])
    if len(peaks) < 3:
        peaks = [
            {"label": "HYDROGEN (H-ALPHA)", "pos": 0.22, "strength": 0.92, "status": "EXTREME PEAK", "color": "#00E5FF"},
            {"label": "HELIUM-II (1640 A)", "pos": 0.46, "strength": 0.84, "status": "PRISTINE GAS", "color": "#FFB800"},
            {"label": "OXYGEN [O III]", "pos": 0.70, "strength": 0.03, "status": "0.00% DETECTED", "color": "#FF3D6B"},
            {"label": "HEAVY METALS", "pos": 0.88, "strength": 0.02, "status": "ZERO METALS", "color": "#FF3D6B"},
        ]
    peaks = peaks[:4]
    parsed_peaks: list[dict[str, Any]] = []
    for idx_p, pk in enumerate(peaks):
        pos = max(0.08, min(0.92, _parse_float(pk.get("pos"), 0.18 + idx_p * 0.22)))
        strength = max(0.01, min(1.0, _parse_float(pk.get("strength"), 0.5)))
        col = _hex_to_rgb(str(pk.get("color") or ("#FF3D6B" if strength < 0.12 else "#00E5FF")), CYAN)
        parsed_peaks.append(
            {
                "label": str(pk.get("label") or f"BAND {idx_p+1}").upper(),
                "pos": pos,
                "strength": strength,
                "status": str(pk.get("status") or ("0.00%" if strength < 0.12 else "DETECTED")).upper(),
                "color": col,
            }
        )
    parsed_peaks.sort(key=lambda d: d["pos"])

    scan_dur = max(0.8, duration * 0.82)
    sound_events = [
        {
            "time": scan_dur * pk["pos"],
            "type": "boom" if pk["strength"] < 0.12 else "tick",
            "intensity": 0.85,
        }
        for pk in parsed_peaks
    ]

    backdrop = _build_cosmic_backdrop(width, height, accent_a=(12, 54, 128), accent_b=(68, 22, 108), seed=7307)
    hud_bottom = _draw_hud_header(backdrop, title, subtitle, width, height, accent=CYAN)

    # Paste target sprite on left of target bar
    sprite_d = 108 if is_vert else 100
    target_sp = _make_planet_sprite(target_style, sprite_d)
    pad_x = 52 if is_vert else 100
    bar_y0 = hud_bottom + (26 if is_vert else 22)
    bar_h = 148 if is_vert else 132
    bar_y1 = bar_y0 + bar_h
    target_cx = pad_x + (92 if is_vert else 100)
    target_cy = (bar_y0 + bar_y1) * 0.5
    mirror_cx = width - pad_x - (86 if is_vert else 102)
    mirror_cy = target_cy

    # Precompute smooth spectral curve points across graph width
    gx0 = pad_x + 28
    gx1 = width - pad_x - 28
    gy0 = bar_y1 + (46 if is_vert else 40)
    graph_h = (390 if is_vert else 330)
    gy1 = gy0 + graph_h
    base_y = gy1 - 56
    usable_peak_h = graph_h - 102
    n_pts = 220
    xs_norm = np.linspace(0.0, 1.0, n_pts)
    ys_amp = 0.045 + 0.020 * np.sin(xs_norm * 47.0) + 0.012 * np.cos(xs_norm * 89.0 + 1.1)
    for pk in parsed_peaks:
        width_sig = 0.026 if pk["strength"] >= 0.12 else 0.032
        ys_amp += pk["strength"] * 0.90 * np.exp(-0.5 * ((xs_norm - pk["pos"]) / width_sig) ** 2)
    ys_amp = np.clip(ys_amp, 0.01, 1.0)
    curve_pts = [
        (float(gx0 + xn * (gx1 - gx0)), float(base_y - ya * usable_peak_h))
        for xn, ya in zip(xs_norm, ys_amp)
    ]

    # Readout cards box beneath graph (stays safely <= y=1260 on vertical, <= 940 on landscape)
    cards_y0 = gy1 + (28 if is_vert else 24)
    cards_bottom_limit = 1260 if is_vert else 960
    card_avail_h = max(160, cards_bottom_limit - cards_y0)
    f_t = _load_font(28 if is_vert else 26, bold=True)
    f_axis = _load_font(19 if is_vert else 18, bold=False)
    f_clbl = _load_font(24 if is_vert else 23, bold=True)
    f_cval = _load_font(24 if is_vert else 22, bold=True)
    f_tag = _load_font(20 if is_vert else 18, bold=True)

    total_frames = max(15, int(round(duration * fps)))

    def _gen():
        for fi in range(total_frames):
            vt = fi / float(fps)
            scan_p = min(1.0, vt / scan_dur)
            pulse = 0.5 + 0.5 * math.sin(vt * 7.5)
            frame = backdrop.copy()
            ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov)

            # Target & JWST mirror telemetry header bar
            dr.rounded_rectangle([pad_x, bar_y0, width - pad_x, bar_y1], radius=20, fill=GLASS_BG, outline=GLASS_BORDER, width=2)
            # Pulsing scan beam connecting JWST golden mirror to target
            beam_alpha = int(85 + 95 * pulse)
            dr.line([(mirror_cx - 42, mirror_cy), (target_cx + 46, target_cy)], fill=(250, 204, 21, beam_alpha // 2), width=16)
            dr.line([(mirror_cx - 42, mirror_cy), (target_cx + 46, target_cy)], fill=(0, 229, 255, beam_alpha), width=4)
            _draw_jwst_hex_mirror(dr, mirror_cx, mirror_cy, 19 if is_vert else 18)

            mid_tx = (target_cx + mirror_cx) * 0.5
            tf, tclean = _fit_text(dr, target_name, int(mirror_cx - target_cx - 170), max_size=28 if is_vert else 27, min_size=18)
            _draw_centered_text(dr, mid_tx, bar_y0 + (26 if is_vert else 20), tclean, tf, WHITE)
            _draw_centered_text(
                dr, mid_tx, bar_y0 + (76 if is_vert else 66),
                f"SCAN {int(round(scan_p * 100)):3d}%  •  NIRSPEC",
                f_tag, AMBER if scan_p < 1.0 else EMERALD,
            )

            # Main frosted-glass spectrum oscilloscope frame
            dr.rounded_rectangle([pad_x, gy0 - 16, width - pad_x, gy1], radius=20, fill=GLASS_BG, outline=GLASS_BORDER, width=2)
            for k in range(1, 5):
                gy_line = gy0 + int((base_y - gy0) * (k / 5.0))
                dr.line([(gx0, gy_line), (gx1, gy_line)], fill=(56, 120, 180, 38), width=1)
            dr.line([(gx0, base_y), (gx1, base_y)], fill=(120, 180, 235, 110), width=2)
            # Wavelength ticks (0.6 - 5.3 um)
            for wl_i, wl_txt in enumerate(["0.6 um", "1.8 um", "3.0 um", "4.2 um", "5.3 um NIRSPEC"]):
                wx = gx0 + (gx1 - gx0) * (wl_i / 4.0)
                if wl_i == 4:
                    wb = dr.textbbox((0, 0), wl_txt, font=f_axis)
                    dr.text((gx1 - (wb[2] - wb[0]), base_y + 12), wl_txt, font=f_axis, fill=MUTED)
                else:
                    dr.text((wx, base_y + 12), wl_txt, font=f_axis, fill=MUTED)

            # Dimmed preview trace + glowing scanned trace
            dr.line(curve_pts, fill=(90, 130, 175, 70), width=2)
            cutoff_idx = max(2, int(round(scan_p * (len(curve_pts) - 1))))
            scanned_pts = curve_pts[: cutoff_idx + 1]
            dr.line(scanned_pts, fill=(0, 229, 255, 100), width=9)
            dr.line(scanned_pts, fill=(210, 248, 255, 255), width=3)

            # Laser sweep bar
            sweep_x = gx0 + scan_p * (gx1 - gx0)
            if scan_p < 0.995:
                dr.line([(sweep_x, gy0), (sweep_x, base_y)], fill=(0, 229, 255, 95), width=14)
                dr.line([(sweep_x, gy0), (sweep_x, base_y)], fill=WHITE, width=3)

            # Peak lock reticles + color highlights
            for pk in parsed_peaks:
                if scan_p >= pk["pos"]:
                    p_idx = min(len(curve_pts) - 1, max(0, int(round(pk["pos"] * (len(curve_pts) - 1)))))
                    px_pt, py_pt = curve_pts[p_idx]
                    c = pk["color"]
                    rr = 14 if pk["strength"] >= 0.12 else 17
                    dr.ellipse([px_pt - rr - 6, py_pt - rr - 6, px_pt + rr + 6, py_pt + rr + 6], outline=(c[0], c[1], c[2], 125), width=2)
                    dr.ellipse([px_pt - rr, py_pt - rr, px_pt + rr, py_pt + rr], outline=c, width=3)
                    dr.ellipse([px_pt - 5, py_pt - 5, px_pt + 5, py_pt + 5], fill=WHITE)
                    short_lbl = pk["label"].split()[0][:10]
                    _draw_centered_text(dr, px_pt, max(gy0 + 4, py_pt - 40), short_lbl, f_axis, c)

            # Chemical detection readout cards
            n_pk = len(parsed_peaks)
            if is_vert:
                row_h = min(84, (card_avail_h - (n_pk - 1) * 12) // max(1, n_pk))
                for i, pk in enumerate(parsed_peaks):
                    cy0 = cards_y0 + i * (row_h + 12)
                    cy1 = cy0 + row_h
                    hit = scan_p >= pk["pos"]
                    c = pk["color"]
                    is_missing = pk["strength"] < 0.12
                    bg_c = (c[0] // 5, c[1] // 6, c[2] // 5, 225) if (hit and is_missing) else GLASS_BG
                    dr.rounded_rectangle([pad_x, cy0, width - pad_x, cy1], radius=16, fill=bg_c, outline=(c[0], c[1], c[2], 235 if hit else 55), width=3 if hit else 1)
                    dr.text((pad_x + 26, cy0 + (row_h - 28) // 2), pk["label"], font=f_clbl, fill=WHITE if hit else MUTED)
                    status_txt = pk["status"] if hit else "SCANNING..."
                    sb = dr.textbbox((0, 0), status_txt, font=f_cval)
                    dr.text((width - pad_x - 26 - (sb[2] - sb[0]), cy0 + (row_h - 28) // 2), status_txt, font=f_cval, fill=c if hit else MUTED)
            else:
                cols = 2
                rows = (n_pk + 1) // 2
                gap = 18
                cw = (width - pad_x * 2 - gap) // 2
                ch = min(92, (card_avail_h - (rows - 1) * gap) // max(1, rows))
                for i, pk in enumerate(parsed_peaks):
                    r_i, c_i = divmod(i, cols)
                    cx0 = pad_x + c_i * (cw + gap)
                    cy0 = cards_y0 + r_i * (ch + gap)
                    hit = scan_p >= pk["pos"]
                    c = pk["color"]
                    is_missing = pk["strength"] < 0.12
                    bg_c = (c[0] // 5, c[1] // 6, c[2] // 5, 225) if (hit and is_missing) else GLASS_BG
                    dr.rounded_rectangle([cx0, cy0, cx0 + cw, cy0 + ch], radius=16, fill=bg_c, outline=(c[0], c[1], c[2], 235 if hit else 55), width=3 if hit else 1)
                    lf, lc = _fit_text(dr, pk["label"], int(cw * 0.56), max_size=23, min_size=16)
                    dr.text((cx0 + 24, cy0 + (ch - 26) // 2), lc, font=lf, fill=WHITE if hit else MUTED)
                    status_txt = pk["status"] if hit else "SCANNING..."
                    sb = dr.textbbox((0, 0), status_txt, font=f_cval)
                    dr.text((cx0 + cw - 24 - (sb[2] - sb[0]), cy0 + (ch - 26) // 2), status_txt, font=f_cval, fill=c if hit else MUTED)

            frame.alpha_composite(ov)
            _paste_sprite(frame, target_sp, target_cx, target_cy)
            yield frame

    _pipe_frames_to_mp4(_gen(), width, height, fps, output_mp4, preview_dir=preview_dir, preview_prefix="spectrum_scanner", total_frames=total_frames)
    return output_mp4, sound_events


# ==============================================================================
# ENGINE 8 — HEAD-TO-HEAD COSMIC STAT BATTLE (VS SHOWDOWN)
# ==============================================================================

def _render_vs_showdown(
    spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int,
    height: int,
    fps: int,
    preview_dir: Optional[Path] = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """Renders an animated head-to-head cosmic stat battle with live score counters & winner flash."""
    is_vert = height > width
    title = str(spec.get("title") or "SUN VS STEPHENSON 2-18").upper()
    subtitle = str(spec.get("subtitle") or "WHO WINS ROUND 4?").upper()
    left_name = str(spec.get("left_name") or "THE SUN").upper()
    left_style = str(spec.get("left_style") or "sun").lower()
    right_name = str(spec.get("right_name") or "STEPHENSON 2-18").upper()
    right_style = str(spec.get("right_style") or "hypergiant").lower()
    rounds = list(spec.get("rounds") or [])
    if len(rounds) < 3:
        rounds = [
            {"stat": "DIAMETER", "left_val": "1.39M KM", "right_val": "3.0 BILLION KM", "winner": "right"},
            {"stat": "SURFACE TEMP", "left_val": "5,500 C", "right_val": "3,200 C", "winner": "left"},
            {"stat": "LUMINOSITY", "left_val": "1x SUN", "right_val": "440,000x SUN", "winner": "right"},
            {"stat": "VOLUME", "left_val": "1.3M EARTHS", "right_val": "10 BILLION SUNS", "winner": "right"},
        ]
    rounds = rounds[:4]
    norm_rounds: list[dict[str, str]] = []
    for i_r, rd in enumerate(rounds):
        w_raw = str(rd.get("winner") or "right").strip().lower()
        winner = "left" if w_raw.startswith("l") else ("right" if w_raw.startswith("r") else "tie")
        norm_rounds.append(
            {
                "stat": str(rd.get("stat") or f"ROUND {i_r + 1}").upper(),
                "left_val": str(rd.get("left_val") or "—").upper(),
                "right_val": str(rd.get("right_val") or "—").upper(),
                "winner": winner,
            }
        )

    n_rounds = len(norm_rounds)
    reveal_window = max(1.0, duration * 0.78)
    round_times = [
        reveal_window * ((i + 0.55) / float(n_rounds))
        for i in range(n_rounds)
    ]
    winner_reveal_t = duration * 0.85

    final_left = sum(1 for r in norm_rounds if r["winner"] == "left")
    final_right = sum(1 for r in norm_rounds if r["winner"] == "right")
    overall_name = left_name if final_left > final_right else (right_name if final_right > final_left else "DRAW")
    overall_color = CYAN if final_left > final_right else (AMBER if final_right > final_left else WHITE)

    sound_events = [
        {"time": rt, "type": "boom" if i == n_rounds - 1 else "impact", "intensity": 0.90 if i == n_rounds - 1 else 0.70}
        for i, rt in enumerate(round_times)
    ]
    sound_events.append({"time": winner_reveal_t, "type": "boom", "intensity": 0.95})

    backdrop = _build_cosmic_backdrop(width, height, accent_a=(18, 52, 118), accent_b=(116, 30, 56), seed=8208)
    hud_bottom = _draw_hud_header(backdrop, title, subtitle, width, height, accent=AMBER)

    pad_x = 46 if is_vert else 96
    arena_y0 = hud_bottom + (28 if is_vert else 22)
    arena_h = 250 if is_vert else 210
    arena_y1 = arena_y0 + arena_h
    center_x = width * 0.5
    left_cx = pad_x + (width - pad_x * 2) * 0.22
    right_cx = pad_x + (width - pad_x * 2) * 0.78
    sprite_d = 128 if is_vert else 118
    sprite_cy = arena_y0 + (92 if is_vert else 80)

    left_sp = _make_planet_sprite(left_style, sprite_d)
    right_sp = _make_planet_sprite(right_style, sprite_d)

    rows_y0 = arena_y1 + (30 if is_vert else 24)
    banner_h = 84 if is_vert else 74
    safe_bottom = 1260 if is_vert else 955
    avail_rows_h = max(240, (safe_bottom - banner_h - 18) - rows_y0)
    row_gap = 14 if is_vert else 12
    row_h = min(132 if is_vert else 110, (avail_rows_h - (n_rounds - 1) * row_gap) // max(1, n_rounds))
    banner_y0 = rows_y0 + n_rounds * (row_h + row_gap) + 6

    f_vs = _load_font(42 if is_vert else 38, bold=True)
    f_score = _load_font(48 if is_vert else 42, bold=True)
    f_stat = _load_font(20 if is_vert else 19, bold=True)
    f_banner = _load_font(34 if is_vert else 30, bold=True)

    total_frames = max(15, int(round(duration * fps)))

    def _gen():
        for fi in range(total_frames):
            vt = fi / float(fps)
            pulse = 0.5 + 0.5 * math.sin(vt * 8.0)
            frame = backdrop.copy()
            ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov)

            l_score = sum(1 for i, r in enumerate(norm_rounds) if vt >= round_times[i] and r["winner"] == "left")
            r_score = sum(1 for i, r in enumerate(norm_rounds) if vt >= round_times[i] and r["winner"] == "right")

            # Top VS Arena Card
            dr.rounded_rectangle([pad_x, arena_y0, width - pad_x, arena_y1], radius=24, fill=GLASS_BG, outline=(250, 204, 21, 145), width=2)
            # Clash energy beam
            ring_r = int((44 if is_vert else 40) + 7 * pulse)
            dr.ellipse([center_x - ring_r - 12, sprite_cy - ring_r - 12, center_x + ring_r + 12, sprite_cy + ring_r + 12], outline=(255, 61, 107, int(90 + 70 * pulse)), width=3)
            dr.ellipse([center_x - ring_r, sprite_cy - ring_r, center_x + ring_r, sprite_cy + ring_r], fill=(28, 12, 24, 235), outline=AMBER, width=4)
            _draw_centered_text(dr, center_x, sprite_cy - (25 if is_vert else 23), "VS", f_vs, AMBER)
            # Live score badges under VS ring
            score_y = arena_y1 - (68 if is_vert else 58)
            _draw_centered_text(dr, center_x - (74 if is_vert else 88), score_y, str(l_score), f_score, CYAN)
            _draw_centered_text(dr, center_x, score_y + 10, "—", _load_font(34, bold=True), MUTED)
            _draw_centered_text(dr, center_x + (74 if is_vert else 88), score_y, str(r_score), f_score, AMBER)

            # Side names beneath sprites
            max_name_w = int((width - pad_x * 2) * 0.34)
            lf_n, lc_n = _fit_text(dr, left_name, max_name_w, max_size=26 if is_vert else 24, min_size=16)
            rf_n, rc_n = _fit_text(dr, right_name, max_name_w, max_size=26 if is_vert else 24, min_size=16)
            _draw_centered_text(dr, left_cx, arena_y1 - (46 if is_vert else 42), lc_n, lf_n, WHITE)
            _draw_centered_text(dr, right_cx, arena_y1 - (46 if is_vert else 42), rc_n, rf_n, WHITE)

            # Round-by-round battle rows
            card_w = width - pad_x * 2
            stat_pill_w = int(card_w * (0.28 if is_vert else 0.24))
            val_w = (card_w - stat_pill_w - 28) // 2
            for i, rd in enumerate(norm_rounds):
                ry0 = rows_y0 + i * (row_h + row_gap)
                ry1 = ry0 + row_h
                active = vt >= round_times[i]
                flash = _ease_out_cubic(min(1.0, max(0.0, (vt - round_times[i]) / 0.28))) if active else 0.0
                l_win = active and rd["winner"] == "left"
                r_win = active and rd["winner"] == "right"

                # Left value panel
                lx0, lx1 = pad_x, pad_x + val_w
                l_bg = (16, 86, 62, int(190 + 40 * flash)) if l_win else GLASS_BG
                l_out = (EMERALD[0], EMERALD[1], EMERALD[2], 245) if l_win else (56, 120, 180, 95)
                dr.rounded_rectangle([lx0, ry0, lx1, ry1], radius=16, fill=l_bg, outline=l_out, width=3 if l_win else 2)

                # Right value panel
                rx0, rx1 = width - pad_x - val_w, width - pad_x
                r_bg = (88, 66, 14, int(190 + 40 * flash)) if r_win else GLASS_BG
                r_out = (AMBER[0], AMBER[1], AMBER[2], 245) if r_win else (56, 120, 180, 95)
                dr.rounded_rectangle([rx0, ry0, rx1, ry1], radius=16, fill=r_bg, outline=r_out, width=3 if r_win else 2)

                # Centered stat badge
                sx0 = center_x - stat_pill_w * 0.5
                sx1 = center_x + stat_pill_w * 0.5
                sy0 = ry0 + (row_h - 44) * 0.5
                dr.rounded_rectangle([sx0, sy0, sx1, sy0 + 44], radius=14, fill=(14, 24, 48, 240), outline=(140, 180, 235, 160), width=2)
                sf, sc = _fit_text(dr, rd["stat"], stat_pill_w - 16, max_size=20 if is_vert else 19, min_size=13)
                _draw_centered_text(dr, center_x, sy0 + 11, sc, sf, WHITE)

                # Left / right text values
                l_txt = rd["left_val"] if active else "???"
                r_txt = rd["right_val"] if active else "???"
                lvf, lvc = _fit_text(dr, l_txt, val_w - 22, max_size=28 if is_vert else 26, min_size=15)
                rvf, rvc = _fit_text(dr, r_txt, val_w - 22, max_size=28 if is_vert else 26, min_size=15)
                _draw_centered_text(dr, (lx0 + lx1) * 0.5, ry0 + (row_h - 32) * 0.5, lvc, lvf, EMERALD if l_win else (WHITE if active else MUTED))
                _draw_centered_text(dr, (rx0 + rx1) * 0.5, ry0 + (row_h - 32) * 0.5, rvc, rvf, AMBER if r_win else (WHITE if active else MUTED))

            # Overall Winner Banner
            if vt >= winner_reveal_t:
                wp = _ease_out_cubic(min(1.0, (vt - winner_reveal_t) / 0.35))
                b_txt = f"WINNER: {overall_name}" if overall_name != "DRAW" else "RESULT: COSMIC TIE"
                b_col = overall_color
                dr.rounded_rectangle(
                    [pad_x, banner_y0, width - pad_x, banner_y0 + banner_h],
                    radius=20,
                    fill=(b_col[0] // 5, b_col[1] // 5, b_col[2] // 4, int(225 * wp)),
                    outline=(b_col[0], b_col[1], b_col[2], 255),
                    width=4,
                )
                bf, bc = _fit_text(dr, b_txt, card_w - 40, max_size=34 if is_vert else 30, min_size=18)
                _draw_centered_text(dr, center_x, banner_y0 + (banner_h - 38) * 0.5, bc, bf, b_col)
            else:
                dr.rounded_rectangle(
                    [pad_x, banner_y0, width - pad_x, banner_y0 + banner_h],
                    radius=20,
                    fill=(10, 16, 32, 180),
                    outline=(70, 120, 180, 90),
                    width=2,
                )
                _draw_centered_text(dr, center_x, banner_y0 + (banner_h - 28) * 0.5, "CALCULATING FINAL WINNER...", f_stat, MUTED)

            frame.alpha_composite(ov)
            _paste_sprite(frame, left_sp, left_cx, sprite_cy)
            _paste_sprite(frame, right_sp, right_cx, sprite_cy)
            yield frame

    _pipe_frames_to_mp4(_gen(), width, height, fps, output_mp4, preview_dir=preview_dir, preview_prefix="vs_showdown", total_frames=total_frames)
    return output_mp4, sound_events


# ==============================================================================
# PUBLIC DISPATCHER
# ==============================================================================

def render_procedural_simulation(
    sim_spec: dict[str, Any],
    duration: float,
    output_mp4: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    preview_dir: Optional[Path] = None,
    fade_duration: float = 0.0,
    crf: int = 19,
) -> tuple[Path, list[dict[str, Any]]]:
    """Renders any supported 30fps astrophysics simulation and returns (mp4_path, sound_events)."""
    sim_type = str(sim_spec.get("sim_type") or "gravity_drop").strip().lower()
    raw_mp4 = output_mp4 if fade_duration <= 0.0 else output_mp4.with_name(f"raw_{output_mp4.name}")
    if sim_type == "gravity_drop":
        path_out, events = _render_gravity_drop(sim_spec, duration, raw_mp4, width, height, fps, preview_dir=preview_dir)
    elif sim_type == "time_dilation":
        path_out, events = _render_time_dilation(sim_spec, duration, raw_mp4, width, height, fps, preview_dir=preview_dir)
    elif sim_type == "scale_zoom":
        path_out, events = _render_scale_zoom(sim_spec, duration, raw_mp4, width, height, fps, preview_dir=preview_dir)
    elif sim_type == "orbital_nbody":
        path_out, events = _render_orbital_nbody(sim_spec, duration, raw_mp4, width, height, fps, preview_dir=preview_dir)
    elif sim_type == "survival_gauge":
        path_out, events = _render_survival_gauge(sim_spec, duration, raw_mp4, width, height, fps, preview_dir=preview_dir)
    elif sim_type == "spectrum_scanner":
        path_out, events = _render_spectrum_scanner(sim_spec, duration, raw_mp4, width, height, fps, preview_dir=preview_dir)
    elif sim_type == "vs_showdown":
        path_out, events = _render_vs_showdown(sim_spec, duration, raw_mp4, width, height, fps, preview_dir=preview_dir)
    else:
        path_out, events = _render_telemetry_diagram(sim_spec, duration, raw_mp4, width, height, fps, preview_dir=preview_dir)

    if fade_duration > 0.0 and raw_mp4 != output_mp4:
        fo_st = max(0.05, duration - fade_duration)
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", str(raw_mp4),
                "-vf", f"fade=t=in:st=0:d={fade_duration:.2f},fade=t=out:st={fo_st:.2f}:d={fade_duration:.2f}",
                "-r", str(fps),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
                "-pix_fmt", "yuv420p", "-an",
                str(output_mp4),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        raw_mp4.unlink(missing_ok=True)
        return output_mp4, events
    return path_out, events
