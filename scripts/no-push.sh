#!/usr/bin/env bash
# Make `git push` fail from one worktree, for every remote, without touching any other
# worktree or the main checkout. Uses per-worktree git config, so it switches on
# `extensions.worktreeConfig` in the repository once (git's documented way; it changes
# nothing else). A push URL the repository already sets is rewritten (url.<x>.insteadOf),
# since git pushes to every push URL; a fetch from that same URL fails too.
#
#   no-push.sh <worktree>        prints the remotes it disabled; exit 2 if not a worktree,
#                                exit 1 if the repository config stays locked (waits 5 s)
#
# Undo: git -C <worktree> config --worktree --unset-all remote.<name>.pushurl
#       git -C <worktree> config --worktree --remove-section url.h0-no-push://<name>
set -euo pipefail
case "${1:-}" in -h|--help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"; exit 0 ;; esac
WT=${1:?usage: no-push.sh <worktree>}
git -C "$WT" rev-parse --git-dir >/dev/null 2>&1 || { echo "not a git worktree: $WT" >&2; exit 2; }
[ "$(git -C "$WT" rev-parse --path-format=absolute --git-dir)" != \
  "$(git -C "$WT" rev-parse --path-format=absolute --git-common-dir)" ] ||
  { echo "refusing: $WT is the main checkout, not a linked worktree" >&2; exit 2; }
for try in $(seq 50); do
  [ "$(git -C "$WT" config --get extensions.worktreeConfig || true)" = true ] && break
  git -C "$WT" config extensions.worktreeConfig true 2>/dev/null && break
  [ "$try" -lt 50 ] || { echo "push NOT disabled: the repository's git config stays locked" >&2; exit 1; }
  sleep 0.1
done
for r in $(git -C "$WT" remote); do
  urls=$(git -C "$WT" config --get-all remote."$r".pushurl || true)
  while IFS= read -r u; do
    [ -z "$u" ] || [[ "$u" == h0-no-push://* ]] ||
      git -C "$WT" config --worktree --fixed-value --replace-all "url.h0-no-push://$r.insteadOf" "$u" "$u"
  done <<< "$urls"
  git -C "$WT" config --worktree remote."$r".pushurl "h0-no-push://$r"
  echo "push disabled: $r"
done
