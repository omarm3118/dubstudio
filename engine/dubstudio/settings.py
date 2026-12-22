"""Global settings with defaults. Projects store only what they override."""
from __future__ import annotations
import copy
from .db import db

DEFAULTS = {
    "targets": ["ar"],
    "source_lang": "auto",
    "review": False,                 # stop after translation so the user can check it
    "asr": {"model": "auto", "vocabulary": ""},
    "speakers": {"count": 0, "sensitivity": 0.5},
    "translation": {"model": "auto", "tone": "natural", "style": "", "fit": True, "provider": "builtin", "ollama_model": ""},
    "voice": {"mode": "clone", "engine": "chatterbox", "quality": "balanced", "narrator": "F1", "expression": 0.5,
              "steadiness": 0.5, "speed": 1.0, "disclosure": True},
    "audio": {"separate": True, "separator": "spleeter", "background": 0.0, "dialogue": 0.0, "duck": 4.0,
              "denoise": False, "loudness": -16.0, "max_speed": 1.25, "borrow": 0.6, "original": -60.0},
    "subtitles": {"enabled": False, "burn": False, "lang": "target", "font": "Rubik", "size": 48, "color": "#FFFFFF",
                  "outline": "#000000", "outline_width": 3, "box": False, "box_color": "#0E0E10", "box_opacity": 0.8,
                  "bold": True, "italic": False, "position": 0.88, "max_chars": 42, "lines": 2, "highlight": False,
                  "highlight_color": "#FFBE1A", "style": "classic"},
    "lipsync": {"enabled": False, "quality": "balanced", "strength": 1.0, "authorized": False},
    "export": {"resolution": "source", "codec": "h264", "quality": "high", "container": "mp4", "aspect": "source",
               "audio_format": "mp3", "fps": "source", "folder": ""},
    "performance": {"accel": "auto", "threads": 0, "keep_models": True, "memory_limit": 0, "parallel_exports": 1},
    "schedule": {"night_start": "23:00"},
    "ui": {"language": "en", "motion": True, "contrast": False, "scale": 1.0, "sounds": False},
    "shortcuts": {},
}


def merge(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def global_settings() -> dict:
    return merge(DEFAULTS, db.get("settings", {}))


def update_global(patch: dict) -> dict:
    db.set("settings", merge(db.get("settings", {}), patch))
    return global_settings()


def effective(doc: dict) -> dict:
    return merge(global_settings(), doc.get("settings", {}))
