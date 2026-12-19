# 波段之门 · 观点归档与检验库

> 单一公众号「波段之门」（`gh_af03b68c227a`）的**可证伪观点**归档与事后检验。与技术公众号库完全隔离：独立目录、独立账本语义、独立自动任务、独立 Git 仓库、独立 ima 知识库。

## 为什么单独建库

原技术库（`/Users/glodon/WorkBuddy/2026-12-15-17-58-54/`）的定位是「技术类公众号 / 技术专题学习汇总」，其 `claims.yaml` 用 `supports`/`supersedes`/`conflicts` 沉淀**可复用的技术结论**。本号内容是 A 股大盘择时、波浪画线、板块与仓位判断，属于**时点性预测**，需要的是「被时间检验」的状态机而非「被新证据替代」的结论账本。两者语义不兼容，故另起炉灶。

| 维度 | 技术库 | 本库 |
| --- | --- | --- |
| 内容 | AI Coding / Agent / 架构 / 大模型 | 大盘择时、技术分析、板块与仓位 |
| 账本 | `claims.yaml`（结论 + 替代链 + 争议边） | `analysis/forecasts.yaml`（预测 + 检验状态机） |
| 关系 | new/supports/duplicate/supersedes/conflicts | pending → hit / partial / miss / void |
| 汇总 | 按专题归纳有效结论 | 按标的/方向/时间窗列出待检验与已检验观点 |
| ima | 同步专题精华到「关注的技术公众号」 | 同步观点总览到「关注的股票公众号」（独立目标库） |
| 远端 | `weixin_gzh_analysis.git` | `weixin_gzh_stock.git` |

## 当前边界（v0，已确认口径）

1. **归档观点，判定须显式执行**：2026-12-19 已接入行情数据层（新浪主源 + 东财首选/腾讯备用第二源，见 `docs/ledger-spec.md` §5.6）；人工审过首条样例（`F-001`）后，47 条非 void 观点已用 `verify --apply --id` 逐条迁移，`verification` 与 `history` 齐全；58 条 void 候选经用户逐条确认后用 `confirm-void --id` 逐条迁移为 `void`（`verification` 保持 `null`、`history` 补确认事件）。当前 `pending` 为 0、分母仍为 47。**命中率、按维度 X/Y、样本量与统计区间**由 `python3 scripts/forecast.py report` 与 `analysis/VERIFICATION.md` 确定性产出（§6.3）；`verify` 默认仍为 dry-run、不落账本，自动任务禁止自行判定、迁移状态或回填 `verification`。
2. **全量归档**：每篇的每条可证伪判断都必须记录，包括错判。禁止只记录命中观点（事后偏差会让统计失去意义）。
3. **仓库可见性**：远端 `https://github.com/magicRefeng/weixin_gzh_stock.git` 当前为 **public**，由用户于 2026-12-19 明确确认保持公开。公开归档带投资建议性质全文的版权与合规敏感度高于技术文章，此风险已告知并由用户接受；后续若改变可见性，需同步复核 `docs/automation.md` 的链接口径。
4. **不构成投资建议**：本库仅用于个人研究与口径检验，不是投资依据。原文统一带「投资有风险，入市须谨慎」免责声明。
5. **双轨归档**：`analysis/forecasts.yaml` 只收可证伪的时点性预测；`analysis/teachings/` 收文字与对应走势图表达的教学内容；`archive/` 收无可用原文链接的本地导出档与其他公众号外部参考。后两者不占 F-xxx 编号、不产命中率，口径见 `archive/README.md`。

## 目录结构

