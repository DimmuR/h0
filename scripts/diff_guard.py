"""Cheap, deterministic checks on a diff, for triage like any reviewer's findings.

    python3 -I diff_guard.py <repo> <base> [--head REF | --staged] [--reviewed SHA]
                             [--profile PATH] [--baseline-ref REF] [--json PATH]
                             [--quick] [--strict]

Reads git objects only (no checkout needed, safe on a checkout someone works in). Reports
on base..head:

- comments: comment share of added code lines against the repo's own baseline (recent
  commits on --baseline-ref by other authors), and every added comment block of 3+ lines;
- vocab: workflow ids and words in code (D-12, B-3, AC-3, "per the plan", "mutant"...);
- twins: comments that admit a second implementation ("keep in sync", "must match"...);
- stale-docs: changed functions that existed before whose docstring or doc comment did
  not change (a list for a docs pass);
- imports: added imports that break the profile's `guards.forbid_imports`;
- hot-paths: changed files on the profile's `guards.hot_paths` (or default auth /
  permission / middleware patterns): needs a measured query count or timing;
- tests: added test lines against added code lines (tests.md budget: 1.5x, flag 2x);
- unreviewed: what changed since --reviewed (the head the last review saw).

Prints a markdown summary; --json writes the details. Exits 0: it informs, triage decides.
Each item is a candidate, not a finding: triage keeps it only with a reason.

--staged checks base..(the index), for a pre-commit hook. --quick skips the slow parts
(an uncached baseline, stale-docs) for a check after each step. --strict exits 1 when any
`flag` is found (the hook blocks on it; candidates never block).
"""

import argparse
import ast
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h0_roadmap_map import write_file

# Comment syntax by extension: (line markers, block (open, close) pairs).
HASH = (("#",), ())
SLASH = (("//",), (("/*", "*/"),))
SYNTAX = {
    ".py": HASH, ".sh": HASH, ".rb": HASH, ".ex": HASH, ".exs": HASH, ".yml": HASH,
    ".yaml": HASH, ".toml": HASH, ".r": HASH, ".pl": HASH,
    ".js": SLASH, ".mjs": SLASH, ".cjs": SLASH, ".ts": SLASH, ".tsx": SLASH, ".jsx": SLASH,
    ".go": SLASH, ".java": SLASH, ".kt": SLASH, ".swift": SLASH, ".c": SLASH, ".h": SLASH,
    ".cpp": SLASH, ".cs": SLASH, ".rs": SLASH, ".php": SLASH, ".dart": SLASH,
    ".css": ((), (("/*", "*/"),)), ".scss": SLASH, ".less": SLASH,
    ".vue": (("//",), (("/*", "*/"), ("<!--", "-->"))),
    ".html": ((), (("<!--", "-->"),)), ".heex": ((), (("<!--", "-->"), ("<%!--", "--%>"))),
    ".svelte": (("//",), (("/*", "*/"), ("<!--", "-->"))),
}
SKIP = re.compile(r"(^|/)(migrations?|vendor|node_modules|dist|build|__snapshots__|priv/gettext|locale)/"
                  r"|\.(lock|min\.js|snap|po|pot|json|md|txt|csv|svg)$|(^|/)(package-lock|yarn\.lock|mix\.lock)")
TEST = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)(/|$)|(^|/)test_[^/]*$|_test\.\w+$|\.(spec|test)\.\w+$")

# Workflow vocabulary. Ids are flagged anywhere in added code; words only inside comments.
VOCAB_IDS = re.compile(r"\b([DQBP]-\d+|T-\d{2,}|U-\d{3}|AC-\d+|RT-\d+|R-\d+|PF-\d+)\b")
VOCAB_WORDS = re.compile(
    r"\b(per the plan|in the plan|the plan says|(?<![\w-])plan\.md|review round|round [12]\b|decider|mutants?\b|"
    r"mutation test|red[- /]green|red on (head|base)|checkpoint|orchestrator|disbelieve|grill|"
    r"phase \d|review thread|reviewer asked|as requested in review|h0\b)", re.I)
