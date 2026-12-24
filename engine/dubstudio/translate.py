"""Translation and text analysis on a local language model."""
from __future__ import annotations
import json, re, urllib.request
from .config import cps, lang_name
from .host import host
from . import models
from .hw import hardware

TONES = {"natural": "natural, conversational speech", "formal": "formal, polished language", "casual": "relaxed, friendly everyday speech",
         "energetic": "lively, energetic speech for social video", "literal": "a close, faithful translation that keeps the original wording",
         "educational": "clear, patient teaching language", "cinematic": "expressive film dialogue"}


def _post(url, body, timeout=600):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def ollama_models() -> list[str]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5) as r:
            return [m["name"] for m in json.loads(r.read())["models"]]
    except (OSError, ValueError, KeyError):
        return []


def model_id(cfg) -> str:
    if cfg["provider"] == "ollama" and cfg["ollama_model"]:
        return "ollama:" + cfg["ollama_model"]
    return models.for_role("llm", cfg["model"], hardware()["ram"]) or ""


def chat(cfg, system, user, schema, max_tokens=2000, temperature=0.2) -> dict:
    mid = model_id(cfg)
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if mid.startswith("ollama:"):
        r = _post("http://127.0.0.1:11434/api/chat", {"model": mid[7:], "messages": msgs, "stream": False, "think": False, "format": schema,
                                                       "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": 8192}})
        return json.loads(r["message"]["content"])
    if not mid:
        raise RuntimeError("No translation model is installed. Add one in Settings, AI models.")
    with host.using("llm"):
        port = host.llm(next(models.path(mid).glob("*.gguf")))
        r = _post(f"http://127.0.0.1:{port}/v1/chat/completions", {
            "messages": msgs, "temperature": temperature, "max_tokens": max_tokens, "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "out", "schema": schema, "strict": True}}})
    return json.loads(r["choices"][0]["message"]["content"])


def _schema(ids):
    return {"type": "object", "properties": {str(i): {"type": "string"} for i in ids}, "required": [str(i) for i in ids], "additionalProperties": False}


SCRIPT = {"ar": r"[\u0600-\u06ff]", "he": r"[\u0590-\u05ff]", "ru": r"[\u0400-\u04ff]", "uk": r"[\u0400-\u04ff]", "bg": r"[\u0400-\u04ff]",
          "el": r"[\u0370-\u03ff]", "hi": r"[\u0900-\u097f]", "ja": r"[\u3040-\u30ff\u4e00-\u9fff]", "ko": r"[\uac00-\ud7af]", "zh": r"[\u4e00-\u9fff]"}


def in_script(text, lang) -> bool:
    letters = re.findall(r"[^\W\d_]", text)
    if lang not in SCRIPT or not letters:
        return True
    return sum(bool(re.match(SCRIPT[lang], c)) for c in letters) / len(letters) > 0.5


def _system(src, dst, cfg, glossary, topic):
    s = (f"You are a professional dubbing translator. Translate spoken {lang_name(src)} into {lang_name(dst)} as {TONES.get(cfg['tone'], TONES['natural'])}. "
         "The result is read aloud by a voice actor, so it must sound like something a native speaker would say, never word for word. "
         "Translate only the numbered lines and keep each line's meaning in its own line. Keep names, numbers and facts exact. "
         "Never add explanations, notes, transliteration or quotation marks.")
    if cfg["fit"]:
        s += " Speaking time is limited: choose the shortest natural phrasing, about as long as the original."
    if dst == "ar":
        s += " Use clear Modern Standard Arabic in Arabic script. Write foreign names in Arabic letters."
    if cfg.get("style"):
        s += f" Style notes from the user: {cfg['style']}."
    if topic:
        s += f" The recording is about: {topic}."
    if glossary:
        s += " Always use this terminology: " + "; ".join(f"{g['source']} = {g['target']}" for g in glossary) + "."
    return s


def relevant(glossary, text, dst):
    low = text.lower()
    return [g for g in glossary if g["lang"] in (dst, "", "*") and g["source"].lower() in low]


def batch(lines, src, dst, cfg, glossary=(), before=(), after=(), topic="") -> dict:
    """lines: [{id, text}] -> {id: translation}. Missing or unusable answers are retried one at a time."""
    out: dict = {}
    todo = list(enumerate(lines, 1))
    for attempt in range(3):
        if not todo:
            break
        groups = [todo] if attempt == 0 else [[x] for x in todo]
        for g in groups:
            text = "\n".join(x["text"] for _, x in g)
            u = ""
            if before:
                u += "Previous lines, for context only:\n" + "\n".join(before[-3:]) + "\n\n"
            u += "Lines to translate:\n"
            u += "".join(f"{n}: {x['text']}\n" for n, x in g)  # plain lines only: small models copy hints into their answer
            if after:
                u += "\nNext line, for context only:\n" + after[0]
            u += f"\nAnswer with JSON that maps each line number to its {lang_name(dst)} translation."
            try:
                r = chat(cfg, _system(src, dst, cfg, relevant(glossary, text, dst), topic), u, _schema([n for n, _ in g]),
                         max_tokens=300 + len(text) * 3, temperature=0.2 + attempt * 0.25)
            except (ValueError, KeyError):
                continue
            for n, x in g:
                t = re.sub(r"^\s*(\[[^\]]*\]|\d+\s*[:.)])\s*", "", str(r.get(str(n), ""))).strip().strip('"“”')
                t = re.sub(r"^\s*[\[(][^\])]{1,40}[\])]\s*", "", t) if not re.match(r"\s*[\[(]", x["text"]) else t
                if len(t) > len(x["text"]) * 3 + 40:
                    continue
                same = len(x["text"]) > 14 and t.lower() == x["text"].lower()
                if t and in_script(t, dst) and not same:
                    out[x["id"]] = t
        todo = [(n, x) for n, x in todo if x["id"] not in out]
    return out


def shorten(text, src_text, dst, chars, cfg) -> str:
    r = chat(cfg, f"You shorten {lang_name(dst)} lines for dubbing. Keep the meaning, names and numbers. Answer in {lang_name(dst)} only.",
             f"Original: {src_text}\nTranslation: {text}\nRewrite the translation in at most {chars} characters.",
             {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}, 400, 0.3)
    t = r["text"].strip()
    return t if t and in_script(t, dst) and len(t) < len(text) and len(t) > len(text) * 0.35 else text


def understand(text, cfg) -> dict:
    """What kind of recording is it, and what is it about?"""
    kinds = ["podcast", "interview", "lecture", "tutorial", "narration", "conversation", "news", "entertainment"]
    return chat(cfg, "You classify recordings from their transcript.", f"Transcript excerpt:\n{text[:5000]}\n\nClassify it. The topic is at most 12 English words. "
                "The title is short, in the transcript's own language.",
                {"type": "object", "properties": {"kind": {"type": "string", "enum": kinds}, "topic": {"type": "string"}, "title": {"type": "string"}},
                 "required": ["kind", "topic", "title"], "additionalProperties": False}, 200)


def rank_clips(cands, cfg, lang) -> list[dict]:
    """Score candidate clips on hook, completeness and interest."""
    out = []
    sch = {"type": "object", "properties": {"title": {"type": "string"}, "reason": {"type": "string"}, **{k: {"type": "integer", "minimum": 1, "maximum": 10}
           for k in ("hook", "complete", "interest")}}, "required": ["title", "reason", "hook", "complete", "interest"], "additionalProperties": False}
    for c in cands:
        try:
            r = chat(cfg, "You are a strict short-form video editor. Most clips deserve 4 to 6. Give 8 or more only to outstanding moments.",
                     f"Transcript of a possible {int(c['end'] - c['start'])} second clip:\n{c['text'][:2500]}\n\nRate: hook (does the first sentence grab attention), "
                     f"complete (does it make sense on its own, with a full question, answer or thought), interest. Write a catchy title of at most 8 words in {lang_name(lang)} "
                     "and one short reason in English.", sch, 250)
        except (ValueError, KeyError):
            continue
        out.append({**c, **r})
    return out
