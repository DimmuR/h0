"""Migrations a change adds that drop or rename a column or table, for reviewers to check one by one.

    python3 -I deploy_drops.py <repo> <base> <head> [--out FILE]

During a rolling deploy old app servers keep running against the new schema and still select every column
they know, so a drop or rename in the same release as the code change breaks them until they are replaced.
Looks at migration files the change adds (Django, Alembic, Rails, plain SQL). Writes markdown only when it
finds one (stdout without --out); with nothing found it writes nothing and exits 0. Drops in a downgrade or
down function are left out: they only run on rollback. A base or head git can't read is an error.
"""

import argparse
import pathlib
import re
import subprocess
import sys

MIGRATION = re.compile(r"(^|/)(migrations|migrate|versions)/[^/]+\.(py|rb|sql)$")
DROPS = re.compile(
    r"migrations\.(RemoveField|DeleteModel|RenameField|RenameModel)\("
    r"|\b(batch_)?op\.(drop_column|drop_table|rename_table)\(|\bnew_column_name\s*="
    r"|\b(remove_column|remove_columns|drop_table|rename_column|rename_table)\b"
    r"|\bDROP\s+(COLUMN|TABLE)\b|\bRENAME\s+(COLUMN|TO)\b",
    re.I,
)
STATE_ONLY = re.compile(r"SeparateDatabaseAndState")
ROLLBACK = re.compile(r"^(\s*)def (downgrade|down)\b")


def git(repo, *args):
    """Output of a git command in repo; exits with its error when git fails, such as on a bad ref."""
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if r.returncode:
        sys.exit(r.stderr.strip() or f"git {args[0]} failed")
    return r.stdout


def upgrade_lines(text):
    """(line number, line) of a migration, without the bodies of its downgrade/down rollback functions."""
    skip = None
    for num, line in enumerate(text.splitlines(), 1):
        indent = len(line) - len(line.lstrip())
        if skip is not None and line.strip() and indent <= skip:
            skip = None
        rollback = ROLLBACK.match(line)
        if rollback:
            skip = len(rollback.group(1))
        if skip is None:
            yield num, line


def drops(repo, base, head):
    """[(path, line number, line, file uses SeparateDatabaseAndState)] per drop or rename in added migrations."""
    rows = []
    added = git(repo, "diff", "--name-only", "--diff-filter=A", f"{base}...{head}").splitlines()
    for path in (p for p in added if MIGRATION.search(p)):
        text = git(repo, "show", f"{head}:{path}")
        state = bool(STATE_ONLY.search(text))
        for num, line in upgrade_lines(text):
            if DROPS.search(line) and not line.lstrip().startswith(("#", "--")):
                rows.append((path, num, line.strip(), state))
    return rows


def markdown(rows):
    """The reviewer's list of drop and rename lines, with what to do about each."""
    lines = ["# Migrations that drop or rename", "",
             ("Old code still runs during a rolling deploy and selects these columns and tables. For each: split it "
              "(stop using it in this release, drop it in a later one) or say why it is safe (never read, nullable "
              "and unused, a deploy with downtime)."), ""]
    for path, num, text, state in rows:
        note = " (file uses SeparateDatabaseAndState: check whether this is state only)" if state else ""
        lines.append(f"- `{path}:{num}` `{text[:140]}`{note}")
    return "\n".join(lines) + "\n"


def main(argv):
    """Writes the list to --out or stdout; writes nothing when the change adds no drop or rename."""
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("base")
    ap.add_argument("head")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    for ref in (a.base, a.head):
        if ref.startswith("-"):
            sys.exit("base and head must be refs, not options")
    rows = drops(pathlib.Path(a.repo).resolve(), a.base, a.head)
    if not rows:
        return
    text = markdown(rows)
    if a.out:
        pathlib.Path(a.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main(sys.argv[1:])
