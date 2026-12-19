# 自动任务契约

与技术库任务（`cloud:18015467`，每日 06:30）**完全独立**：不共用提示词、同步门禁、Cookie 之外的运行时、ima 目标知识库或配额。凭据注入、微信读书通道与 ima 推送的**实现机制**参考技术库 `docs/workbuddy-automation.md`，但目标、账号、账本与知识库全部隔离。

## 任务状态

| 项 | 值 |
| --- | --- |
| 任务名称 | `股票公众号观点归档与检验`（2026-12-19 由「波段之门观点归档与检验」改名） |
| 云端任务 ID | `cloud:18322705`（`ACTIVE`，唯一调度入口；2026-12-19 22:40 由平台新建并补齐提示词）；旧槽位 `cloud:1338406` 已 `PAUSED`，仅存历史 |
| 本地任务 ID | `ed429631-63d2-41c5-9a8d-3a60f4de6f34`（`PAUSED`，保留历史与运行记录，不再参与调度） |
| 运行位置 | **云端**（腾讯云隔离沙箱，`cwds` 为空）；与技术库 06:30 云端任务错峰 |
| 频率 | 每日 09:00（`FREQ=DAILY;BYHOUR=9;BYMINUTE=0`） |
| 当前状态 | 云端 `ACTIVE` + 本地 `PAUSED`（2026-12-19 完成云端化）；首条判定样例 `F-001` 已人工审过 |
| 工作目录 | 云端任务：一次性沙箱当前工作区下 `weixin_gzh_stock/`，每次由步骤 0 重新 `git clone`；本地任务（`PAUSED`）：`/Users/glodon/WorkBuddy/bandzhimen-forecasts` |
| 远端 origin | `https://github.com/magicRefeng/weixin_gzh_stock.git`（`main`）；**当前为 public**，由用户 2026-12-19 确认保持公开 |
| 目标账号 | `bandzhimen`（唯一，`active`） |
| 每账号每次上限 | 2 篇；单次任务合计上限 2 篇 |
| 采集时间窗 | 最近 7 天内、`source_url` 未出现在 `accounts/` 与 `inbox/` |
| 连接器 | ima 目标知识库「关注的股票公众号」`ima_kb_XvAItMtG`；云端任务配置的 `connectorIds` 为空，ima 授权由平台侧提供（与技术库云端任务同形态），首轮运行需核实第 9 步；双源行情已接入但**自动任务不取数、不判定** |

## 云端定时任务契约（2026-12-19 用户确认，已生效）

用户 2026-12-19 要求把任务改名为「股票公众号观点归档与检验」并**转成云端定时任务**。口径经前置确认：

| 项 | 确认值 |
| --- | --- |
| 落法 | 用户 2026-12-19 追认：平台新建接口只能产出本地任务，故**改造闲置云端槽位 `cloud:1338406`** 获得真云端来源；本地任务改 `PAUSED` 保留历史与运行记录，对齐技术库 `cloud:18015467` + `cee284ef` 的做法 |
| 执行时间 | 保持每日 09:00（`FREQ=DAILY;BYHOUR=9;BYMINUTE=0`），与技术库 06:30 错峰 |
| ima 同步 | 保留 `ima-mcp` 连接器与 §9 的 11 份增量同步；云端连接器未授权时按契约只报告失败、不阻塞 GitHub 提交 |
| 任务名 | `股票公众号观点归档与检验`（改名已完成） |

**平台机制（核实）**：定时任务按创建来源分本地 / 项目 / 云端三种，以创建时的「工作空间」判定：指向本地文件夹即本地任务，无该字段或系统分配远程空间即云端任务。云端任务在腾讯云隔离沙箱执行、无需电脑在线；**看不到本机文件、提示词不得引用本机路径**；每次运行是全新容器、跑完释放，因此每次必须重新取仓库；云端任务不支持选择工作空间/权限，也不支持推送企业微信。

