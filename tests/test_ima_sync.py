"""ima 专用副本生成器的纯函数测试（临时目录，不触碰正式库、不联网）。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import ima_sync  # noqa: E402


class LinkTests(unittest.TestCase):
    def test_same_dir_chinese_encoded(self):
        u = ima_sync.absolute_link("analysis/teachings/README.md", "./01-周期与节点.md")
        self.assertTrue(u.startswith(ima_sync.BLOB_BASE + "analysis/teachings/"))
        self.assertIn("%E5%91%A8%E6%9C%9F", u)
        self.assertNotIn("周期", u)

    def test_parent_dir_normalized(self):
        u = ima_sync.absolute_link("analysis/README.md", "../accounts/bandzhimen/articles/2018-12/x.md")
        self.assertEqual(u, ima_sync.BLOB_BASE + "accounts/bandzhimen/articles/2018-12/x.md")

    def test_same_dir_and_fragment(self):
        u = ima_sync.absolute_link("analysis/README.md", "VERIFICATION.md#2-命中率")
        self.assertTrue(u.startswith(ima_sync.BLOB_BASE + "analysis/VERIFICATION.md#"))
        self.assertIn("%E5%91%BD%E4%B8%AD", u)

    def test_absolute_untouched(self):
        for u in ("https://example.com/a", "#local", "mailto:a@b.com"):
            self.assertEqual(ima_sync.absolute_link("analysis/README.md", u), u)


class CopyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "copies"

    def tearDown(self):
        self.tmp.cleanup()

    def test_manifest_and_determinism(self):
        m = ima_sync.build(REPO, self.out, "2026-12-19")
        self.assertEqual(len(m["items"]), 11)
        names = [i["file_name"] for i in m["items"]]
        self.assertEqual(len(set(names)), 11)
        self.assertEqual(m["knowledge_base_id"], "ima_kb_XvAItMtG")
        for i in m["items"]:
            p = self.out / i["file_name"]
            self.assertTrue(p.exists())
            self.assertEqual(i["file_size"], len(p.read_bytes()))
            self.assertEqual(i["content_type"], "text/markdown")
            self.assertEqual(i["on_duplicate"], "REPLACE")
            self.assertNotIn("viewpoints/", i["source"])
        m2 = ima_sync.build(REPO, self.out, "2026-12-19")
        self.assertEqual([i["sha256"] for i in m["items"]], [i["sha256"] for i in m2["items"]])
        self.assertEqual(json.loads((self.out / "manifest.json").read_text(encoding="utf-8")), m2)

    def test_header_and_no_relative_links_left(self):
        ima_sync.build(REPO, self.out, "2026-12-19")
        overview = (self.out / "00-波段之门观点总览.md").read_text(encoding="utf-8")
        self.assertIn("ima 同步副本｜源文件：`analysis/README.md`", overview)
        self.assertIn("同步日期：2026-12-19", overview)
        self.assertIn(ima_sync.BLOB_BASE + "analysis/VERIFICATION.md", overview)
        self.assertIn(ima_sync.BLOB_BASE + "accounts/bandzhimen/articles/", overview)
        teaching_index = (self.out / "18-教学-总览.md").read_text(encoding="utf-8")
        self.assertIn(ima_sync.BLOB_BASE + "analysis/teachings/", teaching_index)
        # 不应残留形如 ](./ 或 ](../ 的相对链接
        for p in self.out.glob("*.md"):
            t = p.read_text(encoding="utf-8")
            self.assertNotIn("](./", t)
            self.assertNotIn("](../", t)

    def test_credential_marker_rejected(self):
        bad = REPO / "analysis" / "README.md"
        original = bad.read_text(encoding="utf-8")
        # 不污染正式库：直接测 render_copy 的守门逻辑用临时源文件
        tmp_src = Path(self.tmp.name) / "fake.md"
        tmp_src.write_text(original + "\nGITHUB_TOKEN=abc\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            ima_sync.render_copy(Path(self.tmp.name), "fake.md", "x.md", "2026-12-19")


if __name__ == "__main__":
    unittest.main()
