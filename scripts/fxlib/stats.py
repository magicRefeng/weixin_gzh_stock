"""判定汇总（ledger-spec.md §5.3 第 5 步 / §6.3）。

只从已迁移账本条目与行情缓存元数据确定性推导，不重新判定、不碰状态。
口径：void 与 N/A 不进分母；不做跨维度加权平均；命中率同时给出样本量与统计区间。
"""

from __future__ import annotations

import ast
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

CHECK_RE = re.compile(r"检查项 (\{[^}]+\})")
OUTCOMES = ("hit", "partial", "miss", "void")


def _checks(f: dict) -> dict:
    note = (f.get("verification") or {}).get("note", "")
    m = CHECK_RE.search(note)
    if not m:
        return {}
    try:
        return ast.literal_eval(m.group(1))
    except (ValueError, SyntaxError):
        return {}


def _pct(n: int, d: int) -> str:
    return f"{n}/{d}（{n / d:.2%}）" if d else f"{n}/0（N/A）"


def compute(root: Path, ledger: dict) -> dict:
    all_f = ledger["forecasts"]
    checked = [f for f in all_f if f["status"] != "pending"]
    pending = [f for f in all_f if f["status"] == "pending"]
    outcomes = Counter(f["status"] for f in all_f)
    scored = [f for f in checked if f["status"] in ("hit", "partial", "miss")]

    dims: dict[str, Counter] = {}
    for f in scored:
        for k, v in _checks(f).items():
            dims.setdefault(k, Counter())[v] += 1

    def dim_stat(name: str) -> dict:
        c = dims.get(name, Counter())
        non_na = sum(n for v, n in c.items() if v != "N/A")
        ok = sum(n for v, n in c.items() if v.startswith("✓"))
        return {
            "ok": ok, "denominator": non_na, "na": c.get("N/A", 0),
            "detail": dict(sorted(c.items())), "xy": _pct(ok, non_na),
        }

    # 行情缓存覆盖区间（取最小起点与最大终点）
    first_day = last_day = None
    snapshots = set()
    manifest_path = root / "data/quotes/manifest.json"
    if manifest_path.exists():
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        snapshots.add(m.get("snapshot"))
        for code in ("sh000001", "sz399001", "sz399006", "sh000688", "sh000680"):
            p = root / f"data/quotes/{code}.json"
            if not p.exists():
                continue
            s = json.loads(p.read_text(encoding="utf-8"))
            meta = s.get("meta", {})
            a, b = meta.get("first_day"), meta.get("last_day")
            if a and (first_day is None or a < first_day):
                first_day = a
            if b and (last_day is None or b > last_day):
                last_day = b

    pub = sorted(f["published_at"][:10] for f in scored)
    times = sorted(f["verification"]["checked_at"] for f in scored)

    def by_group(key: str) -> list[dict]:
        groups: dict[str, list[dict]] = {}
        for f in scored:
            groups.setdefault(str(f.get(key) or "—"), []).append(f)
        out = []
        for k in sorted(groups):
            c = Counter(x["status"] for x in groups[k])
            out.append({
                "group": k, "n": len(groups[k]),
                "hit": c["hit"], "partial": c["partial"], "miss": c["miss"],
                "hit_rate": _pct(c["hit"], len(groups[k])),
            })
        return out

    return {
        "total": len(all_f), "checked": len(checked), "pending": len(pending),
        "scored": len(scored), "outcomes": {k: outcomes.get(k, 0) for k in OUTCOMES},
        "hit_rate": _pct(outcomes.get("hit", 0), len(scored)),
        "lenient_rate": _pct(outcomes.get("hit", 0) + outcomes.get("partial", 0), len(scored)),
        "dims": {k: dim_stat(k) for k in ("direction", "confirmation", "target", "window")},
        "pub_range": [pub[0], pub[-1]] if pub else None,
        "quote_range": [first_day, last_day] if first_day and last_day else None,
        "checked_range": [times[0], times[-1]] if times else None,
        "snapshots": sorted(snapshots),
        "by_subject": by_group("subject"),
        "by_direction": by_group("direction"),
        "by_confidence": by_group("confidence"),
    }


