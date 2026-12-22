"""Speech generation: Chatterbox (cloning), Supertonic (narrators), OmniVoice (optional pack)."""
from __future__ import annotations
import json, re, unicodedata
from pathlib import Path
import numpy as np
from .common import load_wav, ort_session, save_wav, threads

SR = 24000
START, STOP = 6561, 6562
REF_SECONDS = 6  # the decoder re-reads the sample on every call, so a longer one costs time without sounding closer
TOKEN = 960  # audio samples per speech token
QUIET = 4299  # the silence token, used to keep neighbouring lines apart
_engines: dict = {}


class TTSError(RuntimeError):
    pass


def split_text(text: str, limit: int) -> list[str]:
    """Break long lines at sentence, then clause, then word boundaries."""
    text = text.strip()
    if len(text) <= limit:
        return [text]
    out, cur = [], ""
    for part in re.split(r"(?<=[.!?؟。！？…])\s+|(?<=[,;:،؛，])\s+", text):
        if cur and len(cur) + len(part) + 1 > limit:
            out.append(cur)
            cur = ""
        while len(part) > limit:
            cut = part.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            out.append((cur + " " + part[:cut]).strip())
            cur, part = "", part[cut:].strip()
        cur = f"{cur} {part}".strip()
    return out + ([cur] if cur else [])


def trim(a: np.ndarray, sr: int, pad=0.04) -> np.ndarray:
    """Remove leading and trailing near-silence so timing maths sees real speech length."""
    if not len(a):
        return a
    w = int(sr * 0.01)
    n = len(a) // w
    if n < 3:
        return a
    e = np.sqrt((a[:n * w].reshape(n, w) ** 2).mean(1) + 1e-12)
    on = np.where(e > max(0.0025, e.max() * 0.018))[0]
    if not len(on):
        return a
    return a[max(0, on[0] * w - int(pad * sr)):min(len(a), (on[-1] + 1) * w + int(pad * sr))]


