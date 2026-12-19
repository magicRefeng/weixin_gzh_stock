"""生成 ima 专用 Markdown 副本与同步清单（docs/automation.md §9）。

只在仓库外目录产出副本，不改仓库源文件；不含任何凭据。
ima 上传由维护者/自动任务按 manifest 走 create_media → COS PUT → add_knowledge。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote, unquote

REPO_ROOT = Path(__file__).resolve().parent.parent
BLOB_BASE = "https://github.com/magicRefeng/weixin_gzh_stock/blob/main/"
LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")

# (源相对路径, 稳定文件名)：稳定名一旦启用不得改名，否则 ima 会产生重复资料
SYNC_FILES: list[tuple[str, str]] = [
    ("analysis/README.md", "00-波段之门观点总览.md"),
    ("analysis/VERIFICATION.md", "01-判定汇总.md"),
    ("analysis/teachings/01-周期与节点.md", "10-教学-周期与节点.md"),
    ("analysis/teachings/02-指标与关口.md", "11-教学-指标与关口.md"),
    ("analysis/teachings/03-结构与浪型.md", "12-教学-结构与浪型.md"),
    ("analysis/teachings/04-空间测算与点位.md", "13-教学-空间测算与点位.md"),
    ("analysis/teachings/05-顶底形态与确认.md", "14-教学-顶底形态与确认.md"),
    ("analysis/teachings/06-交易纪律与仓位.md", "15-教学-交易纪律与仓位.md"),
    ("analysis/teachings/07-选股公式与板块强度.md", "16-教学-选股公式与板块强度.md"),
    ("analysis/teachings/08-图文案例索引.md", "17-教学-图文案例索引.md"),
    ("analysis/teachings/README.md", "18-教学-总览.md"),
]

CREDENTIAL_MARKERS = ("github_pat_", "WEREAD_COOKIE=", "GITHUB_TOKEN=", "wr_skey=", "wr_vid=")


def absolute_link(src_rel: str, url: str) -> str:
    """把相对链接解析成 GitHub blob/main 绝对地址（路径按 UTF-8 URL 编码，保留 /）。"""
    if url.startswith(("http://", "https://", "#", "mailto:")):
        return url
    path_part, _, frag = url.partition("#")
    base = Path(src_rel).parent
    resolved = (base / unquote(path_part)).as_posix()
    # 归一化 . / ..，避免把上层目录带进 URL
    parts: list[str] = []
    for seg in resolved.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if parts:
                parts.pop()
            continue
        parts.append(seg)
    clean = "/".join(parts)
    out = BLOB_BASE + quote(clean, safe="/")
    return out + ("#" + quote(frag, safe="-_.~") if frag else "")


def render_copy(root: Path, src_rel: str, name: str, date: str) -> str:
    text = (root / src_rel).read_text(encoding="utf-8")
    for marker in CREDENTIAL_MARKERS:
        if marker in text:
            raise ValueError(f"{src_rel} 含疑似凭据标记，拒绝生成副本")

    def repl(m: re.Match) -> str:
        return f"[{m.group(1)}]({absolute_link(src_rel, m.group(2))})"

    body = LINK_RE.sub(repl, text)
    header = (
        f"> ima 同步副本｜源文件：`{src_rel}`｜稳定文件名：`{name}`｜同步日期：{date}\n"
        f"> 仓库：https://github.com/magicRefeng/weixin_gzh_stock （相对链接已转为 GitHub 绝对地址）\n"
        f"> 同步范围：观点总览 / 判定汇总 / 教学体系；不含原文全文、账本、观点分析文件、脚本或凭据。\n\n"
    )
    return header + body


def build(root: Path, out: Path, date: str | None = None) -> dict:
    date = date or datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    out.mkdir(parents=True, exist_ok=True)
    items = []
    for src, name in SYNC_FILES:
        if any(k in src for k in ("forecasts.yaml", "viewpoints/", "scripts/", "tests/")):
            raise ValueError(f"同步清单含禁止项：{src}")
        content = render_copy(root, src, name, date)
        p = out / name
        p.write_text(content, encoding="utf-8")
        raw = content.encode("utf-8")
        items.append({
            "file_name": name, "source": src, "file_size": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "content_type": "text/markdown", "file_ext": "md",
            "on_duplicate": "REPLACE",  # 稳定文件名：同名旧版必须替换，见 §9
        })
    manifest = {
        "knowledge_base_id": "ima_kb_XvAItMtG",
        "knowledge_base_name": "关注的股票公众号",
        "date": date, "blob_base": BLOB_BASE,
        "rule": "同名用 REPLACE，新文件正常入库；create_media → COS PUT → add_knowledge；不改仓库源文件",
        "excluded": ["analysis/forecasts.yaml", "analysis/viewpoints/*", "原文全文", "脚本/测试", "凭据"],
        "items": items,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 ima 专用副本与同步清单")
    ap.add_argument("--out", required=True, help="仓库外输出目录")
    ap.add_argument("--date", help="同步日期 YYYY-MM-DD，默认 Asia/Shanghai 当天")
    args = ap.parse_args()
    out = Path(args.out).resolve()
    if out == REPO_ROOT or REPO_ROOT in out.parents:
        print("错误：输出目录必须在仓库外", file=sys.stderr)
        return 1
    try:
        m = build(REPO_ROOT, out, args.date)
    except (ValueError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    print(f"ima 副本目录：{out}（{m['date']}，{len(m['items'])} 份）")
    for i in m["items"]:
        print(f"  {i['file_name']:32s} {i['file_size']:7d} B  ← {i['source']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
