#!/usr/bin/env bash
# frames.sh <video> <dir> [count=8]
# Extracts evenly spaced stills (plus the last frame) to check a take before showing it.
set -euo pipefail
export LC_ALL=C
v=$1 dir=$2 n=${3:-8}
mkdir -p "$dir"
d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$v")
for i in $(seq 0 $((n - 1))); do
  t=$(awk -v d="$d" -v i="$i" -v n="$n" 'BEGIN{printf "%.2f", d*(i+0.5)/n}')
  ffmpeg -v error -y -ss "$t" -i "$v" -frames:v 1 -vf scale=960:-1 "$dir/f$(printf %02d "$i")-${t}s.png"
done
ffmpeg -v error -y -sseof -0.3 -i "$v" -frames:v 1 -vf scale=960:-1 "$dir/last.png"
ls "$dir"
