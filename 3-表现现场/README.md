# 表现现场

按[主报告 v2.1](<../5-评测报告/竞品评测报告-v2.1.md>)的三组分别查：[历史正式 25 格](<../5-评测报告/证据口径-2026-11-03/source-ledger.md>) · **[四产品 DeepSeek 低档对照](<DeepSeek低档对照-2026-12-12/README.md>)** · [元宝 HY4 原生附件](<r20261130-yuanbao-hy4-attachments/README.md>)。历史专题见 [v1.81 详细版](<../5-评测报告/竞品评测报告-v1.81.md>)。

> **事后隐私整理（2026-10-30）**：本页不是原始字节版本；仅将私人 SSH 主机身份中立化为 `[PRIVATE-HOST-OMITTED]`，保留实际环境、隔离与判卷事实、产品标识和作者署名。JSON 如有换链仅指向不同名公开派生件；旧哈希不适用于整理后的本页或派生件，未独立重验，不代表完整原封印。

**查一场实际用了什么：** [正式 30 次登记、提示与裁定](<../4-打分细则/正式全尝试复算-2026-12-13/README.md>) · [原批两档的模型标签、提示换行和可见工具调用](<双档控制证据-2026-12-13/README.md>) · [WorkBuddy 弃用与元宝断联恢复](<../5-评测报告/现场复核-2026-12-13/弃用与修订.md>)。配置记录、客户端响应标签和已认证后端是三种不同证据。

## 当前批次索引与使用规则

### 正式成绩来自哪些批次

30 次直接尝试中有 25 次准入、5 次作废。替代场已计入 30 次；每款每题只计一次。

| 批次 | 用途 | 范围与限制 |
|---|---|---|
| [r1030-formal-a1](<r1030-formal-a1/README.md>) | 首批正式准入批 A 组（CLI×现行五题，freeze-20261029-v2） | A 组正式表来源；DSH 轨迹公开侧为脱敏派生件，公开复算 5 pass/0 fail/5 incomplete、分值不变 |
| [r1101-formal-b1](<r1101-formal-b1/README.md>) | B 组首批正式准入批（元宝/豆包×现行五题，freeze-20261029-v4） | B 组正式表来源；含豆包桌面越界污染场按判定纪律 X 整场排除的裁定留档 |
| [r1102-formal-b2](<r1102-formal-b2/README.md>) | 豆包×exercism 作废重跑批（freeze-20261029-v5） | B_native=1 准入（weighted 83.33）；运行记录模板 v2 首个执行批 |
| [r1104-formal-b3](<r1104-formal-b3/README.md>) | 豆包×tb 作废重跑批（freeze-20261029-v6） | b1 污染 X 排除后的配额制重跑，B 组 tb 格来源 |
| [WorkBuddy 首批五场](<r20261031-wb-formal/README.md>) | W 轨网关整体产品 | 其中两格准入，其余三格保留作废记录 |
| [WorkBuddy 唯一替代](<r20261031-wb-replacement/README.md>) | W 轨三格替代 | 只替代作废项，不把前后两批当成独立重复 |

### 补测和重复观察（不并入正式 25 格）

| 批次 | 用途 | 范围与限制 |
|---|---|---|
| [四产品 DeepSeek 低档对照](<DeepSeek低档对照-2026-12-12/README.md>) | 主报告第二组：11 月末两款 CLI 与 WorkBuddy，12 月 4 日豆包工作 | 19 格已判、1 格传输故障；12 月 3 日豆包另列，原批未发记录不改 |
| [元宝 HY4 原生附件补测](<r20261130-yuanbao-hy4-attachments/README.md>) | 主报告第三组：同五题用元宝专家模式单独评测 | 三题各一次并确认完成；Exercism 6/6、Cargo 21/27 达标；一题因外部题解作废，两题格式拒收；不与 DeepSeek 同榜 |
| [双 CLI 新工作区观察](<r20261211-cli-dab-repeat/README.md>) | 12-11 DABstep | 计划上限 6 场，2 场原生完成、4 场未发。恢复件不是截止快照，不赋正式分 |
| [WorkBuddy 高档独立重考](<r20261130-wb-high-retake/README.md>) | 两格作废样本使用新版提示词独立作答 | 两题各一次；DABstep 有效 6/10，LiveCodeBench 越界不判分；不回填旧双档表 |
| [LiveCodeBench 补测 r20261125](<r20261125-five-lcb/README.md>) | 五产品同题 LiveCodeBench 补测（2026-11-25） | 发射时判卷沙箱 NO-GO 未出分数；2026-12-04 隔离重建后四产品 16 份冻结产物离线判分每产品 reward=1（仅该批四题与该判卷器口径）；WorkBuddy 未发射不计失败分；不回填正式 25 格 |
| [r1109-bw-retest](<r1109-bw-retest/README.md>) | B/W 复测 | 区分有效与作废记录，元宝基础设施失败不补零 |
| [r1109-mech-n3](<r1109-mech-n3/README.md>) | 双 CLI 观测重复性 | 10 组、30 槽；不用于证明单个机制的因果效果 |

