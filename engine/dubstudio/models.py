"""Model catalogue, resumable downloads, verification and repair."""
from __future__ import annotations
import json, shutil, subprocess, sys, tarfile, threading, time, urllib.error, urllib.request
from pathlib import Path
from .config import APPLE_SILICON, MODELS, PACKS, POPEN_FLAGS, DATA, LOGS, read_json, replace, write_json

HF = "https://huggingface.co"
SO = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
MB = 1_000_000


def _hf(repo, *files, base=""):
    return [(base + f, f"{HF}/{repo}/resolve/main/{f}") for f in files]


def _whisper(repo, vocab="vocabulary.txt", extra=()):
    return _hf(repo, "config.json", "tokenizer.json", vocab, *extra, "model.bin")


# role: what the pipeline asks for. tier: 1 light, 2 balanced, 3 best.
CATALOG = {
    "whisper-base": dict(role="asr", tier=0, name="Whisper Base", size=148, ram=2, license="MIT", files=_whisper("Systran/faster-whisper-base"),
                         note="Fastest. Good for clear English."),
    "whisper-small": dict(role="asr", tier=1, name="Whisper Small", size=486, ram=4, license="MIT", files=_whisper("Systran/faster-whisper-small"),
                          note="Fast and accurate for most languages."),
    "whisper-turbo": dict(role="asr", tier=2, name="Whisper Large v3 Turbo", size=1622, ram=8, license="MIT",
                          files=_whisper("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "vocabulary.json", ("preprocessor_config.json",)),
                          note="Near-best accuracy at several times the speed of Large."),
    "whisper-large": dict(role="asr", tier=3, name="Whisper Large v3", size=3091, ram=12, license="MIT",
                          files=_whisper("Systran/faster-whisper-large-v3", "vocabulary.json", ("preprocessor_config.json",)),
                          note="Best accuracy for accents and difficult audio."),
    "qwen35-2b": dict(role="llm", tier=1, name="Qwen 3.5 2B", size=1281, ram=4, license="Apache 2.0",
                      files=_hf("unsloth/Qwen3.5-2B-GGUF", "Qwen3.5-2B-Q4_K_M.gguf"), note="Quick translation on any computer."),
    "qwen35-4b": dict(role="llm", tier=2, name="Qwen 3.5 4B", size=2741, ram=8, license="Apache 2.0",
                      files=_hf("unsloth/Qwen3.5-4B-GGUF", "Qwen3.5-4B-Q4_K_M.gguf"), note="Clearly better phrasing and tone."),
    "gemma4-e4b": dict(role="llm", tier=3, name="Gemma 4 E4B", size=4977, ram=12, license="Apache 2.0",
                       files=_hf("unsloth/gemma-4-E4B-it-GGUF", "gemma-4-E4B-it-Q4_K_M.gguf"), note="Best local translation quality."),
    "chatterbox": dict(role="clone", tier=1, name="Chatterbox Multilingual", size=1551, ram=4, license="MIT",
                       files=_hf("onnx-community/chatterbox-multilingual-ONNX", "tokenizer.json", "Cangjie5_TC.json", "default_voice.wav",
                                 "onnx/speech_encoder.onnx", "onnx/speech_encoder.onnx_data", "onnx/embed_tokens.onnx",
                                 "onnx/embed_tokens.onnx_data", "onnx/language_model_q4.onnx", "onnx/language_model_q4.onnx_data",
                                 "onnx/conditional_decoder.onnx", "onnx/conditional_decoder.onnx_data"),
                       note="Clones a voice in 23 languages, including Arabic."),
    "supertonic3": dict(role="narrator", tier=1, name="Supertonic 3 narrators", size=400, ram=2, license="OpenRAIL-M",
                        files=_hf("Supertone/supertonic-3", *[f"onnx/{f}" for f in ("duration_predictor.onnx", "text_encoder.onnx",
                              "vector_estimator.onnx", "vocoder.onnx", "tts.json", "unicode_indexer.json")],
                              *[f"voice_styles/{g}{i}.json" for g in "FM" for i in range(1, 6)]),
                        note="Ten ready-made narrators in 31 languages.", terms="Listeners must be told that the speech is AI-generated."),
    "speakers": dict(role="speakers", tier=1, name="Speaker detection", size=33, ram=1, license="MIT and CC BY 4.0",
                     files=[("seg.tar.bz2", f"{SO}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"),
                            ("embedding.onnx", f"{SO}/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx")],
                     check=["sherpa-onnx-pyannote-segmentation-3-0/model.onnx", "embedding.onnx"], note="Tells voices apart. pyannote and WeSpeaker."),
    "spleeter": dict(role="separator", tier=1, name="Spleeter separation", size=35, ram=2, license="MIT",
                     files=[("spleeter.tar.bz2", f"{SO}/source-separation-models/sherpa-onnx-spleeter-2stems-fp16.tar.bz2")],
                     check=["sherpa-onnx-spleeter-2stems-fp16/vocals.fp16.onnx", "sherpa-onnx-spleeter-2stems-fp16/accompaniment.fp16.onnx"],
                     note="Fast split of speech from music and effects."),
    "uvr": dict(role="separator", tier=2, name="MDX-Net separation", size=67, ram=3, license="MIT",
                files=[("uvr.onnx", f"{SO}/source-separation-models/UVR-MDX-NET-Voc_FT.onnx")], note="Cleaner split. Several times slower."),
    "denoise": dict(role="denoise", tier=1, name="Noise reduction", size=1, ram=1, license="MIT",
                    files=[("gtcrn_simple.onnx", f"{SO}/speech-enhancement-models/gtcrn_simple.onnx")], note="Removes hiss, hum and room noise."),
    "faces": dict(role="faces", tier=1, name="Face tracking", size=1, ram=1, license="MIT",
                  files=[("yunet.onnx", "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx")],
                  note="Keeps the person speaking in frame for vertical clips."),
    "musetalk": dict(role="lipsync", tier=1, name="MuseTalk lip sync", size=1858, ram=12, license="MIT", optional=True,
                     files=_hf("DgDev91/MuseTalk-ONNX", *[f"{f}_fp16.onnx" for f in ("unet", "vae_encoder", "vae_decoder", "whisper_encoder", "positional_encoding", "face_parsing")]),
                     note="Re-animates the mouth to match the new speech. Needs a strong graphics card for practical speeds."),
    "whisper-mlx": dict(role="asr", tier=2, name="Whisper Turbo for Apple Silicon", size=1614, ram=8, license="MIT", apple=True,
                        files=_hf("mlx-community/whisper-large-v3-turbo", "config.json", "weights.safetensors"), pip=["mlx-whisper==0.4.3"],
                        note="Runs on the Mac's graphics cores."),
    "omnivoice": dict(role="clone", tier=3, name="OmniVoice", size=3267, ram=12, license="CC BY-NC 4.0 (non-commercial)", optional=True, noncommercial=True,
                      files=_hf("k2-fsa/OmniVoice", "config.json", "tokenizer.json", "tokenizer_config.json", "chat_template.jinja", "model.safetensors",
                                "audio_tokenizer/config.json", "audio_tokenizer/preprocessor_config.json", "audio_tokenizer/model.safetensors"),
                      pip=["omnivoice==0.2.1"], torch=True, note="Voice cloning in over 600 languages. Personal, non-commercial use only.",
                      terms="The model weights may not be used commercially."),
}
CATALOG = {k: v for k, v in CATALOG.items() if APPLE_SILICON or not v.get("apple")}
CORE = {"asr", "llm", "clone", "narrator", "speakers", "separator", "denoise", "faces"}
STATE: dict[str, dict] = {}
_threads: dict[str, threading.Thread] = {}


def path(mid: str) -> Path:
    return MODELS / mid


def installed(mid: str) -> bool:
    c, root = CATALOG[mid], path(mid)
    need = c.get("check") or [f for f, _ in c["files"]]
    sizes = read_json(root / "manifest.json", {})
    for f in need:
        p = root / f
        if not p.exists() or not p.stat().st_size or (f in sizes and sizes[f] != p.stat().st_size):
            return False
    return not c.get("pip") or (PACKS / mid / "ok").exists()


def for_role(role: str, prefer: str = "auto", ram_gb: float = 99) -> str | None:
    if prefer != "auto" and prefer in CATALOG and installed(prefer):
        return prefer
    have = [m for m, c in CATALOG.items() if c["role"] == role and installed(m) and not c.get("optional")]
    fit = [m for m in have if CATALOG[m]["ram"] <= ram_gb]
    return max(fit or have, key=lambda m: CATALOG[m]["tier"], default=None)


def recommended(ram_gb: float, vram_gb: float) -> list[str]:
    """The smallest set that covers every core feature at the best tier this computer runs comfortably."""
    asr = "whisper-mlx" if APPLE_SILICON and ram_gb >= 15 else "whisper-turbo" if ram_gb >= 24 or vram_gb >= 6 else "whisper-small" if ram_gb >= 7 else "whisper-base"
    llm = "gemma4-e4b" if ram_gb >= 30 or vram_gb >= 8 else "qwen35-4b" if ram_gb >= 15 or vram_gb >= 5 else "qwen35-2b"
    sep = "uvr" if vram_gb >= 6 or ram_gb >= 30 else "spleeter"
    return [asr, llm, "chatterbox", "supertonic3", "speakers", sep, "denoise", "faces"]


def _size(url) -> int:
    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD", headers={"User-Agent": "DubStudio"}), timeout=30) as r:
        return int(r.headers.get("Content-Length") or 0)


def _fetch(url, dest: Path, st: dict):
    """Resume from whatever is already on disk; retry through network drops."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    fails = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "DubStudio", **({"Range": f"bytes={have}-"} if have else {})})
            with urllib.request.urlopen(req, timeout=30) as r:
                if have and r.status != 206:
                    st["done"] -= have
                    have = 0
                total = have + int(r.headers.get("Content-Length") or 0)
                with open(part, "ab" if have else "wb") as f:
                    while chunk := r.read(1 << 18):
                        if st["status"] != "downloading":
                            return False
                        f.write(chunk)
                        st["done"] += len(chunk)
                        fails = 0
            if part.stat().st_size >= total:
                replace(part, dest)
                return True
        except urllib.error.HTTPError as e:
            if e.code == 416:
                replace(part, dest)
                return True
            fails += 1
            if fails > 5 or e.code in (401, 403, 404):
                raise RuntimeError(f"The download server answered with error {e.code}.") from e
        except OSError as e:
            fails += 1
            if fails > 8:
                raise RuntimeError("The connection keeps dropping. Your progress is saved, press Resume to continue.") from e
        time.sleep(min(20, 1.5 ** fails))


def _pip(mid, c, st):
    st["detail"] = "Installing engine"
    target = PACKS / mid
    args = [sys.executable, "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check", "--target", str(target), "--upgrade"]
    if c.get("torch"):
        from .hw import hardware
        if hardware()["cuda"]:
            args += ["--extra-index-url", "https://download.pytorch.org/whl/cu128"]
    with open(LOGS / f"pack-{mid}.log", "w", encoding="utf-8") as log:
        r = subprocess.run([*args, *c["pip"]], stdout=log, stderr=log, **POPEN_FLAGS)
    if r.returncode:
        raise RuntimeError("The optional engine could not be installed. Details are in the logs folder.")
    (target / "ok").write_text("ok")


def _run(mid):
    c, root, st = CATALOG[mid], path(mid), STATE[mid]
    try:
        man = read_json(root / "manifest.json", {})
        todo = []
        for f, url in c["files"]:
            gone = f.endswith(".tar.bz2") and all((root / x).exists() for x in c.get("check", []) if "/" in x)
            p = root / f
            if gone or (p.exists() and man.get(f) == p.stat().st_size):
                continue
            size = _size(url)
            if p.exists() and p.stat().st_size == size:
                man[f] = size
                continue
            p.unlink(missing_ok=True)
            todo.append((f, url, size))
        st["total"] = sum(s for *_, s in todo)
        st["done"] = sum((root / (f + ".part")).stat().st_size for f, *_ in todo if (root / (f + ".part")).exists())
        free = shutil.disk_usage(DATA).free
        if st["total"] - st["done"] + 500 * MB > free:
            raise RuntimeError(f"Not enough free space. This model needs {st['total'] / 1e9:.1f} GB and you have {free / 1e9:.1f} GB.")
        st["t0"], st["d0"] = time.time(), st["done"]
        for f, url, size in todo:
            if not _fetch(url, root / f, st):
                return
            if f.endswith(".tar.bz2"):
                st["detail"] = "Unpacking"
                with tarfile.open(root / f) as t:
                    t.extractall(root, filter="data")
                (root / f).unlink()
            else:
                man[f] = (root / f).stat().st_size
            write_json(root / "manifest.json", man)
        if c.get("pip") and not (PACKS / mid / "ok").exists():
            _pip(mid, c, st)
        write_json(root / "manifest.json", man)
        st["status"] = "done"
    except Exception as e:  # noqa: BLE001 - shown next to the model
        st.update(status="error", error=str(e))


def download(mid):
    t = _threads.get(mid)
    if t and t.is_alive():
        STATE[mid]["status"] = "downloading"
        return
    STATE[mid] = {"status": "downloading", "done": 0, "total": CATALOG[mid]["size"] * MB, "detail": "", "error": "", "t0": time.time(), "d0": 0}
    _threads[mid] = threading.Thread(target=_run, args=(mid,), daemon=True)
    _threads[mid].start()


def pause(mid):
    if STATE.get(mid, {}).get("status") == "downloading":
        STATE[mid]["status"] = "paused"


def remove(mid):
    pause(mid)
    t = _threads.get(mid)
    if t:
        t.join(5)
    from .host import host
    host.unload(force=True)
    shutil.rmtree(path(mid), ignore_errors=True)
    shutil.rmtree(PACKS / mid, ignore_errors=True)
    STATE.pop(mid, None)


def repair(mid):
    """Compare every file with the server and fetch only what is missing or damaged."""
    root = path(mid)
    for f, url in CATALOG[mid]["files"]:
        p = root / f
        if p.exists() and p.stat().st_size != _size(url):
            p.unlink()
    (root / "manifest.json").unlink(missing_ok=True)
    download(mid)


def listing() -> list[dict]:
    out = []
    for mid, c in CATALOG.items():
        st = dict(STATE.get(mid, {}))
        if st.get("status") == "downloading":
            dt, dd = time.time() - st["t0"], st["done"] - st["d0"]
            st["speed"] = dd / dt if dt > 1 else 0
            st["eta"] = (st["total"] - st["done"]) / st["speed"] if st["speed"] else None
        root = path(mid)
        partial = root.exists() and any(root.rglob("*.part"))
        out.append({"id": mid, **{k: c.get(k) for k in ("role", "tier", "name", "size", "ram", "license", "note", "optional", "terms", "noncommercial")},
                    "installed": installed(mid), "partial": partial, "state": st or None})
    return out
