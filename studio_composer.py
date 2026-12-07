"""
Studio Video Composer — High-Retention Piped Engine
===================================================
Upgrades over v1:
- Shadow-crushed high-contrast duotone grading + S-curve halfway mood switch
- True instrumental beat-reactive flash + micro chromatic prism split on drops
- Tight negative-tracking Poppins ExtraBold + vocal-intensity breath scale
- Pixel-mosaic dissolve between lyric lines (matching PDF Page 4)
- Mid-reel scene cut at 50% duration to reset viewer attention
- Subtle top song pill + bottom micro-equalizer & progress bar (IG-safe zone)
- Radial spotlight vignette + monochrome 35mm film grain via fast NumPy + FFmpeg pipe
"""

import math
import os
import random
import subprocess
import tempfile
import numpy as np
import imageio_ffmpeg
from PIL import Image, ImageChops, ImageDraw
from font_loader import get_poppins_font

WIDTH  = 1080
HEIGHT = 1920
FPS    = 30

# Precompute radial vignette mask once (~1.5x center brightness gradient to dark moody edges)
_yy, _xx = np.ogrid[:HEIGHT, :WIDTH]
_nx = (_xx - WIDTH * 0.5) / (WIDTH * 0.5)
_ny = (_yy - HEIGHT * 0.5) / (HEIGHT * 0.5)
_r2 = np.clip(_nx * _nx * 0.75 + _ny * _ny * 0.55, 0.0, 1.4)
_VIGNETTE = np.clip(1.08 - 0.52 * _r2, 0.38, 1.08).astype(np.float32)[:, :, None]


def spring_ease(t: float) -> float:
    """CSS cubic-bezier(0.34, 1.56, 0.64, 1): snaps from 0.74x -> 1.17x -> 1.00x."""
    if t <= 0:
        return 0.74
    if t >= 1:
        return 1.0
    return 1.0 + 0.17 * math.sin(t * math.pi) * math.exp(-3.2 * t) - 0.26 * math.exp(-8.0 * t)


