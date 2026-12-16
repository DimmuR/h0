"""A project's shared app-driving helpers (<ctx>/project/helpers/): are runs using them, are they used, do they work.

    python3 -I h0-helpers.py audit <ctx> [--since YYYY-MM-DD] [--json]
    python3 -I h0-helpers.py check <ctx> <dir>...
    python3 -I h0-helpers.py unused <ctx> [--days 30]
    python3 -I h0-helpers.py selftest <ctx> --url FE --api BE

audit: functions defined in run, review and check folders (`work/**`, `reviews/**`) whose name is a
helper the library exports, or one of the names runs kept re-writing (login, api, …), in files
changed since --since (default: helpers/started, the day the library began). Each is a run that
wrote its own helper instead of importing the library; the count should stay at zero.
check: the same for a run's own folders (a review's OUT, a UI pass's out), exit 1 when one re-writes a
helper; a task stage's done check runs it on its run folder, proof/ and checks/.
unused: exported helpers no script under work/ or reviews/ named in the last --days days.
selftest: `node <ctx>/project/helpers/selftest.mjs` with FE, BE, H0_BROWSER and NODE_PATH from
the profile's `browser:` block; its exit code is this command's.
"""
import argparse
import datetime
import json
import os
import re
import subprocess

COMMON = {"login", "api", "apiToken", "token", "signUp", "signup", "createUser", "createWorkspace", "runJob",
          "waitForJob", "open", "openPage", "shot", "screenshot", "hydrated", "waitForHydration", "capture"}
