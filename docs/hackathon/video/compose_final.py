"""Compose a silent video master from the real screen recording made by apps/sunday/e2e/record-final.mjs.

Output: 1920×1080, 30 fps, H.264 (yuv420p, CRF 18), with a SILENT stereo AAC 48 kHz track (so a human narration track can
replace it), a short scene title at the start of each scene, and a persistent honesty label during counter scenes
("Lines typed into the Speak box for this recording"). No synthetic voice. Footage is never generated: only the
recording is used. ffmpeg runs in a throwaway Debian container; files are read from and written to the folders given.

Usage: python compose_final.py <recording_dir_with_timeline.json> <out.mp4> [--fade-in 0.6]
"""
import json
import subprocess
import sys
from pathlib import Path

rec_dir = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
tl = json.loads((rec_dir / "timeline.json").read_text(encoding="utf-8"))
video = Path(tl["video"]).name
COUNTER = {"S2", "S3", "W03", "W04"}


def esc(t: str) -> str:
    return t.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace("%", "\\%")


filters = ["fps=30", "scale=1920:1080:flags=lanczos", "format=yuv420p"]
font = "fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
for s in tl["scenes"]:
    a = s["start_ms"] / 1000 + 0.3
    b = a + 3.2
    filters.append(
        f"drawbox=x=48:y=48:w=iw*0.34:h=72:color=0x0b0e14@0.72:t=fill:enable='between(t,{a:.2f},{b:.2f})'")
    filters.append(
        f"drawtext={font}:text='{esc(s['title'])}':x=72:y=68:fontsize=34:fontcolor=0xe8ecf4:enable='between(t,{a:.2f},{b:.2f})'")
    if s["id"] in COUNTER:
        e = s.get("end_ms", s["start_ms"] + s["target_s"] * 1000) / 1000
        filters.append(
            f"drawtext={font}:text='Lines typed into the Speak box for this recording (no live microphone)':"
            f"x=w-tw-48:y=h-64:fontsize=24:fontcolor=0xf2b24c:box=1:boxcolor=0x0b0e14@0.7:boxborderw=12:"
            f"enable='between(t,{s['start_ms'] / 1000:.2f},{e:.2f})'")
vf = ",".join(filters)
out.parent.mkdir(parents=True, exist_ok=True)
cmd = [
    "docker", "run", "--rm",
    "-v", f"{rec_dir.as_posix()}:/in:ro", "-v", f"{out.parent.as_posix()}:/out",
    "python:3.11-slim", "sh", "-c",
    "apt-get update -qq >/dev/null && apt-get install -y -qq ffmpeg fonts-dejavu-core >/dev/null && "
    f"ffmpeg -y -v error -i '/in/{video}' -f lavfi -i anullsrc=channel_layout=stereo:sample_rate=48000 "
    f"-vf \"{vf}\" -map 0:v -map 1:a -shortest -c:v libx264 -preset slow -crf 18 -r 30 -movflags +faststart "
    f"-c:a aac -b:a 128k '/out/{out.name}' && "
    f"ffmpeg -y -v error -ss 4 -i '/out/{out.name}' -frames:v 1 '/out/{out.stem}_poster.png'",
]
env = {**__import__("os").environ, "MSYS_NO_PATHCONV": "1"}
r = subprocess.run(cmd, env=env)
sys.exit(r.returncode)