# Twins: a comment admitting a second implementation. Strong wording is a flag; weak wording,
# or any twin naming the other stack (backend <-> frontend mirrors are normal), is a candidate.
TWINS = re.compile(
    r"(keep (this |these |it |them )?(in sync|in line|in step|aligned)|must stay in sync|"
    r"same (rule|logic|check|condition|query) as|duplicat\w* (in|from|of)\b|copied from (`|\w+\.\w)|"
    r"kept in line with|in parity with|parity test)", re.I)
TWINS_WEAK = re.compile(r"(must (match|mirror)|\bmirrors\b|also (implemented|computed|checked) in)", re.I)
OTHER_STACK = re.compile(r"\b(frontend|backend|client|server)\b", re.I)
LANG = {"py": "py", "js": "js", "ts": "js", "vue": "js", "mjs": "js", "cjs": "js", "jsx": "js",
        "tsx": "js", "ex": "ex", "exs": "ex", "heex": "ex", "rb": "rb", "go": "go", "java": "jvm",
        "kt": "jvm", "rs": "rs", "php": "php", "cs": "cs", "sql": "sql", "sh": "sh", "bash": "sh",
        "yml": "yaml", "yaml": "yaml", "json": "json", "toml": "toml", "conf": "conf"}
FILE_REF = re.compile(r"\b[\w/.-]+\.(" + "|".join(LANG) + r")\b")
DEF = re.compile(r"^\s*(async\s+)?(def|defp|defmacro|function|fn|func|class)\s+([A-Za-z_][\w!?]*)"
                 r"|^\s*(export\s+)?(const|let)\s+([A-Za-z_]\w*)\s*=\s*(async\s*)?\(?[^=]*\)?\s*=>"
                 r"|^\s*([A-Za-z_]\w*)\s*\([^)]*\)\s*\{\s*$")
IMPORT = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+)|.*\bfrom\s+['\"]([^'\"]+)['\"]|"
                    r".*\brequire\(\s*['\"]([^'\"]+)['\"]\)|(?:alias|import|use)\s+([A-Z][\w.]+))")
DEFAULT_HOT = ["*permission*", "*auth*", "*middleware*", "*policy*", "*policies*", "*session*",
               "*router*", "*plug*"]


def twin_severity(path, text):
    """`flag` for a comment that plainly admits a second implementation, `candidate` for weak wording or a twin
    in another stack or language, None when it admits none."""
    strong, weak = TWINS.search(text), TWINS_WEAK.search(text)
    if not (strong or weak):
        return None
    own = LANG.get(path.rsplit(".", 1)[-1].lower())
    other_lang = any(LANG[m.group(1)] != own for m in FILE_REF.finditer(text))
    if weak and not strong or OTHER_STACK.search(text) or other_lang:
        return "candidate"
    return "flag"


def git(repo, *args):
    """Stdout of a git command run in repo; empty when it fails."""
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True,
                          errors="replace", check=False).stdout


def ext(path):
    return os.path.splitext(path)[1].lower()


def kind(path):
    """`test` or `code` for a file whose comments can be read; None for skipped (generated, vendored, data) files."""
    if SKIP.search(path) or ext(path) not in SYNTAX:
        return None
    return "test" if TEST.search(path) else "code"


def added_lines(repo, base, head):
    """{path: [(line_no, text)]} of added lines, and {path: set(changed new-line numbers)}."""
    out, files, path, n = {}, {}, None, 0
    for line in git(repo, "diff", "-U0", "--no-color", "--no-renames", f"{base}..{head}").splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
            if path:
                out.setdefault(path, [])
        elif line.startswith("@@") and path:
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            n = int(m.group(1))
        elif path and line.startswith("+") and not line.startswith("+++"):
            out[path].append((n, line[1:]))
            n += 1
    for p, rows in out.items():
        files[p] = {r[0] for r in rows}
    return out, files


