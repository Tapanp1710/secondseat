"""Build the main video's SRT from docs/hackathon/KAIRA_VOICEOVER_SCRIPT.md and the recording's timeline.json.
Each narration slot is split into sentences and spread over its scene in proportion to their length.
Usage: python make_srt.py <timeline.json> <out.srt>"""
import json
import re
import sys
from pathlib import Path

tl = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
script = (Path(__file__).resolve().parents[1] / "KAIRA_VOICEOVER_SCRIPT.md").read_text(encoding="utf-8")
rows = [r for r in script.splitlines() if re.match(r"^\| \d+ \|", r)]
texts = [r.split("|")[4].strip().strip('"') for r in rows]
scenes = tl["scenes"]
assert len(texts) == len(scenes), (len(texts), len(scenes))


def ts(ms: float) -> str:
    ms = int(ms)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


cues, n = [], 1
for s, text in zip(scenes, texts):
    start = s["start_s"] * 1000 + 600
    end = s.get("end_s", s["start_s"] + s["target_s"]) * 1000 - 300
    parts = [p.strip() for p in re.split(r"(?<=[.?!])\s+", text) if p.strip()]
    total = sum(len(p) for p in parts)
    t = start
    for p in parts:
        d = (end - start) * len(p) / total
        cues.append(f"{n}\n{ts(t)} --> {ts(t + d - 80)}\n{p}\n")
        n += 1
        t += d
Path(sys.argv[2]).write_text("\n".join(cues), encoding="utf-8")
print(f"{n - 1} cues")
