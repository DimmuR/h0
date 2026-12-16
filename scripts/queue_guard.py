"""PreToolUse hook for queue runs: nothing a queue agent runs reaches GitHub.

The queue starts every run with this hook (h0_qrun.stage_command). A Bash command that pushes, opens or edits
a PR or issue, posts a review or comment, writes a release, label, gist, repo or secret, or calls a writing
GitHub API is refused with exit 2, wherever it sits in a multi-line or compound command, and the agent is
told to leave it to the queue: what goes out is sent by the queue itself, only when the project's auto
switches let it (h0_qsend, h0_qitem), or by the user.
"""

import json
import re
import shlex
import subprocess
import sys

GIT_OPT_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
GH_WRITES = {
    "pr": {"create", "edit", "review", "comment", "ready", "merge", "close", "reopen", "lock", "unlock",
           "update-branch"},
    "issue": {"create", "edit", "comment", "close", "reopen", "delete", "transfer", "lock", "unlock", "pin",
              "unpin", "develop"},
    "run": {"rerun", "cancel", "delete"},
    "workflow": {"run", "enable", "disable"},
    "release": {"create", "edit", "delete", "upload", "delete-asset"},
    "label": {"create", "edit", "delete", "clone"},
    "gist": {"create", "edit", "delete", "rename"},
    "repo": {"create", "edit", "delete", "fork", "rename", "archive", "unarchive", "sync"},
    "secret": {"set", "delete"},
    "variable": {"set", "delete"},
    "cache": {"delete"},
    "alias": {"set", "import"},
}
GH_REPO_FLAGS = {"-R", "--repo"}
WRITE = {"POST", "PATCH", "PUT", "DELETE"}
FIELDS = {"-f", "-F", "--field", "--raw-field", "--input"}
OPS = set(";&|()")
SHELLS = ("bash", "sh", "zsh", "dash")
PROGS = ("git", "gh", "eval") + SHELLS
COMMENT_AFTER = " \t\n;&|()"
GIT_PUSHES = {"push", "send-pack"}
ALIAS_DEPTH = 5
QUEUE_OWNED = ("queue/stages.json", "queue/auto-sent.json", "queue/auto-items.json")


def unquoted_breaks(command):
    """The command with every newline, `$(` and backtick outside quotes turned into `;`, line continuations
    joined and `#` comments dropped."""
    out, quote, i = [], None, 0
    while i < len(command):
        c = command[i]
        if c == "\\" and quote != "'" and i + 1 < len(command):
            if command[i + 1] != "\n":
                out.append(command[i:i + 2])
            i += 2
            continue
        if quote:
            if c == quote:
                quote = None
            elif quote == '"' and (c == "`" or command.startswith("$(", i)):
                out.append(" ; ")
                i += 2 if c == "$" else 1
                continue
            out.append(c)
        elif c == "#" and (i == 0 or command[i - 1] in COMMENT_AFTER):
            i = (command + "\n").index("\n", i)
            continue
        elif c in "'\"":
            quote = c
            out.append(c)
        elif c == "\n" or c == "`" or command.startswith("$(", i):
            out.append(" ; ")
            i += 2 if c == "$" else 1
            continue
        else:
            out.append(c)
        i += 1
    return "".join(out)


def commands(command):
    """Each simple command as its words, quotes respected."""
    text = unquoted_breaks(command or "")
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()")
        lex.whitespace_split = True
        lex.commenters = ""
        toks = list(lex)
    except ValueError:
        toks = re.sub(r"([;&|()])", r" \1 ", text).split()
    cur = []
    for t in toks + [";"]:
        if t and set(t) <= OPS:
            if cur:
                yield cur
            cur = []
        else:
            cur.append(t)


def git_sub_at(w):
    """Where the git subcommand sits in a command's words, past git's own options."""
    i = 1
    while i < len(w) and w[i].startswith("-"):
        i += 2 if w[i] in GIT_OPT_ARG else 1
    return i


def git_sub(w):
    """The git subcommand in a command's words, past git's own options, or None."""
    i = git_sub_at(w)
    return w[i] if i < len(w) else None


