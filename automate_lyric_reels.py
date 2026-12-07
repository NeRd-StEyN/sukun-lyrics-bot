"""
automate_lyric_reels.py — 28s Main Hook Pipeline + Instagram Post
==================================================================
Full automated pipeline: pick song -> LRCLIB lyrics -> download audio ->
art direction -> BG video -> Gemini chorus + vocal-energy Hinglish subtitles ->
render 28s reel -> upload to catbox.moe -> post to Instagram via Make.com

Run:  python automate_lyric_reels.py
"""

import os
import sys
import tempfile
import time
import requests
from dotenv import load_dotenv

load_dotenv()

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from song_library       import pick_random_song, get_last_used_song, save_last_used_song
from lyrics_syncer      import fetch_synced_track
from song_downloader    import download_song
from smart_art_director import analyze_song_aesthetic
from auto_bg_manager    import fetch_dynamic_bg_clip
from perfect_vocal_sync import extract_vocal_word_timings
from studio_composer    import compose_studio_reel

MAKE_WEBHOOK_URL = os.getenv("MAKE_WEBHOOK_URL") or "https://hook.eu1.make.com/yqhf6mg4ddetqk5altuoraocg4r6esth"
DOWNLOAD_DIR     = os.path.join(os.path.dirname(__file__), "downloads")
REEL_DURATION    = 28.0

os.makedirs(DOWNLOAD_DIR, exist_ok=True)


def _verify_direct_mp4(url: str) -> bool:
    """Confirms URL returns raw video/mp4 bytes (no HTML interstitials) for Instagram Graph API."""
    try:
        r = requests.get(
            url,
            headers={"User-Agent": "facebookexternalhit/1.1"},
            stream=True,
            timeout=15,
            allow_redirects=True,
        )
        ct = r.headers.get("Content-Type", "").lower()
        chunk = next(r.iter_content(64), b"")
        r.close()
        return r.status_code == 200 and ("video" in ct or b"ftyp" in chunk)
    except Exception:
        return False


def upload_to_cloudinary(file_path: str, cloud_name: str, upload_preset: str) -> str:
    print("\n[Upload] Uploading video to Cloudinary CDN…")
    url = f"https://api.cloudinary.com/v1_1/{cloud_name}/video/upload"
    with open(file_path, "rb") as f:
        res = requests.post(
            url,
            data={"upload_preset": upload_preset},
            files={"file": (os.path.basename(file_path), f, "video/mp4")},
            timeout=180,
        )
    if res.status_code == 200:
        sec_url = res.json().get("secure_url", "").strip()
        if sec_url.startswith("http"):
            print(f"[Upload] ✓ Cloudinary CDN URL: {sec_url}")
            return sec_url
    raise RuntimeError(f"Cloudinary upload failed: {res.status_code} — {res.text[:220]}")


def upload_to_catbox(file_path: str) -> str:
    """Uploads rendered MP4 via Cloudinary (recommended for GitHub Actions) or catbox.moe."""
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
    upload_preset = os.getenv("CLOUDINARY_UPLOAD_PRESET", "").strip()
    if cloud_name and upload_preset:
        url = upload_to_cloudinary(file_path, cloud_name, upload_preset)
        if _verify_direct_mp4(url):
            return url
        raise RuntimeError(f"Cloudinary URL did not serve direct video/mp4: {url}")

    print("\n[Upload] Uploading video to catbox.moe…")
    with open(file_path, "rb") as f:
        res = requests.post(
            "https://catbox.moe/user/api.php",
            data={"reqtype": "fileupload"},
            files={"fileToUpload": (os.path.basename(file_path), f, "video/mp4")},
            timeout=120,
        )
    if res.status_code == 200 and res.text.strip().startswith("http"):
        url = res.text.strip()
        if _verify_direct_mp4(url):
            print(f"[Upload] ✓ Public URL: {url}")
            return url
    raise RuntimeError(
        f"catbox.moe upload failed ({res.status_code}: {res.text[:140]}). "
        "On GitHub Actions IPs, set CLOUDINARY_CLOUD_NAME and CLOUDINARY_UPLOAD_PRESET secrets."
    )


def post_to_instagram(public_video_url: str, caption: str):
    print("\n[Instagram] Sending to Make.com webhook…")
    res = requests.post(MAKE_WEBHOOK_URL, json={"video_url": public_video_url, "caption": caption}, timeout=30)
    print(f"[Instagram] Response: HTTP {res.status_code} — {res.text[:100]}")
    if res.status_code == 200:
        print("[Instagram] 🎉 Reel posted to Instagram!")
    else:
        print("[Instagram] ⚠ Webhook error. Check Make.com logs.")


