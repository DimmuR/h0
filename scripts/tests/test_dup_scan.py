import os
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import dup_scan

MODAL = """<template>
  <Modal>
    <h2 class="box__title">{{ $t('deleteModal.title') }}</h2>
    <p class="modal__text">{{ $t('deleteModal.description', { name: note.name }) }}</p>
    <Error :error="error"></Error>
    <div class="actions actions--right">
      <Button type="danger" :loading="loading" @click="confirm">{{ $t('action.confirm') }}</Button>
    </div>
  </Modal>
</template>
<script>
export default {
  name: 'DeleteModal',
  props: { note: { type: Object, required: true } },
  data() { return { loading: false } },
  methods: {
    async confirm() {
      this.loading = true
      try { await this.$client.delete(this.note.id) } catch (error) { this.handleError(error) }
      this.loading = false
      this.hide()
    },
  },
}
</script>
"""


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout.strip()


class DupScan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.repo = self.tmp.name
        git(r, "init", "-q")
        git(r, "config", "user.email", "t@t")
        git(r, "config", "user.name", "t")
        self.write("app/components/DeleteModal.vue", MODAL)
        self.write("app/handler.py", "def create(title):\n    return title\n")
        git(r, "add", "-A")
        git(r, "commit", "-qm", "base")
        self.base = git(r, "rev-parse", "HEAD")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, text):
        p = os.path.join(self.repo, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def commit(self):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "change")
        return git(self.repo, "rev-parse", "HEAD")

    def test_a_copied_component_and_a_repeated_cleanup_are_found(self):
        self.write("app/components/PublishModal.vue", MODAL.replace("delete", "publish").replace("Delete", "Publish"))
        clean = ("    title = title.strip()\n    title = ' '.join(title.split())\n    if len(title) > 255:\n"
                 "        title = title[:252] + '...'\n    title = title.replace('\\n', ' ')\n"
                 "    record(title, 'cleaned')\n")
        self.write("app/handler.py", "def create(title):\n" + clean + "    return title\n\n\n"
                   "def rename(item, title):\n" + clean + "    item.title = title\n")
        self.write("app/tests/test_handler.py", clean * 2)
        res = dup_scan.scan(self.repo, self.base, self.commit())
        pairs = {(b["a"], b["b"]) for b in res["blocks"]}
        self.assertIn(("app/components/PublishModal.vue", "app/components/DeleteModal.vue"), pairs)
        self.assertTrue(any(b["a"] == b["b"] == "app/handler.py" and b["b_added"] for b in res["blocks"]))
        self.assertFalse(any("tests/" in b["a"] for b in res["blocks"]))
        self.assertEqual("app/components/DeleteModal.vue", res["similar"][0]["existing"])
        self.assertIn("| app/components/PublishModal.vue | app/components/DeleteModal.vue |", dup_scan.text(res))

    def test_a_copy_in_a_file_with_an_accent_in_the_name_is_found(self):
        self.write("app/components/Données Modal.vue", MODAL.replace("delete", "publish"))
        res = dup_scan.scan(self.repo, self.base, self.commit())
        self.assertIn(("app/components/Données Modal.vue", "app/components/DeleteModal.vue"),
                      {(b["a"], b["b"]) for b in res["blocks"]})

    def test_a_copy_added_to_a_file_that_was_moved_is_found(self):
        block = "".join(f"    total_value_{i} = compute_something(alpha_{i}, beta_{i})\n" for i in range(8))
        helpers = "".join(f"def helper_{i}(x):\n    return x + {i} * scale_factor_value\n\n\n" for i in range(20))
        self.write("app/orig.py", "def original():\n" + block + "    return 1\n")
        self.write("app/old_name.py", helpers)
        base = self.commit()
        os.remove(os.path.join(self.repo, "app/old_name.py"))
        self.write("app/new_name.py", helpers + "def copy():\n" + block)
        res = dup_scan.scan(self.repo, base, self.commit())
        self.assertEqual(1, res["files"])
        self.assertEqual([("app/new_name.py", "app/orig.py")], [(b["a"], b["b"]) for b in res["blocks"]])

    def test_new_code_unlike_anything_gives_nothing(self):
        self.write("app/other.py", "def total(rows):\n    return sum(r.amount for r in rows if r.kind == 'buy')\n")
        res = dup_scan.scan(self.repo, self.base, self.commit())
        self.assertEqual(([], []), (res["blocks"], res["similar"]))


if __name__ == "__main__":
    unittest.main()
