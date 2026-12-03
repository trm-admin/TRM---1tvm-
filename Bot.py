# -*- coding: utf-8 -*-
"""
TRM_BOTS - Unified Master Bot (Step 1: Bot DM + 1TamilMV + Fast Auto-Bypass + Auto-Rename Worker Links + Player Server)
Single File | Python 3.12 Safe | Zero-Database 24h Auto-Expire | Render Friendly

ENV VARIABLES (Render -> Environment):
    API_ID               (required)
    API_HASH             (required)
    BOT_TOKEN            (required - use a fresh bot token)
    WORKER_BASE_URL      (required - e.g. https://your-new-worker.workers.dev)
    API_SECRET           (required - must match Worker's API_SECRET)
    RENDER_APP_BASE_URL  (recommended - e.g. https://your-new-app.onrender.com for keepalive)
    TMV_URL              (optional - default https://www.1tamilmv.style/)
    ADMIN_ID             (optional - only this user can use /seturl)
    PORT                 (Render sets this automatically)
"""
import asyncio

# Python 3.12: Create event loop before importing pyrogram
LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(LOOP)

import os
import re
import json
import html
import time
import hmac
import base64
import struct
import hashlib
import secrets
import logging
import threading
from collections import OrderedDict
from urllib.parse import urljoin, urlparse, unquote, quote

import aiohttp
from aiohttp import web
import cloudscraper
from bs4 import BeautifulSoup, NavigableString, Tag, Comment
from pyrogram import Client, filters, idle
from pyrogram.enums import ParseMode
from pyrogram.errors import MessageNotModified, FloodWait
from pyrogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger("trm_master_bot")

# ================= CONFIG =================
API_ID = int(os.environ.get("API_ID", "0") or 0)
API_HASH = os.environ.get("API_HASH", "").strip()
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
WORKER_BASE_URL = os.environ.get("WORKER_BASE_URL", "").strip().rstrip("/")
RENDER_APP_BASE_URL = os.environ.get("RENDER_APP_BASE_URL", "").strip().rstrip("/")
API_SECRET = os.environ.get("API_SECRET", "").strip()
PORT = int(os.environ.get("PORT", "8080") or 8080)

try:
    ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or 0)
except ValueError:
    ADMIN_ID = 0

TMV_URL = os.environ.get("TMV_URL", "https://www.1tamilmv.style/").strip()
BOT_TAG = "TRM_BOTS"

LINK_TTL_SECONDS = 24 * 60 * 60  # 24 hours auto-expire

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DL_HTML_PATH = os.path.join(BASE_DIR, "dl.html")
PLAYER_UI_PATH = os.path.join(BASE_DIR, "player-ui.js")
PLAYER_UI_MARKER = "<!--TRM_PLAYER_UI-->"
SETTINGS_PATH = os.environ.get("SETTINGS_PATH", os.path.join(BASE_DIR, "settings.json"))

MAX_ITEMS = 80
POOL_MAX_ITEMS = 400
PAGE_SIZE = 8
CACHE_TTL = 300
MAX_ENTRIES = 15
STORE_MAX = 3000
POST_STORE_MAX = 500
SEARCH_STORE_MAX = 300
DIRECT_TTL = 600
MSG_LIMIT = 3500

MAX_STEPS = 8
MAX_WAIT = 15
BYPASS_CONCURRENCY = 4
ENABLE_PREFETCH = True

# ---- Leech Settings ----
LEECH_CMD = "/l2"
LEECH_NAME_PREFIX = "- "
LEECH_SIZE_LIMIT = 4 * 1024 ** 3  # 4GB

# ---- Cleaner Limits ----
DEFAULT_FALLBACK_FILENAME = "Video.mkv"
MAX_PREFIX_LEN = 100
MAX_BLACKLIST_ENTRIES = 50
MAX_BLACKLIST_ENTRY_LEN = 40
CLEAR_WORDS = {"none", "clear", "off", "remove", "delete", "-"}

# ---- Persistent Bottom Reply Keyboard ----
SEARCH_BTN_TEXT = "Search 🔍"
CHANGE_LANG_BTN_TEXT = "🌐 Change Language"
ALL_MOVIES_BTN_TEXT = "🌐 All Movies"
STATUS_BTN_TEXT = "📊 Status"
SETTINGS_BTN_TEXT = "⚙️ Settings"

MAIN_REPLY_KB = ReplyKeyboardMarkup(
    [
        [KeyboardButton(SEARCH_BTN_TEXT), KeyboardButton(CHANGE_LANG_BTN_TEXT)],
        [KeyboardButton(ALL_MOVIES_BTN_TEXT), KeyboardButton(SETTINGS_BTN_TEXT)],
        [KeyboardButton(STATUS_BTN_TEXT)],
    ],
    resize_keyboard=True,
    is_persistent=True,
)

# ---- Language Filter Definitions ----
LANG_CONFIG = OrderedDict([
    ("tam", ("🇮🇳 Tamil", re.compile(r"\b(tamil|tam|kollywood)\b", re.I))),
    ("tel", ("🇮🇳 Telugu", re.compile(r"\b(telugu|tel|tollywood)\b", re.I))),
    ("mal", ("🇮🇳 Malayalam", re.compile(r"\b(malayalam|mal|mollywood)\b", re.I))),
    ("kan", ("🇮🇳 Kannada", re.compile(r"\b(kannada|kan|sandalwood)\b", re.I))),
    ("hin", ("🇮🇳 Hindi", re.compile(r"\b(hindi|hin|bollywood)\b", re.I))),
    ("eng", ("🇬🇧 English", re.compile(r"\b(english|eng|hollywood)\b", re.I))),
    ("all", ("🌐 All Movies", None)),
])

SHORTENER_HOSTS = ("cyberloom", "inkvoyage", "stackmint", "messycloud")

DIRECT_HOSTS = [
    "messycloud", "inkvoyage", "cyberloom", "stackmint", "tmvin", "shrink", "gofile",
    "pixeldrain", "mega.nz", "drive.google", "streamtape", "send.cm",
]

if not (API_ID and API_HASH and BOT_TOKEN):
    raise SystemExit("Please set API_ID, API_HASH, and BOT_TOKEN environment variables!")
if not WORKER_BASE_URL:
    raise SystemExit("Please set WORKER_BASE_URL environment variable (e.g. https://your-worker.workers.dev)!")
if not API_SECRET:
    raise SystemExit("Please set API_SECRET environment variable (must match Cloudflare Worker API_SECRET)!")

app = Client(
    "trm_master_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    in_memory=True,
)

# ================= STATE =================
MENU = {"time": 0.0, "items": [], "lang_cache": {}}
TOPIC_MAP = {}
FORUM_URLS = []
SCRAPE_SEM = None
BYPASS_SEM = None

ENTRY_STORE = OrderedDict()   # key -> {"title", "direct"}
POST_STORE = OrderedDict()    # post_key -> {"title", "keys": [...]}
SEARCH_STORE = OrderedDict()  # qkey -> {"query": str, "items": [...]}
DIRECT_CACHE = {}             # key -> (time, result)
KEY_LOCKS = {}                # key -> asyncio.Lock
POST_BUSY = set()             # (kind, post_key)
USER_INPUT_STATE = {}         # user_id -> "await_prefix" | "await_blacklist" | "await_remove_blacklist" | "await_leech_cmd"

THREAD_LOCAL = threading.local()

URL_RE = re.compile(r"https?://\S+", re.I)
FILE_EXT_RE = re.compile(r"\.(mkv|mp4|avi|webm|zip|rar|7z|apk|pdf|mp3|srt)(\?|$)", re.I)
BTN_WORDS = ("continue", "download", "get link", "getlink", "proceed", "verify", "next", "destination")
SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(TB|GB|MB)\b", re.I)

USERNAME_REGEX = re.compile(r"(?<![A-Za-z0-9/])@[A-Za-z0-9_]+")
APOSTROPHE_REGEX = re.compile(r"['\u2019\u2018]")
EMPTY_BRACKETS_REGEX = re.compile(r"\[[\s_.\-]*\]|\([\s_.\-]*\)|\{[\s_.\-]*\}")
URLISH_REGEX = re.compile(r"^(?:https?://|www\.)|/|^[^\s/]+\.[A-Za-z]{2,}$", re.IGNORECASE)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}


# ================= UNIFIED USER SETTINGS (settings.json) =================
_settings_cache: dict | None = None


def _load_settings() -> dict:
    global _settings_cache
    if _settings_cache is not None:
        return _settings_cache
    data: dict = {}
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            data = loaded
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        log.warning("Could not read %s: %s", SETTINGS_PATH, e)
    _settings_cache = data
    return data


def _save_settings(data: dict) -> bool:
    tmp_path = SETTINGS_PATH + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, SETTINGS_PATH)
        return True
    except OSError as e:
        log.warning("Could not write %s: %s", SETTINGS_PATH, e)
        return False


def get_user_settings(user_id: int) -> dict:
    entry = _load_settings().get(str(user_id), {})
    if not isinstance(entry, dict):
        entry = {}

    lang = entry.get("lang", "")
    if lang not in LANG_CONFIG:
        lang = ""

    leech_cmd = entry.get("leech_cmd", LEECH_CMD)
    if not isinstance(leech_cmd, str) or not leech_cmd.startswith("/"):
        leech_cmd = LEECH_CMD

    prefix = entry.get("prefix", "")
    if not isinstance(prefix, str):
        prefix = ""

    raw_bl = entry.get("blacklist", [])
    if not isinstance(raw_bl, list):
        raw_bl = []
    blacklist = [w for w in raw_bl if isinstance(w, str) and w.strip()]

    return {
        "lang": lang,
        "leech_cmd": leech_cmd,
        "prefix": prefix.strip(),
        "blacklist": blacklist,
    }


def update_user_settings(user_id: int, **changes) -> bool:
    data = _load_settings()
    entry = data.get(str(user_id))
    if not isinstance(entry, dict):
        entry = {}
    entry.update(changes)
    data[str(user_id)] = entry
    return _save_settings(data)


def get_user_lang(user_id: int) -> str:
    return get_user_settings(user_id)["lang"]


