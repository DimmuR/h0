import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_artifacts as ha

CLI = os.path.join(SCRIPTS, "h0-artifacts.py")


class ArtifactsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.realpath(os.path.join(self.tmp.name, "_h0_context"))
        os.makedirs(self.ctx)
        self.old = os.environ.get("XDG_DATA_HOME")
        os.environ["XDG_DATA_HOME"] = os.path.join(self.tmp.name, "data")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("XDG_DATA_HOME", None)
        else:
            os.environ["XDG_DATA_HOME"] = self.old
        self.tmp.cleanup()

    def page(self, rel, text="<title>Bank import issues</title>"):
        path = os.path.join(self.ctx, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_a_rerun_of_the_same_place_replaces_the_line_and_the_newest_wins(self):
        e = self.page("inspections/bank-import-2026-11-27/report.html")
        aid = ha.add(self.ctx, "inspection", "Bank import", e, summary="3 problems", skill="h0-inspect", status="partial")
        self.assertEqual("inspection:inspections/bank-import-2026-11-27", aid)
        self.assertEqual(aid, ha.add(self.ctx, "inspection", "Bank import", e, summary="5 problems"))
        (row,) = ha.listing(self.ctx)
        self.assertEqual(("5 problems", "ok"), (row["summary"], row["status"]))
        self.assertEqual(2, len(ha.records(self.ctx)))

    def test_list_keeps_failed_ones_and_drops_removed_and_missing_entries(self):
        gone = self.page("share/old.html")
        ha.add(self.ctx, "page", "Old", gone)
        os.remove(gone)
        ha.add(self.ctx, "video", "Demo", os.path.join(self.ctx, "media", "demo.mp4"), status="failed",
               summary="the stack didn't start")
        keep = ha.add(self.ctx, "retro", "Retro", self.page("retro/2026-11-20.md", "# Retro"))
        drop = ha.add(self.ctx, "measurement", "Time", self.page("metrics/report.html"))
        ha.remove(self.ctx, drop)
        self.assertEqual({keep, "video:media/demo"}, {r["id"] for r in ha.listing(self.ctx)})
        self.assertEqual([keep], [r["id"] for r in ha.listing(self.ctx, kind="retro")])
        with self.assertRaises(ha.Refused):
            ha.add(self.ctx, "page", "Nothing", os.path.join(self.ctx, "nope.html"))
        with self.assertRaises(ha.Refused):
            ha.add(self.ctx, "report", "Bad kind", self.page("x.html"))

    def test_publishing_keeps_the_local_entry_and_survives_a_rerun(self):
        e = self.page("share/rules.html")
        aid = ha.add(self.ctx, "page", "Rules", e)
        ha.publish(self.ctx, aid, "https://claude.ai/artifact/abc")
        ha.add(self.ctx, "page", "Rules v2", e)
        (row,) = ha.listing(self.ctx)
        self.assertEqual((e, "https://claude.ai/artifact/abc", "Rules v2"), (row["entry"], row["published"], row["title"]))
        with self.assertRaises(ha.Refused):
            ha.publish(self.ctx, aid, "not a url")

    def test_machine_list_and_url_entries(self):
        aid = ha.add(None, "afterparty", "Release 2.1", "https://claude.ai/artifact/xyz")
        self.assertEqual([aid], [r["id"] for r in ha.listing(None)])
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, "data", "h0", "artifacts.jsonl")))

    def test_backfill_shows_then_writes_and_never_repeats(self):
        self.page("inspections/bank-import-2026-11-27/report.html")
        self.page("bench/reviews/night-2026-11-13-summary.md", "# Night replay")
        self.page("bench/reviews/cases/1/raw/dom.html")
        self.page("prototypes/2026-11-27-desk/screens-r23.html", "<title>Desk screens</title>")
        self.page("share/rules.html", "<title>Rules</title>")
        plan = ha.backfill(self.ctx)
        self.assertEqual(["inspection", "calibration", "prototype", "page"], [p[1] for p in plan])
        self.assertEqual([], ha.listing(self.ctx))
        ha.backfill(self.ctx, apply=True)
        self.assertEqual(4, len(ha.listing(self.ctx)))
        self.assertEqual([], ha.backfill(self.ctx))

    def test_pack_takes_the_page_and_what_it_links_and_leaves_private_files_out(self):
        home = os.path.expanduser("~")
        folder = os.path.join(self.ctx, "inspections", "sync")
        e = self.page("inspections/sync/report.html",
                      f'<img src="shots/a.png"><a href="{folder}/notes.md">n</a><a href="logs/run.log">l</a>'
                      f'<a href="../../share/other.html">o</a><img src="data:image/png;base64,AAAA">'
                      f'<p>ran in {home}/workspace/x</p>')
        self.page("inspections/sync/shots/a.png", "PNG")
        self.page("inspections/sync/notes.md", "![b](shots/b.png)")
        self.page("inspections/sync/shots/b.png", "PNG")
        self.page("inspections/sync/logs/run.log", "secret stuff")
        self.page("inspections/sync/prompts/checker.md", "prompt")
        self.page("share/other.html")
        aid = ha.add(self.ctx, "inspection", "Sync", e)
        res = ha.pack(self.ctx, aid)
        self.assertEqual(os.path.join(folder, "sync.zip"), res["path"])
        self.assertEqual(["report.html", "shots/a.png", "notes.md", "shots/b.png"], res["files"])
        self.assertEqual({"run.log": "private", "other.html": "outside"},
                         {os.path.basename(x["path"]): x["why"].split()[0] for x in res["skipped"]})
        with zipfile.ZipFile(res["path"]) as z:
            self.assertEqual({"sync/report.html", "sync/shots/a.png", "sync/notes.md", "sync/shots/b.png"},
                             set(z.namelist()))
            page = z.read("sync/report.html").decode()
        self.assertIn('<a href="./notes.md">', page)
        self.assertIn("ran in ~/workspace/x", page)
        self.assertNotIn(home, page)
        (row,) = ha.listing(self.ctx)
        self.assertEqual(res["path"], row["download"])
        os.remove(res["path"])
        self.assertNotIn("download", ha.listing(self.ctx)[0])

    def test_pack_refuses_a_file_with_a_secret_and_a_url_artifact(self):
        e = self.page("share/rules.html", "<p>token ghp_" + "a" * 36 + "</p>")
        aid = ha.add(self.ctx, "page", "Rules", e)
        with self.assertRaises(ha.Refused) as cm:
            ha.pack(self.ctx, aid)
        self.assertIn("rules.html:1 looks like a secret", str(cm.exception))
        self.assertEqual(["rules.html"], os.listdir(os.path.dirname(e)))
        with self.assertRaises(ha.Refused):
            ha.pack(None, ha.add(None, "afterparty", "Release", "https://claude.ai/artifact/xyz"))

    def test_pack_refuses_a_secret_right_after_a_word_ending_in_data_and_skips_only_data_uris(self):
        token = "ghp_" + "A" * 36
        for text in (f"<p>metadata:{token}</p>", f'<a href="x" data-x="1">userdata:{token}</a>'):
            with self.subTest(text=text[:20]):
                aid = ha.add(self.ctx, "page", "Meta", self.page("share/meta.html", text))
                with self.assertRaises(ha.Refused):
                    ha.pack(self.ctx, aid)
        aid = ha.add(self.ctx, "page", "Img", self.page("share/img.html", f'<img src="data:text/plain,{token}">'))
        self.assertEqual(["img.html"], ha.pack(self.ctx, aid)["files"])

    def test_pack_refuses_a_secret_in_a_linked_file_of_any_type_and_drops_the_earlier_zip(self):
        token = "ghp_" + "A" * 36
        e = self.page("prototypes/x/index.html", '<a href="seed.py">s</a> <a href="NOTES.TXT">n</a>')
        self.page("prototypes/x/seed.py", "GH_TOKEN = 'none'\n")
        self.page("prototypes/x/NOTES.TXT", "notes\n")
        aid = ha.add(self.ctx, "prototype", "Proto", e)
        zip_path = ha.pack(self.ctx, aid)["path"]
        for name in ("seed.py", "NOTES.TXT"):
            with self.subTest(name=name):
                self.page(f"prototypes/x/{name}", f"x\nGH_TOKEN = '{token}'\n")
                with self.assertRaises(ha.Refused) as cm:
                    ha.pack(self.ctx, aid)
                self.assertIn(f"{name}:2 looks like a secret", str(cm.exception))
                self.assertFalse(os.path.exists(zip_path))
                self.page(f"prototypes/x/{name}", "clean\n")
                ha.pack(self.ctx, aid)

    def test_cli_add_and_list_json(self):
        e = self.page("share/rules.html")
        out = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "add", "--kind", "page", "--title", "Rules",
                              "--entry", e, "--summary", "the rules"], capture_output=True, text=True, check=True)
        self.assertEqual("page:share/rules", out.stdout.strip())
        listed = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "list", "--json"],
                                capture_output=True, text=True, check=True)
        self.assertEqual(["the rules"], [r["summary"] for r in json.loads(listed.stdout)])


if __name__ == "__main__":
    unittest.main()