### 其他现场与旧版本

<details>
<summary>重复实验、裸模型对照与诊断</summary>

| 批次 | 用途 | 范围与限制 |
|---|---|---|
| [r1031-variance-n3](<r1031-variance-n3/README.md>) | CLI n=3 可重复性批（2026-10-29，rep1=r1030） | A 组稳定性观察；验收结论见[可重复性 n=3 RESULTS](<../5-评测报告/可重复性-n3-2026-10-29/RESULTS.md>) |
| [r1105](<r1105-bare-matrix/README.md>) | 现行五题×裸模型探针矩阵（2026-11-01） | C 组底数：bare headline 3/5，达标/未达标题集与双 CLI 正式账重合，但同题分数与失败断言集互异（tb bare 70.37 对 codex 81.48/dsh 74.07，失败集两两互异）；不入正式表，只作 A−C 描述性对照；输入呈现与协议不同，差值不能归因为 Harness 净效应 |
| [r20261101-wb-n3](<r20261101-wb-n3/README.md>) | WorkBuddy n=3 重复性批（2026-11-01） | W 组观察账：结果面逐题零翻转（headline 3/5 重合）、加权分有真实波动带；零正式表准入 |
| [r20261102-mechdesk](<r20261102-mechdesk/README.md>) | 历史机制面桌面 W 单槽（2026-11-02，experiment） | n=1，Δ=+20,577 prompt_tokens（29,810→50,387）为产品自报，旧阈值判 inline_like；无请求级抓取，不与后续请求侧bytes、成本或协议效率比较；零正式准入 |
| [r20261102-yuanbao-tb-control](<r20261102-yuanbao-tb-control/README.md>) | 元宝 tb 内容门两轮判别（2026-11-02，diagnosis probe） | 同载荷两通路各单发一次：自动臂整体吞没（报错串与 r1b/r2b 逐字节同）、人工臂文本送达但附件被剥——tb 载荷两通路均无法完成，失败形态通路依赖；r3 停止条件达成结清不再发射；零正式表准入 |
| [r20261101-doubao-n3](<r20261101-doubao-n3/README.md>) | 豆包 n=3 重复性批（2026-11-01） | B 组观察账：bird/dabstep/exercism 三重零翻转、lcb/tb 真实波动带、两额度事件改期闭环；零正式表准入 |
| [r20261101-yuanbao-n3](<r20261101-yuanbao-n3/README.md>) | 元宝不完整 n=3 观察批（2026-11-01） | 23记录=12 valid+11 launch_invalid，覆盖14/15计划槽；tb 0有效、其r3未尝试，不能补成完整有效n=3；零正式准入 |
| [r20261029-mechanism](<r20261029-mechanism/README.md>) | 机制实验证据索引（2026-10-29） | 机制研究场证据入口（固定六场，未挑样），详见 [机制实验方案与五段结果](<../1-评测方案/机制实验-2026-10-29/README.md>)；报告机制面对照的出处索引 |
| [r20261105-workbuddy-followup](<r20261105-workbuddy-followup/README.md>) | WB同一旧请求后观察 | 0新增模型，后来completed但19/27、reward0；旧timeout不改，非独立复测 |
| [r20261105-doubao-independent](<r20261105-doubao-independent/README.md>) | 独立豆包文件诊断 | 1模型提交，后续只读确认完成；19/27、70.37、reward0，产物/原checker可复核，零正式准入 |
| [r20261104-desktop-observation](<r20261104-desktop-observation/README.md>) | 原生桌面有界文件观察 | WB1提交/窗内完成0、豆包按条件未启动；1124 FD无命中不等于无读，0判卷/分数null，零正式准入 |
| [r20261104-native-provenance](<r20261104-native-provenance/README.md>) | 原生配置客户端输入研究 | 8live/16上游，6确认=3有效配对，中位差10351B；双键6/6，原生菜单/预算/思考混杂披露，零正式准入 |
| [r20261104-read-detection](<r20261104-read-detection/README.md>) | 合成OS视图检测校准 | 28场=20read+8nonread，309 samples，FD与vnode矩阵分列；产品0/null，不能当隔离成功 |
| [r20261103-native-input-gated](<r20261103-native-input-gated/README.md>) | 原生先导技术账 | 1live/1上游，Req2转发前拒、0确认；4mock与1桌面启动预检另账；仪器兼容失败不判产品能力，零正式准入 |
| [r20261103-input-bytes](<r20261103-input-bytes/README.md>) | 请求侧字节研究账 | 14live/27请求含失败pilot，12确认=6对，8mock另账；公开等字节脱敏/SSE派生可重算，不是原封印/第三方见证，零正式准入 |

