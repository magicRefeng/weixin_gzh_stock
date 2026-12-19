"""void 候选人工确认显式迁移通道的测试（临时目录，不触碰正式库）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
CLI = REPO / "scripts" / "forecast.py"
sys.path.insert(0, str(REPO / "scripts"))

from fxlib.utils import ForecastError  # noqa: E402
from fxlib import verify as verify_lib  # noqa: E402


def _forecast(fid: str = "F-001", status: str = "pending", subject: str = "国证2000") -> dict:
    return {
        "id": fid,
        "article_uid": "bandzhimen:2026-12-19:abcdef12",
        "article": "accounts/bandzhimen/articles/2026-12/x.md",
        "viewpoint": "analysis/viewpoints/2026-12/x.md",
        "published_at": "2026-12-19T08:00:00+08:00",
        "subject": subject,
        "direction": "看多",
        "statement": "测试夹具：小票风格将延续并跑赢权重",
        "evidence": "测试夹具依据：原文「资金将会涌向小票们」",
        "target": None,
        "window": None,
        "hedge": None,
        "confidence": "medium",
        "note": "测试夹具，原文未给时间窗",
        "status": status,
        "verification": None,
        "history": [{
            "at": "2026-12-19T18:00:00+08:00",
            "event": "created",
            "analysis": "analysis/viewpoints/2026-12/x.md",
        }],
    }


def _ledger(*items: dict) -> dict:
    return {
        "schema_version": 1,
        "account": "bandzhimen",
        "next_forecast_number": len(items) + 1,
        "forecasts": list(items),
        "changelog": [],
    }


class ConfirmedVoidTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="verify-test-"))
        self.ledger = _ledger(_forecast())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_candidate_is_void_and_migration(self):
        c = verify_lib.build_candidates(self.tmp, self.ledger, only_id="F-001")[0]
        self.assertEqual(c["outcome"], "void")
        self.assertIsNone(c["verification"])
        self.assertTrue(any("白名单" in r for r in c["reasons"]))

        new = verify_lib.apply_confirmed_void(self.tmp, self.ledger, c)
        f = new["forecasts"][0]
        self.assertEqual(f["status"], "void")
        self.assertIsNone(f["verification"])
        self.assertEqual(f["history"][-1]["event"], "void")
        self.assertIn("人工逐条确认", f["history"][-1]["note"])
        self.assertIn("白名单", f["history"][-1]["note"])
        # 不就地修改原账本；不推算/不改判定字段
        self.assertEqual(self.ledger["forecasts"][0]["status"], "pending")
        for k in ("statement", "target", "window", "hedge", "confidence"):
            self.assertEqual(f[k], self.ledger["forecasts"][0][k])

    def test_apply_one_still_rejects_void(self):
        c = verify_lib.build_candidates(self.tmp, self.ledger, only_id="F-001")[0]
        with self.assertRaises(ForecastError) as ctx:
            verify_lib.apply_one(self.tmp, self.ledger, c)
        self.assertIn("须人工确认", str(ctx.exception))

    def test_rejects_non_void_candidate(self):
        c = verify_lib.build_candidates(self.tmp, self.ledger, only_id="F-001")[0]
        c["outcome"] = "hit"
        with self.assertRaises(ForecastError):
            verify_lib.apply_confirmed_void(self.tmp, self.ledger, c)

    def test_rejects_non_pending(self):
        ledger = _ledger(_forecast(status="hit"))
        c = verify_lib.build_candidates(self.tmp, ledger, only_id="F-001")[0]
        with self.assertRaises(ForecastError):
            verify_lib.apply_confirmed_void(self.tmp, ledger, c)

    def test_other_items_untouched(self):
        ledger = _ledger(_forecast("F-001"), _forecast("F-002", subject="上证指数"))
        c = verify_lib.build_candidates(self.tmp, ledger, only_id="F-001")[0]
        new = verify_lib.apply_confirmed_void(self.tmp, ledger, c)
        self.assertEqual(new["forecasts"][1]["status"], "pending")

    def test_cli_confirm_void_end_to_end(self):
        (self.tmp / "accounts" / "bandzhimen").mkdir(parents=True)
        shutil.copy(REPO / "accounts.md", self.tmp / "accounts.md")
        (self.tmp / "analysis").mkdir(exist_ok=True)
        (self.tmp / "analysis" / "forecasts.yaml").write_text(
            yaml.safe_dump(self.ledger, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
        env = dict(os.environ, FORECAST_ROOT=str(self.tmp))

        def run():
            return subprocess.run(
                [sys.executable, str(CLI), "confirm-void", "--id", "F-001"],
                capture_output=True, text=True, env=env,
            )

        r = run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("→ void", r.stdout)
        data = yaml.safe_load((self.tmp / "analysis" / "forecasts.yaml").read_text(encoding="utf-8"))
        self.assertEqual(data["forecasts"][0]["status"], "void")
        self.assertIsNone(data["forecasts"][0]["verification"])
        self.assertTrue((self.tmp / "analysis" / "VERIFICATION.md").is_file())
        self.assertIn("confirm-void", (self.tmp / "analysis" / "VERIFICATION.md").read_text(encoding="utf-8"))

        r2 = run()
        self.assertEqual(r2.returncode, 1)
        self.assertIn("拒绝重复迁移", r2.stdout + r2.stderr)


if __name__ == "__main__":
    unittest.main()
