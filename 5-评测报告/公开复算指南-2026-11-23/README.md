# 公开复算指南（试行 v1）

本页汇总截至 2026-11-23 的 12 个口径和复核入口。分级看的是**主要主张能在公开材料上核到哪一步**，不是有无脚本：**A**（6 页）有脚本可检查主要公开裁定或派生结果；**B**（6 页）可核部分算术、规则或来源，不能完整公开复算表中主张；**C**（0 页）没有可对读的公开依据。B 中 3 页另有局部脚本，另外 3 页只能按正文回查。因此下表共有 **9 条可执行命令**，不是 9 页都达到 A 级。

在本地克隆中，除最后一行注明从仓库根执行外，先进入链接文件所在目录，再执行命令。命令默认不写文件，不启动产品或模型。

| 页 | 主要公开主张 | 等级 | 如何复核、证据到哪一层 |
|---|---|:---:|---|
| [跨运行工具绑定](<../../4-打分细则/跨运行工具绑定-2026-11-23/README.md>) | 112 条槽内绑定；四组比较计入 146 次发生，严格对应为 0 | B | `python3 -B verify.py` 检查公开计数和分层摘要；不能从公开摘要重做调用筛选和原始绑定 |
| [端点支持与请求字节](<../../4-打分细则/端点支持与请求字节-2026-11-23/README.md>) | 客户端捕获的累计原始主请求正文，按起初缩短回包侧减内联侧：E2 全部 14 对为正，其中 13 对在 E1 为负 | A | `python3 -B verify.py` 用公开派生账核 65 包字节恒等式，并从已发布的配对差值计方向；不重投影原始请求 |
| [Codex responses 流观测口径](<../../4-打分细则/CodexResponses观测口径-2026-11-23/README.md>)（0.3） | 公开投影中 12 包通过登记与分母一致；消息 6/6，命令两侧各 7 条（适配 5、不可证 2） | A | `python3 -B verify.py --self-test` 检查公开字段与分母一致性；不从原件重跑流门、信封门或身份绑定 |
| [自报用量与累计字节](<../../4-打分细则/自报用量与累计字节-2026-11-23/README.md>) | 公开差值账中 E2 的 14 对原始累计字节差均为正 | A | `python3 -B verify.py` 从差值账重数正差并检查 24 行方向表结构；65 包 784 项零错是既有核对登记，不从原包重算，也不认证服务端实际摄入 |
| [观测口径试行对齐](<../../4-打分细则/观测口径试行对齐-2026-11-23/README.md>) | 审读旧版两页，发现五处跨线差异或覆盖缺口 | B | 按正文指针回查；审读对象是旧版，当前处置见下行冻结门清单 |
| [数字口径定版候选](<../../4-打分细则/数字口径定版候选-2026-11-23/README.md>) | 数字字节规范形 v1；130 份原档计数为整数 22,054、小数 144、指数 0 | B | `python3 -B number_profile_public.py` 可跑算法与测试向量；语料计数依赖封存原档 |
| [观测规范冻结门清单](<../../4-打分细则/观测规范冻结门清单-2026-11-23/README.md>) | G1–G8 逐门登记；双线试行口径仍未冻结 | B | 按门清单及更新后的状态指针回查；不是可执行的总验收 |
| [未知处置表](<../../4-打分细则/未知处置表-2026-11-23/README.md>) | 14 类既有未知、不可证或拒收，以及升级条件 | B | 按表内指针逐项对读来源和触发条件 |
| [支持域与漂移判定](<../../4-打分细则/支持域与漂移判定-2026-11-23/README.md>) | 两线键集、事件名清单与出域规则；130/130 既有样本入域 | B | `python3 -B verify.py` 检查公开清单与出域负控；不能重投影 130 份原档 |
| [读取窗口包络复核](<../读取窗口包络复核-2026-11-23/README.md>) | 8 个完整配对的保守包络都不相交；旧命中方向控制仅 2/8 成立 | A | `python3 -B verify.py` 核 9 对分账、gap、控制及 17 个配对臂；不从原始时钟和采样重建包络 |
| [DSH 观测口径](<../../4-打分细则/DSH观测口径校准-2026-11-19/README.md>)（0.4） | 公开账中的正例、失败、不可核分层结论及其计数一致 | A | `python3 -B verify.py --self-test` 检查公开裁定、计数及反例分类；报告所列 9,923 个 JSON 载荷的逐字节比较依赖原档 |
| [读取观测裁定](<../../4-打分细则/读取观测裁定-2026-11-12/README.md>) | 读取检测裁定表：未知不当作零 | A | 从仓库根运行 `python3 -I -S -B '4-打分细则/读取观测裁定-2026-11-12/verify.py' --root .`，核对公开源字节与裁定；负控另见该页“如何复算” |

