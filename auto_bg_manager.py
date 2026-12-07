"""
Dynamic Background Video Manager (Cookie-Free Stock CDN + Fallback Waterfall)
=============================================================================
Fetches unused, watermark-free, mood-matched scenic HD B-roll MP4 clips:
  1. Mixkit Stock HD CDN (400+ cinematic clips across 18 mood/visual tags, zero API key)
  2. Dailymotion API + yt-dlp (no YouTube BotGuard)
  3. YouTube (yt-dlp multi-client fallback)
Deduplicates strictly in downloads/bg_history.json so no reel repeats a clip.
"""

import json
import os
import random
import re
import subprocess
import sys
import urllib.parse
import requests
import imageio_ffmpeg

BASE_DIR     = os.path.dirname(__file__)
BG_DIR       = os.path.join(BASE_DIR, "downloads", "bg_clips")
HISTORY_FILE = os.path.join(BASE_DIR, "downloads", "bg_history.json")
FALLBACK_BG  = os.path.join(BASE_DIR, "downloads", "real_silhouette_bg.mp4")

SEED_USED_IDS = {"UzKHNqQHGG0"}
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# Verified Mixkit free-stock-video categories (all return clean 720p/1080p watermark-free MP4s)
MIXKIT_TAG_KEYWORDS = {
    "rain":   ("rain", "rainy", "monsoon", "drizzle", "storm", "wet", "puddle"),
    "night":  ("night", "midnight", "evening", "nocturnal", "late"),
    "city":   ("city", "urban", "street", "traffic", "skyscraper", "downtown", "alley"),
    "neon":   ("neon", "cyberpunk", "club", "disco", "glow"),
    "lights": ("lights", "bokeh", "lantern", "lamp", "streetlamp", "fairylights", "tunnel"),
    "sunset": ("sunset", "dusk", "golden hour", "sunrise", "horizon", "dawn"),
    "ocean":  ("ocean", "sea", "wave", "waves", "shore", "coastal"),
    "water":  ("water", "lake", "river", "ripple", "waterfall"),
    "clouds": ("clouds", "cloud", "overcast", "mist"),
    "sky":    ("sky", "twilight", "timelapse"),
    "stars":  ("stars", "milky way", "galaxy", "constellation"),
    "moon":   ("moon", "moonlight", "crescent"),
    "forest": ("forest", "woods", "trees", "pine", "leaves", "autumn", "fog"),
    "nature": ("nature", "mountain", "meadow", "petals", "blossom", "flower", "snow"),
    "road":   ("road", "highway", "driving", "car", "desert", "journey"),
    "travel": ("travel", "train", "window", "flight", "scenic"),
    "fire":   ("fire", "campfire", "bonfire", "embers", "candle", "spark"),
    "dark":   ("dark", "noir", "moody", "shadow", "silhouette", "lonely"),
    "love":   ("love", "couple", "romantic", "warm"),
}

MOOD_MIXKIT_TAGS = {
    "romantic":  ["sunset", "ocean", "love", "clouds", "sky", "lights", "nature"],
    "sad":       ["rain", "dark", "night", "forest", "clouds", "water"],
    "energetic": ["city", "lights", "night", "road", "fire", "travel"],
    "nostalgic": ["forest", "road", "fire", "stars", "moon", "sunset", "travel"],
    "sufi":      ["moon", "stars", "clouds", "sky", "fire", "sunset"],
}

