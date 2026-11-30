"""Compose a silent video master from the real screen capture made by apps/sunday/e2e/record-final.mjs (video-kit.mjs).

Input: a capture folder with frames/*.jpg, frames.ffconcat (each frame's display time, already in output time) and
timeline.json (scene titles and start/end in output seconds).
Output: 1920x1080, constant 30 fps, H.264 (yuv420p, CRF 17), a SILENT stereo AAC 48 kHz track (so a human narration
track can replace it), a fade in from and out to black, each scene's title as a small caption that fades in and out, and
an honesty label during the counter scenes ("Lines typed into the Speak box for this recording"). No synthetic voice,
no generated footage: every frame is a frame Chrome rendered of the running app.

ffmpeg runs in a helper container that has ffmpeg and the Inter font (Debian packages ffmpeg, fonts-inter); paths are
given as they are seen inside that container.
Usage (host): python compose_final.py <container> <capture_dir_in_container> <out.mp4_in_container>
  e.g. python compose_final.py kaira-ffmpeg /raw/main-smooth /repo/artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4
"""
import json
import os
import subprocess
import sys

container, cap, out = sys.argv[1], sys.argv[2].rstrip("/"), sys.argv[3]
env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
tl = json.loads(subprocess.run(["docker", "exec", container, "cat", f"{cap}/timeline.json"], env=env,
                               capture_output=True, text=True, check=True).stdout)
total = float(tl["total_s"])
COUNTER = {"M3", "M4", "W03", "W04"}
FONT = "fontfile=/usr/share/fonts/opentype/inter/Inter-Medium.otf"


def esc(t: str) -> str:
    return t.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace("%", "\\%").replace(",", "\\,")


def fade(a: float, b: float, f: float = 0.45) -> str:
    """alpha expression: 0 before a, ramps up over f, holds, ramps down over f before b"""
    return (f"if(lt(t\\,{a:.2f})\\,0\\,if(lt(t\\,{a + f:.2f})\\,(t-{a:.2f})/{f}\\,"
            f"if(lt(t\\,{b - f:.2f})\\,1\\,if(lt(t\\,{b:.2f})\\,({b:.2f}-t)/{f}\\,0))))")


vf = ["fps=30", "scale=1920:1080:flags=lanczos"]
for s in tl["scenes"]:
    if s["id"] in ("M11", "W18"):  # the closing returns to the landing page; it carries its own title
        continue
    a = s["start_s"] + 0.5
    b = a + 3.4
    vf.append(f"drawtext={FONT}:text='{esc(s['title'])}':x=56:y=h-112:fontsize=30:fontcolor=0xf2f4f8:"
              f"box=1:boxcolor=0x0b0e14@0.80:boxborderw=18|26:alpha='{fade(a, b)}'")
    if s["id"] in COUNTER:
        e = s.get("end_s", s["start_s"] + s["target_s"])
        vf.append(f"drawtext={FONT}:text='Lines typed into the Speak box for this recording (no live microphone)':"
                  f"x=w-tw-56:y=h-104:fontsize=22:fontcolor=0xf2b24c:box=1:boxcolor=0x0b0e14@0.78:boxborderw=12|18:"
                  f"alpha='{fade(s['start_s'] + 0.3, e - 0.2)}'")
vf += ["fade=t=in:st=0:d=0.8", f"fade=t=out:st={total - 1.4:.2f}:d=1.2", "format=yuv420p"]
stem = out.rsplit(".", 1)[0]
script = (
    f"cd {cap} && ffmpeg -y -v error -f concat -safe 0 -i frames.ffconcat "
    f"-f lavfi -i anullsrc=channel_layout=stereo:sample_rate=48000 "
    f"-filter_complex \"[0:v]{','.join(vf)}[v]\" -map '[v]' -map 1:a -t {total:.2f} "
    f"-c:v libx264 -preset slow -crf 17 -r 30 -movflags +faststart -c:a aac -b:a 128k '{out}' && "
    f"ffmpeg -y -v error -ss {max(2.0, tl['scenes'][0].get('end_s', 6) - 2):.2f} -i '{out}' -frames:v 1 '{stem}_poster.png'"
)
r = subprocess.run(["docker", "exec", container, "sh", "-c", script], env=env)
sys.exit(r.returncode)