def line_kinds(path, text):
    """{line_no: "comment" | "doc" | "code"} for every non-blank line of a file. Python uses
    tokenize and ast (exact); other languages a scanner that follows block comments."""
    kinds = {}
    src = text.splitlines()
    if ext(path) == ".py":
        import io
        import tokenize
        try:
            for tok in tokenize.generate_tokens(io.StringIO(text).readline):
                if tok.type == tokenize.COMMENT and not src[tok.start[0] - 1][:tok.start[1]].strip():
                    kinds[tok.start[0]] = "comment"
            for node in ast.walk(ast.parse(text)):
                body = getattr(node, "body", None)
                if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                        and isinstance(getattr(body[0], "value", None), ast.Constant) \
                        and isinstance(body[0].value.value, str):
                    for n in range(body[0].lineno, body[0].end_lineno + 1):
                        kinds[n] = "doc"
        except (SyntaxError, tokenize.TokenError, IndentationError, ValueError):
            pass
        for i, l in enumerate(src, 1):
            if l.strip() and i not in kinds:
                kinds[i] = "code"
        return kinds
    markers, blocks = SYNTAX[ext(path)]
    close, doc = None, False
    for i, l in enumerate(src, 1):
        s = l.strip()
        if not s:
            continue
        if close:
            kinds[i] = "doc" if doc else "comment"
            if close in s:
                close = None
            continue
        if ext(path) in (".ex", ".exs") and re.match(r'@(module|type)?doc\s+(~[sS])?"""', s):
            kinds[i], close, doc = "doc", '"""', True
            continue
        if any(s.startswith(m) for m in markers):
            kinds[i] = "comment"
            continue
        hit = next(((o, c) for o, c in blocks if s.startswith(o)), None)
        if hit:
            doc = s.startswith("/**")
            kinds[i] = "doc" if doc else "comment"
            if hit[1] not in s[len(hit[0]):]:
                close = hit[1]
            continue
        kinds[i] = "code"
    return kinds


def classify(path, lines, text):
    """(line number, text, comment) for each non-blank added line: comment is True for a comment, `doc` for a
    docstring, False for code."""
    kinds = line_kinds(path, text)
    res = []
    for no, t in lines:
        k = kinds.get(no)
        if not t.strip() or not k:
            continue
        res.append((no, t, True if k == "comment" else "doc" if k == "doc" else False))
    return res


def comment_blocks(rows, min_len=3):
    """Runs of consecutive added comment lines (docstrings excluded)."""
    blocks, cur = [], []
    for no, text, c in rows:
        if c is True and (not cur or no == cur[-1][0] + 1):
            cur.append((no, text))
            continue
        if len(cur) >= min_len:
            blocks.append(cur)
        cur = [(no, text)] if c is True else []
    if len(cur) >= min_len:
        blocks.append(cur)
    return [b for b in blocks if not re.search(r"license|copyright|eslint|noqa|type: ignore|@ts-", b[0][1], re.I)]


def stats(repo, base, head):
    """Added code, test, comment and docstring line counts and added comment blocks of base..head;
    returns (stats, added lines, changed line numbers)."""
    added, changed = added_lines(repo, base, head)
    s = {"code": 0, "test": 0, "comment": 0, "doc": 0, "blocks": [], "rows": {}}
    for path, lines in added.items():
        k = kind(path)
        if not k:
            continue
        rows = classify(path, lines, file_at(repo, head, path))
        s["rows"][path] = rows
        for _, _, c in rows:
            if k == "test":
                s["test"] += 1
            else:
                s["code"] += 1
                s["comment"] += c is True
                s["doc"] += c == "doc"
        if k == "code":
            s["blocks"] += [(path, b) for b in comment_blocks(rows)]
    return s, added, changed


