"""行情取数层（ledger-spec.md §5.6）。

主源：新浪财经行情 API（不复权日频 OHLCV，datalen 上限 1023）。
首选第二源：东方财富 push2his 历史 K 线（可指定日期区间，补 2018-01-02 起的早期历史）。
备用第二源：腾讯 web.ifzq.gtimg.cn 历史 K 线（东财限流降级时启用，补早期历史）。

只负责取数、精度归一、交叉验证与缓存落盘；不碰账本、不改状态、不做判定。
"""

from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .utils import ForecastError

SHANGHAI = ZoneInfo("Asia/Shanghai")

SINA_URL = "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
EASTMONEY_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
TENCENT_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
TENCENT_COUNT = 2000  # 实测上限；3000 返回 param error
EASTMONEY_FIELDS = "f1,f2,f3"
EASTMONEY_FIELDS2 = "f51,f52,f53,f54,f55,f56,f57"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# subject → (新浪代码, 东财 secid)；代码表照录参考仓库 202649.md:538 并逐一实测
SUBJECT_CODES: dict[str, tuple[str, str]] = {
    "上证指数": ("sh000001", "1.000001"),
    "深证成指": ("sz399001", "0.399001"),
    "创业板": ("sz399006", "0.399006"),
    "科创50": ("sh000688", "1.000688"),
    "科创综指": ("sh000680", "1.000680"),
}
CODES: dict[str, tuple[str, str]] = {
    code: (subject, secid) for subject, (code, secid) in SUBJECT_CODES.items()
}

PRICE_TOLERANCE = 0.01  # 归一后容差 ≤0.01 点（§5.6）
SINA_DATALEN = 1023     # >1023 接口返回 null
EASTMONEY_BEG = "20180101"
EASTMONEY_RETRIES = 3


def now_iso() -> str:
    return datetime.now(SHANGHAI).isoformat(timespec="seconds")


def normalize_price(value: Any) -> float:
    """四舍五入到 2 位；交叉验证与合并序列统一走这里。"""
    return round(float(value), 2)


def prices_agree(a: Any, b: Any, tolerance: float = PRICE_TOLERANCE) -> bool:
    return abs(normalize_price(a) - normalize_price(b)) <= tolerance + 1e-9


def _http_json(url: str, *, referer: str | None = None, retries: int = 1) -> Any:
    last: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Referer": referer} if referer else {})})
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - 网络异常统一退避重试
            last = exc
            if attempt + 1 < retries:
                time.sleep(0.8 * (attempt + 1))
    raise ForecastError(f"行情接口请求失败：{url.split('?')[0]}（{last}）")


def _sina_rows(payload: Any, code: str) -> list[dict]:
    if not isinstance(payload, list) or not payload:
        raise ForecastError(f"新浪 {code} 返回为空或格式异常")
    out = []
    for item in payload:
        try:
            out.append({
                "day": str(item["day"]),
                "open": normalize_price(item["open"]),
                "high": normalize_price(item["high"]),
                "low": normalize_price(item["low"]),
                "close": normalize_price(item["close"]),
                "volume": int(float(item["volume"])),  # 新浪单位：股
            })
        except (KeyError, TypeError, ValueError) as exc:
            raise ForecastError(f"新浪 {code} 数据行字段异常：{exc}") from exc
    out.sort(key=lambda r: r["day"])
    return out


def _eastmoney_rows(payload: Any, secid: str) -> list[dict]:
    data = payload.get("data") if isinstance(payload, dict) else None
    klines = (data or {}).get("klines") if isinstance(data, dict) else None
    if not isinstance(klines, list) or not klines:
        raise ForecastError(f"东财 {secid} 返回为空或格式异常")
    out = []
    for line in klines:
        parts = str(line).split(",")
        if len(parts) < 7:
            raise ForecastError(f"东财 {secid} 数据行字段不足：{line}")
        try:
            out.append({
                "day": parts[0],
                "open": normalize_price(parts[1]),
                "close": normalize_price(parts[2]),  # f53 = 收盘
                "high": normalize_price(parts[3]),
                "low": normalize_price(parts[4]),
                "volume": int(float(parts[5])) * 100,  # 东财单位：手 → 股
            })
        except (TypeError, ValueError) as exc:
            raise ForecastError(f"东财 {secid} 数据行数值异常：{exc}") from exc
    out.sort(key=lambda r: r["day"])
    return out


def fetch_sina(code: str, datalen: int = SINA_DATALEN) -> list[dict]:
    url = f"{SINA_URL}?symbol={code}&scale=240&ma=no&datalen={datalen}"
    return _sina_rows(_http_json(url), code)


