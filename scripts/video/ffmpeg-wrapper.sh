#!/bin/bash
# Stands in for Playwright's bundled ffmpeg, which segfaults here: uses the system
# ffmpeg, at a sharper bitrate than Playwright's 1M.
args=()
for a in "$@"; do [ "$a" = "1M" ] && a="8M"; args+=("$a"); done
exec /usr/bin/ffmpeg "${args[@]}"