def baseline(repo, ref, exclude_authors, n=60, cached_only=False):
    """Comment share and 3+ line blocks per 1000 code lines in recent commits on ref by
    other authors. Cached per (repo, ref sha, authors)."""
    sha = git(repo, "rev-parse", ref).strip()
    if not sha:
        return None
    key = hashlib.sha1(f"{os.path.abspath(repo)}|{sha}|{sorted(exclude_authors)}|3".encode()).hexdigest()[:16]
    cache = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "h0", "diff_guard")
    path = os.path.join(cache, f"baseline-{key}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    if cached_only:
        return None
    rows = git(repo, "log", "--no-merges", "--format=%H%x09%ae%x09%an", "-n", "600", sha).splitlines()
    picked = [r.split("\t")[0] for r in rows
              if not any(a and (a.lower() in r.lower()) for a in exclude_authors)][:n]
    code = comment = blocks = 0
    for c in picked:
        s, _, _ = stats(repo, f"{c}^", c)
        if s["code"] > 1500:  # skip vendored drops and generated code
            continue
        code += s["code"]
        comment += s["comment"]
        blocks += len(s["blocks"])
    b = {"ref": ref, "sha": sha[:10], "commits": len(picked), "code": code,
         "comment_share": round(comment / code, 4) if code else None,
         "blocks_per_1k": round(blocks * 1000 / code, 2) if code else None}
    write_file(path, json.dumps(b))
    return b


def file_at(repo, ref, path):
    """A file's text at a ref; empty when it is not there."""
    return subprocess.run(["git", "-C", repo, "show", f"{ref}:{path}"], capture_output=True,
                          text=True, errors="replace", check=False).stdout


def stale_docs(repo, base, head, changed):
    """Functions that existed at base, whose body changed but whose doc did not."""
    out = []
    for path, lines in changed.items():
        if kind(path) != "code":
            continue
        new, old = file_at(repo, head, path), file_at(repo, base, path)
        if not old:
            continue
        if ext(path) == ".py":
            try:
                tree = ast.parse(new)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                doc = ast.get_docstring(node, clean=False)
                if not doc or not node.body:
                    continue
                d0, d1 = node.body[0].lineno, node.body[0].end_lineno
                body = set(range(d1 + 1, (node.end_lineno or d1) + 1))
                if isinstance(node, ast.ClassDef):
                    continue  # class bodies change for many reasons; methods are checked
                if len(body & lines) >= 3 and d1 > d0 and not set(range(d0, d1 + 1)) & lines \
                        and re.search(rf"def\s+{re.escape(node.name)}\b", old):
                    out.append((path, node.lineno, node.name))
        else:
            out += _stale_generic(path, new, old, lines)
    return out


def _stale_generic(path, new, old, lines):
    """Doc comment block or @doc right above a def; the def's body changed, the doc did not."""
    src, res = new.splitlines(), []
    markers, blocks = SYNTAX[ext(path)]
    starts = [i for i, l in enumerate(src) if DEF.match(l)]
    for k, i in enumerate(starts):
        m = DEF.match(src[i])
        name = next(g for g in (m.group(3), m.group(6), m.group(8)) if g) if m else None
        j, doc = i - 1, []
        while j >= 0 and (src[j].strip().startswith(tuple(markers) + ("*", "/**", "@doc", "@spec", '"""'))
                          or (doc and src[j].strip() == "")):
            if src[j].strip():
                doc.append(j + 1)
            j -= 1
        doc = [d for d in doc if not src[d - 1].strip().startswith("@spec")]
        if len(doc) < 2 or not name or name not in old:
            continue
        end = starts[k + 1] if k + 1 < len(starts) else len(src)
        body = set(range(i + 2, end + 1))
        if len(body & lines) >= 3 and not set(doc) & lines:
            res.append((path, i + 1, name))
    return res


def load_guards(profile):
    """The `guards` settings from the profile's yaml block; empty when there is no profile or it does not parse."""
    if not profile or not os.path.exists(profile):
        return {}
    with open(profile, encoding="utf-8", errors="replace") as f:
        text = f.read()
    m = re.search(r"```ya?ml\n(.*?)```", text, re.S)
    try:
        import yaml
        data = yaml.safe_load(m.group(1) if m else text) or {}
    except Exception:
        return {}
    return data.get("guards") or {}


def match(path, globs):
    """True when the path, at any depth or by its file name, matches one of the globs."""
    return any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(path, f"**/{g}") or
               fnmatch.fnmatch(os.path.basename(path), g) for g in globs)