def set_user_lang(user_id: int, lang: str):
    if lang in LANG_CONFIG:
        update_user_settings(user_id, lang=lang)


def get_user_leech_cmd(user_id: int) -> str:
    return get_user_settings(user_id)["leech_cmd"]


# ================= AUTO FILENAME CLEANER =================
def q(value: str) -> str:
    return quote(str(value), safe="")


def strip_apostrophes(text: str) -> str:
    text = APOSTROPHE_REGEX.sub(" ", text or "")
    return re.sub(r"\s{2,}", " ", text).strip()


def remove_blacklisted(text: str, blacklist: list[str]) -> str:
    for entry in sorted(blacklist, key=len, reverse=True):
        if not entry:
            continue
        escaped = re.escape(entry)
        if URLISH_REGEX.search(entry):
            pattern = escaped
        else:
            pattern = rf"(?<![^\W_]){escaped}(?![^\W_])"
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)
    return text


def tidy_name(text: str) -> str:
    text = EMPTY_BRACKETS_REGEX.sub("", text)
    text = re.sub(r"[ _]{2,}", lambda m: "_" if "_" in m.group(0) else " ", text)
    text = re.sub(r"\.{2,}", ".", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip(" \t_.-")


def clean_file_name(file_name: str, settings: dict) -> str:
    name = (file_name or "").strip()
    stem, ext = name, ""
    root, suffix = os.path.splitext(name)
    if root and re.fullmatch(r"\.[A-Za-z0-9]{1,5}", suffix):
        stem, ext = root, suffix

    cleaned = USERNAME_REGEX.sub("", stem)
    cleaned = remove_blacklisted(cleaned, settings.get("blacklist", []))
    if cleaned != stem:
        cleaned = tidy_name(cleaned)
    stem = cleaned

    prefix = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", settings.get("prefix", "")).strip()
    if prefix:
        stem = f"{prefix} {stem}".strip()

    stem = strip_apostrophes(stem)
    stem = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", stem)
    stem = re.sub(r"\s{2,}", " ", stem).strip()

    if not stem:
        stem = "Video"

    result = stem + (ext or ".mkv")
    result = re.sub(r"[\\/\x00-\x1f]", "", result)
    return result or DEFAULT_FALLBACK_FILENAME


def pick_best_filename(title: str, bypassed_name: str, user_id: int) -> str:
    """Combine clean title + real extension, then apply user's Auto Prefix & Blacklist."""
    settings = get_user_settings(user_id)
    ext = ""
    if bypassed_name and bypassed_name != "Unknown file":
        _, sfx = os.path.splitext(bypassed_name.strip())
        if re.fullmatch(r"\.[A-Za-z0-9]{1,5}", sfx):
            ext = sfx

    base = (title or "").strip()
    if not base or base in ("Direct Download", "Unknown file"):
        base = (bypassed_name or "").strip() or DEFAULT_FALLBACK_FILENAME
    else:
        root, sfx = os.path.splitext(base)
        if root and re.fullmatch(r"\.[A-Za-z0-9]{1,5}", sfx):
            base = root
            if not ext:
                ext = sfx
        base = base + (ext or ".mkv")

    return clean_file_name(base, settings)


def parse_blacklist_input(raw: str) -> list[str]:
    raw = raw.strip()
    if raw.lower() in CLEAR_WORDS:
        return []
    parts = re.split(r"[,\n]+", raw) if re.search(r"[,\n]", raw) else raw.split()
    seen = set()
    entries = []
    for part in parts:
        part = part.strip()[:MAX_BLACKLIST_ENTRY_LEN]
        if not part:
            continue
        key = part.lower()
        if key in seen:
            continue
        seen.add(key)
        entries.append(part)
        if len(entries) >= MAX_BLACKLIST_ENTRIES:
            break
    return entries


# ================= STATELESS 24H TOKEN GENERATOR (MATCHES worker.js) =================
def _derive_keys(secret: str) -> tuple[bytes, bytes]:
    enc_key = hashlib.sha256((secret + ":enc").encode("utf-8")).digest()
    mac_key = hashlib.sha256((secret + ":mac").encode("utf-8")).digest()
    return enc_key, mac_key


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hashlib.sha256(enc_key + nonce + struct.pack(">I", counter)).digest())
        counter += 1
    return bytes(out[:length])


def create_stateless_token(direct_url: str, clean_name: str, ttl_seconds: int = LINK_TTL_SECONDS) -> str:
    exp_ms = int((time.time() + ttl_seconds) * 1000)
    payload = json.dumps(
        {"u": direct_url, "n": clean_name, "e": exp_ms},
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    enc_key, mac_key = _derive_keys(API_SECRET)
    nonce = secrets.token_bytes(12)
    ks = _keystream(enc_key, nonce, len(payload))
    ct = bytes(a ^ b for a, b in zip(payload, ks))
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()[:16]
    raw = nonce + tag + ct
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def build_worker_links(direct_url: str, clean_name: str) -> tuple[str, str]:
    token = create_stateless_token(direct_url, clean_name)
    encoded_name = q(clean_name)
    watch_url = f"{WORKER_BASE_URL}/watch/{token}?name={encoded_name}"
    download_url = f"{WORKER_BASE_URL}/stream/{token}/{encoded_name}?dl=1"
    return watch_url, download_url


# ================= SCRAPER HELPERS =================
def fix_url(href: str) -> str:
    href = (href or "").strip()
    if not href:
        return ""
    if href.startswith(("http://", "https://")):
        return href
    return urljoin(TMV_URL, href)


def get_thread_scraper(reset: bool = False):
    s = getattr(THREAD_LOCAL, "scraper", None)
    if s is None or reset:
        s = cloudscraper.create_scraper(
            browser={"browser": "chrome", "platform": "linux", "desktop": True}
        )
        THREAD_LOCAL.scraper = s
    return s


def fetch_html(url: str) -> str:
    last = None
    for attempt in range(3):
        try:
            scraper = get_thread_scraper(reset=(attempt > 0))
            r = scraper.get(url, timeout=30)
            if r.status_code == 200 and r.text:
                return r.text
            last = f"HTTP {r.status_code}"
        except Exception as e:
            last = str(e)
        time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"Fetch failed: {last}")


QUALITY_RE = re.compile(
    r"\b(4k|2160p|1080p|720p|480p|360p|hevc|x26[45]|avc|web-?dl|webrip|hdrip|hdtc|"
    r"predvd|dvdrip|bluray|brrip|hq|hdr|uhd|esub|msub|rips?|gb|mb|aac|ddp?\d*(?:\.\d)?|atmos|mkv)\b",
    re.I,
)
GENERIC_WORDS = {
    "tamil", "telugu", "hindi", "malayalam", "kannada", "english", "dubbed", "and", "with",
    "size", "line", "audio", "org", "true", "web", "dl", "watch", "online", "download",
    "link", "links", "read", "more", "the", "languages", "language", "browse", "back",
    "home", "forums", "leaderboard", "staff", "activity", "all",
}
JUNK_TITLES = {
    "languages", "language", "tamilmv", "1tamilmv", "tamilmv post", "home", "index",
    "browse", "forums", "leaderboard",
}
JUNK_SUBSTRINGS = (
    "browse back",
    "browse home",
    "forums leaderboard",
    "all activity",
    "staff",
    "online users",
)
SLUG_SPECIAL = {
    "hdrip": "HDRip", "predvd": "PreDVD", "webrip": "WEBRip", "dvdrip": "DVDRip",
    "bluray": "BluRay", "brrip": "BRRip", "hdtc": "HDTC", "web": "WEB", "dl": "DL",
    "uhd": "UHD", "hd": "HD", "tc": "TC", "esub": "ESub", "msub": "MSub", "hevc": "HEVC",
    "avc": "AVC", "aac": "AAC", "hq": "HQ", "hdr": "HDR", "true": "TRUE", "ott": "OTT",
    "ddp": "DDP", "dd": "DD", "4k": "4K", "x264": "x264", "x265": "x265",
    "1080p": "1080p", "720p": "720p", "480p": "480p", "2160p": "2160p",
}


def slug_title(url: str) -> str:
    m = re.search(r"/topic/\d+-([^/?#]+)", url or "")
    seg = unquote(m.group(1)) if m else ""
    if not seg:
        return "TamilMV Post"
    words = []
    for w in seg.split("-"):
        if not w:
            continue
        lw = w.lower()
        if re.fullmatch(r"(19|20)\d{2}", lw):
            words.append(f"({lw})")
        elif lw in SLUG_SPECIAL:
            words.append(SLUG_SPECIAL[lw])
        else:
            words.append(w.capitalize())
    title = " ".join(words).replace("WEB DL", "WEB-DL")
    return title.strip() or "TamilMV Post"


