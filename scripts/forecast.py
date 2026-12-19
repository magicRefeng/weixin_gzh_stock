#!/usr/bin/env python3
"""波段之门观点归档 CLI。

用法：
    python3 scripts/forecast.py status
    python3 scripts/forecast.py validate
    python3 scripts/forecast.py rebuild
    python3 scripts/forecast.py report
    python3 scripts/forecast.py ingest <原文> [--viewpoint <分析>] [--cleanup]
    python3 scripts/forecast.py fetch-quotes
    python3 scripts/forecast.py verify [--id F-xxx] [--apply]
    python3 scripts/forecast.py confirm-void --id F-xxx   # 人工确认后逐条迁移 void
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("FORECAST_ROOT", Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fxlib.utils import (  # noqa: E402
    ForecastError, read_text, write_text, split_front_matter, render_markdown,
    normalize_url, normalize_timestamp, article_uid, article_rel_path,
    viewpoint_rel_path, clean_text_list,
)
from fxlib.ledger import (  # noqa: E402
    load_ledger, save_ledger, apply_viewpoints, validate_viewpoint_payload,
    set_analysis_hash, format_effects,
)
from fxlib.render import rebuild, scan_articles, scan_viewpoints, _accounts  # noqa: E402
from fxlib.validate import validate_repo, content_hash_of_body  # noqa: E402
from fxlib import market, stats, verify as verify_lib  # noqa: E402

SHANGHAI = ZoneInfo("Asia/Shanghai")


def _now() -> str:
    return datetime.now(SHANGHAI).isoformat(timespec="seconds")


def _active_accounts() -> dict[str, str]:
    text = read_text(ROOT / "accounts.md")
    block = text.split("<!-- ACCOUNTS:START -->", 1)[1].split("<!-- ACCOUNTS:END -->", 1)[0]
    rows = [r.strip() for r in block.strip().splitlines() if r.strip().startswith("|")]
    out = {}
    for row in rows[2:]:
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        if len(cells) >= 4 and cells[3] == "active":
            out[cells[0]] = cells[1]
    return out


def _parse_article(path: Path) -> tuple[dict, str]:
    meta, body = split_front_matter(read_text(path), source=str(path))
    if meta.get("schema_version") != 1:
        raise ForecastError("原文 front matter 的 schema_version 必须为 1")
    if not body.strip():
        raise ForecastError("原文正文为空")
    account = meta.get("account")
    if account not in _active_accounts():
        raise ForecastError(f"account 必须是 active 账号：{account}")
    title = meta.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ForecastError("title 必须是非空字符串")
    published_at = normalize_timestamp(meta.get("published_at"), "published_at")
    source_url = normalize_url(meta.get("source_url"))
    return {
        "schema_version": 1,
        "account": account,
        "title": " ".join(title.split()),
        "source_url": source_url,
        "published_at": published_at,
        "article_uid": article_uid(account, published_at, source_url),
        "content_hash": content_hash_of_body(body),
        "archived_at": _now(),
    }, body


def _check_duplicates(front: dict, body: str) -> str:
    """返回 'new' 或 'archived'；重复或冲突直接抛错。"""
    rel = article_rel_path(
        front["account"], front["published_at"], front["title"], front["source_url"]
    )
    for arel, meta in ScanArticles():
        if meta.get("source_url") == front["source_url"]:
            if (
                meta.get("content_hash") != front["content_hash"]
                or meta.get("title") != front["title"]
                or meta.get("published_at") != front["published_at"]
                or meta.get("account") != front["account"]
            ):
                raise ForecastError(f"同一 URL 已归档但正文/元数据不一致，拒绝覆盖：{arel}")
            return "archived"
        if meta.get("content_hash") == front["content_hash"]:
            raise ForecastError(f"正文与已归档文章相同但 URL 不同（疑似转载）：{arel}")
    if (ROOT / rel).exists():
        raise ForecastError(f"归档目标已存在但索引未收录：{rel}")
    return "new"


def ScanArticles():
    return scan_articles(ROOT)


def cmd_ingest(args: argparse.Namespace) -> int:
    raw_path = Path(args.raw)
    if not raw_path.is_absolute():
        raw_path = ROOT / raw_path
    if not raw_path.exists():
        raise ForecastError(f"未找到原文：{raw_path}")
    front, body = _parse_article(raw_path)
    status = _check_duplicates(front, body)
    rel = article_rel_path(
        front["account"], front["published_at"], front["title"], front["source_url"]
    )
    front["article_path"] = rel

    viewpoint_path = Path(args.viewpoint) if args.viewpoint else None
    if viewpoint_path and not viewpoint_path.is_absolute():
        viewpoint_path = ROOT / viewpoint_path
    final_view_text = None
    new_ledger = None
    effects: list[dict] = []
    if viewpoint_path:
        if not viewpoint_path.exists():
            raise ForecastError(f"未找到观点分析文件：{viewpoint_path}")
        vmeta, vbody = split_front_matter(read_text(viewpoint_path), source=str(viewpoint_path))
        if vmeta.get("schema_version") != 1:
            raise ForecastError("分析文件 front matter 的 schema_version 必须为 1")
        if not vbody.strip():
            raise ForecastError("分析正文为空：至少包含文章速览、核心判断与依据、局限与待验证")
        summary = vmeta.get("summary")
        if not isinstance(summary, str) or len(" ".join(summary.split())) < 8:
            raise ForecastError("summary 必须是一句完整的核心判断（至少 8 字符）")
        key_points = clean_text_list(vmeta.get("key_points"), "key_points", required=True)
        open_questions = clean_text_list(vmeta.get("open_questions"), "open_questions", required=False)
        views = validate_viewpoint_payload(vmeta.get("viewpoints"))

        for vrel, existing in scan_viewpoints(ROOT):
            if existing.get("article_uid") == front["article_uid"]:
                raise ForecastError(f"该文章已有观点分析：{vrel}；禁止重复入库")
        vrel = viewpoint_rel_path(front["published_at"], front["title"], front["source_url"])
        if (ROOT / vrel).exists():
            raise ForecastError(f"分析目标文件已存在，拒绝覆盖：{vrel}")

        at = _now()
        ledger = load_ledger(ROOT)
        new_ledger, effects = apply_viewpoints(
            ledger, views,
            article_uid=front["article_uid"],
            article_rel=rel,
            viewpoint_rel=vrel,
            published_at=front["published_at"],
            at=at,
        )
        final_front = {
            "schema_version": 1,
            "article_uid": front["article_uid"],
            "account": front["account"],
            "article_title": front["title"],
            "published_at": front["published_at"],
            "source_url": front["source_url"],
            "article_path": rel,
            "analyzed_at": normalize_timestamp(vmeta["analyzed_at"], "analyzed_at")
            if vmeta.get("analyzed_at") else at,
            "ingested_at": at,
            "summary": " ".join(summary.split()),
            "key_points": key_points,
            "viewpoints": views,
            "forecast_effects": effects,
            "open_questions": open_questions,
        }
        final_view_text = render_markdown(final_front, vbody)
        set_analysis_hash(new_ledger, vrel, final_view_text)

    # --- 全部校验通过，开始写盘 ---
    if status == "new":
        write_text(ROOT / rel, render_markdown(front, body))
    if final_view_text and new_ledger:
        write_text(ROOT / viewpoint_rel_path(front["published_at"], front["title"], front["source_url"]), final_view_text)
        save_ledger(ROOT, new_ledger)
    rebuild(ROOT, new_ledger)

    if args.cleanup:
        for p in (raw_path, viewpoint_path):
            if p and str(ROOT) in str(p.resolve()) and str(p.resolve()).startswith(str((ROOT / "inbox").resolve())):
                p.unlink(missing_ok=True)

    print(f"原文：{rel}（{'已归档，校验通过' if status == 'archived' else '已归档'}）")
    if final_view_text:
        print(f"分析：{viewpoint_rel_path(front['published_at'], front['title'], front['source_url'])}")
        print(f"账本变化：新增 {format_effects(effects)}")
    print("下一步：运行 python3 scripts/forecast.py validate 与单元测试。")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    errors = validate_repo(ROOT)
    if errors:
        for e in errors:
            print(f"错误：{e}")
        return 1
    ledger = load_ledger(ROOT)
    print(
        f"校验通过：{len(scan_articles(ROOT))} 篇原文 · "
        f"{len(scan_viewpoints(ROOT))} 篇已分析 · {len(ledger['forecasts'])} 条观点"
        f"（待检验 {sum(1 for f in ledger['forecasts'] if f['status'] == 'pending')}）"
    )
    return 0


def cmd_rebuild(args: argparse.Namespace) -> int:
    rebuild(ROOT)
    print("已重建：analysis/README.md 与账号 INDEX.md")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    ledger = load_ledger(ROOT)
    print(f"账号：{', '.join(f'{s}({n})' for s, n in _accounts(ROOT))}")
    print(f"原文 {len(scan_articles(ROOT))} 篇 · 分析 {len(scan_viewpoints(ROOT))} 篇")
    print(f"观点 {len(ledger['forecasts'])} 条 · 下一编号 F-{ledger['next_forecast_number']:03d}")
    checked = sum(1 for f in ledger["forecasts"] if f["status"] != "pending")
    print(
        "验证口径：行情数据层已接入（新浪主源 + 东财首选/腾讯备用第二源，§5.6）；非 void 状态迁移须人工审样例后经 "
        f"verify --apply --id 显式执行，void 候选须人工逐条确认后经 confirm-void --id 显式迁移。"
        f"当前已检验 {checked} 条，判定汇总见 analysis/VERIFICATION.md（或 report 命令）。"
    )
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    stats.print_summary(ROOT, load_ledger(ROOT))
    print("明细已生成：analysis/VERIFICATION.md")
    return 0


def cmd_fetch_quotes(args: argparse.Namespace) -> int:
    manifest = market.fetch_quotes(ROOT)
    print(f"行情缓存：data/quotes/（快照 {manifest['snapshot']}，{manifest['fetched_at']}）")
    for s in manifest["series"]:
        print(
            f"  {s['code']} {s['subject']}：{s['count']} 条（{s['range'][0]} ~ {s['range'][1]}）"
            f"，重叠 {s['overlap_days']} 日 / 不一致 {s['mismatch_count']} 日"
            f"，第二源 {s['secondary_source']}（{s['secondary_status']}）"
        )
    print("仅写缓存，未改账本与状态。")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    ledger = load_ledger(ROOT)
    candidates = verify_lib.build_candidates(ROOT, ledger, only_id=args.id)
    if not candidates:
        raise ForecastError(f"未找到观点：{args.id}")
    counts: dict[str, int] = {}
    for c in candidates:
        counts[c["outcome"]] = counts.get(c["outcome"], 0) + 1
        checks = " ".join(f"{k}={v}" for k, v in c["checks"].items())
        print(
            f"{c['id']} [{c['subject']}/{c['direction']}] → {c['outcome']}"
            f"  {checks}  {'; '.join(c['reasons']) if c['reasons'] else ''}"
        )
        if c["outcome"] != "void" and c["verification"]:
            print(f"    actual: {c['verification']['actual']}")
            print(f"    deviation: {c['verification']['deviation']}")
    print("候选汇总：" + " / ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if not args.apply:
        print("dry-run：未修改账本；审过样例后用 verify --apply --id <F-xxx> 逐条迁移；"
              "void 候选须人工逐条确认后用 confirm-void --id <F-xxx> 显式迁移。")
        return 0
    if not args.id:
        raise ForecastError("--apply 必须指定 --id，一次只迁移一条")
    c = candidates[0]
    new_ledger = verify_lib.apply_one(ROOT, ledger, c)
    save_ledger(ROOT, new_ledger)
    rebuild(ROOT, new_ledger)
    print(f"已迁移 {c['id']} → {c['outcome']}，写 verification 与 history，并重建汇总。")
    return 0


def cmd_confirm_void(args: argparse.Namespace) -> int:
    """人工逐条确认 void 候选后的显式迁移（§5.2 单独处理通道）。"""
    ledger = load_ledger(ROOT)
    candidates = verify_lib.build_candidates(ROOT, ledger, only_id=args.id)
    if not candidates:
        raise ForecastError(f"未找到观点：{args.id}")
    c = candidates[0]
    if c["outcome"] != "void":
        raise ForecastError(
            f"{c['id']} 候选判定为 {c['outcome']}，不是 void，须走 verify --apply --id"
        )
    new_ledger = verify_lib.apply_confirmed_void(ROOT, ledger, c)
    save_ledger(ROOT, new_ledger)
    rebuild(ROOT, new_ledger)
    print(
        f"已人工确认迁移 {c['id']} → void；verification 保持 null，"
        "history 追加确认事件，并重建汇总。"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="波段之门观点归档")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("validate")
    sub.add_parser("rebuild")
    sub.add_parser("report")
    p = sub.add_parser("ingest")
    p.add_argument("raw")
    p.add_argument("--viewpoint")
    p.add_argument("--cleanup", action="store_true")
    sub.add_parser("fetch-quotes")
    v = sub.add_parser("verify")
    v.add_argument("--id", help="只处理指定 F-xxx")
    v.add_argument("--apply", action="store_true", help="显式迁移（必须与 --id 同时给出）")
    cv = sub.add_parser("confirm-void", help="人工确认后逐条迁移 void 候选")
    cv.add_argument("--id", required=True, help="只处理指定 F-xxx，一次一条")
    args = parser.parse_args()
    try:
        return {
            "status": cmd_status, "validate": cmd_validate,
            "rebuild": cmd_rebuild, "report": cmd_report, "ingest": cmd_ingest,
            "fetch-quotes": cmd_fetch_quotes, "verify": cmd_verify,
            "confirm-void": cmd_confirm_void,
        }[args.command](args)
    except ForecastError as exc:
        print(f"错误：{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