def main(argv):
    """Runs every guard on base..head, prints the markdown summary and writes --json; returns 1 only with --strict
    and a flag found."""
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--reviewed")
    ap.add_argument("--profile")
    ap.add_argument("--baseline-ref")
    ap.add_argument("--exclude-author", action="append", default=[])
    ap.add_argument("--json")
    ap.add_argument("--staged", action="store_true")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    repo, base, head = a.repo, a.base, a.head
    if a.staged:
        head = git(repo, "write-tree").strip()
    guards = load_guards(a.profile)
    s, added, changed = stats(repo, base, head)
    me = git(repo, "config", "user.email").strip()
    excl = a.exclude_author + ([me] if me else []) + ["claude", "noreply@anthropic"]
    bref = a.baseline_ref or guards.get("baseline_ref") or next(
        (r for r in ("origin/develop", "origin/main", "origin/master", "develop", "main", "master")
         if git(repo, "rev-parse", "--verify", "-q", r).strip()), None)
    bl = baseline(repo, bref, excl, cached_only=a.quick) if bref else None
    items = []

    def add(guard, where, what, sev="candidate"):
        """Records one guard item; severity `candidate` unless told `flag`."""
        items.append({"guard": guard, "where": where, "what": what, "severity": sev})

    # comments
    share = s["comment"] / s["code"] if s["code"] else 0
    base_share = guards.get("comment_baseline") or (bl or {}).get("comment_share") or 0.03
    limit = max(2 * base_share, base_share + 0.03)
    if s["code"] >= 200 and share > limit and s["comment"] >= 15:
        add("comments", "diff", f"comment lines {share:.1%} of added code ({s['comment']}/{s['code']}); "
            f"repo baseline {base_share:.1%}: cut to the non-obvious why", "flag")
    for path, b in s["blocks"]:
        add("comments", f"{path}:{b[0][0]}", f"{len(b)}-line comment: {b[0][1].strip()[:90]}")
    # vocab and twins
    for path, rows in s["rows"].items():
        for no, text, c in rows:
            if VOCAB_IDS.search(text):
                add("vocab", f"{path}:{no}", f"workflow id in code: {VOCAB_IDS.search(text).group(0)} · {text.strip()[:80]}", "flag")
            elif c and VOCAB_WORDS.search(text):
                add("vocab", f"{path}:{no}", f"workflow word in a comment: {VOCAB_WORDS.search(text).group(0)} · {text.strip()[:80]}")
            sev = twin_severity(path, text) if c else None
            if sev:
                add("twins", f"{path}:{no}", f"admits a second implementation: {text.strip()[:100]}", sev)
    # stale docs
    for path, line, name in ([] if a.quick else stale_docs(repo, base, head, changed)):
        add("stale-docs", f"{path}:{line}", f"`{name}` body changed, its doc did not: check it still says what the code does")
    # imports
    for rule in guards.get("forbid_imports") or []:
        frm, to = rule.get("from", "*"), rule.get("to", "")
        for path, lines in added.items():
            if not fnmatch.fnmatch(path, frm) or (rule.get("except") and fnmatch.fnmatch(path, rule["except"])):
                continue
            for no, text in lines:
                m = IMPORT.match(text)
                mod = next((g for g in m.groups() if g), "") if m else ""
                if mod and re.search(to, mod):
                    add("imports", f"{path}:{no}", f"{mod} imported from {frm}: {rule.get('why', 'forbidden by the profile')}", "flag")
    # hot paths
    hot = guards.get("hot_paths") or DEFAULT_HOT
    hit = sorted(p for p in added if kind(p) == "code" and match(p, hot))
    if hit:
        add("hot-paths", ", ".join(hit[:6]) + (" …" if len(hit) > 6 else ""),
            "changes code on a per-request / permission path: measure query count and timing at the "
            "profile's scale before and after" + ("" if guards.get("hot_paths") else " (default patterns)"))
    # tests
    budget = float(guards.get("test_budget", 1.5))
    ratio = s["test"] / s["code"] if s["code"] else (float("inf") if s["test"] else 0)
    if s["test"] >= 100 and ratio > budget:
        add("tests", "diff", f"test lines {s['test']} vs code lines {s['code']} ({ratio:.1f}x; the profile's "
            f"test budget is {budget}x): run the test audit")
    # unreviewed
    if a.reviewed:
        rv = git(repo, "rev-parse", a.reviewed).strip()
        hd = git(repo, "rev-parse", head).strip()
        if rv and rv != hd:
            anc = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", rv, hd], check=False).returncode == 0
            paths = list(added) or ["."]
            st = git(repo, "diff", "--shortstat", rv, hd, "--", *paths).strip()
            if st:
                n = git(repo, "rev-list", "--count", f"{rv}..{hd}").strip() if anc else "?"
                add("unreviewed", f"{a.reviewed[:10]}..{head}", f"changed since the last review "
                    f"({f'{n} commits' if anc else 'history rewritten'}): {st}; review it before handing back", "flag")

    summary = {"base": base, "head": head, "code_added": s["code"], "test_added": s["test"],
               "comment_lines": s["comment"], "doc_lines": s["doc"], "comment_share": round(share, 4),
               "baseline": bl, "items": items}
    by = {}
    for it in items:
        by.setdefault(it["guard"], []).append(it)
    print(f"## diff guard: {base[:10]}..{'(staged)' if a.staged else head}\n")
    print(f"Added: {s['code']} code lines ({s['comment']} comment, {s['doc']} docstring), {s['test']} test lines. "
          f"Baseline comment share: {base_share:.1%}" + (" (profile)" if guards.get("comment_baseline") else
          f" ({bl['commits']} commits on {bl['ref']} by other authors)" if bl and bl.get("code") else
          " (default: no commits by other authors)") + ".\n")
    if not items:
        print("No candidates.")
    else:
        print("| Guard | Flags | Candidates | First |\n| --- | --- | --- | --- |")
        for g in ("unreviewed", "imports", "twins", "vocab", "comments", "stale-docs", "tests", "hot-paths"):
            if g in by:
                f = sum(i["severity"] == "flag" for i in by[g])
                print(f"| {g} | {f} | {len(by[g]) - f} | {by[g][0]['where']}: {by[g][0]['what'][:80]} |")
        print("\nDetails (`flag` = likely real; candidates need a look):\n")
        for g, rows in by.items():
            for it in rows[:25]:
                print(f"- {g} · {it['severity']} · {it['where']} · {it['what']}")
            if len(rows) > 25:
                print(f"- {g}: {len(rows) - 25} more in the JSON")
    if a.json:
        write_file(a.json, json.dumps(summary, indent=1))
    flags = [i for i in items if i["severity"] == "flag"]
    if a.strict and flags:
        print(f"\n{len(flags)} flag(s): fix them, or record why in the run's decisions and commit with "
              "H0_GUARD_SKIP=<reason> (the hook logs the reason).")
        return 1
    return 0


if __name__ == "__main__":
    try:
        rc = main(sys.argv[1:])
    except Exception as e:  # informs only: never fail the caller's step
        print(f"diff guard failed: {e}")
        rc = 0
    sys.exit(rc)