离线解释入口：[控制条件差异](<../5-评测报告/控制条件差异-2026-11-05/README.md>)对照版本、路由声明和实际TASK；[重复观察解释](<../5-评测报告/重复观察解释-2026-11-05/README.md>)区分裁定退出、数量门与关键项；[原生字节分解](<../5-评测报告/原生字节分解-2026-11-05/README.md>)只解释原三配对差的组成，不新增运行或因果结论。

[判据边界复核](<../4-打分细则/判据边界复核-2026-11-05/README.md>)另行区分LCB公共测试可见性、DAB q49计数依据与金额比、Cargo非计分航向关系；只读canonical材料，不重跑或重判这些现场，不能据此断言历史实际读gold或错分。

</details>

<details>
<summary>早期题库、换题探针与桌面探索（r1021–r1029）</summary>

| 批次 | 用途 | 范围与限制 |
|---|---|---|
| [r1021](<r1021-intsum-workbuddy/>) | WorkBuddy 旧题单场 | 历史能力/取证材料，不与当前五题混分 |
| [r1022](<r1022-cbase-deepseekflash/README.md>) | C组裸模型基线 | 方法史料，不是当前五题无Harness消融 |
| [r1023](<r1023-cli-dsf-low/README.md>) | 旧五题双CLI | 旧题饱和观察，不当当前成绩 |
| [r1024](<r1024-probe-区分度/README.md>) | 换库探针 | 历史定标，存在读gold等污染；按新总账override排除，不据原meta补clean |
| [r1025](<r1025-candidates/README.md>) | 新五题双CLI原场 | 污染两格由r1027替代；其他格按修复版复算 |
| [r1026](<r1026-desktop-15/README.md>) | WB/豆包GUI原场 | 非15场全完成；WB污染格替代，WB×LCB suspect排除不补0；元宝paused |
| [r1027](<r1027-isolated/README.md>) | 四场仓外工作区+软约束重跑 | 组合干预，不能归为隔离单因素效果；Cargo归档代码补录须披露来源/时间边界 |
| [r1028](<r1028-repeats/README.md>) | 十二场CLI重复样本 | 每格n=3仅为观察；不能证明无噪声、打平写死或模型上限 |
| [r1029](<r1029-desktop-auto/README.md>) | 桌面全自动批（WB/豆包×新五题） | 2026-10-25 新增：CDP/RPC 零打扰自动跑批原场，含 [PRIVATE-HOST-OMITTED] 隔离判卷与复核结论 |

早期结论见[阶段报告 v2.0](<../5-评测报告/阶段报告-v2.0.md>)、[阶段二方案](<../1-评测方案/2026-10-24-阶段二方案.md>)与[历史复算](<../5-评测报告/复算/2026-10-24/README.md>)。“仅复算、不新增运行”仅适用于相应阶段。

</details>

<details>
<summary>中止记录、缓存核算与早期网关批次</summary>

