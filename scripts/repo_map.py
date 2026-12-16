#!/usr/bin/env python3
"""Cached repo map: cheap facts from git (and the profile's graph command), stamped per section.

    repo_map.py build <repo> --out DIR [--base REF (default: profile default_base, else origin/develop|main|master)] [--profile PATH] [--sections a,b] [--paths P ...]
    repo_map.py check <repo> --out DIR [--base REF] [--profile PATH] [--paths P ...]

Sections, one file each in DIR (default <repo>/_h0_context/project/map):

- territory.md     areas (directory prefixes) by commits, files and last change in the window;
                   areas that change together; the hottest files
- contributors.md  who changes each area, and when they last did
- structure.md     import edges between areas, from the profile's `guards.graph` command
                   ({PATHS} = the areas); skipped when there is none. The command runs
                   project code and needs its dependencies, so it runs only in a linked
                   worktree (a run's), never in the main checkout; when it fails, the old
                   structure.md stays (stale) and the other sections are still built
- synthesis.md     written by the model from the three above (one call); this script only
                   stamps and checks it

Each file starts with `<!-- map: section=<name> sha=<sha> date=<iso> ... -->`.

`check` prints `stale <section> <reason>` or `fresh <section>` per section and exits 1 when
any is stale. A section is stale when it is missing, older than `map.max_age_days`, or when
the commits between its sha and the base touch the given paths (both ways when the sha is
not an ancestor of the base; structure: any change there; territory and contributors: 20+
commits; synthesis: whenever another section is stale or newer).
Rebuild only the stale ones: `build --sections <names>`.
"""
import argparse
import collections
import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h0_roadmap_map import write_file

BOTS = re.compile(r"\[bot\]$|^dependabot|^renovate|github-actions", re.I)
SECTIONS = ("territory", "contributors", "structure")
STAMP = re.compile(r"<!-- map: section=(\S+) sha=(\S+) date=(\S+)")
DEFAULT_EXCLUDE = [(r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|uv\.lock|"
                   r"mix\.lock|Cargo\.lock|Gemfile\.lock|go\.sum)$"), r"\.(po|pot|snap|svg|png)$",
                   r"(^|/)(locales?|__snapshots__|migrations)/", r"(^|/)i18n/.*\.(json|ya?ml|po)$"]


def git(repo, *args):
    """Stdout of a git command run in repo; raises CalledProcessError when it fails."""
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True,
                          check=True).stdout


def load_profile(path):
    """The profile's yaml block (or the whole file) as a dict; empty when there is no profile or it does not parse."""
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    m = re.search(r"```ya?ml\n(.*?)```", text, re.S)
    try:
        import yaml
        return yaml.safe_load(m.group(1) if m else text) or {}
    except Exception:
        return {}


def area(path, depth):
    """The directory prefix of a path, at most depth folders deep; `.` for a file at the root."""
    parts = path.split("/")
    return "/".join(parts[:min(depth, len(parts) - 1)]) or "."


class Areas:
    """Directory prefixes, split deeper until each holds at most `max_files` changed files."""

    def __init__(self, files, depth=1, max_files=60, max_depth=6):
        """Starts every file at depth and goes one folder deeper wherever an area holds more than max_files."""
        self.depth = {f: depth for f in files}
        for _ in range(max_depth):
            groups = collections.defaultdict(list)
            for f, d in self.depth.items():
                groups[area(f, d)].append(f)
            split = False
            for fs in groups.values():
                if len(fs) > max_files:
                    for f in fs:
                        if self.depth[f] < len(f.split("/")) - 1:
                            self.depth[f] += 1
                            split = True
            if not split:
                break

    def __call__(self, path):
        """The area of a path."""
        return area(path, self.depth.get(path, 2))


def commits(repo, base, months, exclude):
    """(sha, author, date, files) of each non-merge commit on base in the last months months, excluded files
    dropped; commits left with no files are skipped."""
    since = (dt.date.today() - dt.timedelta(days=30 * months)).isoformat()
    out = git(repo, "log", f"--since={since}", "--no-merges", "--name-only",
              "--format=%x00%H%x09%an%x09%aI", base)
    rx = [re.compile(e) for e in exclude]
    res = []
    for block in out.split("\x00")[1:]:
        lines = block.strip("\n").split("\n")
        sha, author, date = lines[0].split("\t")
        files = [f for f in lines[1:] if f and not any(r.search(f) for r in rx)]
        if files:
            res.append((sha, author, date[:10], files))
    return res


def stamp(name, sha, base, extra=""):
    """The `<!-- map: ... -->` first line of a section file."""
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return f"<!-- map: section={name} sha={sha} date={now} base={base}{extra} -->\n"