```text
├── accounts.md                 # 账号注册表（唯一来源）
├── .env.example                 # 仅列凭据变量名，不含真实值
├── inbox/bandzhimen/            # 采集暂存：原文与观点分析文件
├── accounts/bandzhimen/
│   ├── INDEX.md                # 生成：文章列表与分析状态
│   └── articles/YYYY-MM/*.md   # 归档原文（不可变档案）
├── analysis/
│   ├── README.md                # 生成：观点总览（ima 同步源）
│   ├── VERIFICATION.md          # 生成：判定汇总（命中率 / 按维度 X/Y / 样本量 / 统计区间）
│   ├── forecasts.yaml           # 账本（由 ingest 维护，勿手改）
│   ├── viewpoints/YYYY-MM/*.md  # 观点分析文件
│   └── teachings/               # 教学内容体系（图文走势/技法/公式/适用条件）
├── archive/                     # 离线档案通道（详见 archive/README.md）
│   ├── manifest.json            # 80 份本地导出档案的分类与字段口径
│   ├── offline/*.md              # 54 篇无可用原文链接的本地导出档
│   ├── external/*.md            # 4 篇其他公众号外部参考
│   └── assets/                  # 79 张联系表 + 50 张纯图 PDF 页面图
├── data/quotes/                 # 双源行情缓存快照（含 manifest.json 与 5 个指数序列）
├── scripts/forecast.py         # CLI 入口
├── scripts/fxlib/               # 路径、账本、渲染、校验、行情取数、判定候选、统计
│   ├── market.py                # 双源取数 / 精度归一 / 交叉验证 / 缓存
│   ├── verify.py                # §5 判定候选生成与单条显式迁移
│   └── stats.py                 # §5.3/§6.3 判定汇总（report 与 VERIFICATION.md）
├── scripts/ima_sync.py          # ima 专用副本与同步清单生成（§9，输出目录必须在仓库外）
├── scripts/weread_collect.py    # 微信读书补充采集（已核实收录，见 docs/automation.md）
├── scripts/cloud_sync.sh        # 云端/任务启动同步门禁
├── docs/ledger-spec.md           # 观点—验证口径定义
├── docs/automation.md            # 自动任务契约（凭据、微信读书、ima）
└── tests/
```

## 常用命令

```bash
python3 scripts/forecast.py status
python3 scripts/forecast.py ingest inbox/bandzhimen/<file>.md
python3 scripts/forecast.py ingest <原文> --viewpoint <分析> --cleanup
python3 scripts/forecast.py rebuild
python3 scripts/forecast.py validate
python3 scripts/forecast.py fetch-quotes          # 双源取数 + 交叉验证，只写 data/quotes/
python3 scripts/forecast.py verify               # dry-run：输出候选判定与逐条理由，不改账本
python3 scripts/forecast.py verify --apply --id F-001   # 审样例后逐条显式迁移
python3 scripts/forecast.py report                     # 判定汇总（命中率/维度 X/Y/统计区间）
python3 -m unittest discover -s tests -v

python3 scripts/ima_sync.py --out /tmp/ima-bandzhimen   # 生成 11 份 ima 专用副本与 manifest.json
python3 scripts/weread_collect.py --self-test
WEREAD_COOKIE=... python3 scripts/weread_collect.py --slug bandzhimen --max 2 --dry-run
bash scripts/cloud_sync.sh
```

## 凭据与同步机制

`GITHUB_TOKEN` 与 `WEREAD_COOKIE` 只保存在 WorkBuddy 自动任务提示词与运行时环境变量中，步骤 0 注入；git 凭据助手从 `$HOME/.config/wechat-watch/github_token`（600）读取，绝不写入仓库、remote URL、日志、提交信息或报告。ima 推送参考技术库 `docs/workbuddy-automation.md` §9，但目标固定为「关注的股票公众号」；2026-12-19 起同步范围放开为**总览 + 判定汇总 + 9 篇教学体系共 11 份内容文档**（稳定文件名清单见 `scripts/ima_sync.py`），仍不上传账本、单篇观点分析、脚本或凭据。完整契约见 `docs/automation.md`。

## 行情数据与判定口径

用户 2026-12-19 确认按方案 B 接入参考仓库登记的数据源：**主源新浪财经行情 API**（`datalen=1023`，实测最早 2022-09-28）+ **首选第二源东方财富历史 K 线**（可指定区间，实测可回溯 2018-01-02）；东财限流时由用户确认的**备用第二源腾讯 `fqkline`** 自动接管（实测 5 个代码可用，主要指数回溯至 2018-09-18）。均为不复权日频 OHLCV，收盘价按 `round(x,2)` 归一、容差 ≤0.01 点交叉验证；五个指数代码 `sh000001` / `sz399001` / `sz399006` / `sh000688` / `sh000680` 已在本环境逐一实测通过，腾讯备用生效时重叠 1023 日 / 不一致 0 日。完整契约、三级降级链与覆盖范围测算见 `docs/ledger-spec.md` §5.6。

`fetch-quotes` 只写 `data/quotes/` 缓存，`verify` 默认 dry-run 只出候选；**接入数据源 ≠ 开始判定**，状态迁移必须人工审样例后逐条显式执行（2026-12-19 已完成首轮 47 条）。`void` 规则（白名单外 subject、风格类方向、`window=null`、数据缺失、两源不一致）、`void` 候选不自动迁移、N/A 不进分母等约束全部按 §5 执行，不对账本字段做事后推算。命中率与按维度 X/Y 见 `analysis/VERIFICATION.md`。
