import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_retro as hr
import h0_tbase
import h0_tlife

CLI = os.path.join(SCRIPTS, "h0_retro.py")
NOW = datetime.datetime(2026, 11, 15, 12, 0, 0)


class RetroCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))
        self.h0 = os.path.join(self.tmp.name, "h0")
        os.makedirs(os.path.join(self.h0, "templates"))

    def tearDown(self):
        self.tmp.cleanup()

    def task(self, task_id, stage="none", status="needs-triage", history=(), kind="change", **fields):
        d = h0_tlife.create(self.ctx, task_id, kind, **fields)
        with h0_tbase.editing(d) as it:
            it["stage"], it["status"] = stage, status
            it["history"] = [{"stage": s, "mode": "auto", "run": f"r-{s}-{i}", "start": a, "end": b, "outcome": o}
                             for i, (s, o, a, b) in enumerate(history)]
        return d

    def finished_task(self, task_id, day, **fields):
        return self.task(task_id, "handover", "waiting:user",
                         [("refine", "done", f"2026-11-{day:02d}T09:00:00", f"2026-11-{day:02d}T09:20:00"),
                          ("handover", "done", f"2026-11-{day:02d}T10:00:00", f"2026-11-{day:02d}T10:10:00")],
                         **fields)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def jsonl(self, path, rows):
        self.write(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


class TestDue(RetroCase):
    def test_finished_means_done_or_the_end_of_the_ladder(self):
        self.finished_task("a", 10)
        self.task("b", "self-check:r1", "ready", [("refine", "done", "2026-11-10T09:00:00", "2026-11-10T09:20:00")])
        self.task("c", "in-review", "waiting:maintainer")
        got = [(at[:10], it["id"]) for at, _, it in hr.finished(self.ctx)]
        self.assertEqual(sorted(i for _, i in got), ["a", "c"])
        self.assertIn(("2026-11-10", "a"), got)

    def test_two_days_after_the_last_retro_when_a_theme_waits(self):
        self.finished_task("i0", 10)
        line = hr.due(self.ctx, NOW)
        self.assertTrue(line.startswith("retro: 1 theme wait (1 task finished); say `retro` to pick 1-2"), line)
        hr.mark(self.ctx, "retro/2026-11-14.md", now="2026-11-14T12:00:00")
        self.assertIsNone(hr.due(self.ctx, NOW))
        self.assertIsNone(hr.due(self.ctx, NOW + datetime.timedelta(days=3)))
        self.finished_task("i1", 15)
        import h0_mailbox as mb
        mb.add(self.ctx, "Hub ran stop --now for 'stop'", note_type="h0")
        line = hr.due(self.ctx, NOW + datetime.timedelta(days=1))
        self.assertIn("2 themes wait (1 task finished; 1 note about h0)", line)

    def test_nothing_finished_is_never_due(self):
        self.task("a", "plan", "ready", [("refine", "done", "2026-10-01T09:00:00", "2026-10-01T09:20:00")])
        self.assertIsNone(hr.due(self.ctx, NOW))


class TestGather(RetroCase):
    def test_gathers_what_the_retro_discusses(self):
        d = self.finished_task("t-3472", 14, issue=3472, pr=3670)
        self.jsonl(os.path.join(d, "notes.jsonl"), [{"at": "2026-11-14T20:00:00", "minutes": 25, "bugs": 1,
                                                     "text": "export button off"}])
        self.jsonl(os.path.join(d, "decisions.jsonl"), [
            {"stage": "refine", "category": "scope", "recommended": "A", "chosen": "B", "question": "Base on S-09?",
             "at": "2026-11-14T09:10:00"},
            {"stage": "plan", "category": "scope", "recommended": "A", "chosen": "B (merge first)",
             "question": "Merge first?", "at": "2026-11-14T09:11:00"},
            {"stage": "plan", "category": "ui", "recommended": "A", "chosen": "A", "question": "Chart?",
             "at": "2026-11-14T09:12:00"}])
        with h0_tbase.editing(d) as it:
            it["redo"] = [{"question": "Q-2", "choice": "B", "commit": "abc1234", "at": "2026-11-14T11:00:00",
                           "done": None}]
        b = self.task("t-3646", "none", "blocked:question",
                      [("refine", "blocked", "2026-11-14T08:00:00", "2026-11-14T08:10:00")])
        self.assertTrue(b)
        self.write(os.path.join(self.ctx, "project", "profile.md"),
                   "# Profile\n\n```yaml\ntracker:\n  kind: github\n  repo: owner/repo\n```\n")
        case = os.path.join(self.ctx, "bench", "reviews", "cases", "3670")
        lab = lambda sev, kind: {"sev": sev, "kind": kind, "gist": f"{kind} gist", "by": "model"}
        self.write(os.path.join(case, "case.json"), json.dumps({
            "pr": 3670, "state": "open", "rounds": ["a", "b"], "comments": [
                {"id": 1, "body": "perm leak", "path": "x.py", "label": lab("S", "security")},
                {"id": 2, "body": "another leak", "path": "y.py", "label": lab("S", "security")},
                {"id": 3, "body": "nit", "path": "y.py", "label": lab("m", "style")},
                {"id": 4, "body": "unlabelled comment", "path": None}]}))
        self.write(os.path.join(case, "scores", "run-r1.json"), json.dumps({"matches": [
            {"id": 1, "verdict": "MISS"}, {"id": 2, "verdict": "HIT"}]}))
        self.jsonl(os.path.join(self.ctx, "mailbox", "project.jsonl"), [
            {"type": "entry", "id": "e1", "from": {"task": "t-3472", "run": "r"}, "delivered": "2026-11-10T10:00:00",
             "entry": {"kind": "lesson", "title": "A lesson"}}])
        self.jsonl(os.path.join(self.ctx, "mailbox", "backlog.jsonl"), [
            {"type": "entry", "id": f"b{i}", "from": {"task": "t-3472", "run": "r"},
             "delivered": "2026-11-14T10:00:00", "entry": {"kind": "follow-up", "title": f"F{i}"}} for i in range(5)])
        self.write(os.path.join(d, "handover.md"), "# Handover\n\n- Saving the form twice keeps only the last "
                   "update, so nobody loses a draft.\n- short\n")
        self.write(os.path.join(self.h0, "templates", "user-writing-examples.md"), "# Example\n\n"
                   "| Line h0 wrote | User | Why | Better |\n| --- | --- | --- | --- |\n| „a made-up line” | great | x | — |\n"
                   "| „another made-up line” | weird | y | z |\n")
        self.write(os.path.join(self.h0, "_h0_context", "machine", "user-writing-examples.md"),
                   "# Lines\n\n| Line h0 wrote | User | Why | Better |\n"
                   "| --- | --- | --- | --- |\n| „one source of the ticker” | great | says it | — |\n")

        g = hr.gather(self.ctx, h0=self.h0, offline=True, now=NOW)
        self.assertEqual([f["task"] for f in g["finished"]], ["3472"])
        f = g["finished"][0]
        self.assertEqual((f["user_minutes"], f["bugs"], f["reversals"]), ([25], [1], ["Q-2 → B"]))
        self.assertEqual(f["decisions"], 3)
        self.assertEqual([o["question"] for o in g["overrides"]], ["Base on S-09?", "Merge first?"])
        self.assertEqual(g["waits"][0]["task"], "t-3646")
        self.assertGreater(g["waits"][0]["hours"], 20)
        pr = g["prs"][0]
        self.assertEqual((pr["source"], pr["comments"], pr["labelled"]), ("bench", 4, 3))
        self.assertEqual([c["kind"] for c in pr["substantive"]], ["security", "security"])
        self.assertEqual(pr["escapes"], ["security gist"])
        self.assertEqual(g["approvals_oldest_days"], 5)
        self.assertEqual(g["follow_ups"]["mailbox"], 5)
        self.assertEqual(g["rated"], 1)
        self.assertEqual([t["line"] for t in g["to_rate"]],
                         ["Saving the form twice keeps only the last update, so nobody loses a draft."])
        lines = [c["line"] for c in g["candidates"]]
        rank = lambda want: next(i for i, ln in enumerate(lines) if want in ln)
        self.assertLess(rank("you found 1 bug after the build"), rank("runs waited"))
        self.assertLess(rank("1 maintainer comment got past every self-check round"), rank("1 lesson or profile fix waits for your OK"))
        for want in ("maintainers flagged security 2 times on 1 PR ", "you went against the recommendation 2 times on scope",
                     "1 answer h0 took on its own was reversed", "follow-ups belong to no task yet (oldest 1 day)",
                     "1 recent line h0 wrote for you to rate"):
            self.assertTrue(any(want in ln for ln in lines), (want, lines))
        out = hr.text(g)
        self.assertIn("rated lines: 1 in _h0_context/machine/user-writing-examples.md", out)
        self.assertIn("maintainer comments #3670 (bench, open, 2 rounds): 4, 3 labelled, 2 substantive (security 2), "
                      "1 got past self-check", out)
        self.assertIn("offer now: retro: 3 themes wait", out)
        self.assertEqual("what runs got wrong", g["themes"][0]["theme"])
        self.assertIn("themes (pick 1-2):\n  1. what runs got wrong:", out)

    def test_since_the_last_retro_and_no_tracker(self):
        old = self.finished_task("old", 3, pr=1)
        self.jsonl(os.path.join(old, "decisions.jsonl"), [
            {"stage": "refine", "category": "scope", "recommended": "A", "chosen": "B", "question": "Old?",
             "at": "2026-11-03T09:00:00"}])
        self.finished_task("new", 14, pr=2)
        self.write(os.path.join(self.ctx, "project", "profile.md"), "```yaml\ntracker:\n  kind: none\n  repo: \"\"\n```\n")
        hr.mark(self.ctx, "retro/2026-11-05.md", now="2026-11-05T00:00:00")
        g = hr.gather(self.ctx, h0=self.h0, now=NOW)
        self.assertEqual([f["task"] for f in g["finished"]], ["new"])
        self.assertEqual(g["overrides"], [])
        self.assertEqual(g["prs"], [{"pr": 2, "source": None}])
        self.assertIsNone(g["rated"])
        self.assertIn("since: last retro 2026-11-05T00:00:00 (retro/2026-11-05.md)", hr.text(g))

    def test_a_worry_profile_refresh_is_a_proposal_never_a_write(self):
        self.finished_task("a", 14)
        self.write(os.path.join(self.ctx, "work", "w", "roadmap.md"), "Ryzyko: timeout przy zewnętrznym API.\n")
        g = hr.gather(self.ctx, h0=self.h0, now=NOW, offline=True)
        self.assertFalse(g["worries"]["exists"])
        self.assertEqual(g["worries"]["changes"][0][:13], "new: outside:")
        self.assertTrue(any(c["fix"].startswith("worry profile") for c in g["candidates"]))
        self.assertIn("worry profile: none yet; a build proposes 1", hr.text(g))
        self.assertFalse(os.path.exists(os.path.join(self.ctx, "project", "worries.md")))

    def test_two_ideas_with_the_same_tickets_answer_suggest_a_project_default(self):
        for w, answer in (("market", "B umbrella with some sub-tickets"), ("desk", "B"), ("app", "A one ticket")):
            base = os.path.join(self.ctx, "archive" if w == "desk" else "", "work", w, "feature.md")
            self.write(base, f"---\nid: {w}\nkind: feature\ntickets: {answer}\n---\n\n# {w}\n")
        g = hr.gather(self.ctx, h0=self.h0, now=NOW, offline=True)
        self.assertEqual(["desk", "market"], sorted(g["tickets"]["common"]["works"]))
        self.assertTrue(any(c["fix"] == "tickets default (profile)" for c in g["candidates"]))
        self.assertIn("tickets: 3 ideas answered, no project default; 2 chose", hr.text(g))
        self.write(os.path.join(self.ctx, "project", "profile.md"), "```yaml\ntickets: B\n```\n")
        g = hr.gather(self.ctx, h0=self.h0, now=NOW, offline=True)
        self.assertFalse(any(c["fix"] == "tickets default (profile)" for c in g["candidates"]))

    def test_unrated_and_many_stored_leads_become_candidates(self):
        import h0_mailbox as mb
        rating = {"reach": "internal", "often": "rare", "damage": "minor", "undo": "easy", "effect": "x", "why": "y"}
        rows = [{"type": "entry", "id": f"e{i:02d}", "from": {"task": "t", "run": "r"}, "delivered": "d",
                 "entry": {"kind": "backlog", "type": "lead", "title": f"lead {i}", "rating": rating if i else None}}
                for i in range(22)]
        self.jsonl(os.path.join(self.ctx, "mailbox", "backlog.jsonl"), rows)
        self.assertEqual(21, mb.leads(self.ctx)[1])
        g = hr.gather(self.ctx, h0=self.h0, now=NOW, offline=True)
        self.assertEqual({"high": 0, "stored": 21, "unrated": 1}, g["leads"])
        fixes = [c["fix"] for c in g["candidates"]]
        self.assertIn("rate leads (hub)", fixes)
        self.assertIn("sweep leads (hub)", fixes)

    def test_changed_project_notes_make_a_contradiction_read_due_until_checked(self):
        import h0_knowledge as hk
        self.write(os.path.join(self.ctx, "project", "lessons.md"), "# Lessons\n\n## One\n\nRule.\n")
        g = hr.gather(self.ctx, h0=self.h0, now=NOW, offline=True)
        self.assertTrue(g["contradictions_due"])
        self.assertIn("contradictions: read and propose", [c["fix"] for c in g["candidates"]])
        hk.mark_checked(self.ctx)
        self.assertFalse(hr.gather(self.ctx, h0=self.h0, now=NOW, offline=True)["contradictions_due"])

    def test_cli_gather_writes_nothing_and_mark_writes_the_marker(self):
        self.finished_task("a", 14)
        before = sorted(os.path.join(r, f) for r, _, fs in os.walk(self.ctx) for f in fs)
        run = lambda *a: subprocess.run([sys.executable, "-I", CLI, *a], capture_output=True, text=True, check=False)
        out = run("gather", self.ctx, "--offline")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("finished: 1 task\n", out.stdout)
        js = run("gather", self.ctx, "--offline", "--json")
        self.assertEqual(json.loads(js.stdout)["finished"][0]["task"], "a")
        after = sorted(os.path.join(r, f) for r, _, fs in os.walk(self.ctx) for f in fs)
        self.assertEqual([p for p in after if not p.endswith(".task.lock")],
                         [p for p in before if not p.endswith(".task.lock")])
        self.assertEqual(run("gather", self.ctx, "--since", "monday").returncode, 2)
        self.assertEqual(run("mark", self.ctx, "--file", "retro/2026-11-15.md").returncode, 0)
        with open(os.path.join(self.ctx, "retro", "last.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["file"], "retro/2026-11-15.md")
        self.assertEqual(run("due", self.ctx).stdout, "")


if __name__ == "__main__":
    unittest.main()