def is_junk_title(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t or t in JUNK_TITLES:
        return True
    return any(sub in t for sub in JUNK_SUBSTRINGS)


def has_movie_name(text: str) -> bool:
    if is_junk_title(text):
        return False
    rest = QUALITY_RE.sub(" ", text or "")
    rest = re.sub(r"[^A-Za-z ]", " ", rest)
    for w in rest.split():
        if len(w) >= 3 and w.lower() not in GENERIC_WORDS:
            return True
    return False


def is_junk_link_text(text: str) -> bool:
    t = (text or "").strip()
    if len(t) <= 3 or is_junk_title(t):
        return True
    if t[0] in "[(":
        return True
    return not has_movie_name(t)


def clean_title_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text.strip(" -\u2013\u2014+:|,").strip()


def looks_like_title(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 8 or not has_movie_name(t):
        return False
    return bool(QUALITY_RE.search(t) or re.search(r"\b(19|20)\d{2}\b", t))


def previous_text(a_tag) -> str:
    node = a_tag
    for _ in range(3):
        parts = []
        count = 0
        for sib in node.previous_siblings:
            count += 1
            if count > 8:
                break
            if isinstance(sib, Tag):
                if sib.name in ("br", "a", "div", "p", "ul", "nav", "header"):
                    break
                parts.append(sib.get_text(" ", strip=True))
            elif isinstance(sib, NavigableString):
                parts.append(str(sib))
        text = clean_title_text(" ".join(reversed(parts)))
        if text and not is_junk_title(text) and has_movie_name(text):
            return text
        parent = node.parent
        if parent is None or parent.name not in ("b", "strong", "span", "em", "font", "p", "li", "u"):
            break
        node = parent
    return ""


def parse_size_text(text: str) -> int:
    matches = SIZE_RE.findall(text or "")
    if not matches:
        return 0
    num, unit = matches[-1]
    mult = {"MB": 1024 ** 2, "GB": 1024 ** 3, "TB": 1024 ** 4}[unit.upper()]
    return int(float(num) * mult)


def format_size_bytes(size_bytes: int) -> str:
    if not size_bytes or size_bytes <= 0:
        return "Unknown size"
    if size_bytes >= 1024 ** 3:
        return f"{size_bytes / 1024 ** 3:.2f} GB"
    return f"{size_bytes / 1024 ** 2:.2f} MB"


def parse_topics_from_html(page_html: str, limit: int = POOL_MAX_ITEMS):
    soup = BeautifulSoup(page_html, "html.parser")
    found = OrderedDict()
    forums = []

    for a in soup.find_all("a", href=True):
        href = fix_url(a["href"]).split("#")[0]
        if "/forum/" in href and href not in forums:
            forums.append(href)
        m = re.search(r"/topic/(\d+)", href)
        if not m or "do=" in href or "/page/" in href:
            continue
        tid = m.group(1)
        a_text = clean_title_text(a.get_text(" ", strip=True))

        if not is_junk_link_text(a_text):
            score, title = 3, a_text
        else:
            name = previous_text(a)
            if name and len(a_text) > 3 and a_text[0] in "[(":
                score, title = 2, f"{name} {a_text}"
            elif name:
                score, title = 2, name
            else:
                score, title = 1, slug_title(href)

        if is_junk_title(title) or not has_movie_name(title):
            title = slug_title(href)
            if is_junk_title(title):
                continue

        cur = found.get(tid)
        if cur is None or score > cur[0] or (score == cur[0] and len(title) > len(cur[1])):
            found[tid] = [score, title, href]

    items = []
    for tid, (score, title, url) in found.items():
        if is_junk_title(title) or (score == 2 and not has_movie_name(title)):
            title = slug_title(url)
        if is_junk_title(title):
            continue
        items.append((tid, title, url))
        if len(items) >= limit:
            break
    return items, forums


async def get_menu(force: bool = False):
    global FORUM_URLS
    now = time.time()
    if not force and MENU["items"] and now - MENU["time"] < CACHE_TTL:
        return MENU["items"]
    page = await asyncio.to_thread(fetch_html, TMV_URL)
    items, forums = parse_topics_from_html(page, limit=POOL_MAX_ITEMS)
    if items:
        MENU["items"] = items
        MENU["time"] = now
        MENU["lang_cache"] = {}
        if forums:
            FORUM_URLS = forums[:30]
        for tid, title, url in items:
            TOPIC_MAP[tid] = (title, url)
    return MENU["items"]


def filter_items_by_lang(items, lang: str, limit: int = MAX_ITEMS):
    lang = lang if lang in LANG_CONFIG else "all"
    _, pattern = LANG_CONFIG[lang]
    if pattern is None:
        return items[:limit]
    filtered = []
    for tid, title, url in items:
        if pattern.search(f"{title} {url}"):
            filtered.append((tid, title, url))
            if len(filtered) >= limit:
                break
    return filtered


async def get_lang_items(lang: str, force: bool = False):
    lang = lang if lang in LANG_CONFIG else "all"
    all_items = await get_menu(force)
    if not force and lang in MENU["lang_cache"]:
        return MENU["lang_cache"][lang]

    if lang == "all":
        res = all_items[:MAX_ITEMS]
        MENU["lang_cache"][lang] = res
        return res

    matched = filter_items_by_lang(all_items, lang, limit=MAX_ITEMS)
    seen_tids = {tid for tid, _, _ in matched}

    _, pattern = LANG_CONFIG[lang]
    if len(matched) < MAX_ITEMS and FORUM_URLS and pattern is not None:
        lang_forums = [f for f in FORUM_URLS if pattern.search(f)] or FORUM_URLS[:4]
        candidate_urls = []
        for furl in lang_forums[:3]:
            base = furl.rstrip("/")
            candidate_urls.extend([furl, f"{base}/page/2/", f"{base}/page/3/"])

        for curl in candidate_urls:
            if len(matched) >= MAX_ITEMS:
                break
            try:
                fhtml = await asyncio.to_thread(fetch_html, curl)
                extra_items, _ = parse_topics_from_html(fhtml, limit=200)
                for tid, title, url in extra_items:
                    TOPIC_MAP[tid] = (title, url)
                    if tid in seen_tids:
                        continue
                    if pattern.search(f"{title} {url}") or pattern.search(curl):
                        seen_tids.add(tid)
                        matched.append((tid, title, url))
                        if len(matched) >= MAX_ITEMS:
                            break
            except Exception as e:
                log.debug("Deep forum scan skipped %s: %s", curl, e)

    res = matched[:MAX_ITEMS]
    MENU["lang_cache"][lang] = res
    return res


def search_items_by_query(items, query: str):
    words = [w.lower() for w in re.split(r"\s+", (query or "").strip()) if w]
    if not words:
        return []
    matched = []
    seen = set()
    pool = list(items) + [(tid, title, url) for tid, (title, url) in TOPIC_MAP.items()]

    for tid, title, url in pool:
        if tid in seen:
            continue
        hay = f"{title} {url}".lower()
        if all(w in hay for w in words):
            seen.add(tid)
            matched.append((tid, title, url))
            if len(matched) >= MAX_ITEMS:
                break
    return matched


# ================= UI BUILDERS =================
def build_lang_selector_keyboard(user_id: int = 0) -> InlineKeyboardMarkup:
    saved = get_user_lang(user_id) if user_id else ""
    buttons = []
    for code, (label, _) in LANG_CONFIG.items():
        if code == "all":
            continue
        mark = " ✅" if saved == code else ""
        buttons.append(InlineKeyboardButton(f"{label}{mark}", callback_data=f"lgm:{code}:0"))

    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    all_label, _ = LANG_CONFIG["all"]
    mark_all = " ✅" if saved == "all" else ""
    rows.append([InlineKeyboardButton(f"{all_label}{mark_all}", callback_data="lgm:all:0")])
    rows.append([InlineKeyboardButton("🔄 Refresh Posts", callback_data="lgm_r")])
    return InlineKeyboardMarkup(rows)


def lang_selector_text(user_id: int = 0) -> str:
    saved = get_user_lang(user_id) if user_id else ""
    saved_line = ""
    if saved and saved in LANG_CONFIG:
        saved_line = f"\n📌 <b>Current Saved Language:</b> {LANG_CONFIG[saved][0]}\n"
    return (
        f"🌐 <b>Select Movie Language</b>\n"
        f"{saved_line}\n"
        f"👇 Choose a language below. Your choice is saved automatically:"
    )


def build_keyboard(items, page: int, lang: str = "all") -> InlineKeyboardMarkup:
    lang = lang if lang in LANG_CONFIG else "all"
    total_pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    chunk = items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]

    rows = [[InlineKeyboardButton(f"🎬 {title[:55]}", callback_data=f"t:{tid}")] for tid, title, _ in chunk]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"lgm:{lang}:{page - 1}"))
    nav.append(InlineKeyboardButton(f"📄 {page + 1}/{total_pages}", callback_data="noop"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("➡️ Next Page", callback_data=f"lgm:{lang}:{page + 1}"))
    rows.append(nav)
    rows.append([
        InlineKeyboardButton("🌐 Change Language", callback_data="langs"),
        InlineKeyboardButton("🔄 Refresh", callback_data=f"r:{lang}"),
    ])
    return InlineKeyboardMarkup(rows)


def menu_text(items, page: int, lang: str = "all") -> str:
    lang = lang if lang in LANG_CONFIG else "all"
    lang_label, _ = LANG_CONFIG[lang]
    total_pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    return (
        f"🎬 <b>1TamilMV Latest Posts — {lang_label}</b>\n"
        f"📄 Page {page + 1}/{total_pages}  •  Total {len(items)} Movies\n\n"
        f"👇 Tap a movie to get Auto-Renamed Watch / Download &amp; Leech buttons\n"
        f"💡 <i>Tip: Type any movie name to search, or paste any direct/shortener URL!</i>"
    )


def build_search_keyboard(items, page: int, qkey: str) -> InlineKeyboardMarkup:
    total_pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    chunk = items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]

    rows = [[InlineKeyboardButton(f"🎬 {title[:55]}", callback_data=f"t:{tid}")] for tid, title, _ in chunk]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"sq:{qkey}:{page - 1}"))
    nav.append(InlineKeyboardButton(f"📄 {page + 1}/{total_pages}", callback_data="noop"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("➡️ Next Page", callback_data=f"sq:{qkey}:{page + 1}"))
    rows.append(nav)
    rows.append([InlineKeyboardButton("🌐 Back to Languages", callback_data="langs")])
    return InlineKeyboardMarkup(rows)


def search_menu_text(query: str, items, page: int) -> str:
    total_pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    return (
        f"🔍 <b>Search Results for:</b> <code>{html.escape(query)}</code>\n"
        f"📄 Page {page + 1}/{total_pages}  •  Found {len(items)} Matching Movies\n\n"
        f"👇 Tap a movie below to get Auto-Renamed Watch / Download &amp; Leech buttons:"
    )


def build_settings_ui(user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    s = get_user_settings(user_id)
    prefix_display = f"<code>{html.escape(s['prefix'])}</code>" if s["prefix"] else "<i>Not set</i>"
    if s["blacklist"]:
        joined = ", ".join(s["blacklist"])
        if len(joined) > 700:
            joined = joined[:700] + "…"
        bl_display = f"<code>{html.escape(joined)}</code>"
    else:
        bl_display = "<i>Not set</i>"
    lang_label = LANG_CONFIG[s["lang"]][0] if s["lang"] in LANG_CONFIG else "Not set"

    text = (
        f"⚙️ <b>Settings</b>\n\n"
        f"🏷 <b>Auto Prefix:</b> {prefix_display}\n"
        f"🚫 <b>Blacklist:</b> {bl_display}\n"
        f"🚀 <b>Leech Command:</b> <code>{html.escape(s['leech_cmd'])}</code>\n"
        f"🌐 <b>Saved Language:</b> {lang_label}"
    )
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✏️ Set Auto Prefix", callback_data="cfg:set_prefix"),
            InlineKeyboardButton("🗑 Clear Prefix", callback_data="cfg:clear_prefix"),
        ],
        [
            InlineKeyboardButton("🚫 Set Blacklist", callback_data="cfg:set_blacklist"),
            InlineKeyboardButton("➖ Remove Word", callback_data="cfg:rem_blacklist"),
        ],
        [InlineKeyboardButton("🚀 Set Leech Command", callback_data="cfg:set_leech")],
    ])
    return text, kb


