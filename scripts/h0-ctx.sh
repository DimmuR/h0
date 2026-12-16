#!/usr/bin/env bash
# Resolve the h0 context for the current directory and print it as KEY=value lines.
# Every h0 skill runs this first (its "preamble").
#
#   h0-ctx.sh                          project only: H0, MAIN, CTX, PROFILE, LESSONS
#                                        (h0-init, h0-hub, h0-cleanup, reviews of a PR),
#                                        and HAS_REVIEW_RULES, HAS_ADR, HAS_GLOSSARY,
#                                        HAS_APP_MAP, HAS_BEHAVIOUR, HAS_WORDS (+ HAS_WORK_GLOSSARY, HAS_CORE
#                                        with a WORK): 1 when that optional file exists, else 0;
#                                        with a task folder TASK_FILES (its optional files that
#                                        exist: notes.md, ledger.md, …) and HAS_MAILBOX
#   h0-ctx.sh --task <task-id>         + TASK (its task.json), TASK_DIR, KIND, STAGE, STATUS,
#                                        TARGET, LANE, WT, BRANCH, DB (h0-task.py env); WORK
#                                        when it sits in a work folder; CHANGE_DIR and
#                                        CHANGE_ID for a change task (its own folder) and
#                                        for a feedback or restack task (the change task's
#                                        folder it sits under). Every stage skill resolves
#                                        this way
#   h0-ctx.sh --change <change-id>     + WORK, TASK_DIR, CHANGE_DIR, CHANGE_ID (the change
#                                        task's folder must exist): a review of a change's
#                                        plan or code named by its change id
#   h0-ctx.sh --issue <n>              + the roadmap entry whose `issue:` is <n>, or the
#                                        single-task work folder whose feature.md names it
#                                        (h0-queue.py resolve and h0-refine's "already set up")
#   h0-ctx.sh --create <change-id> [--work <work-id>] [--title <text>]
#                                      create the change task's folder and task.md (and a
#                                      standalone work folder of kind `small` when --work
#                                      is not given), then resolve (h0-refine, before it
#                                      writes the task's task.json)
#
# _h0_context is found by walking up from the current directory, then next to the main
# checkout of the current git repository (worktrees carry a symlink, or none at all).
# Exit codes: 0 ok, 2 usage, 3 no _h0_context, 4 task not found / ambiguous / archived.
set -euo pipefail
case "${1:-}" in -h|--help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"; exit 0 ;; esac

H0=$(cd -P "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
die() { echo "$1" >&2; exit "${2:-2}"; }

find_ctx() {
  local d=$PWD
  while [ "$d" != / ]; do
    [ -d "$d/_h0_context" ] && { (cd -P "$d/_h0_context" && pwd); return; }
    d=$(dirname "$d")
  done
  local common
  common=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || return 1
  [ -d "$(dirname "$common")/_h0_context" ] && (cd -P "$(dirname "$common")/_h0_context" && pwd)
}

mode= arg= work= title=
while [ $# -gt 0 ]; do
  case "$1" in
    --change|--issue|--create|--task) mode=${1#--}; arg=${2:?"$1 needs a value"}; shift 2 ;;
    --work) work=${2:?}; shift 2 ;;
    --title) title=${2:?}; shift 2 ;;
    *) die "unknown argument: $1" ;;
  esac
done

CTX=$(find_ctx) || true
[ -n "${CTX:-}" ] || die "no _h0_context found from $PWD (run /h0-init)" 3
MAIN=$(dirname "$CTX")

kebab='^[a-z0-9]+(-[a-z0-9]+)*$'   # may start with a ticket number: 3443-bank-feed-…
today=$(date +%F)

if [ "$mode" = create ]; then
  [[ $arg =~ $kebab ]] || die "change-id \"$arg\" is not kebab-case"
  [[ -z $work || $work =~ $kebab ]] || die "work id \"$work\" is not kebab-case"
  existing=$(find "$CTX/work" "$CTX/archive" -mindepth 3 -maxdepth 4 -type d -path "*/tasks/$arg" 2>/dev/null | head -1 || true)
  [ -z "$existing" ] || die "change \"$arg\" already exists at $existing" 4
  w=${work:-$arg}
  mkdir -p "$CTX/work/$w/tasks/$arg"
  if [ ! -f "$CTX/work/$w/feature.md" ]; then
    cat >"$CTX/work/$w/feature.md" <<EOF
---
id: $w
kind: small
status: in-progress
created: $today
updated: $today
tracker:
---

# ${title:-$w}