def git_alias(w, depth):
    """What a git alias already in the user's or repo's config runs that a queue run may not, or None."""
    i = git_sub_at(w)
    if i >= len(w) or depth >= ALIAS_DEPTH:
        return None
    try:
        r = subprocess.run(["git", *w[1:i], "config", "--get", f"alias.{w[i]}"], capture_output=True, text=True,
                           timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    value = r.stdout.strip()
    if r.returncode or not value:
        return None
    if value.startswith("!"):
        return refused(value[1:], depth + 1)
    return refused(shlex.join(["git", *w[1:i]]) + " " + value, depth + 1)


def gh_api(w):
    """Whether a gh api call writes: a GraphQL mutation, a writing method, or fields sent without a method."""
    method = None
    for i, x in enumerate(w):
        if x in ("-X", "--method") and i + 1 < len(w):
            method = w[i + 1].upper()
        elif x.startswith("--method="):
            method = x.split("=", 1)[1].upper()
        elif x.startswith("-X") and len(x) > 2:
            method = x[2:].upper()
    if "graphql" in w:
        unseen = any(re.match(r"^query=[@$]", x) or x == "--input" or x.startswith("--input=") for x in w)
        return unseen or bool(re.search(r"\bmutation\b", " ".join(w)))
    if method:
        return method in WRITE
    return any(x in FIELDS or x.startswith(("--field=", "--raw-field=", "--input=")) for x in w)


def gh_words(w):
    """A gh command's words without the -R/--repo flag that may sit before the subcommand."""
    out, skip = [], False
    for x in w:
        if skip:
            skip = False
        elif x in GH_REPO_FLAGS:
            skip = True
        elif not x.startswith(("--repo=", "-R")):
            out.append(x)
    return out


def nested(prog, w, depth):
    """The command line a shell -c or eval runs, or None."""
    if depth >= 3:
        return None
    if prog in SHELLS:
        flags = [i for i, x in enumerate(w[1:-1], 1) if x.startswith("-") and not x.startswith("--") and "c" in x]
        return w[flags[0] + 1] if flags else None
    return " ".join(w[1:]) if prog == "eval" else None


def one(w, depth=0):
    """What one simple command does that a queue run may not, or None."""
    prog = w[0].rsplit("/", 1)[-1]
    if prog == "git":
        if any(x.startswith("alias.") for x in w):
            return "a git alias set on the command line"
        sub = git_sub(w)
        if sub == "subtree" and "push" in w[git_sub_at(w) + 1:]:
            return "git subtree push"
        return f"git {sub}" if sub in GIT_PUSHES else git_alias(w, depth)
    if prog != "gh":
        return None
    w = gh_words(w)
    if len(w) > 2 and w[2] in GH_WRITES.get(w[1], ()):
        return f"gh {w[1]} {w[2]}"
    return "a writing gh api call" if len(w) > 1 and w[1] == "api" and gh_api(w) else None


def refused(command, depth=0):
    """What a command does that a queue run may not, or None. Every git, gh, eval or shell word is judged
    from where it stands, so wrappers, keywords (if, do, !, {) and xargs or find -exec in front don't hide it.
    A guard against slips, not a sandbox: a script file that pushes gets through."""
    for words in commands(command):
        for i, x in enumerate(words):
            prog = x.rsplit("/", 1)[-1]
            if prog not in PROGS:
                continue
            w = words[i:]
            inner = nested(prog, w, depth)
            what = (refused(inner, depth + 1) if inner else None) or one(w, depth)
            if what:
                return what
    return None


def queue_auto(cmd):
    """`h0-queue.py ... auto` anywhere in the command, nested shells and python -c included: any mention of
    h0-queue / h0_queue with the word auto after it (a note that says 'auto' is refused too: better safe)."""
    flat = re.sub(r"[\\'\"]", "", cmd)
    return any(re.search(r"h0[-_]queue\b.*\bauto\b", c, re.DOTALL) for c in (cmd, flat))


def switch_touched(tool, inp):
    """A write to the queue's own switches or send log, which only the user and the queue make."""
    if tool == "Bash":
        cmd = inp.get("command", "")
        if queue_auto(cmd) or re.search(r"auto_push|auto_github|auto-items|\bh0_qitem\b", cmd):
            return "changing the queue's auto switches"
        if any(p in cmd for p in QUEUE_OWNED) and re.search(r">|\btee\b|\bsed\s+-i|\bmv\b|\bcp\b|\brm\b|write|dump", cmd):
            return "writing the queue's own settings"
        return None
    path = (inp.get("file_path") or inp.get("notebook_path") or "").replace("\\", "/")
    return "writing the queue's own settings" if path.endswith(QUEUE_OWNED) else None


def main():
    """Reads the hook's tool call from stdin; returns 2 with the reason on stderr when it is refused, else 0."""
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    tool, inp = data.get("tool_name"), data.get("tool_input") or {}
    what = switch_touched(tool, inp) or (refused(inp.get("command", "")) if tool == "Bash" else None)
    if not what:
        return 0
    print(f"h0 queue: {what} is not allowed in a queue run. Nothing goes to GitHub from here: leave it in the "
          "task's files (post.json, pr-comments.md, replies) and say so in result.json; the queue sends it "
          "itself when the project's or the PR's auto switch lets it, otherwise the user does.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
