"""
Studio Video Composer — Cinematic Aesthetic Music Engine
========================================================
Features:
- True 3-stop split-tone grading (deep mood shadows -> luminous accent highlights)
  with smooth S-curve halfway palette shift
- Gentle Ken Burns slow drift (1.00x -> 1.065x) + smooth 0.35s cross-dissolve cuts
- Smooth audio fade-in (0.6s) / fade-out (1.2s) + video fade-in/out for clean loops
- Delicate 1-line aesthetic POV mood hook + top track pill + @sukun.lyrics watermark
- Soft bass-breathing halo aura + 7-bar audio visualizer + progress bar & timecode
- Optional lyric subtitles (show_lyrics=False) & beat flashes (white_flash=False)
- Radial spotlight vignette + monochrome 35mm film grain with preallocated buffers
"""

import math
import os
import random
import subprocess
import tempfile
import textwrap
import numpy as np
import imageio_ffmpeg
from PIL import Image, ImageChops, ImageDraw
from font_loader import get_poppins_font

WIDTH  = 1080
HEIGHT = 1920
FPS    = 30

# Radial vignette mask (keeps center luminous while framing edges cinematically)
_yy, _xx = np.ogrid[:HEIGHT, :WIDTH]
_nx = (_xx - WIDTH * 0.5) / (WIDTH * 0.5)
_ny = (_yy - HEIGHT * 0.5) / (HEIGHT * 0.5)
_r2 = np.clip(_nx * _nx * 0.72 + _ny * _ny * 0.50, 0.0, 1.4)
_VIGNETTE = np.clip(1.10 - 0.45 * _r2, 0.46, 1.10).astype(np.float32)[:, :, None]


def spring_ease(t: float) -> float:
    """CSS cubic-bezier(0.34, 1.56, 0.64, 1): snaps from 0.74x -> 1.17x -> 1.00x."""
    if t <= 0:
        return 0.74
    if t >= 1:
        return 1.0
    return 1.0 + 0.17 * math.sin(t * math.pi) * math.exp(-3.2 * t) - 0.26 * math.exp(-8.0 * t)


