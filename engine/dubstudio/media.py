"""Everything that touches FFmpeg."""
from __future__ import annotations
import json, re, subprocess, threading, uuid
from pathlib import Path
from .config import FFMPEG, FFPROBE, FONTS, POPEN_FLAGS, replace


class MediaError(RuntimeError):
    pass


def probe(path) -> dict:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
                       capture_output=True, encoding="utf-8", errors="replace", **POPEN_FLAGS)
    if r.returncode:
        raise MediaError("This file could not be read. It may be damaged or not a video or audio file.")
    d = json.loads(r.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    out = {"duration": float(d["format"].get("duration") or 0), "size": int(d["format"].get("size") or 0),
           "video": bool(v), "audio": bool(a), "acodec": a and a["codec_name"]}
    if v:
        n, m = (v.get("avg_frame_rate") or "0/1").split("/")
        fps = float(n) / float(m) if float(m) else 0
        rot = next((abs(int(x["rotation"])) for x in v.get("side_data_list", []) if "rotation" in x), 0)
        w, h = v["width"], v["height"]
        if rot in (90, 270):
            w, h = h, w
        out.update(width=w, height=h, fps=round(fps or 25, 3), vcodec=v["codec_name"])
    return out


def run(args, progress=None, duration=0.0, check=None):
    """Run FFmpeg with progress, cancellation and a readable error."""
    cmd = [FFMPEG, "-y", "-hide_banner", "-nostdin", "-loglevel", "error", "-progress", "pipe:1", *map(str, args)]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace", **POPEN_FLAGS)
    err: list[str] = []
    t = threading.Thread(target=lambda: err.extend(p.stderr), daemon=True)
    t.start()
    try:
        for line in p.stdout:
            if check:
                check()
            if progress and duration and line.startswith("out_time_us="):
                v = line.split("=")[1].strip()
                if v.lstrip("-").isdigit():
                    progress(max(0.0, min(1.0, int(v) / 1e6 / duration)))
        p.wait()
    except BaseException:
        p.kill()
        p.wait()
        raise
    t.join(2)
    if p.returncode:
        raise MediaError("Media processing failed: " + ("".join(err).strip()[-500:] or f"code {p.returncode}"))


def to_file(args, out, **kw):
    """Render to a temporary name and rename, so an interrupted render is never mistaken for a finished one.
    The name is unique, because two tasks may render the same file at once."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f"{out.stem}.{uuid.uuid4().hex[:6]}.part{out.suffix}")
    try:
        run([*args, part], **kw)
        replace(part, out)
    finally:
        part.unlink(missing_ok=True)
    return out


_enc: dict = {}


def encoder(codec: str, accel: str) -> str:
    """Pick a hardware encoder that really works on this computer, otherwise software."""
    soft = {"h264": "libx264", "hevc": "libx265", "av1": "libaom-av1"}[codec]
    if accel == "cpu":
        return soft
    if codec not in _enc:
        _enc[codec] = soft
        for hw in (f"{codec}_videotoolbox", f"{codec}_nvenc", f"{codec}_qsv", f"{codec}_amf"):
            r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=640x360:d=0.2",
                                "-pix_fmt", "yuv420p", "-c:v", hw, "-f", "null", "-"], capture_output=True, **POPEN_FLAGS)
            if r.returncode == 0:
                _enc[codec] = hw
                break
    return _enc[codec]


def video_args(codec, quality, accel) -> list[str]:
    e = encoder(codec, accel)
    q = {"draft": 30, "standard": 25, "high": 20, "max": 16}[quality]
    if codec != "h264":
        q += 4
    if e.endswith("nvenc"):
        return ["-c:v", e, "-preset", "p5", "-rc", "vbr", "-cq", q, "-b:v", 0, "-pix_fmt", "yuv420p"]
    if e.endswith("qsv"):
        return ["-c:v", e, "-global_quality", q, "-pix_fmt", "nv12"]
    if e.endswith("videotoolbox"):
        return ["-c:v", e, "-q:v", {"draft": 45, "standard": 55, "high": 65, "max": 80}[quality], "-pix_fmt", "yuv420p"]
    if e.endswith("amf"):
        return ["-c:v", e, "-rc", "cqp", "-qp_i", q, "-qp_p", q, "-pix_fmt", "yuv420p"]
    if e == "libaom-av1":
        return ["-c:v", e, "-crf", q + 6, "-b:v", 0, "-cpu-used", 6, "-row-mt", 1, "-pix_fmt", "yuv420p"]
    return ["-c:v", e, "-crf", q, "-preset", "veryfast" if quality == "draft" else "medium", "-pix_fmt", "yuv420p"]


def filter_path(p) -> str:
    """Escape a path for use inside a filter graph (drive colons and quotes included)."""
    return str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,").replace("[", "\\[").replace("]", "\\]")


def ass_filter(ass) -> str:
    return f"ass=filename='{filter_path(ass)}':fontsdir='{filter_path(FONTS)}'"


def thumbnail(src, out, at):
    to_file(["-ss", max(0, at), "-i", src, "-frames:v", 1, "-vf", "scale=640:-2", "-q:v", 4], out)


def loudness(path) -> dict:
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-i", str(path), "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                       capture_output=True, encoding="utf-8", errors="replace", **POPEN_FLAGS)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    return json.loads(m.group(0)) if m else {}


_rubber = None


def stretch(src, out, factor):
    """Change speed without changing pitch."""
    global _rubber
    if _rubber is None:
        _rubber = " rubberband " in subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True, **POPEN_FLAGS).stdout
    f = f"rubberband=tempo={factor:.4f}:pitchq=quality:formant=preserved:channels=together" if _rubber else f"atempo={factor:.4f}"
    to_file(["-i", src, "-af", f, "-c:a", "pcm_s16le"], out)
