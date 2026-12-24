"""Hardware detection, recommendations and time estimates that improve with use."""
from __future__ import annotations
import functools, os, platform, shutil, subprocess
import psutil
from .config import APPLE_SILICON, DATA, IS_WIN, POPEN_FLAGS
from .db import db
from .config import now


@functools.lru_cache(1)
def hardware() -> dict:
    gpu, vram, cuda = None, 0.0, False
    smi = shutil.which("nvidia-smi") or (r"C:\Windows\System32\nvidia-smi.exe" if IS_WIN else None)
    try:
        r = subprocess.run([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10, **POPEN_FLAGS)
        if r.returncode == 0 and r.stdout.strip():
            n, m = r.stdout.strip().splitlines()[0].rsplit(",", 1)
            gpu, vram, cuda = n.strip(), round(float(m) / 1024, 1), True
    except (OSError, TypeError, ValueError, subprocess.TimeoutExpired):
        pass
    ram = round(psutil.virtual_memory().total / 2**30, 1)
    if APPLE_SILICON:
        gpu, vram = "Apple Silicon GPU", 0.0  # it shares the memory already counted in ram
    cpu = platform.processor()
    if IS_WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                cpu = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    elif platform.system() == "Darwin":
        cpu = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip() or cpu
    return {"cpu": cpu, "cores": psutil.cpu_count(logical=False) or os.cpu_count(), "ram": ram, "gpu": gpu, "vram": vram, "cuda": cuda,
            "apple": APPLE_SILICON, "os": platform.system(), "lipsync": (cuda and vram >= 6) or (APPLE_SILICON and ram >= 24),
            "tier": tier(ram, vram, APPLE_SILICON)}


def tier(ram, vram, apple) -> str:
    return "studio" if vram >= 8 or (apple and ram >= 31) else "balanced" if ram >= (15 if apple else 23) or vram >= 5 else "light"


def live() -> dict:
    d = shutil.disk_usage(DATA)
    m = psutil.virtual_memory()
    return {"disk_free": d.free, "disk_total": d.total, "ram_free": m.available, "ram_total": m.total, "cpu": psutil.cpu_percent()}


# Seconds of work per unit on a typical laptop. "audio" stages are per second of video; speech is per second spoken.
BASE = {"import": .02, "audio": .02, "separate": .18, "transcribe": .35, "speakers": .12, "analyze": .02, "translate": .25,
        "voices": .02, "speak": 3.0, "mix": .06, "render": .15, "narrate": .3, "shorts": .15}


def record(stage: str, model: str, units: float, seconds: float):
    if units > 0.5 and seconds > 0.05:
        db.x("INSERT INTO timings(stage,model,units,seconds,at) VALUES(?,?,?,?,?)", stage, model or "", units, seconds, now())


def rate(stage: str) -> float:
    """Seconds per unit, from this computer's last 12 runs when there are any."""
    r = db.one("SELECT SUM(units) u, SUM(seconds) s, COUNT(*) n FROM (SELECT * FROM timings WHERE stage=? ORDER BY id DESC LIMIT 12)", stage)
    if r and r["n"]:
        learned, w = r["s"] / r["u"], min(1, r["n"] / 3)
        return learned * w + BASE.get(stage, .1) * (1 - w)
    return BASE.get(stage, .1) * {"studio": .25, "balanced": .6, "light": 1}[hardware()["tier"]]


def estimate(duration: float, stages: list[str], langs: int, narrated=False) -> dict:
    total, parts = 0.0, {}
    for s in stages:
        n = langs if s in ("translate", "speak", "mix", "render") else 1
        key = "narrate" if s == "speak" and narrated else s
        units = duration * (0.75 if s == "speak" else 1)
        parts[s] = rate(key) * units * n
        total += parts[s]
    runs = db.one("SELECT COUNT(*) n FROM timings")["n"]
    return {"seconds": total, "stages": parts, "learned": runs >= 6,
            "bytes": int(duration * (192000 * 3 + 32000 + langs * (192000 + 48000) + langs * 900_000))}