def apply_cinema_grain(
    arr_rgb: np.ndarray,
    intensity: int = 7,
    scratch_i16: np.ndarray = None,
    half_noise: np.ndarray = None,
) -> np.ndarray:
    """Organic monochrome 35mm coarse grain using preallocated buffers (zero RAM churn)."""
    h, w, _ = arr_rgb.shape
    if half_noise is None:
        half_noise = np.random.randint(-intensity, intensity + 1, (h // 2, w // 2, 1), dtype=np.int16)
    else:
        half_noise[:] = np.random.randint(-intensity, intensity + 1, (h // 2, w // 2, 1), dtype=np.int16)
    if scratch_i16 is None:
        scratch_i16 = np.empty((h, w, 3), dtype=np.int16)
    np.copyto(scratch_i16, arr_rgb, casting="unsafe")
    scratch_i16[0::2, 0::2, :] += half_noise
    scratch_i16[0::2, 1::2, :] += half_noise
    scratch_i16[1::2, 0::2, :] += half_noise
    scratch_i16[1::2, 1::2, :] += half_noise
    np.clip(scratch_i16, 0, 255, out=scratch_i16)
    np.copyto(arr_rgb, scratch_i16, casting="unsafe")
    return arr_rgb


def _only_latin(text: str) -> str:
    """Strip non-Latin glyphs that would draw tofu boxes in Poppins-ExtraBold."""
    return "".join(ch for ch in text if ord(ch) < 592).strip()


def _s_curve_blend(t_progress: float) -> float:
    """Keeps Half 1 true to start_rgb, then transitions smoothly around 42%-58%."""
    if t_progress <= 0.42:
        return 0.0
    if t_progress >= 0.58:
        return 1.0
    x = (t_progress - 0.42) / 0.16
    return x * x * (3.0 - 2.0 * x)


def _fmt_sec(sec: float) -> str:
    s = max(0, int(sec))
    return f"{s // 60}:{s % 60:02d}"


def _draw_tight_word(mask: Image.Image, word: str, font, font_size: int):
    """Renders tight-tracked editorial lowercase Poppins typography centered on mask."""
    dm = ImageDraw.Draw(mask)
    tracking = max(-10, -int(font_size * 0.048))
    glyphs = []
    total_w = 0
    min_top = 9999
    max_bot = -9999
    for idx, ch in enumerate(word):
        bb = font.getbbox(ch)
        adv = max(font.getlength(ch), bb[2] - bb[0])
        glyphs.append((ch, bb, total_w))
        total_w += adv + (tracking if idx < len(word) - 1 else 0)
        min_top = min(min_top, bb[1])
        max_bot = max(max_bot, bb[3])
    if total_w <= 0 or max_bot <= min_top:
        return
    start_x = (WIDTH - total_w) * 0.5
    th = max_bot - min_top
    start_y = (HEIGHT - th) * 0.5 - min_top
    for ch, _, gx in glyphs:
        dm.text((int(start_x + gx), int(start_y)), ch, font=font, fill=(255, 255, 255))


def _draw_hud_overlay(
    img: Image.Image,
    t_sec: float,
    total_sec: float,
    t_progress: float,
    beat_smooth: float,
    voc_smooth: float,
    accent_rgb: tuple,
    song_title: str,
    artist: str,
    pov_hook: str,
    hud_font,
    pov_font,
    small_font,
    f_idx: int,
    handle: str = "@sukun.lyrics",
):
    """Draws IG-safe song pill, POV mood line, bass-breathing aura, visualizer, timecode & handle."""
    draw = ImageDraw.Draw(img, "RGBA")

    # 1. Top safe-zone minimalist track header (y = 145)
    if song_title:
        label = f"{song_title.lower()}" + (f"  —  {artist.lower()}" if artist else "")
        bb = hud_font.getbbox(label)
        lw = bb[2] - bb[0]
        lh = bb[3] - bb[1]
        pad_l = 42
        px = (WIDTH - (lw + pad_l + 24)) // 2
        py = 145
        draw.rounded_rectangle(
            [(px, py), (px + lw + pad_l + 24, py + lh + 26)],
            radius=22,
            fill=(0, 0, 0, 105),
            outline=(255, 255, 255, 55),
            width=1,
        )
        cy = py + (lh + 26) // 2
        tx = px + 18
        draw.polygon([(tx, cy - 7), (tx, cy + 7), (tx + 12, cy)], fill=(255, 255, 255, 220))
        draw.text((px + pad_l - bb[0], py + 12 - bb[1]), label, font=hud_font, fill=(245, 245, 255, 210))

    # 2. Delicate 1-line POV / aesthetic mood hook (lower-mid IG-safe zone y ~ 1295)
    if pov_hook:
        clean_hook = _only_latin(pov_hook.lower())
        if clean_hook:
            wrapped = textwrap.wrap(clean_hook, width=36)[:2]
            line_h = 38
            y_start = 1315 - (len(wrapped) - 1) * (line_h // 2)
            for li, line_txt in enumerate(wrapped):
                bb = pov_font.getbbox(line_txt)
                tw = bb[2] - bb[0]
                lx = (WIDTH - tw) // 2 - bb[0]
                ly = y_start + li * line_h - bb[1]
                draw.text((lx + 2, ly + 2), line_txt, font=pov_font, fill=(0, 0, 0, 150))
                draw.text((lx, ly), line_txt, font=pov_font, fill=(248, 248, 255, 215))

    # 3. Soft bass-breathing halo aura behind equalizer (feathered rings, zero sharp border)
    ar, ag, ab = [int(max(60, min(255, c))) for c in accent_rgb]
    by_mid = 1432
    rx = int(210 + beat_smooth * 42)
    ry = int(48 + beat_smooth * 14)
    for ring_i, factor in enumerate((1.0, 0.78, 0.56, 0.36)):
        ra = int((4 + min(1.2, beat_smooth) * 7) * (ring_i + 1) / 2.2)
        rrx = int(rx * factor)
        rry = int(ry * factor)
        draw.ellipse([(WIDTH // 2 - rrx, by_mid - rry), (WIDTH // 2 + rrx, by_mid + rry)], fill=(ar, ag, ab, ra))

    # 4. 7-Bar audio-reactive micro-equalizer (y = 1432)
    num_bars = 7
    bar_w = 7
    bar_gap = 14
    span_w = num_bars * bar_w + (num_bars - 1) * bar_gap
    bx0 = (WIDTH - span_w) // 2
    for b_i in range(num_bars):
        dist = abs(b_i - 3)
        phase = 0.65 + 0.35 * math.sin(f_idx * 0.25 + b_i * 1.1)
        energy = (0.55 * beat_smooth + 0.45 * voc_smooth) * phase * (1.0 - dist * 0.13)
        bh = max(8, min(48, int(10 + energy * 38)))
        x0 = bx0 + b_i * (bar_w + bar_gap)
        draw.rounded_rectangle(
            [(x0, by_mid - bh // 2), (x0 + bar_w, by_mid + bh // 2)],
            radius=3,
            fill=(255, 255, 255, 185),
        )

    # 5. Progress bar + crisp timecode (y = 1482)
    pw = 280
    px0 = (WIDTH - pw) // 2
    py0 = 1482
    draw.rounded_rectangle([(px0, py0), (px0 + pw, py0 + 3)], radius=2, fill=(255, 255, 255, 60))
    fill_w = max(4, int(pw * t_progress))
    draw.rounded_rectangle([(px0, py0), (px0 + fill_w, py0 + 3)], radius=2, fill=(255, 255, 255, 215))

    t_cur = _fmt_sec(t_sec)
    t_tot = _fmt_sec(total_sec)
    bb_l = small_font.getbbox(t_cur)
    bb_r = small_font.getbbox(t_tot)
    lx_t = px0 - (bb_l[2] - bb_l[0]) - 14 - bb_l[0]
    ly_t = py0 - 7 - bb_l[1]
    rx_t = px0 + pw + 14 - bb_r[0]
    ry_t = py0 - 7 - bb_r[1]
    draw.text((lx_t + 1, ly_t + 1), t_cur, font=small_font, fill=(0, 0, 0, 150))
    draw.text((lx_t, ly_t), t_cur, font=small_font, fill=(245, 245, 255, 175))
    draw.text((rx_t + 1, ry_t + 1), t_tot, font=small_font, fill=(0, 0, 0, 150))
    draw.text((rx_t, ry_t), t_tot, font=small_font, fill=(245, 245, 255, 175))

    # 6. Subtle @sukun.lyrics brand watermark (y = 1525, safely above IG caption UI)
    if handle:
        bb_h = small_font.getbbox(handle)
        hw = bb_h[2] - bb_h[0]
        hx = (WIDTH - hw) // 2 - bb_h[0]
        hy = 1525 - bb_h[1]
        draw.text((hx + 1, hy + 1), handle, font=small_font, fill=(0, 0, 0, 150))
        draw.text((hx, hy), handle, font=small_font, fill=(255, 255, 255, 145))


def compose_studio_reel(
    bg_video_path: str,
    audio_path: str,
    timed_words: list = None,   # [{word, start, end, is_line_end}] — optional when show_lyrics=True
    start_sec: float = 0.0,     # audio seek offset (chorus start)
    total_sec: float = 28.0,
    start_rgb: list = None,
    end_rgb: list = None,
    output_path: str = "output_reels/STUDIO_REEL.mp4",
    beat_env: list = None,      # 30fps normalized beat/bass intensity
    vocal_env: list = None,     # 30fps normalized vocal intensity
    song_title: str = "",
    artist: str = "",
    pov_hook: str = "",
    show_lyrics: bool = False,
    white_flash: bool = False,
) -> str:

    timed_words = timed_words or []
    start_rgb = start_rgb or [22, 32, 95]
    end_rgb   = end_rgb   or [215, 115, 75]

    # Derive vivid split-tone highlight colors (bright & warm/cool, never flat muddy grey)
    def _derive_split(base_rgb):
        r, g, b = base_rgb
        shadow = [max(10, int(r * 0.42)), max(12, int(g * 0.42)), max(18, int(b * 0.48))]
        mid = [min(255, int(r * 1.15 + 18)), min(255, int(g * 1.15 + 18)), min(255, int(b * 1.15 + 18))]
        hi = [min(255, int(r * 1.35 + 85)), min(255, int(g * 1.35 + 75)), min(255, int(b * 1.35 + 70))]
        return shadow, mid, hi

    sh1, mid1, hi1 = _derive_split(start_rgb)
    sh2, mid2, hi2 = _derive_split(end_rgb)

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    total_frames = int(total_sec * FPS)
    frame_gray_bytes = WIDTH * HEIGHT
    skip_frames = random.randint(0, FPS * 3) if bg_video_path and os.path.exists(bg_video_path) else 0

    dec_proc = None
    if bg_video_path and os.path.exists(bg_video_path):
        print(f"[Studio] Streaming & looping BG video ({os.path.basename(bg_video_path)}) for {total_sec:.0f}s…")
        crop_filter = (
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},fps={FPS}"
        )
        dec_cmd = [
            ffmpeg_exe,
            "-stream_loop", "-1",
            "-i", bg_video_path,
            "-vf", crop_filter,
            "-f", "rawvideo",
            "-pix_fmt", "gray",
            "-t", str(total_sec + 24.0),
            "-",
        ]
        dec_proc = subprocess.Popen(
            dec_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=frame_gray_bytes * 2,
        )
        for _ in range(skip_frames):
            chunk = dec_proc.stdout.read(frame_gray_bytes)
            if len(chunk) < frame_gray_bytes:
                break

    err_fd, err_log_path = tempfile.mkstemp(prefix="ffmpeg_enc_", suffix=".log")
    os.close(err_fd)

    audio_fade = f"afade=t=in:st=0:d=0.6,afade=t=out:st={max(1.0, total_sec - 1.2):.2f}:d=1.2"
    enc_cmd = [
        ffmpeg_exe, "-y",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}",
        "-r", str(FPS),
        "-i", "-",
        "-ss", str(max(0.0, start_sec)),
        "-i", audio_path,
        "-af", audio_fade,
        "-c:v", "libx264", "-preset", "fast", "-crf", "21",
        "-maxrate", "8M", "-bufsize", "16M",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-t", str(total_sec),
        "-shortest",
        "-movflags", "+faststart",
        output_path,
    ]
    err_fh = open(err_log_path, "w", encoding="utf-8", errors="ignore")
    enc_proc = subprocess.Popen(
        enc_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=err_fh,
        bufsize=WIDTH * HEIGHT * 3,
    )

    _font_cache: dict = {}

    def get_font(size: int):
        if len(_font_cache) > 24:
            _font_cache.clear()
        if size not in _font_cache:
            _font_cache[size] = get_poppins_font(size)
        return _font_cache[size]

    hud_font   = get_font(25)
    pov_font   = get_font(29)
    small_font = get_font(20)
    beat_arr = np.array(beat_env if beat_env and len(beat_env) >= total_frames else [0.35] * total_frames, dtype=np.float32)
    voc_arr  = np.array(vocal_env if vocal_env and len(vocal_env) >= total_frames else [0.40] * total_frames, dtype=np.float32)

    # Preallocate reusable buffers to prevent memory churn on 4GB systems
    raw_u8      = np.empty((HEIGHT, WIDTH), dtype=np.uint8)
    raw_arr     = np.empty((HEIGHT, WIDTH), dtype=np.float32)
    w_sh        = np.empty((HEIGHT, WIDTH), dtype=np.float32)
    w_mid       = np.empty((HEIGHT, WIDTH), dtype=np.float32)
    w_hi        = np.empty((HEIGHT, WIDTH), dtype=np.float32)
    rgb_f       = np.empty((HEIGHT, WIDTH, 3), dtype=np.float32)
    rgb_arr     = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
    scratch_i16 = np.empty((HEIGHT, WIDTH, 3), dtype=np.int16)
    half_noise  = np.empty((HEIGHT // 2, WIDTH // 2, 1), dtype=np.int16)

    print(f"[Studio] Compositing {total_frames} frames ({total_sec:.0f}s @ {FPS}fps) directly to FFmpeg stream…")
    w_ptr = 0
    num_words = len(timed_words)
    cut_frames = {total_frames // 3, (2 * total_frames) // 3}
    dissolve_frames = 10  # 0.33s smooth cross-dissolve on scene jumps
    dissolve_left = 0
    prev_snap = None
    beat_smooth = float(beat_arr[0]) if total_frames > 0 else 0.35
    voc_smooth  = float(voc_arr[0]) if total_frames > 0 else 0.40
    last_flash_frame = -10
    half_frame = total_frames // 2

    try:
        for f_idx in range(total_frames):
            t_sec      = f_idx / FPS
            t_progress = f_idx / max(total_frames - 1, 1)

            # Smooth cross-dissolve scene cuts at ~1/3 and ~2/3 (zero harsh jumps)
            if dec_proc and f_idx in cut_frames:
                prev_snap = raw_arr.copy()
                dissolve_left = dissolve_frames
                for _ in range(FPS * 5):
                    if len(dec_proc.stdout.read(frame_gray_bytes)) < frame_gray_bytes:
                        break

            raw_bytes = dec_proc.stdout.read(frame_gray_bytes) if dec_proc else b""
            if len(raw_bytes) == frame_gray_bytes:
                np.copyto(raw_u8, np.frombuffer(raw_bytes, dtype=np.uint8).reshape((HEIGHT, WIDTH)))
                # Subtle Ken Burns slow zoom (1.00x -> 1.06x per scene cycle)
                seg_len = max(1, total_frames // 3)
                cycle_t = (f_idx % seg_len) / seg_len
                zoom = 1.0 + 0.06 * cycle_t
                if zoom > 1.002:
                    cw = int(WIDTH / zoom)
                    ch = int(HEIGHT / zoom)
                    x0 = (WIDTH - cw) // 2
                    y0 = (HEIGHT - ch) // 2
                    crop_im = Image.fromarray(raw_u8[y0 : y0 + ch, x0 : x0 + cw], mode="L")
                    np.copyto(raw_u8, np.asarray(crop_im.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR), dtype=np.uint8))
                np.multiply(raw_u8, 1.0 / 255.0, out=raw_arr, casting="unsafe")
            else:
                raw_arr.fill(0.38)

            if dissolve_left > 0 and prev_snap is not None:
                alpha_d = 1.0 - (dissolve_left / (dissolve_frames + 1))
                raw_arr *= alpha_d
                raw_arr += prev_snap * (1.0 - alpha_d)
                dissolve_left -= 1

            # Lifted cinematic luminance curve (fixes muddy/too-dark monochrome scenes)
            np.clip(raw_arr * 1.10, 0.0, 1.0, out=raw_arr)
            np.power(raw_arr, 0.84, out=raw_arr)

            # 3-stop split-tone interpolation (shadows vs midtones vs bright highlights)
            mix = _s_curve_blend(t_progress)
            sh_c  = [sh1[i]  + (sh2[i]  - sh1[i])  * mix for i in range(3)]
            mid_c = [mid1[i] + (mid2[i] - mid1[i]) * mix for i in range(3)]
            hi_c  = [hi1[i]  + (hi2[i]  - hi1[i])  * mix for i in range(3)]

            # w_sh = (1 - L)^2, w_hi = L^2, w_mid = 1 - w_sh - w_hi = 2*L*(1-L)
            np.subtract(1.0, raw_arr, out=w_sh)
            w_sh *= w_sh
            np.multiply(raw_arr, raw_arr, out=w_hi)
            np.subtract(1.0, w_sh, out=w_mid)
            w_mid -= w_hi

            # Base luminance factor softly breathes ±5% with smooth bass energy (never flashes)
            beat_val = float(beat_arr[f_idx])
            voc_val  = float(voc_arr[f_idx])
            beat_smooth = 0.80 * beat_smooth + 0.20 * beat_val
            voc_smooth  = 0.78 * voc_smooth + 0.22 * voc_val
            aura_gain = 1.0 + 0.05 * (beat_smooth - 0.35)

            # Video fade-in (0.4s) & fade-out (0.6s) for smooth reel looping
            fade_mul = 1.0
            if t_sec < 0.4:
                fade_mul = t_sec / 0.4
            elif t_sec > total_sec - 0.6:
                fade_mul = max(0.0, (total_sec - t_sec) / 0.6)

            for ch_i in range(3):
                np.multiply(w_sh, sh_c[ch_i], out=rgb_f[:, :, ch_i])
                rgb_f[:, :, ch_i] += w_mid * mid_c[ch_i]
                rgb_f[:, :, ch_i] += w_hi * hi_c[ch_i]
                rgb_f[:, :, ch_i] *= (0.14 + 0.86 * raw_arr) * aura_gain * fade_mul

            rgb_f *= _VIGNETTE
            np.clip(rgb_f, 0, 255, out=rgb_f)
            np.copyto(rgb_arr, rgb_f, casting="unsafe")

            prev_avg = float(np.mean(beat_arr[max(0, f_idx - 6) : max(1, f_idx)])) if f_idx > 0 else beat_val
            beat_hit = (beat_val - prev_avg > 0.19) and (f_idx - last_flash_frame >= 6)

            while w_ptr < num_words and timed_words[w_ptr]["end"] < t_sec:
                w_ptr += 1

            active_word = ""
            fi_in_word  = 0
            frames_left = 99
            is_line_end = False
            if show_lyrics and w_ptr < num_words and timed_words[w_ptr]["start"] <= t_sec <= timed_words[w_ptr]["end"]:
                active_word = _only_latin(timed_words[w_ptr]["word"])
                fi_in_word  = int((t_sec - timed_words[w_ptr]["start"]) * FPS)
                frames_left = max(0, int((timed_words[w_ptr]["end"] - t_sec) * FPS))
                is_line_end = bool(timed_words[w_ptr].get("is_line_end", False))

            if white_flash:
                if beat_hit or (f_idx == half_frame):
                    last_flash_frame = f_idx
                    alpha = 0.30 if f_idx == half_frame else min(0.28, 0.14 + (beat_val - prev_avg) * 0.45)
                    np.multiply(rgb_arr, 1.0 - alpha, out=rgb_f, casting="unsafe")
                    rgb_f += 255.0 * alpha
                    np.clip(rgb_f, 0, 255, out=rgb_f)
                    np.copyto(rgb_arr, rgb_f, casting="unsafe")
                    rgb_arr[:, 4:, 0] = rgb_arr[:, :-4, 0]
                    rgb_arr[:, :-4, 2] = rgb_arr[:, 4:, 2]
                elif active_word and fi_in_word == 0:
                    np.multiply(rgb_arr, 0.78, out=rgb_f, casting="unsafe")
                    rgb_f += 255.0 * 0.22
                    np.clip(rgb_f, 0, 255, out=rgb_f)
                    np.copyto(rgb_arr, rgb_f, casting="unsafe")

            frame_img = Image.fromarray(rgb_arr, mode="RGB")

            if show_lyrics and active_word:
                spring_t   = min(1.0, fi_in_word / 7.0)
                voc_pulse  = 1.0 + 0.04 * max(0.0, voc_val - 0.50)
                scale      = spring_ease(spring_t) * voc_pulse
                word_lower = active_word.lower()
                base_size  = 215 if len(word_lower) <= 4 else (182 if len(word_lower) <= 7 else (142 if len(word_lower) <= 10 else 112))
                font_size  = max(60, int(base_size * scale))
                font       = get_font(font_size)

                text_mask = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
                _draw_tight_word(text_mask, word_lower, font, font_size)
                frame_img = ImageChops.difference(frame_img, text_mask)

            if show_lyrics and is_line_end and active_word and frames_left <= 3:
                small = frame_img.resize((WIDTH // 18, HEIGHT // 18), resample=Image.Resampling.NEAREST)
                frame_img = small.resize((WIDTH, HEIGHT), resample=Image.Resampling.NEAREST)
            elif abs(f_idx - half_frame) <= 1 and white_flash:
                small = frame_img.resize((WIDTH // 18, HEIGHT // 18), resample=Image.Resampling.NEAREST)
                frame_img = small.resize((WIDTH, HEIGHT), resample=Image.Resampling.NEAREST)

            _draw_hud_overlay(
                frame_img, t_sec, total_sec, t_progress, beat_smooth, voc_smooth,
                tuple(hi_c), song_title, artist, pov_hook, hud_font, pov_font, small_font, f_idx,
            )

            np.copyto(rgb_arr, np.asarray(frame_img, dtype=np.uint8))
            apply_cinema_grain(rgb_arr, intensity=7, scratch_i16=scratch_i16, half_noise=half_noise)
            enc_proc.stdin.write(rgb_arr.tobytes())

            if f_idx % 120 == 0:
                pct = int(f_idx / total_frames * 100)
                print(f"  [{pct:3d}%] frame {f_idx}/{total_frames}")
    finally:
        if dec_proc:
            try:
                dec_proc.stdout.close()
                dec_proc.terminate()
                dec_proc.wait(timeout=5)
            except Exception:
                pass
        try:
            enc_proc.stdin.close()
        except Exception:
            pass

    ret = enc_proc.wait()
    err_fh.close()

    if ret != 0:
        err_text = ""
        try:
            with open(err_log_path, "r", encoding="utf-8", errors="ignore") as f:
                err_text = f.read()[-600:]
        except Exception:
            pass
        os.remove(err_log_path)
        raise RuntimeError(f"[Studio] FFmpeg encode failed (code {ret}):\n{err_text}")

    try:
        os.remove(err_log_path)
    except Exception:
        pass

    size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"\n[Studio] ✓ Reel complete: {output_path}  ({size_mb:.1f} MB)")
    return output_path