def build_territory(cs, area, top=40):
    """The territory section's text and the 15 busiest areas."""
    a_commits, a_files, a_last = collections.Counter(), collections.defaultdict(set), {}
    f_commits, pairs = collections.Counter(), collections.Counter()
    for _, _, date, files in cs:
        areas = sorted({area(f) for f in files})
        for a in areas:
            a_commits[a] += 1
            a_last[a] = max(a_last.get(a, ""), date)
        for f in files:
            a_files[area(f)].add(f)
            f_commits[f] += 1
        if len(areas) <= 6:
            for i, x in enumerate(areas):
                for y in areas[i + 1:]:
                    pairs[(x, y)] += 1
    out = ["# Territory\n", f"{len(cs)} commits in the window.\n",
           "| area | commits | files touched | last change |", "|---|---|---|---|"]
    out += [f"| `{a}` | {n} | {len(a_files[a])} | {a_last[a]} |" for a, n in a_commits.most_common(top)]
    out += ["", "## Change together (commits touching both, ≤6 areas each)", "",
            "| area | area | commits |", "|---|---|---|"]
    out += [f"| `{x}` | `{y}` | {n} |" for (x, y), n in pairs.most_common(25) if n >= 3]
    out += ["", "## Hottest files", "", "| file | commits |", "|---|---|"]
    out += [f"| `{f}` | {n} |" for f, n in f_commits.most_common(25)]
    return "\n".join(out) + "\n", [a for a, _ in a_commits.most_common(15)]


def build_contributors(cs, area, top=40):
    """The contributors section's text: the top three human authors of each area, with commits and last change."""
    by = collections.defaultdict(collections.Counter)
    last = collections.defaultdict(dict)
    for _, author, date, files in cs:
        if BOTS.search(author):
            continue
        for a in {area(f) for f in files}:
            by[a][author] += 1
            last[a][author] = max(last[a].get(author, ""), date)
    order = sorted(by, key=lambda a: -sum(by[a].values()))[:top]
    out = ["# Contributors\n", "Ask or cite these people about an area; recent beats many.\n",
           "| area | top authors (commits, last) |", "|---|---|"]
    for a in order:
        ppl = ", ".join(f"{p} ({n}, {last[a][p]})" for p, n in by[a].most_common(3))
        out.append(f"| `{a}` | {ppl} |")
    return "\n".join(out) + "\n"


def is_main_checkout(repo):
    """True when repo is the main checkout, not a linked worktree."""
    gd = git(repo, "rev-parse", "--absolute-git-dir").strip()
    common = os.path.abspath(os.path.join(repo, git(repo, "rev-parse", "--git-common-dir").strip()))
    return os.path.realpath(gd) == os.path.realpath(common)


def build_structure(repo, cmd, areas, area_of, tools):
    """The section's text, or (None, why) when it can't be built here."""
    if not cmd:
        return "# Structure\n\nNo `guards.graph` command in the profile: no import graph.\n", None
    if is_main_checkout(repo):
        return None, (f"{repo} is the main checkout; the graph command runs project code: "
                      "build structure from a run worktree with its dependencies")
    paths = " ".join(shlex.quote(a) for a in areas if a != ".")
    c = cmd.replace("{PATHS}", paths).replace("{TOOLS}", shlex.quote(tools or "")).replace(
        "{WT}", shlex.quote(repo))
    try:
        r = subprocess.run(c, shell=True, cwd=repo, capture_output=True, text=True, timeout=600, check=False)
    except subprocess.TimeoutExpired:
        return None, "the graph command timed out (600 s)"
    out = ["# Structure\n", f"Command: `{c}` (rc={r.returncode})\n"]
    try:
        data = json.loads(r.stdout)
    except Exception:
        data = None
    edges = collections.Counter()
    if isinstance(data, dict) and "modules" in data:  # dependency-cruiser JSON
        for m in data["modules"]:
            for d in m.get("dependencies", []):
                if d.get("resolved") and not d.get("coreModule") and "node_modules" not in d["resolved"]:
                    edges[(area_of(m["source"]), area_of(d["resolved"]))] += 1
        cyc = sum(1 for m in data["modules"] for d in m.get("dependencies", []) if d.get("circular"))
        out.append(f"{len(data['modules'])} modules, {sum(edges.values())} internal imports, "
                   f"{cyc} circular.\n")
    elif isinstance(data, dict) and data:  # {module: [imports]} style
        for src, deps in data.items():
            for d in deps if isinstance(deps, list) else []:
                edges[(area_of(src), area_of(str(d)))] += 1
    elif not data:  # tree text: a source line, then `|-- dep` / `` `-- dep`` lines (mix xref graph --format plain)
        src = None
        for line in r.stdout.splitlines():
            m = re.match(r"^[|`\s-]*[|`]-- (\S+)", line)
            if m and src:
                edges[(area_of(src), area_of(m.group(1)))] += 1
            elif line and not line[0].isspace() and not m:
                src = line.split()[0]
    if edges:
        out.append(f"{sum(edges.values())} file-level edges.\n")
        out += ["| from | to | imports |", "|---|---|---|"]
        out += [f"| `{x}` | `{y}` | {n} |" for (x, y), n in edges.most_common(60) if x != y]
    elif r.returncode != 0:
        err = (r.stderr or r.stdout).strip().splitlines()
        return None, f"the graph command failed (rc={r.returncode}): {err[-1][:200] if err else ''}"
    else:
        text = r.stdout.strip().splitlines()
        out += ["```", *text[:200], "```"]
    return "\n".join(out) + "\n", None


