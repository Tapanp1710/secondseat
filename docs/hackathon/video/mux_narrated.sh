set -e
apt-get update -qq >/dev/null && apt-get install -y -qq --no-install-recommends ffmpeg >/dev/null
cd /w
S="1040 19111 44212 63440 79265 100888 120578"
i=0; F=""; IN=""
for s in $S; do i=$((i+1)); IN="$IN -i seg$i.wav"; F="$F[$i:a]adelay=${s}|${s},aresample=48000[a$i];"; done
MIX=""; for j in 1 2 3 4 5 6 7; do MIX="$MIX[a$j]"; done
ffmpeg -hide_banner -loglevel error -y -i video/screen.webm $IN -filter_complex "${F}${MIX}amix=inputs=7:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]" \
  -map 0:v -map "[aout]" -c:v libx264 -preset medium -crf 22 -pix_fmt yuv420p -r 25 -c:a aac -b:a 128k -movflags +faststart -shortest kaira-narrated.mp4
ffprobe -v error -show_entries format=duration:stream=codec_name,width,height,sample_rate,channels -of default=nw=1 kaira-narrated.mp4
