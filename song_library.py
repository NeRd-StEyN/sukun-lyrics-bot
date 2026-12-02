"""
Song Library - Curated diverse library of Hindi/Urdu/Punjabi songs for lyric reels.
Uses official audio / lyrical queries to avoid movie dialogue intros so audio aligns cleanly
with LRCLIB master timestamps.
"""

import json
import os
import random

SONG_LIBRARY = [
    # ── Sad / Heartbreak / Soulful ────────────────────────────────────────────
    {"title": "Pal Pal",              "artist": "Afusic",                    "yt_query": "Afusic Pal Pal Official Audio",                        "genre": "sad",          "language": "urdu"},
    {"title": "Agar Tum Saath Ho",    "artist": "Arijit Singh",              "yt_query": "Agar Tum Saath Ho Tamasha official audio lyrics",      "genre": "sad",          "language": "hindi"},
    {"title": "Channa Mereya",        "artist": "Arijit Singh",              "yt_query": "Channa Mereya Ae Dil Hai Mushkil official audio lyrics","genre": "sad",          "language": "hindi"},
    {"title": "Khairiyat",            "artist": "Arijit Singh",              "yt_query": "Khairiyat Chhichhore Arijit Singh official audio",     "genre": "sad romantic", "language": "hindi"},
    {"title": "Hamari Adhuri Kahani", "artist": "Arijit Singh",              "yt_query": "Hamari Adhuri Kahani Title Track official audio",      "genre": "sad",          "language": "hindi"},
    {"title": "Shayad",               "artist": "Arijit Singh",              "yt_query": "Shayad Love Aaj Kal Arijit Singh official audio",      "genre": "sad romantic", "language": "hindi"},
    {"title": "Tujhe Bhula Diya",     "artist": "Mohit Chauhan",             "yt_query": "Tujhe Bhula Diya Anjaana Anjaani official audio",      "genre": "sad",          "language": "hindi"},
    {"title": "Humnava Mere",         "artist": "Jubin Nautiyal",            "yt_query": "Humnava Mere Jubin Nautiyal official audio",           "genre": "sad",          "language": "hindi"},

    # ── Romantic / Passionate ─────────────────────────────────────────────────
    {"title": "Sajni",                "artist": "Arijit Singh",              "yt_query": "Sajni Arijit Singh Laapataa Ladies official audio",    "genre": "folk romantic","language": "hindi"},
    {"title": "Tere Bina",            "artist": "Atif Aslam",                "yt_query": "Atif Aslam Tere Bina official audio",                  "genre": "romantic",     "language": "hindi"},
    {"title": "Dil Ko Karaar Aaya",   "artist": "Neha Kakkar",               "yt_query": "Dil Ko Karaar Aaya Yasser Desai official audio",       "genre": "romantic",     "language": "hindi"},
    {"title": "Raataan Lambiyan",     "artist": "Jubin Nautiyal",            "yt_query": "Raataan Lambiyan Shershaah official audio",            "genre": "romantic",     "language": "hindi"},
    {"title": "Heeriye",              "artist": "Jasleen Royal",             "yt_query": "Heeriye Jasleen Royal Arijit Singh official audio",    "genre": "romantic",     "language": "hindi"},
    {"title": "Ve Maahi",             "artist": "Arijit Singh",              "yt_query": "Ve Maahi Kesari Arijit Singh official audio",          "genre": "romantic",     "language": "punjabi hindi"},
    {"title": "Kesariya",             "artist": "Arijit Singh",              "yt_query": "Kesariya Brahmastra Arijit Singh official audio",      "genre": "romantic",     "language": "hindi"},
    {"title": "Pee Loon",             "artist": "Mohit Chauhan",             "yt_query": "Pee Loon Once Upon A Time In Mumbaai official audio",  "genre": "romantic",     "language": "hindi"},
    {"title": "Tu Hi Haqeeqat",       "artist": "Javed Ali",                 "yt_query": "Tu Hi Haqeeqat Tum Mile Javed Ali official audio",     "genre": "romantic",     "language": "hindi"},

    # ── Indie / Nostalgic / Sufi ──────────────────────────────────────────────
    {"title": "Jo Tum Mere Ho",       "artist": "Anuv Jain",                 "yt_query": "Jo Tum Mere Ho Anuv Jain official audio",              "genre": "nostalgic",    "language": "hindi"},
    {"title": "Husn",                 "artist": "Anuv Jain",                 "yt_query": "Husn Anuv Jain official audio",                        "genre": "nostalgic",    "language": "hindi"},
    {"title": "Alag Aasmaan",         "artist": "Anuv Jain",                 "yt_query": "Alag Aasmaan Anuv Jain official audio",                "genre": "nostalgic",    "language": "hindi"},
    {"title": "Tune Jo Na Kaha",      "artist": "Mohit Chauhan",             "yt_query": "Tune Jo Na Kaha New York official audio",              "genre": "nostalgic",    "language": "hindi"},
    {"title": "O Rangrez",            "artist": "Shreya Ghoshal",            "yt_query": "O Rangrez Bhaag Milkha Bhaag official lyrical audio",  "genre": "sufi",         "language": "hindi"},
    {"title": "Kun Faya Kun",         "artist": "A.R. Rahman",               "yt_query": "Kun Faya Kun Rockstar official lyrical audio",         "genre": "sufi",         "language": "urdu hindi"},
    {"title": "Iktara",               "artist": "Kavita Seth",               "yt_query": "Iktara Wake Up Sid official audio",                    "genre": "nostalgic",    "language": "hindi"},

    # ── Energetic / Groove / Punjabi Pop ──────────────────────────────────────
    {"title": "Pasoori",              "artist": "Ali Sethi",                 "yt_query": "Pasoori Ali Sethi Shae Gill Coke Studio official",     "genre": "energetic",    "language": "punjabi urdu"},
    {"title": "Lover",                "artist": "Diljit Dosanjh",            "yt_query": "Lover Diljit Dosanjh official audio",                  "genre": "energetic",    "language": "punjabi"},
    {"title": "Tauba Tauba",          "artist": "Karan Aujla",               "yt_query": "Tauba Tauba Karan Aujla official audio",               "genre": "energetic",    "language": "punjabi hindi"},
    {"title": "Excuses",              "artist": "AP Dhillon",                "yt_query": "Excuses AP Dhillon official audio",                    "genre": "energetic",    "language": "punjabi"},
    {"title": "Bijlee Bijlee",        "artist": "Harrdy Sandhu",             "yt_query": "Bijlee Bijlee Harrdy Sandhu official audio",           "genre": "energetic",    "language": "punjabi"},
    {"title": "Kala Chashma",         "artist": "Badshah",                   "yt_query": "Kala Chashma Baar Baar Dekho official audio",          "genre": "energetic",    "language": "punjabi hindi"},
]