EXPORT = re.compile(r"^export\s+(?:async\s+)?function\s+(\w+)|^export\s+const\s+(\w+)\s*=", re.M)
DEFINE = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(|^\s*(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\(",
                    re.M)
SCRIPT = (".mjs", ".js", ".cjs", ".ts")
SKIP_DIRS = {"node_modules", ".output", "dist"}


def helpers_dir(ctx):
    return os.path.join(ctx, "project", "helpers")


def exports(ctx):
    """The function and const names the library's helper files export (selftest.mjs aside); empty without a
    helpers folder."""
    names = set()
    d = helpers_dir(ctx)
    if not os.path.isdir(d):
        return names
    for n in os.listdir(d):
        if n.endswith(SCRIPT) and n != "selftest.mjs":
            with open(os.path.join(d, n), encoding="utf-8") as f:
                names |= {a or b for a, b in EXPORT.findall(f.read())}
    return names


def since_default(ctx):
    """When the library started: its `started` file (YYYY-MM-DD[THH:MM]), else app.mjs's date."""
    started = read(os.path.join(helpers_dir(ctx), "started")).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?)?", started):
        return started
    app = os.path.join(helpers_dir(ctx), "app.mjs")
    return datetime.date.fromtimestamp(os.path.getmtime(app)).isoformat() if os.path.isfile(app) else None


def scripts(ctx, since=None):
    """Yields the script files under work/ and reviews/ changed since `since` (all of them without it)."""
    cut = datetime.datetime.fromisoformat(since).timestamp() if since else 0
    for root in ("work", "reviews"):
        top = os.path.join(ctx, root)
        for d, dirs, files in os.walk(top):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
            for n in files:
                p = os.path.join(d, n)
                if n.endswith(SCRIPT) and os.path.getmtime(p) >= cut:
                    yield p


def own_helpers(path, text, names):
    """The shared helpers a script defines itself. A project test (`*.spec.*`, `*.test.*`) is not an
    app-driving script; a wrapper that calls the library's function of the same name (`const shot = (l) =>
    app.shot(page, l)`) imports it."""
    base = os.path.basename(path)
    if ".spec." in base or ".test." in base:
        return []
    own = {a or b for a, b in DEFINE.findall(text)} & names
    if "helpers/app" in text:
        own = {n for n in own if not re.search(r"\.\s*" + re.escape(n) + r"\s*\(", text)}
    return sorted(own)


def read(path):
    """A file's text, or "" when it can't be read."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def audit(ctx, since=None):
    """{since, library, files, count}: the run, review and check scripts changed since `since` that define a
    shared helper themselves, with the helpers each one re-wrote."""
    names = exports(ctx) | COMMON
    since = since or since_default(ctx)
    found = []
    for p in scripts(ctx, since):
        text = read(p)
        if len(text) > 200_000:
            continue
        own = own_helpers(p, text, names)
        if own:
            found.append({"file": os.path.relpath(p, ctx), "helpers": own})
    return {"since": since, "library": sorted(exports(ctx)), "files": found,
            "count": sum(len(f["helpers"]) for f in found)}


def run_fails(ctx, folders, since=None):
    """Done-check lines for helpers a stage wrote into its own folders instead of importing the library."""
    cut = datetime.datetime.fromisoformat(since).timestamp() if since else 0
    names = exports(ctx) | COMMON
    fails = []
    for top in folders:
        for d, dirs, files in os.walk(top):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
            for n in files:
                p = os.path.join(d, n)
                if not n.endswith(SCRIPT) or os.path.getmtime(p) < cut:
                    continue
                own = own_helpers(p, read(p), names)
                if own:
                    fails.append(f"{os.path.relpath(p, ctx)} defines {', '.join(own)}: import them from "
                                 f"project/helpers/app.mjs (templates/helpers.md); one that does something else goes "
                                 f"into the library under its own name")
    return fails


def unused(ctx, days=30):
    """The exported helpers no library-importing script under work/ or reviews/ named in the last `days` days."""
    cut = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    names = exports(ctx)
    seen = set()
    for p in scripts(ctx, cut):
        text = read(p)
        if "helpers/app" not in text:
            continue
        seen |= {n for n in names if re.search(r"\b" + re.escape(n) + r"\b", text)}
    return sorted(names - seen)


def profile_browser(ctx):
    """The key: value pairs of the profile's `browser:` block; {} without one."""
    text = read(os.path.join(ctx, "project", "profile.md"))
    m = re.search(r"^browser:\s*\n((?:[ \t]+.*\n?)+)", text, re.M)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        k, _, v = line.strip().partition(":")
        out[k.strip()] = v.strip().strip("'\"")
    return out


def selftest(ctx, url, api):
    """Runs the library's selftest.mjs with FE, BE and the profile's browser settings and returns its exit code;
    3 when there is no selftest."""
    test = os.path.join(helpers_dir(ctx), "selftest.mjs")
    if not os.path.isfile(test):
        print(f"no {test}: the library has no selftest yet")
        return 3
    b = profile_browser(ctx)
    env = {**os.environ, "FE": url, "BE": api}
    if b.get("executable"):
        env.setdefault("H0_BROWSER", b["executable"])
    if b.get("node_path"):
        env["NODE_PATH"] = os.pathsep.join(x for x in (b["node_path"], env.get("NODE_PATH")) if x)
    return subprocess.run(["node", test], env=env, cwd=helpers_dir(ctx), check=False).returncode


def main(argv=None):
    """Runs one subcommand and returns its exit code: check is 1 when a run folder re-writes a helper."""
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("audit")
    s.add_argument("ctx")
    s.add_argument("--since")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("check")
    s.add_argument("ctx")
    s.add_argument("dirs", nargs="+")
    s = sub.add_parser("unused")
    s.add_argument("ctx")
    s.add_argument("--days", type=int, default=30)
    s = sub.add_parser("selftest")
    s.add_argument("ctx")
    s.add_argument("--url", required=True)
    s.add_argument("--api", required=True)
    a = p.parse_args(argv)
    ctx = os.path.abspath(a.ctx)
    if a.cmd == "audit":
        r = audit(ctx, a.since)
        if a.json:
            print(json.dumps(r, indent=1))
        else:
            print(f"{r['count']} helpers written in run folders since {r['since'] or 'always'} "
                  f"(library: {len(r['library'])} helpers)")
            for f in r["files"]:
                print(f"  {f['file']}: {', '.join(f['helpers'])}")
        return 0
    if a.cmd == "check":
        fails = run_fails(ctx, [os.path.abspath(x) for x in a.dirs])
        print("\n".join(fails) if fails else "no helper re-written: every shared one is imported")
        return 1 if fails else 0
    if a.cmd == "unused":
        names = unused(ctx, a.days)
        print("\n".join(names) if names else f"every helper was used in the last {a.days} days")
        return 0
    return selftest(ctx, a.url, a.api)
