"""
Song Library — Unlimited Dynamic Hindi/Urdu/Punjabi Discovery + Curated Fallback
=================================================================================
Dynamically discovers fresh aesthetic tracks every run across 3 live sources:
  1. Gemini Aesthetic Curator (deep cuts + viral gems across eras, excluding played history)
  2. JioSaavn Live Trending (Hindi & Punjabi official studio charts)
  3. Apple Music India Top 100 RSS (global CDN backup, zero geo-blocks)
Falls back to the 30-song curated classic library only if all live sources are offline.
Remembers up to 250 played tracks in song_history.json so songs do not repeat for months.
"""

import html
import json
import os
import random
import re
import urllib.parse
import requests
from dotenv import load_dotenv

load_dotenv()

SONG_LIBRARY = [
    # ── Sad / Heartbreak / Soulful (offline backup pool) ──────────────────────
    {"title": "Pal Pal",              "artist": "Afusic",                    "yt_query": "Afusic Pal Pal Official Audio",                        "genre": "sad",          "language": "urdu"},
    {"title": "Agar Tum Saath Ho",    "artist": "Arijit Singh",              "yt_query": "Agar Tum Saath Ho Tamasha official audio lyrics",      "genre": "sad",          "language": "hindi"},
    {"title": "Channa Mereya",        "artist": "Arijit Singh",              "yt_query": "Channa Mereya Ae Dil Hai Mushkil official audio lyrics","genre": "sad",          "language": "hindi"},
    {"title": "Khairiyat",            "artist": "Arijit Singh",              "yt_query": "Khairiyat Chhichhore Arijit Singh official audio",     "genre": "sad romantic", "language": "hindi"},
    {"title": "Hamari Adhuri Kahani", "artist": "Arijit Singh",              "yt_query": "Hamari Adhuri Kahani Title Track official audio",      "genre": "sad",          "language": "hindi"},
    {"title": "Shayad",               "artist": "Arijit Singh",              "yt_query": "Shayad Love Aaj Kal Arijit Singh official audio",      "genre": "sad romantic", "language": "hindi"},
    {"title": "Tujhe Bhula Diya",     "artist": "Mohit Chauhan",             "yt_query": "Tujhe Bhula Diya Anjaana Anjaani official audio",      "genre": "sad",          "language": "hindi"},
    {"title": "Humnava Mere",         "artist": "Jubin Nautiyal",            "yt_query": "Humnava Mere Jubin Nautiyal official audio",           "genre": "sad",          "language": "hindi"},
    {"title": "Sajni",                "artist": "Arijit Singh",              "yt_query": "Sajni Arijit Singh Laapataa Ladies official audio",    "genre": "folk romantic","language": "hindi"},
    {"title": "Tere Bina",            "artist": "Atif Aslam",                "yt_query": "Atif Aslam Tere Bina official audio",                  "genre": "romantic",     "language": "hindi"},
    {"title": "Dil Ko Karaar Aaya",   "artist": "Neha Kakkar",               "yt_query": "Dil Ko Karaar Aaya Yasser Desai official audio",       "genre": "romantic",     "language": "hindi"},
    {"title": "Raataan Lambiyan",     "artist": "Jubin Nautiyal",            "yt_query": "Raataan Lambiyan Shershaah official audio",            "genre": "romantic",     "language": "hindi"},
    {"title": "Heeriye",              "artist": "Jasleen Royal",             "yt_query": "Heeriye Jasleen Royal Arijit Singh official audio",    "genre": "romantic",     "language": "hindi"},
    {"title": "Ve Maahi",             "artist": "Arijit Singh",              "yt_query": "Ve Maahi Kesari Arijit Singh official audio",          "genre": "romantic",     "language": "punjabi hindi"},
    {"title": "Kesariya",             "artist": "Arijit Singh",              "yt_query": "Kesariya Brahmastra Arijit Singh official audio",      "genre": "romantic",     "language": "hindi"},
    {"title": "Pee Loon",             "artist": "Mohit Chauhan",             "yt_query": "Pee Loon Once Upon A Time In Mumbaai official audio",  "genre": "romantic",     "language": "hindi"},
    {"title": "Tu Hi Haqeeqat",       "artist": "Javed Ali",                 "yt_query": "Tu Hi Haqeeqat Tum Mile Javed Ali official audio",     "genre": "romantic",     "language": "hindi"},
    {"title": "Jo Tum Mere Ho",       "artist": "Anuv Jain",                 "yt_query": "Jo Tum Mere Ho Anuv Jain official audio",              "genre": "nostalgic",    "language": "hindi"},
    {"title": "Husn",                 "artist": "Anuv Jain",                 "yt_query": "Husn Anuv Jain official audio",                        "genre": "nostalgic",    "language": "hindi"},
    {"title": "Alag Aasmaan",         "artist": "Anuv Jain",                 "yt_query": "Alag Aasmaan Anuv Jain official audio",                "genre": "nostalgic",    "language": "hindi"},
    {"title": "Tune Jo Na Kaha",      "artist": "Mohit Chauhan",             "yt_query": "Tune Jo Na Kaha New York official audio",              "genre": "nostalgic",    "language": "hindi"},
    {"title": "O Rangrez",            "artist": "Shreya Ghoshal",            "yt_query": "O Rangrez Bhaag Milkha Bhaag official lyrical audio",  "genre": "sufi",         "language": "hindi"},
    {"title": "Kun Faya Kun",         "artist": "A.R. Rahman",               "yt_query": "Kun Faya Kun Rockstar official lyrical audio",         "genre": "sufi",         "language": "urdu hindi"},
    {"title": "Iktara",               "artist": "Kavita Seth",               "yt_query": "Iktara Wake Up Sid official audio",                    "genre": "nostalgic",    "language": "hindi"},
    {"title": "Pasoori",              "artist": "Ali Sethi",                 "yt_query": "Pasoori Ali Sethi Shae Gill Coke Studio official",     "genre": "energetic",    "language": "punjabi urdu"},
    {"title": "Lover",                "artist": "Diljit Dosanjh",            "yt_query": "Lover Diljit Dosanjh official audio",                  "genre": "energetic",    "language": "punjabi"},
    {"title": "Tauba Tauba",          "artist": "Karan Aujla",               "yt_query": "Tauba Tauba Karan Aujla official audio",               "genre": "energetic",    "language": "punjabi hindi"},
    {"title": "Excuses",              "artist": "AP Dhillon",                "yt_query": "Excuses AP Dhillon official audio",                    "genre": "energetic",    "language": "punjabi"},
    {"title": "Bijlee Bijlee",        "artist": "Harrdy Sandhu",             "yt_query": "Bijlee Bijlee Harrdy Sandhu official audio",           "genre": "energetic",    "language": "punjabi"},
    {"title": "Kala Chashma",         "artist": "Badshah",                   "yt_query": "Kala Chashma Baar Baar Dekho official audio",          "genre": "energetic",    "language": "punjabi hindi"},
]