def fetch_eastmoney(code: str, secid: str, *, beg: str = EASTMONEY_BEG, end: str | None = None) -> list[dict]:
    end = end or datetime.now(SHANGHAI).strftime("%Y%m%d")
    url = (
        f"{EASTMONEY_URL}?secid={secid}&klt=101&fqt=0&beg={beg}&end={end}"
        f"&fields1={EASTMONEY_FIELDS}&fields2={EASTMONEY_FIELDS2}"
    )
    return _eastmoney_rows(
        _http_json(url, referer="https://quote.eastmoney.com/", retries=EASTMONEY_RETRIES), secid
    )


def _tencent_rows(payload: Any, code: str) -> list[dict]:
    """腾讯 qfq 参数对指数返回 day 字段（不复权），实测与新浪 OHLC 一致。"""
    data = payload.get("data") if isinstance(payload, dict) else None
    box = (data or {}).get(code) if isinstance(data, dict) else None
    klines = (box or {}).get("day") or (box or {}).get("qfqday") if isinstance(box, dict) else None
    if not isinstance(klines, list) or not klines:
        raise ForecastError(f"腾讯 {code} 返回为空或格式异常")
    out = []
    for line in klines:
        if not isinstance(line, list) or len(line) < 6:
            raise ForecastError(f"腾讯 {code} 数据行字段不足：{line}")
        try:
            out.append({
                "day": str(line[0]),                 # 日期
                "open": normalize_price(line[1]),    # 开
                "close": normalize_price(line[2]),   # 收
                "high": normalize_price(line[3]),    # 高
                "low": normalize_price(line[4]),     # 低
                "volume": int(float(line[5])) * 100,  # 腾讯单位：手 → 股
            })
        except (TypeError, ValueError) as exc:
            raise ForecastError(f"腾讯 {code} 数据行数值异常：{exc}") from exc
    out.sort(key=lambda r: r["day"])
    return out


def fetch_tencent(code: str, count: int = TENCENT_COUNT) -> list[dict]:
    url = f"{TENCENT_URL}?param={code},day,,,{count},qfq"
    return _tencent_rows(_http_json(url, retries=EASTMONEY_RETRIES), code)


def cross_check(sina: list[dict], eastmoney: list[dict]) -> dict:
    """精度归一后逐日比对收盘价，返回重叠日数与不一致日列表。"""
    em = {r["day"]: r["close"] for r in eastmoney}
    sm = {r["day"]: r["close"] for r in sina}
    common = sorted(set(em) & set(sm))
    mismatches = [d for d in common if not prices_agree(sm[d], em[d])]
    return {
        "overlap_days": len(common),
        "mismatches": mismatches,
        "mismatch_count": len(mismatches),
        "tolerance": PRICE_TOLERANCE,
        "normalization": "round(x, 2)",
    }


def build_series(sina: list[dict], secondary: list[dict] | None, secondary_name: str = "eastmoney") -> dict:
    """重叠段以主源新浪为准，第二源（东财或腾讯）只补新浪未覆盖的早期段。"""
    sina_first = sina[0]["day"] if sina else "9999-12-31"
    early = [dict(r, src=secondary_name) for r in (secondary or []) if r["day"] < sina_first]
    main = [dict(r, src="sina") for r in sina]
    rows = early + main
    days = [r["day"] for r in rows]
    if days != sorted(days) or len(days) != len(set(days)):
        raise ForecastError("合并后的行情序列日期不递增或存在重复")
    segments = []
    if early:
        segments.append({"source": secondary_name, "from": early[0]["day"], "to": early[-1]["day"], "count": len(early)})
    if main:
        segments.append({"source": "sina", "from": main[0]["day"], "to": main[-1]["day"], "count": len(main)})
    return {"rows": rows, "segments": segments}


def quotes_dir(root: Path) -> Path:
    return root / "data" / "quotes"


def series_path(root: Path, code: str) -> Path:
    return quotes_dir(root) / f"{code}.json"


def manifest_path(root: Path) -> Path:
    return quotes_dir(root) / "manifest.json"


def load_series(root: Path, code: str) -> dict | None:
    path = series_path(root, code)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        raise ForecastError(f"行情缓存格式异常：{path}")
    return data


def secondary_label(series: dict) -> str:
    """实际生效的第二源接口标识，供 verification.source 复现。"""
    m = series.get("meta", {})
    name = m.get("secondary_source")
    if name == "tencent":
        return f"腾讯 {TENCENT_URL}?param={series['code']},day,,,{TENCENT_COUNT},qfq（day 字段不复权）"
    return f"东财 {EASTMONEY_URL}?secid={m.get('secid')}&klt=101&fqt=0"


def source_label(series: dict) -> str:
    """供 verification.source 复现的两源标识。"""
    m = series.get("meta", {})
    return (
        f"新浪 {SINA_URL}?symbol={series['code']}&scale=240&ma=no&datalen={SINA_DATALEN}"
        f" + {secondary_label(series)}"
        f"；数据截止 {m.get('last_day')}；不复权；收盘价 round(x,2) 归一、容差 {PRICE_TOLERANCE} 点"
        f"；缓存 {m.get('snapshot')}；第二源状态 {m.get('secondary_status')}"
    )