# ================= SUPER-FAST BYPASS ENGINE =================
def is_shortener(url: str) -> bool:
    host = urlparse(url or "").netloc.lower()
    return any(h in host for h in SHORTENER_HOSTS)


def is_file_response(resp) -> bool:
    ctype = (resp.headers.get("content-type") or "").lower()
    cd = (resp.headers.get("content-disposition") or "").lower()
    if "attachment" in cd:
        return True
    if ctype and not ctype.startswith(("text/html", "text/plain", "application/json", "application/xhtml")):
        return True
    return False


def build_file_result(resp) -> dict:
    cd = resp.headers.get("content-disposition", "")
    file_name = None
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd, re.I)
    if m:
        file_name = unquote(m.group(1))
    if not file_name:
        file_name = unquote(os.path.basename(urlparse(resp.url).path)) or "Unknown file"

    size_bytes = 0
    cl = resp.headers.get("content-length")
    if cl and cl.isdigit():
        size_bytes = int(cl)

    return {
        "success": True,
        "direct_url": resp.url,
        "file_name": file_name,
        "file_size": format_size_bytes(size_bytes),
        "size_bytes": size_bytes,
    }


def detect_wait(page_html: str) -> int:
    patterns = [
        r"(?:count(?:down)?|timer|seconds|wait|time(?:left)?)\w*\s*[=:]\s*(\d{1,2})\b",
        r"setTimeout\([^,]+,\s*(\d{3,5})\s*\)",
    ]
    for p in patterns:
        m = re.search(p, page_html, re.I)
        if m:
            val = int(m.group(1))
            if val >= 100:
                val = val // 1000
            if 0 < val <= 60:
                return min(val + 1, MAX_WAIT)
    return 0


def find_next_step(soup: BeautifulSoup, page_html: str, current_url: str):
    m = re.search(r"""https?://[^\s'"<>]+\.(?:mkv|mp4|avi|webm|zip|rar|apk)(?:\?[^\s'"<>]*)?""", page_html, re.I)
    if m:
        direct_candidate = m.group(0).replace("\\/", "/")
        if direct_candidate != current_url:
            return ("GET", direct_candidate, None)

    meta = soup.find("meta", attrs={"http-equiv": re.compile("refresh", re.I)})
    if meta and meta.get("content"):
        m = re.search(r"url\s*=\s*['\"]?([^'\"]+)", meta["content"], re.I)
        if m:
            return ("GET", urljoin(current_url, m.group(1).strip()), None)

    for form in soup.find_all("form"):
        action = form.get("action", "")
        method = (form.get("method", "GET") or "GET").upper()
        data = {}
        for inp in form.find_all(["input", "textarea", "select"]):
            name = inp.get("name")
            if name:
                data[name] = inp.get("value", "")
        post_url = urljoin(current_url, action) if action else current_url
        if data or action:
            return (method, post_url, data)

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        label = " ".join([a.get_text(" ", strip=True), " ".join(a.get("class", [])), a.get("id", "")]).lower()
        if FILE_EXT_RE.search(href) or any(w in label for w in BTN_WORDS):
            return ("GET", urljoin(current_url, href), None)

    for attr in ("data-href", "data-url"):
        for tag in soup.find_all(attrs={attr: True}):
            return ("GET", urljoin(current_url, tag[attr]), None)

    js_patterns = [
        r"""(?:window\.|document\.)?location(?:\.href)?\s*=\s*["']([^"']+)["']""",
        r"""location\.replace\(\s*["']([^"']+)["']\s*\)""",
        r"""window\.open\(\s*["']([^"']+)["']""",
        r'"(?:url|redirect|redirect_url|link|target|destination)"\s*:\s*"(https?:[^"]+)"',
        r"""["'](https?://[^"']+/out\?t=[^"']+)["']""",
        r"""["'](/out\?t=[^"']+)["']""",
    ]
    for p in js_patterns:
        for m in re.finditer(p, page_html, re.I):
            target = m.group(1).replace("\\/", "/").strip()
            if target and not target.startswith(("#", "javascript:")):
                return ("GET", urljoin(current_url, target), None)

    return None


def _run_bypass_attempt(scraper, entry_url: str, zero_wait: bool) -> dict:
    current = entry_url
    method, data, referer = "GET", None, None
    visited = set()

    for step in range(1, MAX_STEPS + 1):
        key = (method, current, tuple(sorted((data or {}).items())))
        if key in visited:
            return {"success": False, "error": f"Loop detected at step {step}."}
        visited.add(key)

        headers = dict(HEADERS)
        if referer:
            headers["Referer"] = referer

        if method == "POST":
            r = scraper.post(current, data=data, headers=headers, allow_redirects=True, timeout=25, stream=True)
        else:
            r = scraper.get(current, headers=headers, allow_redirects=True, timeout=25, stream=True)

        if is_file_response(r) or FILE_EXT_RE.search(urlparse(r.url).path or ""):
            result = build_file_result(r)
            r.close()
            return result

        page_html = r.text
        current_url = r.url
        r.close()
        soup = BeautifulSoup(page_html, "html.parser")

        nxt = find_next_step(soup, page_html, current_url)
        if not nxt:
            return {"success": False, "error": f"Next step not found at step {step}."}

        wait = 0 if zero_wait else detect_wait(page_html)
        if wait > 0:
            time.sleep(wait)

        method, current, data = nxt
        referer = current_url

    return {"success": False, "error": "Max redirect steps reached."}


def extract_direct_link(entry_url: str) -> dict:
    scraper = get_thread_scraper()
    try:
        res = _run_bypass_attempt(scraper, entry_url, zero_wait=True)
        if res.get("success"):
            return res
        return _run_bypass_attempt(scraper, entry_url, zero_wait=False)
    except Exception as e:
        log.exception("Bypass extraction error")
        return {"success": False, "error": f"{type(e).__name__}: {e}"}


async def bypass_async(url: str) -> dict:
    global BYPASS_SEM
    if BYPASS_SEM is None:
        BYPASS_SEM = asyncio.Semaphore(BYPASS_CONCURRENCY)
    async with BYPASS_SEM:
        return await asyncio.to_thread(extract_direct_link, url)


# ================= TOPIC SCRAPER (DIRECT LINKS ONLY — NO MAGNET) =================
BLOCK_TAGS = {
    "br", "p", "div", "li", "ul", "ol", "tr", "td", "table", "hr",
    "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "section", "article",
}


def scrape_entries(scope, tmv_host: str):
    entries = []
    seen_d = set()
    state = {"line": [], "title": ""}

    def flush():
        txt = clean_title_text(" ".join(state["line"]))
        state["line"] = []
        if looks_like_title(txt):
            state["title"] = txt

    def current_title() -> str:
        txt = clean_title_text(" ".join(state["line"]))
        if looks_like_title(txt):
            state["title"] = txt
        return state["title"]

    def handle_anchor(a):
        raw = (a.get("href") or "").strip()
        if raw.lower().startswith("magnet:?"):
            return  # Magnet links intentionally skipped
        text = a.get_text(" ", strip=True)
        full = fix_url(raw)
        low = full.lower()

        if not low.startswith("http"):
            return
        host = urlparse(full).netloc.lower()
        if tmv_host and tmv_host in host:
            return
        is_direct = any(h in low for h in DIRECT_HOSTS) or "direct" in text.lower()
        if not is_direct or full in seen_d:
            return
        seen_d.add(full)
        title = current_title() or text or "Direct Download"
        entries.append({"title": title, "direct": full})

    def walk(node):
        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                state["line"].append(str(child))
                continue
            if not isinstance(child, Tag):
                continue
            if child.name in ("script", "style", "noscript"):
                continue
            if child.name == "a":
                handle_anchor(child)
                continue
            if child.name in BLOCK_TAGS:
                flush()
                walk(child)
                flush()
            else:
                walk(child)

    walk(scope)
    return entries


def scrape_topic(url: str):
    page = fetch_html(url)
    soup = BeautifulSoup(page, "html.parser")
    t = soup.find("h1") or soup.find("title")
    title = t.get_text(" ", strip=True) if t else slug_title(url)
    tmv_host = urlparse(TMV_URL).netloc.replace("www.", "")

    entries = []
    posts = soup.find_all("div", class_="cPost_contentWrap")
    if posts:
        entries = scrape_entries(posts[0], tmv_host)
    if not entries:
        entries = scrape_entries(soup, tmv_host)
    return title, entries[:MAX_ENTRIES]


# ================= ENTRY STORE / BUTTONS =================
def store_entry(entry: dict) -> str:
    key = secrets.token_hex(4)
    ENTRY_STORE[key] = {
        "title": entry.get("title", ""),
        "direct": entry.get("direct", ""),
    }
    while len(ENTRY_STORE) > STORE_MAX:
        old_key, _ = ENTRY_STORE.popitem(last=False)
        DIRECT_CACHE.pop(old_key, None)
        KEY_LOCKS.pop(old_key, None)
    return key


def build_entry_keyboard(key: str, post_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ Watch / Download (Auto-Rename)", callback_data=f"d:{key}")],
        [InlineKeyboardButton("🚀 Leech Single Link", callback_data=f"ls:{key}")],
        [
            InlineKeyboardButton("📦 Leech < 4GB Files", callback_data=f"lb:{post_key}"),
            InlineKeyboardButton("☁️ Mirror > 4GB Files", callback_data=f"lg:{post_key}"),
        ],
    ])


