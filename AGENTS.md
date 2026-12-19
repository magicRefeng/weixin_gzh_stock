# AGENTS.md

本仓库用于归档「波段之门」公众号的可证伪观点并预留事后检验接口。任何 AI Agent 在此操作时遵循以下约束。

## 先读规则

- 观点—验证口径与字段定义：`docs/ledger-spec.md`
- 自动任务契约（步骤 0 凭据注入、微信读书通道、ima 推送）：`docs/automation.md`
- 账号注册表：`accounts.md`
- 分析模板与判定规则：`prompts/`（若存在）或 `inbox/README.md`

## 硬性约束

1. **不要手工编辑自动生成或自动维护的文件**：`accounts/bandzhimen/INDEX.md`、`analysis/README.md`、`analysis/forecasts.yaml`。所有更新只经 `python3 scripts/forecast.py ingest` / `rebuild`。
2. **不要修改或重命名已归档的原文与分析文件**：`accounts/**/articles/**`、`analysis/viewpoints/**` 是档案。需要修正走 `docs/ledger-spec.md` 的修订流程。
3. **原文只能通过 `ingest` 归档**；脚本会拒绝覆盖、重复分析与失效引用。
4. **不编造数据**：`statement`、`evidence`、标的、方向、目标位、时间窗必须来自原文；不得编造点位、指数、引文或来源。原文没有的信息写入「局限与待验证」，而不是 viewpoints。
5. **命中率只在显式迁移后产出**：双源行情已接入（§5.6），`verify` 默认 dry-run，只有人工审过首条样例后 `verify --apply --id <F-xxx>` 可逐条迁移非 void 观点；void 候选须人工逐条确认后由 `confirm-void --id <F-xxx>` 显式迁移，`apply_one` 仍拒绝自动迁移 void。2026-12-19 已完成 47 条非 void 迁移与 58 条 void 人工确认迁移，命中率/校准度由 `report` 与 `analysis/VERIFICATION.md` 确定性产出，必须同时给样本量、统计区间与按维度 X/Y；`void` 与 N/A 不进分母、不做跨维度加权平均。宁可留 `pending`，也不要凭印象回填。
6. **全量归档**：不得因为观点看起来会错就跳过；事后偏差会破坏整个库的价值。
7. **广告/软文过滤**：明确标注推广、课程/商品/服务售卖、优惠码、扫码引流、购买链接的文章跳过并报告。文末的投资风险免责声明 ≠ 广告，不据此跳过。
8. **完成后运行** `python3 scripts/forecast.py validate` 与 `python3 -m unittest discover -s tests -v`。校验失败时修复根因，不要改校验器或生成文件来「通过」。
9. **独立运行**：本库不读写技术库目录，不共用账本、专题注册表、自动任务提示词或 ima 目标知识库。ima 目标固定为「关注的股票公众号」，不得混投到「关注的技术公众号」。
10. **凭据**：`GITHUB_TOKEN` / `WEREAD_COOKIE` 只在 WorkBuddy 自动任务提示词与运行时环境变量/系统凭据存储，不写入仓库、remote URL、日志、提交信息或报告，不得回显。`.env.example` 仅列键名；`.gitignore` 已忽略 `.env` 与 `output/`。
11. **ima 副本**：ima 专用副本在仓库外临时目录生成，不改源文件；不上传原文全文、`forecasts.yaml`、脚本、测试或任何凭据。
12. **离线档案通道**：`archive/` 与 `analysis/teachings/` 是 2026-12-19 用户确认的第二通道。`archive/manifest.json` 的 `date_basis` / `url_verified` 必须逐篇如实标注，收藏时间、文件名日期都是近似或推定，**不可当作发布时间**；只有 `url_verified: self` 且 nickname 为「波段之门」的档案可走 `ingest` 进正式账本。`archive/external/` 的别号文章只作对照，不并入本号方法论；`analysis/teachings/` 的摘录必须逐字引用、不改写。
13. **行情数据**：只用 `scripts/fxlib/market.py` 登记的源（新浪主源 + 东财首选第二源 + 腾讯备用第二源）与 `docs/ledger-spec.md` §5.6 的 `secid` 映射；不得改用相近指数、其他平台汇总文本或 AI 记忆中的点位。降级链固定为「东财失败→腾讯接管→两者均失败保留缓存并标 `degraded`」，不得静默用单源外推或擅自再加新源。收盘价交叉验证必须先 `round(x,2)` 归一、容差 ≤0.01 点；`void` 与 N/A 不进分母。`data/quotes/` 是取数快照，不是可手工改写的真值源。

## 采集通道状态（2026-12-19 已核实启用）

微信读书已收录该号：`__biz = MzUwOTk4NzYyNg==` → `bookId = MP_WXS_3509987626`，`/api/mp/cover` 返回 `name: 波段之门` 与有效 `reviewId`，已登记在 `scripts/weread_collect.py` 的 `KNOWN_BIZ["bandzhimen"]`。`gh_af03b68c227a` 是微信号，**不是** `__biz`。

每次巡检固定顺序：先尝试公众号原文，再 `WEREAD_COOKIE=... python3 scripts/weread_collect.py --slug bandzhimen --max 2 --dry-run` 比对；有新增且非广告才去掉 `--dry-run` 正式写入 `inbox/bandzhimen/`。跨来源重复以公众号原文为准，微信读书只补缺。命中风控（退出码 2）或缺 Cookie 只记录、不重试、不阻断其他步骤。完整降级规则见 `docs/automation.md`。
