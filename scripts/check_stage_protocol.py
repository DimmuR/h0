"""Check that every skill the queue runs as a task stage carries the shared stage protocol.

    python3 -I check_stage_protocol.py [<h0 folder>]

For each row of STAGES: the skill's `<!-- h0:load … -->` block names stage-protocol (it then reads
templates/stage-protocol.md at run time; scripts/sync-preamble.sh fills the block), the skill fits
under MAX_SKILL characters with `## Task stage` inside it, the skill has an `## Task stage` section naming the stage in backticks, and the
queue's default config dispatches that stage to that skill. A skill carrying the protocol
with no row here is reported too, and so is a stage of any kind (h0_tchecks.STAGES) with no row
of its own in the queue's stage table (it would fall back to h0-build silently). Exit 0 when
all is well, 1 with one line per problem.
"""

import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h0_qbase
import h0_tchecks

STAGES = (
    ("h0-refine", "refine", "change:refine"),
    ("h0-research", "research", "research:research"),
    ("h0-research", "gather", "investigate:gather"),
    ("h0-research", "findings", "investigate:findings"),
    ("h0-plan", "plan", "change:plan"),
    ("h0-plan-review", "plan-check", "change:plan-check"),
    ("h0-implement", "implement:p<N>", "change:implement"),
    ("h0-review", "self-check:r<N>", "change:self-check"),
    ("h0-review", "self-check:r<N>", "restack:self-check"),
    ("h0-build", "proof", "change:proof"),
    ("h0-build", "pr-draft", "change:pr-draft"),
    ("h0-handover", "handover", "change:handover"),
    ("h0-feedback", "snapshot", "feedback:snapshot"),
    ("h0-feedback", "assess", "feedback:assess"),
    ("h0-feedback", "decide", "feedback:decide"),
    ("h0-feedback", "fix", "feedback:fix"),
    ("h0-feedback", "self-check:r<N>", "feedback:self-check"),
    ("h0-feedback", "replies", "feedback:replies"),
)

LOAD = re.compile(r"<!-- h0:load ([a-z -]+) -->")
MAX_SKILL = 18000


def task_stage_section(text):
    """The body of a skill's `## Task stage` section, or None when it has none."""
    m = re.search(r"^## Task stage\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1) if m else None


def check(h0, skills_map=None):
    """One line per problem with the stage skills under an h0 folder and the queue's stage table;
    [] when all is well."""
    skills_map = h0_qbase.DEFAULT_CONFIG["skills"] if skills_map is None else skills_map
    problems = []
    texts = {}
    for skill in sorted({row[0] for row in STAGES}):
        path = os.path.join(h0, "skills", skill, "SKILL.md")
        if not os.path.isfile(path):
            problems.append(f"{skill}: no SKILL.md")
            continue
        with open(path, encoding="utf-8") as f:
            texts[skill] = f.read()
        loads = LOAD.findall(texts[skill])
        if len(loads) != 1 or "stage-protocol" not in loads[0].split():
            problems.append(f"{skill}: its h0:load block doesn't name stage-protocol")
        if task_stage_section(texts[skill]) is None:
            problems.append(f"{skill}: no '## Task stage' section")
        if len(texts[skill]) > MAX_SKILL:
            problems.append(f"{skill}: {len(texts[skill])} characters, over {MAX_SKILL} (cut after a compaction)")
    for skill, stage, key in STAGES:
        section = task_stage_section(texts.get(skill, "")) or ""
        if f"`{stage}`" not in section:
            problems.append(f"{skill}: '## Task stage' does not name `{stage}`")
        kind, _, base = key.partition(":")
        sent = h0_qbase.stage_row({"skills": skills_map}, kind, base)["skill"]
        if sent != skill:
            problems.append(f"queue sends {key} to {sent}, not {skill}")
    for kind, stages in h0_tchecks.STAGES.items():
        for base in stages:
            if f"{kind}:{base}" not in skills_map and base not in skills_map:
                problems.append(f"queue has no skill for {kind}:{base}")
    listed = {row[0] for row in STAGES}
    for path in sorted(glob.glob(os.path.join(h0, "skills", "*", "SKILL.md"))):
        skill = os.path.basename(os.path.dirname(path))
        if skill in listed:
            continue
        with open(path, encoding="utf-8") as f:
            m = LOAD.search(f.read())
            if m and "stage-protocol" in m.group(1).split():
                problems.append(f"{skill}: carries the stage protocol but runs no stage listed in STAGES")
    return problems


def main(argv):
    """Prints the problems; exit code 1 when there are any."""
    h0 = argv[0] if argv else os.path.dirname(HERE)
    problems = check(h0)
    for p in problems:
        print(p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
