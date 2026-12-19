"""仓库一致性校验：档案、账本、交叉引用与生成文件新鲜度。"""

from __future__ import annotations

from pathlib import Path

from .utils import (
    ForecastError, read_text, split_front_matter, sha256_text,
    article_rel_path, viewpoint_rel_path, article_uid, normalize_url,
)
from .ledger import (
    LEDGER_REL, FORECAST_ID_RE, validate_viewpoint_payload, load_ledger,
)
from .render import (
    scan_articles, scan_viewpoints, render_overview, render_index, _accounts,
)


def content_hash_of_body(body: str) -> str:
    return f"sha256:{sha256_text(body.strip() + chr(10))}"


def validate_repo(root: Path) -> list[str]:
    errors: list[str] = []

    # --- 账号注册表 ---
    try:
        accounts = _accounts(root)
    except ForecastError as exc:
        return [str(exc)]
    slugs = [s for s, _ in accounts]
    if len(slugs) != len(set(slugs)):
        errors.append("accounts.md: slug 重复")
    for slug in slugs:
        if not (root / "accounts" / slug).is_dir():
            errors.append(f"accounts.md: 缺少 accounts/{slug}/ 目录")

    # --- 原文档案 ---
    articles: list[tuple[str, dict, str]] = []
    for rel, meta in scan_articles(root):
        text = read_text(root / rel)
        _, body = split_front_matter(text, source=rel)
        articles.append((rel, meta, body))
        where = f"{rel}"
        try:
            expected = article_rel_path(
                meta["account"], meta["published_at"], meta["title"], meta["source_url"]
            )
        except (KeyError, ForecastError) as exc:
            errors.append(f"{where}: front matter 字段不完整或不合法：{exc}")
            continue
        if rel != expected:
            errors.append(f"{where}: 路径应为 {expected}")
        if meta.get("schema_version") != 1:
            errors.append(f"{where}: schema_version 必须为 1")
        if meta.get("article_uid") != article_uid(
            meta["account"], meta["published_at"], normalize_url(meta["source_url"])
        ):
            errors.append(f"{where}: article_uid 与来源不一致")
        if meta.get("content_hash") != content_hash_of_body(body):
            errors.append(f"{where}: content_hash 与正文不一致")
        if meta.get("article_path") != rel:
            errors.append(f"{where}: article_path 应等于自身相对路径")
        try:
            if normalize_url(meta["source_url"]) != meta["source_url"]:
                errors.append(f"{where}: source_url 未规范化")
        except ForecastError as exc:
            errors.append(f"{where}: {exc}")

    uids = [m.get("article_uid") for _, m, _ in articles]
    urls = [m.get("source_url") for _, m, _ in articles]
    for label, values in (("article_uid", uids), ("source_url", urls)):
        seen = set()
        for v in values:
            if v in seen:
                errors.append(f"{label} 重复：{v}")
            seen.add(v)

    # --- 账本 ---
    try:
        ledger = load_ledger(root)
    except ForecastError as exc:
        return errors + [str(exc)]
    forecasts = ledger["forecasts"]
    ids = [f.get("id") for f in forecasts]
    if len(ids) != len(set(ids)):
        errors.append(f"{LEDGER_REL}: 观点编号重复")
    for i, f in enumerate(forecasts, 1):
        where = f"{LEDGER_REL}: {f.get('id')}"
        if not FORECAST_ID_RE.fullmatch(str(f.get("id"))) or f["id"] != f"F-{i:03d}":
            errors.append(f"{where}: 编号应为 F-{i:03d}")
        status = f.get("status")
        if status not in ("pending", "hit", "partial", "miss", "void"):
            errors.append(f"{where}: 状态不合法：{status}")
        v = f.get("verification")
        if status in ("hit", "partial", "miss"):
            if not isinstance(v, dict):
                errors.append(f"{where}: 已检验观点缺少 §4 verification")
            else:
                required = {"checked_at", "source", "outcome", "actual", "deviation", "note"}
                if set(v) != required:
                    errors.append(f"{where}: verification 字段须为 {sorted(required)}")
                if v.get("outcome") != status:
                    errors.append(f"{where}: verification.outcome 与 status 不一致")
                if not str(v.get("checked_at", "")).endswith("+08:00"):
                    errors.append(f"{where}: verification.checked_at 须带 +08:00")
                for k in ("source", "actual", "deviation", "note"):
                    if not isinstance(v.get(k), str) or not v[k].strip():
                        errors.append(f"{where}: verification.{k} 须为非空字符串")
            if not isinstance(f.get("history"), list) or f["history"][-1].get("event") != status:
                errors.append(f"{where}: 已检验观点 history 末条须为 {status} 迁移事件")
        elif v is not None:
            errors.append(f"{where}: pending/void 观点的 verification 必须为 null")
        if f.get("article_uid") not in uids:
            errors.append(f"{where}: article_uid 不在原文档案中")
        if not (root / str(f.get("article", ""))).is_file():
            errors.append(f"{where}: article 指向的文件不存在")
        if not (root / str(f.get("viewpoint", ""))).is_file():
            errors.append(f"{where}: viewpoint 指向的文件不存在")
        if not isinstance(f.get("history"), list) or not f["history"]:
            errors.append(f"{where}: 缺少 created 历史")
        try:
            validate_viewpoint_payload([{k: f.get(k) for k in (
                "subject", "direction", "statement", "evidence", "target",
                "window", "hedge", "confidence", "note")}], source=where)
        except ForecastError as exc:
            errors.append(str(exc))
    max_no = max((int(str(i).split("-")[1]) for i in ids if FORECAST_ID_RE.fullmatch(str(i))), default=0)
    if ledger["next_forecast_number"] != max_no + 1:
        errors.append(f"{LEDGER_REL}: next_forecast_number 应为 {max_no + 1}")

    # --- 分析文件与 changelog 一一对应 ---
    viewpoints = scan_viewpoints(root)
    vp_by_rel = {rel: meta for rel, meta in viewpoints}
    changes = ledger["changelog"]
    if len(changes) != len(viewpoints):
        errors.append(f"{LEDGER_REL}: changelog 条数 {len(changes)} 与分析文件数 {len(viewpoints)} 不一致")
    for entry in changes:
        rel = entry["analysis"]
        if rel not in vp_by_rel:
            errors.append(f"{LEDGER_REL}: changelog 引用不存在的分析 {rel}")
            continue
        meta = vp_by_rel[rel]
        if meta.get("forecast_effects") != entry["effects"]:
            errors.append(f"{LEDGER_REL}: effects 与 {rel} 的 forecast_effects 不一致")
        if entry.get("analysis_hash") != f"sha256:{sha256_text(read_text(root / rel))}":
            errors.append(f"{LEDGER_REL}: {rel} 的 analysis_hash 与分析档案不一致")
        expected_fids = [e["forecast_id"] for e in entry["effects"]]
        for fid in expected_fids:
            if fid not in ids:
                errors.append(f"{rel}: forecast_effects 引用的 {fid} 不在账本中")
    for rel, meta in viewpoints:
        uid = meta.get("article_uid")
        if uid not in uids:
            errors.append(f"{rel}: article_uid 不在原文档案中")
            continue
        if meta.get("article_path") not in [a for a, _, _ in articles]:
            errors.append(f"{rel}: article_path 指向的原文不存在")
        try:
            validate_viewpoint_payload(meta.get("viewpoints"), source=rel)
        except ForecastError as exc:
            errors.append(str(exc))
        expected = viewpoint_rel_path(
            meta["published_at"], meta["article_title"], normalize_url(meta["source_url"])
        )
        if rel != expected:
            errors.append(f"{rel}: 路径应为 {expected}")
        if not isinstance(meta.get("forecast_effects"), list):
            errors.append(f"{rel}: 缺少 forecast_effects")

    # --- 生成文件新鲜度 ---
    if (root / "analysis/README.md").is_file():
        if read_text(root / "analysis/README.md") != render_overview(root, ledger):
            errors.append("analysis/README.md 与当前状态不一致，请运行 rebuild")
    else:
        errors.append("缺少 analysis/README.md")
    for slug, _ in accounts:
        idx = root / f"accounts/{slug}/INDEX.md"
        if idx.is_file():
            if read_text(idx) != render_index(root, ledger, slug, dict(accounts)[slug]):
                errors.append(f"accounts/{slug}/INDEX.md 与当前状态不一致，请运行 rebuild")
        else:
            errors.append(f"缺少 accounts/{slug}/INDEX.md")

    return errors
