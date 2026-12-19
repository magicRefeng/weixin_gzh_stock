# inbox 暂存区

采集到的原文放 `inbox/bandzhimen/<任意文件名>.md`；观点分析放 `inbox/bandzhimen/<任意文件名>.viewpoint.md`。两者经 `ingest` 入库后可用 `--cleanup` 清理（只删除 `inbox/` 内的暂存文件）。

## 原文 front matter 最小格式

```yaml
---
schema_version: 1
account: bandzhimen
title: "文章原始标题"
source_url: "https://mp.weixin.qq.com/s/xxxx"
published_at: "2026-12-19T08:00:00+08:00"
author: "波段之门"        # 可选
---
正文 Markdown……
```

## 观点分析 front matter 最小格式

```yaml
---
schema_version: 1
summary: "一句完整的核心判断"
key_points:
- 要点一
viewpoints:
- subject: 上证指数
  direction: 调整
  statement: 上证指数将在 1 月 16 日前后结束本次调整
  evidence: 原文「根据我们的周期，是周五……」
  target: null
  window: {from: '2026-01-16', to: '2026-01-19'}
  hedge: "考虑到一天的误差"
  confidence: medium
  note: "周五 1/16 为主判，误差一天扩展到下周一 1/19"
open_questions:
- 待验证问题
---
## 文章速览
## 核心判断与依据
## 局限与待验证
```

字段口径见 `docs/ledger-spec.md`。`target` / `window` 原文没给就写 `null`，**不得推算**；`statement` 与 `evidence` 必须来自原文。
