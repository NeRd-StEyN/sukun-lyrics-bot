"""
Dynamic Background Video Manager (YouTube ID Deduplication)
============================================================
Searches multiple YouTube candidates (ytsearch10), skips any YouTube video ID
already used in previous reels (including the overused silhouette clip UzKHNqQHGG0),
filters out tiny (<8s) or long (>10m) or lyric-overlay videos, and caches clips
by unique YouTube ID.
"""

import json
import os
import random
import subprocess
import sys
import imageio_ffmpeg

BASE_DIR     = os.path.dirname(__file__)
BG_DIR       = os.path.join(BASE_DIR, "downloads", "bg_clips")
HISTORY_FILE = os.path.join(BASE_DIR, "downloads", "bg_history.json")
FALLBACK_BG  = os.path.join(BASE_DIR, "downloads", "real_silhouette_bg.mp4")

# Known overused video ID so we never re-pick it on searches
SEED_USED_IDS = {"UzKHNqQHGG0"}

MOOD_SEARCH_TERMS = {
    "romantic": [
        "ocean sunset waves golden hour aesthetic b roll no copyright",
        "train journey window scenic countryside sunset aesthetic footage",
        "cherry blossom petals slow motion wind aesthetic vertical",
        "rooftop golden hour clouds timelapse cinematic footage",
    ],
    "sad": [
        "misty dark pine forest fog moody drone aesthetic footage",
        "empty wet asphalt street night reflection noir b roll",
        "dramatic ocean storm waves dark clouds slow motion",
        "snow falling dark streetlamp winter night quiet footage",
    ],
    "energetic": [
        "neon city traffic timelapse fast night lights 4k b roll",
        "cyberpunk rainy street neon glow reflection aesthetic",
        "fireworks slow motion night sky aesthetic footage",
        "futuristic tunnel neon lights motion background loop",
    ],
    "nostalgic": [
        "autumn forest sunbeams falling leaves slow motion 4k",
        "empty desert highway dusk clouds driving aesthetic footage",
        "campfire glowing embers night woods slow motion",
        "starry milky way lake reflection night timelapse 4k",
    ],
}

BANNED_TITLE_WORDS = (
    "lyric", "lyrics", "whatsapp", "status", "full song", "audio", "karaoke", "ringtone",
    "tutorial", "how to", "review", "unboxing", "podcast", "reaction", "vlog", "pots", "gravel",
    "news", "breaking", "gaza", "ukraine", "russia", "israel", "palestine", "war", "conflict",
    "destruction", "attack", "military", "explosion", "killed", "protest", "police", "disaster",
    "earthquake", "flood", "bbc", "cnn", "reuters", "al jazeera", "wion", "ndtv", "fox news",
)


def _load_bg_history() -> dict:
    data = {"used_video_ids": list(SEED_USED_IDS), "used_queries": []}
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                ids = set(loaded.get("used_video_ids", [])) | SEED_USED_IDS
                data["used_video_ids"] = list(ids)
                data["used_queries"] = loaded.get("used_queries", [])
        except Exception:
            pass
    return data


def _save_bg_history(history: dict):
    try:
        os.makedirs(os.path.dirname(HISTORY_FILE), exist_ok=True)
        # Keep recent 100 IDs while preserving seed exclusion
        ids = history.get("used_video_ids", [])
        if len(ids) > 100:
            ids = list(SEED_USED_IDS) + ids[-95:]
        history["used_video_ids"] = ids
        history["used_queries"] = history.get("used_queries", [])[-30:]
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)
    except Exception:
        pass


def _yt_cookie_args() -> list[str]:
    cookie_file = os.getenv("YT_COOKIES_FILE", "").strip()
    if cookie_file and os.path.exists(cookie_file) and os.path.getsize(cookie_file) > 50:
        return ["--cookies", cookie_file]
    return ["--no-cookies"]


def _yt_extra_args() -> list[str]:
    proxy = os.getenv("YT_PROXY", "").strip()
    return ["--proxy", proxy] if proxy else []


