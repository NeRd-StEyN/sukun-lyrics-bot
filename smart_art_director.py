"""
Smart AI Art Director (Powered by Gemini)
=========================================
Analyzes song title, artist, and genre to generate:
- Emotion / Mood detection
- Distinct visual world & YouTube stock search queries (avoids repetitive silhouettes/bokeh)
- Distinct mood-specific Duotone color palettes (start_rgb -> end_rgb)
- Viral Hinglish Instagram caption & hashtags
"""

import json
import os
import random
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(__file__)
ART_HISTORY_FILE = os.path.join(BASE_DIR, "downloads", "art_history.json")

# Diverse visual worlds so consecutive reels never repeat the same backdrop aesthetic
VISUAL_ARCHETYPES = [
    "ocean waves crashing twilight coastline cinematic aerial",
    "misty mountain pine forest morning fog drone footage",
    "neon wet city street night reflections aesthetic footage",
    "train window scenic landscape passing forest golden hour",
    "empty desert highway sunset clouds cinematic slow motion",
    "autumn orange leaves falling forest sunbeams slow motion",
    "starry night sky milky way mountain lake reflection timelapse",
    "rooftop city skyline clouds sunset timelapse cinematic",
    "campfire glowing sparks dark woods night slow motion",
    "cherry blossom petals blowing wind spring slow motion",
    "snowfall streetlights quiet winter night aesthetic footage",
    "dramatic ocean storm waves lighthouse clouds moody 4k",
]

PALETTE_BY_MOOD = {
    "romantic": [
        {"start_rgb": [22, 32, 95],  "end_rgb": [155, 28, 68]},    # Deep Royal -> Crimson Rose
        {"start_rgb": [55, 18, 75],  "end_rgb": [210, 105, 95]},   # Plum Violet -> Warm Sunset Coral
        {"start_rgb": [15, 52, 72],  "end_rgb": [195, 125, 65]},   # Deep Teal -> Golden Amber
    ],
    "sad": [
        {"start_rgb": [14, 24, 48],  "end_rgb": [95, 14, 32]},     # Midnight Slate -> Blood Wine
        {"start_rgb": [20, 28, 36],  "end_rgb": [85, 115, 145]},   # Cold Steel -> Ice Storm Blue
        {"start_rgb": [32, 16, 42],  "end_rgb": [145, 22, 40]},    # Dark Obsidian -> Deep Crimson
    ],
    "energetic": [
        {"start_rgb": [35, 10, 95],  "end_rgb": [0, 185, 210]},    # Electric Violet -> Neon Cyan
        {"start_rgb": [85, 12, 65],  "end_rgb": [235, 115, 25]},   # Magenta -> Vivid Tangerine
        {"start_rgb": [10, 45, 85],  "end_rgb": [215, 35, 130]},   # Cyber Blue -> Hot Pink
    ],
    "nostalgic": [
        {"start_rgb": [48, 26, 14],  "end_rgb": [215, 150, 58]},   # Vintage Espresso -> Film Amber
        {"start_rgb": [22, 52, 42],  "end_rgb": [165, 145, 95]},   # Forest Moss -> Sepia Gold
        {"start_rgb": [42, 22, 62],  "end_rgb": [205, 125, 115]},  # Dusk Lavender -> Peach Mist
    ],
}


