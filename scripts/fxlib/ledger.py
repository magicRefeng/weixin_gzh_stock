"""观点账本 forecasts.yaml 的读写、校验与应用。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from .utils import ForecastError, read_text, write_text, sha256_text

LEDGER_REL = "analysis/forecasts.yaml"
LEDGER_HEADER = (
    "# 机器可读观点账本：由 scripts/forecast.py ingest 维护，请勿手工编辑；"
    "汇总 README 由本文件生成。\n"
)
DIRECTIONS = {
    "看多", "看空", "震荡", "风格切换", "见顶", "见底", "反弹", "调整", "高切低", "轮动",
}
CONFIDENCES = {"high", "medium", "low"}
FORECAST_ID_RE = re.compile(r"^F-\d{3}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def empty_ledger(slug: str = "bandzhimen") -> dict[str, Any]:
    return {
        "schema_version": 1,
        "account": slug,
        "next_forecast_number": 1,
        "forecasts": [],
        "changelog": [],
    }


def load_ledger(root: Path) -> dict[str, Any]:
    path = root / LEDGER_REL
    if not path.exists():
        return empty_ledger()
    data = yaml.safe_load(read_text(path))
    if not isinstance(data, dict):
        raise ForecastError(f"{LEDGER_REL}: 顶层必须是映射")
    for field in ("schema_version", "account", "next_forecast_number", "forecasts", "changelog"):
        if field not in data:
            raise ForecastError(f"{LEDGER_REL}: 缺少 {field}")
    if data["schema_version"] != 1:
        raise ForecastError(f"{LEDGER_REL}: schema_version 必须为 1")
    if not isinstance(data["next_forecast_number"], int) or data["next_forecast_number"] < 1:
        raise ForecastError(f"{LEDGER_REL}: next_forecast_number 必须是正整数")
    if not isinstance(data["forecasts"], list) or not isinstance(data["changelog"], list):
        raise ForecastError(f"{LEDGER_REL}: forecasts / changelog 必须是列表")
    return data


def save_ledger(root: Path, ledger: dict[str, Any]) -> None:
    path = root / LEDGER_REL
    body = yaml.safe_dump(ledger, allow_unicode=True, sort_keys=False, default_flow_style=False)
    write_text(path, LEDGER_HEADER + body)


def _norm_window(value: Any, where: str) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ForecastError(f"{where}.window 必须是 {{from, to}} 或 null")
    if set(value.keys()) != {"from", "to"}:
        raise ForecastError(f"{where}.window 只能含 from / to")
    for k in ("from", "to"):
        if not isinstance(value[k], str) or not DATE_RE.fullmatch(value[k]):
            raise ForecastError(f"{where}.window.{k} 必须是 YYYY-MM-DD")
    if value["from"] > value["to"]:
        raise ForecastError(f"{where}.window: from 不能晚于 to")
    return {"from": value["from"], "to": value["to"]}


def _norm_target(value: Any, where: str) -> Any:
    """target 只允许照录原文（null 或标量或 {{type, value}}），不做推算。"""
    if value is None or isinstance(value, (str, int, float)):
        return value
    if isinstance(value, dict):
        if set(value.keys()) == {"type", "value"} and isinstance(value["type"], str):
            return {"type": value["type"], "value": value["value"]}
        raise ForecastError(f"{where}.target 字典只能含 type / value")
    raise ForecastError(f"{where}.target 类型不合法（原文未给点位时写 null）")


def validate_viewpoint_payload(views: Any, *, source: str = "分析文件") -> list[dict[str, Any]]:
    if not isinstance(views, list) or not views:
        raise ForecastError(f"{source}: viewpoints 必须是非空列表")
    out: list[dict[str, Any]] = []
    for i, item in enumerate(views, 1):
        where = f"{source}: viewpoints[{i}]"
        if not isinstance(item, dict):
            raise ForecastError(f"{where} 必须是映射")
        allowed = {
            "subject", "direction", "statement", "evidence", "target",
            "window", "hedge", "confidence", "note",
        }
        extra = set(item) - allowed
        if extra:
            raise ForecastError(f"{where} 含未知字段：{sorted(extra)}")
        subject = item.get("subject")
        if not isinstance(subject, str) or not subject.strip():
            raise ForecastError(f"{where}.subject 必须是非空字符串")
        direction = item.get("direction")
        if direction not in DIRECTIONS:
            raise ForecastError(f"{where}.direction 必须是 {sorted(DIRECTIONS)} 之一")
        statement = item.get("statement")
        if not isinstance(statement, str) or len(" ".join(statement.split())) < 8:
            raise ForecastError(f"{where}.statement 必须是至少 8 字符的完整预测")
        evidence = item.get("evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            raise ForecastError(f"{where}.evidence 必须写明原文依据")
        confidence = item.get("confidence", "medium")
        if confidence not in CONFIDENCES:
            raise ForecastError(f"{where}.confidence 必须是 {sorted(CONFIDENCES)} 之一")
        note = item.get("note") or ""
        if not isinstance(note, str):
            raise ForecastError(f"{where}.note 必须是字符串")
        hedge = item.get("hedge")
        if hedge is not None and not isinstance(hedge, str):
            raise ForecastError(f"{where}.hedge 必须是字符串或 null")
        out.append({
            "subject": " ".join(subject.split()),
            "direction": direction,
            "statement": " ".join(statement.split()),
            "evidence": " ".join(evidence.split()),
            "target": _norm_target(item.get("target"), where),
            "window": _norm_window(item.get("window"), where),
            "hedge": " ".join(hedge.split()) if hedge else None,
            "confidence": confidence,
            "note": " ".join(note.split()),
        })
    return out


def apply_viewpoints(
    ledger: dict[str, Any],
    views: list[dict[str, Any]],
    *,
    article_uid: str,
    article_rel: str,
    viewpoint_rel: str,
    published_at: str,
    at: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """在账本副本上追加观点，返回 (新账本, forecast_effects)。"""
    new = {
        "schema_version": 1,
        "account": ledger["account"],
        "next_forecast_number": ledger["next_forecast_number"],
        "forecasts": [dict(f) for f in ledger["forecasts"]],
        "changelog": [dict(c) for c in ledger["changelog"]],
    }
    effects: list[dict[str, Any]] = []
    for i, view in enumerate(views, 1):
        fid = f"F-{new['next_forecast_number']:03d}"
        new["next_forecast_number"] += 1
        if any(f["id"] == fid for f in new["forecasts"]):
            raise ForecastError(f"观点编号冲突：{fid}")
        new["forecasts"].append({
            "id": fid,
            "article_uid": article_uid,
            "article": article_rel,
            "viewpoint": viewpoint_rel,
            "published_at": published_at,
            **view,
            "status": "pending",
            "verification": None,
            "history": [{"at": at, "event": "created", "analysis": viewpoint_rel}],
        })
        effects.append({"key": f"v{i}", "forecast_id": fid})
    new["changelog"].append({
        "at": at,
        "article_uid": article_uid,
        "analysis": viewpoint_rel,
        "effects": effects,
        "analysis_hash": None,
    })
    return new, effects


def set_analysis_hash(ledger: dict[str, Any], rel: str, text: str) -> None:
    for entry in ledger["changelog"]:
        if entry["analysis"] == rel:
            entry["analysis_hash"] = f"sha256:{sha256_text(text)}"
            return
    raise ForecastError(f"changelog 缺少 {rel} 的条目")


def format_effects(effects: list[dict[str, Any]]) -> str:
    if not effects:
        return "—"
    return "、".join(f"{e['key']}→{e['forecast_id']}" for e in effects)