def _year_rows(scored: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for f in scored:
        groups.setdefault(f["published_at"][:4], []).append(f)
    out = []
    for k in sorted(groups):
        c = Counter(x["status"] for x in groups[k])
        out.append({"group": k, "n": len(groups[k]), "hit": c["hit"],
                    "partial": c["partial"], "miss": c["miss"],
                    "hit_rate": _pct(c["hit"], len(groups[k]))})
    return out


def render_markdown(root: Path, ledger: dict) -> str:
    s = compute(root, ledger)
    o = s["outcomes"]
    lines = [
        "# 判定汇总",
        "",
        "> 自动生成，请勿手工编辑。口径见 `docs/ledger-spec.md` §5.3 第 5 步与 §6.3："
        "`void` 与 N/A 不进分母，不做跨维度加权平均，命中率必须同时给出样本量与统计区间。",
        "",
        "## 1. 样本量与统计区间",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        f"| 观点总数 | {s['total']} |",
        f"| 已检验（非 void 分母） | {s['scored']} |",
        f"| 待检验 / 未迁移 void 候选 | {s['pending']} |",
        f"| 状态分布 | hit {o['hit']} · partial {o['partial']} · miss {o['miss']} · void（已迁移） {o['void']} |",
        f"| 观点发布日期区间 | {s['pub_range'][0]} ~ {s['pub_range'][1]} |" if s["pub_range"] else "| 观点发布日期区间 | — |",
        f"| 行情数据覆盖区间 | {s['quote_range'][0]} ~ {s['quote_range'][1]} |" if s["quote_range"] else "| 行情数据覆盖区间 | — |",
        f"| 检验执行时间 | {s['checked_range'][0]} ~ {s['checked_range'][1]} |" if s["checked_range"] else "| 检验执行时间 | — |",
        f"| 行情缓存快照 | {', '.join(s['snapshots']) or '—'} |",
        "",
        f"> 统计区间同时给「观点发布区间」与「行情数据覆盖区间」两种口径，避免把数据可得性误当成样本时间跨度。"
        + (
            f"{s['pending']} 条 `pending` 观点（含未迁移 void 候选）按 `verify.apply_one` 契约保持 `pending`，"
            "须人工逐条确认后单独处理，不自动迁移。"
            if s["pending"] else
            "已无 `pending` 观点；`void` 观点按 §5.2 经人工逐条确认后由 `confirm-void --id` 显式迁移，"
            "不自动迁移、不计入分母。"
        ),
        "",
        "## 2. 命中率",
        "",
        "| 口径 | 公式 | 结果 |",
        "| --- | --- | --- |",
        f"| 严格命中率 | hit / (hit + partial + miss) | {s['hit_rate']} |",
        f"| 含部分命中 | (hit + partial) / (hit + partial + miss) | {s['lenient_rate']} |",
        "",
        f"分母固定为 {s['scored']} 条已迁移的非 void 观点；`void` 候选与维度 N/A 均不进分母，"
        "不按参考仓库的「四维算术平均」做跨维度加权。",
        "",
        "## 3. 按维度 X/Y（§5.3 第 5 步）",
        "",
        "| 维度 | ✓ / 非 N/A | N/A | 明细 |",
        "| --- | --- | --- | --- |",
    ]
    label = {"direction": "方向", "confirmation": "见顶/见底二次确认", "target": "点位", "window": "时间"}
    for k, d in s["dims"].items():
        detail = "、".join(f"{v}×{n}" for v, n in d["detail"].items()) or "—"
        lines.append(f"| {label[k]} | {d['xy']} | {d['na']} | {detail} |")
    lines += [
        "",
        "> ✓ 含「顺延 1 交易日」的等价达成；△ 与 ✗ 计入分母但不计入 ✓；"
        "`confirmation` 仅对方向成立的见顶/见底观点适用，非全样本维度。",
        "",
        "## 4. 分组明细（供人工复核，不构成额外结论）",
        "",
    ]
    scored = [f for f in ledger["forecasts"] if f["status"] in ("hit", "partial", "miss")]
    for title, rows in (("按标的", s["by_subject"]), ("按方向", s["by_direction"]),
                        ("按发布年份", _year_rows(scored)), ("按 confidence", s["by_confidence"])):
        lines += [f"### {title}", "", "| 分组 | 样本 | hit | partial | miss | 严格命中率 |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for r in rows:
            lines.append(f"| {r['group']} | {r['n']} | {r['hit']} | {r['partial']} "
                         f"| {r['miss']} | {r['hit_rate']} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def print_summary(root: Path, ledger: dict) -> None:
    s = compute(root, ledger)
    o = s["outcomes"]
    print(f"样本 {s['scored']}/{s['total']} 条非 void（待检验 {s['pending']}）"
          f" · 分布 hit {o['hit']} / partial {o['partial']} / miss {o['miss']}")
    print(f"严格命中率 {s['hit_rate']} · 含部分命中 {s['lenient_rate']}")
    if s["pub_range"] and s["quote_range"]:
        print(f"统计区间：观点发布 {s['pub_range'][0]} ~ {s['pub_range'][1]}"
              f" · 行情覆盖 {s['quote_range'][0]} ~ {s['quote_range'][1]}")
    for k, d in s["dims"].items():
        print(f"  {k:12s} ✓/非N/A {d['xy']}  N/A {d['na']}")