async def send_entry(client, chat_id: int, idx: int, entry: dict, post_key: str) -> str:
    key = store_entry(entry)
    text = f"🎞 <b>{idx}. {html.escape(entry['title'][:900])}</b>"
    for _ in range(3):
        try:
            await client.send_message(
                chat_id,
                text,
                parse_mode=ParseMode.HTML,
                reply_markup=build_entry_keyboard(key, post_key),
                disable_web_page_preview=True,
            )
            return key
        except FloodWait as e:
            await asyncio.sleep(int(getattr(e, "value", 2)) + 1)
        except Exception as e:
            log.warning("send_entry error: %s", e)
            await asyncio.sleep(0.5)
    return key


def build_renamed_link_message(title: str, clean_name: str, file_size: str, watch_url: str, download_url: str):
    text = (
        f"✅ <b>Watch &amp; Download Link Ready!</b>\n\n"
        f"🎞 <b>{html.escape(title[:300])}</b>\n\n"
        f"📁 <b>File Name:</b> <code>{html.escape(clean_name)}</code>\n"
        f"📦 <b>Size:</b> <code>{html.escape(file_size or 'Unknown size')}</code>\n"
        f"⏳ <b>Validity:</b> <code>24 Hours (Auto-Expire)</code>\n\n"
        f"🔗 <a href=\"{html.escape(watch_url, quote=True)}\"><b>Open Player / Download Page</b></a>\n\n"
        f"<b>Powered By ✨ {BOT_TAG}</b>"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ Watch Online & Download", url=watch_url)],
        [InlineKeyboardButton("📥 Direct Download (Renamed)", url=download_url)],
    ])
    return text, kb


# ================= DIRECT RESOLVE / PREFETCH / LEECH HELPERS =================
async def resolve_direct(key: str) -> dict:
    entry = ENTRY_STORE.get(key)
    if not entry or not entry.get("direct"):
        return {"success": False, "error": "No direct link"}

    link = entry["direct"]
    if not is_shortener(link):
        return {
            "success": True,
            "direct_url": link,
            "file_name": unquote(os.path.basename(urlparse(link).path)) or "",
            "file_size": format_size_bytes(parse_size_text(entry["title"])),
            "size_bytes": parse_size_text(entry["title"]),
            "bypassed": False,
        }

    cached = DIRECT_CACHE.get(key)
    if cached and time.time() - cached[0] < DIRECT_TTL:
        return cached[1]

    lock = KEY_LOCKS.setdefault(key, asyncio.Lock())
    async with lock:
        cached = DIRECT_CACHE.get(key)
        if cached and time.time() - cached[0] < DIRECT_TTL:
            return cached[1]
        try:
            res = await bypass_async(link)
        except Exception as e:
            log.exception("resolve_direct crashed")
            res = {"success": False, "error": f"{type(e).__name__}: {e}"}
        if res.get("success"):
            res["bypassed"] = True
            DIRECT_CACHE[key] = (time.time(), res)
        return res


async def prefetch_post_keys(keys):
    for k in keys:
        entry = ENTRY_STORE.get(k)
        if not entry or not entry.get("direct") or not is_shortener(entry["direct"]):
            continue
        cached = DIRECT_CACHE.get(k)
        if cached and time.time() - cached[0] < DIRECT_TTL:
            continue
        try:
            await resolve_direct(k)
        except Exception:
            pass


def make_leech_name(title: str, user_id: int = 0) -> str:
    if user_id:
        return pick_best_filename(title, "", user_id)
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", title or "")
    name = re.sub(r"\s+", " ", name).strip()
    name = re.sub(r"\.mkv$", "", name, flags=re.I).strip()
    return f"{name or 'Video'}.mkv"


def build_leech_line(url: str, title: str, include_cmd: bool = False, user_id: int = 0) -> str:
    base = f"{url} -n {LEECH_NAME_PREFIX}{make_leech_name(title, user_id)}"
    if include_cmd:
        user_cmd = get_user_leech_cmd(user_id) if user_id else LEECH_CMD
        return f"{user_cmd} {base}"
    return base


def prefilter_keys(keys, mode: str):
    selected = []
    for k in keys:
        entry = ENTRY_STORE.get(k)
        if not entry or not entry.get("direct"):
            continue
        title_size = parse_size_text(entry.get("title", ""))
        if mode == "large":
            if title_size == 0 or title_size >= LEECH_SIZE_LIMIT:
                selected.append(k)
        else:
            if title_size == 0 or title_size < LEECH_SIZE_LIMIT:
                selected.append(k)
    return selected


async def resolve_post(keys, progress=None):
    targets = [(i, k) for i, k in enumerate(keys) if ENTRY_STORE.get(k) and ENTRY_STORE[k].get("direct")]
    results = [None] * len(keys)
    done = {"n": 0}

    async def work(i, key):
        entry = ENTRY_STORE.get(key)
        if not entry:
            return
        try:
            res = await resolve_direct(key)
        except Exception as e:
            res = {"success": False, "error": str(e)}
        ok = bool(res.get("success"))
        url = res["direct_url"] if ok else entry["direct"]
        size = int(res.get("size_bytes") or 0) if ok else 0
        if not size:
            size = parse_size_text(entry["title"])
        results[i] = {
            "key": key,
            "title": entry["title"],
            "url": url,
            "size": size,
            "ok": ok,
            "short": entry["direct"],
        }
        done["n"] += 1
        if progress:
            try:
                await progress(done["n"], len(targets))
            except Exception:
                pass

    if targets:
        await asyncio.gather(*(work(i, k) for i, k in targets))
    return [r for r in results if r]


def pack_texts(blocks, limit: int = MSG_LIMIT):
    messages, cur = [], ""
    for b in blocks:
        if cur and len(cur) + len(b) + 2 > limit:
            messages.append(cur)
            cur = b
        else:
            cur = f"{cur}\n\n{b}" if cur else b
    if cur:
        messages.append(cur)
    return messages


async def safe_send(client, chat_id, text, **kwargs):
    for _ in range(3):
        try:
            return await client.send_message(
                chat_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True, **kwargs
            )
        except FloodWait as e:
            await asyncio.sleep(int(getattr(e, "value", 2)) + 1)
    return await client.send_message(
        chat_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True, **kwargs
    )


# ================= TELEGRAM HANDLERS (STEP 1: PRIVATE DM) =================
async def show_lang_selector(message):
    user_id = message.from_user.id if message.from_user else 0
    await message.reply_text(
        lang_selector_text(user_id),
        reply_markup=build_lang_selector_keyboard(user_id),
        parse_mode=ParseMode.HTML,
    )


async def show_movies_for_lang(message, lang: str, force: bool = False):
    user_id = message.from_user.id if message.from_user else 0
    if user_id and lang in LANG_CONFIG:
        set_user_lang(user_id, lang)

    lang_label, _ = LANG_CONFIG.get(lang, ("🌐 All Movies", None))
    status = await message.reply_text(
        f"⏳ <b>Fetching latest {lang_label} movies (up to {MAX_ITEMS})...</b>",
        parse_mode=ParseMode.HTML,
    )
    try:
        items = await get_lang_items(lang, force=force)
        if not items:
            await status.edit_text(
                f"❌ <b>No movies found for {lang_label}!</b>\nTry another language or check domain with /seturl.",
                reply_markup=build_lang_selector_keyboard(user_id),
                parse_mode=ParseMode.HTML,
            )
            return
        await status.edit_text(
            menu_text(items, 0, lang=lang),
            reply_markup=build_keyboard(items, 0, lang=lang),
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        await status.edit_text(
            f"🛑 <b>Error:</b> <code>{html.escape(str(e))}</code>",
            parse_mode=ParseMode.HTML,
        )


@app.on_message(filters.private & filters.command("start"))
async def start_cmd(client, message):
    user_id = message.from_user.id if message.from_user else 0
    USER_INPUT_STATE.pop(user_id, None)
    await message.reply_text(
        f"👋 <b>Hello! {BOT_TAG} Master Bot Online!</b>\n\n"
        f"🔍 Tap <b>Search 🔍</b> or type any movie name to find latest movies\n"
        f"▶️ Every direct link is auto-renamed with your Prefix/Blacklist (24h auto-expire)\n"
        f"🔗 Paste any Shortener or Direct URL (optionally: <code>URL | CustomName.mkv</code>)\n"
        f"⚙️ Use <b>Settings</b> for Auto Prefix, Blacklist &amp; Leech Command\n"
        f"📊 /status - bot status  •  /seturl - update domain",
        parse_mode=ParseMode.HTML,
        reply_markup=MAIN_REPLY_KB,
    )
    saved_lang = get_user_lang(user_id)
    if saved_lang:
        await show_movies_for_lang(message, saved_lang, force=False)
    else:
        await show_lang_selector(message)


@app.on_message(filters.private & (filters.command("search") | filters.regex(r"^Search\s*🔍?$")))
async def search_cmd(client, message):
    user_id = message.from_user.id if message.from_user else 0
    USER_INPUT_STATE.pop(user_id, None)
    saved_lang = get_user_lang(user_id)
    if saved_lang:
        await show_movies_for_lang(message, saved_lang, force=True)
    else:
        await show_lang_selector(message)


@app.on_message(filters.private & (filters.command("lang") | filters.regex(r"^🌐\s*Change Language$")))
async def change_lang_cmd(client, message):
    user_id = message.from_user.id if message.from_user else 0
    USER_INPUT_STATE.pop(user_id, None)
    await show_lang_selector(message)


@app.on_message(filters.private & filters.regex(r"^🌐\s*All Movies$"))
async def all_movies_cmd(client, message):
    user_id = message.from_user.id if message.from_user else 0
    USER_INPUT_STATE.pop(user_id, None)
    await show_movies_for_lang(message, "all", force=False)


@app.on_message(filters.private & (filters.command("settings") | filters.regex(r"^⚙️?\s*Settings$")))
async def settings_cmd(client, message):
    user_id = message.from_user.id if message.from_user else 0
    if not user_id:
        return
    USER_INPUT_STATE.pop(user_id, None)
    text, kb = build_settings_ui(user_id)
    await message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)