**复算通过不等于原件通过核验。** 公开脚本只检查所列范围，不能证明未公开原件的身份、绑定或内容。已有受控第三方登记只适用于[既有规范的三链](<../../4-打分细则/Harness统一观测规范-2026-11-19/README.md>)，不能移作这次双线试行的验收；后者仍未冻结。不新增观测、评分或产品结论。

## 12-01 增补入口（未入上表 A/B 分级）

以下 12-01 页面各带复现节与双侧封存哈希，复算方式与上表分级口径不同（多为「持哈希按预注册流程重放」而非单命令核对），故单列、不改变上表计数：

| 页 | 一句话主张 | 复核入口 |
|---|---|---|
| [正式五题的联合可达方向](<../正式五题联合可达方向-2026-12-01/README.md>) | 1,024 遮盖组合两名求解者全量一致，全未知可达差集合两模型相同 | 页尾复现节（预注册对象 17 件+双侧 sha256） |
| [冻结门前联合歧义扫描](<../../4-打分细则/冻结门前联合歧义扫描-2026-12-01/README.md>) | 58 格独立盲裁 19 格分歧=规范歧义清单 | 页内复现节（suite.json+verify.py 公开副本） |
| [观测结局词表与歧义收敛](<../../4-打分细则/观测结局词表与歧义收敛-2026-12-01/README.md>) | 词表 v1+v2 复裁 20/20 收敛 | 页内复现节 |
| [两线整体独立复验](<../../4-打分细则/两线整体独立复验-2026-12-01/README.md>) | 66 体+12 案零分歧，Codex 首次同级内部独立生成 | 页尾复现节（规则包哈希） |
| [数字口径越界边界分账](<../../4-打分细则/数字口径越界边界分账-2026-12-01/README.md>) | 25 类逐类分账 13 一致 12 分歧 | 页内 corpus.json 逐字节副本 |
| [R1-R4第二次盲验](<../../4-打分细则/R1-R4第二次盲验-2026-12-01/README.md>) | 四条款 9 案零分歧 | 页内复现节（规则包哈希同上） |

## 12-02 冒烟复算登记

2026-12-02 04:13（Asia/Shanghai）在提交 `17b049c` 的本地克隆（树净、与远端同步）全量实跑上表 9 条命令，**全部退出码 0**。公开页只登记摘要与退出码；输出全文见当日执行记录（私档，按仓库惯例不入公开树）。

| # | 上表行 | 命令 | 退出码 | 输出摘要 |
|---|---|---|:---:|---|
| 1 | 跨运行工具绑定 | `python3 -B verify.py` | 0 | BINDING-DIGEST OK (112/93/3, four pairs 146 calls, 1880 cells, 0 correspondences) |
| 2 | 端点支持与请求字节 | `python3 -B verify.py` | 0 | ENDPOINT-EVIDENCE OK (65 packets, 14 pairs, headline counts recomputed) |
| 3 | Codex responses 流观测口径 | `python3 -B verify.py --self-test` | 0 | SELF-TEST OK (5 分组、12 包、消息 6/6、命令 本地7/wire7/适配5/quoting2) |
| 4 | 自报用量与累计字节 | `python3 -B verify.py` | 0 | USAGE-EVIDENCE OK (65 packets, 784/0, 14 positive pairs, 24 rows consistent) |
| 5 | 数字口径定版候选 | `python3 -B number_profile_public.py` | 0 | SELF-TEST OK: vectors 24+rejects 3, controls 6/6, roundtrip ok；NUMBER-PROFILE-PUBLIC SELF-TEST OK (21 vectors, 3 rejects) |
| 6 | 支持域与漂移判定 | `python3 -B verify.py` | 0 | SUPPORT-DOMAIN OK (4 families, 130/130, rule v1 negatives verified) |
| 7 | 读取窗口包络复核 | `python3 -B verify.py` | 0 | READENV-EVIDENCE OK (9 pairs, 8 disjoint gaps, 2/8 control, 17 arms) |
| 8 | DSH 观测口径 | `python3 -B verify.py --self-test` | 0 | JSON：public_projection_consistent=true、paired_units=1、public_negative_checks_rejected=16、universal_format_frozen=false |
| 9 | 读取观测裁定 | `python3 -I -S -B …/verify.py --root .` | 0 | JSON：artifact_kind=offline_derived_reanalysis、bound_baseline_commit=38b2e13f…、formal25_changed=false、new_product_runs=0 |