def read_stamp(path):
    """(sha, date) from a section file's stamp line; None when the file or its stamp is missing."""
    try:
        with open(path, encoding="utf-8") as f:
            m = STAMP.search(f.readline())
    except OSError:
        return None
    return (m.group(2), dt.datetime.fromisoformat(m.group(3))) if m else None


def check(a, mp):
    """Prints `fresh` or `stale <reason>` per section; returns 1 when any is stale."""
    base_sha = git(a.repo, "rev-parse", a.base).strip()
    max_age = mp.get("max_age_days", 14)
    now = dt.datetime.now().astimezone()
    stale, newest = [], None
    for s in SECTIONS + ("synthesis",):
        st = read_stamp(os.path.join(a.out, f"{s}.md"))
        if not st:
            stale.append(s); print(f"stale {s} missing"); continue
        sha, when = st
        if s == "synthesis":
            if any(x in stale for x in SECTIONS):
                print(f"stale {s} inputs stale"); stale.append(s); continue
            if newest and newest > when:
                print(f"stale {s} older than an input"); stale.append(s); continue
        else:
            newest = max(newest or when, when)
        age = (now - when).days
        if age > max_age:
            print(f"stale {s} age {age}d"); stale.append(s); continue
        try:
            n = int(git(a.repo, "rev-list", "--count", f"{sha}..{base_sha}", "--", *a.paths).strip() or 0)
            # a map built on another line (newer than the base, or beside it) differs by the
            # commits it has that the base lacks, too
            if subprocess.run(["git", "-C", a.repo, "merge-base", "--is-ancestor", sha, base_sha],
                              capture_output=True, check=False).returncode != 0:
                n += int(git(a.repo, "rev-list", "--count", f"{base_sha}..{sha}", "--", *a.paths).strip() or 0)
        except subprocess.CalledProcessError:
            print(f"stale {s} sha {sha[:10]} unknown"); stale.append(s); continue
        limit = 1 if s == "structure" else 20
        if s != "synthesis" and n >= limit:
            print(f"stale {s} {n} commits between {sha[:10]} and the base in {' '.join(a.paths) or 'repo'}")
            stale.append(s); continue
        print(f"fresh {s} {sha[:10]} {when.date()} ({n} commits since)")
    return 1 if stale else 0


def main(argv):
    """Builds the asked sections into --out, or checks them with `check`; returns the exit code."""
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("build", "check"))
    ap.add_argument("repo")
    ap.add_argument("--out")
    ap.add_argument("--base")
    ap.add_argument("--profile")
    ap.add_argument("--sections", default=",".join(SECTIONS))
    ap.add_argument("--paths", nargs="*", default=[])
    a = ap.parse_args(argv)
    a.repo = os.path.abspath(a.repo)
    a.out = a.out or os.path.join(a.repo, "_h0_context", "project", "map")
    prof = load_profile(a.profile)
    if a.profile and isinstance(prof.get("tools"), str):
        prof["tools"] = prof["tools"].replace(
            "<CTX>", os.path.dirname(os.path.dirname(os.path.abspath(a.profile))))
    mp = prof.get("map") or {}
    if not a.base:  # never the checkout's HEAD: the main checkout may sit on a feature branch
        a.base = prof.get("default_base") or next(
            (r for r in ("origin/develop", "origin/main", "origin/master")
             if subprocess.run(["git", "-C", a.repo, "rev-parse", "-q", "--verify", r],
                               capture_output=True, check=False).returncode == 0), "HEAD")
    if a.cmd == "check":
        return check(a, mp)
    os.makedirs(a.out, exist_ok=True)
    sha = git(a.repo, "rev-parse", a.base).strip()
    excl = DEFAULT_EXCLUDE + list(mp.get("exclude") or [])
    cs = commits(a.repo, a.base, int(mp.get("window_months", 12)), excl)
    max_files = int(mp.get("area_files", 60))
    areas_of = Areas({f for c in cs for f in c[3]}, max_files=max_files)
    want = a.sections.split(",")
    extra = f" window={mp.get('window_months', 12)}mo area_files={max_files}"
    terr, areas = build_territory(cs, areas_of)
    if "territory" in want:
        write_file(os.path.join(a.out, "territory.md"), stamp("territory", sha, a.base, extra) + terr)
    if "contributors" in want:
        write_file(os.path.join(a.out, "contributors.md"),
                   stamp("contributors", sha, a.base, extra) + build_contributors(cs, areas_of))
    if "structure" in want:
        body, why = build_structure(a.repo, (prof.get("guards") or {}).get("graph", ""),
                                    a.paths or areas, areas_of, prof.get("tools", ""))
        if body is None:
            want.remove("structure")
            print(f"skipped structure: {why}; structure.md left as it was")
        else:
            write_file(os.path.join(a.out, "structure.md"), stamp("structure", sha, a.base, extra) + body)
    print(f"built {','.join(w for w in want if w in SECTIONS)} at {sha[:10]} -> {a.out}")
    print(f"synthesis stamp line: {stamp('synthesis', sha, a.base).strip()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