@app.on_message(filters.private & filters.command("cancel"))
async def cancel_cmd(client, message):
    user_id = message.from_user.id if message.from_user else 0
    cleared = USER_INPUT_STATE.pop(user_id, None) is not None
    await message.reply_text(
        "✅ Cancelled." if cleared else "ℹ️ Nothing to cancel.",
        reply_markup=MAIN_REPLY_KB,
    )


@app.on_message(filters.private & (filters.command("status") | filters.regex(r"^📊\s*Status$")))
async def status_cmd(client, message):
    user_id = message.from_user.id if message.from_user else 0
    USER_INPUT_STATE.pop(user_id, None)
    saved = get_user_lang(user_id)
    saved_label = LANG_CONFIG[saved][0] if saved in LANG_CONFIG else "Not Set"
    await message.reply_text(
        f"✅ <b>Bot Status: Running</b>\n"
        f"🌐 <b>Source URL:</b> <code>{html.escape(TMV_URL)}</code>\n"
        f"⚡ <b>Worker:</b> <code>{html.escape(WORKER_BASE_URL)}</code>\n"
        f"⏳ <b>Link Mode:</b> <code>Stateless (24h Auto-Expire)</code>\n"
        f"📌 <b>Your Language:</b> <code>{saved_label}</code>\n"
        f"📦 <b>Cached posts:</b> <code>{len(MENU['items'])}</code>\n"
        f"🔓 <b>Prefetched links:</b> <code>{len(DIRECT_CACHE)}</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=MAIN_REPLY_KB,
    )


@app.on_message(filters.private & filters.command("seturl"))
async def seturl_cmd(client, message):
    global TMV_URL
    if ADMIN_ID and (not message.from_user or message.from_user.id != ADMIN_ID):
        await message.reply_text("⛔ Admin only command.")
        return
    if len(message.command) < 2 or not message.command[1].startswith("http"):
        await message.reply_text(
            "⚠️ Usage: <code>/seturl https://www.1tamilmv.style/</code>",
            parse_mode=ParseMode.HTML,
        )
        return
    TMV_URL = message.command[1].strip()
    MENU["items"], MENU["time"], MENU["lang_cache"] = [], 0.0, {}
    await message.reply_text(
        f"✅ <b>Domain URL updated:</b> <code>{html.escape(TMV_URL)}</code>",
        parse_mode=ParseMode.HTML,
    )


