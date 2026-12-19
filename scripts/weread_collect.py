#!/usr/bin/env python3
"""微信读书公众号补充采集器（增量、只写 inbox、不接触密钥库）。

它把微信读书当成一个"最新文章发现器"：读取目标公众号最新一篇（或前 N 篇）
文章的元信息与正文，还原成微信原文直链，规范化去重后写入 inbox/<slug>/，
再由 scripts/repo.py ingest 走正常归档/分析流程。

安全与边界（重要）：
- Cookie 只从环境变量 WEREAD_COOKIE（或 WEREAD_COOKIE_FILE 指向的仓库外文件）
  读取，绝不写入仓库、日志或报告；脚本任何输出都不会打印 Cookie。
- 默认采集前调用 /web/login/renewal 续期；文件来源且续期成功时原子写回（600），
  环境变量来源只在本次进程内使用新值，不落盘。
- 本脚本不编造正文/标题/时间：拿不到完整正文或发布时间就跳过该篇并记录原因。
- 命中风控/登录错误码（-2010/-2012/-2041/-2042/-2014）立即停止，不重试、不绕过。
- 严格限频；只做增量（已归档 source_url 不再写）。

依赖：仅标准库 + 仓库内 fxlib.utils（PyYAML）。

用法：
    WEREAD_COOKIE='wr_vid=...; wr_skey=...; wr_rt=...' \
      python3 scripts/weread_collect.py --slug jiagoux --max 2 [--dry-run]

    python3 scripts/weread_collect.py --slug jiagoux --book-id MP_WXS_12345 --max 1
    python3 scripts/weread_collect.py --self-test
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from fxlib.utils import (  # noqa: E402
    SHANGHAI,
    normalize_url,
    render_markdown,
    slugify_title,
    split_front_matter,
)


def now_iso() -> str:
    return datetime.now(SHANGHAI).replace(microsecond=0).isoformat()

BASE = "https://weread.qq.com"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://weread.qq.com/",
}

RENEW_PATH = "/web/login/renewal"
RENEW_PAYLOAD = {"rq": "%2Fweb%2Fbook%2Fread", "ql": False}

# 风控 / 登录态错误码：命中即停，不重试
AUTH_ERRORS = {
    -2010: "未登录或会话未建立",
    -2012: "登录超时，Cookie 已过期",
    -2041: "认证或风控拦截",
    -2042: "公众号未被微信读书收录",
    -2014: "人机校验（滑块）未通过",
}

# renewal 在会话过期后会返回 -12013，同时下发新的 wr_skey/wr_rt；
# 网页版在非购买页将其视为续期成功，不能按普通错误码中止。
RENEWAL_SUCCESS_CODES = {-12013}

# 已知公众号 __biz（仅用于 --slug 自动推导 bookId；未知号请显式传 --biz/--book-id）
KNOWN_BIZ: dict[str, str] = {
    "bandzhimen": "MzUwOTk4NzYyNg==",  # 波段之门；base64 → 3509987626 → MP_WXS_3509987626
}
# __biz 核实依据（2026-12-19）：西瓜数据多期财经原创榜该号 logo 文件名 MzUwOTk4NzYyNg==.jpg，
# 与微信读书 /api/mp/cover?bookId=MP_WXS_3509987626 返回的 name「波段之门」及 reviewId 前缀
# MP_WXS_3509987626_ 双向确认。gh_af03b68c227a 是微信号，不是 __biz。

MIN_BODY_CHARS = 120


class CollectError(RuntimeError):
    """采集过程可预期的失败（认证/风控/网络/解析）。"""


class AuthError(CollectError):
    """命中登录态或风控错误码。"""


# ---------- 纯函数：可被单元测试直接覆盖 ----------

def biz_to_book_id(biz: str) -> str:
    """把公众号 __biz（base64）解码成微信读书 bookId：MP_WXS_<数字>。"""
    raw = (biz or "").strip()
    if not raw:
        raise CollectError("__biz 为空")
    padded = raw + "=" * (-len(raw) % 4)
    try:
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except Exception as exc:  # noqa: BLE001
        raise CollectError(f"__biz 解码失败：{exc}") from exc
    if not re.fullmatch(r"\d{5,20}", decoded):
        raise CollectError(f"__biz 解码结果不是预期数字标识：{decoded!r}")
    return f"MP_WXS_{decoded}"


def review_id_to_mp_url(book_id: str, review_id: str, original_id: str | None = None) -> str:
    """由 reviewId 还原微信原文直链；微信读书把原文 token 的 '_' 写成了 '~'。"""
    prefix = book_id.rstrip("_") + "_"
    token = ""
    if review_id and review_id.startswith(prefix):
        token = review_id[len(prefix):]
    if not token and original_id:
        token = str(original_id)
    if not token:
        raise CollectError(f"reviewId {review_id!r} 无法还原 token（bookId={book_id!r}）")
    token = token.replace("~", "_")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise CollectError(f"还原出的原文 token 含非法字符：{token!r}")
    return f"https://mp.weixin.qq.com/s/{token}"


def iter_dicts(obj: Any) -> Iterable[dict[str, Any]]:
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from iter_dicts(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from iter_dicts(item)


def iter_strings(obj: Any) -> Iterable[str]:
    if isinstance(obj, dict):
        for value in obj.values():
            yield from iter_strings(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from iter_strings(item)
    elif isinstance(obj, str):
        yield obj


def api_payload(text: str) -> dict[str, Any]:
    """解析接口 JSON，返回 dict；非 JSON 返回空 dict。"""
    try:
        data = json.loads(text)
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def api_error_code(data: dict[str, Any]) -> int | None:
    """提取微信读书响应中的错误码；没有错误码返回 None。"""
    for key in ("errCode", "errcode", "errcodeNo", "statusCode", "code"):
        value = data.get(key)
        if isinstance(value, int):
            return value
        if isinstance(value, str) and re.fullmatch(r"-?\d+", value):
            return int(value)
    return None


def check_api_error(data: dict[str, Any]) -> None:
    """检查 errCode/errcode/statusCode；命中即抛 AuthError。"""
    code = api_error_code(data)
    if code in AUTH_ERRORS:
        raise AuthError(f"微信读书返回 {code}：{AUTH_ERRORS[code]}")
    if code is not None and code != 0 and code not in (200,):
        raise CollectError(f"微信读书返回错误码 {code}")


def find_review(data: dict[str, Any]) -> dict[str, Any]:
    """从 cover/list 响应中递归找到第一个含 reviewId 的文章节点。"""
    for node in iter_dicts(data):
        if isinstance(node.get("reviewId"), str) and node.get("reviewId"):
            return node
    return {}


def extract_published_from_html(html: str) -> str:
    """从微信文章页 HTML 的 var ct 提取发布时间。"""
    match = re.search(r"\bvar\s+ct\s*=\s*['\"]?(\d{9,13})", html)
    return normalize_ts(match.group(1)) if match else ""


def normalize_ts(value: Any) -> str:
    """Unix 秒/毫秒 → 带 +08:00 的 ISO 字符串；无法解析返回空串。"""
    if isinstance(value, bool) or value in (None, ""):
        return ""
    try:
        ts = float(value)
    except (TypeError, ValueError):
        return ""
    if ts > 1_000_000_000_000:  # 毫秒
        ts /= 1000.0
    if ts < 1_000_000_000:  # 明显不是有效的发布时间戳
        return ""
    try:
        return datetime.fromtimestamp(ts, tz=SHANGHAI).replace(microsecond=0).isoformat()
    except (OverflowError, OSError, ValueError):
        return ""


def extract_div(fragment: str, div_id: str) -> str:
    """按 div id 提取内容（支持嵌套 div）。"""
    match = re.search(r'<div[^>]*\bid=["\']' + re.escape(div_id) + r'["\'][^>]*>', fragment, re.I)
    if not match:
        return ""
    start = match.end()
    depth = 1
    for tag in re.finditer(r"<div\b[^>]*>|</div>", fragment[start:], re.I):
        depth += 1 if tag.group(0).lower().startswith("<div") else -1
        if depth == 0:
            return fragment[start:start + tag.start()]
    return ""


class _MarkdownParser(HTMLParser):
    """把正文 HTML 片段转成 Markdown（只保留结构与文本，图片留链接）。"""

    def __init__(self) -> None:
        super().__init__()
        self.out: list[str] = []
        self.skip = 0
        self.href: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        if tag in ("script", "style", "svg"):
            self.skip += 1
        elif tag in ("p", "div", "section", "article", "ul", "ol"):
            self.out.append("\n\n")
        elif tag == "br":
            self.out.append("\n")
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "blockquote":
            self.out.append("\n> ")
        elif tag == "pre":
            self.out.append("\n```\n")
        elif tag == "img":
            src = a.get("data-src") or a.get("src") or ""
            alt = a.get("alt") or "图片"
            if src and not src.startswith("data:"):
                self.out.append(f"\n![{alt}]({src})\n")
        elif tag == "a":
            href = a.get("href") or ""
            if href and not href.startswith("javascript"):
                self.href = href
                self.out.append("[")
        elif tag in ("strong", "b"):
            self.out.append("**")
        elif tag == "code":
            self.out.append("`")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "svg"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("p", "div", "section", "article", "ul", "ol"):
            self.out.append("\n\n")
        elif tag == "pre":
            self.out.append("\n```\n")
        elif tag == "a" and self.href:
            self.out.append(f"]({self.href})")
            self.href = None
        elif tag in ("strong", "b"):
            self.out.append("**")
        elif tag == "code":
            self.out.append("`")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.out.append(data)


def html_to_markdown(html: str) -> str:
    """从接口返回内容中取正文并转 Markdown。返回空串表示未取得正文。"""
    # 接口可能直接返回 HTML，也可能返回 JSON（正文在某个字符串字段里）
    candidate = html
    try:
        parsed = json.loads(html)
        strings = [s for s in iter_strings(parsed) if "js_content" in s or "rich_media_content" in s]
        if strings:
            candidate = max(strings, key=len)
    except Exception:  # noqa: BLE001
        pass

    fragment = extract_div(candidate, "js_content")
    if not fragment:
        for alt in ("rich_media_content", "js_article", "content"):
            fragment = extract_div(candidate, alt)
            if fragment:
                break
    if not fragment:
        return ""

    parser = _MarkdownParser()
    try:
        parser.feed(fragment)
        parser.close()
    except Exception:  # noqa: BLE001
        return ""
    text = "".join(parser.out)
    text = text.replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------- 网络与流程 ----------

def load_cookie(cookie_env: str, file_env: str) -> str:
    cookie = os.environ.get(cookie_env, "").strip()
    if not cookie:
        path = os.environ.get(file_env, "").strip()
        if path:
            p = Path(path).expanduser()
            if p.is_file():
                cookie = p.read_text(encoding="utf-8").strip()
    if not cookie:
        raise AuthError(
            f"未取得微信读书 Cookie：请设置 {cookie_env} 或 {file_env}（后者指向仓库外文件）"
        )
    if "wr_vid=" not in cookie:
        raise AuthError("Cookie 缺少 wr_vid，疑似无效；请从已登录的 weread.qq.com 重新复制")
    return cookie


def resolve_cookie_file(cookie_env: str, file_env: str) -> Path | None:
    """返回实际被读取的仓库外 Cookie 文件；环境变量优先时不改写文件。"""
    if os.environ.get(cookie_env, "").strip():
        return None
    raw = os.environ.get(file_env, "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    return path if path.is_file() else None


def parse_cookie_header(cookie: str) -> dict[str, str]:
    """把 Cookie 请求头解析为有序字典；值中的等号原样保留。"""
    parsed: dict[str, str] = {}
    for part in cookie.split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name:
            parsed[name] = value.strip()
    return parsed


def format_cookie_header(cookies: dict[str, str]) -> str:
    return "; ".join(f"{name}={value}" for name, value in cookies.items())


def merge_set_cookie(cookie: str, set_cookie_headers: Iterable[str]) -> tuple[str, list[str]]:
    """合并服务端 Set-Cookie；忽略删除项，返回新请求头与被更新的字段名。"""
    cookies = parse_cookie_header(cookie)
    updated: list[str] = []
    for header in set_cookie_headers:
        if not header:
            continue
        jar = SimpleCookie()
        try:
            jar.load(header)
        except Exception:  # noqa: BLE001 - 单条畸形 Cookie 不影响其他字段
            continue
        for name, morsel in jar.items():
            value = (morsel.value or "").strip()
            max_age = (morsel["max-age"] or "").strip()
            if not value or max_age == "0":
                continue
            if cookies.get(name) != value:
                cookies[name] = value
                if name not in updated:
                    updated.append(name)
    return format_cookie_header(cookies), updated


def persist_cookie_file(path: Path, cookie: str) -> None:
    """原子更新仓库外 Cookie 文件，权限固定为 600；不记录内容。"""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp_name = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", delete=False,
        ) as handle:
            tmp_name = handle.name
            os.chmod(tmp_name, 0o600)
            handle.write(cookie.strip() + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
        os.chmod(path, 0o600)
    finally:
        if tmp_name and os.path.exists(tmp_name):
            os.unlink(tmp_name)


def renew_cookie(cookie: str, timeout: int = 25) -> tuple[str, dict[str, Any]]:
    """调用 renewal；succ=1 或 -12013 且收到新 wr_skey 时返回新 Cookie。"""
    payload = json.dumps(RENEW_PAYLOAD, separators=(",", ":")).encode("utf-8")
    headers = {
        **HEADERS,
        "Origin": BASE,
        "Referer": BASE + "/",
        "Content-Type": "application/json;charset=UTF-8",
        "Cookie": cookie,
    }
    request = urllib.request.Request(BASE + RENEW_PATH, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            set_cookie_headers = response.headers.get_all("Set-Cookie", []) or []
            ticket_present = bool(response.headers.get("x-wr-ticket"))
            wrpa_present = bool(response.headers.get("x-wrpa-0"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise AuthError(f"会话续期 HTTP {exc.code}：登录态失效或被拒绝") from exc
        raise CollectError(f"会话续期 HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise CollectError(f"会话续期网络请求失败：{exc.reason}") from exc

    data = api_payload(raw)
    if not data:
        raise CollectError("会话续期返回非 JSON 响应")
    renew_code = api_error_code(data)
    if renew_code not in RENEWAL_SUCCESS_CODES:
        check_api_error(data)
    renewed = (
        data.get("succ") in (1, "1", True)
        or renew_code in RENEWAL_SUCCESS_CODES
    )
    if not renewed:
        raise AuthError("会话续期未返回 succ=1 或可接受的 -12013，保留原 Cookie")

    refreshed, updated = merge_set_cookie(cookie, set_cookie_headers)
    before = parse_cookie_header(cookie)
    after = parse_cookie_header(refreshed)
    if "wr_skey" not in updated or not after.get("wr_skey"):
        raise AuthError("会话续期响应没有新的 wr_skey，保留原 Cookie")
    if after.get("wr_vid") != before.get("wr_vid"):
        raise AuthError("会话续期后 wr_vid 发生变化，保留原 Cookie")

    return refreshed, {
        "attempted": True,
        "renewed": True,
        "renewal_code": renew_code,
        "updated_cookies": updated,
        "wr_skey_changed": after.get("wr_skey") != before.get("wr_skey"),
        "ticket_present": ticket_present,
        "wrpa_present": wrpa_present,
        "persisted": False,
    }


def http_get(path: str, params: dict[str, str], cookie: str, timeout: int = 25) -> str:
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={**HEADERS, "Cookie": cookie})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise AuthError(f"HTTP {exc.code}：登录态失效或被拒绝") from exc
        raise CollectError(f"HTTP {exc.code}：{path}") from exc
    except urllib.error.URLError as exc:
        raise CollectError(f"网络请求失败：{exc.reason}") from exc


def archived_urls(root: Path, slug: str) -> set[str]:
    """收集已归档/已暂存的规范化 source_url，用于增量去重。"""
    seen: set[str] = set()
    paths = list((root / "accounts" / slug / "articles").rglob("*.md"))
    paths += [p for p in (root / "inbox" / slug).glob("*.md") if not p.name.endswith(".analysis.md")]
    for path in paths:
        try:
            front, _ = split_front_matter(path.read_text(encoding="utf-8"), source=str(path))
            url = front.get("source_url")
            if isinstance(url, str) and url.strip():
                seen.add(normalize_url(url))
        except Exception:  # noqa: BLE001
            continue
    return seen


def fetch_candidates(cookie: str, book_id: str, use_list: bool, max_items: int,
                     interval: float) -> tuple[list[dict[str, Any]], str]:
    """返回 (候选文章列表, 使用的路径 cover/list)。命中风控抛 AuthError。"""
    if use_list:
        raw = http_get("/web/mp/articles", {"bookId": book_id, "offset": "0"}, cookie)
        data = api_payload(raw)
        try:
            check_api_error(data)
        except CollectError:
            # 列表接口不可用（常见 -2041）→ 回退 cover
            raw = http_get("/api/mp/cover", {"bookId": book_id}, cookie)
            data = api_payload(raw)
            check_api_error(data)
            path = "cover(列表回退)"
        else:
            path = "list"
        reviews = [node for node in iter_dicts(data) if isinstance(node.get("reviewId"), str) and node["reviewId"]]
        candidates = reviews[:max_items]
    else:
        raw = http_get("/api/mp/cover", {"bookId": book_id}, cookie)
        data = api_payload(raw)
        check_api_error(data)
        path = "cover"
        review = find_review(data)
        candidates = [review] if review else []
    time.sleep(interval)
    return candidates, path


def collect_one(root: Path, slug: str, book_id: str, cookie: str, *, max_items: int,
                use_list: bool, interval: float, dry_run: bool) -> dict[str, Any]:
    result: dict[str, Any] = {"slug": slug, "book_id": book_id, "path": "", "new": 0,
                              "skipped": [], "written": [], "error": None}
    seen = archived_urls(root, slug)
    candidates, path = fetch_candidates(cookie, book_id, use_list, max_items, interval)
    result["path"] = path

    for review in candidates:
        review_id = review.get("reviewId", "")
        mp_info = review.get("mpInfo") or {}
        if not isinstance(mp_info, dict):
            mp_info = {}
        title = str(mp_info.get("title") or review.get("title") or "").strip()
        original_id = mp_info.get("originalId")
        try:
            mp_url = review_id_to_mp_url(book_id, review_id, original_id)
            normalized = normalize_url(mp_url)
        except CollectError as exc:
            result["skipped"].append({"reviewId": review_id, "reason": str(exc)})
            continue

        if normalized in seen:
            result["skipped"].append({"title": title, "reason": "已归档", "url": normalized})
            continue

        # cover 接口通常不带时间；先取正文 HTML，再从 var ct 兜底解析。
        raw_html = http_get("/web/mp/content", {"reviewId": review_id}, cookie)
        payload = api_payload(raw_html)
        if payload:
            check_api_error(payload)
        published = normalize_ts(review.get("createTime") or mp_info.get("time"))
        if not published:
            published = extract_published_from_html(raw_html)
        if not published:
            result["skipped"].append({"title": title, "reason": "缺少有效发布时间", "url": normalized})
            continue
        body = html_to_markdown(raw_html)
        if len(body) < MIN_BODY_CHARS:
            result["skipped"].append({
                "title": title, "url": normalized,
                "reason": f"正文过短（{len(body)} 字）或未取得 #js_content，疑似需验证/仅摘要",
            })
            time.sleep(interval)
            continue
        if not title:
            result["skipped"].append({"title": "", "reason": "缺少标题", "url": normalized})
            time.sleep(interval)
            continue

        digest = str(mp_info.get("digest") or mp_info.get("brief") or "").strip()
        front = {
            "schema_version": 1,
            "account": slug,
            "title": title,
            "source_url": normalized,
            "source_kind": "wechat",
            "published_at": published,
            "author": "",
            "digest": digest,
            "collected_at": now_iso(),
            "repost_of": None,
        }
        out_dir = root / "inbox" / slug
        stem = f"weread-{published[:10]}-{slugify_title(title, 28)}-{slugify_title(review_id[-12:], 12)}"
        out_path = out_dir / f"{stem}.md"
        if not dry_run:
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path.write_text(render_markdown(front, body) + "\n", encoding="utf-8")
            seen.add(normalized)
        result["new"] += 1
        result["written"].append({"title": title, "url": normalized, "chars": len(body),
                                  "file": str(out_path.relative_to(root)) if not dry_run else "(dry-run)"})
        time.sleep(interval)

    return result


def resolve_book_id(slug: str, biz: str | None, book_id: str | None) -> str:
    if book_id:
        value = book_id.strip()
        if not value.startswith("MP_WXS_"):
            raise CollectError(f"--book-id 应以 MP_WXS_ 开头：{value!r}")
        return value
    if biz:
        return biz_to_book_id(biz)
    known = KNOWN_BIZ.get(slug)
    if known:
        return biz_to_book_id(known)
    raise CollectError(f"未知公众号 {slug!r} 的 __biz，请显式传 --biz 或 --book-id")


def self_test() -> None:
    assert biz_to_book_id("MzAwNjQwNzU2NQ==") == "MP_WXS_3006407565"
    assert biz_to_book_id("Mzg3NjgyODE2MQ==") == "MP_WXS_3876828161"
    assert review_id_to_mp_url(
        "MP_WXS_3006407565", "MP_WXS_3006407565_abcDEF123456"
    ) == "https://mp.weixin.qq.com/s/abcDEF123456"
    assert review_id_to_mp_url(
        "MP_WXS_3006407565", "MP_WXS_3006407565_abc~DEF123456"
    ) == "https://mp.weixin.qq.com/s/abc_DEF123456"
    # reviewId 不带 bookId 前缀时回退到 originalId
    assert review_id_to_mp_url(
        "MP_WXS_3006407565", "OTHER_PREFIX_x", "other~Token_1"
    ) == "https://mp.weixin.qq.com/s/other_Token_1"
    assert normalize_ts(1732079400).startswith("2024-11-")
    assert normalize_ts(1732079400000) == normalize_ts(1732079400)
    assert normalize_ts("not-a-time") == ""
    html = '<html><div id="js_content"><p>第一段正文内容</p><p>第二段正文内容</p></div></html>'
    md = html_to_markdown(html)
    assert "第一段正文内容" in md and "第二段正文内容" in md, md
    wrapped = json.dumps({"data": {"content": html}})
    assert "第一段正文内容" in html_to_markdown(wrapped)
    for code in AUTH_ERRORS:
        try:
            check_api_error({"errCode": code})
        except AuthError:
            pass
        else:
            raise AssertionError(f"错误码 {code} 应触发 AuthError")
    original = "wr_vid=123; wr_skey=old; wr_rt=refresh%3Dvalue"
    merged, updated = merge_set_cookie(original, ["wr_skey=new; Path=/; HttpOnly"])
    assert updated == ["wr_skey"], updated
    assert parse_cookie_header(merged) == {
        "wr_vid": "123", "wr_skey": "new", "wr_rt": "refresh%3Dvalue",
    }
    print("weread_collect self-test: OK")


def main() -> int:
    parser = argparse.ArgumentParser(description="微信读书公众号补充采集器（增量）")
    parser.add_argument("--slug", help="账号 slug（对应 inbox/<slug>/ 与 accounts.md）")
    parser.add_argument("--biz", help="公众号 __biz；缺省时从已知映射按 slug 推导")
    parser.add_argument("--book-id", help="直接指定微信读书 bookId（MP_WXS_...），优先于 --biz")
    parser.add_argument("--max", type=int, default=2, help="每个账号最多写入篇数（默认 2）")
    parser.add_argument("--use-list", action="store_true", help="先试文章列表接口，失败回退 cover")
    parser.add_argument("--interval", type=float, default=2.0, help="请求间隔秒数（默认 2.0）")
    parser.add_argument("--dry-run", action="store_true", help="只报告不写文件")
    parser.add_argument("--cookie-env", default="WEREAD_COOKIE", help="Cookie 环境变量名")
    parser.add_argument("--cookie-file-env", default="WEREAD_COOKIE_FILE", help="Cookie 文件路径环境变量名")
    renew_group = parser.add_mutually_exclusive_group()
    renew_group.add_argument("--renew", dest="renew", action="store_true", help="采集前续期（默认）")
    renew_group.add_argument("--no-renew", dest="renew", action="store_false", help="跳过采集前续期")
    persist_group = parser.add_mutually_exclusive_group()
    persist_group.add_argument("--persist-cookie", dest="persist_cookie", action="store_true",
                               help="续期后写回仓库外 Cookie 文件（默认，文件来源时）")
    persist_group.add_argument("--no-persist-cookie", dest="persist_cookie", action="store_false",
                               help="续期结果只在本次进程内使用")
    parser.set_defaults(renew=True, persist_cookie=True)
    parser.add_argument("--self-test", action="store_true", help="运行内置纯函数自检（无需网络）")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0
    if not args.slug:
        parser.error("缺少 --slug（或使用 --self-test）")

    report: dict[str, Any] = {"dry_run": args.dry_run, "accounts": [], "renewal": {
        "attempted": False, "renewed": False, "persisted": False,
    }}
    try:
        cookie = load_cookie(args.cookie_env, args.cookie_file_env)
        cookie_file = resolve_cookie_file(args.cookie_env, args.cookie_file_env)
        book_id = resolve_book_id(args.slug, args.biz, args.book_id)
        if args.renew:
            report["renewal"]["attempted"] = True
            cookie, renewal = renew_cookie(cookie)
            report["renewal"].update(renewal)
            if cookie_file and args.persist_cookie:
                try:
                    persist_cookie_file(cookie_file, cookie)
                except OSError as exc:
                    raise CollectError(f"续期成功但无法安全写回 Cookie 文件：{exc}") from exc
                report["renewal"]["persisted"] = True
    except AuthError as exc:
        report["fatal"] = str(exc)
        report["fatal_kind"] = "auth_or_risk"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2
    except CollectError as exc:
        report["fatal"] = str(exc)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 3

    try:
        result = collect_one(
            ROOT, args.slug, book_id, cookie,
            max_items=max(1, args.max), use_list=args.use_list,
            interval=max(0.0, args.interval), dry_run=args.dry_run,
        )
        report["accounts"].append(result)
        code = 0
    except AuthError as exc:
        report["fatal"] = str(exc)
        report["fatal_kind"] = "auth_or_risk"
        code = 2
    except CollectError as exc:
        report["fatal"] = str(exc)
        code = 3
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