BASE_DIR     = os.path.dirname(__file__)
HISTORY_FILE = os.path.join(BASE_DIR, "song_history.json")


def _load_history() -> list:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def _save_history(history: list):
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history[-25:], f, indent=2)
    except Exception:
        pass


def get_last_used_song(state_file="last_song.txt"):
    """Read the title of the most recently used song."""
    history = _load_history()
    if history:
        return history[-1]
    path = os.path.join(BASE_DIR, state_file)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    return None


def save_last_used_song(title, state_file="last_song.txt"):
    """Record played song in both last_song.txt and song_history.json."""
    path = os.path.join(BASE_DIR, state_file)
    with open(path, "w", encoding="utf-8") as f:
        f.write(title)
    history = _load_history()
    if not history or history[-1] != title:
        history.append(title)
    _save_history(history)


def pick_random_song(exclude_title=None):
    """Returns a fresh song avoiding recently played titles and varying genre/mood."""
    history = _load_history()
    recent = set(history[-20:])
    if exclude_title:
        recent.add(exclude_title)

    pool = [s for s in SONG_LIBRARY if s["title"] not in recent]

    if not pool:
        very_recent = set(history[-5:])
        if exclude_title:
            very_recent.add(exclude_title)
        pool = [s for s in SONG_LIBRARY if s["title"] not in very_recent] or SONG_LIBRARY

    last_title = exclude_title or (history[-1] if history else None)
    last_genre = next((s["genre"] for s in SONG_LIBRARY if s["title"] == last_title), None)
    if last_genre:
        diff_genre_pool = [s for s in pool if s["genre"] != last_genre]
        if diff_genre_pool:
            pool = diff_genre_pool

    return random.choice(pool)
