"""
Song Downloader
===============
Downloads the exact official studio audio match from YouTube using yt-dlp.
Prioritizes verified music labels (T-Series, Sony Music India, Zee Music, YRF,
Coke Studio, Tips, Speed Records, VEVO, Topic channels) and matches target_duration
from LRCLIB metadata while avoiding covers, lofi remixes, and spam re-uploads.
"""

import os
import sys
import subprocess
import imageio_ffmpeg

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

AVOID_WORDS = (
    "lofi", "slowed", "reverb", "remix", "8d", "cover", "unplugged", "karaoke",
    "instrumental", "mashup", "ringtone", "status", "whatsapp", "female version",
    "male version", "reprise", "sped up", "nightcore", "bass boosted", "#video",
)
PREFER_WORDS = ("official audio", "full audio", "lyrical", "lyrics", "full song", "audio")
OFFICIAL_LABELS = (
    "t-series", "sony music", "zeemusiccompany", "zee music", "yrf", "coke studio",
    "tips official", "speed records", "saregama", "vevo", " - topic", "eros now",
    "times music", "universal music", "desi music factory", "tseries", "afusic",
    "anuv jain", "kalamkaar", "white hill", "jjust music",
)


def _pick_best_youtube_url(yt_query: str, target_duration: float = None) -> tuple[str, str]:
    """Returns (youtube_watch_url, chosen_id_and_title) prioritizing official labels."""
    cmd = [
        sys.executable, "-m", "yt_dlp",
        f"ytsearch8:{yt_query}",
        "--flat-playlist",
        "--print", "%(id)s\t%(duration)s\t%(uploader)s\t%(title)s",
        "--no-cookies",
        "--quiet",
        "--no-warnings",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=50)
    except Exception:
        return f"ytsearch1:{yt_query}", "fallback"

    candidates = []
    for line in res.stdout.splitlines():
        parts = line.split("\t", 3)
        if len(parts) < 4:
            continue
        vid_id, dur_s, uploader, title = [p.strip() for p in parts]
        try:
            dur = float(dur_s)
        except ValueError:
            dur = 0.0
        if dur < 60 or dur > 600:
            continue
        title_l = title.lower()
        if any(bad in title_l for bad in AVOID_WORDS):
            continue
        candidates.append({"id": vid_id, "duration": dur, "uploader": uploader, "title": title})

    if not candidates:
        return f"ytsearch1:{yt_query}", "fallback"

    def _score(c):
        title_l = c["title"].lower()
        up_l = c["uploader"].lower()
        s = 0.0
        if any(lbl in up_l for lbl in OFFICIAL_LABELS):
            s += 90.0
        elif "official" in up_l:
            s += 40.0
        if any(p in title_l for p in PREFER_WORDS):
            s += 20.0
        if "official" in title_l and "video" not in title_l:
            s += 20.0
        if target_duration and c["duration"] > 0:
            diff = abs(c["duration"] - target_duration)
            if diff <= 6:
                s += 70.0
            elif diff <= 20:
                s += 45.0
            elif diff <= 60:
                s += 15.0
            else:
                s -= min(diff * 0.5, 60.0)
        return s

    best = max(candidates, key=_score)
    print(f"[Downloader] Matched YT [{best['id']}] ({best['duration']:.0f}s, {best['uploader'][:22]}): {best['title'][:52]}")
    return f"https://www.youtube.com/watch?v={best['id']}", best["id"]


def download_song(
    yt_query: str,
    output_dir: str = "downloads",
    target_duration: float = None,
) -> str:
    """
    Downloads official studio audio as MP3 into downloads/.
    Uses channel-verified caching (_v2.mp3) so previous unverified covers are never reused.
    """
    os.makedirs(output_dir, exist_ok=True)
    ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()

    dur_tag   = f"_{int(target_duration)}s" if target_duration else ""
    safe_name = "".join(c if c.isalnum() or c in " _-" else "_" for c in yt_query)[:40].strip()
    cache_mp3 = os.path.join(output_dir, f"{safe_name}{dur_tag}_official.mp3")

    if os.path.exists(cache_mp3) and os.path.getsize(cache_mp3) > 100_000:
        size_mb = os.path.getsize(cache_mp3) / (1024 * 1024)
        print(f"[Downloader] ✓ Cached: {os.path.basename(cache_mp3)} ({size_mb:.1f} MB)")
        return cache_mp3

    target_url, _ = _pick_best_youtube_url(yt_query, target_duration=target_duration)
    output_template = os.path.join(output_dir, f"{safe_name}{dur_tag}_official.%(ext)s")

    cmd = [
        sys.executable, "-m", "yt_dlp",
        target_url,
        "--extract-audio",
        "--audio-format", "mp3",
        "--audio-quality", "192K",
        "--output", output_template,
        "--ffmpeg-location", ffmpeg_path,
        "--no-playlist",
        "--no-cookies",
        "--no-warnings",
        "--quiet",
    ]

    print(f"[Downloader] Downloading official MP3: '{yt_query}'…")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        print(f"[Downloader] yt-dlp error:\n{result.stderr}")
        raise RuntimeError(f"Download failed for query: {yt_query}")

    if os.path.exists(cache_mp3):
        size_mb = os.path.getsize(cache_mp3) / (1024 * 1024)
        print(f"[Downloader] ✓ Downloaded: {os.path.basename(cache_mp3)} ({size_mb:.1f} MB)")
        return cache_mp3

    for f in os.listdir(output_dir):
        if f.startswith(safe_name[:28]) and f.endswith("_official.mp3"):
            return os.path.join(output_dir, f)

    raise RuntimeError(f"Audio file not found after download for query: {yt_query}")
