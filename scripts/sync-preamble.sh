#!/usr/bin/env bash
# Keep the shared blocks of every h0 skill in sync, between its marker lines:
#   <!-- h0:load <kinds> --> ... <!-- /h0:load -->              (templates/load.md, filled with one
#       "read this file" line per kind: preamble, stage-protocol, question-format; the files
#       themselves are read at run time, so they survive a context compaction)
#   <!-- h0:preamble-blind --> ... <!-- /h0:preamble-blind -->  (templates/preamble-blind.md, inline)
# A skill gets its markers once by hand, right after its H1 title.
#   sync-preamble.sh [--check]    --check: exit 1 if any skill is out of date or too big, change nothing
# Size gate: a skill (front matter included) over MAX_SKILL characters is cut when Claude Code
# re-attaches it after a compaction, so --check fails on it; a `references/<file>` a skill names
# must exist.
set -euo pipefail
case "${1:-}" in -h|--help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"; exit 0 ;; esac
H0=$(cd -P "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
MAX_SKILL=${MAX_SKILL:-18000}
check=${1:-}
stale=0
for f in "$H0"/skills/h0-*/SKILL.md; do
  new=$(python3 -I - "$f" "$H0/templates" <<'PY'
import re, sys
path, tdir = sys.argv[1], sys.argv[2]
s = open(path, encoding="utf-8").read()
READS = {
    "preamble": "`$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules",
    "stage-protocol": "`$H0/templates/stage-protocol.md`: how a task stage starts, works and ends",
    "question-format": "`$H0/templates/question-format.md`: how decisions are put to the user (before the first question)",
}
INSIDE = r"(?:(?!<!-- h0:load |<!-- h0:preamble-blind -->).)*?"
load = open(f"{tdir}/load.md", encoding="utf-8").read().rstrip("\n")


def fill(m):
    kinds = m.group(1).split()
    bad = [k for k in kinds if k not in READS]
    if bad:
        sys.exit(f"{path}: unknown h0:load kind {', '.join(bad)}")
    reads = "\n".join(f"   - {READS[k]};" for k in kinds)
    return f"<!-- h0:load {m.group(1)} -->\n" + load.replace("{reads}", reads.rstrip(";") + ".") + "\n<!-- /h0:load -->"


s = re.sub(rf"<!-- h0:load ([a-z -]+) -->\n(?:{INSIDE}\n)?<!-- /h0:load -->", fill, s, flags=re.S)
body = open(f"{tdir}/preamble-blind.md", encoding="utf-8").read().rstrip("\n")
s = re.sub(rf"(<!-- h0:preamble-blind -->\n)(?:{INSIDE}\n)?(<!-- /h0:preamble-blind -->)",
           lambda m: m.group(1) + body + "\n" + m.group(2), s, flags=re.S)
sys.stdout.write(s)
PY
)
  if [ "$new" != "$(cat "$f")" ]; then
    stale=1
    if [ "$check" = --check ]; then echo "stale: $f"; else printf '%s\n' "$new" >"$f"; echo "synced: $f"; fi
  fi
  size=$(wc -c <"$f")
  if [ "$size" -gt "$MAX_SKILL" ]; then
    echo "too big: $f ($size > $MAX_SKILL characters; move a section to references/)"
    [ "$check" = --check ] && stale=1
  fi
  dir=$(dirname "$f")
  for ref in $(grep -oE 'references/[A-Za-z0-9_.-]+\.md' "$f" | sort -u); do
    if [ ! -f "$dir/$ref" ] && ! compgen -G "$H0/skills/*/$ref" >/dev/null; then
      echo "missing: $f names $ref"
      [ "$check" = --check ] && stale=1
    fi
  done
done
[ "$check" = --check ] && exit $stale
grep -L -e 'h0:load' -e 'h0:preamble-blind' "$H0"/skills/h0-*/SKILL.md | sed 's/^/no shared-block markers: /' || true
