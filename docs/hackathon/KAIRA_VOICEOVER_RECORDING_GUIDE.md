# Recording the Kaira voice-over (owner's own voice)

This guide is for recording **your own voice** over the final submission video and mixing it in with FFmpeg. Do not use
any synthetic or AI voice. The video's audio track is silent on purpose, so that your narration can replace it.

| | |
|---|---|
| Video | `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4`: 172.5 s (2:52.5), 1920×1080, 30 fps, H.264, silent stereo AAC 48 kHz |
| What to read | KAIRA_VOICEOVER_SCRIPT.md: 11 slots, 281 words |
| Slot times | `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_timeline.json` |
| Subtitles (prompter) | `artifacts/submission/KAIRA_MAIN_DEMO_FINAL.srt`: 22 cues |
| What is on screen | KAIRA_SHOT_LIST.md |

Every command below was tested on this video with FFmpeg 7.1 (in the `kaira-ffmpeg` helper container), using
sine-tone placeholder takes. No speech was synthesised.

## 1. Setup

- **Room:** quiet, with soft furnishings; no fan, AC hum or music. Close the window. Put your phone on silent.
- **Microphone:** a USB microphone or a phone's voice-memo app, 15–20 cm from your mouth and slightly off-axis to avoid
  pops. Wired earphones let you hear the video without it bleeding into the microphone.
- **Software:** Audacity (free) or any recorder that saves WAV. Set the project rate to **48000 Hz**. Mono is fine;
  the mix converts it to stereo. Set the input level so normal speech peaks around −12 dBFS and never clips.
- **Prompter:** open the silent video in VLC and load the SRT (*Subtitle → Add subtitle file*). The subtitles then
  show each sentence at the moment it should be spoken.
- **Test:** record 10 seconds, listen back on earphones, and fix any hum or echo before you start.

## 2. Pacing per slot

Read naturally at about **140–150 words per minute**. Speech should start about 0.6 s after each scene starts (when its
subtitle appears) and stop before the next scene. The mix in section 4 places each take 0.3 s after the scene start, so
leave **about 0.3 s of silence at the start of each take**.

| Slot | Scene | Starts at | Scene length | Max take length (with 0.3 s lead) | Words | Spoken at 145 wpm | Land these words on the picture |
|---|---|---|---|---|---|---|---|
| 1 | M1 | 00:00.0 | 14.3 s | 13.7 s | 30 | 12.4 s | "its orb" while Kaira's page shows the large orb (from 00:09.5). **Tightest slot**: keep moving |
| 2 | M2 | 00:14.3 | 19.0 s | 18.4 s | 33 | 13.7 s | "Deeper analysis waits in tabs" as the tabs are clicked (00:21–00:28) |
| 3 | M3 | 00:33.3 | 20.0 s | 19.4 s | 36 | 14.9 s | "typed into that same box" while line 2 is typed (00:47–00:51) |
| 4 | M4 | 00:53.3 | 24.0 s | 23.4 s | 32 | 13.2 s | Take your time: "changes nothing yet" over the Pending proposal (from 01:09) |
| 5 | M5 | 01:17.3 | 12.3 s | 11.7 s | 23 | 9.5 s | "one hundred fifty-two" near the *Business updated* card (01:21.6). Numbers take longer to say; don't rush them |
| 6 | M6 | 01:29.6 | 15.5 s | 14.9 s | 21 | 8.7 s | "the order links back" when the order opens (about 01:40) |
| 7 | M7 | 01:45.1 | 8.5 s | 7.9 s | 16 | 6.6 s | **Tight**: start promptly |
| 8 | M8 | 01:53.6 | 12.5 s | 11.9 s | 24 | 9.9 s | "approves the exact terms" around the *Approve these terms* click (01:59) |
| 9 | M9 | 02:06.1 | 23.5 s | 22.9 s | 42 | 17.4 s | Pause briefly after "running low" so that "refuses to change a price" lands on the refusal (about 02:24) |
| 10 | M10 | 02:29.6 | 9.0 s | 8.4 s | 12 | 5.0 s | Calm; plenty of room |
| 11 | M11 | 02:38.6 | 13.0 s* | 12.0 s | 12 | 5.0 s | Slow and warm; finish before the fade to black (02:51.1) |

\* The video runs on to 02:52.5, but it fades to black from 02:51.1.

