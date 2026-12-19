"""观点归档库的纯函数与端到端测试（临时目录，不触碰正式库）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CLI = REPO / "scripts" / "forecast.py"
sys.path.insert(0, str(REPO / "scripts"))

from fxlib.utils import (  # noqa: E402
    ForecastError, normalize_url, normalize_timestamp, slugify_title,
    short_hash, article_rel_path, viewpoint_rel_path, article_uid,
)
from fxlib.ledger import (  # noqa: E402
    empty_ledger, apply_viewpoints, validate_viewpoint_payload,
)
import yaml  # noqa: E402
from fxlib.validate import validate_repo  # noqa: E402

RAW = """---
schema_version: 1
account: bandzhimen
title: 测试用原文 节奏太重要了
source_url: "https://mp.weixin.qq.com/s/TESTONLY0001?utm_source=test&from=timeline"
published_at: "2026-12-19T08:00:00+08:00"
---

## 正文

测试夹具正文：仅供单元验证，不是公众号真实原文。
"""

VIEW = """---
schema_version: 1
summary: 测试夹具用的核心判断，用于验证账本写入与汇总生成是否正常
key_points:
- 要点一
- 要点二
viewpoints:
- subject: 上证指数
  direction: 调整
  statement: 本次调整将在周五前后结束并出现反弹
  evidence: 测试夹具依据：原文「根据我们的周期，是周五」
  target: null
  window: {from: '2026-12-18', to: '2026-12-21'}
  hedge: 考虑到一天的误差
  confidence: medium
  note: 周五为主判，误差一天扩展到下周一
- subject: 国证2000
  direction: 看多
  statement: 小票风格将在下周延续并继续跑赢权重
  evidence: 测试夹具依据：原文「资金将会涌向小票们」
  target: 13000
  window: null
  hedge: 大概率
  confidence: low
  note: 原文未给明确时间窗，留 null
open_questions:
- 待验证问题
---

## 文章速览

测试夹具。

## 核心判断与依据

测试夹具。

## 局限与待验证

