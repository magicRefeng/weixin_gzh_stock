"""双源取数层与判定候选的纯函数测试（无网络、不触碰正式库）。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from fxlib import market, verify  # noqa: E402
from fxlib.ledger import empty_ledger  # noqa: E402
from fxlib.utils import ForecastError  # noqa: E402


def series(day_closes, code="sh000001", mismatches=None):
    rows = [
        {"day": d, "open": c, "high": c, "low": c, "close": c, "volume": 1, "src": "sina"}
        for d, c in day_closes
    ]
    return {
        "code": code, "subject": "上证指数",
        "meta": {"secid": "1.000001", "snapshot": "test", "last_day": day_closes[-1][0]},
        "segments": [],
        "cross_check": {
            "overlap_days": 0, "mismatches": mismatches or [], "mismatch_count": len(mismatches or []),
            "tolerance": 0.01, "normalization": "round(x, 2)",
        },
        "rows": rows,
    }


def forecast(**over):
    f = {
        "id": "F-001", "subject": "上证指数", "direction": "看多",
        "statement": "测试用的完整预测语句", "evidence": "测试依据",
        "target": None, "window": {"from": "2026-01-05", "to": "2026-01-07"},
        "hedge": None, "confidence": "medium", "note": "",
        "status": "pending", "verification": None,
        "history": [{"at": "2026-01-01T00:00:00+08:00", "event": "created", "analysis": "x.md"}],
    }
    f.update(over)
    return f


class PriceTests(unittest.TestCase):
    def test_normalize_and_agree(self):
        self.assertEqual(market.normalize_price("3045.067"), 3045.07)
        self.assertTrue(market.prices_agree(3045.067, 3045.07))
        self.assertTrue(market.prices_agree(3045.067, 3045.08))  # 容差 0.01
        self.assertFalse(market.prices_agree(3045.067, 3045.09))

    def test_cross_check_counts_mismatches(self):
        sina = [{"day": "2026-01-05", "close": 3000.0}, {"day": "2026-01-06", "close": 3010.0}]
        em = [{"day": "2026-01-05", "close": 3000.004}, {"day": "2026-01-06", "close": 3010.5}]
        r = market.cross_check(sina, em)
        self.assertEqual(r["overlap_days"], 2)
        self.assertEqual(r["mismatches"], ["2026-01-06"])
        self.assertEqual(r["mismatch_count"], 1)

    def test_build_series_uses_sina_on_overlap(self):
        sina = [{"day": "2026-01-05", "close": 3000.0}, {"day": "2026-01-06", "close": 3010.0}]
        em = [{"day": "2025-01-02", "close": 2900.0}, {"day": "2026-01-05", "close": 3999.0}]
        built = market.build_series(sina, em)
        self.assertEqual([r["day"] for r in built["rows"]], ["2025-01-02", "2026-01-05", "2026-01-06"])
        self.assertEqual(built["rows"][1]["close"], 3000.0)
        self.assertEqual(built["rows"][0]["src"], "eastmoney")
        self.assertEqual(len(built["segments"]), 2)


class TencentFallbackTests(unittest.TestCase):
    def test_tencent_rows_parse_and_volume_conversion(self):
        payload = {"code": 0, "data": {"sh000001": {"day": [
            ["2026-12-18", "3625.950", "3619.740", "3641.240", "3603.730", "423009350.000"],
            ["2026-12-17", "3616.040", "3616.040", "3620.000", "3610.000", "100.000"],
        ]}}}
        rows = market._tencent_rows(payload, "sh000001")
        self.assertEqual([r["day"] for r in rows], ["2026-12-17", "2026-12-18"])
        self.assertEqual(rows[-1]["close"], 3619.74)
        self.assertEqual(rows[-1]["high"], 3641.24)
        self.assertEqual(rows[-1]["volume"], 42300935000)

    def test_tencent_empty_payload_rejected(self):
        with self.assertRaises(ForecastError):
            market._tencent_rows({"code": 0, "data": {}}, "sh000001")

    def test_cross_check_tencent_precision(self):
        sina = [{"day": "2026-12-18", "close": 3625.946}]
        tx = [{"day": "2026-12-18", "close": 3625.950}]
        self.assertEqual(market.cross_check(sina, tx)["mismatch_count"], 0)

    def test_build_series_keeps_secondary_name(self):
        built = market.build_series(
            [{"day": "2026-01-05", "close": 3000.0}],
            [{"day": "2025-01-02", "close": 2900.0}], "tencent",
        )
        self.assertEqual(built["rows"][0]["src"], "tencent")
        self.assertEqual(built["segments"][0]["source"], "tencent")

    def test_source_label_reflects_active_secondary(self):
        s = series([("2026-01-02", 3000.0), ("2026-01-05", 3010.0)])
        s["meta"]["secondary_source"] = "tencent"
        s["meta"]["secondary_status"] = "fallback: tencent"
        self.assertIn("腾讯", market.source_label(s))
        self.assertIn("web.ifzq.gtimg.cn", market.source_label(s))
        s["meta"]["secondary_source"] = "eastmoney"
        self.assertIn("东财", market.source_label(s))


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.s = series([
            ("2026-01-02", 3000.0), ("2026-01-05", 3010.0), ("2026-01-06", 3020.0),
            ("2026-01-07", 3030.0), ("2026-01-08", 3040.0), ("2026-01-09", 3050.0),
        ])

    def test_window_rows_base_and_after(self):
        w = market.window_rows(self.s, "2026-01-05", "2026-01-07")
        self.assertEqual(w["base_day"], "2026-01-02")
        self.assertEqual(w["end_day"], "2026-01-07")
        self.assertEqual(w["after_day"], "2026-01-08")
        self.assertEqual([r["day"] for r in w["window_rows"]], ["2026-01-05", "2026-01-06", "2026-01-07"])

    def test_non_trading_to_postpones_one_day(self):
        w = market.window_rows(self.s, "2026-01-03", "2026-01-04")  # 周末，1/5 为下一交易日
        self.assertEqual(w["end_day"], "2026-01-05")
        self.assertEqual(w["postponed"], "2026-01-05")

    def test_missing_data_raises(self):
        with self.assertRaises(ForecastError):
            market.window_rows(self.s, "2025-12-01", "2025-12-05")


class ClassifyTests(unittest.TestCase):
    def setUp(self):
        self.s = series([
            ("2026-01-02", 3000.0), ("2026-01-05", 3010.0), ("2026-01-06", 3020.0),
            ("2026-01-07", 3030.0), ("2026-01-08", 3040.0), ("2026-01-09", 3050.0),
        ])

    def test_void_branches(self):
        cases = [
            (forecast(subject="国证2000"), "白名单"),
            (forecast(direction="风格切换"), "风格"),
            (forecast(window=None), "window=null"),
        ]
        for f, label in cases:
            with self.subTest(label):
                self.assertEqual(verify.classify(f, self.s)["outcome"], "void")

    def test_void_on_missing_series_and_mismatch(self):
        old = forecast(window={"from": "2018-01-02", "to": "2018-01-05"})
        self.assertIn("数据缺失", " ".join(verify.classify(old, self.s)["reasons"]))
        bad = series([
            ("2026-01-02", 3000.0), ("2026-01-05", 3010.0), ("2026-01-06", 3020.0),
            ("2026-01-07", 3030.0), ("2026-01-08", 3040.0), ("2026-01-09", 3050.0),
        ], mismatches=["2026-01-06"])
        self.assertIn("不一致", " ".join(verify.classify(forecast(), bad)["reasons"]))

    def test_direction_hit_and_miss(self):
        c = verify.classify(forecast(direction="看多"), self.s)
        self.assertEqual(c["outcome"], "hit")
        self.assertEqual(c["checks"]["direction"], "✓")
        self.assertEqual(c["verification"]["outcome"], "hit")
        c2 = verify.classify(forecast(direction="看空"), self.s)
        self.assertEqual(c2["outcome"], "miss")

    def test_oscillation_dead_zone(self):
        flat = series([
            ("2026-01-02", 3000.0), ("2026-01-05", 3001.0), ("2026-01-06", 3002.0),
            ("2026-01-07", 3003.0), ("2026-01-08", 3004.0), ("2026-01-09", 3005.0),
        ])
        self.assertEqual(verify.classify(forecast(direction="震荡"), flat)["outcome"], "hit")
        self.assertEqual(verify.classify(forecast(direction="看多"), flat)["outcome"], "miss")

    def test_point_tolerance_boundaries(self):
        # 窗口内 high/low 恒等于收盘；target 3010（第 1 日恰好触及）
        for target, expected in ((3010, "hit"), (3070, "partial"), (3200, "miss")):
            with self.subTest(target):
                c = verify.classify(forecast(target=target), self.s)
                self.assertEqual(c["outcome"], expected)

    def test_original_error_declaration_takes_priority(self):
        c = verify.classify(forecast(target=3010, hedge="误差一般不会超过 5 个点"), self.s)
        self.assertIn("照录优先", c["verification"]["deviation"])


class ApplyTests(unittest.TestCase):
    def test_apply_one_writes_status_and_history(self):
        ledger = empty_ledger("bandzhimen")
        ledger["forecasts"] = [forecast()]
        s = series([
            ("2026-01-02", 3000.0), ("2026-01-05", 3010.0), ("2026-01-06", 3020.0),
            ("2026-01-07", 3030.0), ("2026-01-08", 3040.0), ("2026-01-09", 3050.0),
        ])
        c = verify.classify(forecast(), s)
        new = verify.apply_one(REPO, ledger, c)
        self.assertEqual(new["forecasts"][0]["status"], "hit")
        self.assertEqual(new["forecasts"][0]["verification"]["outcome"], "hit")
        self.assertEqual(new["forecasts"][0]["history"][-1]["event"], "hit")
        self.assertEqual(ledger["forecasts"][0]["status"], "pending")  # 不污染源账本

    def test_void_candidate_cannot_be_applied(self):
        ledger = empty_ledger("bandzhimen")
        ledger["forecasts"] = [forecast()]
        c = verify.classify(forecast(window=None), None)
        with self.assertRaises(ForecastError):
            verify.apply_one(REPO, ledger, c)


if __name__ == "__main__":
    unittest.main()
