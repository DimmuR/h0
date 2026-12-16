#!/usr/bin/env bash
# preflight.sh <web> <api|-> <node_path> [chrome=/usr/bin/google-chrome]
# Checks what a recording needs and prints the fix for what is missing.
web=$1 api=$2 nm=$3 chrome=${4:-/usr/bin/google-chrome}
ok=1
fail() { echo "FAIL $*"; ok=0; }
[ -x "$chrome" ] && echo "ok   chrome $chrome" || fail "no $chrome (the profile's browser.executable)"
command -v ffmpeg >/dev/null && echo "ok   ffmpeg $(command -v ffmpeg)" || fail "no system ffmpeg"
command -v jq >/dev/null && echo "ok   jq" || fail "no jq (seed scripts use it)"
if NODE_PATH="$nm" node -e "require.resolve('playwright')" 2>/dev/null; then
  echo "ok   playwright $(NODE_PATH="$nm" node -p "require('playwright/package.json').version") (NODE_PATH=$nm)"
else
  fail "playwright not in $nm (the profile's browser.node_path; install the project's e2e dependencies)"
fi
here=$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)
for f in "$HOME"/.cache/ms-playwright/ffmpeg-*/ffmpeg-linux; do
  [ -e "$f" ] || continue
  if grep -q /usr/bin/ffmpeg "$f" 2>/dev/null; then echo "ok   ffmpeg wrapper $f"; else
    fail "$f is the bundled build (segfaults on some machines). Fix:
       mv $f $f.bundled && cp $here/ffmpeg-wrapper.sh $f && chmod +x $f"
  fi
done
code=$(curl -s -o /dev/null -w '%{http_code}' "$web/"); [[ $code =~ ^(200|30[0-9])$ ]] && echo "ok   frontend $web" || fail "frontend $web answered $code (stack not running?)"
if [ "$api" != "-" ]; then
  code=$(curl -s -o /dev/null -w '%{http_code}' "$api/"); [[ $code =~ ^[2-4][0-9][0-9]$ ]] && echo "ok   backend $api" || fail "backend $api answered $code (stack not running?)"
fi
[ $ok = 1 ] && echo "READY" || { echo "NOT READY"; exit 1; }
