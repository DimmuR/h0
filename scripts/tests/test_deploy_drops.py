import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import deploy_drops

DJANGO = """operations = [
    migrations.AddField(model_name="page", name="new"),
    migrations.RemoveField(model_name="page", name="old"),
]
"""

ALEMBIC = """def upgrade():
    # op.drop_column("users", "commented")
    op.drop_column("users", "legacy")
"""


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


class DeployDropsTest(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo)
        os.makedirs(os.path.join(self.repo, "app/migrations"))
        os.makedirs(os.path.join(self.repo, "alembic/versions"))
        os.makedirs(os.path.join(self.repo, "db/migrate"))
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@t")
        git(self.repo, "config", "user.name", "t")
        self.write("app/migrations/0001_old.py", 'migrations.RemoveField(model_name="x", name="y")\n')
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "base")

    def write(self, path, text):
        with open(os.path.join(self.repo, path), "w", encoding="utf-8") as f:
            f.write(text)

    def commit(self, files):
        for path, text in files.items():
            self.write(path, text)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "change")

    def run_script(self):
        out = os.path.join(self.repo, "drops.md")
        deploy_drops.main([self.repo, "HEAD~1", "HEAD", "--out", out])
        if not os.path.exists(out):
            return None
        with open(out, encoding="utf-8") as f:
            return f.read()

    def test_lists_drops_in_added_migrations_only(self):
        self.commit({"app/migrations/0002_drop.py": DJANGO, "alembic/versions/a1.py": ALEMBIC,
                     "app/migrations/0001_old.py": 'migrations.RemoveField(model_name="x", name="z")\n'})
        text = self.run_script()
        self.assertIn("`app/migrations/0002_drop.py:3`", text)
        self.assertNotIn("0002_drop.py:2", text)
        self.assertIn("`alembic/versions/a1.py:3`", text)
        self.assertNotIn("a1.py:2", text)
        self.assertNotIn("0001_old", text)

    def test_writes_nothing_without_drops(self):
        self.commit({"app/migrations/0002_add.py": 'migrations.AddField(model_name="page", name="new")\n'})
        self.assertIsNone(self.run_script())

    def found(self, path, text):
        self.commit({path: text})
        return [row[2] for row in deploy_drops.drops(self.repo, "HEAD~1", "HEAD")]

    def test_lists_alembic_batch_drops(self):
        self.assertEqual(["batch_op.drop_column('legacy')"], self.found(
            "alembic/versions/a2.py",
            "def upgrade():\n    with op.batch_alter_table('users') as batch_op:\n"
            "        batch_op.drop_column('legacy')\n"))

    def test_lists_a_rename_written_over_several_lines(self):
        self.assertEqual(["new_column_name='new',"], self.found(
            "alembic/versions/a2.py",
            "def upgrade():\n    op.alter_column(\n        'users',\n        'old',\n"
            "        new_column_name='new',\n    )\n"))

    def test_skips_drops_in_downgrade_and_down(self):
        self.assertEqual(["op.drop_column('users', 'legacy')"], self.found(
            "alembic/versions/a2.py",
            "def upgrade():\n    op.add_column('users', c)\n\n\ndef downgrade():\n"
            "    op.drop_column('users', 'c')\n\n\ndef later():\n    op.drop_column('users', 'legacy')\n"))
        self.assertEqual([], self.found(
            "db/migrate/2_add.rb",
            "class AddC < ActiveRecord::Migration[7.0]\n  def up\n    add_column :users, :c, :string\n  end\n\n"
            "  def down\n    remove_column :users, :c\n  end\nend\n"))

    def test_a_bad_ref_exits_with_an_error(self):
        with self.assertRaises(SystemExit) as caught:
            deploy_drops.main([self.repo, "nope", "HEAD"])
        self.assertIn("nope", str(caught.exception.code))


if __name__ == "__main__":
    unittest.main()