BASE_DIR     = os.path.dirname(__file__)
HISTORY_FILE = os.path.join(BASE_DIR, "song_history.json")
_HEADERS     = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

_SKIP_CHART_WORDS = (
    "instrumental", "lofi", "lo-fi", "slowed", "reverb", "remix", "mashup",
    "bhajan", "aarti", "chalisa", "mantra", "kirtan", "stotra", "meditation",
    "ramayana", "mahabharat", "panchayat", "bgm", "theme", "ringtone", "karaoke",
    "sitaram", "hanuman", "shiva", "krishna", "ganesh",
)

_CURATION_BUCKETS = [
    ("2000s nostalgic Bollywood romantic & heartbreak classics (KK, Mohit Chauhan, Atif Aslam, Pritam, Emraan Hashmi era)", "nostalgic"),
    ("modern Indian indie acoustic & soulful hits (Anuv Jain, Prateek Kuhad, Mitraz, Osho Jain, Bayaan, Hasan Raheem, Aditya Rikhari)", "nostalgic"),
    ("deep soulful Bollywood sad & yearning tracks (Arijit Singh, Vishal Mishra, Sachet-Parampara, Mithoon, Javed Ali, Jubin Nautiyal)", "sad"),
    ("Coke Studio Pakistan & Indian Sufi / qawwali fusion gems (Ali Sethi, Abida Parveen, Rahat Fateh Ali Khan, A.R. Rahman, Kailash Kher)", "sufi"),
    ("fresh viral Hindi & Punjabi romantic/late-night drive tracks from 2022-2026 (Diljit Dosanjh, AP Dhillon, Talwiinder, Darshan Raval, King, Shreya Ghoshal)", "romantic"),
    ("high-vibe Punjabi pop, groovy Bollywood & feel-good anthem hits (Badshah, Karan Aujla, Harrdy Sandhu, Vishal-Shekhar, Amit Trivedi)", "energetic"),
]