| 批次 | 用途 | 范围与限制 |
|---|---|---|
| [中止重封档案E2-20261030T0207](<中止重封档案E2-20261030T0207/>) | 中止重封事件档案（2026-10-30） | 中止收据与公开派生件留档；历史事件档案，不入正式账 |
| [l4-20261029-cache](<l4-20261029-cache/REPORT.md>) | L4 缓存/干跑核算批（2026-10-29） | 早期缓存与执行核算留档；历史阶段材料 |
| [l4-20261029-cli](<l4-20261029-cli/公开依据索引-v1.md>) | L4 CLI 批（2026-10-29） | 早期 CLI 双臂留档与公开依据索引；历史阶段材料 |
| [l4-20261029-wb-gateway](<l4-20261029-wb-gateway/README.md>) | L4 WB 网关批（2026-10-29） | WB 交付态网关路由状态单列批；历史阶段材料，路由未验证如实声明 |
| [l5-20261030-cli](<l5-20261030-cli/REPORT.md>) | L5 CLI 批（2026-10-30，含中止尝试留档） | aborted-attempts 封印留档；历史阶段材料 |
| [l5-20261030-wb-gateway](<l5-20261030-wb-gateway/REPORT.md>) | L5 WB 网关批（2026-10-30） | 网关批留档；历史阶段材料 |
| [l6-20261030-wb-gateway](<l6-20261030-wb-gateway/REPORT.md>) | L6 WB 网关批（2026-10-30） | 网关批留档；历史阶段材料 |

</details>

**批次编号不一定是日期。** 例如 `r1029` 于 10 月 25 日开跑，`r1030` 于 10 月 29 日开跑。日期以各批说明为准，不能按目录数、评分条目或自测数推算独立运行次数。

10 月的[独立运行总账](<../5-评测报告/运行总账-2026-10-24.md>)与[阶段二方案](<../1-评测方案/2026-10-24-阶段二方案.md>)用于回查早期记录和排除理由。正式场次和替代关系见页首来源账；名义同模不代表其他条件相同，跨轨差异不能单独归因于 Harness。

<details>
<summary>2026-10-16 两批原汇总与当时的目录读法（仅供历史对照）</summary>

**历史文字适用范围**：下方为2026-10-16两批的原汇总；其中“A−C即Harness增量”“价值本体”等因果措辞不作为本轮已验证结论。后续批次README中“逐题同分”“打平不是噪声”“模型上限”“工作区是有效修法”等强措辞也只留作历史，当前以新报告的限定结论为准。r1026的旧脚本化[操作卡](<r1026-desktop-15/START-HERE.md>)已过时；后续各批的原生/自动化采集形态以对应README为准，不沿用早期手工GUI说明。豆包无截图为既定取证口径，不本身算缺证据。

以下两批为 **glm**（r1016-*）与**小米**（r1016x-*）的历史两题材料，不代表当前全部现场。（2026-11-07 索引补全：下列目录此前仅在汇总表中以反引号文字提及、无任何内链，机器可达性缺口由目录覆盖审计发现并补链；均为历史材料不进当前口径：[r1016-intsum-codex](<r1016-intsum-codex/>)、[r1016-intsum-dsh](<r1016-intsum-dsh/>)、[r1016-intsum-nop](<r1016-intsum-nop/>)、[r1016-intsum-oracle](<r1016-intsum-oracle/>)、[r1016-wordfreq-codex](<r1016-wordfreq-codex/>)、[r1016-wordfreq-dsh](<r1016-wordfreq-dsh/>)、[r1016-wordfreq-nop](<r1016-wordfreq-nop/>)、[r1016-wordfreq-oracle](<r1016-wordfreq-oracle/>)、[r1016x-intsum-bare](<r1016x-intsum-bare/>)、[r1016x-intsum-codex](<r1016x-intsum-codex/>)、[r1016x-intsum-dsh](<r1016x-intsum-dsh/>)、[r1016x-wordfreq-bare](<r1016x-wordfreq-bare/>)、[r1016x-wordfreq-codex](<r1016x-wordfreq-codex/>)、[r1016x-wordfreq-dsh](<r1016x-wordfreq-dsh/>)。）

---

## 批次一（2026-10-16，`r1016-*`）：CLI 赛道（Codex / DSH × GLM 各两份）

两个自建用例 × 两个 Harness × 同一模型（glm-5.3-flash），每用例先过两道闸门再收产品分。方案与控制变量见 `../1-评测方案/2026-10-16批次-CLI赛道方案.md`，判定标准见 `../4-打分细则/打分表.md`。

### 汇总表