**云端版提示词相对本地版的差异**（以自动任务配置为准，仓库文档只记差异，不落凭据明文）：
1. 开头改为「运行在云端定时任务的一次性沙箱中，仓库放在当前工作区下 `weixin_gzh_stock/`」；
2. 步骤 0 去掉 `cd /Users/glodon/WorkBuddy/bandzhimen-forecasts`，改为 `REPO="$PWD/weixin_gzh_stock"` + `git clone` 兜底 + `cd "$REPO" && bash scripts/cloud_sync.sh`，后续命令都在该仓库目录内执行；
3. 硬性禁止新增一条：严禁引用 `/Users/glodon/` 等本机路径、不得假设上次运行留下的文件或凭据仍在；
4. 步骤 1~10、§9 的 11 份同步、行情/判定禁止项、技术库隔离约束全部原样保留。

**落地过程与实测**：
- 新建接口实测两次均只能产出**本地任务**（省略 `cwds` 时自动填 workspace 路径；显式传空 `cwds` 时分配 `automation-YYYY-MM-DD-…` 的 task 空间），ID 均为 UUID 而非 `cloud:` 前缀；两次误建任务已即时删除，列表回到 4 条，未产生 09:00 双跑。
- 云端来源判定的实证：既有云端任务 `cloud:1338406` 与 `cloud:18015467` 的 `cwds` 均为空数组，且 `cloud:18015467` 的配置无 `connectorIds` 字段却在提示词中使用 ima 连接器 → 云端任务的连接器授权由平台/项目侧提供，任务级只需在提示词声明。
- 尝试给 `cloud:1338406` 显式挂 `connectorIds:["ima-mcp"]` 被拒（`connectors not in project whitelist`），故按技术库云端任务形态**不传连接器字段**，保留第 9 步与 §9 的 11 份同步口径；首轮云端运行后需核实第 9 步是否实际可用（未授权按契约只报告失败、不阻塞 GitHub 提交）。
- 凭据核实：本地任务与云端任务提示词使用的是两个不同的 GitHub PAT，实测两者对 `magicRefeng/weixin_gzh_stock` 与 `magicRefeng/weixin_gzh_analysis` 均返回 200 且 `push=true`，云端任务不会因令牌仓库授权不足在步骤 0 失败。

**当前状态（2026-12-19 22:40 起）**：`cloud:18322705` 为「股票公众号观点归档与检验」、`ACTIVE`、09:00、`cwds=[]`、云端版提示词（与 `cloud:1338406` 逐字一致）；`cloud:1338406` 同名但已置 `PAUSED` 保留历史，不再参与调度；本地 `ed429631` 仍 `PAUSED`。三个 09:00 同名任务中只剩 1 个 `ACTIVE`，无双跑。凭据仍只存在于自动任务提示词与运行时环境变量，绝不写入本文件、仓库或日志。

**槽位原配置（可恢复）**：`cloud:1338406` 原为「生成昨日 AI 重点资讯总结」，`PAUSED`，每日 09:00，提示词仅「请帮我汇总昨日 AI 领域重点资讯，输出一份简洁的摘要报告。」，`cwds=[]`、无连接器与专家。该名称现已由独立云端任务 `cloud:18322723` 承接并补齐提示词（见下节），不再需要改回 `cloud:1338406`；若确需恢复旧配置，按此配置改回并把状态置 `PAUSED` 即可（详见 `HANDOFF.md` 附录 L）。

## 2026-12-19 22:40 槽位迁移与提示词补齐（用户确认）

用户在平台侧新建两个云端任务，提示词均为占位符「请补充」，要求补齐内容；经口径确认选择「暂停旧的 `cloud:1338406`」并同步文档。

| 任务 ID | 名称 | 状态 | 内容 |
| --- | --- | --- | --- |
| `cloud:18322705` | 股票公众号观点归档与检验 | `ACTIVE` 09:00 | 补齐为完整云端版提示词（步骤 0 凭据注入 + `REPO="$PWD/weixin_gzh_stock"` + `git clone` 兜底 + `cloud_sync.sh`；步骤 1~10、§9 11 份同步、全部硬性禁止），与 `cloud:1338406` **逐字一致**（5065 字符，已比对），行为不变 |
| `cloud:18322723` | 生成昨日 AI 重点资讯总结 | `ACTIVE` 09:00 | 补齐为独立自包含提示词：昨日 = Asia/Shanghai 前一日 00:00–23:59（先 `date` 取日期）、一手来源优先且关键事实两处交叉验证、5–10 条重点资讯、事实与判断分开标注、纯报告输出不做任何外部写操作；不读写任何仓库、不操作定时任务、不涉及股票账本与行情口径 |
| `cloud:1338406` | 股票公众号观点归档与检验 | `PAUSED` 09:00 | 保留历史与运行记录，不再参与调度 |