class Chatterbox:
    sr = SR

    def __init__(self, root, accel="auto", n=0):
        from tokenizers import Tokenizer
        r = Path(root)
        self.root = r
        self.tok = Tokenizer.from_file(str(r / "tokenizer.json"))
        self.enc = ort_session(r / "onnx/speech_encoder.onnx", n, "cpu")
        self.emb = ort_session(r / "onnx/embed_tokens.onnx", n, "cpu")
        self.lm = ort_session(r / "onnx/language_model_q4.onnx", n, accel)
        self.dec = ort_session(r / "onnx/conditional_decoder.onnx", n, "cpu")
        self.out_names = [o.name for o in self.lm.get_outputs()]
        self.past = [i.name for i in self.lm.get_inputs() if i.name.startswith("past")]
        shape = next(i.shape for i in self.lm.get_inputs() if i.name.startswith("past"))
        self.heads, self.dim = int(shape[1]), int(shape[3])
        self.voices: dict = {}
        self.cj = None
        # Text embedding table (2352 x 1024), used to build the text-free half of guided sampling.
        self.text_emb = np.memmap(r / "onnx/embed_tokens.onnx_data", np.float32, "r", offset=4096, shape=(2352, 1024))

    def voice(self, path):
        if path not in self.voices:
            a, _ = load_wav(path, SR)
            a = a[: SR * REF_SECONDS]
            peak = np.abs(a).max() or 1
            r = self.enc.run(None, {"audio_values": (a / peak * 0.8)[None].astype(np.float32)})
            if len(self.voices) > 24:
                self.voices.pop(next(iter(self.voices)))
            self.voices[path] = r
        return self.voices[path]

    def normalize(self, text, lang):
        text = re.sub(r"\s+", " ", text).strip()
        text = text.replace("…", ", ").replace("—", ", ").replace("–", "-").replace("“", '"').replace("”", '"')
        if not re.search(r"[.!?؟。！？,،]$", text):
            text += "."
        if lang == "zh":
            text = self._cangjie(text)
        else:
            text = unicodedata.normalize("NFKD", text.lower())
        return f"[{lang}]{text}"

    def _cangjie(self, text):
        if self.cj is None:
            self.cj, seen = {}, {}
            for e in json.loads((self.root / "Cangjie5_TC.json").read_text(encoding="utf-8")):
                w, c = e.split("\t")[:2]
                i = seen.get(c, 0)
                seen[c] = i + 1
                self.cj[w] = c + (str(i) if i else "")
        return "".join("".join(f"[cj_{c}]" for c in self.cj[ch]) + "[cj_.]" if ch in self.cj else ch for ch in text)

    def tokens(self, text, lang, ref, expression=0.5, temperature=0.7, seed=0, max_seconds=20.0, guidance=0.5):
        import onnxruntime as ort
        rng = np.random.default_rng(seed)
        cond = self.voice(ref)[0]
        ids = np.array([self.tok.encode(self.normalize(text, lang)).ids], dtype=np.int64)
        pos = np.where(ids >= START, 0, np.arange(ids.shape[1])[None] - 1).astype(np.int64)
        exag = np.array([expression], dtype=np.float32)
        x = self.emb.run(None, {"input_ids": ids, "position_ids": pos, "exaggeration": exag})[0]
        # Guided sampling: run the same line with its text removed and push away from that answer. This is what
        # keeps every word intact; without it short Arabic lines come out slurred.
        blank = x.copy()
        text = ids[0] < 2352
        blank[0, text] -= self.text_emb[ids[0, text]]
        x = np.concatenate([np.concatenate((cond, y), axis=1) for y in (x, blank)]).astype(np.float32)
        past = {n: ort.OrtValue.ortvalue_from_numpy(np.zeros((2, self.heads, 0, self.dim), np.float32)) for n in self.past}
        length, toks, stopped = x.shape[1], [START], False
        limit = int(max_seconds * 25)
        for i in range(limit):
            feeds = {"inputs_embeds": ort.OrtValue.ortvalue_from_numpy(x),
                     "attention_mask": ort.OrtValue.ortvalue_from_numpy(np.ones((2, length), np.int64)), **past}
            r = self.lm.run_with_ort_values(self.out_names, feeds)
            both = r[0].numpy()[:, -1].astype(np.float64)
            logits = both[0] + guidance * (both[0] - both[1])
            seen = np.unique(toks)
            s = logits[seen]
            logits[seen] = np.where(s < 0, s * 1.2, s / 1.2)
            if temperature > 0.01:
                z = logits / temperature
                p = np.exp(z - z.max())
                p[p < 0.05] = 0  # min-p relative to the most likely token
                p /= p.sum()
                t = int(rng.choice(len(p), p=p))
            else:
                t = int(logits.argmax())
            if t == STOP:
                stopped = True
                break
            toks.append(t)
            if len(toks) > 30 and len(set(toks[-25:])) <= 2:  # stuck on a sustained sound
                break
            past = dict(zip(self.past, r[1:]))
            length += 1
            x = self.emb.run(None, {"input_ids": np.array([[t]], np.int64), "position_ids": np.array([[i + 1]], np.int64),
                                    "exaggeration": exag})[0].astype(np.float32).repeat(2, 0)
        return [t for t in toks[1:] if t < START], stopped

    def decode(self, takes, ref):
        """Turn several token sequences into audio in one pass. Tokens map to an exact number of samples, so the cuts are exact."""
        _, prompt, xvec, feat = self.voice(ref)
        seq = [QUIET] * 2
        spans = []
        for t in takes:
            spans.append((len(seq), len(seq) + len(t)))
            seq += [*t, *[QUIET] * 4]
        wav = self.dec.run(None, {"speech_tokens": np.concatenate([prompt, np.array([seq], np.int64)], 1), "speaker_embeddings": xvec,
                                  "speaker_features": feat})[0].reshape(-1).astype(np.float32)
        return [wav[max(0, a - 1) * TOKEN:(b + 2) * TOKEN] for a, b in spans]


