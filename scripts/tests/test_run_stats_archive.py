import gzip
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import run_stats as rs

SID = "3a5b4de4-1f89-4a58-b0e5-55a20a5c8bf2"


class Archive(unittest.TestCase):
    def test_a_queue_stage_keeps_the_transcript_its_session_log_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = os.path.join(tmp, "claude", "projects", "-w-app")
            os.makedirs(proj)
            run = os.path.join(tmp, "ctx", "work", "w", "tasks", "t1", "runs", "2026-11-19-1600-plan")
            os.makedirs(run)
            with open(os.path.join(run, "session.log"), "w", encoding="utf-8") as f:
                f.write(f"16:00:00 session {SID}, cap 1500000 tokens\n16:00:20 used 10 of 1500000\n")
            with open(os.path.join(proj, f"{SID}.jsonl"), "w", encoding="utf-8") as f:
                for t in ("2026-11-19T15:00:01Z", "2026-11-19T15:05:00Z"):
                    f.write(json.dumps({"type": "user", "timestamp": t,
                                        "message": {"content": f"run dir {run}"}}) + "\n")
            with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(tmp, "claude")}):
                self.assertEqual([SID], rs.state_of(run)["SESSIONS"])
                self.assertEqual((1, 1), rs.archive(run))
                self.assertEqual((1, 1, 0), rs.archive_all(os.path.join(tmp, "ctx")))
            with open(os.path.join(run, "transcripts.md"), encoding="utf-8") as f:
                self.assertIn(SID, f.read())
            with gzip.open(os.path.join(tmp, "ctx", "transcripts", SID, f"{SID}.jsonl.gz"), "rt") as f:
                self.assertEqual(2, len(f.read().splitlines()))

    def test_two_archives_of_one_session_at_once_both_finish(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "s.jsonl")
            with open(src, "w", encoding="utf-8") as f:
                f.write("line\n")
            dest = os.path.join(tmp, "store", "s.jsonl.gz")
            real, calls = os.replace, []

            def replace(a, b):
                calls.append(a)
                if len(calls) == 1:
                    self.assertTrue(rs._gz_copy(src, dest))
                real(a, b)
            with mock.patch.object(rs.os, "replace", replace):
                self.assertTrue(rs._gz_copy(src, dest))
            with gzip.open(dest, "rt") as f:
                self.assertEqual("line\n", f.read())
            self.assertEqual(["s.jsonl.gz"], os.listdir(os.path.dirname(dest)))

    def make_run(self, root, sessions):
        run = os.path.join(root, "_h0_context", "work", "w", "tasks", "7-x", "runs", "r1")
        os.makedirs(run)
        with open(os.path.join(run, "state.md"), "w", encoding="utf-8") as f:
            f.write("RUN_ID: r1\n" + "".join(f"SESSION: {s}\n" for s in sessions))
        return run

    def make_transcript(self, cc, sid):
        proj = os.path.join(cc, "projects", "-proj")
        os.makedirs(proj, exist_ok=True)
        with open(os.path.join(proj, f"{sid}.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "timestamp": "2026-12-01T10:00:00Z",
                                "message": {"content": "run r1"}}) + "\n")
        return os.path.join(proj, f"{sid}.jsonl")

    def test_a_backfill_after_claude_code_cleanup_keeps_the_runs_session_rows(self):
        other = "9c0d1e2f-3a4b-4c5d-8e6f-7a8b9c0d1e2f"
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(tmp, "cc")}):
            run = self.make_run(os.path.join(tmp, "proj"), [SID, other])
            gone = self.make_transcript(os.path.join(tmp, "cc"), SID)
            subs = os.path.join(gone[:-len(".jsonl")], "subagents")
            os.makedirs(subs)
            with open(os.path.join(subs, "agent-a1.meta.json"), "w", encoding="utf-8") as f:
                json.dump({"description": "review the plan"}, f)
            with open(os.path.join(subs, "agent-a1.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"type": "user", "timestamp": "2026-12-01T10:00:30Z"}) + "\n")
            self.make_transcript(os.path.join(tmp, "cc"), other)
            rs.archive(run)
            os.remove(gone)
            self.assertEqual((1, 2, 0), rs.archive_all(os.path.join(tmp, "proj", "_h0_context")))
            with open(os.path.join(run, "transcripts.md"), encoding="utf-8") as f:
                text = f.read()
            self.assertIn(f"| {SID} | -proj |", text)
            self.assertIn(f"| {other} | -proj |", text)
            self.assertEqual(1, text.count(f"| {other} |"))
            self.assertIn(f"## {SID[:8]} subagents", text)
            self.assertIn("| a1 | 2026-12-01T10:00:30+00:00 | review the plan |", text)
            self.assertEqual(1, text.count("| a1 |"))

    def test_a_project_under_a_work_folder_keeps_its_transcripts_in_its_own_context(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(tmp, "cc")}):
            root = os.path.join(tmp, "work", "proj")
            run = self.make_run(root, [SID])
            self.make_transcript(os.path.join(tmp, "cc"), SID)
            rs.archive(run)
            self.assertTrue(os.path.isfile(os.path.join(root, "_h0_context", "transcripts", SID, f"{SID}.jsonl.gz")))
            self.assertFalse(os.path.exists(os.path.join(tmp, "transcripts")))
            later = os.path.join(os.path.dirname(run), "r2")
            os.makedirs(later)
            open(os.path.join(later, "state.md"), "w", encoding="utf-8").close()
            self.assertEqual(["r2"], rs.sibling_runs(run, "r1"))


if __name__ == "__main__":
    unittest.main()
