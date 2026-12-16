import contextlib
import io
import json
import os
import re
import unittest
from unittest import mock

import closed_files  # noqa: F401
import h0_lang
import h0_roadmap as hr
import h0_roadmap_map as hm
import h0_tbase
import h0_tlife
from test_h0_roadmap import PLAN3, TASK_MD, RoadmapCase

QUESTIONS = "# Questions\n\n## Q-1 Which fee?\n\nblocks: yes\nAnswer:\n\n## Q-2 Which chart?\n\nblocks: yes\n"


def boxes(page):
    """{id: (class list, y)} of the map's boxes."""
    out = {}
    for m in re.finditer(r'<(?:g|a) class="node ([^"]*)"[^>]*>.*?<rect class="box" x="[\d.]+" y="([\d.]+)".*?'
                         r'<text class="id"[^>]*>([^<]+)</text>', page):
        out[m.group(3)] = (m.group(1).split(), float(m.group(2)))
    return out


class MapCase(RoadmapCase):
    def setUp(self):
        super().setUp()
        self.path = self.roadmap("sk", "roadmap-tally.md")
        self.out = os.path.join(self.ctx, "work", "sk")
        os.makedirs(os.path.join(self.ctx, "project"), exist_ok=True)
        with open(os.path.join(self.ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
            f.write("language: pl\n")

    def page(self, work="sk", lang=None):
        return hm.work_page(self.ctx, work, self.out, lang)

    def rows(self, work="sk", lang="pl"):
        wd = os.path.join(self.ctx, "work", work)
        f = hm.feature(self.ctx, wd, hr.tasks_by_work(self.ctx).get(work, []), wd, lang)
        return {r["id"]: r for r in f["rows"]}, f


class Ahead(MapCase):
    def test_built_before_a_dependency_merged_is_said_and_listed(self):
        self.task("analiza", "sk", stage="plan", status="ready", roadmap="S-03")
        self.task("obserwacja", "sk", stage="self-check:r1", status="ready", roadmap="S-04")
        rows, f = self.rows()
        self.assertIn("zbudowane przed scaleniem S-03: po scaleniu trzeba je dopasować", rows["S-04"]["words"])
        section = hm.section(h0_lang.Lang("pl")["roadmap"], f)
        self.assertRegex(section, r'<div class="needs">.*\(S-04\).*zbudowane przed scaleniem S-03')


class Layout(MapCase):
    def test_every_dep_is_above_its_entry(self):
        b = boxes(self.page())
        self.assertEqual(len(b), 11)
        for e in hr.read_roadmap(self.path)["entries"]:
            for dep in e["deps"]:
                self.assertLess(b[dep][1], b[e["id"]][1], f"{dep} → {e['id']}")
        self.assertLess(b["F-01"][1], b["F-02"][1])
        self.assertEqual(b["S-03"][1], b["S-09"][1])

    def test_a_skipped_row_gets_a_gap_and_the_edge_runs_through_it(self):
        rows = [{"id": "A", "deps": []}, {"id": "B", "deps": ["A"]}, {"id": "C", "deps": ["A", "B"]}]
        pos, edges, width, height = hm.layout(rows)
        self.assertLess(pos["A"][1], pos["B"][1])
        self.assertLess(pos["B"][1], pos["C"][1])
        long = next(pts for a, b, pts in edges if (a, b) == ("A", "C"))
        self.assertEqual(len(long), 4)
        bx, by = pos["B"]
        self.assertFalse(bx <= long[1][0] <= bx + hm.BOX_W, "the long edge crosses B")

    def test_a_cycle_or_unknown_dep_does_not_hang(self):
        rows = [{"id": "A", "deps": ["B"]}, {"id": "B", "deps": ["A", "Z"]}]
        pos, _, _, _ = hm.layout(rows)
        self.assertEqual(set(pos), {"A", "B"})


class States(MapCase):
    def test_states_labels_and_summary(self):
        self.task("zrodla-danych", "sk", "merged", "done", pr=3)
        d = self.task("skaner-wskaznikow", "sk", "implement:p1", "running",
                      lock={"stage": "implement:p2", "run": "r", "pid": None})
        with open(os.path.join(d, "plan.md"), "w", encoding="utf-8") as f:
            f.write(PLAN3)
        q = self.task("portfel", "sk", "plan", "blocked:question", roadmap="S-02",
                      block={"since": "x", "question": "questions.md#Q-1", "partial": None})
        with open(os.path.join(q, "questions.md"), "w", encoding="utf-8") as f:
            f.write(QUESTIONS)
        rows, f = self.rows()
        self.assertEqual((rows["F-01"]["category"], rows["F-01"]["words"]), ("done", "scalone (PR #3)"))
        self.assertEqual((rows["S-09"]["category"], rows["S-09"]["words"]), ("building", "teraz: budowa, faza 2 z 3"))
        self.assertEqual((rows["S-02"]["category"], rows["S-02"]["words"]), ("yours", "czeka na Ciebie: 2 pytania"))
        self.assertEqual((rows["S-03"]["category"], rows["S-03"]["words"]), ("ready", "można zacząć"))
        self.assertEqual((rows["S-04"]["category"], rows["S-04"]["words"]), ("waits", "czeka na S-03"))
        self.assertEqual(f["summary"], "Razem: 11 · gotowe: 3 · w budowie: 1 · czeka na Ciebie: 1 · "
                                       "można zacząć: 2 · czeka na inne: 4")
        page = self.page()
        b = boxes(page)
        self.assertIn("yours", b["S-02"][0])
        self.assertIn('<text class="badge-text"', page)
        self.assertIn(">czeka na Ciebie</text>", page)
        self.assertIn('<html lang="pl">', page)
        self.assertIn("Na Ciebie czeka", page)

    def test_the_page_carries_the_shared_look_inline(self):
        for page in (self.page(), hm.overview_page(self.ctx, self.out)):
            self.assertEqual(1, page.count("h0 pages: the shared look"))
            self.assertNotIn('rel="stylesheet"', page)

    def test_english_roadmap_english_words(self):
        self.roadmap("sr", "roadmap-recipes.md")
        d = self.task("3666-ask-to-unhide", "sr", "in-review", "waiting:maintainer", pr=3696)
        fb = self.feedback("3666-ask-to-unhide", "replies", "waiting:user")
        self.assertTrue(fb)
        rows, f = self.rows("sr", "en")
        self.assertEqual(rows["S-23"]["category"], "yours")
        self.assertEqual(rows["S-23"]["words"], "PR #3696 in review; feedback: replies drafted, your turn")
        self.assertEqual(f["summary"], "7 tasks: 6 done, 1 waiting on you")
        self.assertIn('<html lang="en">', self.page("sr", "en"))
        self.assertTrue(d)

    def test_english_wording_of_waits_and_questions(self):
        L = h0_lang.Lang("en")["roadmap"]
        self.assertEqual(L.n("questions", 1), "waiting on you: 1 question")
        self.assertEqual(L.n("questions", 0), "waiting on you: a question")
        self.assertEqual(hm.summary(L, [{"category": "waits"}, {"category": "waits"}, {"category": "ready"}]),
                         "3 tasks: 1 can start, 2 wait")
        P = h0_lang.Lang("pl")["roadmap"]
        self.assertEqual([P.n("questions", n) for n in (1, 3, 5, 22)],
                         ["czeka na Ciebie: 1 pytanie", "czeka na Ciebie: 3 pytania", "czeka na Ciebie: 5 pytań",
                          "czeka na Ciebie: 22 pytania"])
        self.assertEqual(hm.summary(P, [{"category": "waits"}, {"category": "ready"}]),
                         "Razem: 2 · można zacząć: 1 · czeka na inne: 1")

    def test_language_follows_the_profile_unless_given(self):
        self.assertIn('<html lang="pl">', self.page())
        self.assertIn('<html lang="en">', self.page(lang="en"))
        self.assertIn(">can start</text>", self.page(lang="en"))

    def test_box_links_to_the_report_only_when_it_exists(self):
        d = self.task("skaner-wskaznikow", "sk", "plan", "ready")
        self.assertNotIn("report.html", self.page())
        with open(os.path.join(d, "report.html"), "w", encoding="utf-8") as f:
            f.write("<p>r</p>")
        page = self.page()
        self.assertIn('<a class="node building link" href="tasks/skaner-wskaznikow/report.html">', page)
        elsewhere = hm.work_page(self.ctx, "sk", os.path.join(self.tmp.name, "out"))
        self.assertIn('href="../_h0_context/work/sk/tasks/skaner-wskaznikow/report.html"', elsewhere)


class Foundation(MapCase):
    def test_foundation_entries_carry_a_small_label(self):
        with open(self.path, encoding="utf-8") as f:
            text = f.read()
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text.replace("id: F-01\n", "id: F-01\nkind: foundation\n"))
        page = self.page(lang="en")
        self.assertEqual(page.count('class="kind"'), 1)
        self.assertRegex(page, r'<text class="id"[^>]*>F-01</text><text class="kind"[^>]*>foundation</text>')
        self.assertIn(">fundament<", self.page(lang="pl"))


class Story(MapCase):
    def test_story_is_the_main_text_and_the_outcome_the_fallback(self):
        with open(self.path, encoding="utf-8") as f:
            text = f.read()
        text = text.replace("id: S-02\n", "id: S-02\nstory: \"Widzisz swój portfel: ile wpłaciłeś i ile zarobiłeś\"\n")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)
        e = {x["id"]: x for x in hr.read_roadmap(self.path)["entries"]}
        self.assertEqual(e["S-02"]["story"], "Widzisz swój portfel: ile wpłaciłeś i ile zarobiłeś")
        self.assertIsNone(e["S-03"]["story"])
        rows, _ = self.rows()
        self.assertEqual(rows["S-02"]["story"], "Widzisz swój portfel: ile wpłaciłeś i ile zarobiłeś")
        self.assertEqual(rows["S-03"]["story"], e["S-03"]["fields"]["outcome"])
        page = self.page()
        self.assertIn('<text class="t" x="', page)
        self.assertIn(">Widzisz swój portfel: ile</text>", page)
        self.assertIn('<text class="id"', page)
        screen = hr.text(hr.view(self.ctx, "sk"))
        self.assertIn("S-02  Widzisz swój portfel: ile wpłaciłeś i ile", screen)
        self.assertIn("S-03  analiza tickera", screen)