边界：本节只登记当日命令的可执行性与脚本自报摘要，不认证未公开原件的身份、绑定或内容；复算通过不等于原件通过核验（同上文）；不新增观测、评分或产品结论。

## 12-06 冒烟复算登记（HEAD `7acd151`）

2026-12-06 00:10（Asia/Shanghai）在提交 `7acd151` 的本地克隆（树净、与远端同步）实跑上表 9 条命令与下方现行报告核对命令（第 10 行），**全部退出码 0**，输出摘要与 12-02 登记逐行一致；全文输出存私档。口径与边界同 12-02 节。

| # | 上表行 | 命令 | 退出码 | 输出摘要（与 12-02 逐行一致） |
|---|---|---|:---:|---|
| 1 | 跨运行工具绑定 | `python3 -B verify.py` | 0 | BINDING-DIGEST OK (112/93/3, four pairs 146 calls, 1880 cells, 0 correspondences) |
| 2 | 端点支持与请求字节 | `python3 -B verify.py` | 0 | ENDPOINT-EVIDENCE OK (65 packets, 14 pairs, headline counts recomputed) |
| 3 | Codex responses 流观测口径 | `python3 -B verify.py --self-test` | 0 | SELF-TEST OK (5 分组、12 包、消息 6/6、命令 本地7/wire7/适配5/quoting2) |
| 4 | 自报用量与累计字节 | `python3 -B verify.py` | 0 | USAGE-EVIDENCE OK (65 packets, 784/0, 14 positive pairs, 24 rows consistent) |
| 5 | 数字口径定版候选 | `python3 -B number_profile_public.py` | 0 | SELF-TEST OK: vectors 24+rejects 3, controls 6/6, roundtrip ok；NUMBER-PROFILE-PUBLIC SELF-TEST OK (21 vectors, 3 rejects) |
| 6 | 支持域与漂移判定 | `python3 -B verify.py` | 0 | SUPPORT-DOMAIN OK (4 families, 130/130, rule v1 negatives verified) |
| 7 | 读取窗口包络复核 | `python3 -B verify.py` | 0 | READENV-EVIDENCE OK (9 pairs, 8 disjoint gaps, 2/8 control, 17 arms) |
| 8 | DSH 观测口径 | `python3 -B verify.py --self-test` | 0 | JSON：public_projection_consistent=true、paired_units=1、public_negative_checks_rejected=16、universal_format_frozen=false |
| 9 | 读取观测裁定 | `python3 -I -S -B …/verify.py --root .` | 0 | JSON：artifact_kind=offline_derived_reanalysis、bound_baseline_commit=38b2e13f…、formal25_changed=false、new_product_runs=0 |
| 10 | 现行报告成绩表（下节命令） | `python3 -I -S -B …/verify_current_printed.py --root . --report …/竞品评测报告-v1.81.md` | 0 | printed-fields-match：56 印出字段全匹配（weighted 25、fraction 19、headline 5、reward 5、total 2）；evidence_commit=7b90fd1…；report sha256=5add99c0… |

### 12-01 增补入口的本环处置

