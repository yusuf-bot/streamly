import os
from pathlib import Path

# API Keys
OMDB_API_KEY = "612eb370"

# Tor/Proxy Settings
USE_TOR = True
TOR_PROXY = "socks5://127.0.0.1:9050"

# Directories
BASE_DIR = Path(__file__).parent.parent
DOWNLOADS_DIR = BASE_DIR / "downloads"
DOWNLOADS_DIR.mkdir(exist_ok=True)

# Server Settings
HOST = "0.0.0.0"
PORT = 8081
DEBUG = False

# Video Source
VIDSRC_BASE = "https://vidsrc.io/embed"
VIDSRC_ME_BASE = "https://vidsrcme.ru/embed"

# Colors (for reference)
COLORS = {
    "dark_bg": "#262624",
    "darker_bg": "#2b2b29",
    "accent": "#d97757",
    "accent_dark": "#c6613f",
    "text": "#faf9f5"
}