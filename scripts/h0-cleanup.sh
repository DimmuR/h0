#!/usr/bin/env bash
# Remove what one h0 run created, exactly as its manifest lists it, newest first.
#
#   h0-cleanup.sh <run-dir> [--dry-run] [--with-undo]
#   h0-cleanup.sh --folder <_h0_context/work/<name>> [--dry-run]
#
# --folder removes a parked work folder (h0_finished lists one whose tasks were all dropped and
# that holds nothing in any manifest): only a folder right under <ctx>/work whose every task.json
# says dropped, never one with no task or holding a live git worktree.
#
# Manifest: <run-dir>/created.txt, written by the run. Its header names the main checkout
# (`main: <path>`; it must be the checkout that owns the run dir's _h0_context). The
# commands run here never come from the manifest: the database drop, cache flush and stack
# script are read from the project profile (<ctx>/project/profile.md: database.drop,
# cache.flush, stack.script). Older headers (drop_db:, stack_script:, cache_flush:) are
# ignored; a profile whose yaml blocks can't be read stops the cleanup (exit 2). Then one
# tab-separated line per thing created, appended as it is created:
#   worktree <path>      git worktree remove --force (never the main checkout); one holding
#                        uncommitted work is kept, its files listed, the line left open
#                        (untracked __pycache__ bytecode is not work)
#   branch <name>        git branch -D in <main>: only an h0 pointer branch (h0/<name> or
#                        h0-<kind>/<name>), never a product line's branch or any task's branch
#   product <name>       the run's branch: listed, never deleted here
#   db <name>            database.drop for <name> and its test copies: the profile's
#                        database.test_copies (default test_<DB>, test_<DB>_gw<N>; <DB> is
#                        <name>, <DB minus "x"> is <name> without its leading x, <N> is 0..31);
#                        <name> must match the profile's database.name_pattern prefix, or be a
#                        test copy of such a name (test_<prefix>…, its _gw<N> copies dropped too);
#                        never a name in database.forbidden, nothing when the pattern has no
#                        fixed start (it begins with a placeholder).
#                        Words after the name are a note ("(pytest -n 0 reuse-db)"), not part of
#                        it. A profile that makes no databases (no database.create, no .drop) has
#                        nothing to drop. Older manifests say `database` for `db`.
#   stack <name>         stack.script stop <name>, then remove <ctx>/stacks/<name>; a script that
#                        can't be run keeps both and leaves the line open
#   cache <index>        cache.flush for that index (an index a worktree or stack used); no
#                        cache.flush in the profile: the index is kept, the line done
#   dir <path>           rm -rf, only inside a listed worktree, inside the run dir, or
#                        at least three levels under /tmp; never the main checkout, the
#                        context, a live worktree or anything holding one. Already gone: done.
#   file <path>          older manifests: a file the run wrote (its report, a log, a probe):
#                        kept, never removed here; the line is done
#   undo <command>       anything else (a cache index, a container): run only with
#                        --with-undo, after the user has seen it in --dry-run. `kill <pid>`
#                        whose process ended, or whose pid now runs a program that mentions
#                        none of the run's worktrees or the run dir, is done: nothing of the
#                        run's is left to stop. Where that can't be seen (no /proc, no lsof), a
#                        live pid needs --with-undo.
# Lines done are rewritten as "# done <time> <line>", so a re-run skips them. Lines another
# run appended to the manifest meanwhile are kept as they are.
# Exit: 0 all done (or dry run), 1 something failed or was skipped, 2 bad arguments.
set -uo pipefail
case "${1:-}" in -h|--help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"; exit 0 ;; esac
die() { echo "$1" >&2; exit 2; }
rp() { python3 -I -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$1"; }  # realpath -m, also on macOS
[ $# -gt 0 ] || die "usage: h0-cleanup.sh <run-dir> [--dry-run] [--with-undo] | --folder <dir> [--dry-run]"
RUN=$1; shift
DRY= UNDO= FOLDER=
if [ "$RUN" = --folder ]; then FOLDER=${1:?--folder needs a folder}; shift; fi
for a in "$@"; do
  case "$a" in --dry-run) DRY=1 ;; --with-undo) UNDO=1 ;; *) die "unknown argument: $a" ;; esac
done

