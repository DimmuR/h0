#!/usr/bin/env python3
"""Per-worktree pre-commit hook for h0 runs.

    install_hooks.py install <worktree> --base SHA --profile PATH --log PATH [--h0 DIR]
    install_hooks.py run <config.json>            (what the hook calls)

`install` points this worktree's `core.hooksPath` (per-worktree git config, like no-push.sh:
the main checkout and other worktrees are untouched) at `<worktree git dir>/h0-hooks/`, and
writes a pre-commit hook there. The hook, on every commit in that worktree:

1. runs the project's own pre-commit hook (in the hooks folder git used before: core.hooksPath set
   outside this worktree, or <common dir>/hooks; looked up at each commit, so one the install step
   creates later runs too), else the profile's `guards.precommit` commands;
2. runs `diff_guard.py --staged --quick --strict` on the commit's own change (HEAD..index);
3. runs the profile's `guards.boundary_check` commands from the worktree ({WT}, {TOOLS}). A failing
   check blocks only for output lines the base commit doesn't have: the same command runs once on
   a throwaway checkout of the base (its output cached under <common git dir>/h0-boundary-base/),
   and lines are compared with digits dropped, so rule breaks already on the base never block.
   A check the base checkout can't run (exit 126 or 127: its tools live in the worktree's ignored
   folders) can't tell old breaks from new ones: it is logged and named on stderr, and doesn't block.

The project's other hooks (commit-msg, post-checkout, ...) keep running: each gets a stub in
`h0-hooks/` that runs the project's hook of that name when there is one.

Any failure blocks the commit. `H0_GUARD_SKIP=<reason>` lets steps 2-3 pass (their output is
still logged with the reason); the project's own hook always blocks. Every run is appended to
the log. Undo: git -C <worktree> config --worktree --unset core.hooksPath
"""
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h0_roadmap_map import write_file

HOOK = """#!/usr/bin/env bash
exec python3 -I {script} run {config}
"""
PASS_HOOK = """#!/usr/bin/env bash
[ -x {hook} ] || exit 0
exec {hook} "$@"
"""
OTHER_HOOKS = ("applypatch-msg", "pre-applypatch", "post-applypatch", "pre-merge-commit", "prepare-commit-msg",
               "commit-msg", "post-commit", "pre-rebase", "post-checkout", "post-merge", "pre-push", "post-rewrite",
               "pre-auto-gc")
CANNOT_RUN = (126, 127)