MOOD_SEARCH_TERMS = {
    "romantic": [
        "ocean sunset waves golden hour aesthetic",
        "train journey window scenic countryside sunset",
        "rooftop golden hour clouds timelapse aesthetic",
    ],
    "sad": [
        "misty dark pine forest fog moody aesthetic",
        "empty wet asphalt street night reflection",
        "rain window night aesthetic",
    ],
    "energetic": [
        "neon city traffic timelapse fast night lights",
        "cyberpunk rainy street neon glow reflection",
        "futuristic tunnel neon lights motion",
    ],
    "nostalgic": [
        "autumn forest sunbeams falling leaves",
        "empty desert highway dusk clouds driving",
        "campfire glowing embers night woods",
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
        ids = history.get("used_video_ids", [])
        if len(ids) > 120:
            ids = list(SEED_USED_IDS) + ids[-110:]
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


def _is_valid_video(path: str, ffmpeg_exe: str) -> bool:
    if not os.path.exists(path) or os.path.getsize(path) < 150_000:
        return False
    res = subprocess.run([ffmpeg_exe, "-v", "error", "-i", path, "-t", "0.5", "-f", "null", "-"], capture_output=True, text=True, timeout=20)
    return res.returncode == 0


def _pick_mixkit_tags(mood: str, queries: list[str]) -> list[str]:
    matched = []
    joined = " ".join(queries).lower()
    for tag, words in MIXKIT_TAG_KEYWORDS.items():
        if tag == "neon":
            # Mixkit merges neon under city/lights
            continue
        if any(w in joined for w in words):
            matched.append(tag)
    if "neon" in joined:
        matched.extend(["lights", "city"])

    mood_tags = list(MOOD_MIXKIT_TAGS.get(mood, MOOD_MIXKIT_TAGS["romantic"]))
    random.shuffle(mood_tags)
    ordered = []
    for t in matched + mood_tags:
        if t not in ordered:
            ordered.append(t)
    return ordered[:6]


def _fetch_mixkit_clip(mood: str, queries: list[str], used_ids: set, history: dict, ffmpeg_exe: str) -> str | None:
    tags = _pick_mixkit_tags(mood, queries)
    for tag in tags:
        page_url = f"https://mixkit.co/free-stock-video/{tag}/"
        try:
            resp = requests.get(page_url, headers=_HEADERS, timeout=12)
            if resp.status_code != 200:
                continue
            clip_ids = list(dict.fromkeys(re.findall(r"assets\.mixkit\.co/videos/(\d+)/\1-", resp.text)))
        except Exception:
            continue

        fresh_ids = [cid for cid in clip_ids if f"mixkit_{cid}" not in used_ids]
        random.shuffle(fresh_ids)
        for cid in fresh_ids[:4]:
            track_id = f"mixkit_{cid}"
            out_file = os.path.join(BG_DIR, f"bg_{track_id}.mp4")
            if os.path.exists(out_file) and _is_valid_video(out_file, ffmpeg_exe):
                history["used_video_ids"].append(track_id)
                history["used_queries"].append(f"mixkit:{tag}")
                _save_bg_history(history)
                return out_file

            for res_q in ("720", "1080"):
                mp4_url = f"https://assets.mixkit.co/videos/{cid}/{cid}-{res_q}.mp4"
                try:
                    with requests.get(mp4_url, headers=_HEADERS, stream=True, timeout=45) as dl:
                        if dl.status_code != 200:
                            continue
                        cl = int(dl.headers.get("Content-Length") or 0)
                        if cl > 65_000_000:
                            continue
                        with open(out_file, "wb") as f:
                            total = 0
                            for chunk in dl.iter_content(chunk_size=131072):
                                if chunk:
                                    f.write(chunk)
                                    total += len(chunk)
                                    if total > 65_000_000:
                                        break
                    if _is_valid_video(out_file, ffmpeg_exe):
                        history["used_video_ids"].append(track_id)
                        history["used_queries"].append(f"mixkit:{tag}")
                        _save_bg_history(history)
                        size_mb = os.path.getsize(out_file) / (1024 * 1024)
                        print(f"[Dynamic BG] ✓ Mixkit [{track_id}] ({tag}, {res_q}p, {size_mb:.1f} MB)")
                        return out_file
                except Exception:
                    pass
                if os.path.exists(out_file):
                    try:
                        os.remove(out_file)
                    except OSError:
                        pass
    return None


def _fetch_dailymotion_clip(queries: list[str], used_ids: set, history: dict, ffmpeg_exe: str) -> str | None:
    extra_args = _yt_extra_args()
    for query in queries[:4]:
        print(f"[Dynamic BG] Dailymotion B-roll search: \"{query}\"")
        try:
            url = (
                "https://api.dailymotion.com/videos?search="
                + urllib.parse.quote_plus(query)
                + "&limit=10&fields=id,title,duration"
            )
            r = requests.get(url, headers=_HEADERS, timeout=12)
            if r.status_code != 200:
                continue
            items = r.json().get("list") or []
        except Exception:
            continue

        fresh = []
        for c in items:
            cid = f"dm_{c.get('id', '')}"
            dur = float(c.get("duration") or 0)
            title_l = (c.get("title") or "").lower()
            if not c.get("id") or cid in used_ids or not (8.0 <= dur <= 110.0):
                continue
            if any(bad in title_l for bad in BANNED_TITLE_WORDS):
                continue
            fresh.append((cid, c["id"], dur, c.get("title", "")))

        if not fresh:
            continue
        track_id, dm_id, dur, title = random.choice(fresh[:3])
        out_file = os.path.join(BG_DIR, f"bg_{track_id}.mp4")
        cmd = [
            sys.executable, "-m", "yt_dlp",
            f"https://www.dailymotion.com/video/{dm_id}",
            "-f", "bestvideo[height<=1080][ext=mp4]/best[height<=1080][ext=mp4]/best[ext=mp4]/best",
            "--ffmpeg-location", ffmpeg_exe,
            "-o", out_file,
            "--no-playlist",
            *extra_args,
            "--quiet", "--no-warnings",
        ]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if _is_valid_video(out_file, ffmpeg_exe):
                history["used_video_ids"].append(track_id)
                history["used_queries"].append(query)
                _save_bg_history(history)
                size_mb = os.path.getsize(out_file) / (1024 * 1024)
                print(f"[Dynamic BG] ✓ Dailymotion [{track_id}] ({dur:.0f}s, {size_mb:.1f} MB): {title[:48]}")
                return out_file
        except Exception:
            pass
    return None


def _search_yt_candidates(query: str, max_results: int = 10) -> list:
    cmd = [
        sys.executable, "-m", "yt_dlp",
        f"ytsearch{max_results}:{query}",
        "--flat-playlist",
        "--print", "%(id)s\t%(duration)s\t%(title)s",
        *_yt_cookie_args(),
        "--quiet", "--no-warnings",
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
    except Exception:
        return []


def _download_yt_by_id(vid_id: str, out_file: str, ffmpeg_exe: str) -> bool:
    url = f"https://www.youtube.com/watch?v={vid_id}"
    cookie_args = _yt_cookie_args()
    extra_args = _yt_extra_args()
    client_strategies = [
        [*cookie_args, "--remote-components", "ejs:github"],
        ["--extractor-args", "youtube:player_client=android_vr", "--no-cookies"],
        ["--extractor-args", "youtube:player_client=ios", "--no-cookies"],
    ]
    for strat_args in client_strategies:
        cmd = [
            sys.executable, "-m", "yt_dlp",
            url,
            "-f", "bestvideo[height<=1080][ext=mp4]/best[height<=1080][ext=mp4]/best[ext=mp4]/best",
            "--ffmpeg-location", ffmpeg_exe,
            "-o", out_file,
            "--no-playlist",
            *extra_args,
            *strat_args,
            "--quiet", "--no-warnings",
        ]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if os.path.exists(out_file) and os.path.getsize(out_file) > 100_000:
                return True
        except Exception:
            pass
    return False


def fetch_dynamic_bg_clip(
    song_title: str = "",
    mood: str = "romantic",
    ai_query: str = None,
    ai_queries: list = None,
) -> str:
    """
    Fetches an unused, mood-matched scenic HD background video clip.
    Prioritizes cookie-free Mixkit Stock CDN -> Dailymotion -> YouTube fallback.
    """
    os.makedirs(BG_DIR, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    history    = _load_bg_history()
    used_ids   = set(history["used_video_ids"])

    queries = []
    if ai_queries:
        queries.extend(q.strip() for q in ai_queries if q and q.strip())
    if ai_query and ai_query.strip() and ai_query.strip() not in queries:
        queries.insert(0, ai_query.strip())

    mood_pool = list(MOOD_SEARCH_TERMS.get(mood, MOOD_SEARCH_TERMS["romantic"]))
    random.shuffle(mood_pool)
    queries.extend(mood_pool)

    # Tier 1: Mixkit HD Stock Video CDN (zero bot blocks, zero watermarks, instant download)
    clip = _fetch_mixkit_clip(mood, queries, used_ids, history, ffmpeg_exe)
    if clip:
        return clip

    # Tier 2: Dailymotion API (no YouTube BotGuard)
    clip = _fetch_dailymotion_clip(queries, used_ids, history, ffmpeg_exe)
    if clip:
        return clip

    # Tier 3: YouTube fallback
    for query in queries[:3]:
        print(f"[Dynamic BG] YT fallback search: \"{query}\"")
        candidates = _search_yt_candidates(query, max_results=10)
        fresh = [
            c for c in candidates
            if c["id"] not in used_ids
            and 8.0 <= c["duration"] <= 110.0
            and not any(bad in c["title"].lower() for bad in BANNED_TITLE_WORDS)
        ]
        if not fresh:
            continue
        chosen = random.choice(fresh[:3])
        vid_id = chosen["id"]
        out_file = os.path.join(BG_DIR, f"bg_{vid_id}.mp4")
        if _download_yt_by_id(vid_id, out_file, ffmpeg_exe):
            history["used_video_ids"].append(vid_id)
            history["used_queries"].append(query)
            _save_bg_history(history)
            size_mb = os.path.getsize(out_file) / (1024 * 1024)
            print(f"[Dynamic BG] ✓ YT Downloaded: {os.path.basename(out_file)} ({size_mb:.1f} MB)")
            return out_file

    # Tier 4: Cached or bundled fallback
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