def run():
    print("\n" + "=" * 65)
    print("  🎵 LYRIC REEL AUTOMATION — 28s Main Hook + Real Hinglish")
    print("=" * 65 + "\n")

    # ── 1-3. Pick fresh song, fetch lyrics & studio audio (self-healing retry) ──
    last = get_last_used_song()
    tried_titles = {last} if last else set()
    song = lrc_track = audio_path = None
    lrc_lines, lrc_dur = [], None

    for attempt in range(1, 4):
        cand = pick_random_song(exclude_title=last)
        for _ in range(10):
            if cand["title"] not in tried_titles:
                break
            cand = pick_random_song(exclude_title=cand["title"])
        tried_titles.add(cand["title"])
        last = cand["title"]

        print(f"[1/7] Song (try {attempt}/3): {cand['title']} — {cand.get('artist', '')} ({cand.get('genre', '')})")
        print("\n[2/7] Fetching LRCLIB synced lyrics…")
        lrc_track = fetch_synced_track(cand["title"], cand.get("artist", ""))
        lrc_lines = lrc_track.get("lines", [])
        lrc_dur   = lrc_track.get("duration")
        print(f"      LRC lines: {len(lrc_lines)} | Master dur: {lrc_dur or 'unknown'}s")

        print("\n[3/7] Fetching audio (duration-matched)…")
        try:
            audio_path = download_song(
                cand["yt_query"],
                output_dir=DOWNLOAD_DIR,
                target_duration=lrc_dur,
                song_title=cand["title"],
                artist=cand.get("artist", ""),
            )
            song = cand
            break
        except Exception as err:
            print(f"[3/7] ⚠ Audio failed for '{cand['title']}': {err}")

    if not song or not audio_path:
        raise RuntimeError("Could not download audio after 3 song attempts.")

    # ── 4. Gemini Smart Art Direction ─────────────────────────────────────────
    print("\n[4/7] Gemini Smart Art Direction…")
    art        = analyze_song_aesthetic(song["title"], song.get("artist", ""), song.get("genre", ""))
    mood       = art.get("mood", "romantic")
    start_rgb  = art.get("start_rgb",  [22, 32, 95])
    end_rgb    = art.get("end_rgb",    [155, 28, 68])
    ai_query   = art.get("bg_search_query", "")
    ai_queries = art.get("bg_search_queries", [])
    pov_hook   = art.get("pov_hook", "")
    caption    = art.get("caption", f"🎵 {song['title']} — {song.get('artist', '')}")

    # ── 5. Fetch unused mood-matched BG video ─────────────────────────────────
    print("\n[5/7] Fetching unused mood-matched BG video…")
    bg_path = fetch_dynamic_bg_clip(
        song_title = song["title"],
        mood       = mood,
        ai_query   = ai_query,
        ai_queries = ai_queries,
    )
    if not bg_path:
        print("[5/7] ❌ No BG video available. Aborting.")
        return

    # ── 6. Fast chorus hook locator + audio envelopes ─────────────────────────
    print("\n[6/7] Locating iconic 28s chorus & audio envelopes…")
    sync         = extract_vocal_word_timings(
        audio_path  = audio_path,
        song_title  = song["title"],
        artist      = song.get("artist", ""),
        lrc_track   = lrc_track,
        window_sec  = REEL_DURATION,
        align_words = False,
    )
    chorus_start = sync["chorus_start"]
    timed_words  = sync["words"]
    print(f"      ✓ Chorus window @ {chorus_start}s")

    # ── 7. Render studio reel to temp file, upload & delete ───────────────────
    print("\n[7/7] Compositing studio reel…")
    safe = "".join(c if c.isalnum() else "_" for c in song["title"])[:30]
    out  = os.path.join(tempfile.gettempdir(), f"lyric_{safe}_{int(time.time())}.mp4")
    try:
        compose_studio_reel(
            bg_video_path = bg_path,
            audio_path    = audio_path,
            timed_words   = timed_words,
            start_sec     = chorus_start,
            total_sec     = REEL_DURATION,
            start_rgb     = start_rgb,
            end_rgb       = end_rgb,
            output_path   = out,
            beat_env      = sync.get("beat_env"),
            vocal_env     = sync.get("vocal_env"),
            song_title    = song["title"],
            artist        = song.get("artist", ""),
            pov_hook      = pov_hook,
        )

        if not os.path.exists(out):
            print("[Render] ❌ Output video not found. Aborting.")
            return

        size_mb = os.path.getsize(out) / (1024 * 1024)
        print(f"[Render] ✓ {os.path.basename(out)}  ({size_mb:.1f} MB)")

        # ── Upload + Post ─────────────────────────────────────────────────────
        public_url = upload_to_catbox(out)
        post_to_instagram(public_url, caption)
        save_last_used_song(song["title"])
    finally:
        if os.path.exists(out):
            try:
                os.remove(out)
                print("[Cleanup] ✓ Removed temporary MP4 (not saved to output_reels).")
            except OSError:
                pass

    print("\n" + "=" * 65)
    print("  ✅ PIPELINE COMPLETE — 28s Lyric Reel Done!")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    run()
