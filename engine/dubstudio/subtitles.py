"""Cue building and SRT, WebVTT and ASS output, with right-to-left support."""
from __future__ import annotations
import re
from .config import is_rtl

CJK = {"zh", "ja", "ko"}


def _chunks(words, max_chars, lines):
    """Group timed words into cues, breaking at sentence ends and clauses first."""
    cap, cur, n = max_chars * lines, [], 0
    for w in words:
        t = w["w"]
        if cur and (n + len(t) > cap or (n > cap * 0.45 and re.search(r"[.!?؟。！？]$", cur[-1]["w"].strip()))
                    or (n > cap * 0.65 and re.search(r"[,;:،؛，]$", cur[-1]["w"].strip())) or w["s"] - cur[-1]["e"] > 1.2):
            yield cur
            cur, n = [], 0
        cur.append(w)
        n += len(t)
    if cur:
        yield cur


def spread(text, start, end, lang):
    units = list(text) if lang in CJK and " " not in text else [" " + w for w in text.split()]
    total = sum(max(1, len(u.strip())) + 1 for u in units) or 1
    t, out = start, []
    for u in units:
        d = (end - start) * (max(1, len(u.strip())) + 1) / total
        out.append({"s": t, "e": t + d, "w": u})
        t += d
    return out


def wrap(text, max_chars, lines, lang):
    """Balanced line breaks."""
    text = text.strip()
    if len(text) <= max_chars or lines < 2:
        return text
    parts = list(text) if lang in CJK and " " not in text else text.split()
    joiner = "" if lang in CJK and " " not in text else " "
    n = min(lines, -(-len(text) // max_chars))
    target, out, cur = len(text) / n, [], ""
    for p in parts:
        if cur and len(cur) + len(p) / 2 > target and len(out) < n - 1:
            out.append(cur)
            cur = p
        else:
            cur = f"{cur}{joiner}{p}" if cur else p
    return "\n".join(out + [cur])


def cues(doc, lang, style, dubbed=False, start=0.0, end=None):
    """Cues for the original language (lang == doc.lang) or a translation. Dubbed cues follow the new speech."""
    out = []
    source = lang == doc.get("lang") and lang not in doc["tr"]
    for s in doc["segments"]:
        if source:
            words = s["words"] or spread(s["text"], s["start"], s["end"], lang)
        else:
            t = doc["tr"].get(lang, {}).get(s["id"])
            if not t or not t["text"]:
                continue
            a, b = s["start"], s["end"]
            if dubbed and t.get("fit"):
                a, b = t["fit"]["start"], t["fit"]["start"] + t["fit"]["dur"]
            words = spread(t["text"], a, b, lang)
        for g in _chunks(words, style["max_chars"], style["lines"]):
            text = "".join(w["w"] for w in g).strip()
            if text:
                out.append({"s": g[0]["s"], "e": max(g[-1]["e"], g[0]["s"] + 0.7), "text": text, "words": g, "seg": s["id"]})
    for a, b in zip(out, out[1:]):
        a["e"] = min(a["e"], b["s"]) if b["s"] > a["s"] + 0.2 else a["e"]
    if start or end is not None:
        end = end if end is not None else 1e9
        out = [{**c, "s": max(0, c["s"] - start), "e": min(end, c["e"]) - start,
                "words": [{**w, "s": max(0, w["s"] - start), "e": w["e"] - start} for w in c["words"]]} for c in out if c["e"] > start and c["s"] < end]
    return out


def _ts(t, sep):
    ms = max(0, round(t * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}{sep}{ms % 1000:03}"


def srt(cs, style, lang):
    m = "\u200f" if is_rtl(lang) else ""
    return "\n".join(f"{i}\n{_ts(c['s'], ',')} --> {_ts(c['e'], ',')}\n" + "\n".join(m + x for x in wrap(c["text"], style["max_chars"], style["lines"], lang).split("\n")) + "\n"
                     for i, c in enumerate(cs, 1))


def vtt(cs, style, lang):
    m = "\u200f" if is_rtl(lang) else ""
    return f"WEBVTT\nLanguage: {lang}\n\n" + "\n".join(f"{_ts(c['s'], '.')} --> {_ts(c['e'], '.')}\n" + "\n".join(m + x for x in wrap(c["text"], style["max_chars"], style["lines"], lang).split("\n")) + "\n" for c in cs)


def _color(hexa, alpha=1.0):
    r, g, b = hexa[1:3], hexa[3:5], hexa[5:7]
    return f"&H{round((1 - alpha) * 255):02X}{b}{g}{r}".upper()


def _at(t):
    cs = max(0, round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def ass(cs, st, lang, w, h):
    """Sizes are authored for a 1080-pixel short side, so one style looks the same at every resolution."""
    k = min(w, h) / 1080
    size, pad = st["size"] * k, (st["size"] * 0.28 if st["box"] else st["outline_width"]) * k
    out_c = _color(st["box_color"], st["box_opacity"]) if st["box"] else _color(st["outline"])
    mv = round(h * (1 - st["position"]))
    head = ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
            f"PlayResX: {w}\nPlayResY: {h}\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Main,{st['font']},{size * 1.18:.1f},{_color(st['color'])},{_color(st['color'])},{out_c},{out_c},{-1 if st['bold'] else 0},{-1 if st['italic'] else 0},"
            f"0,0,100,100,0,0,{4 if st['box'] else 1},{0 if st['box'] else pad:.1f},{pad if st['box'] else 0:.1f},2,{round(w * .06)},{round(w * .06)},{mv},-1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    esc = lambda s: s.replace("\\", "\u2216").replace("{", "(").replace("}", ")")  # noqa: E731
    ev = []
    for c in cs:
        text = wrap(c["text"], st["max_chars"], st["lines"], lang)
        if st["highlight"] and len(c["words"]) > 1 and " " in text:
            toks = re.split(r"(\s)", text)
            wi = [i for i, t in enumerate(toks) if t.strip()]
            ws = c["words"]
            for n, i in enumerate(wi):
                a = ws[min(n, len(ws) - 1)]["s"] if n else c["s"]
                b = ws[n + 1]["s"] if n + 1 < min(len(ws), len(wi)) else c["e"]
                if b <= a:
                    continue
                line = "".join(("{\\c" + _color(st["highlight_color"]) + "}" + esc(t) + "{\\c" + _color(st["color"]) + "}") if j == i else esc(t) for j, t in enumerate(toks))
                ev.append(f"Dialogue: 0,{_at(a)},{_at(b)},Main,,0,0,0,," + line.replace("\n", "\\N"))
        else:
            ev.append(f"Dialogue: 0,{_at(c['s'])},{_at(c['e'])},Main,,0,0,0,," + esc(text).replace("\n", "\\N"))
    return head + "\n".join(ev) + "\n"