Stick to the words in the script. In particular, **do not say** that the counter lines are being spoken live or picked
up by speech recognition (they are typed, and the screen says so). Do not mention payments, customer credit or expenses
(not implemented), and do not say the app is live or deployed (it is not). The ₹152 is **revenue**, not a payment
collected or profit.

## 3. Choose one way to record

### A. One continuous take (simplest)

1. Start the recorder, wait 2 seconds, then press play on the silent video in VLC with the SRT loaded.
2. Read each subtitle as it appears. If you fluff a line, carry on; you can redo just that slot with method B.
3. Stop after the video ends.
4. Find where the video started in your recording: the first word should come about 0.6 s after you pressed play.
   Trim the lead-in so the file starts at the video's 0:00. For example, if your first word is at 2.95 s, cut the first
   2.35 s:
   `ffmpeg -ss 2.35 -i take.wav -ar 48000 narration.wav`
5. Mix it in with command (a).

### B. One take per slot (most control)

1. Record 11 files named `slot01.wav` … `slot11.wav`. Each should start with about 0.3 s of silence and stay under
   *Max take length* in the table above.
2. Retake any slot freely. Trim trailing silence, but keep the 0.3 s at the start.
3. Mix them with command (b), which places each take at its slot start.

## 4. Mixing commands

Run these in Git Bash (or any POSIX shell) in a folder that holds `KAIRA_MAIN_DEMO_FINAL_SILENT.mp4` and your audio. You
can also use the helper container, where the repo is mounted at `/repo` and `E:\kaira-video-raw` at `/raw`:
`MSYS_NO_PATHCONV=1 docker exec -it kaira-ffmpeg sh`. Do the work on E: (see KAIRA_DEMO_RUNBOOK.md, *Storage*).

### (a) Replace the silent track with one narration file (WAV or MP3)

```bash
ffmpeg -i KAIRA_MAIN_DEMO_FINAL_SILENT.mp4 -i narration.wav \
  -map 0:v -map 1:a -c:v copy -af apad -c:a aac -b:a 160k -ar 48000 -shortest -movflags +faststart \
  KAIRA_MAIN_DEMO_FINAL.mp4
```

- `-map 0:v -map 1:a` takes the picture from the video and the sound from your file; the silent track is dropped.
- `-c:v copy` keeps the picture bit-for-bit, with no re-encode.
- `-c:a aac -b:a 160k -ar 48000` encodes the voice as 48 kHz AAC.
- **`-af apad` is needed.** With `-shortest` alone, a narration file shorter than 172.5 s cuts the video short (tested:
  a 160 s file gave a 160 s video). `apad` pads the voice with silence, and `-shortest` then ends the output exactly at
  the video's 172.5 s.
- `-movflags +faststart` lets the video start playing before it has fully downloaded.
- This command does not change loudness. To bring a single file to about −16 LUFS, use
  `-af "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,apad"` in place of `-af apad`.

### (b) Place per-slot takes at their slot starts, mix and normalise

The delays are each scene's `start_s` from `KAIRA_MAIN_DEMO_FINAL_timeline.json`, plus 0.3 s, in milliseconds. With the
0.3 s of silence at the head of each take, speech starts about 0.6 s into each scene, together with its subtitle.

| Slot | Scene start (s) | `adelay` (ms) |
|---|---|---|
| 1 | 0.000 | 300 |
| 2 | 14.302 | 14602 |
| 3 | 33.303 | 33603 |
| 4 | 53.316 | 53616 |
| 5 | 77.317 | 77617 |
| 6 | 89.621 | 89921 |
| 7 | 105.124 | 105424 |
| 8 | 113.627 | 113927 |
| 9 | 126.135 | 126435 |
| 10 | 149.638 | 149938 |
| 11 | 158.639 | 158939 |

```bash
ffmpeg -y -i KAIRA_MAIN_DEMO_FINAL_SILENT.mp4 \
  -i slot01.wav -i slot02.wav -i slot03.wav -i slot04.wav -i slot05.wav -i slot06.wav \
  -i slot07.wav -i slot08.wav -i slot09.wav -i slot10.wav -i slot11.wav \
  -filter_complex "\
[1:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=300[a1];\
[2:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=14602[a2];\
[3:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=33603[a3];\
[4:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=53616[a4];\
[5:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=77617[a5];\
[6:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=89921[a6];\
[7:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=105424[a7];\
[8:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=113927[a8];\
[9:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=126435[a9];\
[10:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=149938[a10];\
[11:a]aformat=sample_rates=48000:channel_layouts=mono,adelay=158939[a11];\
[a1][a2][a3][a4][a5][a6][a7][a8][a9][a10][a11]amix=inputs=11:normalize=0:duration=longest,\
loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo,apad[a]" \
  -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 160k -ar 48000 -shortest -movflags +faststart \
  KAIRA_MAIN_DEMO_FINAL.mp4
```