- 两个 `ACTIVE` 任务相互独立：一个操作 `weixin_gzh_stock` 仓库并同步 ima，一个只检索公开资讯并输出报告，无共用凭据、仓库或知识库。
- 与 `cloud:18015467`（技术库 06:30）仍错峰；09:00 只剩 `cloud:18322705` 一个仓库写任务与 `cloud:18322723` 一个只读报告任务，无并发推送冲突。
- 首轮云端运行需核实项不变：步骤 0 在一次性沙箱 clone 成功、第 9 步 ima 连接器是否实际可用（未授权按 §9 只报告失败、不阻塞 GitHub 提交）。

## 步骤 0：注入凭据、获取仓库并同步（强制）

参考技术库步骤 0：令牌只保存在 WorkBuddy 自动任务提示词中，每次运行注入环境变量并落到仓库外的受限文件，不依赖本机钥匙串。

```bash
export GITHUB_TOKEN='<自动任务提示词中的 GitHub 令牌>'
export WEREAD_COOKIE='<自动任务提示词中的完整微信读书 Cookie>'
mkdir -p "$HOME/.config/wechat-watch" && chmod 700 "$HOME/.config/wechat-watch"
(umask 077 && printf '%s' "$GITHUB_TOKEN" > "$HOME/.config/wechat-watch/github_token")
git config --global --unset-all credential.helper 2>/dev/null || true
git config --global --replace-all credential.https://github.com.helper \
  '!f() { test "$1" = get || exit 0; echo username=magicRefeng; echo "password=${GITHUB_TOKEN:-$(cat "$HOME/.config/wechat-watch/github_token" 2>/dev/null)}"; }; f'

REPO="$PWD/weixin_gzh_stock"
if [ ! -d "$REPO/.git" ]; then
  git clone https://github.com/magicRefeng/weixin_gzh_stock.git "$REPO"
fi
cd "$REPO" && bash scripts/cloud_sync.sh
```

要求：
- 凭据通过环境变量提供；git 凭据助手只从环境变量或 `$HOME/.config/wechat-watch/github_token`（600）读取，**不写进 remote URL、`.git/config`、仓库文件、`.env`、日志、提交信息或最终报告，不得回显**。
- 输出 `cloud_sync: 已同步 origin/main @ <完整SHA>` 才可继续；工作区不干净、分支不对、HEAD 与 `origin/main` 不一致时立即终止并报告，禁止在旧/脏内容上操作。
- 云端任务运行在一次性沙箱中，无本机文件与持久磁盘：**每次运行都必须由步骤 0 重新取仓库**；`"$REPO/.git"` 不存在时 clone，已存在时由 `cloud_sync.sh` 快进。提示词严禁引用 `/Users/glodon/` 等本机路径。本地任务（已 `PAUSED`，仅作历史留存）`cwds` 指向本地库，不再参与调度。
- fine-grained PAT 至少需该仓库 **Contents: Read and write**；仓库不含 workflow 文件，无需 Workflows 权限。

## 凭据与运行环境

仓库内**不保存真实密钥**，`.env.example` 只列变量名。

| 凭据 | 用途 | 存放与注入方式 |
| --- | --- | --- |
| GitHub 令牌（`GITHUB_TOKEN`） | 克隆、拉取并推送 `main` | 存于 WorkBuddy 自动任务提示词；步骤 0 `export` 并写入 `$HOME/.config/wechat-watch/github_token`（600），由 git 凭据助手读取；不入库、不进 URL；轮换时同步更新自动任务配置 |
| 微信读书 Cookie（`WEREAD_COOKIE`） | 微信读书补充采集通道 | 存于 WorkBuddy 自动任务提示词/运行环境；步骤 0 注入环境变量；脚本默认先续期；**不写入仓库、`.env`、日志、报告或 Git 历史**；文件来源仅在续期成功后原子写回原文件（600） |