def fetch_quotes(root: Path, *, codes: list[str] | None = None) -> dict:
    """取数 + 交叉验证 + 写 data/quotes/ 缓存；返回汇总，不碰账本。"""
    codes = codes or list(CODES)
    for code in codes:
        if code not in CODES:
            raise ForecastError(f"未知指数代码：{code}")
    directory = quotes_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    fetched_at = now_iso()
    snapshot = fetched_at.replace(":", "").replace("-", "").replace("+", "p")
    summaries = []
    for code in codes:
        subject, secid = CODES[code]
        sina = fetch_sina(code)  # 主源失败即整体失败，不降级
        existing = load_series(root, code)
        secondary = None
        secondary_name = None
        secondary_status = ""
        try:
            secondary = fetch_eastmoney(code, secid)
            secondary_name = "eastmoney"
            secondary_status = "ok: eastmoney"
        except ForecastError as em_exc:
            try:
                secondary = fetch_tencent(code)
                secondary_name = "tencent"
                secondary_status = f"fallback: tencent（东财降级：{em_exc}）"
            except ForecastError as tx_exc:
                secondary_status = f"degraded: 东财与腾讯均失败（{em_exc}；{tx_exc}）"
                # 全失败：保留已有缓存里的第二源早期段，不覆盖成新浪单源
                if existing:
                    old_name = existing.get("meta", {}).get("secondary_source")
                    secondary = [r for r in existing["rows"] if r.get("src") in ("eastmoney", "tencent")]
                    secondary_name = old_name if old_name in ("eastmoney", "tencent") else "eastmoney"
        check = cross_check(sina, secondary or [])
        built = build_series(sina, secondary, secondary_name or "eastmoney")
        last_day = built["rows"][-1]["day"] if built["rows"] else None
        series = {
            "code": code,
            "subject": subject,
            "timezone": "Asia/Shanghai",
            "adjust": "不复权",
            "fetched_at": fetched_at,
            "meta": {
                "secid": secid,
                "snapshot": snapshot,
                "first_day": built["rows"][0]["day"] if built["rows"] else None,
                "last_day": last_day,
                "secondary_source": secondary_name,
                "secondary_status": secondary_status,
            },
            "segments": built["segments"],
            "cross_check": check,
            "rows": built["rows"],
        }
        (series_path(root, code)).write_text(
            json.dumps(series, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        summaries.append({
            "code": code, "subject": subject, "count": len(built["rows"]),
            "range": [series["meta"]["first_day"], last_day],
            "overlap_days": check["overlap_days"], "mismatch_count": check["mismatch_count"],
            "secondary_source": secondary_name, "secondary_status": secondary_status,
        })
    manifest = {
        "schema_version": 1,
        "fetched_at": fetched_at,
        "snapshot": snapshot,
        "spec": "docs/ledger-spec.md §5.6",
        "primary_source": SINA_URL,
        "secondary_source": EASTMONEY_URL,
        "secondary_fallback": TENCENT_URL,
        "fallback_rule": "东财请求失败/限流 → 腾讯历史K线；两者均失败 → 保留已有缓存第二源早期段并标 degraded",
        "adjust": "不复权",
        "timezone": "Asia/Shanghai",
        "normalization": "round(x, 2)",
        "tolerance": PRICE_TOLERANCE,
        "codes": codes,
        "series": summaries,
    }
    manifest_path(root).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return manifest


def window_rows(series: dict, from_date: str, to_date: str) -> dict:
    """按 §5.1/§5.2 构造取数窗口：from 前一交易日 ~ to 后 1 交易日。

    交易日历由序列本身的交易日定义，不用自然日推算；返回 base/end/rows 与顺延说明。
    """
    rows = series["rows"]
    days = [r["day"] for r in rows]
    if from_date > to_date:
        raise ForecastError(f"window 不合法：{from_date} > {to_date}")
    base_idx = None
    for i, d in enumerate(days):
        if d < from_date:
            base_idx = i
        else:
            break
    if base_idx is None:
        raise ForecastError(f"取数窗口数据缺失：{from_date} 之前无交易日（序列起点 {days[0]}）")
    end_idx = None
    for i in range(base_idx + 1, len(days)):
        if days[i] >= to_date:
            end_idx = i
            break
    if end_idx is None:
        raise ForecastError(f"取数窗口数据缺失：{to_date} 之后无交易日（序列终点 {days[-1]}）")
    postponed = days[end_idx] if days[end_idx] > to_date else None
    after_idx = end_idx + 1
    if after_idx >= len(days):
        raise ForecastError(f"取数窗口数据缺失：{days[end_idx]} 之后无第 1 个交易日")
    return {
        "base_day": days[base_idx],
        "end_day": days[end_idx],
        "after_day": days[after_idx],
        "postponed": postponed,
        "rows": rows[base_idx:after_idx + 1],
        "window_rows": rows[base_idx + 1:end_idx + 1],
    }