class Supertonic:
    ALIAS = {"no": "da", "ms": "id"}

    def __init__(self, root, accel="auto", n=0):
        r = Path(root)
        self.root = r
        self.cfg = json.loads((r / "onnx/tts.json").read_text())
        self.index = json.loads((r / "onnx/unicode_indexer.json").read_text())
        self.dp, self.te, self.ve, self.vo = (ort_session(r / f"onnx/{f}.onnx", n, "cpu") for f in
                                              ("duration_predictor", "text_encoder", "vector_estimator", "vocoder"))
        self.sr = self.cfg["ae"]["sample_rate"]
        self.styles: dict = {}

    def style(self, name):
        if name not in self.styles:
            d = json.loads((self.root / f"voice_styles/{name}.json").read_text())
            self.styles[name] = [np.array(d[k]["data"], np.float32).reshape(d[k]["dims"]) for k in ("style_ttl", "style_dp")]
        return self.styles[name]

    def speak(self, text, lang, voice, speed=1.0, seed=0, steps=8):
        ttl, dp = self.style(voice)
        t = unicodedata.normalize("NFKD", text)
        for a, b in {"–": "-", "—": "-", "“": '"', "”": '"', "’": "'", "‘": "'", "[": " ", "]": " ", "/": " ", "|": " ", "_": " "}.items():
            t = t.replace(a, b)
        t = re.sub(r"\s+", " ", t).strip()
        if not re.search(r"[.!?;:,'\")…。؟،]$", t):
            t += "."
        t = f"<{lang}>{t}</{lang}>"
        vals = [self.index[ord(c)] if ord(c) < len(self.index) else -1 for c in t]
        ids = np.array([[v for v in vals if v >= 0]], np.int64)
        mask = np.ones((1, 1, ids.shape[1]), np.float32)
        dur = self.dp.run(None, {"text_ids": ids, "style_dp": dp, "text_mask": mask})[0] / speed
        emb = self.te.run(None, {"text_ids": ids, "style_ttl": ttl, "text_mask": mask})[0]
        chunk = self.cfg["ae"]["base_chunk_size"] * self.cfg["ttl"]["chunk_compress_factor"]
        n = int(np.ceil(float(dur.max()) * self.sr / chunk))
        x = np.random.default_rng(seed).standard_normal((1, self.cfg["ttl"]["latent_dim"] * self.cfg["ttl"]["chunk_compress_factor"], n)).astype(np.float32)
        lm = np.ones((1, 1, n), np.float32)
        for s in range(steps):
            x = self.ve.run(None, {"noisy_latent": x, "text_emb": emb, "style_ttl": ttl, "text_mask": mask, "latent_mask": lm,
                                   "current_step": np.array([s], np.float32), "total_step": np.array([steps], np.float32)})[0]
        return self.vo.run(None, {"latent": x})[0].reshape(-1)[: int(float(dur.max()) * self.sr)]


class Omni:
    """Optional non-commercial pack. Imported only when the user installed it."""
    sr = SR

    def __init__(self, root, accel="auto", n=0):
        import sys
        from ..config import PACKS
        sys.path.append(str(PACKS / "omnivoice"))
        import torch
        from omnivoice import OmniVoice
        dev = "cuda:0" if accel != "cpu" and torch.cuda.is_available() else "mps" if accel != "cpu" and torch.backends.mps.is_available() else "cpu"
        self.m = OmniVoice.from_pretrained(str(root), device_map=dev, dtype=torch.float32 if dev == "cpu" else torch.float16)

    def speak(self, text, ref, ref_text, seed=0):
        import torch
        torch.manual_seed(seed)
        return np.asarray(self.m.generate(text=text, ref_audio=ref, ref_text=ref_text or None)[0], np.float32).reshape(-1)


def _engine(name, root, accel, n):
    key = (name, root, accel)
    if key not in _engines:
        _engines.clear()  # one speech model in memory at a time
        _engines[key] = {"chatterbox": Chatterbox, "supertonic": Supertonic, "omnivoice": Omni}[name](root, accel, n)
    return _engines[key]