def _load_recent_themes() -> list:
    if os.path.exists(ART_HISTORY_FILE):
        try:
            with open(ART_HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def _save_theme(theme: str):
    try:
        os.makedirs(os.path.dirname(ART_HISTORY_FILE), exist_ok=True)
        recent = _load_recent_themes()
        recent.append(theme)
        with open(ART_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(recent[-12:], f, indent=2)
    except Exception:
        pass


def analyze_song_aesthetic(song_title: str, artist: str = "", genre: str = "") -> dict:
    """
    Calls Gemini API to generate a fresh, song-matched visual world,
    diverse YouTube search queries, duotone palette, and Instagram caption.
    """
    recent_themes = _load_recent_themes()
    candidate_worlds = [w for w in VISUAL_ARCHETYPES if w not in recent_themes] or VISUAL_ARCHETYPES
    suggested_world = random.choice(candidate_worlds)

    default_mood = "energetic" if "energetic" in genre.lower() else (
        "sad" if "sad" in genre.lower() else (
            "nostalgic" if ("nostalgic" in genre.lower() or "sufi" in genre.lower()) else "romantic"
        )
    )
    fallback_palette = random.choice(PALETTE_BY_MOOD.get(default_mood, PALETTE_BY_MOOD["romantic"]))
    fallback_hooks = [
        "some melodies carry memories words never could.",
        "2:14 am and this part still hits different.",
        "for the late night drives with nowhere to go.",
        "when a 28 second song feels like an entire chapter.",
        "silent rooms, loud feelings, and this track.",
    ]
    fallback = {
        "mood": default_mood,
        "visual_theme": suggested_world,
        "pov_hook": random.choice(fallback_hooks),
        "bg_search_query": f"{suggested_world} no copyright b roll",
        "bg_search_queries": [
            f"{suggested_world} no copyright footage",
            f"{random.choice(candidate_worlds)} aesthetic vertical video",
        ],
        "start_rgb": fallback_palette["start_rgb"],
        "end_rgb":   fallback_palette["end_rgb"],
        "caption": (
            f"Har alfaaz dil ko chhoo jaata hai... 🤍✨\n\n"
            f"Save & share with someone special 🎧💫\n\n"
            f"🎵 {song_title} — {artist}\n\n"
            f"#sukunlyrics #hindilyrics #aestheticreels #lyricedit #bollywoodlyrics #2amthoughts #reelsindia"
        ),
    }

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        _save_theme(suggested_world)
        return fallback

    avoid_str = ", ".join(recent_themes[-5:]) if recent_themes else "couple silhouette, rainy window bokeh"
    prompt = (
        f"Song: {song_title} by {artist} (Genre: {genre or 'Bollywood/Indie'})\n"
        "Act as a creative director for a cinematic 9:16 lyric reel.\n"
        f"IMPORTANT: Do NOT use repetitive themes like 'couple silhouette', 'rainy window', 'bokeh', or any recently used themes: [{avoid_str}].\n"
        f"Consider fresh visual environments (for example: '{suggested_world}', coastal cliff dusk, train window passing mist, neon rain puddle reflections, desert highway sunset, misty pine valley, campfire sparks, rooftop clouds timelapse, vintage streetlights snow).\n"
        "Also vary the duotone RGB colors boldly for the song's energy (not dark-blue/wine every time; ensure at least one RGB channel in end_rgb is bright >= 130 so inverted text pops clearly).\n"
        "Output ONLY a valid JSON object:\n"
        "{\n"
        '  "mood": "sad" | "romantic" | "energetic" | "nostalgic",\n'
        '  "visual_theme": "3-5 word scene name",\n'
        '  "pov_hook": "7-11 word delicate lowercase English/Hinglish relatable POV line (no emojis, ASCII only, e.g. \'2:14 am and this part still hits different.\')",\n'
        '  "bg_search_query": "6-8 word YouTube search for clean aesthetic stock/b-roll footage WITHOUT lyrics or text overlays",\n'
        '  "bg_search_queries": ["query 1", "query 2", "query 3 (distinct natural/urban scene)"],\n'
        '  "start_rgb": [r, g, b],\n'
        '  "end_rgb": [r, g, b],\n'
        '  "caption": "Multi-line Instagram Reels caption formatted with:\\n1) Emotional 1-line Hinglish lyric/feeling hook + emoji\\n2) Blank line + Save/Share CTA (e.g. Save & share with someone special)\\n3) Song credit line: 🎵 Song — Artist\\n4) 8-12 targeted hashtags including #sukunlyrics #hindilyrics #aestheticreels #reelsindia and song/artist tags"\n'
        "}"
    )

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key.strip())
        data = None
        for model_name in ("gemini-2.5-flash", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-flash-latest"):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.95,
                    ),
                )
                data = json.loads(resp.text.strip())
                break
            except Exception:
                continue
        if not data:
            raise RuntimeError("All Gemini models unavailable")
        # Enforce vivid non-grey contrast on duotone palettes so inverted text always pops
        for key in ("start_rgb", "end_rgb"):
            c = data.get(key)
            if not isinstance(c, list) or len(c) != 3 or (max(c) - min(c) < 42):
                data[key] = fallback[key]
        if max(data["end_rgb"]) < 120:
            data["end_rgb"] = fallback["end_rgb"]

        if not data.get("pov_hook"):
            data["pov_hook"] = fallback["pov_hook"]
        else:
            clean_pov = "".join(c for c in str(data["pov_hook"]).lower() if 32 <= ord(c) < 127).strip()
            data["pov_hook"] = clean_pov[:72] or fallback["pov_hook"]

        queries = data.get("bg_search_queries") or []
        primary = data.get("bg_search_query", "")
        if primary and primary not in queries:
            queries.insert(0, primary)
        if not queries:
            queries = fallback["bg_search_queries"]
        data["bg_search_queries"] = queries
        data["bg_search_query"]   = queries[0]

        theme = data.get("visual_theme") or queries[0]
        _save_theme(theme)

        print(f"[Smart Director] ✓ '{song_title}': Mood={data.get('mood')}, Scene='{theme}', Query='{data['bg_search_query']}'")
        return data
    except Exception as e:
        print(f"[Smart Director] Warning calling Gemini: {e}")
        _save_theme(suggested_world)
        return fallback