- 自动任务上报前检查日志/命令输出不含密钥；怀疑泄露立即轮换并同步更新自动任务提示词。
- Cookie 含个人登录态，泄露或账号风控时立即轮换。`.env` 已被忽略，云端/自动任务不读取仓库内 `.env`。

## 执行步骤

1. **同步门禁**：见步骤 0；`git status` 必须干净、分支为 `main`。工作区不干净立即终止。
2. **采集**：先尝试公众号原文（用可用搜索/抓取工具获取最近 7 天新文章，必须取得完整正文、原标题、原文链接、带时区发布时间才写入 `inbox/bandzhimen/`；只有摘要或网页打不开就跳过并记录原因，**绝不编造正文、点位、数据或引文**）。随后**固定**多走一步微信读书 dry-run 比对（见下节）。
3. **广告/软文过滤**：明确推广、课程/商品/服务售卖、优惠码、扫码引流、购买链接、外部表单转化的文章跳过并记录。文末「投资有风险，入市须谨慎」免责声明不是广告，不据此跳过。无法确定时保守跳过并标注待人工复核。
4. **归档原文**：`python3 scripts/forecast.py ingest inbox/bandzhimen/<file>.md`。
5. **写观点分析**：按 `docs/ledger-spec.md` 把原文拆成原子可证伪预测，写 `inbox/bandzhimen/<file>.viewpoint.md`。每条必须有 `statement`、`evidence`、`subject`、`direction`；`target`/`window`/`hedge` 按口径填写，原文没给就写 `null`，不得推算。
6. **入库**：`python3 scripts/forecast.py ingest <原文> --viewpoint <分析> --cleanup`。
7. **校验**：`python3 scripts/forecast.py validate` 与 `python3 -m unittest discover -s tests -v`。失败则修复根因，不改校验器或生成文件。
8. **提交推送**：校验通过后以 `magicRefeng <magicRefeng@126.com>` 身份提交并推送 `main`，禁止强推。推送前 `git fetch origin` 并确认 `HEAD^` 等于 `origin/main`；远程前进则安全 rebase 后重跑校验。无变更不提交。
9. **ima 推送**：任务结束后按「同步 ima 精华」执行；不阻塞已完成的 GitHub 提交。
10. **报告**：同步 SHA、采集/归档/分析/跳过数量及原因、新增 `F-xxx` 编号、`window` 归一化结果与 `hedge` 保留情况、广告跳过项、微信读书通道结果、续期是否成功及更新字段名、原文优先/判重结果、ima 推送文件清单、validate 与测试结果、提交 SHA 与推送状态；不得出现令牌、Cookie 或签名 URL。

## 微信读书补充采集通道（2026-12-19 已核实启用）

`scripts/weread_collect.py` 把微信读书当作「公众号最新文章发现器」：读取目标号最新一篇（或前 N 篇）的元信息与正文，还原成微信原文直链，规范化去重后写入 `inbox/bandzhimen/`，再按正常流程 `ingest`。只在微信读书已收录的号上有效，且有收录延迟。

### 核实结论

| 项 | 值 / 依据 |
| --- | --- |
| `__biz` | `MzUwOTk4NzYyNg==`（西瓜数据 2026-10-17 等多期财经原创榜该号 logo 文件名 `MzUwOTk4NzYyNg==.jpg-BizLogoCut`） |
| `bookId` | `MP_WXS_3509987626`（`__biz` base64 解码 → `3509987626`） |
| 收录确认 | `GET /api/mp/cover?bookId=MP_WXS_3509987626` 返回 `name: 波段之门`、有效 `reviewId: MP_WXS_3509987626_...`；2026-12-19 dry-run 取得 1 篇新文、正文 2172 字 |
| 登录态 | `POST /web/login/renewal` 返回 `-12013`（网页版视为续期成功），下发新 `wr_skey`/`wr_pf`；`/web/shelf/bookIds` 200 |
| 登记 | 已写入 `scripts/weread_collect.py` 的 `KNOWN_BIZ["bandzhimen"]` |