def apply_cinema_grain(
    arr_rgb: np.ndarray,
    intensity: int = 8,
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
    """Keeps Half 1 true to start_rgb, then transitions dramatically around 45%-55%."""
    if t_progress <= 0.42:
        return 0.0
    if t_progress >= 0.58:
        return 1.0
    x = (t_progress - 0.42) / 0.16
    return x * x * (3.0 - 2.0 * x)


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
    t_progress: float,
    beat_val: float,
    vocal_val: float,
    song_title: str,
    artist: str,
    hud_font,
    f_idx: int,
):
    """Draws minimalist IG-safe top song pill + bottom micro-equalizer & progress bar."""
    draw = ImageDraw.Draw(img, "RGBA")

    # 1. Top safe-zone minimalist track header (y = 148)
    if song_title:
        label = f"{song_title.lower()}" + (f"  —  {artist.lower()}" if artist else "")
        bb = hud_font.getbbox(label)
        lw = bb[2] - bb[0]
        lh = bb[3] - bb[1]
        pad_l = 42  # room for crisp vector play triangle
        px = (WIDTH - (lw + pad_l + 24)) // 2
        py = 145
        draw.rounded_rectangle(
            [(px, py), (px + lw + pad_l + 24, py + lh + 26)],
            radius=22,
            fill=(0, 0, 0, 105),
            outline=(255, 255, 255, 50),
            width=1,
        )
        cy = py + (lh + 26) // 2
        tx = px + 18
        draw.polygon([(tx, cy - 7), (tx, cy + 7), (tx + 12, cy)], fill=(255, 255, 255, 215))
        draw.text((px + pad_l - bb[0], py + 12 - bb[1]), label, font=hud_font, fill=(245, 245, 255, 200))

    # 2. Bottom IG-safe micro-equalizer + progress line (y = 1440..1510, above IG captions)
    num_bars = 7
    bar_w = 7
    bar_gap = 14
    span_w = num_bars * bar_w + (num_bars - 1) * bar_gap
    bx0 = (WIDTH - span_w) // 2
    by_mid = 1455
    for b_i in range(num_bars):
        dist = abs(b_i - 3)
        phase = 0.65 + 0.35 * math.sin(f_idx * 0.28 + b_i * 1.1)
        energy = (0.55 * beat_val + 0.45 * vocal_val) * phase * (1.0 - dist * 0.14)
        bh = max(8, min(46, int(10 + energy * 38)))
        x0 = bx0 + b_i * (bar_w + bar_gap)
        draw.rounded_rectangle(
            [(x0, by_mid - bh // 2), (x0 + bar_w, by_mid + bh // 2)],
            radius=3,
            fill=(255, 255, 255, 165),
        )

    # Progress line (260px wide, 3px tall)
    pw = 280
    px0 = (WIDTH - pw) // 2
    py0 = 1502
    draw.rounded_rectangle([(px0, py0), (px0 + pw, py0 + 3)], radius=2, fill=(255, 255, 255, 55))
    fill_w = max(4, int(pw * t_progress))
    draw.rounded_rectangle([(px0, py0), (px0 + fill_w, py0 + 3)], radius=2, fill=(255, 255, 255, 200))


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
    show_lyrics: bool = False,
    white_flash: bool = False,
) -> str:

    timed_words = timed_words or []
    start_rgb = start_rgb or [22, 32, 95]
    end_rgb   = end_rgb   or [155, 28, 68]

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
            "-t", str(total_sec + 20.0),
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

    enc_cmd = [
        ffmpeg_exe, "-y",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}",
        "-r", str(FPS),
        "-i", "-",
        "-ss", str(max(0.0, start_sec)),
        "-i", audio_path,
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

    hud_font = get_font(25)
    beat_arr = np.array(beat_env if beat_env and len(beat_env) >= total_frames else [0.35] * total_frames, dtype=np.float32)
    voc_arr  = np.array(vocal_env if vocal_env and len(vocal_env) >= total_frames else [0.40] * total_frames, dtype=np.float32)

    # Preallocate per-frame working buffers to avoid 4GB-RAM fragmentation across 840 frames
    rgb_f       = np.empty((HEIGHT, WIDTH, 3), dtype=np.float32)
    rgb_arr     = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
    scratch_i16 = np.empty((HEIGHT, WIDTH, 3), dtype=np.int16)
    half_noise  = np.empty((HEIGHT // 2, WIDTH // 2, 1), dtype=np.int16)

    print(f"[Studio] Compositing {total_frames} frames ({total_sec:.0f}s @ {FPS}fps) directly to FFmpeg stream…")
    w_ptr = 0
    num_words = len(timed_words)
    half_frame = total_frames // 2
    last_flash_frame = -10

    try:
        for f_idx in range(total_frames):
            t_sec      = f_idx / FPS
            t_progress = f_idx / max(total_frames - 1, 1)

            # Mid-reel visual scene cut at 50% to refresh viewer attention
            if dec_proc and f_idx == half_frame:
                for _ in range(FPS * 10):
                    if len(dec_proc.stdout.read(frame_gray_bytes)) < frame_gray_bytes:
                        break

            raw_bytes = dec_proc.stdout.read(frame_gray_bytes) if dec_proc else b""
            if len(raw_bytes) == frame_gray_bytes:
                raw_arr = np.frombuffer(raw_bytes, dtype=np.uint8).reshape((HEIGHT, WIDTH)).astype(np.float32)
                raw_arr *= (1.0 / 255.0)
            else:
                raw_arr = np.full((HEIGHT, WIDTH), 0.35, dtype=np.float32)

            # Shadow-crushed luminance contrast curve so bright zones & inverted text pop
            raw_arr -= 0.08
            raw_arr *= 1.16
            np.clip(raw_arr, 0.0, 1.0, out=raw_arr)
            np.power(raw_arr, 1.18, out=raw_arr)

            mix = _s_curve_blend(t_progress)
            tint_r = start_rgb[0] + (end_rgb[0] - start_rgb[0]) * mix
            tint_g = start_rgb[1] + (end_rgb[1] - start_rgb[1]) * mix
            tint_b = start_rgb[2] + (end_rgb[2] - start_rgb[2]) * mix

            np.multiply(raw_arr, tint_r * 1.65, out=rgb_f[:, :, 0])
            np.multiply(raw_arr, tint_g * 1.65, out=rgb_f[:, :, 1])
            np.multiply(raw_arr, tint_b * 1.65, out=rgb_f[:, :, 2])
            rgb_f *= _VIGNETTE
            np.clip(rgb_f, 0, 255, out=rgb_f)
            np.copyto(rgb_arr, rgb_f, casting="unsafe")

            beat_val = float(beat_arr[f_idx])
            voc_val  = float(voc_arr[f_idx])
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

            # Optional white beat flash & chromatic split (disabled when white_flash=False)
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

            # Pixel-mosaic dissolve at line endings & mid-reel cut when enabled
            if show_lyrics and is_line_end and active_word and frames_left <= 3:
                small = frame_img.resize((WIDTH // 18, HEIGHT // 18), resample=Image.Resampling.NEAREST)
                frame_img = small.resize((WIDTH, HEIGHT), resample=Image.Resampling.NEAREST)
            elif abs(f_idx - half_frame) <= 1 and white_flash:
                small = frame_img.resize((WIDTH // 18, HEIGHT // 18), resample=Image.Resampling.NEAREST)
                frame_img = small.resize((WIDTH, HEIGHT), resample=Image.Resampling.NEAREST)

            _draw_hud_overlay(frame_img, t_progress, beat_val, voc_val, song_title, artist, hud_font, f_idx)

            np.copyto(rgb_arr, np.asarray(frame_img, dtype=np.uint8))
            apply_cinema_grain(rgb_arr, intensity=8, scratch_i16=scratch_i16, half_noise=half_noise)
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