- Each take is first converted to 48 kHz mono, so `adelay` needs one value and mixed formats (44.1 kHz phone audio,
  stereo files) are handled.
- `amix … normalize=0` sums the takes without lowering each one's volume. They never overlap if each take respects its
  maximum length.
- `loudnorm=I=-16:TP=-1.5:LRA=11` brings the whole track to about −16 LUFS with true peaks at or below −1.5 dBTP. The
  test mix measured −15.9 LUFS. loudnorm resamples internally, so `aresample=48000` restores 48 kHz.
- `apad` and `-shortest` make the output exactly as long as the video (tested: 172.5 s video, 172.5 s audio, each take
  starting at its exact offset).
- If you recorded MP3 or M4A, just change the file names; FFmpeg decodes them the same way.

**Check the loudness** (the `I:` line should read about −16 LUFS, and `Peak` should be −1.5 dBFS or lower):

```bash
ffmpeg -hide_banner -nostats -i KAIRA_MAIN_DEMO_FINAL.mp4 -vn -af ebur128=peak=true -f null - 2>&1 | grep -A14 Summary
```

For a precise result, use two-pass loudnorm. Run the mix once with
`loudnorm=I=-16:TP=-1.5:LRA=11:print_format=summary` and `-f null -` as the output, then put the measured values
(`measured_I`, `measured_TP`, `measured_LRA`, `measured_thresh`, `offset`) into the second run's `loudnorm` with
`linear=true`.

### (c) Subtitles: soft track or burned in

**Soft subtitle track** (mov_text). The viewer can switch it on or off. The video is not re-encoded:

```bash
ffmpeg -i KAIRA_MAIN_DEMO_FINAL.mp4 -i KAIRA_MAIN_DEMO_FINAL.srt \
  -map 0:v -map 0:a -map 1:s -c:v copy -c:a copy -c:s mov_text \
  -metadata:s:s:0 language=eng -metadata:s:s:0 title=English -disposition:s:0 0 \
  KAIRA_MAIN_DEMO_FINAL_subtitled.mp4
```

Use `-disposition:s:0 default` instead if the subtitles should be on by default. Some upload sites ignore embedded
tracks; YouTube and similar sites accept the `.srt` uploaded separately, which is usually the better route.

**Burned in** (always visible; re-encodes the picture). These style values sit just above the scene captions and the
amber honesty label, checked on a frame from M3:

```bash
ffmpeg -i KAIRA_MAIN_DEMO_FINAL.mp4 \
  -vf "subtitles=KAIRA_MAIN_DEMO_FINAL.srt:force_style='FontName=Inter,FontSize=13,PrimaryColour=&H00F8F4F2,OutlineColour=&H00140E0B,BorderStyle=3,Outline=1,Shadow=0,MarginV=40'" \
  -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p -c:a copy -movflags +faststart \
  KAIRA_MAIN_DEMO_FINAL_burned.mp4
```

This needs an FFmpeg build with libass, which the helper container has. If the Inter font is not installed, libass
falls back to another sans-serif font. Run the command from the folder that holds the SRT, because Windows drive
letters in the `subtitles=` path need extra escaping.

**If you changed any words while recording**, edit the *Narration* column in KAIRA_VOICEOVER_SCRIPT.md first, then
regenerate the SRT from the repo root:
`python docs/hackathon/video/make_srt.py artifacts/submission/KAIRA_MAIN_DEMO_FINAL_timeline.json artifacts/submission/KAIRA_MAIN_DEMO_FINAL.srt`

## 5. Final checks

1. Run `ffprobe -v error -show_entries format=duration:stream=codec_name,sample_rate,channels -of compact KAIRA_MAIN_DEMO_FINAL.mp4`.
   It should show a 172.5 s duration, h264, and aac at 48000 Hz with 2 channels.
2. Watch the whole video with sound on earphones and on laptop speakers. Check that no slot runs into the next scene's
   caption, that there are no clicks at take boundaries, and that the last words end before the fade (02:51.1).
3. Check the loudness (about −16 LUFS) with the `ebur128` command above.
4. Check that the subtitles match what you actually said.
5. Keep your raw takes. Keep the silent master unchanged so that you can always remix.