_CACHE: dict[str, list[dict]] = {}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", html.unescape(text or "").lower()).strip()


def _clean_song_title(raw: str) -> str:
    t = html.unescape(raw or "")
    t = re.sub(r"\s*[\(\[]\s*(?:From|Feat\.?|Ft\.?|Original|From\s+\").*?[\)\]]", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*-\s*(?:Hindi|Punjabi|Single|Film Version)\s*$", "", t, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", t).strip()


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
            json.dump(history[-250:], f, indent=2)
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
    if not history or _norm(history[-1]) != _norm(title):
        history.append(title)
    _save_history(history)


def _is_clean_candidate(title: str, artist: str, exclude_norm: set[str]) -> bool:
    if not title or len(title) < 2 or not artist:
        return False
    nt = _norm(title)
    if not nt or nt in exclude_norm:
        return False
    low = title.lower()
    if any(w in low for w in _SKIP_CHART_WORDS):
        return False
    return True


def _discover_gemini_tracks(exclude_norm: set[str], avoid_list: list[str], preferred_genre: str = "") -> list[dict]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return []
    bucket_pool = [b for b in _CURATION_BUCKETS if not preferred_genre or b[1] != preferred_genre] or _CURATION_BUCKETS
    bucket_desc, bucket_genre = random.choice(bucket_pool)
    avoid_sample = ", ".join(avoid_list[-120:]) if avoid_list else "none"

    prompt = (
        f"Curate 8 real, widely loved songs for an aesthetic late-night Instagram lyric reels page (@sukun.lyrics).\n"
        f"Theme for today: {bucket_desc}.\n"
        f"STRICT EXCLUSION — do NOT suggest ANY of these already-posted titles: [{avoid_sample}].\n"
        "Pick clean studio original tracks with poetic/relatable Hindi, Urdu, or Punjabi lyrics (NO remixes, NO lofi covers, NO instrumentals, NO devotional bhajans).\n"
        'Return ONLY a JSON array of objects: [{"title": "Clean Song Title", "artist": "Primary Singer", "genre": "sad|romantic|nostalgic|sufi|energetic", "language": "hindi|punjabi|urdu"}]'
    )
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        for model_name in ("gemini-2.5-flash", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-flash-latest"):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=1.0,
                    ),
                )
                items = json.loads(resp.text.strip())
                if not isinstance(items, list):
                    continue
                out = []
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    title = _clean_song_title(it.get("title", ""))
                    artist = html.unescape(str(it.get("artist", "")).strip())
                    if _is_clean_candidate(title, artist, exclude_norm):
                        out.append({
                            "title": title,
                            "artist": artist,
                            "yt_query": f"{title} {artist} official audio",
                            "genre": str(it.get("genre") or bucket_genre).lower(),
                            "language": str(it.get("language") or "hindi").lower(),
                            "source": "gemini",
                        })
                if out:
                    return out
            except Exception:
                continue
    except Exception:
        pass
    return []


def _discover_jiosaavn_trending(exclude_norm: set[str]) -> list[dict]:
    if "jiosaavn" not in _CACHE:
        items = []
        for lang in ("hindi", "punjabi"):
            url = (
                "https://www.jiosaavn.com/api.php?__call=content.getTrending"
                f"&entity_type=song&entity_language={lang}&_format=json&_marker=0&cc=in&api_version=4&ctx=web6dot0"
            )
            try:
                r = requests.get(url, headers=_HEADERS, timeout=10)
                if r.status_code != 200:
                    continue
                data = r.json()
                if isinstance(data, list):
                    for row in data:
                        title = _clean_song_title(row.get("title", ""))
                        sub = html.unescape(row.get("subtitle", ""))
                        artist = sub.split(" - ")[0].split(",")[0].strip() if sub else ""
                        if not artist:
                            amap = (row.get("more_info") or {}).get("artistMap", {}).get("primary_artists") or []
                            artist = amap[0].get("name", "") if amap else ""
                        items.append({
                            "title": title,
                            "artist": artist,
                            "yt_query": f"{title} {artist} official audio",
                            "genre": "romantic" if lang == "hindi" else "energetic",
                            "language": lang,
                            "source": "jiosaavn-trending",
                        })
            except Exception:
                pass
        _CACHE["jiosaavn"] = items

    return [c for c in _CACHE["jiosaavn"] if _is_clean_candidate(c["title"], c["artist"], exclude_norm)]


