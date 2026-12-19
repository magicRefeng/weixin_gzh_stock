"""从账本与档案确定性生成 analysis/README.md 与 accounts/<slug>/INDEX.md。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .utils import ForecastError, read_text, write_text, split_front_matter


def scan_markdown(root: Path, pattern: str) -> list[tuple[str, dict]]:
    out = []
    for path in sorted((root).glob(pattern)):
        rel = path.relative_to(root).as_posix()
        meta, _ = split_front_matter(read_text(path), source=rel)
        out.append((rel, meta))
    return out


def scan_articles(root: Path) -> list[tuple[str, dict]]:
    return scan_markdown(root, "accounts/*/articles/*/*.md")


def scan_viewpoints(root: Path) -> list[tuple[str, dict]]:
    return scan_markdown(root, "analysis/viewpoints/*/*.md")


def _rel_link(from_rel: str, to_rel: str) -> str:
    """生成 from_rel 所在文件到 to_rel 的相对链接。"""
    depth = len(Path(from_rel).parent.parts)
    return "../" * depth + to_rel


def _target_text(v: dict) -> str:
    t = v.get("target")
    if t is None:
        return "—"
    if isinstance(t, dict):
        return f"{t.get('value')}（{t.get('type')}）"
    return str(t)


def _window_text(v: dict) -> str:
    w = v.get("window")
    if not w:
        return "未限定"
    if w["from"] == w["to"]:
        return w["from"]
    return f"{w['from']} ~ {w['to']}"


def _source_link(from_rel: str, v: dict) -> str:
    return f"[{v['published_at'][:10]}]({_rel_link(from_rel, v['article'])})"


def render_overview(root: Path, ledger: dict) -> str:
    rel = "analysis/README.md"
    articles = scan_articles(root)
    viewpoints = scan_viewpoints(root)
    forecasts = ledger["forecasts"]
    pending = [f for f in forecasts if f["status"] == "pending"]
    checked = [f for f in forecasts if f["status"] != "pending"]
    last = ledger["changelog"][-1]["at"] if ledger["changelog"] else "—"

    lines = [
        "# 观点总览",
        "",
        f"> 自动生成，请勿手工编辑。最后入库：{last}。",
        "",
        f"文章 {len(articles)} 篇（已分析 {len(viewpoints)}）· 观点 {len(forecasts)} 条"
        f"（待检验 {len(pending)} · 已检验 {len(checked)}）。",
        "",
        f"> 行情数据层已接入（新浪主源 + 东财首选/腾讯备用第二源，`docs/ledger-spec.md` §5.6）；"
        f"已检验 {len(checked)} 条，判定汇总（命中率、按维度 X/Y、样本量与统计区间）见 "
        f"[VERIFICATION.md](VERIFICATION.md)；"
        + (f"其余 {len(pending)} 条按契约保持 `pending`，不自动迁移。" if pending else
           "无 `pending` 观点；`void` 由 `confirm-void --id` 经人工逐条确认后显式迁移，不自动迁移。"),
        "",
        "## 1. 待检验观点",
        "",
    ]
    if pending:
        lines += [
            "| 编号 | 标的 | 方向 | 预测 | 目标位 | 时间窗 | 语气 | 来源 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for v in pending:
            hedge = v.get("hedge") or "—"
            lines.append(
                f"| {v['id']} | {v['subject']} | {v['direction']} | {v['statement']} "
                f"| {_target_text(v)} | {_window_text(v)} | {v['confidence']}"
                f"（{hedge}） | {_source_link(rel, v)} |"
            )
    else:
        lines.append("（暂无）")
    lines += ["", "## 2. 已检验观点", ""]
    if checked:
        lines += ["| 编号 | 标的 | 方向 | 预测 | 状态 | 来源 |", "| --- | --- | --- | --- | --- | --- |"]
        for v in checked:
            lines.append(
                f"| {v['id']} | {v['subject']} | {v['direction']} | {v['statement']} "
                f"| {v['status']} | {_source_link(rel, v)} |"
            )
    else:
        lines.append("（暂无；状态迁移须人工审样例后经 `verify --apply --id` 逐条显式执行）")
    lines += ["", "## 3. 观点分析清单", ""]
    if viewpoints:
        lines += ["| 发布日期 | 公众号 | 原文 | 分析 | 新增编号 |", "| --- | --- | --- | --- | --- |"]
        effects_by_analysis = {}
        for entry in ledger["changelog"]:
            effects_by_analysis[entry["analysis"]] = entry["effects"]
        for vrel, meta in viewpoints:
            uid = meta.get("article_uid", "")
            art = next((a for a, m in articles if m.get("article_uid") == uid), None)
            title = next((m.get("title") for a, m in articles if a == art), meta.get("article_title", "—"))
            art_link = f"[原文]({_rel_link(rel, art)})" if art else "—"
            lines.append(
                f"| {meta.get('published_at', '—')[:10]} | 波段之门 | {art_link} "
                f"| [分析]({_rel_link(rel, vrel)}) "
                f"| {_fmt_effects(effects_by_analysis.get(vrel, []))} |"
            )
    else:
        lines.append("（暂无）")
    lines += ["", "## 4. 维护记录", ""]
    if ledger["changelog"]:
        for entry in reversed(ledger["changelog"][-12:]):
            lines.append(f"- {entry['at']} · {entry['article_uid']} · {_fmt_effects(entry['effects'])}")
    else:
        lines.append("（暂无）")
    return "\n".join(lines) + "\n"


def _fmt_effects(effects: list[dict]) -> str:
    return "、".join(e["forecast_id"] for e in effects) if effects else "—"


def render_index(root: Path, ledger: dict, slug: str, name: str) -> str:
    rel = f"accounts/{slug}/INDEX.md"
    articles = [(a, m) for a, m in scan_articles(root) if a.startswith(f"accounts/{slug}/")]
    viewpoints = scan_viewpoints(root)
    analyzed_uids = {m.get("article_uid") for _, m in viewpoints}
    effects_by_uid = {e["article_uid"]: e["effects"] for e in ledger["changelog"]}

    lines = [
        f"# {name} · 文章索引",
        "",
        f"> 自动生成，请勿手工编辑。共 {len(articles)} 篇，"
        f"已分析 {len(analyzed_uids & {m.get('article_uid') for _, m in articles})} 篇。",
        "",
        "| 发布日期 | 标题 | 原文 | 观点分析 | 新增编号 | 状态 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for arel, meta in articles:
        uid = meta.get("article_uid")
        done = uid in analyzed_uids
        vrel = next((v for v, m in viewpoints if m.get("article_uid") == uid), None)
        vlink = f"[分析]({_rel_link(rel, vrel)})" if vrel else "—"
        lines.append(
            f"| {meta.get('published_at', '—')[:10]} | {meta.get('title', '—')} "
            f"| [原文]({_rel_link(rel, arel)}) | {vlink} "
            f"| {_fmt_effects(effects_by_uid.get(uid, []))} "
            f"| {'已分析' if done else '待分析'} |"
        )
    return "\n".join(lines) + "\n"


def rebuild(root: Path, ledger: dict | None = None) -> None:
    if ledger is None:
        from .ledger import load_ledger
        ledger = load_ledger(root)
    write_text(root / "analysis/README.md", render_overview(root, ledger))
    from . import stats  # 避免与 stats 的导入顺序耦合
    write_text(root / "analysis/VERIFICATION.md", stats.render_markdown(root, ledger))
    for slug, name in _accounts(root):
        write_text(root / f"accounts/{slug}/INDEX.md", render_index(root, ledger, slug, name))


def _accounts(root: Path) -> list[tuple[str, str]]:
    """从 accounts.md 的 ACCOUNTS 区块解析 (slug, 名称)。"""
    text = read_text(root / "accounts.md")
    if "<!-- ACCOUNTS:START -->" not in text or "<!-- ACCOUNTS:END -->" not in text:
        raise ForecastError("accounts.md 缺少 ACCOUNTS 标记")
    block = text.split("<!-- ACCOUNTS:START -->", 1)[1].split("<!-- ACCOUNTS:END -->", 1)[0]
    rows = [r.strip() for r in block.strip().splitlines() if r.strip().startswith("|")]
    out = []
    for row in rows[2:]:  # 跳过表头与分隔行
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] and cells[0] != "---":
            out.append((cells[0], cells[1]))
    return out