@app.on_message(
    filters.private
    & filters.text
    & ~filters.command(["start", "search", "lang", "status", "seturl", "settings", "cancel"])
)
async def handle_text_or_url(client, message):
    text = (message.text or "").strip()
    if not text or text in (
        SEARCH_BTN_TEXT,
        CHANGE_LANG_BTN_TEXT,
        ALL_MOVIES_BTN_TEXT,
        STATUS_BTN_TEXT,
        SETTINGS_BTN_TEXT,
    ):
        return

    user_id = message.from_user.id if message.from_user else 0

    # 0) Handle active Settings input state
    state = USER_INPUT_STATE.get(user_id)
    if state:
        USER_INPUT_STATE.pop(user_id, None)
        if state == "await_leech_cmd":
            if text.startswith("/"):
                cmd = text.split()[0][:15]
                update_user_settings(user_id, leech_cmd=cmd)
                await message.reply_text(
                    f"✅ Leech Command saved: <code>{html.escape(cmd)}</code>",
                    parse_mode=ParseMode.HTML,
                    reply_markup=MAIN_REPLY_KB,
                )
            else:
                await message.reply_text(
                    "❌ Invalid command (must start with '/'). Cancelled.",
                    reply_markup=MAIN_REPLY_KB,
                )
            return

        if state == "await_prefix":
            value = " ".join(text.split())
            if value.lower() in CLEAR_WORDS:
                update_user_settings(user_id, prefix="")
                await message.reply_text("✅ Auto Prefix cleared.", reply_markup=MAIN_REPLY_KB)
            else:
                value = value[:MAX_PREFIX_LEN].strip()
                update_user_settings(user_id, prefix=value)
                await message.reply_text(
                    f"✅ Auto Prefix saved: <b>{html.escape(value)}</b>",
                    parse_mode=ParseMode.HTML,
                    reply_markup=MAIN_REPLY_KB,
                )
            return

        if state == "await_blacklist":
            entries = parse_blacklist_input(text)
            update_user_settings(user_id, blacklist=entries)
            if entries:
                shown = ", ".join(entries)
                if len(shown) > 700:
                    shown = shown[:700] + "…"
                await message.reply_text(
                    f"✅ Blacklist saved ({len(entries)}): <code>{html.escape(shown)}</code>",
                    parse_mode=ParseMode.HTML,
                    reply_markup=MAIN_REPLY_KB,
                )
            else:
                await message.reply_text("✅ Blacklist cleared.", reply_markup=MAIN_REPLY_KB)
            return

        if state == "await_remove_blacklist":
            target = text.strip()
            current = get_user_settings(user_id)["blacklist"]
            remaining = [w for w in current if w.lower() != target.lower()]
            if len(remaining) == len(current):
                await message.reply_text(
                    f"❌ <b>{html.escape(target[:100])}</b> not found in your blacklist.",
                    parse_mode=ParseMode.HTML,
                    reply_markup=MAIN_REPLY_KB,
                )
            else:
                update_user_settings(user_id, blacklist=remaining)
                await message.reply_text(
                    f"✅ Removed <b>{html.escape(target[:100])}</b> from your blacklist.",
                    parse_mode=ParseMode.HTML,
                    reply_markup=MAIN_REPLY_KB,
                )
            return

    # 1) Direct or Shortener URL pasted -> Auto-Bypass + Auto-Rename Worker Link
    custom_name = ""
    url_part = text
    if "|" in text:
        left, right = text.split("|", 1)
        if URL_RE.search(left):
            url_part = left.strip()
            custom_name = right.strip()

    match = URL_RE.search(url_part)
    if match:
        url = match.group(0)
        status_msg = await message.reply_text(
            "⏳ <b>Processing link &amp; generating Auto-Renamed Watch/Download link...</b>",
            parse_mode=ParseMode.HTML,
        )

        if is_shortener(url):
            result = await bypass_async(url)
            if not result.get("success"):
                err = (result.get("error") or "Unknown error")[:1500]
                await status_msg.edit_text(f"❌ <b>Bypass Failed:</b>\n<code>{html.escape(err)}</code>", parse_mode=ParseMode.HTML)
                return
            final_url = result["direct_url"]
            detected_name = result.get("file_name") or ""
            file_size = result.get("file_size") or "Unknown size"
        else:
            # Direct URL: probe quickly for filename & size, fallback cleanly to raw URL
            result = await bypass_async(url)
            if result.get("success"):
                final_url = result["direct_url"]
                detected_name = result.get("file_name") or ""
                file_size = result.get("file_size") or "Unknown size"
            else:
                final_url = url
                detected_name = unquote(os.path.basename(urlparse(url).path)) or DEFAULT_FALLBACK_FILENAME
                file_size = "Unknown size"

        clean_name = pick_best_filename(custom_name or detected_name, detected_name, user_id)
        watch_url, download_url = build_worker_links(final_url, clean_name)
        resp_text, kb = build_renamed_link_message(clean_name, clean_name, file_size, watch_url, download_url)
        try:
            await status_msg.edit_text(
                resp_text,
                parse_mode=ParseMode.HTML,
                reply_markup=kb,
                disable_web_page_preview=True,
            )
        except Exception:
            await status_msg.edit_text(
                resp_text + f"\n\n<code>{html.escape(watch_url)}</code>",
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
        return

    # 2) Typed text -> Movie Name Search
    status_msg = await message.reply_text(
        f"🔍 <b>Searching movies matching:</b> <code>{html.escape(text[:100])}</code>...",
        parse_mode=ParseMode.HTML,
    )
    try:
        all_items = await get_menu(force=False)
        saved_lang = get_user_lang(user_id)
        if saved_lang and saved_lang != "all" and saved_lang not in MENU["lang_cache"]:
            try:
                await get_lang_items(saved_lang, force=False)
            except Exception:
                pass

        matched = search_items_by_query(all_items, text)
        if not matched:
            await status_msg.edit_text(
                f"❌ <b>No movies found matching:</b> <code>{html.escape(text[:100])}</code>\n\n"
                f"👇 Tap <b>Search 🔍</b> or select a language below to browse latest posts.",
                parse_mode=ParseMode.HTML,
                reply_markup=build_lang_selector_keyboard(user_id),
            )
            return

        qkey = secrets.token_hex(4)
        SEARCH_STORE[qkey] = {"query": text[:100], "items": matched}
        while len(SEARCH_STORE) > SEARCH_STORE_MAX:
            SEARCH_STORE.popitem(last=False)

        await status_msg.edit_text(
            search_menu_text(text[:100], matched, 0),
            reply_markup=build_search_keyboard(matched, 0, qkey),
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        await status_msg.edit_text(
            f"🛑 <b>Search Error:</b> <code>{html.escape(str(e)[:300])}</code>",
            parse_mode=ParseMode.HTML,
        )


# ================= CALLBACK HANDLERS =================
@app.on_callback_query(filters.regex(r"^noop$"))
async def noop_cb(client, cq):
    await cq.answer()


@app.on_callback_query(filters.regex(r"^cfg:(set_prefix|clear_prefix|set_blacklist|rem_blacklist|set_leech)$"))
async def settings_cb(client, cq):
    user_id = cq.from_user.id if cq.from_user else 0
    action = cq.data.split(":", 1)[1]
    await cq.answer()

    if action == "set_prefix":
        USER_INPUT_STATE[user_id] = "await_prefix"
        await cq.message.reply_text(
            "✏️ Send the text to use as <b>Auto Prefix</b> (added to the start of file names).\n\n"
            "Send <code>none</code> to clear it, or /cancel to abort.",
            parse_mode=ParseMode.HTML,
        )
    elif action == "clear_prefix":
        USER_INPUT_STATE.pop(user_id, None)
        update_user_settings(user_id, prefix="")
        text, kb = build_settings_ui(user_id)
        try:
            await cq.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        except MessageNotModified:
            pass
        await cq.message.reply_text("✅ Auto Prefix cleared.")
    elif action == "set_blacklist":
        USER_INPUT_STATE[user_id] = "await_blacklist"
        await cq.message.reply_text(
            "🚫 Send <b>Blacklist words/URLs</b> to remove from file names (comma or new-line separated).\n\n"
            "Send <code>none</code> to clear, or /cancel to abort.",
            parse_mode=ParseMode.HTML,
        )
    elif action == "rem_blacklist":
        USER_INPUT_STATE[user_id] = "await_remove_blacklist"
        await cq.message.reply_text(
            "➖ Send the exact word/URL to remove from your blacklist (/cancel to abort)."
        )
    elif action == "set_leech":
        USER_INPUT_STATE[user_id] = "await_leech_cmd"
        cur = get_user_leech_cmd(user_id)
        await cq.message.reply_text(
            f"🚀 Current Leech Command: <code>{html.escape(cur)}</code>\n\n"
            f"Send your new command (e.g., <code>/l</code>, <code>/l2</code>) or /cancel.",
            parse_mode=ParseMode.HTML,
        )


@app.on_callback_query(filters.regex(r"^(langs|lgm_r)$"))
async def langs_menu_cb(client, cq):
    force = cq.data == "lgm_r"
    user_id = cq.from_user.id if cq.from_user else 0
    try:
        if force:
            await get_menu(True)
        await cq.message.edit_text(
            lang_selector_text(user_id),
            reply_markup=build_lang_selector_keyboard(user_id),
            parse_mode=ParseMode.HTML,
        )
        await cq.answer("🔄 Posts Refreshed!" if force else "🌐 Select a language")
    except MessageNotModified:
        await cq.answer()
    except Exception as e:
        await cq.answer(f"Error: {str(e)[:150]}", show_alert=True)


@app.on_callback_query(filters.regex(r"^sq:[0-9a-f]+:\d+$"))
async def search_page_cb(client, cq):
    _, qkey, p_str = cq.data.split(":")
    page = int(p_str)
    data = SEARCH_STORE.get(qkey)
    if not data:
        await cq.answer("Search session expired. Please type the movie name again.", show_alert=True)
        return
    try:
        await cq.message.edit_text(
            search_menu_text(data["query"], data["items"], page),
            reply_markup=build_search_keyboard(data["items"], page, qkey),
            parse_mode=ParseMode.HTML,
        )
        await cq.answer()
    except MessageNotModified:
        await cq.answer()


@app.on_callback_query(filters.regex(r"^(lgm:[a-z]+:\d+|p:\d+|r(?::[a-z]+)?)$"))
async def page_cb(client, cq):
    data = cq.data
    force = False
    lang = "all"
    page = 0
    user_id = cq.from_user.id if cq.from_user else 0

    if data.startswith("lgm:"):
        _, lang, p_str = data.split(":")
        page = int(p_str)
    elif data.startswith("p:"):
        page = int(data.split(":")[1])
        lang = get_user_lang(user_id) or "all"
    elif data.startswith("r"):
        force = True
        parts = data.split(":")
        lang = parts[1] if len(parts) > 1 else (get_user_lang(user_id) or "all")

    if user_id and lang in LANG_CONFIG:
        set_user_lang(user_id, lang)

    lang_label, _ = LANG_CONFIG.get(lang, ("Selected", None))
    await cq.answer(f"⏳ Loading {lang_label} movies..." if page == 0 else None)

    try:
        filtered = await get_lang_items(lang, force=force)
        if not filtered:
            await cq.answer(f"No posts found for {lang_label} right now!", show_alert=True)
            return
        await cq.message.edit_text(
            menu_text(filtered, page, lang=lang),
            reply_markup=build_keyboard(filtered, page, lang=lang),
            parse_mode=ParseMode.HTML,
        )
    except MessageNotModified:
        pass
    except Exception as e:
        await cq.answer(f"Error: {str(e)[:150]}", show_alert=True)


@app.on_callback_query(filters.regex(r"^t:\d+$"))
async def topic_cb(client, cq):
    global SCRAPE_SEM
    if SCRAPE_SEM is None:
        SCRAPE_SEM = asyncio.Semaphore(2)

    tid = cq.data.split(":")[1]
    if tid not in TOPIC_MAP:
        try:
            await get_menu(True)
        except Exception:
            pass
    if tid not in TOPIC_MAP:
        await cq.answer("Menu expired. Please tap Search 🔍 again.", show_alert=True)
        return

    _, url = TOPIC_MAP[tid]
    await cq.answer("🔍 Scanning direct links...")
    chat_id = cq.message.chat.id
    status = await client.send_message(
        chat_id,
        "⏳ <b>Extracting Direct Download links...</b>",
        parse_mode=ParseMode.HTML,
    )
    try:
        async with SCRAPE_SEM:
            title, entries = await asyncio.to_thread(scrape_topic, url)

        if not entries:
            await status.edit_text(
                f"❌ <b>{html.escape(title[:150])}</b>\nNo direct download links found in this post.",
                parse_mode=ParseMode.HTML,
            )
            return

        header = (
            f"🎬 <b>{html.escape(title[:300])}</b>\n"
            f"🌐 <a href='{html.escape(url, quote=True)}'>Original Post</a>\n"
            f"📂 Total <b>{len(entries)}</b> Direct Files\n\n"
            f"👇 Tap <b>Watch / Download</b> for Auto-Renamed 24h links\n"
            f"<b>Powered By ✨ {BOT_TAG}</b>"
        )
        await client.send_message(
            chat_id,
            header,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
            reply_markup=MAIN_REPLY_KB,
        )

        post_key = secrets.token_hex(4)
        post_keys = []
        POST_STORE[post_key] = {"title": title, "keys": post_keys}
        while len(POST_STORE) > POST_STORE_MAX:
            POST_STORE.popitem(last=False)

        for idx, entry in enumerate(entries, 1):
            k = await send_entry(client, chat_id, idx, entry, post_key)
            post_keys.append(k)
            await asyncio.sleep(0.4)

        await status.delete()

        if ENABLE_PREFETCH and post_keys:
            asyncio.create_task(prefetch_post_keys(list(post_keys)))

    except Exception as e:
        log.exception("topic error")
        await status.edit_text(
            f"🛑 <b>Error:</b> <code>{html.escape(str(e)[:300])}</code>",
            parse_mode=ParseMode.HTML,
        )


@app.on_callback_query(filters.regex(r"^d:[0-9a-f]+$"))
async def direct_cb(client, cq):
    key = cq.data.split(":")[1]
    entry = ENTRY_STORE.get(key)
    if not entry or not entry.get("direct"):
        await cq.answer("This button has expired. Please select the movie again.", show_alert=True)
        return

    link = entry["direct"]
    title = entry["title"]
    chat_id = cq.message.chat.id
    reply_to = cq.message.id
    user_id = cq.from_user.id if cq.from_user else 0

    cached = DIRECT_CACHE.get(key)
    is_cached = bool(cached and time.time() - cached[0] < DIRECT_TTL)

    status = None
    if is_shortener(link) and not is_cached:
        await cq.answer("🔓 Bypassing & renaming...")
        status = await client.send_message(
            chat_id,
            "⏳ <b>Bypassing short link &amp; creating Auto-Renamed link...</b>",
            parse_mode=ParseMode.HTML,
            reply_to_message_id=reply_to,
        )
    else:
        await cq.answer("⚡ Generating Auto-Renamed link...")

    res = await resolve_direct(key)
    if res.get("success"):
        clean_name = pick_best_filename(title, res.get("file_name", ""), user_id)
        file_size = res.get("file_size") or format_size_bytes(parse_size_text(title))
        watch_url, download_url = build_worker_links(res["direct_url"], clean_name)
        text, kb = build_renamed_link_message(title, clean_name, file_size, watch_url, download_url)

        if status:
            try:
                await status.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)
                return
            except MessageNotModified:
                return
            except Exception:
                await status.edit_text(
                    text + f"\n\n<code>{html.escape(watch_url)}</code>",
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                )
                return
        try:
            await client.send_message(
                chat_id,
                text,
                parse_mode=ParseMode.HTML,
                reply_to_message_id=reply_to,
                reply_markup=kb,
                disable_web_page_preview=True,
            )
        except Exception:
            await safe_send(client, chat_id, text + f"\n\n<code>{html.escape(watch_url)}</code>", reply_to_message_id=reply_to)
    else:
        err_lines = (res.get("error") or "Unknown error").splitlines()
        err = err_lines[0][:200] if err_lines else "Unknown error"
        text = (
            f"❌ <b>Bypass Failed</b>\n"
            f"<code>{html.escape(err)}</code>\n\n"
            f"👇 You can open the original link directly below"
        )
        fb_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔗 Open Short Link", url=link)]])
        if status:
            try:
                await status.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=fb_kb, disable_web_page_preview=True)
                return
            except Exception:
                await status.edit_text(text + f"\n\n<code>{html.escape(link)}</code>", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
                return
        await safe_send(client, chat_id, text, reply_to_message_id=reply_to, reply_markup=fb_kb)


# ---------- LEECH: Single Link ----------
@app.on_callback_query(filters.regex(r"^ls:[0-9a-f]+$"))
async def leech_single_cb(client, cq):
    key = cq.data.split(":")[1]
    entry = ENTRY_STORE.get(key)
    if not entry or not entry.get("direct"):
        await cq.answer("This button has expired. Please select the movie again.", show_alert=True)
        return

    chat_id = cq.message.chat.id
    reply_to = cq.message.id
    user_id = cq.from_user.id if cq.from_user else 0
    title = entry["title"]
    link = entry["direct"]

    await cq.answer("🚀 Preparing Leech command...")

    status = None
    cached = DIRECT_CACHE.get(key)
    needs_bypass = is_shortener(link) and not (cached and time.time() - cached[0] < DIRECT_TTL)
    if needs_bypass:
        status = await client.send_message(
            chat_id,
            "⏳ <b>Bypassing short link... Please wait!</b>",
            parse_mode=ParseMode.HTML,
            reply_to_message_id=reply_to,
        )

    res = await resolve_direct(key)
    if res.get("success"):
        size = int(res.get("size_bytes") or 0) or parse_size_text(title)
        include_cmd = not (size and size >= LEECH_SIZE_LIMIT)
        cmd = build_leech_line(res["direct_url"], title, include_cmd=include_cmd, user_id=user_id)
        text = f"<code>{html.escape(cmd)}</code>"
    else:
        err = (res.get("error") or "Unknown error").splitlines()[0][:200]
        size = parse_size_text(title)
        include_cmd = not (size and size >= LEECH_SIZE_LIMIT)
        cmd = build_leech_line(link, title, include_cmd=include_cmd, user_id=user_id)
        text = (
            f"⚠️ <b>Bypass failed — command with short link:</b>\n"
            f"<code>{html.escape(err)}</code>\n\n"
            f"<code>{html.escape(cmd)}</code>"
        )

    if status:
        try:
            await status.edit_text(text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
            return
        except Exception:
            pass
    await safe_send(client, chat_id, text, reply_to_message_id=reply_to)


# ---------- LEECH: < 4GB Bulk ----------
@app.on_callback_query(filters.regex(r"^lb:[0-9a-f]+$"))
async def leech_small_cb(client, cq):
    post_key = cq.data.split(":")[1]
    post = POST_STORE.get(post_key)
    if not post or not post["keys"]:
        await cq.answer("This button has expired. Please select the movie again.", show_alert=True)
        return
    busy = ("lb", post_key)
    if busy in POST_BUSY:
        await cq.answer("⏳ Already processing this post...", show_alert=False)
        return

    candidate_keys = prefilter_keys(post["keys"], mode="small")
    if not candidate_keys:
        await cq.answer("ℹ️ No files under 4GB found in this post!", show_alert=True)
        return

    chat_id = cq.message.chat.id
    reply_to = cq.message.id
    user_id = cq.from_user.id if cq.from_user else 0
    await cq.answer(f"📦 Preparing {len(candidate_keys)} (< 4GB) links...")
    POST_BUSY.add(busy)
    status = await client.send_message(
        chat_id,
        f"⏳ <b>Preparing {len(candidate_keys)} (&lt; 4GB) links...</b> <code>0/{len(candidate_keys)}</code>",
        parse_mode=ParseMode.HTML,
        reply_to_message_id=reply_to,
    )

    async def progress(done, total):
        try:
            await status.edit_text(
                f"🔓 <b>Bypassing / Preparing links (&lt; 4GB)...</b> <code>{done}/{total}</code>",
                parse_mode=ParseMode.HTML,
            )
        except MessageNotModified:
            pass

    try:
        items = await resolve_post(candidate_keys, progress)
        small = [r for r in items if r["ok"] and r["size"] < LEECH_SIZE_LIMIT]
        failed = [r for r in items if not r["ok"]]

        if not small:
            msg = "ℹ️ <b>No files under 4GB found in this post.</b>"
            if failed:
                msg += f"\n⚠️ {len(failed)} link(s) failed to bypass."
            await status.edit_text(msg, parse_mode=ParseMode.HTML)
            return

        for r in small:
            line = build_leech_line(r["url"], r["title"], include_cmd=True, user_id=user_id)
            await safe_send(client, chat_id, f"<code>{html.escape(line)}</code>")
            await asyncio.sleep(0.4)

        if failed:
            lines = [f"⚠️ <b>Bypass Failed ({len(failed)}):</b>"]
            for r in failed:
                lines.append(f"• {html.escape(r['title'][:120])}\n<code>{html.escape(r['short'])}</code>")
            for msg in pack_texts(lines):
                await safe_send(client, chat_id, msg)

        await status.delete()
    except Exception as e:
        log.exception("leech_small_cb error")
        try:
            await status.edit_text(f"🛑 <b>Error:</b> <code>{html.escape(str(e)[:300])}</code>", parse_mode=ParseMode.HTML)
        except Exception:
            pass
    finally:
        POST_BUSY.discard(busy)


# ---------- MIRROR: > 4GB ----------
@app.on_callback_query(filters.regex(r"^lg:[0-9a-f]+$"))
async def leech_large_cb(client, cq):
    post_key = cq.data.split(":")[1]
    post = POST_STORE.get(post_key)
    if not post or not post["keys"]:
        await cq.answer("This button has expired. Please select the movie again.", show_alert=True)
        return
    busy = ("lg", post_key)
    if busy in POST_BUSY:
        await cq.answer("⏳ Already processing this post...", show_alert=False)
        return

    candidate_keys = prefilter_keys(post["keys"], mode="large")
    if not candidate_keys:
        await cq.answer("ℹ️ No files over 4GB found in this post!", show_alert=True)
        return

    chat_id = cq.message.chat.id
    reply_to = cq.message.id
    user_id = cq.from_user.id if cq.from_user else 0
    await cq.answer(f"☁️ Preparing {len(candidate_keys)} (> 4GB) links...")
    POST_BUSY.add(busy)
    status = await client.send_message(
        chat_id,
        f"⏳ <b>Preparing {len(candidate_keys)} (&gt; 4GB) links...</b> <code>0/{len(candidate_keys)}</code>",
        parse_mode=ParseMode.HTML,
        reply_to_message_id=reply_to,
    )

    async def progress(done, total):
        try:
            await status.edit_text(
                f"🔓 <b>Bypassing / Preparing links (&gt; 4GB)...</b> <code>{done}/{total}</code>",
                parse_mode=ParseMode.HTML,
            )
        except MessageNotModified:
            pass

    try:
        items = await resolve_post(candidate_keys, progress)
        large = [r for r in items if r["ok"] and r["size"] >= LEECH_SIZE_LIMIT]
        failed = [r for r in items if not r["ok"]]

        if not large:
            msg = "ℹ️ <b>No files over 4GB found in this post.</b>"
            if failed:
                msg += f"\n⚠️ {len(failed)} link(s) failed to bypass."
            await status.edit_text(msg, parse_mode=ParseMode.HTML)
            return

        for r in large:
            line = build_leech_line(r["url"], r["title"], include_cmd=False, user_id=user_id)
            await safe_send(client, chat_id, f"<code>{html.escape(line)}</code>")
            await asyncio.sleep(0.5)

        if failed:
            lines = [f"⚠️ <b>Bypass Failed ({len(failed)}):</b>"]
            for r in failed:
                lines.append(f"• {html.escape(r['title'][:120])}\n<code>{html.escape(r['short'])}</code>")
            for msg in pack_texts(lines):
                await safe_send(client, chat_id, msg)

        await status.delete()
    except Exception as e:
        log.exception("leech_large_cb error")
        try:
            await status.edit_text(f"🛑 <b>Error:</b> <code>{html.escape(str(e)[:300])}</code>", parse_mode=ParseMode.HTML)
        except Exception:
            pass
    finally:
        POST_BUSY.discard(busy)


# ================= BUILT-IN PLAYER WEB SERVER (/watch + /health) =================
_player_ui_cache: dict = {"mtime": None, "html": None}


def load_player_ui_script() -> str | None:
    try:
        mtime = os.path.getmtime(PLAYER_UI_PATH)
    except OSError:
        return None
    if _player_ui_cache["mtime"] != mtime:
        try:
            with open(PLAYER_UI_PATH, "r", encoding="utf-8") as f:
                code = f.read()
        except OSError:
            return None
        code = code.replace("</script", "<\\/script")
        _player_ui_cache["mtime"] = mtime
        _player_ui_cache["html"] = "<script>\n" + code + "\n</script>"
    return _player_ui_cache["html"]


def inject_player_ui(rendered: str) -> str:
    if PLAYER_UI_MARKER not in rendered:
        return rendered
    script = load_player_ui_script()
    if script is None:
        log.warning("player-ui.js not found next to bot.py — built-in player will be used")
        return rendered
    return rendered.replace(PLAYER_UI_MARKER, script, 1)


async def watch_handler(request: web.Request) -> web.Response:
    token = request.match_info.get("id", "")
    if not token:
        return web.Response(status=400, text="Missing token")

    filename = strip_apostrophes(request.query.get("name", DEFAULT_FALLBACK_FILENAME)) or DEFAULT_FALLBACK_FILENAME
    name_path = q(filename)

    try:
        with open(DL_HTML_PATH, "r", encoding="utf-8") as f:
            template = f.read()
    except FileNotFoundError:
        return web.Response(status=500, text="dl.html not found on server")

    stream_url = f"{WORKER_BASE_URL}/stream/{token}/{name_path}"
    download_url = f"{stream_url}?dl=1"

    try:
        rendered = template % (
            html.escape(filename),
            html.escape(filename),
            html.escape(stream_url),
            html.escape(download_url),
            "Download",
        )
    except TypeError as e:
        return web.Response(status=500, text=f"Template formatting error: {e}")

    rendered = inject_player_ui(rendered)
    return web.Response(
        text=rendered,
        content_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


async def health_handler(request: web.Request) -> web.Response:
    return web.Response(text="TRM_BOTS Master OK")


async def start_web_server() -> web.AppRunner:
    web_app = web.Application()
    web_app.router.add_get("/", health_handler)
    web_app.router.add_get("/health", health_handler)
    web_app.router.add_get("/watch/{id}", watch_handler)

    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    log.info("🌐 Player & Health server running on port %s", PORT)
    return runner


async def keepalive_loop():
    if not RENDER_APP_BASE_URL:
        return
    await asyncio.sleep(20)
    url = f"{RENDER_APP_BASE_URL}/health"
    async with aiohttp.ClientSession() as session:
        while True:
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    log.info("[KEEPALIVE] %s -> %s", url, resp.status)
            except Exception as e:
                log.warning("[KEEPALIVE] ping failed: %s", e)
            await asyncio.sleep(600)


# ================= MAIN =================
async def main():
    global SCRAPE_SEM, BYPASS_SEM
    SCRAPE_SEM = asyncio.Semaphore(2)
    BYPASS_SEM = asyncio.Semaphore(BYPASS_CONCURRENCY)

    runner = await start_web_server()
    keepalive_task = asyncio.create_task(keepalive_loop())

    await app.start()
    log.info("🚀 TRM_BOTS Unified Master Bot started (Step 1 — DM Mode + 24h Stateless Worker)")
    try:
        await idle()
    finally:
        keepalive_task.cancel()
        await app.stop()
        await runner.cleanup()


if __name__ == "__main__":
    LOOP.run_until_complete(main())