# a parked work folder: <ctx>/work/<name>, nothing live in it
if [ -n "$FOLDER" ]; then
  F=$(rp "$FOLDER")
  [ -d "$F" ] || { echo "gone: $F"; exit 0; }
  W=$(dirname "$F"); C=$(dirname "$W")
  [ "$(basename "$W")" = work ] && [ "$(basename "$C")" = _h0_context ] ||
    die "not a work folder (<ctx>/work/<name>): $F"
  M0=$(dirname "$C")
  if git -C "$M0" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p' |
    while read -r w; do case "$(rp "$w")/" in "$F"/*) echo x ;; esac; done | grep -q x; then
    echo "SKIP: $F holds a live git worktree" >&2; exit 1
  fi
  if ! left=$(python3 -I - "$F" <<'PY'
import glob, json, os, sys
paths = glob.glob(os.path.join(sys.argv[1], "**", "task.json"), recursive=True)
left = []
for p in sorted(paths):
    try:
        with open(p, encoding="utf-8") as f:
            t = json.load(f)
    except (OSError, ValueError):
        t = {}
    if not (isinstance(t, dict) and t.get("dropped")):
        left.append(f"{os.path.basename(os.path.dirname(p))} ({t.get('status', '?') if isinstance(t, dict) else '?'})")
print(", ".join(left) if paths else "no task in it")
sys.exit(1 if left or not paths else 0)
PY
  ); then
    echo "SKIP: $F holds work not dropped: $left" >&2; exit 1
  fi
  if [ -n "$DRY" ]; then echo "would: remove $F"; exit 0; fi
  rm -rf "$F" && echo "done: remove $F" || { echo "FAILED: remove $F" >&2; exit 1; }
  exit 0
fi
M=$RUN/created.txt
[ -f "$M" ] || die "no manifest: $M"
hdr() { sed -n "s/^$1: *//p" "$M" | head -1; }
MAIN=$(rp "$(hdr main)")
[ -d "$MAIN/.git" ] || die "manifest main: is not a main checkout: $MAIN"
RUNR=$(rp "$RUN")
CTX=$(rp "$MAIN/_h0_context")
case "$RUNR/" in "$CTX"/?*/) ;; *) die "run dir $RUNR is not inside $CTX (the manifest's main)" ;; esac

# Commands come from the profile, which the user owns, not from the run's manifest.
PROFILE=$CTX/project/profile.md
[ -f "$PROFILE" ] || die "no profile: $PROFILE"
prof=()
while IFS= read -r line; do prof+=("$line"); done < <(python3 -I - "$PROFILE" "$CTX" <<'PY'
import re, sys, yaml
text, ctx = open(sys.argv[1]).read(), sys.argv[2]
conf = {}
for block in re.findall(r"```ya?ml\n(.*?)```", text, re.S):
    conf.update(yaml.safe_load(block) or {})
def get(*keys):
    v = conf
    for k in keys:
        v = v.get(k) if isinstance(v, dict) else None
    return str(v or "").replace("<CTX>", ctx)
print(get("database", "drop").replace("<DB>", "{db}"))
print(get("database", "create"))
print(get("cache", "flush"))
print(get("stack", "script"))
print(re.split(r"<", get("database", "name_pattern"))[0])
copies = (conf.get("database") or {}).get("test_copies")
print("|".join(copies) if copies else "test_<DB>|test_<DB>_gw<N>")
print(" ".join(str(x) for x in (conf.get("database") or {}).get("forbidden") or []))
print("ok")
PY
)
[ "${prof[7]:-}" = ok ] || die "profile can't be read (its yaml blocks): $PROFILE"
DROP=${prof[0]:-} CREATE=${prof[1]:-} FLUSH=${prof[2]:-} STACK=${prof[3]:-} DBPREFIX=${prof[4]:-}
IFS='|' read -ra COPIES <<<"${prof[5]:-}"
FORBIDDEN=" ${prof[6]:-} "

