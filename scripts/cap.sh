#!/usr/bin/env bash
# Run a heavy command (tests, installs, migrations, mutants, a browser) under a hard memory
# cap and a timeout, in its own systemd user scope, so parallel work can't take the machine
# down. Logs wall time, the scope's peak memory and the exit code. Without systemd user
# scopes (macOS, WSL without systemd) it falls back to cap_soft.py: a soft cap, marked
# `[soft cap]` in the log.
#
#   cap.sh [-C <dir>] <cmd...>      -C: run in <dir> (no `cd <dir> && ...` needed)
#
# Env: H0_CAP_MEM (8G) memory cap, no swap; H0_CAP_CPU (400%) CPU quota;
# H0_CAP_TIMEOUT (1200) seconds before the command is killed;
# H0_CAP_LOG log file (callers pass their run's cap.log); default <_h0_context>/logs/cap.log
# of the checkout the command runs in, or no log outside one;
# H0_CAP_ROOT (unset: no check) the worktrees root: refuse (exit 3) to run anywhere but
# inside a worktree under it, so a run's tests never land in the main checkout.
set -euo pipefail
case "${1:-}" in -h|--help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"; exit 0 ;; esac
here=$(cd -P "$(dirname "$0")" && pwd)
if [ "${1:-}" = -C ]; then
  [ $# -ge 2 ] || { echo "usage: cap.sh [-C <dir>] <cmd...>" >&2; exit 2; }
  cd "$2" || { echo "cap.sh: no such folder: $2" >&2; exit 2; }
  shift 2
fi
[ $# -gt 0 ] || { echo "usage: cap.sh [-C <dir>] <cmd...>" >&2; exit 2; }
if [ -n "${H0_CAP_ROOT:-}" ]; then
  root=$(cd -P "$H0_CAP_ROOT" 2>/dev/null && pwd) || { echo "cap.sh: H0_CAP_ROOT is not a folder: $H0_CAP_ROOT" >&2; exit 2; }
  case "$(pwd -P)/" in
    "$root"/?*) ;;
    *) echo "cap.sh: refusing to run in $(pwd -P): not inside a worktree under $root. Use: cap.sh -C <worktree> <cmd>" >&2; exit 3 ;;
  esac
fi
if [ -z "${H0_CAP_LOG:-}" ]; then
  ctx=$("$here/h0-ctx.sh" 2>/dev/null | sed -n 's/^CTX=//p') || true
  H0_CAP_LOG=${ctx:+$ctx/logs/cap.log}
fi
LOG=${H0_CAP_LOG:-/dev/null}
[ "$LOG" = /dev/null ] || mkdir -p "$(dirname "$LOG")"
export H0_CAP_LOG=$LOG
# a capped run inside an h0 context refreshes today's page at its start and end (never fails the run)
if [ "$LOG" != /dev/null ]; then
  export H0_CAP_HOOK="$here/h0_today_hook.py"
  python3 -I "$H0_CAP_HOOK" "$LOG" >/dev/null 2>&1 || true
fi
# no systemd user scopes (macOS, WSL without systemd, a container), or H0_CAP_SOFT=1: the soft cap
if [ "${H0_CAP_SOFT:-}" = 1 ] || ! { [ -d /run/systemd/system ] && command -v systemd-run >/dev/null &&
    systemctl --user show-environment >/dev/null 2>&1; }; then
  exec python3 -I "$here/cap_soft.py" "$@"
fi
exec systemd-run --user --scope -q -p MemoryMax="${H0_CAP_MEM:-8G}" -p MemorySwapMax=0 \
  -p CPUQuota="${H0_CAP_CPU:-400%}" -- \
  bash -c '
    start=$(date +%s)
    timeout --kill-after=30 "${H0_CAP_TIMEOUT:-1200}" "$@"
    rc=$?
    peak=$(cat "/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)/memory.peak" 2>/dev/null || echo 0)
    printf "%s\t%ds\t%dMB\trc=%d\t%s\t%.300s\n" "$(date +%FT%T)" $(($(date +%s) - start)) \
      $((peak / 1048576)) $rc "$PWD" "$*" >>"$H0_CAP_LOG"
    [ -z "${H0_CAP_HOOK:-}" ] || python3 -I "$H0_CAP_HOOK" "$H0_CAP_LOG" >/dev/null 2>&1 || true
    exit $rc
  ' cap "$@"