| 页 | 本环处置 |
|---|---|
| [冻结门前联合歧义扫描](<../../4-打分细则/冻结门前联合歧义扫描-2026-12-01/README.md>) | 实跑 3 条命令全部 exit 0（`--self-test`；`--suite suite.json`；`--suite suite.json --repo <仓根>`；摘要 `gate+precheck+controls: PASS`） |
| [观测结局词表与歧义收敛](<../../4-打分细则/观测结局词表与歧义收敛-2026-12-01/README.md>) | 实跑 4 条命令全部 exit 0（verify3/verify2 各 `--self-test` 与 `--suite … --repo <仓根>`；摘要 `gate+precheck: PASS`，负控 `bad-gate: PASS`） |
| [正式五题的联合可达方向](<../正式五题联合可达方向-2026-12-01/README.md>) | 本环未重放：复现为多步预注册重放（预注册对象 17 件+双侧 sha256），非单命令；收据以页内复现节与原环登记为准 |
| [两线整体独立复验](<../../4-打分细则/两线整体独立复验-2026-12-01/README.md>) | 本环未重放：需私档捕获组与独立求解者流程（页内复现节声明），公开页只发匿名派生与哈希 |
| [数字口径越界边界分账](<../../4-打分细则/数字口径越界边界分账-2026-12-01/README.md>) | 本环未重放：两实装原件不入公开仓（页内边界声明）；公开读者可按 [corpus.json](<../../4-打分细则/数字口径越界边界分账-2026-12-01/corpus.json>) 与结果表核对 |
| [R1-R4第二次盲验](<../../4-打分细则/R1-R4第二次盲验-2026-12-01/README.md>) | 本环未重放：需规则包（私档）；无包访问权读者按页内案清单核对（页内复现节声明） |

上两表实跑的 12-01 命令输出含规范 §11 注记「泄漏词集私件未提供（规范 §11 词集面降级不启用；静态词面照跑）」，为公开克隆的既定降级口径，照登不改。

边界：本节只登记当日命令的可执行性与脚本自报摘要，不认证未公开原件的身份、绑定或内容；复算通过不等于原件通过核验；不新增观测、评分或产品结论。

### 12-07 私档依赖页本机重放登记（作者侧，依赖私档）

2026-12-07 04:15（Asia/Shanghai）作者侧在本机私档上对上表四行「本环未重放」页执行确定性重放，全部通过。公开读者复算面不变：各行「依赖私档/非单命令」的公开口径照旧，本节不改变其公开可复算性定性；逐条断言收据存私档。要点：

| 页 | 重放内容与结果 |
|---|---|
| [正式五题的联合可达方向](<../正式五题联合可达方向-2026-12-01/README.md>) | 两份求解器在钉定提交对象上重跑：解 A 普通/`-O` 双跑逐字节同且与封存 result 一致（sha256 `49e17fdc…`），解 B 同法一致（`904ead9e…`）；封后对账重跑 AGREE（48 项检查 0 失败，与页内一致） |
| [两线整体独立复验](<../../4-打分细则/两线整体独立复验-2026-12-01/README.md>) | 封后对账机具重跑 AGREE（9 项检查 0 流程失败 0 内容分歧） |
| [R1-R4第二次盲验](<../../4-打分细则/R1-R4第二次盲验-2026-12-01/README.md>) | 规则包哈希复验一致（sha256 `28d994c6…`）；对账机具重跑 AGREE（39 项检查 0 流程失败 0 内容分歧，与页内一致） |
| [数字口径越界边界分账](<../../4-打分细则/数字口径越界边界分账-2026-12-01/README.md>) | 两实装原件哈希复验一致（sha256 `39ed6eba…`、`934eb9ec…`），对公开 [corpus.json](<../../4-打分细则/数字口径越界边界分账-2026-12-01/corpus.json>) 25 文档全新执行：25 行逐行与两侧 recorded 结果一致，13 一致/12 分歧计数与页一致；封后对账重跑 AGREE（13 项检查 0 失败） |

边界：本节只登记作者侧私档重放的通过性与计数一致性，不认证未公开原件的身份、绑定或内容；复算通过不等于原件通过核验；不构成受控第三方核验（G8 仍缺）；零新增模型/产品/读取运行（全部为既有冻结输入上的确定性复算）。

### 12-07 判卷隔离复算冒烟登记（HEAD `dbe4838`，干净克隆）

2026-12-07 04:48（Asia/Shanghai）在 HEAD `dbe4838` 的本地干净克隆（`--no-hardlinks`，树净）实跑[判卷隔离与离线判分](<../../4-打分细则/判卷隔离与离线判分-2026-12-04/README.md>) §6 全部复算命令，首次把该页复算面纳入本指南冒烟范围（此前 25 条不含判卷页）。按 §6 顺序：`cp -R ../../../2-用例/lcb-recent-hard-4 case.2780e790`（2026-12-05 勘误后路径）→ `probe_runner.py` 汇总行 `23/23 PASS; blocking failures: []` → `runner.py` 四槽 codex/dsh/doubao/yuanbao 逐槽 `rc=0`、`reward=1 weighted=100.0 passed=4/4`、`canary=True`、`reaped=0`，与 §6 判读段逐项一致。判分对象为仓内 16 份冻结产物（逐文件 SHA 见该页 §7），全部为离线脚本执行，零新增模型/产品/读取运行；判分输出落在克隆临时目录，公开工作树无判分残留。

