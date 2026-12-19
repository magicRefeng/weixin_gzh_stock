"""按 ledger-spec.md §5 生成判定候选（默认不落账本）。

判定只使用 market.py 落地的双源缓存与账本既有字段：不推算 statement/target/window，
不引入相近指数，不对风格类方向或白名单外 subject 硬判。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import market
from .utils import ForecastError

STYLE_DIRECTIONS = {"风格切换", "轮动", "高切低"}
# §5.2 点位项排除清单：指标值 / 幅度型 target，不套用 ±1% 点位容忍
NON_POINT_TARGETS = {"F-083", "F-095", "F-102"}
EXPECTED_SIGN = {
    "看多": 1, "反弹": 1, "见底": 1,
    "看空": -1, "调整": -1, "见顶": -1,
    "震荡": 0,
}
DEAD_ZONE = 0.005      # ±0.5% 震荡死区
REVERSAL = 0.005       # 见顶/见底反向 ≥0.5%
OSCILLATION_AMP = 0.01  # 震荡要求收盘最大振幅 ≤1%


def _point_tolerance(f: dict, target: float) -> tuple[str, float, float]:
    """返回 (口径说明, 容忍相对值, 2×容忍相对值)。原文自带误差照录优先。"""
    text = f"{f.get('hedge') or ''} {f.get('note') or ''}"
    m = re.search(r"误差一般不会超过\s*(\d+(?:\.\d+)?)\s*个点", text)
    if m and target:
        points = float(m.group(1))
        return (f"原文自带误差 {points:g} 点（照录优先）", points / target, 2 * points / target)
    return ("点位 ±1%（照录误差声明缺失）", 0.01, 0.02)


def _close_sequence(rows: list[dict]) -> str:
    return " ".join(f"{r['day']}={r['close']:.2f}" for r in rows)


def classify(f: dict, series: dict | None) -> dict:
    """返回单条观点的候选判定；verification 仅在 hit/partial/miss 时生成。"""
    fid = f["id"]
    out: dict[str, Any] = {
        "id": fid, "subject": f["subject"], "direction": f["direction"],
        "outcome": "void", "checks": {}, "reasons": [], "verification": None,
    }
    reasons = out["reasons"]

    def void(why: str) -> dict:
        out["outcome"] = "void"
        reasons.append(why)
        return out

    if f["subject"] not in market.SUBJECT_CODES:
        return void("subject 不在可判定白名单，无可复现对应指数源")
    if f["direction"] in STYLE_DIRECTIONS:
        return void("风格/轮动类 direction 无可复现相对强弱指数源")
    if f.get("status") != "pending":
        return void(f"状态已为 {f['status']}，不重复判定")

    window = f.get("window")
    if not window:
        return void("window=null，不做时间判定；按 §5.1 第 4 项迁移为 void（unverifiable_no_window）")
    if series is None:
        return void("行情缓存缺失，数据缺失 → void")
    code, secid = market.SUBJECT_CODES[f["subject"]]
    if series.get("code") != code:
        return void(f"缓存代码 {series.get('code')} 与白名单 {code} 不一致")

    try:
        win = market.window_rows(series, window["from"], window["to"])
    except ForecastError as exc:
        return void(str(exc))

    check = series.get("cross_check", {})
    bad_days = set(check.get("mismatches", []))
    hit_bad = [r["day"] for r in win["rows"] if r["day"] in bad_days]
    if hit_bad:
        return void(f"取数窗口内两源收盘价不一致（{', '.join(hit_bad)}），按 §5.1 第 4 项 void")

    closes = [r["close"] for r in win["rows"]]
    c_base, c_end = closes[0], closes[len(win["window_rows"])]
    r = (c_end - c_base) / c_base if c_base else 0.0
    actual_sign = 1 if r >= DEAD_ZONE else (-1 if r <= -DEAD_ZONE else 0)
    expected = EXPECTED_SIGN[f["direction"]]

    # 震荡额外要求窗口内收盘最大振幅 ≤1%
    inner = [x["close"] for x in win["window_rows"]] or [c_end]
    amp = (max(inner) - min(inner)) / min(inner) if min(inner) else 0.0
    oscillation_ok = amp <= OSCILLATION_AMP
    direction_ok = (expected == actual_sign) and (f["direction"] != "震荡" or oscillation_ok)
    out["checks"]["direction"] = "✓" if direction_ok else "✗"

    # 方向达成日：窗口内首次达到预期符号（震荡取窗口末日）
    achieved_day = None
    if actual_sign == expected and expected != 0:
        for row in win["window_rows"]:
            rr = (row["close"] - c_base) / c_base if c_base else 0.0
            if expected * rr >= DEAD_ZONE:
                achieved_day = row["day"]
                break
    elif expected == 0 and oscillation_ok:
        achieved_day = win["end_day"]

    # 见顶/见底：极值后反向 ≥0.5% 且连续 2 个交易日收盘确认
    confirmation = None
    if f["direction"] in ("见顶", "见底") and direction_ok:
        sign = -1 if f["direction"] == "见顶" else 1
        extreme_idx = max(range(len(closes)), key=lambda i: closes[i]) if sign == -1 \
            else min(range(len(closes)), key=lambda i: closes[i])
        extreme = closes[extreme_idx]
        ok = extreme_idx + 2 < len(closes)
        if ok:
            for k in (1, 2):
                move = (closes[extreme_idx + k] - extreme) / extreme
                if sign * move < REVERSAL:
                    ok = False
                    break
        confirmation = ok
        out["checks"]["confirmation"] = "✓" if ok else "✗"
        if not ok:
            reasons.append("见顶/见底未满足极值后反向 ≥0.5% 且连续 2 日收盘确认，按 §5.2 降为 partial")

    # 点位项
    target = f.get("target")
    point_info = None
    if isinstance(target, (int, float)) and fid not in NON_POINT_TARGETS:
        tol_desc, tol, tol2 = _point_tolerance(f, float(target))
        candidates = [
            (row["day"], min(abs(row["high"] - target), abs(row["low"] - target)) / target)
            for row in win["window_rows"]
        ]
        best_day, best_dev = min(candidates, key=lambda x: x[1]) if candidates else (None, None)
        if best_dev is None:
            out["checks"]["target"] = "N/A"
        else:
            out["checks"]["target"] = "✓" if best_dev <= tol else ("△" if best_dev <= tol2 else "✗")
            point_info = {"day": best_day, "dev": best_dev, "tol": tol, "tol2": tol2, "desc": tol_desc}
            if achieved_day is None or best_day > achieved_day:
                achieved_day = best_day
    else:
        out["checks"]["target"] = "N/A"
        if target is not None:
            reasons.append("target 为指标值/幅度或区间型，按 §5.2 点位项记 N/A，不套用 ±1%")

    # 时间项：达成日须落在 window 内；最多 1 个交易日顺延（window_rows 已处理）
    if achieved_day is None:
        out["checks"]["window"] = "N/A"
    elif achieved_day <= win["end_day"]:
        out["checks"]["window"] = "✓（顺延 1 交易日）" if win["postponed"] and achieved_day == win["end_day"] else "✓"
    elif achieved_day == win["after_day"]:
        out["checks"]["window"] = "△（顺延至取数窗口后 1 交易日）"
    else:
        out["checks"]["window"] = "✗"

    checks = out["checks"]
    if not direction_ok:
        outcome = "miss"
    elif confirmation is False or checks.get("target") == "△" or checks.get("window", "").startswith("△"):
        outcome = "partial"
    elif checks.get("target") == "✗" or checks.get("window") == "✗":
        outcome = "miss"
    elif confirmation is False:
        outcome = "partial"
    else:
        outcome = "hit"
    out["outcome"] = outcome

    deviation = (
        f"方向 r={r:+.4%}（基准 {win['base_day']} 收 {c_base:.2f} → {win['end_day']} 收 {c_end:.2f}）"
        f"；死区 ±0.5%；振幅 {amp:.4%}"
    )
    if point_info:
        deviation += (
            f"；点位 {target} 最小相对偏差 {point_info['dev']:.4%}，容忍 {point_info['tol']:.4%}"
            f"（2× {point_info['tol2']:.4%}，{point_info['desc']}），达成日 {point_info['day']}"
        )
    if win["postponed"]:
        deviation += f"；window.to 为非交易日，顺延至 {win['postponed']}"
    if achieved_day:
        deviation += f"；达成日 {achieved_day}，时间项 {checks.get('window')}"

    actual = (
        f"取数窗口 {win['base_day']} ~ {win['after_day']}；收盘序列 {_close_sequence(win['rows'])}"
        f"；窗口内收盘极值 {min(inner):.2f} ~ {max(inner):.2f}"
    )
    note = (
        f"按 §5.3：白名单 {f['subject']}→{code}；两源交叉验证重叠 {check.get('overlap_days', 0)} 日、"
        f"不一致 {check.get('mismatch_count', 0)} 日（容差 {check.get('tolerance')} 点，归一 round(x,2)）；"
        f"检查项 {checks}；{'；'.join(reasons) if reasons else '无额外说明'}"
    )
    out["verification"] = {
        "checked_at": market.now_iso(),
        "source": market.source_label(series),
        "outcome": outcome,
        "actual": actual,
        "deviation": deviation,
        "note": note,
    }
    return out


def build_candidates(root: Path, ledger: dict, *, only_id: str | None = None) -> list[dict]:
    out = []
    for f in ledger["forecasts"]:
        if only_id and f["id"] != only_id:
            continue
        subject = f.get("subject")
        code = market.SUBJECT_CODES.get(subject, (None, None))[0]
        series = market.load_series(root, code) if code else None
        out.append(classify(f, series))
    return out


def apply_one(root: Path, ledger: dict, candidate: dict) -> dict:
    """显式迁移单条：写 status / verification / history，返回新账本副本。"""
    fid = candidate["id"]
    f = next((x for x in ledger["forecasts"] if x["id"] == fid), None)
    if f is None:
        raise ForecastError(f"账本中不存在 {fid}")
    if f.get("status") != "pending":
        raise ForecastError(f"{fid} 当前状态为 {f['status']}，拒绝重复迁移")
    outcome = candidate["outcome"]
    if outcome == "void":
        raise ForecastError(f"{fid} 为 void 候选，须人工确认后单独处理，暂不自动迁移")
    new = dict(ledger)
    new["forecasts"] = [dict(x) for x in ledger["forecasts"]]
    item = next(x for x in new["forecasts"] if x["id"] == fid)
    item["status"] = outcome
    item["verification"] = candidate["verification"]
    item["history"] = list(item["history"]) + [{
        "at": market.now_iso(),
        "event": outcome,
        "analysis": f"data/quotes/{market.SUBJECT_CODES[item['subject']][0]}.json",
        "note": candidate["verification"]["note"],
    }]
    return new


def apply_confirmed_void(root: Path, ledger: dict, candidate: dict) -> dict:
    """人工逐条确认后的 void 显式迁移（§5.2「须人工逐条确认后单独处理」）。

    与 apply_one 的区别：只接受 outcome == void 的候选；status 置 void；
    verification 保持 null（validate 要求 pending/void 的 verification 必须为 null）；
    history 追加一条确认事件，记录候选的 void 理由，不推算、不回填判定字段。
    """
    fid = candidate["id"]
    f = next((x for x in ledger["forecasts"] if x["id"] == fid), None)
    if f is None:
        raise ForecastError(f"账本中不存在 {fid}")
    if f.get("status") != "pending":
        raise ForecastError(f"{fid} 当前状态为 {f['status']}，拒绝重复迁移")
    if candidate["outcome"] != "void":
        raise ForecastError(
            f"{fid} 候选判定为 {candidate['outcome']}，不是 void，须走 verify --apply --id"
        )
    reasons = "；".join(candidate.get("reasons") or []) or "无额外说明"
    new = dict(ledger)
    new["forecasts"] = [dict(x) for x in ledger["forecasts"]]
    item = next(x for x in new["forecasts"] if x["id"] == fid)
    item["status"] = "void"
    item["verification"] = None
    item["history"] = list(item["history"]) + [{
        "at": market.now_iso(),
        "event": "void",
        "analysis": item["viewpoint"],
        "note": f"人工逐条确认后单独处理（§5.2，apply_one 拒绝自动迁移 void 候选）：{reasons}",
    }]
    return new
