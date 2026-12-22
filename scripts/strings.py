"""List interface strings that have no Arabic translation. Run from the project folder: python scripts/strings.py"""
import ast, glob, json, re, sys
seen = {}
for f in glob.glob("ui/src/**/*.jsx", recursive=True):
    s = open(f, encoding="utf-8").read()
    for m in re.finditer(r"\bt\(((?:[^()]|\([^()]*\))*)\)", s):
        for q in re.finditer(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"", m.group(1)):
            seen.setdefault(q.group(1) or q.group(2) or "", f)
    for m in re.finditer(r"\[\s*'[\w./:]+',\s*(?:'\w+',\s*)?['\"]([^'\"]+)['\"]", s):  # labels kept in tables
        seen.setdefault(m.group(1), f)
    for m in re.finditer(r"(?:title|text|\w+): '([A-Z][^']+)'", s):
        seen.setdefault(m.group(1), f)
    for m in re.finditer(r"\w+: \['([A-Z][^']+)'", s):
        seen.setdefault(m.group(1), f)
sys.path.insert(0, "engine")
src = {p: open(f"engine/dubstudio/{p}.py", encoding="utf-8").read() for p in ("pipeline", "models", "api", "jobs", "config")}
for m in re.finditer(r'"\w+": "([A-Z][^"]+)"', re.search(r"LABELS = \{.*?\}", src["pipeline"], re.S).group()):
    seen.setdefault(m.group(1), "engine")
for m in re.finditer(r'(?:note|terms)="([^"]+)"', src["models"]):
    seen.setdefault(m.group(1), "engine")
for m in re.finditer(r'"(?:text|action)": "([^"]+)"', src["pipeline"]):
    seen.setdefault(m.group(1), "engine")
for t in ("Before edits", "Before restoring", "Saved by you", "Dub finished", "Subtitles finished", "Clips found", "Voiceover finished", "Exported", "just now", "less than a minute", "Ready", "Complete", "Healthy"):
    seen.setdefault(t, "engine")
for m in re.finditer(r't\("([^"]+)", lambda', src["api"]):
    seen.setdefault(m.group(1), "engine")
for m in re.finditer(r'"\w\w": \("([A-Z][a-z][^"]+)"', src["config"]):
    seen.setdefault(m.group(1), "engine")
ar = json.load(open("ui/src/ar.json", encoding="utf-8"))
skip = re.compile(r"^M\d|^[a-z0-9:/_.-]*$|^[A-Z0-9:. ×]+$|^#|^var\(|^(Arrow|Ctrl|English|Ollama$|DubStudio$)")
miss = sorted(x.replace("\\'", "'") for x in seen if x.strip() and (not skip.match(x) or x in ("left", "of", "lines", "line")) and x.replace("\\'", "'") not in ar)
import sys
sys.stdout.reconfigure(encoding="utf-8")
print("\n".join(miss))
print(len(miss), "missing", file=sys.stderr)