`gh_af03b68c227a` 是微信号，**不是** `__biz`，禁止当作 `__biz` 使用。

### 用法与降级

```bash
python3 scripts/weread_collect.py --self-test                      # 纯函数自检，无需网络/Cookie
WEREAD_COOKIE=... python3 scripts/weread_collect.py --slug bandzhimen --max 2 --dry-run
WEREAD_COOKIE=... python3 scripts/weread_collect.py --slug bandzhimen --max 2
```

- 脚本只从环境变量 `WEREAD_COOKIE`（或 `WEREAD_COOKIE_FILE` 指向的仓库外文件）读凭据，任何输出都不打印 Cookie；默认采集前调用 `/web/login/renewal` 续期，不得跳过（除非明确排查故障）。
- 顺序不可颠倒：先公众号原文，再 dry-run 比对；有新增且非广告才去掉 `--dry-run` 正式写入。**跨来源重复以公众号原文为准**：综合规范化 `source_url`、标题、发布日期和正文相似度判重，微信读书只补缺，不覆盖、不重复入库；候选已暂存但未 ingest 时用公众号原文替换。
- 退出码：`0` 正常（含无更新/全跳过）；`2` 认证或风控（无 Cookie、失效、`-2010/-2012/-2041/-2042/-2014`）；`3` 其他配置/网络错误。命中 2 仅记录并跳过该通道，不重试、不换号硬闯。
- 限频默认 `--interval 2.0` 秒；正文不足 120 字、无 `#js_content`、缺标题或缺有效发布时间即跳过并记录；广告过滤在写入 `inbox/` 前执行。
- 脚本只产出 `inbox/` 原文（`source_kind: wechat`），不碰账本/汇总/治理文档。

## 行情数据源接入边界（2026-12-19 方案 B）

行情数据层由**维护者侧**接入（契约见 `ledger-spec.md` §5.6）：主源新浪财经行情 API，首选第二源东方财富历史 K 线，备用第二源腾讯 `fqkline`，收盘价 `round(x,2)` 归一后交叉验证，缓存落在 `data/quotes/`。

- 云端自动任务（`cloud:18322705`，`ACTIVE`；旧槽位 `cloud:1338406` 已 `PAUSED`）**不执行** `fetch-quotes`、`verify` 或任何状态迁移；其步骤 0~10 的采集/归档/校验/推送流程不变。
- `verify` 默认 dry-run，`--apply` 必须带 `--id` 且需人工审过首条样例；`void` 候选不自动迁移。
- 自动任务提示词中的硬性禁止条款（「§5 已固定、仅缺行情数据源，严禁自行判定或回填 verification」）在数据源接入后**禁止判定/回填的约束仍完全有效**，仅「仅缺行情数据源」一句已过时，待任务启用前由维护者同步措辞。
- 东财限流/断连时按 §5.6 三级降级链：自动改用腾讯备用源（标 `secondary_source: tencent`）；两者均失败才标 `degraded` 并保留已有缓存，早期历史段视为数据缺失，不用单源外推。

## 同步 ima 精华（参考技术库 §9，目标库独立）

目标知识库为当前已连接 ima 连接器下的「**关注的股票公众号**」（`ima_kb_XvAItMtG`）。技术库用的是「关注的技术公众号」（`ima_kb_q1Q13Cag`，其旧名为「微信用户的知识库」），**不得混投**。

### 同步范围（2026-12-19 用户确认放开：只放索引不好查看）

固定清单由 `scripts/ima_sync.py` 的 `SYNC_FILES` 定义，**稳定文件名一旦启用不得改名**（改名会在 ima 产生重复资料）：

| 源路径 | 稳定文件名 |
| --- | --- |
| `analysis/README.md` | `00-波段之门观点总览.md` |
| `analysis/VERIFICATION.md` | `01-判定汇总.md` |
| `analysis/teachings/01-周期与节点.md` | `10-教学-周期与节点.md` |
| `analysis/teachings/02-指标与关口.md` | `11-教学-指标与关口.md` |
| `analysis/teachings/03-结构与浪型.md` | `12-教学-结构与浪型.md` |
| `analysis/teachings/04-空间测算与点位.md` | `13-教学-空间测算与点位.md` |
| `analysis/teachings/05-顶底形态与确认.md` | `14-教学-顶底形态与确认.md` |
| `analysis/teachings/06-交易纪律与仓位.md` | `15-教学-交易纪律与仓位.md` |
| `analysis/teachings/07-选股公式与板块强度.md` | `16-教学-选股公式与板块强度.md` |
| `analysis/teachings/08-图文案例索引.md` | `17-教学-图文案例索引.md` |
| `analysis/teachings/README.md` | `18-教学-总览.md` |