### 12-07 断档族 73 页内联复算全量冒烟登记（HEAD `d3ca3ac`，干净克隆）

2026-12-07 在 HEAD `d3ca3ac` 的本地干净克隆对全部 73 个带 `reproduce.py` 的页面目录（2026-11-19～11-30 断档族）按**各页 README 自述合同**逐页实跑复算命令，73/73 全过（零新增运行，全部为仓内冻结对象的离线复算）：44 页统一形态 `python3 -B reproduce.py`（含 `-O` 等价）输出与页内 `result.json`／`projection.json`／`aggregate.json` 逐字节同（其中 1 页另跑 `verify_registry.py` 与 `registry-sensitivity.json` 同）；12 摘要页输出计数行与 README 文字数字逐一对应（如「四十派生」=derived 40、「2 原＋28 派生」、「35 个派生」）；[A轨权重敏感性](<../A轨权重敏感性-2026-11-19/README.md>)仓根 `--repo . --check` 复现、[裸模型默认与低档的同分边界](<../裸模型默认与低档的同分边界-2026-11-30/README.md>)与 result.json 逐字节同；[判卷审计-2026-10-24/execution](<../../4-打分细则/判卷审计-2026-10-24/execution/README.md>) before 阶段产出与登记 before.json 逐字节同（71,831B，冻结原 checker 恒等）、after 阶段按其自述验收门 20/20 期望全过 exit0。注记（如实登记）：after 阶段重跑快照与 10-24 登记的 after.json 有 3 叶差异，系 checker 合同演进（现行 checker 输出自 10-27 收紧链起含 `contract_revision` 标签），页面自述验收满足、不构成缺陷、快照按登记不改动。

### 12-07 公开复算面覆盖终盘点（HEAD `d93a20b`）

本指南各登记节覆盖「所列命令可跑」；本节回答覆盖完备性：全仓还有哪些页带内联复算命令、地位如何。机械盘点（公开 md 代码块内联 `python3 … *.py|*.sh` 命令页，排除 `.agents` 与非复算面）共 268 页，分四类：**A 已冒烟 49 页**——指南 A/B 分级表、12-01 处置、12-06/12-07 各冒烟登记、判卷页 §6、断档族 73 个 `reproduce.py` 目录的并集；**B 私档依赖 63 页**——页头自带「依赖私档/原件不入公开仓」等声明（11-13～11-17 捕获溯源族、11-25 观测合同族、可信冻结与判卷回归等），公开读者复算面以各页声明为准，同 12-01 处置表逻辑；**C 未入分级表 88 页**，人工细分四子类：C1 历史内部页约 20（复算/2026-10-24、判卷审计-2026-10-26/27、轻量判卷、判卷回归等，属历史处置不属现行复算主张）、C2 任务说明书约 12（instruction/合同正文）、C3 运行留痕页约 16（批次 README/RECOMPUTE，命令为当时执行记录）、C4 判据分析与观测规范页约 40（11-15 判据分析族、11-19～29 判据敏感性族等，页内命令对公开冻结产物真实可跑）；**D 非复算面 68 页**。C4 类抽验 3 页（[整数除法与测试辨别](<../../5-评测报告/整数除法与测试辨别-2026-11-15/README.md>)、[年级字段与单库等值](<../../5-评测报告/年级字段与单库等值-2026-11-15/README.md>)、[罚款前提与阈值](<../../5-评测报告/罚款前提与阈值-2026-11-15/README.md>)）在干净克隆按页内命令实跑 3/3 全过（verify rc0、test_verify OK、`-O` 同），`verify.py` 输出自带 `analysis_kind=post_hoc_selected_source_execution_not_regrading` 性质声明。边界：本节为覆盖事实登记，不把 C4「可跑但未入 A/B 分级表」升格为已验收主张，B/C 类逐页地位以各页声明为准；零新增模型/产品/读取运行。