def _discover_apple_india_charts(exclude_norm: set[str]) -> list[dict]:
    if "apple" not in _CACHE:
        items = []
        allowed_cats = {"bollywood", "indian pop", "punjabi", "hindi", "indian", "desi", "sufi", "ghazal", "worldwide"}
        try:
            r = requests.get("https://itunes.apple.com/in/rss/topsongs/limit=100/json", headers=_HEADERS, timeout=10)
            if r.status_code == 200:
                entries = (r.json().get("feed") or {}).get("entry") or []
                for e in entries:
                    title = _clean_song_title((e.get("im:name") or {}).get("label", ""))
                    artist = html.unescape((e.get("im:artist") or {}).get("label", "")).split("&")[0].split(",")[0].strip()
                    cat = ((e.get("category") or {}).get("attributes") or {}).get("label", "").lower()
                    if cat and not any(k in cat for k in allowed_cats):
                        continue
                    items.append({
                        "title": title,
                        "artist": artist,
                        "yt_query": f"{title} {artist} official audio",
                        "genre": "romantic" if "bollywood" in cat else "nostalgic",
                        "language": "hindi",
                        "source": "apple-in-top100",
                    })
        except Exception:
            pass
        _CACHE["apple"] = items

    return [c for c in _CACHE["apple"] if _is_clean_candidate(c["title"], c["artist"], exclude_norm)]


def pick_random_song(exclude_title=None, exclude_titles=None, dynamic=True):
    """
    Dynamically picks an unplayed song across Gemini curation, JioSaavn Trending,
    and Apple Music India Top 100 — falling back to SONG_LIBRARY only when offline.
    """
    history = _load_history()
    exclude_norm = {_norm(h) for h in history[-220:]}
    if exclude_title:
        exclude_norm.add(_norm(exclude_title))
    if exclude_titles:
        exclude_norm.update(_norm(t) for t in exclude_titles)

    last_title = exclude_title or (history[-1] if history else None)
    last_genre = next((s["genre"] for s in SONG_LIBRARY if _norm(s["title"]) == _norm(last_title or "")), "")

    if dynamic:
        sources = [
            ("gemini", 0.55),
            ("jiosaavn", 0.25),
            ("apple", 0.20),
        ]
        # Weighted shuffle order so every source gets natural rotation across runs
        order = []
        remaining = list(sources)
        while remaining:
            total_w = sum(w for _, w in remaining)
            pick_v = random.uniform(0, total_w)
            acc = 0.0
            for idx, (name, w) in enumerate(remaining):
                acc += w
                if pick_v <= acc:
                    order.append(name)
                    remaining.pop(idx)
                    break

        for src_name in order:
            if src_name == "gemini":
                pool = _discover_gemini_tracks(exclude_norm, history, preferred_genre=last_genre)
            elif src_name == "jiosaavn":
                pool = _discover_jiosaavn_trending(exclude_norm)
            else:
                pool = _discover_apple_india_charts(exclude_norm)

            if pool:
                chosen = random.choice(pool[:6] if src_name != "apple" else pool[:18])
                print(f"[Library] Dynamic discovery [{chosen['source']}]: {chosen['title']} — {chosen['artist']}")
                return chosen

    # Offline / fallback curated pool
    pool = [s for s in SONG_LIBRARY if _norm(s["title"]) not in exclude_norm]
    if not pool:
        very_recent = {_norm(h) for h in history[-5:]}
        if exclude_title:
            very_recent.add(_norm(exclude_title))
        pool = [s for s in SONG_LIBRARY if _norm(s["title"]) not in very_recent] or SONG_LIBRARY

    if last_genre:
        diff_genre_pool = [s for s in pool if s["genre"] != last_genre]
        if diff_genre_pool:
            pool = diff_genre_pool

    chosen = dict(random.choice(pool))
    chosen.setdefault("source", "curated-fallback")
    return chosen