def plain_env():
    """The environment without the GIT_* variables a hook inherits (GIT_INDEX_FILE, GIT_DIR...):
    git calls on another worktree must not touch the index being committed."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git(wt, *args, check=True, env=None):
    """git's stripped stdout in the worktree; with check, a failing call exits with git's error."""
    r = subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True, env=env, check=False)
    if check and r.returncode:
        raise SystemExit(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def profile_data(path):
    """The project profile's settings: its yaml blocks merged in order (as h0_resources.load_profile reads them),
    or the whole file as yaml when it has none; {} when missing or unreadable."""
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    blocks = re.findall(r"```ya?ml\n(.*?)```", text, re.S) or [text]
    conf = {}
    try:
        import yaml
        for block in blocks:
            conf.update(yaml.safe_load(block) or {})
    except Exception:
        return {}
    return conf


def project_hooks_dir(wt, common, hooks):
    """The hooks folder git used in the worktree before h0's: the last core.hooksPath set in any scope other
    than h0's own (an earlier install's), else <common dir>/hooks."""
    values = git(wt, "config", "--type=path", "--get-all", "core.hooksPath", check=False).splitlines()
    theirs = [os.path.abspath(os.path.join(wt, v)) for v in values if v.strip()]
    theirs = [v for v in theirs if v != hooks]
    return theirs[-1] if theirs else os.path.join(common, "hooks")


def write_hook(path, text):
    """Writes one executable hook file."""
    write_file(path, text)
    os.chmod(path, 0o755)


def install(a):
    """Writes the worktree's pre-commit hook and its config, then points the worktree's core.hooksPath at them.
    Refuses the main checkout; a project hook active before is chained, not replaced."""
    wt = os.path.abspath(a.worktree)
    gitdir = git(wt, "rev-parse", "--path-format=absolute", "--git-dir")
    common = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if gitdir == common:
        raise SystemExit(f"refusing: {wt} is the main checkout, not a linked worktree")
    hooks = os.path.join(gitdir, "h0-hooks")
    prev_dir = project_hooks_dir(wt, common, hooks)
    prof = profile_data(a.profile)
    guards = prof.get("guards") or {}
    tools = prof.get("tools") or ""
    if a.profile:  # <CTX> = the _h0_context folder holding project/profile.md
        tools = tools.replace("<CTX>", os.path.dirname(os.path.dirname(os.path.abspath(a.profile))))
    cfg = {
        "worktree": wt,
        "base": a.base,
        "profile": os.path.abspath(a.profile) if a.profile else "",
        "log": os.path.abspath(a.log),
        "h0": os.path.abspath(a.h0),
        "prev_hook": os.path.join(prev_dir, "pre-commit"),
        "precommit": list(guards.get("precommit") or []),
        "boundary_check": list(guards.get("boundary_check") or []),
        "tools": tools,
    }
    os.makedirs(hooks, exist_ok=True)
    cpath = os.path.join(hooks, "h0-hook.json")
    write_file(cpath, json.dumps(cfg, indent=1))
    hp = os.path.join(hooks, "pre-commit")
    write_hook(hp, HOOK.format(script=shlex.quote(os.path.abspath(__file__)), config=shlex.quote(cpath)))
    for name in OTHER_HOOKS:
        write_hook(os.path.join(hooks, name), PASS_HOOK.format(hook=shlex.quote(os.path.join(prev_dir, name))))
    if git(wt, "config", "--get", "extensions.worktreeConfig", check=False) != "true":
        git(wt, "config", "extensions.worktreeConfig", "true")
    git(wt, "config", "--worktree", "core.hooksPath", hooks)
    print(f"hook: {hp}")
    now = cfg["prev_hook"] if os.access(cfg["prev_hook"], os.X_OK) else f"none yet in {prev_dir}"
    print(f"project hook: {now}{' + guards.precommit' if cfg['precommit'] else ''}")
    print(f"boundary checks: {len(cfg['boundary_check'])}")


def step(log, name, cmd, cwd, env=None, shell=False):
    """Runs one hook step and logs its exit code and time, plus its last 40 output lines when it fails. (rc, output)."""
    t = time.time()
    r = subprocess.run(cmd, cwd=cwd, shell=shell, capture_output=True, text=True, env=env, check=False)
    out = (r.stdout + r.stderr).strip()
    log.write(f"- {name}: rc={r.returncode} {time.time() - t:.1f}s\n")
    if r.returncode:
        log.write("  " + "\n  ".join(out.splitlines()[-40:]) + "\n")
    return r.returncode, out


def fill(c, wt, tools):
    """The command with {WT} and {TOOLS} replaced by the shell-quoted worktree and tools paths."""
    return c.replace("{WT}", shlex.quote(wt)).replace("{TOOLS}", shlex.quote(tools))


def base_run(cfg, c):
    """(rc, output) of boundary command `c` on the base commit, cached per base and command."""
    wt = cfg["worktree"]
    common = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
    cache = os.path.join(common, "h0-boundary-base",
                         hashlib.sha1(f"{cfg['base']}\0{c}".encode()).hexdigest()[:16] + ".json")
    try:
        with open(cache, encoding="utf-8") as f:
            got = json.load(f)
        return got["rc"], got["out"]
    except (OSError, ValueError, KeyError):
        pass
    import shutil
    import tempfile
    env = plain_env()
    parent = tempfile.mkdtemp(prefix="h0-boundary-base-")
    bwt = os.path.join(parent, "wt")
    try:
        git(wt, "worktree", "add", "--detach", bwt, cfg["base"], env=env)
        r = subprocess.run(fill(c, bwt, cfg["tools"]), cwd=bwt, shell=True, capture_output=True, text=True, env=env, check=False)
        rc, out = r.returncode, (r.stdout + r.stderr).strip().replace(bwt, "{WT}")
    finally:
        git(wt, "worktree", "remove", "--force", bwt, check=False, env=env)
        shutil.rmtree(parent, ignore_errors=True)
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    write_file(cache, json.dumps({"rc": rc, "out": out}))
    return rc, out


def norm(line):
    """The line without spaces and digits, so a flag on the base matches one on a moved line."""
    return re.sub(r"\d+", "", line.replace(" ", "").strip())


def new_lines(out, base_out):
    """The non-empty lines of the output whose flag the base run didn't print."""
    seen = {norm(ln) for ln in base_out.splitlines()}
    return [ln for ln in out.splitlines() if ln.strip() and norm(ln) not in seen]


