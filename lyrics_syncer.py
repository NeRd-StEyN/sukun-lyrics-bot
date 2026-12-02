"""
LRCLIB Synchronized Lyrics Client (100% Free, Zero API Keys)
============================================================
Fetches millisecond-precise synced lyrics AND exact master track duration
for Hindi, Urdu & English songs.
"""

import re
import urllib.parse
import requests


def fetch_synced_track(track_name: str, artist_name: str = "") -> dict:
    """
    Queries lrclib.net for the richest synced-lyrics match.
    Returns:
    {
        "duration": float_sec or None,
        "track_name": str,
        "artist_name": str,
        "lines": [{'start': float, 'end': float, 'text': str, 'words': [...]}, ...]
    }
    """
    clean_title  = re.sub(r"\(.*?\)|\[.*?\]", "", track_name).strip()
    clean_artist = re.sub(r"\(.*?\)|\[.*?\]", "", artist_name).strip()
    headers = {"User-Agent": "SukunLyrics-Engine/2.0"}

    candidates = []

    # 1. Exact get lookup
    url = f"https://lrclib.net/api/get?track_name={urllib.parse.quote(clean_title)}"
    if clean_artist:
        url += f"&artist_name={urllib.parse.quote(clean_artist)}"
    try:
        resp = requests.get(url, headers=headers, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("syncedLyrics"):
                candidates.append(data)
    except Exception:
        pass

    # 2. Search lookup (gathers alternate editions/durations so we pick best match)
    for q in [f"{clean_title} {clean_artist}".strip(), clean_title]:
        try:
            search_url = f"https://lrclib.net/api/search?q={urllib.parse.quote(q)}"
            resp = requests.get(search_url, headers=headers, timeout=8)
            if resp.status_code == 200:
                results = resp.json()
                for item in results:
                    if item.get("syncedLyrics"):
                        candidates.append(item)
                if candidates:
                    break
        except Exception:
            pass

    if not candidates:
        return {"duration": None, "track_name": clean_title, "artist_name": clean_artist, "lines": []}

    # Score candidates: prefer rich line count, matching title, and clean version
    best_item = None
    best_score = -1
    for item in candidates:
        parsed = parse_lrc(item["syncedLyrics"])
        if len(parsed) < 5:
            continue
        t_name = (item.get("trackName") or "").lower()
        a_name = (item.get("artistName") or "").lower()
        score  = len(parsed)
        if clean_title.lower() in t_name:
            score += 30
        if clean_artist and clean_artist.lower().split()[0] in a_name:
            score += 20
        if any(bad in t_name for bad in ("lofi", "slowed", "reverb", "remix", "instrumental", "karaoke", "mashup")):
            score -= 60
        if score > best_score:
            best_score = score
            best_item  = (item, parsed)

    if not best_item:
        first = candidates[0]
        return {
            "duration":    first.get("duration"),
            "track_name":  first.get("trackName") or clean_title,
            "artist_name": first.get("artistName") or clean_artist,
            "lines":       parse_lrc(first["syncedLyrics"]),
        }

    item, parsed = best_item
    return {
        "duration":    item.get("duration"),
        "track_name":  item.get("trackName") or clean_title,
        "artist_name": item.get("artistName") or clean_artist,
        "lines":       parsed,
    }


def fetch_synced_lyrics(track_name: str, artist_name: str = "") -> list:
    """Backwards-compatible helper returning only the parsed line list."""
    return fetch_synced_track(track_name, artist_name).get("lines", [])


def parse_lrc(lrc_text: str) -> list:
    """Parses standard LRC format [mm:ss.xx] into structured timed lines."""
    lines   = []
    pattern = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)")

    entries = []
    for raw_line in lrc_text.strip().splitlines():
        m = pattern.match(raw_line.strip())
        if not m:
            continue
        mins = float(m.group(1))
        secs = float(m.group(2))
        timestamp = mins * 60 + secs
        text = m.group(3).strip()
        if (
            text
            and "♪" not in text
            and "♫" not in text
            and not text.startswith(("作词", "作曲", "["))
        ):
            entries.append((timestamp, text))

    for i, (start_t, text) in enumerate(entries):
        end_t = entries[i + 1][0] if i + 1 < len(entries) else start_t + 4.0
        if end_t <= start_t:
            end_t = start_t + 2.5

        words = text.split()
        if not words:
            continue

        word_duration = (end_t - start_t) / len(words)
        timed_words = []
        for w_idx, w in enumerate(words):
            w_start = start_t + (w_idx * word_duration)
            w_end   = w_start + word_duration
            timed_words.append({
                "word":  w,
                "start": round(w_start, 2),
                "end":   round(w_end, 2),
            })

        lines.append({
            "start": round(start_t, 2),
            "end":   round(end_t, 2),
            "text":  text,
            "words": timed_words,
        })

    return lines
