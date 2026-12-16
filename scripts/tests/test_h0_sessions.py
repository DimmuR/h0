import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_sessions as hs

EXAMPLES_DEFAULT = hs.EXAMPLES


def user(text, **kw):
    return dict({"type": "user", "cwd": "/w/tally", "timestamp": "2026-11-15T10:00:00Z",
                 "message": {"role": "user", "content": text}}, **kw)


def assistant(*blocks, **kw):
    return dict({"type": "assistant", "cwd": "/w/tally", "timestamp": "2026-11-15T10:01:00Z",
                 "message": {"role": "assistant", "content": list(blocks)}}, **kw)


def text(t):
    return {"type": "text", "text": t}


class Sessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.projects = os.path.join(self.tmp.name, "projects")
        self.state = os.path.join(self.tmp.name, "state", "h0", "sessions-last.json")
        patches = [mock.patch.object(hs, "STATE", self.state),
                   mock.patch.object(hs, "EXAMPLES", os.path.join(self.tmp.name, "none.md"))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def test_rated_lines_come_from_the_machine_folder_not_the_shipped_example(self):
        self.assertEqual(os.path.join(hs.H0, "_h0_context", "machine", "user-writing-examples.md"),
                         EXAMPLES_DEFAULT)
        path = os.path.join(self.tmp.name, "machine", "user-writing-examples.md")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            f.write("| Line h0 wrote | User | Why | Better |\n| --- | --- | --- | --- |\n| „a rated line” | great | x | — |\n")
        with mock.patch.object(hs, "EXAMPLES", path):
            self.assertIn("a rated line", hs.rated())
        self.assertEqual(set(), hs.rated())

    def session(self, folder, name, recs):
        d = os.path.join(self.projects, folder)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name + ".jsonl"), "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")

    def test_flags_internal_words_and_bare_ids_in_a_polish_session(self):
        self.session("-w-tally", "a", [
            user("<command-name>/h0-refine</command-name><command-args>S-03</command-args>"),
            assistant(text("Rozmiar: lane full, ryzyko średnie. Po ok zapiszę slice i słownik.\n"
                           "Zostaje Q-8 do odpowiedzi, reszta gotowa na jutro rano.\n"
                           "Około 4 dni; ryzykowne, bo dwie zmiany w bazie danych.")),
            user("co to jest lane? dziwnie to brzmi"),
        ])
        g = hs.gather(projects=self.projects)
        lines = {r["line"]: r["flags"] for r in g["flagged"]}
        self.assertIn("h0 word: lane, slice", lines["Rozmiar: lane full, ryzyko średnie. Po ok zapiszę slice i słownik."])
        self.assertEqual(["bare id: Q-8"], lines["Zostaje Q-8 do odpowiedzi, reszta gotowa na jutro rano."])
        self.assertNotIn("Około 4 dni; ryzykowne, bo dwie zmiany w bazie danych.", lines)
        self.assertEqual(1, len(g["friction"]))
        self.assertIn("Około 4 dni", g["friction"][0]["after"][-1])
        self.assertEqual({"h0-refine": 1}, g["sessions"][0]["skills"])

    def test_english_session_does_not_flag_h0_words_and_explained_ids_pass(self):
        self.session("-w-orbit", "b", [
            user("<command-name>/h0-hub</command-name>"),
            assistant(text("The item is blocked on one question about the export format.\n"
                           "D-12 (export runs as a job) is the decision that settles it.")),
        ])
        self.assertEqual([], hs.gather(projects=self.projects)["flagged"])

    def test_unattended_runs_count_tool_errors_only(self):
        self.session("-w-orbit", "c", [
            user("Read /h0/skills/h0-review/SKILL.md and follow it."),
            assistant(text("Zapisałem slice i outbox, reszta jutro, dziękuję bardzo za cierpliwość."),
                      {"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}),
            user([{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "Exit code 1\nboom"}]),
        ])
        g = hs.gather(projects=self.projects)
        self.assertEqual([], g["sessions"])
        self.assertEqual({"tally": 1}, g["unattended"])
        self.assertEqual([{"tool": "Bash", "count": 1, "sample": ["Exit code 1"]}], g["tool_errors"])
        self.assertEqual(0, g["flagged_total"])

    def test_sessions_without_h0_and_h0s_own_repo_are_skipped(self):
        self.session("-w-other", "d", [user("hello"), assistant(text("Cały slice gotowy, lane full, dzięki."))])
        self.session("-h0", "e", [user("<command-name>/h0-hub</command-name>", cwd=hs.H0),
                                  assistant(text("Cały slice gotowy, lane full, dzięki.", ), cwd=hs.H0)])
        g = hs.gather(projects=self.projects)
        self.assertEqual([], g["sessions"])
        self.assertEqual({}, g["unattended"])

    def test_compaction_summary_is_not_friction(self):
        self.session("-w-tally", "f", [
            user("<command-name>/h0-hub</command-name>"),
            user("This session is being continued from a previous conversation. what is it?"),
            user("summary what is going on", isCompactSummary=True),
        ])
        self.assertEqual([], hs.gather(projects=self.projects)["friction"])

    def test_mark_moves_the_window(self):
        self.session("-w-tally", "g", [user("<command-name>/h0-hub</command-name>"),
                                          assistant(text("Zostaje Q-8 do odpowiedzi, reszta gotowa na jutro rano."))])
        self.assertEqual(1, len(hs.gather(projects=self.projects)["sessions"]))
        hs.mark("2999-01-01T00:00:00")
        self.assertEqual("2999-01-01T00:00:00", hs.last()["at"])
        self.assertEqual([], hs.gather(projects=self.projects)["sessions"])

    def test_missing_session_folder_is_not_an_error(self):
        self.assertEqual(0, hs.main(["gather", "--projects", os.path.join(self.tmp.name, "nope")]))


if __name__ == "__main__":
    unittest.main()