### 12-07 报告 §4.66 交叉引用勘误登记

2026-12-07 对[现行报告](<../竞品评测报告-v1.81.md>) §4.66 做交叉引用勘误（无新增运行，详见报告头部 2026-12-07 勘误行）：观察行「§4.59」更正为 §4.55（t2 与 7 请求×2 定义节），解释行「15 事件深链」更正为「7 请求 × 2 run 深链」（15/14 主链属任务 t3，见 §4.56）。改动仅报告内 2 处行内替换＋头部勘误行纯插入；`python3 -I -S -B …/verify_current_printed.py`（上行 row 10 原命令）复跑 exit 0、`printed-fields-match`（56 印出字段全匹配）、`evidence_commit=7b90fd1…` 不变；勘误后 `report_sha256=b83e8940…a3eb7c2b`。上方 12-07 冒烟表与 12-06 登记中的 `5add99c0…` 为各自登记时点的实测收据，按登记不改动原则保留，勘误后以本节新值为准。

### 12-06 机制族复算收据（HEAD `15259cc`）

2026-12-06 00:20（Asia/Shanghai）在提交 `15259cc` 的本地克隆（树净）实跑机制族三包公开复算命令，**8 条全部退出码 0**；全文输出存私档。命令出处：v1.1 与 v2 包命令见[机制重复口径澄清](<../../4-打分细则/机制重复口径澄清-2026-11-12/README.md>)「公开复算与测试」节；[字节门覆盖与蕴含](<../../4-打分细则/字节门覆盖与蕴含-2026-11-19/README.md>)命令见其正文。

| # | 包/页 | 命令 | 退出码 | 输出摘要 |
|---|---|---|:---:|---|
| 1 | v1.1 机制重复口径澄清 | `python3 …/verify.py --root .` | 0 | JSON：`M1_inline_spill_effect_identified=false`、`baseline_commit=38b2e13f…`、`byte_subgate_pass_counts={codex:0, dsh:4}`（与页内「DSH 4/5、Codex 0/5」一致） |
| 2 | v1.1 同上 | 同 1 加 `--output <新路径>` | 0 | 输出文件与命令 1 的 stdout 逐字节一致（`--output` 模式本身不另打 stdout；且输出文件 sha256 恰等于包内被钉 result.json `abb3a4fc…`） |
| 3 | v1.1 测试套 | `PYTHONDONTWRITEBYTECODE=1 python3 …/test_verify.py -v` | 0 | Ran 28 tests, OK |
| 4 | v1.1 测试套 | 同 3 加 `-O` | 0 | Ran 28 tests, OK |
| 5 | v2 机制序列口径v2 | `python3 …/verify.py --root .` | 0 | JSON：`v11_crosscheck.per_slot_s3_equal=true`、`group_b1_max_minus_min_equal=true`、B1 各组极差 `{0,956,0,0,0}`、v1.1 result 钉定 sha256=abb3a4fc…（与页内「逐组全等」一致） |
| 6 | v2 测试套 | `PYTHONDONTWRITEBYTECODE=1 python3 …/test_verify.py` | 0 | Ran 26 tests, OK |
| 7 | v2 测试套 | 同 6 加 `-O` | 0 | Ran 26 tests, OK |
| 8 | 字节门覆盖与蕴含 | `python3 -IB …/verify.py` | 0 | `OK: 15 fixed slots, both implication counterexamples, 4000 optimizer checks`；该命令同时逐文件复验两份机制 README 的 SHA 钉定（钉定对象为提交 `dd5a12f6` 的 Git blob，工作树/后续 HEAD 改动不在该命令校验面） |

边界：本节只登记当日命令的可执行性与脚本自报摘要，不认证未公开原件；v2 README 无独立复现节，命令按包内 `verify.py`/`test_verify.py` 直接运行（包自钉三件套见其页「实现」行）；不改任何包内文件。

## 12-07 冒烟复算登记（HEAD `7322fd0`）