def run(cpath):
    """The hook itself: runs the project's checks, the diff guard and the boundary checks and logs each. 1 blocks.
    H0_GUARD_SKIP lets the diff guard and boundary checks pass; the project's own checks always block."""
    with open(cpath, encoding="utf-8") as f:
        cfg = json.load(f)
    wt = cfg["worktree"]
    skip = os.environ.get("H0_GUARD_SKIP", "").strip()
    os.makedirs(os.path.dirname(cfg["log"]), exist_ok=True)
    blocked = []
    with open(cfg["log"], "a", encoding="utf-8") as log:
        log.write(f"\n## pre-commit {time.strftime('%Y-%m-%d %H:%M:%S')}"
                  f"{' SKIP=' + skip if skip else ''}\n")
        # 1. the project's own checks: always block
        if cfg["prev_hook"] and os.access(cfg["prev_hook"], os.X_OK):
            rc, out = step(log, "project hook", [cfg["prev_hook"]], wt)
            if rc:
                blocked.append(("project hook", out))
        for c in cfg["precommit"]:
            rc, out = step(log, f"precommit `{c}`", c, wt, shell=True)
            if rc:
                blocked.append((c, out))
        # 2. diff guard on the staged tree
        # this commit's own change (HEAD..index), so a flag skipped once does not block every
        # later commit; cumulative checks belong to the review rounds
        has_head = subprocess.run(["git", "-C", wt, "rev-parse", "-q", "--verify", "HEAD"],
                                  capture_output=True, check=False).returncode == 0
        dg = [sys.executable, "-I", os.path.join(cfg["h0"], "scripts", "diff_guard.py"), wt,
              "HEAD" if has_head else cfg["base"], "--staged", "--quick", "--strict"]
        if cfg["profile"]:
            dg += ["--profile", cfg["profile"]]
        rc, out = step(log, "diff_guard", dg, wt)
        if rc and not skip:
            blocked.append(("diff_guard", out))
        # 3. boundary checks
        for tmpl in cfg["boundary_check"]:
            c = fill(tmpl, wt, cfg["tools"])
            rc, out = step(log, f"boundary `{c}`", c, wt, shell=True)
            if rc and not skip:
                try:
                    brc, bout = base_run(cfg, tmpl)
                except SystemExit as e:
                    brc, bout = 0, ""
                    log.write(f"  base run failed ({e}): every line counts as new\n")
                if brc in CANNOT_RUN:
                    log.write(f"  the base checkout can't run it (rc={brc}): not blocking\n")
                    print(f"h0 pre-commit: `{c}` failed, but the base checkout can't run it (rc={brc}) to tell "
                          "old flags from new: not blocking. Give it tools outside the worktree ({TOOLS}).",
                          file=sys.stderr)
                    continue
                fresh = new_lines(out.replace(wt, "{WT}"), bout) if brc else out.splitlines()
                if fresh:
                    blocked.append((c, "new since the base:\n" + "\n".join(fresh)))
                else:
                    log.write("  every flag is on the base too: not blocking\n")
        log.write(f"- result: {'BLOCKED' if blocked else 'ok'}\n")
    for name, out in blocked:
        print(f"h0 pre-commit: {name} failed\n{out[-3000:]}\n", file=sys.stderr)
    if blocked:
        print("Fix the cause and commit again. Never --no-verify. A guard flag you judge wrong: "
              "record why in DECISIONS.md and commit with H0_GUARD_SKIP=<reason> "
              "(the project's own checks still apply).", file=sys.stderr)
        return 1
    return 0


def main(argv):
    """install writes the worktree's hook; run is what the hook calls and returns its exit code."""
    import argparse
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("install")
    i.add_argument("worktree")
    i.add_argument("--base", required=True)
    i.add_argument("--profile", default="")
    i.add_argument("--log", required=True)
    i.add_argument("--h0", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    r = sub.add_parser("run")
    r.add_argument("config")
    a = ap.parse_args(argv)
    if a.cmd == "install":
        install(a)
        return 0
    return run(a.config)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