Standalone work with one task (\`$arg\`), created by h0-ctx.sh.
EOF
  fi
  [ -f "$CTX/work/$w/tasks/$arg/task.md" ] || cat >"$CTX/work/$w/tasks/$arg/task.md" <<EOF
# ${title:-$arg}

Created $today by h0-ctx.sh. Outcome, acceptance criteria and sources come from h0-refine.
EOF
  mode=change
fi

CHANGE_DIR= WORK= CHANGE_ID= TASK_LINES= TASK_DIR=
case "$mode" in
  change)
    hits=()
    while IFS= read -r h; do hits+=("$h"); done < <(find "$CTX/work" -mindepth 3 -maxdepth 3 -type d -path "*/tasks/$arg" 2>/dev/null)
    if [ ${#hits[@]} -eq 0 ]; then
      a=$(find "$CTX/archive" -type d -path "*/tasks/$arg" 2>/dev/null | head -1 || true)
      [ -n "$a" ] && die "change \"$arg\" is archived ($a)" 4
      die "no task \"$arg\" under $CTX/work/*/tasks/" 4
    fi
    [ ${#hits[@]} -eq 1 ] || die "change \"$arg\" is ambiguous: ${hits[*]}" 4
    CHANGE_DIR=${hits[0]} TASK_DIR=${hits[0]}
    ;;
  issue)
    found=$(python3 -I - "$H0/scripts" "$CTX" "$arg" <<'PY'
import glob, re, sys
sys.path.insert(0, sys.argv[1])
from h0_roadmap import YAML_BLOCK, yaml_fields
ctx, issue = sys.argv[2], sys.argv[3].lstrip("#")
hits = []
for path in sorted(glob.glob(f"{ctx}/work/*/roadmap.md")):
    work = path.split("/")[-2]
    for block in YAML_BLOCK.findall(open(path).read()):
        entry = yaml_fields(block)
        if entry.get("issue", "").lstrip("#") == issue:
            hits.append(f"{work} {entry.get('change_id') or '-'} {entry.get('id') or '-'}")
# Single-task work folders (small changes, bugs) have no roadmap: their feature.md
# frontmatter carries `issue:` and `change_id:`.
for path in sorted(glob.glob(f"{ctx}/work/*/feature.md")):
    work = path.split("/")[-2]
    m = re.match(r"---\n(.*?)\n---", open(path).read(), re.S)
    meta = yaml_fields(m.group(1)) if m else {}
    if meta.get("issue", "").lstrip("#") == issue and meta.get("change_id"):
        hits.append(f"{work} {meta['change_id']} -")
print("\n".join(hits))
PY
)
    [ -n "$found" ] || die "issue $arg is in no $CTX/work/*/roadmap.md or single-task feature.md" 4
    [ "$(wc -l <<<"$found")" -eq 1 ] || die "issue $arg is in several roadmap entries: $found" 4
    read -r w c rid <<<"$found"
    [ "$c" != - ] || die "roadmap entry $rid (issue $arg) has no change_id" 4
    CHANGE_DIR=$CTX/work/$w/tasks/$c TASK_DIR=$CTX/work/$w/tasks/$c
    [ "$rid" = - ] || echo "ROADMAP_ID=$rid"
    [ -d "$TASK_DIR" ] || echo "TASK_MISSING=1"
    ;;
  task)
    TASK_LINES=$(python3 -I "$H0/scripts/h0-task.py" --ctx "$CTX" env "$arg") || exit $?
    TASK_DIR=$(sed -n 's/^TASK_DIR=//p' <<<"$TASK_LINES")
    kind=$(sed -n 's/^KIND=//p' <<<"$TASK_LINES")
    rel=${TASK_DIR#"$CTX"/work/}
    case "$TASK_DIR" in
      "$CTX"/work/*/tasks/*/feedback/*|"$CTX"/work/*/tasks/*/restack/*) CHANGE_DIR=$CTX/work/$(cut -d/ -f1-3 <<<"$rel") ;;
      "$CTX"/work/*/tasks/*) if [ "$kind" = change ]; then CHANGE_DIR=$TASK_DIR; else WORK=$CTX/work/${rel%%/*}; fi ;;
    esac
    ;;
esac

if [ -n "$CHANGE_DIR" ]; then
  case "$CHANGE_DIR" in "$CTX"/archive/*) die "change is archived ($CHANGE_DIR)" 4 ;; esac
  # <ctx>/work/<work>/tasks/<change>
  rel=${CHANGE_DIR#"$CTX"/work/}
  WORK=$CTX/work/${rel%%/*}
  CHANGE_ID=$(cut -d/ -f3 <<<"$rel")
fi

echo "H0=$H0"
echo "MAIN=$MAIN"
echo "CTX=$CTX"
echo "PROFILE=$CTX/project/profile.md"
echo "LESSONS=$CTX/project/lessons.md"
[ -f "$CTX/project/profile.md" ] || echo "WARNING=no profile.md: generic defaults only"
has() { if compgen -G "$1" >/dev/null; then echo 1; else echo 0; fi; }
echo "HAS_REVIEW_RULES=$(has "$CTX/project/review-rules/README.md")"
echo "HAS_ADR=$(has "$CTX/adr/*.md")"
echo "HAS_GLOSSARY=$(has "$CTX/project/glossary.md")"
echo "HAS_APP_MAP=$(has "$CTX/project/app-map.yaml")"
echo "HAS_BEHAVIOUR=$(has "$CTX/project/behaviour/*.yaml")"
echo "HAS_WORDS=$(has "$CTX/project/words.md")"
[ -z "$WORK" ] || echo "WORK=$WORK"
if [ -n "$CHANGE_DIR" ]; then
  echo "CHANGE_DIR=$CHANGE_DIR"
  echo "CHANGE_ID=$CHANGE_ID"
fi
[ -z "$WORK" ] || echo "HAS_WORK_GLOSSARY=$(has "$WORK/glossary.md")"
[ -z "$WORK" ] || echo "HAS_CORE=$(has "$WORK/core.md")"
if [ -n "$TASK_LINES" ]; then echo "$TASK_LINES"; elif [ -n "$TASK_DIR" ]; then echo "TASK_DIR=$TASK_DIR"; fi
if [ -n "$TASK_DIR" ]; then
  files=""
  for f in notes.md questions.md decisions.md ledger.md follow-ups.md phase-notes.md ac-matrix.md plan.md \
           proof.md handover.md frame.md feedback.md roadmap.url; do
    [ -e "$TASK_DIR/$f" ] && files="$files $f"
  done
  echo "TASK_FILES=${files# }"
  echo "HAS_MAILBOX=$(has "$CTX/mailbox/$(basename "$TASK_DIR").jsonl")"
fi