class Refresh(MapCase):
    def setUp(self):
        super().setUp()
        self.d = self.task("skaner-wskaznikow", "sk")
        with open(os.path.join(self.d, "task.md"), "w", encoding="utf-8") as f:
            f.write(TASK_MD)
        h0_tlife.set_field(self.d, "lane", "lean")
        self.html = os.path.join(self.out, "roadmap.html")

    def read(self):
        with open(self.html, encoding="utf-8") as f:
            return f.read()

    def test_transitions_rewrite_the_map(self):
        self.assertFalse(os.path.exists(self.html))
        task = h0_tlife.start(self.ctx, self.d, "refine")
        self.assertIn("teraz: doprecyzowanie", self.read())
        with open(os.path.join(self.d, "runs", task["lock"]["run"], "result.json"), "w", encoding="utf-8") as f:
            json.dump({"outcome": "blocked", "question": "questions.md#Q-1"}, f)
        h0_tlife.end(self.ctx, self.d, "refine")
        self.assertIn("czeka na Ciebie: pytanie", self.read())
        h0_tlife.unblock(self.d)
        self.assertIn("ready", boxes(self.read())["S-09"][0])
        h0_tlife.gh_stage(self.d, "merged", pr=8)
        self.assertIn("scalone (PR #8)", self.read())
        self.assertFalse(os.path.exists(os.path.join(self.ctx, "roadmap.html")))

    def test_the_overview_is_refreshed_when_it_exists(self):
        hm.write(self.ctx)
        overview = os.path.join(self.ctx, "roadmap.html")
        self.assertTrue(os.path.exists(overview))
        h0_tlife.block(self.d, "conflict")
        with open(overview, encoding="utf-8") as f:
            self.assertIn("zablokowane: konflikt przy scalaniu", f.read())

    def test_a_broken_render_does_not_stop_the_transition(self):
        err = io.StringIO()
        with mock.patch.object(hm, "feature", side_effect=RuntimeError("boom")), contextlib.redirect_stderr(err):
            task = h0_tlife.block(self.d, "question")
        self.assertEqual(task["status"], "blocked:question")
        self.assertEqual(h0_tbase.load(self.d)["status"], "blocked:question")
        self.assertIn("roadmap map not rendered: boom", err.getvalue())
        self.assertEqual(next(e for e in hr.read_roadmap(self.path)["entries"] if e["id"] == "S-09")
                         ["fields"]["status"], "blocked")
        with open(os.path.join(self.ctx, "queue", "writes.log"), encoding="utf-8") as f:
            self.assertIn("roadmap map not rendered for work/sk/tasks/skaner-wskaznikow: boom", f.read())