def _similarity(sim, a, sr, ref):
    try:
        from .audio import embedding
        x, y = embedding(a, sr, sim), embedding(*load_wav(ref), sim)
        return float(np.dot(x, y) / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9))
    except Exception:  # noqa: BLE001 - scoring is optional
        return 0.0


def _plausible(seconds, want):
    return 0.35 * want <= seconds <= 2.3 * want + 0.8


def _fit_score(seconds, want):
    return -abs(np.log(max(seconds, .05) / max(want, .05))) * 0.35


def do_speak(progress, engine, root, items, lang, voice, ref_text="", expression=0.5, steadiness=0.5, candidates=1, pause=0.22, accel="auto",
             threads=0, sim_model=None):
    """items: [{text, out, seed, expected}] that share one voice. Returns one result per item."""
    e = _engine(engine, root, accel, threads)
    temp = float(np.interp(steadiness, [0, 1], [0.95, 0.35]))
    jobs = []
    for n, it in enumerate(items):
        chunks = split_text(it["text"], 80 if lang in ("zh", "ja", "ko") else 220)
        share = max(1, sum(map(len, chunks)))
        for ci, ch in enumerate(chunks):
            jobs.append({"item": n, "text": ch, "want": max(.4, it["expected"] * len(ch) / share), "seed": it["seed"] * 101 + ci * 13, "takes": []})
    for ji, j in enumerate(jobs):
        k = 0
        while k < candidates + 2:
            sd = j["seed"] + k
            if engine == "supertonic":
                it = items[j["item"]]
                j["takes"].append([0, trim(e.speak(j["text"], e.ALIAS.get(lang, lang), voice, it.get("pace", 1.0), sd), e.sr), True])
                break
            if engine == "omnivoice":
                a = trim(e.speak(j["text"], voice, ref_text, sd), e.sr)
                j["takes"].append([_fit_score(len(a) / e.sr, j["want"]), a, _plausible(len(a) / e.sr, j["want"])])
            else:  # judge a take from its tokens, before paying for the audio
                t, ok = e.tokens(j["text"], lang, voice, expression, temp, sd, max_seconds=max(5.0, j["want"] * 2.6 + 2))
                d = len(t) / 25
                if len(t) >= 3:
                    j["takes"].append([_fit_score(d, j["want"]), t, ok and _plausible(d, j["want"])])
            k += 1
            if sum(x[2] for x in j["takes"]) >= candidates:
                break
        if not j["takes"]:
            raise TTSError("The voice model produced no speech for this line. Try rephrasing it.")
        j["takes"].sort(key=lambda x: (-x[2], -x[0]))
        j["takes"] = j["takes"][:candidates]
        progress(.45 * (ji + 1) / len(jobs) if engine == "chatterbox" else (ji + 1) / len(jobs))
    if engine == "chatterbox":
        flat = [t for j in jobs for t in j["takes"]]
        group, size, done = [], 0, 0

        def flush():
            nonlocal group, size, done
            for t, a in zip(group, e.decode([t[1] for t in group], voice)):
                t[1] = trim(a, e.sr)
            done += len(group)
            progress(.45 + .55 * done / len(flat))
            group, size = [], 0
        for t in flat:
            if group and size + len(t[1]) > 450:
                flush()
            group.append(t)
            size += len(t[1])
        flush()
    out = []
    for n, it in enumerate(items):
        parts, warn = [], None
        for j in (j for j in jobs if j["item"] == n):
            if len(j["takes"]) > 1 and sim_model:
                for t in j["takes"]:
                    t[0] += 2 * _similarity(sim_model, t[1], e.sr, voice)
                j["takes"].sort(key=lambda x: (-x[2], -x[0]))
            if not j["takes"][0][2]:
                warn = "unstable"
            parts += [j["takes"][0][1], np.zeros(int(pause * e.sr), np.float32)]
        a = np.concatenate(parts[:-1])
        save_wav(it["out"], a, e.sr)
        out.append({"duration": round(len(a) / e.sr, 3), "sr": e.sr, "warning": warn})
    return out


def do_ping(progress):
    return True
