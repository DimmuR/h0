#!/usr/bin/env bash
# convert.sh <in.webm> <out.mp4> [speed=2] [trim_seconds=2]
# Writes <out.mp4> at the given speed and <out>-1x.mp4 at normal speed, both with the
# first seconds (the blank page before the first paint) cut.
set -euo pipefail
export LC_ALL=C
in=$1 out=$2 speed=${3:-2} trim=${4:-2}
enc=(-c:v libx264 -crf 20 -pix_fmt yuv420p -movflags +faststart -an)
ffmpeg -v error -y -ss "$trim" -i "$in" "${enc[@]}" "${out%.mp4}-1x.mp4"
ffmpeg -v error -y -ss "$trim" -i "$in" -vf "setpts=PTS/$speed,fps=30" "${enc[@]}" "$out"
for f in "$out" "${out%.mp4}-1x.mp4"; do
  d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f")
  printf '%s  %.1fs  %s\n' "$f" "$d" "$(du -h "$f" | cut -f1)"
done
