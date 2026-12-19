"""路径、front matter、时间、URL 与哈希的通用工具（与观点语义无关）。"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, date
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from zoneinfo import ZoneInfo

import yaml

SHANGHAI = ZoneInfo("Asia/Shanghai")
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "spm", "from", "srcid", "sharer_shareinfo", "sharer_shareinfo_first",
    "exportkey", "devicetype", "version", "nettype", "abtest_cookie",
    "lang", "country", "ascene", "uin", "key", "pass_ticket",
    "wx_header", "scene", "subscene", "sessionid", "clicktime",
    "enterid", "poc_token",
}


class ForecastError(Exception):
    """可预期的仓库错误。"""


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def split_front_matter(text: str, *, source: str = "") -> tuple[dict, str]:
    """拆出 YAML front matter 与正文；front matter 必须是文件开头的 --- 块。"""
    if not text.startswith("---\n"):
        raise ForecastError(f"{source}: 缺少 YAML front matter")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise ForecastError(f"{source}: front matter 未闭合")
    raw = text[4:end]
    body = text[end + len("\n---\n"):]
    if body.startswith("\n"):
        body = body[1:]
    try:
        meta = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ForecastError(f"{source}: front matter YAML 解析失败：{exc}") from exc
    if not isinstance(meta, dict):
        raise ForecastError(f"{source}: front matter 必须是映射")
    return meta, body


def render_markdown(meta: dict, body: str) -> str:
    raw = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, default_flow_style=False)
    return f"---\n{raw}---\n\n{body.strip()}\n"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_url(url: str) -> str:
    """规范化 URL：https、去 fragment、去跟踪参数、查询排序、去尾斜杠。"""
    if not isinstance(url, str) or not url.strip():
        raise ForecastError("source_url 不能为空")
    parts = urlsplit(url.strip())
    if parts.scheme == "http":
        parts = parts._replace(scheme="https")
    if parts.scheme != "https" or not parts.netloc:
        raise ForecastError(f"source_url 必须是公网 https 链接：{url}")
    if parts.hostname != "mp.weixin.qq.com" or not parts.path.startswith("/s"):
        raise ForecastError(f"source_url 必须是 mp.weixin.qq.com/s 文章链接：{url}")
    query = sorted(
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in TRACKING_PARAMS
    )
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", parts.netloc, path, urlencode(query), ""))


def normalize_timestamp(value, field: str, *, allow_date_only: bool = True) -> str:
    """统一为带 +08:00 的 ISO 时间字符串。"""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        raw = value.strip()
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
                if not allow_date_only:
                    raise ForecastError(f"{field} 必须是完整 datetime，不接受仅日期")
                dt = datetime.fromisoformat(raw).replace(tzinfo=SHANGHAI)
            else:
                dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ForecastError(f"{field} 时间格式无法解析：{value}") from exc
    else:
        raise ForecastError(f"{field} 必须是日期或时间字符串")
    if dt.tzinfo is None:
        raise ForecastError(f"{field} 缺少时区：{value}")
    return dt.astimezone(SHANGHAI).isoformat(timespec="seconds")


def date_part(iso_ts: str) -> str:
    return iso_ts[:10]


def slugify_title(title: str, limit: int = 60) -> str:
    """中文保留，其它非字母数字折叠为连字符，小写。"""
    text = title.strip().lower()
    text = re.sub(r"[^\w\u4e00-\u9fff]+", "-", text, flags=re.UNICODE)
    text = re.sub(r"-+", "-", text).strip("-")
    return (text[:limit].rstrip("-") or "untitled")


def short_hash(normalized_url: str) -> str:
    return hashlib.sha256(normalized_url.encode("utf-8")).hexdigest()[:8]


def article_uid(slug: str, iso_ts: str, normalized_url: str) -> str:
    return f"{slug}:{date_part(iso_ts)}:{short_hash(normalized_url)}"


def article_rel_path(slug: str, iso_ts: str, title: str, normalized_url: str) -> str:
    month = iso_ts[:7]
    fname = f"{date_part(iso_ts)}-{slugify_title(title)}-{short_hash(normalized_url)}.md"
    return f"accounts/{slug}/articles/{month}/{fname}"


def viewpoint_rel_path(iso_ts: str, title: str, normalized_url: str) -> str:
    month = iso_ts[:7]
    fname = f"{date_part(iso_ts)}-{slugify_title(title)}-{short_hash(normalized_url)}.md"
    return f"analysis/viewpoints/{month}/{fname}"


def clean_text_list(value, field: str, *, required: bool) -> list[str]:
    if value is None:
        if required:
            raise ForecastError(f"{field} 不能为空")
        return []
    if not isinstance(value, list):
        raise ForecastError(f"{field} 必须是列表")
    out = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ForecastError(f"{field} 的每一项必须是非空字符串")
        out.append(" ".join(item.split()))
    if required and not out:
        raise ForecastError(f"{field} 不能为空")
    return out