class Cli(MapCase):
    def test_map_default_and_out(self):
        r = self.cli("roadmap", "sk", "--map")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), os.path.join(self.ctx, "work", "sk", "roadmap.html"))
        out = os.path.join(self.tmp.name, "maps", "sk.html")
        r = self.cli("roadmap", "sk", "--map", "-o", out, "--lang", "en")
        self.assertEqual(r.stdout.strip(), out)
        with open(out, encoding="utf-8") as f:
            page = f.read()
        self.assertIn("11 tasks: 3 done, 4 can start, 4 wait", page)
        self.assertNotRegex(page, r'<script|<link|src="http|url\(http')

    def test_all_features_and_overview(self):
        self.roadmap("sr", "roadmap-recipes.md")
        self.single("3646-x", "A ticket", "todo")
        r = self.cli("roadmap", "--map")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), [os.path.join(self.ctx, "work", w, "roadmap.html") for w in ("sk", "sr")]
                         + [os.path.join(self.ctx, "roadmap.html")])
        with open(os.path.join(self.ctx, "roadmap.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn('<a href="#sk">', page)
        self.assertIn('<section id="sr">', page)

    def test_out_needs_map(self):
        self.assertEqual(self.cli("roadmap", "-o", "x.html").returncode, 2)

    def test_fix_apply_rewrites_the_map(self):
        self.task("skaner-wskaznikow", "sk", "plan", "ready")
        r = self.cli("roadmap", "--fix", "--apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"map: {os.path.join(self.ctx, 'work', 'sk', 'roadmap.html')}", r.stdout)
        with open(os.path.join(self.out, "roadmap.html"), encoding="utf-8") as f:
            self.assertIn("zaplanowane", f.read())


if __name__ == "__main__":
    unittest.main()


class IdeaBands(MapCase):
    def test_each_top_level_idea_gets_its_own_map_with_its_parts_and_a_count(self):
        from test_h0_roadmap import IDEAS
        d = os.path.join(self.ctx, "work", "mk")
        os.makedirs(d)
        with open(os.path.join(d, "roadmap.md"), "w", encoding="utf-8") as f:
            f.write(IDEAS)
        self.task("t02-public", "mk", stage="merged", status="done", roadmap="T-02")
        page = hm.work_page(self.ctx, "mk", d, "en")
        self.assertIn('<h3 class="band">cooks share recipes <span class="rid">(T-01, idea: 1 of 2 parts merged)', page)
        self.assertEqual(2, page.count('<div class="map">'))
        self.assertEqual(["idea"], boxes(page)["T-03"][0])
        self.assertIn(">part of T-01<", page)
        self.assertIn("3 tasks: 1 done, 1 can start, 1 archived", page)
        self.assertEqual(1, page.count('id="g-mk-T-01"'))
        self.assertIn(">archived<", page)
        self.assertIn("scalone 1 z 2 części", hm.work_page(self.ctx, "mk", d, "pl"))