2026-12-07 03:39（Asia/Shanghai）在提交 `7322fd0` 的本地干净克隆（`--no-hardlinks`、工作树 0 改动）实跑主表 9 条命令、现行报告核对命令与 12-01 族 7 条命令，**17 条全部退出码 0**；机制族 8 条命令同克隆再跑**全部退出码 0**（合计 25 条）。下表「关键签名」为执行器逐条断言的期望子串命中；各命令全量摘要与 12-02/12-06 登记同源（命令串逐字节相同，仅 HEAD 不同），逐条断言收据存私档（仅含逐条 PASS/FAIL、第 10 条摘要 JSON、报告 SHA 与汇总，未保存各命令全量 stdout）。口径与边界同 12-02/12-06 节。

| # | 组 | 命令 | 退出码 | 关键签名（执行器断言命中） |
|---|---|---|:---:|---|
| 1-9 | 主表 9 条 | 同 12-06 表第 1-9 行（命令串逐字节相同） | 全 0 | BINDING-DIGEST OK／ENDPOINT-EVIDENCE OK／SELF-TEST OK／USAGE-EVIDENCE OK／NUMBER-PROFILE-PUBLIC SELF-TEST OK／SUPPORT-DOMAIN OK／READENV-EVIDENCE OK／`public_projection_consistent=true`／`artifact_kind=offline_derived_reanalysis` |
| 10 | 现行报告核对 | `python3 -I -S -B …/verify_current_printed.py --root . --report …/竞品评测报告-v1.81.md` | 0 | `printed-fields-match`（56 印出字段全匹配）；`evidence_commit=7b90fd1…`；`report_sha256=5add99c0…`（与 12-06 登记一致，报告未漂移） |
| 11-13 | 12-01 歧义扫描 | `verify.py --self-test`；`--suite suite.json`；加 `--repo <仓根>` | 全 0 | `PASS`；`gate+precheck+controls: PASS` ×2 |
| 14-17 | 12-01 词表 | `verify3/verify2 --self-test`；两者 `--suite … --repo <仓根>` | 全 0 | `PASS` ×2；`gate+precheck: PASS` ×2 |
| 18-19 | v1.1 机制重复口径 | `verify.py --root .`；`--output <新路径>` | 全 0 | `M1_inline_spill_effect_identified=false`；输出文件与包内被钉 result.json 逐字节相等（sha `abb3a4fc…`） |
| 20-21 | v1.1 测试套 | `PYTHONDONTWRITEBYTECODE=1 …/test_verify.py -v`；加 `-O` | 全 0 | `Ran 28 tests, OK` ×2 |
| 22 | v2 机制序列口径 | `verify.py --root .` | 0 | `per_slot_s3_equal=true`（B1 各组极差 `{0,956,0,0,0}`，与 12-06 登记一致） |
| 23-24 | v2 测试套 | `PYTHONDONTWRITEBYTECODE=1 …/test_verify.py`；加 `-O` | 全 0 | `Ran 26 tests, OK` ×2 |
| 25 | 字节门覆盖与蕴含 | `python3 -IB …/verify.py` | 0 | `OK: 15 fixed slots`（含两份机制 README SHA 钉定复验，钉定面同 12-06 注记） |

同克隆附加验证两项：① `ce96273` 移除收据的动态复验——干净克隆内 grep（`*.md`/`*.json`/`*.py` 三类扩展）`bench-window-close` 命中 0 且 `.agents/skills/bench-window-close/SKILL.md` 路径不存在（12-06 该项为源树静态验证，本环首次在干净克隆动态复验，收口该提交「无动态冒烟收据」的遗留）；② 现行报告 SHA-256=5add99c0… 与 12-06 登记逐字符一致。12-01 族另四页仍未重放，原因同上方 12-06 表（多步预注册重放/私档依赖/原件不入公开仓），无变化。

边界：本节只登记当日命令的可执行性与执行器断言的签名命中，不认证未公开原件、不新增观测或产品结论；25 条命令均为指南既有公开命令，零新增运行。

## 12-08 冒烟复算登记（HEAD `60d8307`）

