"""Build the main video's SRT from docs/hackathon/KAIRA_VOICEOVER_SCRIPT.md and the video's timeline.json.
The narration is read from the first table whose header has a "Narration" column: its rows start with `| <number> |`,
one per scene, in scene order. Each slot is split into sentences and spread over its scene (from 0.6 s after the scene
starts to 0.3 s before it ends) in proportion to their length.
Usage: python make_srt.py <timeline.json> <out.srt>"""
import json
import re
import sys
from pathlib import Path

tl = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
script = (Path(__file__).resolve().parents[1] / "KAIRA_VOICEOVER_SCRIPT.md").read_text(encoding="utf-8")
col, texts = None, []
for line in script.splitlines():
    cells = [c.strip() for c in line.split("|")]
    if col is None:
        if line.startswith("|") and "Narration" in cells:
            col = cells.index("Narration")
        continue
    if re.match(r"^\| \d+ \|", line):
        texts.append(cells[col].strip('"'))
    elif texts and not line.startswith("|"):
        break  # end of the narration table
scenes = tl["scenes"]
assert col is not None, "no table with a Narration column"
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