copies_of() {  # copies_of <db>: the names of its test copies, one per line
  local db=$1 t n
  for t in "${COPIES[@]}"; do
    [[ $t == *"<DB"* ]] || { echo "SKIP: test copy template without <DB>: $t" >&2; continue; }
    while [[ $t =~ \<DB\ minus\ \"([a-z0-9_]*)\"\> ]]; do
      t=${t/"${BASH_REMATCH[0]}"/${db#"${BASH_REMATCH[1]}"}}
    done
    t=${t//<DB>/$db}
    if [[ $t == *"<N>"* ]]; then for n in $(seq 0 31); do echo "${t//<N>/$n}"; done
    else echo "$t"; fi
  done | grep -E '^[a-z0-9_]+$' | grep -vxF "$db"
}

# Linked worktrees of <main>, and those of them this manifest lists: a dir line may
# delete inside a listed one (not its parent folder).
live=$(git -C "$MAIN" worktree list --porcelain | sed -n 's/^worktree //p' | tail -n +2 |
  while read -r p; do rp "$p"; done)
roots=("$RUNR")
mine=("$RUNR")  # every worktree the run made (done or not) and the run dir: what its processes ran in
while IFS=$'\t' read -r kind val; do
  kind=${kind##* }  # "# done <time> worktree"
  [ "$kind" = worktree ] || continue
  r=$(rp "$val")
  mine+=("$r")
  grep -qxF "$r" <<<"$live" && roots+=("$r")
done <"$M"

ours() {  # ours <pid>: the process still runs, in or on something of the run's
  local pid=$1 where m
  if [ -d /proc/self ]; then
    [ -d "/proc/$pid" ] || return 1
    where="$(readlink "/proc/$pid/cwd" 2>/dev/null) $(tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null)"
  else  # macOS: no /proc
    ps -p "$pid" >/dev/null 2>&1 || return 1
    command -v lsof >/dev/null || return 0  # can't tell where it runs: the user decides with --with-undo
    where="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p') $(ps -o command= -p "$pid" 2>/dev/null)"
  fi
  for m in "${mine[@]}"; do [[ $where == *"$m"* ]] && return 0; done
  return 1
}

fail=0
act() {  # act <description> <cmd...>
  if [ -n "$DRY" ]; then echo "would: $1"; return 0; fi
  if "${@:2}" >/dev/null 2>&1; then echo "done: $1"; return 0; fi
  echo "FAILED: $1" >&2; return 1
}
under_allowed() {
  local p r; p=$(rp "$1")
  # never the checkout, the context, a live worktree, or a folder holding any of them
  for r in "$MAIN" "$CTX"; do case "$r/" in "$p"/*) return 1 ;; esac; done
  while IFS= read -r r; do case "$r/" in "$p"/*) return 1 ;; esac; done <<<"$live"
  case "$p/" in /tmp/?*/?*/?*/) return 0 ;; esac
  for r in "${roots[@]}"; do case "$p/" in "$r"/?*/) return 0 ;; esac; done
  return 1
}

handle() {  # handle <kind> <value>: 0 done, 1 failed or skipped
  local kind=$1 val=$2
  [ "$kind" = database ] && kind=db
  [ "$kind" = db ] && val=${val%%[[:space:]]*}  # a note after the name is not part of it
  case "$kind" in
    worktree)
      [ "$(rp "$val")" != "$(rp "$MAIN")" ] || { echo "SKIP: refusing to remove the main checkout" >&2; return 1; }
      [ -e "$val" ] || { echo "gone: worktree $val"; [ -n "$DRY" ] || git -C "$MAIN" worktree prune; return 0; }
      local dirty; dirty=$(git -C "$val" status --porcelain --untracked-files=all 2>/dev/null | grep -Ev '^\?\? (.*/)?__pycache__/')
      if [ -n "$dirty" ]; then
        echo "SKIP: keep worktree $val: uncommitted work (commit, stash or delete it, then run again):" >&2
        head -20 <<<"$dirty" | sed 's/^/  /' >&2
        [ "$(wc -l <<<"$dirty")" -le 20 ] || echo "  … $(($(wc -l <<<"$dirty") - 20)) more" >&2
        return 1
      fi
      act "remove worktree $val" git -C "$MAIN" worktree remove --force "$val" || return 1
      if [ -n "$DRY" ]; then
        local ignored; ignored=$(git -C "$val" status --porcelain --ignored 2>/dev/null | sed -n 's/^!! //p' | head -20 | tr '\n' ' ')
        [ -z "$ignored" ] || echo "  ignored files it deletes too: ${ignored% }"
      fi ;;
    branch)
      case "$val" in h0/?*|h0-?*/?*) ;; *) echo "SKIP: branch $val is not an h0 pointer branch (h0/… or h0-<kind>/…)" >&2; return 1 ;; esac
      if grep -qxF "product"$'\t'"$val" "$M" || grep -rqsF --include=task.json "\"branch\": \"$val\"" "$CTX"; then
        echo "SKIP: branch $val is a task's own branch" >&2; return 1
      fi
      git -C "$MAIN" rev-parse -q --verify "refs/heads/$val" >/dev/null || { echo "gone: branch $val"; return 0; }
      act "delete branch $val" git -C "$MAIN" branch -D "$val" ;;
    product)
      echo "keep: branch $val (the run's product; delete it yourself when it is merged)"; return 0 ;;
    db)
      if [ -z "$DROP" ]; then
        [ -z "$CREATE" ] && { echo "gone: database $val (the profile makes no databases)"; return 0; }
        echo "SKIP: no database.drop in the profile for $val: add database.drop (e.g. dropdb --if-exists <DB>) to $PROFILE" >&2
        return 1
      fi
      [[ $val =~ ^[a-z0-9_]+$ ]] || { echo "SKIP: odd database name $val" >&2; return 1; }
      [[ $FORBIDDEN != *" $val "* ]] || { echo "SKIP: $val is in the profile's database.forbidden" >&2; return 1; }
      [ -n "$DBPREFIX" ] || { echo "SKIP: database.name_pattern has no fixed start, so $val can't be told from your own databases" >&2; return 1; }
      local d ok=0 names
      if [[ $val == "test_$DBPREFIX"* ]]; then
        # a test copy pytest made of one of h0's databases: it and its own _gw<N> copies (a
        # _gw<N> copy has none)
        if [[ $val =~ _gw[0-9]+$ ]]; then names=$val
        else names=$(echo "$val"; for n in $(seq 0 31); do echo "${val}_gw$n"; done); fi
      elif [[ $val != "$DBPREFIX"* ]]; then
        echo "SKIP: $val does not start with the profile's $DBPREFIX" >&2; return 1
      else
        names=$(echo "$val"; copies_of "$val")
      fi
      if [ -n "$DRY" ]; then
        local list; list=$(tail -n +2 <<<"$names" | sed -E 's/_gw[0-9]+$/_gw<N>/' | sort -u | tr '\n' ' ')
        echo "would: drop database $val${list:+ (+ test copies: ${list% })}"
        return 0
      fi
      for d in $names; do
        bash -c "${DROP//\{db\}/$d}" >/dev/null 2>&1 || ok=1
      done
      [ -n "$DRY" ] || { [ $ok = 0 ] && echo "done: drop database $val (+ test copies)" || { echo "FAILED: drop $val" >&2; return 1; }; } ;;
    stack)
      [[ $val =~ ^[a-z0-9-]+$ ]] || { echo "SKIP: odd stack name $val" >&2; return 1; }
      if [ -n "$STACK" ]; then
        [ -x "$STACK" ] || { echo "SKIP: stack.script $STACK can't be run, so stack $val was not stopped" >&2; return 1; }
        act "stop stack $val" "$STACK" stop "$val" || return 1
      fi
      [ -d "$CTX/stacks/$val" ] && act "remove stack state $CTX/stacks/$val" rm -rf "$CTX/stacks/$val"
      return 0 ;;
    cache)
      [[ $val =~ ^[0-9]+$ ]] || { echo "SKIP: cache index must be a number: $val" >&2; return 1; }
      [ -n "$FLUSH" ] || { echo "keep: cache index $val (no cache.flush in the profile)"; return 0; }
      act "flush cache index $val" bash -c "${FLUSH//\{index\}/$val}" ;;
    file)
      echo "keep: file $val (written by the run)"; return 0 ;;
    dir)
      [ -e "$val" ] || { echo "gone: $val"; return 0; }
      under_allowed "$val" || { echo "SKIP: $val is not inside a listed worktree, the run dir or /tmp/<a>/<b>/" >&2; return 1; }
      act "remove $val" rm -rf "$val" ;;
    undo)
      if [[ $val =~ ^kill\ ([0-9]+)$ ]] && ! ours "${BASH_REMATCH[1]}"; then
        echo "gone: process ${BASH_REMATCH[1]} (ended, or its pid now runs something else)"; return 0
      fi
      if [ -z "$UNDO" ]; then echo "needs --with-undo: $val"; [ -n "$DRY" ] && return 0 || return 1; fi
      act "run: $val" bash -c "$val" ;;
    *) echo "SKIP: unknown kind $kind" >&2; return 1 ;;
  esac
}

lines=()
while IFS= read -r line || [ -n "$line" ]; do lines+=("$line"); done <"$M"
for ((i = ${#lines[@]} - 1; i >= 0; i--)); do
  line=${lines[$i]}
  case "$line" in ''|'#'*|main:*|drop_db:*|stack_script:*|cache_flush:*) continue ;; esac
  IFS=$'\t' read -r kind val <<<"$line"
  [ -z "$val" ] && [[ $kind == *" "* ]] && { val=${kind#* }; kind=${kind%% *}; }
  if handle "$kind" "$val"; then
    [ -n "$DRY" ] || [ "$kind" = product ] || lines[$i]="# done $(date +%FT%T) $line"
  else
    fail=1
  fi
done
[ -n "$DRY" ] || { late=$(tail -n +$((${#lines[@]} + 1)) "$M"); printf '%s\n' "${lines[@]}" ${late:+"$late"} >"$M"; }
[ -n "$DRY" ] || python3 -I "$(dirname "$0")/h0_today_hook.py" "$RUN" 2>/dev/null || true
exit $fail
