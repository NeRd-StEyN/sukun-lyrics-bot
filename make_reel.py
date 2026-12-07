"""
make_reel.py — 28s Main Hook + Real Hinglish Subtitle Pipeline
===============================================================
Generates a fresh, unique reel locally every run (NO Make.com upload):
  1. Rotates across 30+ songs (never repeats recent 20 songs or same genre twice)
  2. Fetches LRCLIB synced lyrics + master track duration FIRST
  3. Downloads duration-matched audio via yt-dlp (matches LRCLIB master length)
  4. Gemini Smart Art Director -> unique visual scene + bold mood-matched duotone palette
  5. Downloads an unused background clip (YouTube ID deduplicated)
  6. LRCLIB + Gemini chorus selection + vocal-energy word alignment -> real Hinglish subtitles
  7. Fast piped Studio Compositor (spring physics, difference invert, cinema grain)
  8. Opens video preview locally

Run:  python make_reel.py
"""

import os
import sys
import time
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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

DOWNLOAD_DIR  = os.path.join(os.path.dirname(__file__), "downloads")
OUTPUT_DIR    = os.path.join(os.path.dirname(__file__), "output_reels")
REEL_DURATION = 28.0

os.makedirs(DOWNLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR,   exist_ok=True)

print("\n" + "=" * 65)
print("  🚀 FULL STUDIO REEL PIPELINE — 28s Main Hook + Real Hinglish")
print("=" * 65 + "\n")

# ── 1. Pick fresh song ────────────────────────────────────────────────────────
last = get_last_used_song()
song = pick_random_song(exclude_title=last)
print(f"[1/7] 🎵  Song  : {song['title']} — {song['artist']} ({song.get('genre', '')})")
if last:
    print(f"          Prev  : {last} (excluded)")

# ── 2. Fetch LRCLIB synced lyrics + master duration ───────────────────────────
print("\n[2/7] 📝  Fetching LRCLIB synced lyrics…")
lrc_track = fetch_synced_track(song["title"], song.get("artist", ""))
lrc_lines = lrc_track.get("lines", [])
lrc_dur   = lrc_track.get("duration")
print(f"          LRC lines : {len(lrc_lines)}")
print(f"          Master dur: {lrc_dur or 'unknown'}s")
if lrc_lines:
    print(f"          Sample    : [{lrc_lines[0]['start']:.1f}s] {lrc_lines[0]['text'][:50]}")

# ── 3. Download / load cached audio (duration-matched) ────────────────────────
print("\n[3/7] 📥  Fetching audio (duration-matched to LRCLIB master)…")
audio_path = download_song(
    song["yt_query"],
    output_dir=DOWNLOAD_DIR,
    target_duration=lrc_dur,
    song_title=song["title"],
    artist=song.get("artist", ""),
)

# ── 4. Gemini Smart Art Direction ─────────────────────────────────────────────
print("\n[4/7] 🎨  Smart Art Direction (Gemini)…")
art        = analyze_song_aesthetic(song["title"], song.get("artist", ""), song.get("genre", ""))
mood       = art.get("mood", "romantic")
start_rgb  = art.get("start_rgb",  [22, 32, 95])
end_rgb    = art.get("end_rgb",    [155, 28, 68])
ai_query   = art.get("bg_search_query", "")
ai_queries = art.get("bg_search_queries", [])
pov_hook   = art.get("pov_hook", "")
caption    = art.get("caption", f"🎵 {song['title']} — {song.get('artist', '')}")
print(f"          Scene   : {art.get('visual_theme', ai_query)}")
print(f"          Mood    : {mood}")
print(f"          POV     : {pov_hook}")
print(f"          Duotone : {start_rgb} -> {end_rgb}")

# ── 5. Fetch unused mood-matched BG video ─────────────────────────────────────
print("\n[5/7] 🎬  Fetching unused background video…")
bg_path = fetch_dynamic_bg_clip(
    song_title = song["title"],
    mood       = mood,
    ai_query   = ai_query,
    ai_queries = ai_queries,
)
if not bg_path:
    print("      ⚠  No BG video found — aborting!")
    sys.exit(1)

# ── 6. LRCLIB + Gemini chorus locator + audio visualizer envelopes ────────────
print("\n[6/7] 🎙️  Locating iconic 28s chorus & audio envelopes…")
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
print(f"      ✓  Chorus window @ {chorus_start}s")

# ── 7. Render studio reel ─────────────────────────────────────────────────────
print("\n[7/7] 🖥️   Compositing studio reel…")
t0          = time.time()
safe_title  = "".join(c if c.isalnum() else "_" for c in song["title"])[:30]
output_path = os.path.join(OUTPUT_DIR, f"reel_{safe_title}_{int(time.time())}.mp4")

compose_studio_reel(
    bg_video_path = bg_path,
    audio_path    = audio_path,
    timed_words   = timed_words,
    start_sec     = chorus_start,
    total_sec     = REEL_DURATION,
    start_rgb     = start_rgb,
    end_rgb       = end_rgb,
    output_path   = output_path,
    beat_env      = sync.get("beat_env"),
    vocal_env     = sync.get("vocal_env"),
    song_title    = song["title"],
    artist        = song.get("artist", ""),
    pov_hook      = pov_hook,
)

elapsed = time.time() - t0
size_mb = os.path.getsize(output_path) / (1024 * 1024) if os.path.exists(output_path) else 0
print("\n" + "=" * 65)
print(f"  ✅  REEL READY → {os.path.basename(output_path)}  ({size_mb:.1f} MB in {elapsed:.0f}s)")
print(f"  📝  Caption: {caption[:80]}")
print("=" * 65)

save_last_used_song(song["title"])

subprocess.Popen(["start", "", output_path], shell=True)
print("Opening video preview…")