原文未给出无 AI 对照组口径。
"""


class UtilsTests(unittest.TestCase):
    def test_normalize_url_strips_tracking_and_sorts_params(self):
        url = "https://mp.weixin.qq.com/s/Ab_Cd?utm_source=x&from=y&chksm=b&chksm=a&scene=1#frag"
        self.assertEqual(normalize_url(url), "https://mp.weixin.qq.com/s/Ab_Cd?chksm=a&chksm=b")

    def test_normalize_url_rejects_non_wechat(self):
        with self.assertRaises(ForecastError):
            normalize_url("https://example.com/article")

    def test_normalize_timestamp_requires_timezone(self):
        with self.assertRaises(ForecastError):
            normalize_timestamp("2026-12-19T08:00:00", "published_at")
        self.assertEqual(
            normalize_timestamp("2026-12-19", "published_at"), "2026-12-19T00:00:00+08:00"
        )
        self.assertEqual(
            normalize_timestamp("2026-12-19T00:30:00Z", "published_at"),
            "2026-12-19T08:30:00+08:00",
        )

    def test_paths_are_deterministic(self):
        url = normalize_url("https://mp.weixin.qq.com/s/TESTONLY0001")
        ts = "2026-12-19T08:00:00+08:00"
        title = "测试用原文 节奏太重要了"
        self.assertEqual(short_hash(url), "81bc270d")
        self.assertEqual(article_uid("bandzhimen", ts, url), f"bandzhimen:2026-12-19:{short_hash(url)}")
        self.assertTrue(article_rel_path("bandzhimen", ts, title, url).endswith(f"-{short_hash(url)}.md"))
        self.assertTrue(viewpoint_rel_path(ts, title, url).startswith("analysis/viewpoints/2026-12/"))

    def test_slugify_keeps_chinese(self):
        self.assertEqual(slugify_title("节奏 太重要了!"), "节奏-太重要了")


class PayloadTests(unittest.TestCase):
    def _view(self, **over):
        base = {
            "subject": "上证指数", "direction": "调整",
            "statement": "本次调整将在周五前后结束并出现反弹",
            "evidence": "原文依据", "target": None, "window": None,
            "hedge": None, "confidence": "medium", "note": "",
        }
        base.update(over)
        return base

    def test_valid_payload(self):
        out = validate_viewpoint_payload([self._view()])
        self.assertEqual(out[0]["confidence"], "medium")
        self.assertIsNone(out[0]["window"])

    def test_rejects_bad_direction_and_missing_evidence(self):
        with self.assertRaises(ForecastError):
            validate_viewpoint_payload([self._view(direction="暴涨")])
        with self.assertRaises(ForecastError):
            validate_viewpoint_payload([self._view(evidence="")])

    def test_rejects_derived_target_and_bad_window(self):
        with self.assertRaises(ForecastError):
            validate_viewpoint_payload([self._view(target=[4000, 4100])])
        with self.assertRaises(ForecastError):
            validate_viewpoint_payload([self._view(window={"from": "2026-12-22", "to": "2026-12-20"})])

    def test_empty_payload_rejected(self):
        with self.assertRaises(ForecastError):
            validate_viewpoint_payload([])


class LedgerTests(unittest.TestCase):
    def test_apply_assigns_ids_and_keeps_pending(self):
        views = validate_viewpoint_payload([{
            "subject": "上证指数", "direction": "调整",
            "statement": "本次调整将在周五前后结束并出现反弹",
            "evidence": "原文依据", "target": None,
            "window": {"from": "2026-12-18", "to": "2026-12-21"},
            "hedge": None, "confidence": "medium", "note": "",
        }])
        ledger, effects = apply_viewpoints(
            empty_ledger(), views,
            article_uid="bandzhimen:2026-12-19:abcdef12",
            article_rel="accounts/bandzhimen/articles/2026-12/x.md",
            viewpoint_rel="analysis/viewpoints/2026-12/y.md",
            published_at="2026-12-19T08:00:00+08:00",
            at="2026-12-19T18:00:00+08:00",
        )
        self.assertEqual([e["forecast_id"] for e in effects], ["F-001"])
        self.assertEqual(ledger["next_forecast_number"], 2)
        f = ledger["forecasts"][0]
        self.assertEqual(f["status"], "pending")
        self.assertIsNone(f["verification"])
        self.assertEqual(f["history"][0]["event"], "created")
        self.assertEqual(len(ledger["changelog"]), 1)


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="forecast-test-"))
        (self.tmp / "accounts" / "bandzhimen" / "articles").mkdir(parents=True)
        (self.tmp / "analysis" / "viewpoints").mkdir(parents=True)
        (self.tmp / "inbox" / "bandzhimen").mkdir(parents=True)
        shutil.copy(REPO / "accounts.md", self.tmp / "accounts.md")
        # 端到端夹具必须从空账本起：不能复制正式库账本，否则编号与状态依赖真实数据。
        (self.tmp / "analysis" / "forecasts.yaml").write_text(
            yaml.safe_dump(empty_ledger("bandzhimen"), allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        (self.tmp / "inbox" / "bandzhimen" / "x.md").write_text(RAW, encoding="utf-8")
        (self.tmp / "inbox" / "bandzhimen" / "x.viewpoint.md").write_text(VIEW, encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        env = dict(os.environ, FORECAST_ROOT=str(self.tmp))
        return subprocess.run(
            [sys.executable, str(CLI), *args], capture_output=True, text=True, env=env
        )

    def test_ingest_validate_and_rebuild(self):
        r = self.run_cli("ingest", "inbox/bandzhimen/x.md", "--viewpoint", "inbox/bandzhimen/x.viewpoint.md")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("F-001", r.stdout)
        self.assertIn("F-002", r.stdout)

        r = self.run_cli("validate")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("2 条观点", r.stdout)

        import yaml
        ledger = yaml.safe_load((self.tmp / "analysis" / "forecasts.yaml").read_text(encoding="utf-8"))
        self.assertEqual(ledger["next_forecast_number"], 3)
        self.assertEqual([f["id"] for f in ledger["forecasts"]], ["F-001", "F-002"])
        self.assertTrue(all(f["status"] == "pending" for f in ledger["forecasts"]))
        self.assertTrue(all(f["verification"] is None for f in ledger["forecasts"]))
        self.assertEqual(ledger["forecasts"][1]["target"], 13000)
        self.assertIsNone(ledger["forecasts"][1]["window"])

        # 拒绝重复分析
        archived = sorted((self.tmp / "accounts" / "bandzhimen" / "articles").glob("*/*.md"))
        self.assertEqual(len(archived), 1)
        r2 = self.run_cli(
            "ingest", archived[0].relative_to(self.tmp).as_posix(),
            "--viewpoint", "inbox/bandzhimen/x.viewpoint.md",
        )
        self.assertEqual(r2.returncode, 1)
        self.assertIn("已有观点分析", r2.stdout + r2.stderr)

        # 生成文件新鲜度
        readme = self.tmp / "analysis" / "README.md"
        readme.write_text(readme.read_text(encoding="utf-8") + "\n手工污染\n", encoding="utf-8")
        self.assertIn("不一致", self.run_cli("validate").stdout)
        self.assertEqual(self.run_cli("rebuild").returncode, 0)
        self.assertEqual(self.run_cli("validate").returncode, 0)
        self.assertEqual(validate_repo(self.tmp), [])


if __name__ == "__main__":
    unittest.main()
