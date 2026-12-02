"""
Font Manager: Downloads and caches Poppins ExtraBold from Google Fonts (100% Free / OFL)
"""

import os
import urllib.request
from PIL import ImageFont

FONT_DIR = os.path.join(os.path.dirname(__file__), "assets", "fonts")
POPPINS_PATH = os.path.join(FONT_DIR, "Poppins-ExtraBold.ttf")

def ensure_studio_font():
    """Downloads Poppins-ExtraBold if not already cached locally."""
    if os.path.exists(POPPINS_PATH):
        return POPPINS_PATH
        
    os.makedirs(FONT_DIR, exist_ok=True)
    # Raw Google Fonts repo CDN link for Poppins-ExtraBold
    url = "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-ExtraBold.ttf"
    try:
        urllib.request.urlretrieve(url, POPPINS_PATH)
        if os.path.exists(POPPINS_PATH) and os.path.getsize(POPPINS_PATH) > 10000:
            return POPPINS_PATH
    except Exception:
        pass
        
    # Windows system fallback
    for p in ["C:/Windows/Fonts/seguibl.ttf", "C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/arialbd.ttf"]:
        if os.path.exists(p):
            return p
    return None

def get_poppins_font(size: int):
    font_path = ensure_studio_font()
    if font_path:
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            pass
    return ImageFont.load_default()