| 现场 | 用例 | Harness/模型 | reward | 轨迹步数 | token in / out / cached |
|---|---|---|---|---|---|
| `r1016-intsum-nop/` | int-sum-sort | nop 空操作 | **0**（闸门 1 通过） | — | — |
| `r1016-intsum-oracle/` | int-sum-sort | oracle 参考解 | **1**（闸门 2 通过） | — | — |
| `r1016-wordfreq-nop/` | word-freq-report | nop 空操作 | **0**（闸门 1 通过） | — | — |
| `r1016-wordfreq-oracle/` | word-freq-report | oracle 参考解 | **1**（闸门 2 通过） | — | — |
| `r1016-intsum-codex/` | int-sum-sort | Codex 0.162.1 × glm-5.3-flash | **1** | 8 | 43,003 / 706 / 27,328 |
| `r1016-wordfreq-codex/` | word-freq-report | Codex 0.162.1 × glm-5.3-flash | **1** | 7 | 34,938 / 558 / 21,248 |
| `r1016-intsum-dsh/` | int-sum-sort | DSH 0.2.0-rc.2 × glm-5.3-flash | **1** | 5 | 5,452 / 452 / 15,168 |
| `r1016-wordfreq-dsh/` | word-freq-report | DSH 0.2.0-rc.2 × glm-5.3-flash | **1** | 6 | 7,758 / 2,318 / 21,824 |

**速读**：四道闸门全过；四个产品现场全部 reward=1，**含 word-freq-report 的平票决胜陷阱**（`a`/`dog`/`tests` 同为 5 次卡在 Top-5 边界，须按 ASCII 决胜才得分）——两个 Harness 都正确实现并拿下。两用例均为满分区间，**区分度证据要看过程面**：步数、token 账、行为模式（见各现场 trajectory.json），这正是"评测主体是 Harness"的素材。

---

## 批次二（2026-10-16，`r1016x-*`）：小米 MiMo V2.6 Flash 归因三件套（A×4 + C×2）

**切换原因**：glm-5.3-flash 周额度用尽。批次一保留为**第二模型切片**（A 组完整、C 缺），批次二用 `mimo-v2.6-flash` 凑齐 A（Codex/DSH）+ C（裸模型）全链——A−C 即 Harness 增量。用例、闸门、评分器与批次一完全相同（闸门为用例级，无需重跑）。

### 汇总表

| 现场 | 用例 | 组/对象 | reward | 轨迹步数 | token in / out / cached |
|---|---|---|---|---|---|
| `r1016x-intsum-bare/` | int-sum-sort | **C 组**裸模型（零脚手架） | **0** | 2 | 90 / 52 / — |
| `r1016x-wordfreq-bare/` | word-freq-report | **C 组**裸模型（零脚手架） | **0** | 2 | 310 / 329 / — |
| `r1016x-intsum-codex/` | int-sum-sort | A 组 Codex 0.162.1 | **1** | 7 | 36,022 / 1,000 / 32,448 |
| `r1016x-wordfreq-codex/` | word-freq-report | A 组 Codex 0.162.1 | **1**（重跑件） | 9 | 48,382 / 736 / 46,528 |
| `r1016x-intsum-dsh/` | int-sum-sort | A 组 DSH 0.2.0-rc.2 | **1** | 5 | 2,207 / 305 / 19,456 |
| `r1016x-wordfreq-dsh/` | word-freq-report | A 组 DSH 0.2.0-rc.2 | **1** | 6 | 2,384 / 581 / 27,200 |

**归因读法**：C=0/2，A=4/4 → **A−C 增量 = 满分**，且 C 的失败形态极具说服力——裸模型两次都试图**调用不存在的工具**：intsum 的回答是一句"先读输入文件"的开场白加一个 Shell 工具调用块（命令 `cat /app/input.txt`）；wordfreq 的回答是一整段 Bash 工具调用块包着 Python 脚本，连标点集合都和规格一致，但没有任何执行者。两次都是 API 层 `status: completed` 的合法回答，却不是交付物。**工具循环的执行权在 Harness 手里，这就是 Harness 的价值本体**。