def _search_candidates(query: str, max_results: int = 10) -> list:
    """Fast flat metadata scan via yt-dlp without downloading videos."""
    cmd = [
        sys.executable, "-m", "yt_dlp",
        f"ytsearch{max_results}:{query}",
        "--flat-playlist",
        "--print", "%(id)s\t%(duration)s\t%(title)s",
        *_yt_cookie_args(),
        "--quiet",
        "--no-warnings",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        candidates = []
        for line in res.stdout.splitlines():
            parts = line.split("\t", 2)
            if len(parts) < 3:
                continue
            vid_id, dur_str, title = parts[0].strip(), parts[1].strip(), parts[2].strip()
            try:
                dur = float(dur_str)
            except ValueError:
                dur = 0.0
            candidates.append({"id": vid_id, "duration": dur, "title": title})
        return candidates
    except Exception as e:
        print(f"[Dynamic BG] Search error for '{query}': {e}")
        return []


def _download_by_id(vid_id: str, out_file: str, ffmpeg_exe: str) -> bool:
    url = f"https://www.youtube.com/watch?v={vid_id}"
    cookie_args = _yt_cookie_args()
    extra_args = _yt_extra_args()
    client_strategies = [
        ("default+cookies", [*cookie_args, "--remote-components", "ejs:github"]),
        ("android_vr", ["--extractor-args", "youtube:player_client=android_vr", "--no-cookies"]),
        ("ios", ["--extractor-args", "youtube:player_client=ios", "--no-cookies"]),
        ("tv+web+cookies", ["--extractor-args", "youtube:player_client=tv,web", *cookie_args, "--remote-components", "ejs:github"]),
    ]
    for strat_name, strat_args in client_strategies:
        cmd = [
            sys.executable, "-m", "yt_dlp",
            url,
            "-f", "bestvideo[height<=1080][ext=mp4]/best[height<=1080][ext=mp4]/best[ext=mp4]/best",
            "--ffmpeg-location", ffmpeg_exe,
            "-o", out_file,
            "--no-playlist",
            *extra_args,
            *strat_args,
            "--quiet",
            "--no-warnings",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if os.path.exists(out_file) and os.path.getsize(out_file) > 100_000:
                return True
            if res.returncode != 0 and res.stderr:
                print(f"[Dynamic BG] {vid_id} ({strat_name}) warning: {res.stderr.strip()[:140]}")
        except Exception as e:
            print(f"[Dynamic BG] {vid_id} ({strat_name}) failed: {e}")
    return False


def fetch_dynamic_bg_clip(
    song_title: str = "",
    mood: str = "romantic",
    ai_query: str = None,
    ai_queries: list = None,
) -> str:
    """
    Fetches a genuinely unused, mood-matched background video clip.
    Deduplicates strictly by YouTube video ID so different queries never
    silently resolve to the same clip twice in a row.
    """
    os.makedirs(BG_DIR, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    history    = _load_bg_history()
    used_ids   = set(history["used_video_ids"])

    # Build ordered list of queries to try
    queries = []
    if ai_queries:
        queries.extend(q.strip() for q in ai_queries if q and q.strip())
    if ai_query and ai_query.strip() and ai_query.strip() not in queries:
        queries.insert(0, ai_query.strip())

    # Add mood fallbacks (shuffled so fallback variety stays fresh)
    mood_pool = list(MOOD_SEARCH_TERMS.get(mood, MOOD_SEARCH_TERMS["romantic"]))
    random.shuffle(mood_pool)
    queries.extend(mood_pool)

    for query in queries[:5]:
        print(f"[Dynamic BG] Searching unused footage for: \"{query}\"")
        candidates = _search_candidates(query, max_results=10)

        fresh = []
        for c in candidates:
            title_l = c["title"].lower()
            if c["id"] in used_ids:
                continue
            if not (8.0 <= c["duration"] <= 110.0):
                continue
            if any(bad in title_l for bad in BANNED_TITLE_WORDS):
                continue
            fresh.append(c)

        if not fresh:
            # Relax banned-word check except keeping used_ids & duration bounds
            fresh = [
                c for c in candidates
                if c["id"] not in used_ids and (8.0 <= c["duration"] <= 110.0)
            ]

        if not fresh:
            continue

        # Pick from top 3 fresh results randomly for extra visual variety
        chosen   = random.choice(fresh[:3])
        vid_id   = chosen["id"]
        out_file = os.path.join(BG_DIR, f"bg_{vid_id}.mp4")

        print(f"[Dynamic BG] Selected [{vid_id}] ({chosen['duration']:.0f}s): {chosen['title'][:60]}")
        if os.path.exists(out_file) and os.path.getsize(out_file) > 100_000:
            history["used_video_ids"].append(vid_id)
            history["used_queries"].append(query)
            _save_bg_history(history)
            return out_file

        if _download_by_id(vid_id, out_file, ffmpeg_exe):
            history["used_video_ids"].append(vid_id)
            history["used_queries"].append(query)
            _save_bg_history(history)
            size_mb = os.path.getsize(out_file) / (1024 * 1024)
            print(f"[Dynamic BG] ✓ Downloaded: {os.path.basename(out_file)} ({size_mb:.1f} MB)")
            return out_file

    # Fallback: pick a previously cached clip other than FALLBACK_BG if any exist
    cached = [
        os.path.join(BG_DIR, f) for f in os.listdir(BG_DIR)
        if f.endswith(".mp4") and os.path.getsize(os.path.join(BG_DIR, f)) > 100_000
    ]
    if cached:
        pick = random.choice(cached)
        print(f"[Dynamic BG] Using alternate cached clip: {os.path.basename(pick)}")
        return pick

    if os.path.exists(FALLBACK_BG):
        print(f"[Dynamic BG] Using fallback: {FALLBACK_BG}")
        return FALLBACK_BG

    return None