- 定位为**内容型资料**：总览 / 判定汇总 / 教学体系，对齐技术库「总览 + 专题汇总」的做法，便于 ima 阅读与问答；不再是单一大表格索引。
- 增量触发：本次提交触及 `analysis/` 上述源文件、或目标库缺某个稳定文件名时，才上传对应条目；无内容变化不推送。
- **仍不上传**原文全文、`analysis/forecasts.yaml`（224.7K 账本）、`analysis/viewpoints/*`（40 篇单篇观点分析）、脚本、测试、Cookie、令牌或上传签名 URL。放开范围不等于把 `analysis/` 整目录搬进 ima。

### 专用副本与链接

上传前在仓库外临时目录运行 `python3 scripts/ima_sync.py --out <仓库外目录>`，生成 11 份 ima 专用 Markdown 与 `manifest.json`（含文件名、源路径、字节数、sha256、content_type、重名策略），不改仓库源文件：
1. 使用上表稳定名称，便于后续更新同一份；脚本对清单含禁止项或正文含凭据标记会直接报错。
2. 将相对链接按源文件位置解析为 `https://github.com/magicRefeng/weixin_gzh_stock/blob/main/<路径>` 绝对地址，路径与锚点按 UTF-8 URL 编码（保留 `/`），上级目录归一化。
3. 每份副本顶部注明源文件路径、稳定文件名与同步日期；不得包含任何凭据。

### 上传与更新

1. 使用已连接的 `ima-mcp` 连接器，先确认目标知识库可写；不存在或不可写时跳过并报告，不擅自新建或改投其他库。
2. 按 `manifest.json` 逐项比对目标库现有资料：同名旧版用 `REPLACE` 更新，目标库不存在该稳定文件名时正常入库（`SAVE`）；未变化的条目跳过。
3. 按 `create_media → COS 上传 → add_knowledge` 完整执行，三步缺一不可；`file_size` 与实际上传字节数必须一致。
4. 入库是异步解析；只确认「已提交入库」，不把尚未解析成功说成「已可检索」。
5. 部分失败只重试失败项一次；仍失败则报告文件名与原因，不整批重提，不阻塞 GitHub 提交。

### 报告字段

ima 目标库、推送文件清单（稳定文件名 + 源路径）、更新/新增/跳过数量、失败项与原因、是否已提交入库与异步解析状态（不含 Cookie、令牌或上传签名 URL）。

## 明确禁止

- 不在自动任务中执行 `fetch-quotes` / `verify` / `verify --apply` / `confirm-void`、不做状态迁移、不自行产出命中率或校准度（见 `ledger-spec.md` §5.6）。行情取数、判定与显式迁移由维护者侧完成；2026-12-19 已完成首轮 47 条迁移、58 条 void 人工确认迁移与 `analysis/VERIFICATION.md` 汇总。
- 不把 `gh_af03b68c227a` 当作 `__biz`；`__biz` 已核实，但仍以实际收录状态为准，风控即降级。
- 不读写技术库 `/Users/glodon/WorkBuddy/2026-12-15-17-58-54/`，不修改其 `accounts.md`、`taxonomy/topics.yaml`、`claims.yaml` 或自动任务提示词。
- 不把 Cookie / Token / 上传签名写入仓库、日志、报告、提交信息或 remote URL。
- 禁止强推；禁止手工改 `forecasts.yaml`、`accounts/bandzhimen/INDEX.md`、`analysis/README.md`。

## 报告中的人工复核项

新入库的 `F-xxx`、`window` 归一化结果、`hedge` 保留情况、广告跳过项、微信读书候选与原文优先判重结果，均需在最终报告列明供人工复核。
