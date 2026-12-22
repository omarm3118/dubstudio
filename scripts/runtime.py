"""Build the self-contained runtime that ships inside the installer: Python with packages, FFmpeg and llama.cpp.
Usage: python scripts/runtime.py <output folder>     Runs on Windows x64 and on Apple Silicon Macs."""
import io, os, platform, shutil, subprocess, sys, tarfile, urllib.request, zipfile
from pathlib import Path

WIN = os.name == "nt"
PY = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-{}-install_only_stripped.tar.gz".format(
    "x86_64-pc-windows-msvc" if WIN else "aarch64-apple-darwin")
LLAMA = "b13628"
MAC_FF = "https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/{}.zip"
WIN_FF = "https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip"
ROOT = Path(__file__).resolve().parent.parent


def get(url):
    print("get", url, flush=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "DubStudio-build"}), timeout=120) as r:
        return io.BytesIO(r.read())


def main(out: Path):
    if not WIN and platform.machine() != "arm64":
        sys.exit("DubStudio for Mac is built on, and for, Apple Silicon.")
    out.mkdir(parents=True, exist_ok=True)
    exe = out / "python" / ("python.exe" if WIN else "bin/python3")
    if not exe.exists():
        tarfile.open(fileobj=get(PY)).extractall(out, filter="tar")
    env = {**os.environ, "PYTHONNOUSERSITE": "1"}  # nothing may be borrowed from the build machine
    env.pop("PYTHONPATH", None)
    subprocess.run([str(exe), "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check", "-r", str(ROOT / "engine/requirements.txt")], check=True, env=env)
    subprocess.run([str(exe), "-m", "pip", "check"], check=True, env=env)
    ff = out / "ffmpeg"
    ff.mkdir(exist_ok=True)
    if WIN and not (ff / "ffmpeg.exe").exists():
        z = zipfile.ZipFile(get(WIN_FF))
        for n in z.namelist():
            if n.endswith(("bin/ffmpeg.exe", "bin/ffprobe.exe", "LICENSE")):
                (ff / Path(n).name).write_bytes(z.read(n))
    if not WIN and not (ff / "ffmpeg").exists():
        for t in ("ffmpeg", "ffprobe"):
            z = zipfile.ZipFile(get(MAC_FF.format(t)))
            (ff / t).write_bytes(z.read(next(n for n in z.namelist() if Path(n).name == t)))
            (ff / t).chmod(0o755)
    la = out / "llama"
    if not (la / ("llama-server.exe" if WIN else "llama-server")).exists():
        name = f"llama-{LLAMA}-bin-" + ("win-vulkan-x64.zip" if WIN else "macos-arm64.tar.gz")
        data, tmp = get(f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA}/{name}"), out / "llama-tmp"
        (zipfile.ZipFile(data).extractall(tmp) if WIN else tarfile.open(fileobj=data).extractall(tmp, filter="tar"))
        src = next(tmp.rglob("llama-server.exe" if WIN else "llama-server")).parent
        shutil.copytree(src, la, dirs_exist_ok=True, symlinks=True)
        shutil.rmtree(tmp)
    verify(out)


def verify(out: Path):
    x = ".exe" if WIN else ""
    f = subprocess.run([str(out / f"ffmpeg/ffmpeg{x}"), "-hide_banner", "-filters"], capture_output=True, text=True, check=True).stdout
    missing = [n for n in ("ass", "loudnorm", "sendcmd", "crop", "alimiter") if f" {n} " not in f]
    if missing:
        sys.exit(f"This FFmpeg build lacks: {missing}")
    if " rubberband " not in f:
        print("note: no rubberband filter, the engine will use atempo")
    subprocess.run([str(out / f"llama/llama-server{x}"), "--version"], check=True)
    code = "import faster_whisper, ctranslate2, onnxruntime, sherpa_onnx, yt_dlp, soundfile, soxr, tokenizers, PIL, num2words, uvicorn, starlette, psutil; print('python packages ready')"
    subprocess.run([str(out / ("python/python.exe" if WIN else "python/bin/python3")), "-c", code], check=True, env={**os.environ, "PYTHONNOUSERSITE": "1"})


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
