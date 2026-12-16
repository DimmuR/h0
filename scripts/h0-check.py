#!/usr/bin/env -S python3 -I
"""Run h0's deterministic checks (no model) on one PR, branch or commit.

    python3 -I h0-check.py <pr number | branch | sha> [--base <ref>] [--repo <main checkout>] [--wt <path>] [--keep]

From the repo's main checkout (default: the current directory). Uses the project profile
(`_h0_context/project/profile.md`): `default_base` and `guards.boundary_check`.

- PR number: its head from GitHub (`gh pr view`), fetched; base = the PR's base branch.
- Branch or sha: local; base = --base, else the profile's default_base.
- Runs diff_guard on merge-base..head (git objects only) and the boundary check on head and on
  the merge base in a scratch worktree (`<worktrees.root>/h0-check`, reused), and prints only the
  violations the change adds. A check that stopped before checking is printed as ERROR.

Exit 1 when a boundary rule breaks or a check errors, else 0 (diff_guard rows inform; triage decides).
"""

import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench


def sh(*cmd, cwd=None):
    """Runs a command and returns its stripped stdout; raises when it fails."""
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def profile_value(profile, key):
    """A key's value from the profile text: the first boundary_check command for `boundary_check`, else the
    first word after `key:`; None when missing."""
    with open(profile, encoding="utf-8") as f:
        text = f.read()
    if key == "boundary_check":
        m = re.search(r"boundary_check:.*?\n\s*-\s*\"([^\"]+)\"", text, re.S)
        return m.group(1) if m else None
    m = re.search(rf"^\s*{key}:\s*(\S+)", text, re.M)
    return m.group(1) if m else None


def resolve(repo, target, base_ref, base_given):
    """The target's head sha, the base ref and their merge base; exits 1 with a plain message when gh is missing
    or a ref does not resolve."""
    try:
        if target.isdigit():
            info = sh(os.environ.get("H0_GH", "gh"), "pr", "view", target, "--json", "headRefOid,baseRefName", "-q",
                      ".headRefOid + \" \" + .baseRefName", cwd=repo).split()
            head, base_ref = info[0], base_ref if base_given else "origin/" + info[1]
            subprocess.run(["git", "-C", repo, "fetch", "-q", "origin", head, base_ref.replace("origin/", "")],
                           check=False)
        else:
            head = sh("git", "-C", repo, "rev-parse", "--verify", "-q", target + "^{commit}")
    except FileNotFoundError:
        sys.exit("gh is not installed: give a branch or sha instead of a PR number")
    except subprocess.CalledProcessError as e:
        sys.exit(f"cannot find {target}: {(e.stderr or '').strip() or 'no such branch, sha or PR'}")
    try:
        return head, base_ref, sh("git", "-C", repo, "merge-base", base_ref, head)
    except subprocess.CalledProcessError:
        sys.exit(f"no merge base with {base_ref}: does it exist? (pass --base <ref>)")


def main(argv):
    """Checks the target against its merge base and prints what it adds; exits 1 on a broken boundary or a check
    error. Creates the scratch worktree if missing and removes it unless --keep."""
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if not argv or argv[0].startswith("-"):
        sys.exit(__doc__)
    target = argv[0]
    repo = os.path.abspath(argv[argv.index("--repo") + 1]) if "--repo" in argv else os.getcwd()
    profile = os.path.join(repo, "_h0_context", "project", "profile.md")
    if not os.path.exists(profile):
        sys.exit(f"no {profile}: run from the main checkout (or --repo), after /h0-init")
    base_ref = argv[argv.index("--base") + 1] if "--base" in argv else profile_value(profile, "default_base")
    head, base_ref, base = resolve(repo, target, base_ref, "--base" in argv)
    root = profile_value(profile, "root") or os.path.dirname(repo)
    wt = os.path.abspath(argv[argv.index("--wt") + 1]) if "--wt" in argv else os.path.join(root, "h0-check")
    if not os.path.isdir(wt):
        subprocess.run(["git", "-C", repo, "worktree", "add", "-q", "--detach", wt, head], check=True)
    boundary = profile_value(profile, "boundary_check")
    if boundary:
        boundary = boundary.replace("<CTX>", os.path.join(repo, "_h0_context"))
    print(f"{target}: head {head[:10]}, base {base[:10]} (merge base with {base_ref})\n")
    jf = os.path.join(wt + ".diff_guard.json")
    flags = bench._flags_at(repo, wt, profile, boundary, base, head, jf)
    bad = 0
    for f in sorted(flags, key=lambda f: (f["tool"] != "boundary:error", not f["tool"].startswith("boundary"),
                                          f["level"] != "flag", f["path"], f["line"] or 0)):
        if f["tool"] == "boundary:error":
            bad += 1
            print(f"ERROR   {f['what']}")
        elif f["tool"].startswith("boundary"):
            bad += 1
            print(f"BREAKS  {f['path']}:{f['line']}  {f['what']}")
        else:
            where = f"{f['path']}:{f['line']}" if f["line"] else f["path"]
            print(f"{f['level']:<9}{f['tool'].split(':')[1]:<11} {where}  {f['what'][:110]}")
    if not flags:
        print("nothing flagged")
    if "--keep" not in argv:
        subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", wt], check=False)
        if os.path.exists(jf):
            os.remove(jf)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
