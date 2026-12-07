"""
Song Downloader
===============
Downloads duration-matched official studio audio as MP3 using a 4-tier waterfall
designed to work reliably on both local machines and cloud CI (GitHub Actions)
without requiring YouTube cookies:
  1. JioSaavn Direct Studio API (320kbps AAC from official Indian music labels)
  2. JioSaavn Public Mirror API (redundant edge in case direct API geo-limits CI)
  3. Dailymotion API + SoundCloud (yt-dlp extractors without YouTube BotGuard)
  4. YouTube (yt-dlp multi-client fallback)
"""

import base64
import html
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import requests
import imageio_ffmpeg

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

AVOID_WORDS = (
    "lofi", "lo-fi", "slowed", "reverb", "remix", "8d", "cover", "unplugged",
    "karaoke", "instrumental", "mashup", "ringtone", "status", "whatsapp",
    "female version", "male version", "reprise", "sped up", "nightcore",
    "bass boosted", "#video", " x ", "live", "acoustic", "concert", "dj ",
)
PREFER_WORDS = ("official audio", "full audio", "lyrical", "lyrics", "full song", "audio")
OFFICIAL_LABELS = (
    "t-series", "sony music", "zeemusiccompany", "zee music", "yrf", "coke studio",
    "tips official", "tips industries", "speed records", "saregama", "vevo",
    " - topic", "eros now", "times music", "universal music", "desi music factory",
    "tseries", "afusic", "anuv jain", "kalamkaar", "white hill", "jjust music",
    "warner music", "run-up records",
)
_NOISE_QUERY_WORDS = ("official audio", "official lyrical", "lyrical audio", "full audio", "lyrics", "official")
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_COOKIE_LOGGED = False


def _yt_cookie_args() -> list[str]:
    """Uses exported YouTube cookies file when provided."""
    global _COOKIE_LOGGED
    cookie_file = os.getenv("YT_COOKIES_FILE", "").strip()
    if cookie_file and os.path.exists(cookie_file) and os.path.getsize(cookie_file) > 50:
        if not _COOKIE_LOGGED:
            print(f"[Downloader] Using YT_COOKIES_FILE ({os.path.getsize(cookie_file)} bytes)")
            _COOKIE_LOGGED = True
        return ["--cookies", cookie_file]
    if not _COOKIE_LOGGED:
        print("[Downloader] YT_COOKIES not set (primary studio sources require no cookies)")
        _COOKIE_LOGGED = True
    return ["--no-cookies"]


def _yt_extra_args() -> list[str]:
    proxy = os.getenv("YT_PROXY", "").strip()
    return ["--proxy", proxy] if proxy else []


