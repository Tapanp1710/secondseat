"""Cut the main submission video (~2:55) from the validated main capture, without re-recording.

It removes only still holds after each scene's action has finished (each cut lies inside a stretch where the screen
does not change, checked frame by frame on both sides; listed in CUTS), joins the parts with a 0.2 s dissolve, and then
applies the same finishing as compose_final.py: scene captions that fade, the honesty label on the counter scenes,
a fade in and out, a silent stereo AAC track. It writes the cut's own timeline (scene starts in the cut) for the SRT.

Input (inside the helper container): <capture>/base.mp4 (the capture assembled at constant 30 fps, no overlays) and
<capture>/timeline.json.
Make base.mp4 first (inside the helper container, in <capture>):
  ffmpeg -f concat -safe 0 -i frames.ffconcat -vf 'fps=30,scale=1920:1080,format=yuv420p' -c:v libx264 -preset veryfast -crf 16 -an base.mp4
Usage (host, Git Bash: prefix MSYS_NO_PATHCONV=1):
  python cut_main.py kaira-ffmpeg /raw/main-smooth /repo/artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4 \
         E:/Kaira-R10-Hardening/artifacts/submission/KAIRA_MAIN_DEMO_FINAL_timeline.json
"""
import json
import os
import subprocess
import sys

container, cap, out, tl_out = sys.argv[1:5]
env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
tl = json.loads(subprocess.run(["docker", "exec", container, "cat", f"{cap}/timeline.json"], env=env,
                               capture_output=True, text=True, check=True).stdout)
total = float(tl["total_s"])
X = 0.2  # dissolve length
# (start, end) in source seconds: still holds removed (scene: what stays on screen before and after the cut)
CUTS = [(13.5, 16.0),    # M1: Kaira's page, orb idle
        (92.5, 98.0),    # M5: "Business updated" card stays readable for ~8 s before the cut
        (113.5, 117.8),  # M6: the opened ₹152 order
        (126.5, 132.8),  # M7: the expanded decision with its evidence
        (145.5, 150.8),  # M8: the approved daily report in history
        (174.5, 180.8),  # M9: the refused price change
        (190.0, 192.8)]  # M10: memory list
keep, t = [], 0.0
for a, b in CUTS:
    keep.append((t, a))
    t = b
keep.append((t, total))


def remap(s: float) -> float:
    """source time -> cut time (inside a kept part)"""
    out_t = 0.0
    for i, (a, b) in enumerate(keep):
        if s <= b:
            return out_t + max(0.0, s - a)
        out_t += (b - a) - X
    return out_t


new_total = sum(b - a for a, b in keep) - X * (len(keep) - 1)
COUNTER = {"M3", "M4"}
FONT = "fontfile=/usr/share/fonts/opentype/inter/Inter-Medium.otf"


def esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\u2019").replace("%", "\\%").replace(",", "\\,")


def fade(a: float, b: float, f: float = 0.45) -> str:
    return (f"if(lt(t\\,{a:.2f})\\,0\\,if(lt(t\\,{a + f:.2f})\\,(t-{a:.2f})/{f}\\,"
            f"if(lt(t\\,{b - f:.2f})\\,1\\,if(lt(t\\,{b:.2f})\\,({b:.2f}-t)/{f}\\,0))))")


scenes = []
for s in tl["scenes"]:
    scenes.append({**s, "start_s": round(remap(s["start_s"]), 3), "end_s": round(remap(s["end_s"]), 3),
                   "source_start_s": s["start_s"]})

parts = [f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS,fps=30,settb=1/30[p{i}]" for i, (a, b) in enumerate(keep)]
chain, acc, off = [], "p0", 0.0
for i in range(1, len(keep)):
    off += (keep[i - 1][1] - keep[i - 1][0]) - X
    nxt = f"x{i}"
    chain.append(f"[{acc}][p{i}]xfade=transition=fade:duration={X}:offset={off:.3f}[{nxt}]")
    acc = nxt
fx = []
for s in scenes:
    if s["id"] == "M11":
        continue
    a = s["start_s"] + 0.5
    fx.append(f"drawtext={FONT}:text='{esc(s['title'])}':x=56:y=h-112:fontsize=30:fontcolor=0xf2f4f8:"
              f"box=1:boxcolor=0x0b0e14@0.80:boxborderw=18|26:alpha='{fade(a, a + 3.4)}'")
    if s["id"] in COUNTER:
        fx.append(f"drawtext={FONT}:text='Lines typed into the Speak box for this recording (no live microphone)':"
                  f"x=w-tw-56:y=h-104:fontsize=22:fontcolor=0xf2b24c:box=1:boxcolor=0x0b0e14@0.78:boxborderw=12|18:"
                  f"alpha='{fade(s['start_s'] + 0.3, s['end_s'] - 0.2)}'")
fx += ["fade=t=in:st=0:d=0.8", f"fade=t=out:st={new_total - 1.4:.2f}:d=1.2", "format=yuv420p"]
graph = ";".join(parts + chain + [f"[{acc}]{','.join(fx)}[v]"])
stem = out.rsplit(".", 1)[0]
script = (
    f"mkdir -p $(dirname '{out}') && cd {cap} && ffmpeg -y -v error -i base.mp4 "
    f"-f lavfi -i anullsrc=channel_layout=stereo:sample_rate=48000 -filter_complex \"{graph}\" "
    f"-map '[v]' -map 1:a -t {new_total:.2f} -c:v libx264 -preset slow -crf 17 -r 30 -movflags +faststart "
    f"-c:a aac -b:a 128k '{out}' && ffmpeg -y -v error -ss 9 -i '{out}' -frames:v 1 '{stem}_poster.png'"
)
r = subprocess.run(["docker", "exec", container, "sh", "-c", script], env=env)
if r.returncode == 0:
    with open(tl_out, "w", encoding="utf-8") as f:
        json.dump({"mode": "main-cut", "source": "main capture, KAIRA_MAIN_DEMO_timeline.json", "cuts_source_s": CUTS,
                   "dissolve_s": X, "total_s": round(new_total, 2), "scenes": scenes}, f, indent=2)
    print(f"cut total {new_total:.2f}s")
sys.exit(r.returncode)