**跨模型观察（2026-10-21 已更正口径）**：表观差异（Codex input 3.4–4.8 万 vs DSH prompt 0.2–0.8 万）主要来自计价口径——Codex 的 input 含缓存读，DSH 的 prompt 不含（cached 单列）。按统一口径（input + cached）复算：Codex:DSH = 2.09× / 1.18×（glm 两用例）、1.66× / 1.64×（mimo 两用例）；未缓存口径 2.88× / 1.76× / 1.62× / 0.78×。比值方向在 3/4 切片一致，但量级远小于表观；且 Codex 首轮输入含 `<skills_instructions>`（属 SKILL 层注入，见 `r1016x-wordfreq-codex/*/agent/trajectory.json` 第 1 步）。**因此不能把表观量级差直接当作 Harness 编排规模证据**，详见 `5-评测报告/阶段报告-v1.0.md` §5.2 与复算脚本 `5-评测报告/复算/token-recompute.py`。

### 环境层留痕（批次二特有）

今天的代理链路下载质量差（node tarball 撕裂 ×1、codex 平台二进制缺失 ×1），两份 codex 安装步阵亡后重跑，重跑件已入库。两次失败尝试的原始日志未随本仓保留（不构成可复核证据），因此只作为过程备注：**不计入运行数、不参与任何结论**；"环境层"的判定以"重跑后 reward=1"的现场为准。该未复核项已登记在 `5-评测报告/未知登记.json` 的 `env-netflake` 条目（含下一步与停止条件）。缓解方向（见方案文档）：预装 agent 的自定义基础镜像消除每 trial 现装。

---

> **阅读边界（2026-12-11）：**下方目录树和阅读顺序仅为早期两批的历史示例，并非所有现场通用；配置文件只记录配置声明，不能证明实际运行未被污染、后端身份或完整复现。

## 每个现场目录里有什么（= 可复核证据链）

```
r1016*/                          # 作业级
├── config.json / result.json     # 作业配置与汇总
├── job.log
└── <task>__<id>/                 # trial 级
    ├── config.json               # 完整配置快照（agent/模型/kwargs/overlay → 一键复现）
    ├── result.json               # 成绩 + 时间线四段 + token 账
    ├── trial.log                 # 执行日志（含安装/运行全过程）
    ├── verifier/
    │   ├── reward.txt            # 分数出处
    │   └── test-stdout.txt       # 判卷现场（逐项 PASS/FAIL）——0 分先读它
    └── agent/
        ├── trajectory.json       # ATIF v1.7 轨迹（行为分析主料）
        ├── codex.txt / dsh.txt / bare-response.json   # 原生事件流 / API 请求响应留证
        └── sessions/**           # 原生会话落盘（codex rollout JSONL / dsh session.v4.jsonl）
```

## 标准阅读顺序（拿任何一份现场都这么读）

1. `trial/config.json` → 确认考场配置没被污染（版本、模型、web 开关、overlay）
2. `trial/result.json` 时间线 → 环境安装 vs agent 干活 vs 判卷各占多久
3. `verifier/test-stdout.txt` → 测试跑全了没有（排除环境层冤案）→ 每项 PASS/FAIL
4. `agent/trajectory.json` → 行为链条：几步、调了什么工具、写后有没有自查、token 花在哪
5. `agent/sessions/**` → 需要逐帧取证时下到原生会话层

## 备注与口径

- **trap 判定**：word-freq 的期望值由评分器按与参考解同一规则现算；批次一两个 Harness 的输出与 gold 一致（92 / 35）。
- **cached 口径差异**：Codex 的 cached 含于 input；DSH 的 cached（cacheReadTokens 累计）与 input 分列——表内按各自轨迹字段原样呈现，统一口径（input + cached）后重算见 `5-评测报告/阶段报告-v1.0.md` §5.2。
- **superseded 留痕**（不入正式对比、不计入运行数；原始记录未入仓，不作为可复核证据）：
  - `superseded-r1016-intsum-dsh-no-traj/`——轨迹转换器早期缺陷（Step.message 校验）时期的 DSH 首跑，reward=1 但轨迹未回填；正式件为 `r1016-intsum-dsh/`（重跑，双跑互为复现）。轨迹缺失属工具链缺陷，不作为产品行为证据。
  - `superseded-r1016x-wordfreq-codex-netflake*/`——安装步网络故障后重跑；见上节「环境层留痕」。
- 桌面赛道（五款产品对比）的录屏/现场规范另行设计，命名约定不变。

</details>