def _clean_search_query(yt_query: str, song_title: str = "", artist: str = "") -> str:
    if song_title:
        return f"{song_title} {artist}".strip()
    q = yt_query
    for w in _NOISE_QUERY_WORDS:
        q = re.sub(rf"\b{re.escape(w)}\b", "", q, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", q).strip() or yt_query


def _score_candidate(
    title: str,
    artists: str,
    label: str,
    duration: float,
    target_duration: float = None,
    song_title: str = "",
    artist: str = "",
) -> float:
    """Scores an audio candidate by studio authenticity, metadata match, and duration."""
    title_l = html.unescape(title or "").lower()
    artists_l = html.unescape(artists or "").lower()
    label_l = html.unescape(label or "").lower()
    score = 0.0

    for bad in AVOID_WORDS:
        if bad in title_l and (not song_title or bad not in song_title.lower()):
            score -= 85.0

    if song_title:
        st_l = song_title.lower().strip()
        if title_l == st_l:
            score += 90.0
        elif title_l.startswith(st_l + " (") or st_l in title_l:
            score += 55.0

    if artist:
        first_artist = artist.lower().split(",")[0].strip()
        if first_artist and (first_artist in artists_l or first_artist in title_l or first_artist in label_l):
            score += 45.0

    if any(lbl in label_l or lbl in artists_l for lbl in OFFICIAL_LABELS):
        score += 75.0
    elif "official" in label_l:
        score += 30.0

    if any(p in title_l for p in PREFER_WORDS):
        score += 15.0

    if target_duration and duration > 0:
        diff = abs(duration - target_duration)
        if diff <= 6:
            score += 80.0
        elif diff <= 15:
            score += 55.0
        elif diff <= 35:
            score += 20.0
        else:
            score -= min(diff * 0.7, 90.0)
    return score


def _transcode_to_mp3(src_path: str, dst_mp3: str, ffmpeg_path: str) -> bool:
    cmd = [
        ffmpeg_path, "-y",
        "-i", src_path,
        "-vn",
        "-c:a", "libmp3lame",
        "-b:a", "192k",
        dst_mp3,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return res.returncode == 0 and os.path.exists(dst_mp3) and os.path.getsize(dst_mp3) > 100_000


def _download_direct_stream(stream_url: str, dst_mp3: str, ffmpeg_path: str) -> bool:
    """Streams M4A/MP4/MP3 from CDN URL to temp file and encodes 192k MP3."""
    fd, tmp_in = tempfile.mkstemp(prefix="jio_raw_", suffix=".mp4")
    os.close(fd)
    try:
        with requests.get(stream_url, headers=_HEADERS, stream=True, timeout=45) as resp:
            if resp.status_code != 200:
                return False
            with open(tmp_in, "wb") as f:
                for chunk in resp.iter_content(chunk_size=131072):
                    if chunk:
                        f.write(chunk)
        if os.path.getsize(tmp_in) < 150_000:
            return False
        return _transcode_to_mp3(tmp_in, dst_mp3, ffmpeg_path)
    except Exception:
        return False
    finally:
        if os.path.exists(tmp_in):
            try:
                os.remove(tmp_in)
            except OSError:
                pass


def _decrypt_jiosaavn_url(enc_url: str) -> str:
    from Crypto.Cipher import DES
    cipher = DES.new(b"38346591", DES.MODE_ECB)
    dec = cipher.decrypt(base64.b64decode(enc_url.strip()))
    pad = dec[-1]
    if 1 <= pad <= 8:
        dec = dec[:-pad]
    return dec.decode("utf-8")


def _try_jiosaavn_direct(query: str, target_duration: float, dst_mp3: str, ffmpeg_path: str, song_title: str = "", artist: str = "") -> bool:
    try:
        api_url = (
            "https://www.jiosaavn.com/api.php?__call=search.getResults"
            f"&_format=json&_marker=0&cc=in&includeMetaTags=1&n=8&q={urllib.parse.quote_plus(query)}"
        )
        r = requests.get(api_url, headers=_HEADERS, timeout=15)
        if r.status_code != 200:
            return False
        results = r.json().get("results") or []
    except Exception as e:
        print(f"[Downloader] JioSaavn Direct skipped: {e}")
        return False

    cands = []
    for item in results:
        enc = item.get("encrypted_media_url")
        if not enc:
            continue
        try:
            dur = float(item.get("duration") or 0)
        except ValueError:
            dur = 0.0
        if not (55.0 <= dur <= 600.0):
            continue
        title = item.get("song", "")
        artists = ", ".join(filter(None, [item.get("primary_artists", ""), item.get("singers", "")]))
        label = item.get("label", "")
        sc = _score_candidate(title, artists, label, dur, target_duration, song_title, artist)
        cands.append((sc, dur, title, label, enc))

    for sc, dur, title, label, enc in sorted(cands, key=lambda x: x[0], reverse=True)[:3]:
        try:
            base_url = _decrypt_jiosaavn_url(enc)
        except Exception as e:
            print(f"[Downloader] JioSaavn decrypt error: {e}")
            return False
        for bitrate in ("_320.mp4", "_160.mp4"):
            hq_url = base_url.replace("_96.mp4", bitrate)
            if _download_direct_stream(hq_url, dst_mp3, ffmpeg_path):
                print(f"[Downloader] ✓ JioSaavn Studio ({dur:.0f}s, {html.unescape(label)[:22]}): {html.unescape(title)[:48]}")
                return True
    return False


def _try_jiosaavn_mirror(query: str, target_duration: float, dst_mp3: str, ffmpeg_path: str, song_title: str = "", artist: str = "") -> bool:
    try:
        api_url = f"https://saavn.sumit.co/api/search/songs?query={urllib.parse.quote_plus(query)}&limit=8"
        r = requests.get(api_url, headers=_HEADERS, timeout=15)
        if r.status_code != 200:
            return False
        results = (r.json().get("data") or {}).get("results") or []
    except Exception as e:
        print(f"[Downloader] JioSaavn Mirror skipped: {e}")
        return False

    cands = []
    for item in results:
        dls = item.get("downloadUrl") or []
        if not dls:
            continue
        try:
            dur = float(item.get("duration") or 0)
        except (TypeError, ValueError):
            dur = 0.0
        if not (55.0 <= dur <= 600.0):
            continue
        title = item.get("name", "")
        primary = (item.get("artists") or {}).get("primary") or []
        artists = ", ".join(a.get("name", "") for a in primary if isinstance(a, dict))
        label = item.get("label", "")
        sc = _score_candidate(title, artists, label, dur, target_duration, song_title, artist)
        cands.append((sc, dur, title, label, dls))

    for sc, dur, title, label, dls in sorted(cands, key=lambda x: x[0], reverse=True)[:3]:
        # Prefer highest bitrate URLs first (list ends with 320kbps)
        urls = [d.get("url") for d in reversed(dls) if isinstance(d, dict) and d.get("url")]
        for stream_url in urls[:2]:
            if _download_direct_stream(stream_url, dst_mp3, ffmpeg_path):
                print(f"[Downloader] ✓ JioSaavn Mirror ({dur:.0f}s, {html.unescape(label)[:22]}): {html.unescape(title)[:48]}")
                return True
    return False


def _try_dailymotion_or_soundcloud(query: str, target_duration: float, output_template: str, dst_mp3: str, ffmpeg_path: str, song_title: str = "", artist: str = "") -> bool:
    candidates = []
    # A. Dailymotion Search API
    try:
        dm_url = (
            "https://api.dailymotion.com/videos?search="
            + urllib.parse.quote_plus(query)
            + "&limit=8&fields=id,title,duration"
        )
        dm_res = requests.get(dm_url, headers=_HEADERS, timeout=12)
        if dm_res.status_code == 200:
            for item in dm_res.json().get("list") or []:
                dur = float(item.get("duration") or 0)
                if not (55.0 <= dur <= 600.0):
                    continue
                if target_duration and abs(dur - target_duration) > 35.0:
                    continue
                title = item.get("title", "")
                sc = _score_candidate(title, "", "", dur, target_duration, song_title, artist)
                candidates.append((sc, f"https://www.dailymotion.com/video/{item['id']}", f"DM:{item['id']}"))
    except Exception:
        pass

    # B. SoundCloud flat search (yt-dlp built-in)
    try:
        sc_cmd = [
            sys.executable, "-m", "yt_dlp",
            f"scsearch8:{query}",
            "--flat-playlist",
            "--print", "%(id)s\t%(duration)s\t%(uploader)s\t%(title)s\t%(webpage_url)s",
            "--quiet", "--no-warnings",
        ]
        res = subprocess.run(sc_cmd, capture_output=True, text=True, timeout=25)
        for line in res.stdout.splitlines():
            parts = line.split("\t", 4)
            if len(parts) < 5:
                continue
            vid_id, dur_s, uploader, title, web_url = [p.strip() for p in parts]
            try:
                dur = float(dur_s)
            except ValueError:
                dur = 0.0
            if not (55.0 <= dur <= 600.0):
                continue
            if target_duration and abs(dur - target_duration) > 35.0:
                continue
            sc = _score_candidate(title, uploader, "", dur, target_duration, song_title, artist)
            candidates.append((sc, web_url, f"SC:{vid_id}"))
    except Exception:
        pass

    extra_args = _yt_extra_args()
    for _, url, tag in sorted(candidates, key=lambda x: x[0], reverse=True)[:3]:
        cmd = [
            sys.executable, "-m", "yt_dlp",
            url,
            "-f", "bestaudio/best",
            "--extract-audio",
            "--audio-format", "mp3",
            "--audio-quality", "192K",
            "--output", output_template,
            "--ffmpeg-location", ffmpeg_path,
            "--no-playlist",
            *extra_args,
            "--no-warnings", "--quiet",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            if res.returncode == 0 and os.path.exists(dst_mp3) and os.path.getsize(dst_mp3) > 100_000:
                print(f"[Downloader] ✓ Fallback stream ({tag}) downloaded")
                return True
        except Exception:
            pass
    return False


def _pick_top_youtube_urls(yt_query: str, target_duration: float = None, limit: int = 3) -> list[tuple[str, str]]:
    """Returns up to `limit` [(youtube_watch_url, vid_id)] prioritized by official label & duration."""
    cmd = [
        sys.executable, "-m", "yt_dlp",
        f"ytsearch8:{yt_query}",
        "--flat-playlist",
        "--print", "%(id)s\t%(duration)s\t%(uploader)s\t%(title)s",
        *_yt_cookie_args(),
        "--quiet",
        "--no-warnings",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=50)
    except Exception:
        return [(f"ytsearch1:{yt_query}", "fallback")]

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
        return [(f"ytsearch1:{yt_query}", "fallback")]

    ranked = sorted(
        candidates,
        key=lambda c: _score_candidate(c["title"], c["uploader"], c["uploader"], c["duration"], target_duration),
        reverse=True,
    )[:limit]
    best = ranked[0]
    print(f"[Downloader] YT candidate [{best['id']}] ({best['duration']:.0f}s): {best['title'][:48]}")
    return [(f"https://www.youtube.com/watch?v={c['id']}", c["id"]) for c in ranked]


def _pick_best_youtube_url(yt_query: str, target_duration: float = None) -> tuple[str, str]:
    return _pick_top_youtube_urls(yt_query, target_duration=target_duration, limit=1)[0]


def download_song(
    yt_query: str,
    output_dir: str = "downloads",
    target_duration: float = None,
    song_title: str = "",
    artist: str = "",
) -> str:
    """
    Downloads official studio audio as MP3 into downloads/.
    Prioritizes cookie-free JioSaavn Studio CDN, then JioSaavn Mirror,
    then Dailymotion/SoundCloud, with YouTube kept as last resort.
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

    clean_q = _clean_search_query(yt_query, song_title=song_title, artist=artist)
    output_template = os.path.join(output_dir, f"{safe_name}{dur_tag}_official.%(ext)s")

    print(f"[Downloader] Fetching studio audio: '{clean_q}'…")

    # Tier 1: JioSaavn Official Direct Studio API
    if _try_jiosaavn_direct(clean_q, target_duration, cache_mp3, ffmpeg_path, song_title, artist):
        return cache_mp3

    # Tier 2: JioSaavn Mirror API
    if _try_jiosaavn_mirror(clean_q, target_duration, cache_mp3, ffmpeg_path, song_title, artist):
        return cache_mp3

    # Tier 3: Dailymotion / SoundCloud (no YouTube BotGuard)
    if _try_dailymotion_or_soundcloud(clean_q, target_duration, output_template, cache_mp3, ffmpeg_path, song_title, artist):
        return cache_mp3

    # Tier 4: YouTube last-resort fallback
    candidate_urls = _pick_top_youtube_urls(yt_query, target_duration=target_duration, limit=2)
    cookie_args = _yt_cookie_args()
    extra_args = _yt_extra_args()
    client_strategies = [
        ("default+cookies", [*cookie_args, "--remote-components", "ejs:github"]),
        ("android_vr", ["--extractor-args", "youtube:player_client=android_vr", "--no-cookies"]),
        ("ios", ["--extractor-args", "youtube:player_client=ios", "--no-cookies"]),
    ]
    last_stderr = ""
    for target_url, vid_id in candidate_urls:
        for strat_name, strat_args in client_strategies:
            cmd = [
                sys.executable, "-m", "yt_dlp",
                target_url,
                "-f", "bestaudio/best",
                "--extract-audio",
                "--audio-format", "mp3",
                "--audio-quality", "192K",
                "--output", output_template,
                "--ffmpeg-location", ffmpeg_path,
                "--no-playlist",
                *extra_args,
                *strat_args,
                "--no-warnings", "--quiet",
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if result.returncode == 0 and os.path.exists(cache_mp3) and os.path.getsize(cache_mp3) > 100_000:
                size_mb = os.path.getsize(cache_mp3) / (1024 * 1024)
                print(f"[Downloader] ✓ YT fallback downloaded: {os.path.basename(cache_mp3)} ({size_mb:.1f} MB)")
                return cache_mp3
            last_stderr = result.stderr.strip()
            print(f"[Downloader] YT {vid_id} ({strat_name}) failed, trying next…")

    for f in os.listdir(output_dir):
        if f.startswith(safe_name[:28]) and f.endswith("_official.mp3"):
            return os.path.join(output_dir, f)

    raise RuntimeError(f"Download failed across all tiers for '{clean_q}': {last_stderr[:180]}")
