"""判定汇总是纯函数、确定性且严格按 §5.3/§6.3 口径的测试（临时目录，无网络）。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from fxlib import stats  # noqa: E402


def forecast(fid, status, subject, direction, checks, year="2024", confidence="medium",
             published=None, checked="2026-12-19T21:11:22+08:00"):
    pub = published or f"{year}-03-05T20:00:00+08:00"
    item = {
        "id": fid, "subject": subject, "direction": direction,
        "confidence": confidence, "published_at": pub,
        "status": status, "verification": None, "history": [],
    }
    if status != "pending":
        item["verification"] = {
            "checked_at": checked, "outcome": status,
            "source": "test", "actual": "test", "deviation": "test",
            "note": f"按 §5.3：检查项 {checks}；无额外说明",
        }
    return item


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        q = self.root / "data/quotes"
        q.mkdir(parents=True)
        (q / "manifest.json").write_text(json.dumps({"snapshot": "snap-test"}), encoding="utf-8")
        (q / "sh000001.json").write_text(json.dumps({
            "code": "sh000001",
            "meta": {"first_day": "2018-09-18", "last_day": "2026-12-18"},
            "rows": [],
        }), encoding="utf-8")
        self.ledger = {"forecasts": [
            forecast("F-001", "hit", "上证指数", "反弹",
                     "{'direction': '✓', 'target': '✓', 'window': '✓'}", year="2019"),
            forecast("F-002", "partial", "上证指数", "见底",
                     "{'direction': '✓', 'confirmation': '✗', 'target': 'N/A', 'window': '△'}",
                     year="2020"),
            forecast("F-003", "miss", "创业板", "震荡",
                     "{'direction': '✗', 'target': '✗', 'window': 'N/A'}", year="2025"),
            forecast("F-004", "pending", "719板块", "看多", "{}"),
        ], "changelog": []}

    def tearDown(self):
        self.tmp.cleanup()

    def test_denominator_excludes_void_and_na(self):
        s = stats.compute(self.root, self.ledger)
        self.assertEqual(s["total"], 4)
        self.assertEqual(s["scored"], 3)          # 分母只有 hit/partial/miss
        self.assertEqual(s["pending"], 1)
        self.assertEqual(s["hit_rate"], "1/3（33.33%）")
        self.assertEqual(s["lenient_rate"], "2/3（66.67%）")
        self.assertEqual(s["outcomes"], {"hit": 1, "partial": 1, "miss": 1, "void": 0})
        # 方向无 N/A，点位与时间各 1 个 N/A 不进分母
        self.assertEqual(s["dims"]["direction"]["denominator"], 3)
        self.assertEqual(s["dims"]["direction"]["ok"], 2)
        self.assertEqual(s["dims"]["target"]["denominator"], 2)
        self.assertEqual(s["dims"]["target"]["na"], 1)
        self.assertEqual(s["dims"]["window"]["denominator"], 2)
        self.assertEqual(s["dims"]["window"]["na"], 1)
        # 顺延 1 交易日与 △ 都不计入 ✓
        self.assertEqual(s["dims"]["window"]["ok"], 1)

    def test_ranges_and_groups(self):
        s = stats.compute(self.root, self.ledger)
        self.assertEqual(s["pub_range"], ["2019-03-05", "2025-03-05"])
        self.assertEqual(s["quote_range"], ["2018-09-18", "2026-12-18"])
        self.assertEqual(s["snapshots"], ["snap-test"])
        self.assertEqual(s["checked_range"], ["2026-12-19T21:11:22+08:00"] * 2)
        self.assertEqual([r["group"] for r in s["by_subject"]], ["上证指数", "创业板"])
        self.assertEqual(len(s["by_direction"]), 3)
        self.assertEqual(len(s["by_confidence"]), 1)

    def test_render_is_deterministic_and_states_rules(self):
        a = stats.render_markdown(self.root, self.ledger)
        b = stats.render_markdown(self.root, self.ledger)
        self.assertEqual(a, b)
        for phrase in ("与 N/A 不进分母", "不做跨维度加权平均",
                       "样本量", "统计区间", "严格命中率", "按维度 X/Y", "按发布年份"):
            self.assertIn(phrase, a)
        self.assertIn("1/3（33.33%）", a)
        self.assertIn("分母固定为 3 条已迁移的非 void 观点", a)
        self.assertNotIn("void（候选，不迁移）", a)
        self.assertNotIn("分母固定为 47", a)


if __name__ == "__main__":
    unittest.main()
