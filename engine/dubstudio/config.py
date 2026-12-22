"""Paths, constants and small helpers shared by every engine module."""
from __future__ import annotations
import hashlib, json, os, platform, shutil, sys, time, uuid
from pathlib import Path

IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
APPLE_SILICON = IS_MAC and platform.machine() == "arm64"
EXE = ".exe" if IS_WIN else ""


def _default_data() -> Path:
    if IS_WIN:
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DubStudio"
    if IS_MAC:
        return Path.home() / "Library" / "Application Support" / "DubStudio"
    return Path.home() / ".dubstudio"


DATA = Path(os.environ.get("DUBSTUDIO_DATA") or _default_data()).resolve()
RUNTIME = Path(os.environ.get("DUBSTUDIO_RUNTIME") or Path(__file__).resolve().parents[2] / "runtime").resolve()
FONTS = Path(os.environ.get("DUBSTUDIO_FONTS") or Path(__file__).resolve().parents[1] / "fonts").resolve()
MODELS = DATA / "models"
PROJECTS = DATA / "projects"
VOICES = DATA / "voices"
PACKS = DATA / "packs"
TMP = DATA / "tmp"
LOGS = DATA / "logs"

for _d in (DATA, MODELS, PROJECTS, VOICES, PACKS, TMP, LOGS):
    _d.mkdir(parents=True, exist_ok=True)

# A newer downloader installed from Settings wins over the bundled one.
if (PACKS / "ytdlp").is_dir():
    sys.path.insert(0, str(PACKS / "ytdlp"))

FFMPEG = str(RUNTIME / "ffmpeg" / f"ffmpeg{EXE}")
FFPROBE = str(RUNTIME / "ffmpeg" / f"ffprobe{EXE}")
LLAMA = str(RUNTIME / "llama" / f"llama-server{EXE}")

# Children must never flash a console window on Windows.
POPEN_FLAGS = {"creationflags": 0x08000000} if IS_WIN else {}

# code -> (English name, native name, rtl, characters spoken per second)
LANGS: dict[str, tuple[str, str, bool, float]] = {
    "en": ("English", "English", False, 15.0), "ar": ("Arabic", "العربية", True, 12.5),
    "es": ("Spanish", "Español", False, 16.5), "fr": ("French", "Français", False, 15.5),
    "de": ("German", "Deutsch", False, 14.5), "it": ("Italian", "Italiano", False, 15.5),
    "pt": ("Portuguese", "Português", False, 15.5), "nl": ("Dutch", "Nederlands", False, 14.5),
    "tr": ("Turkish", "Türkçe", False, 14.0), "ru": ("Russian", "Русский", False, 14.0),
    "pl": ("Polish", "Polski", False, 14.0), "uk": ("Ukrainian", "Українська", False, 14.0),
    "hi": ("Hindi", "हिन्दी", False, 13.0), "ja": ("Japanese", "日本語", False, 7.5),
    "ko": ("Korean", "한국어", False, 7.0), "zh": ("Chinese", "中文", False, 5.0),
    "sv": ("Swedish", "Svenska", False, 14.5), "da": ("Danish", "Dansk", False, 14.5),
    "no": ("Norwegian", "Norsk", False, 14.5), "fi": ("Finnish", "Suomi", False, 14.0),
    "el": ("Greek", "Ελληνικά", False, 14.0), "he": ("Hebrew", "עברית", True, 12.0),
    "cs": ("Czech", "Čeština", False, 13.5), "ro": ("Romanian", "Română", False, 14.5),
    "hu": ("Hungarian", "Magyar", False, 13.5), "bg": ("Bulgarian", "Български", False, 14.0),
    "id": ("Indonesian", "Bahasa Indonesia", False, 15.0), "vi": ("Vietnamese", "Tiếng Việt", False, 14.0),
    "ms": ("Malay", "Bahasa Melayu", False, 15.0), "sw": ("Swahili", "Kiswahili", False, 13.5),
    "hr": ("Croatian", "Hrvatski", False, 14.0), "sk": ("Slovak", "Slovenčina", False, 13.5),
}
# Languages each speech engine can speak.
CLONE_LANGS = {"ar", "da", "de", "el", "en", "es", "fi", "fr", "he", "hi", "it", "ja", "ko", "ms",
               "nl", "no", "pl", "pt", "ru", "sv", "sw", "tr", "zh"}
NARRATOR_LANGS = {"en", "ko", "ja", "ar", "bg", "cs", "da", "de", "el", "es", "et", "fi", "fr", "hi",
                  "hr", "hu", "id", "it", "lt", "lv", "nl", "pl", "pt", "ro", "ru", "sk", "sl", "sv",
                  "tr", "uk", "vi"}


def lang_name(code: str) -> str:
    return LANGS.get(code, (code,))[0]


def is_rtl(code: str) -> bool:
    return LANGS.get(code, ("", "", False))[2]


def cps(code: str) -> float:
    return LANGS.get(code, ("", "", False, 14.0))[3]


def uid(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:12]


def now() -> float:
    return time.time()


def digest(*parts) -> str:
    """Stable content hash used as the cache key of every processing step."""
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, ensure_ascii=False, default=str).encode())
        h.update(b"\0")
    return h.hexdigest()[:20]


def file_sig(path) -> list:
    st = os.stat(path)
    return [st.st_size, int(st.st_mtime)]


def replace(src, dst) -> None:
    """Atomic rename, with a copy fallback for folders whose filesystem filter blocks renames."""
    try:
        os.replace(src, dst)
    except OSError:
        shutil.copyfile(src, dst)
        os.remove(src)


def write_json(path: Path, data) -> None:
    """Write to a temporary file first, so a crash cannot leave a half-written entry behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    replace(tmp, path)


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