2026-12-08 02:24（Asia/Shanghai）在提交 `60d8307` 的本地干净克隆（`--no-hardlinks`、工作树 0 改动）实跑上方 12-07 节同清单 25 条命令（主表 9＋现行报告核对＋12-01 族 7＋机制族 8，命令串逐字节相同仅 HEAD 不同）**全部退出码 0**、关键签名逐条断言命中；同克隆再跑[判卷隔离与离线判分](<../../4-打分细则/判卷隔离与离线判分-2026-12-04/README.md>) §6 两条（`probes/probe_runner.py` 汇总行 `23/23 PASS`、`runner.py` 四槽 `rc=0 reward=1 weighted=100.0 passed=4/4 canary=True reaped=0`），合计 **27 条全过**。要点：第 10 条 `report_sha256=b83e8940…` 与 12-07 勘误登记节一致（报告未漂移）；第 19 条 `--output` 新路径输出与包内被钉 result.json 逐字节相等（sha `abb3a4fc…`）。执行注记（如实登记）：作者侧执行器首跑有两类自误——签名断言误用 12-06 表的人读 `k=v` 摘要形态而脚本实际输出 pretty-JSON 键值形态（8、9、10、18、22 条），及 `--repo .` 相对页面目录而非仓根（13、16、17 条）；另重复运行触发两处 write-once 保护（第 19 条输出文件与判卷 receipts 收据）。全部为执行器侧问题，修正断言形态与指向、清理残留后重跑即全过；被测命令本身零失败、仓库零改动。同日早前本窗对导览层/口径页/数字核查页的 6 次推送（`1b0a459`→`0908646`）均为插入式导航与新页，不触碰任何复算脚本与冻结对象（独审逐提交核对成立），本节收据即为该批改动后复算面仍全绿的直接实测（实跑树为 `60d8307`；其后 `0908646` 系数字核查页 4 处呈现层行内补注，不在上述 27 条命令输入面）。逐条断言收据存私档。边界：本节只登记当日命令的可执行性与执行器断言的签名命中，不认证未公开原件、不新增观测或产品结论；27 条命令均为指南既有公开命令，零新增运行。

## 现行报告成绩表：从公开留存票核对数值

要核[现行报告 §3](<../竞品评测报告-v1.81.md#3-正式成绩25-格均-n1>)，在包含 `7b90fd1ce4ce6a6823055216552515bc9a118ce5` 及其所需对象的本地克隆根目录运行（Python 3.9+ 与 Git）：

```bash
python3 -I -S -B '5-评测报告/公开复算指南-2026-11-23/verify_current_printed.py' --root . --report '5-评测报告/竞品评测报告-v1.81.md'
```

[此命令](<verify_current_printed.py>)对照固定公开提交里的来源账、六组准入表和 25 张评分留存票，读取 `--report` 指向的普通文件并输出其 SHA-256；不会因文件不支持或有差异而换回历史版。退出 0 表示匹配 **56 个印出的数字字段**：25 个题分、19 个通过数/总项数比、5 个 W 逐题达标位、5 个达标题数、2 个 A 分数合计。另有 6 个题内分数比、20 个逐题达标位、3 个合计未印出，不当作 0 或覆盖通过。退出 2 表示本地证据对象不可用或不合绑定，3 表示报告文件或模板不支持，4 表示模板内数值不符；命令本身不会联网补对象。

**只核受支持的 §3 Markdown 源模板，不核网页实际渲染、文字理由、原件身份、历史判卷运行或外部复验。** 旧证据仍分 20 张可用公开指针匹配但非全量历史复验、5 张历史复验不完整。[旧正式行核验](<../正式行复核-2026-11-05/README.md>)的版本与范围不变；新入口不计入上面的历史九条登记，不增加评分或改变正式 25 格。

### 补充（2026-12-02）：取位能保住什么、丢掉什么

同样 56 个印出字段，若只用印刷小数，能保住的是符号与大小顺序，保不住的是精确差值与原分数：A 两臂分数合计的精确差是 `20/27`（均值差 `4/27`），逐格印出小数相加却得 `37/50`；B 轨对应 `−5225/27` 与印出和 `−4838/25`。引用差值请用留存票里的精确分数，不要把印刷小数相加。整数显示下 A 两臂均值同为 89、差为 0，是取位造成的伪平局；取位到 1 位小数起值唯一，但原「通过数/总项数」仍不可反推（25 格里 13 格、放宽到 1..27 分母时 18 格存在成对歧义）；只印合计而不印分母时，A 有 4 组、B 有 221 组五项成绩与同一组合计相容。25 格的印刷小数在两条常见舍入规则下都能重现，所以相符不能反推历史生成器用了哪条规则。以上为同一 33 个公开角色在 `37f4d76` 的离线推算与合成全域枚举，已由非作者独立复算；不改 25 格、历史分数或任何印刷值，也不推断评分表未写明的扣分原因。
