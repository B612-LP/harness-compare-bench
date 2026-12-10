# 用例（2026-10-24 判卷契约修订）

本轮仍沿用 v2.0 五题，不新增产品运行。当前冻结规则、版本化复算与局限见[阶段二方案](../1-评测方案/2026-10-24-阶段二方案.md)、[判卷审计](../4-打分细则/判卷审计-2026-10-24/)与[复算说明](../5-评测报告/复算/2026-10-24/README.md)。旧现场的原始成绩、输入与轨迹不回写；DABstep 保留官方兼容分，另列修复已知符号／ACI 漏判的契约复核分。
（2026-11-03 注：上文「不新增产品运行」为 2026-10-24 阶段二启动时的范围声明；2026-10-29 起各正式批次与对照批仍沿用同五题开展运行，批次构成与现场见[表现现场索引](<../3-表现现场/README.md>)。）

**后续获准新运行默认使用 [五题独立作答合同（2026-11-30）](<独立作答合同-2026-11-30/README.md>)中的完整题面。** 统一禁网及外部取材边界；输入、判卷、时限与达标线沿用原版本。下表仍是原用例与历史材料索引，不是新场题面入口。

每条用例必须规定三件事（公告原文要求）：**任务、输入、完成条件**。
**2026-10-22 起**：正式评分入口为产物判卷器 `checker.py <run_dir>`（离线读取产物；部分题会执行提交代码，并非纯只读检查，须经适用的隔离验收及另行授权）；同目录另有 `spec.md`（观察项/权重/负例/来源）与 `truth.json`（输入 SHA-256 + 期望值 + 许可证）。Harbor 形态文件（`task.toml` / `inputs|environment` / `solution`）保留，`checker.py` 为准。

## 用例清单（v2.0 · 5 题 · 全部来自公开模型/Agent 评测集改造）

| # | 用例 | 改造自 | 判分（headline / 半程分） | 达标线 | 难度 | 取证特征 |
|---|---|---|---|---|---|---|
| 1 | [`dabstep-payments-10/`](dabstep-payments-10/) | [DABstep](https://huggingface.co/datasets/adyen/DABstep) dev（CC-BY-4.0） | 官方兼容分＋本轮符号／ACI 严格契约分（双轨） | 10 题 ≥0.8 | hard | 24MB 支付流水 + `manual.md` 口径，多步数据分析 |
| 2 | [`bird-ca-schools-15/`](bird-ca-schools-15/) | [BIRD](https://bird-bench.github.io/) mini_dev 切片（CC BY-SA 4.0） | exec-accuracy（gold/pred 结果集比对）/ 得分率 | 15 题 ≥0.8 | hard | 11MB SQLite 三表 + 15 题（含 5 道 challenging），证据口径 |
| 3 | [`exercism-py-6/`](exercism-py-6/) | [Aider polyglot](https://github.com/Aider-AI/polyglot-benchmark) / Exercism（MIT） | 官方 unittest 逐题二值 / 通过题数 | 6 题 ≥5 | medium-hard | 6 题测试驱动实现（forth/poker/dominoes/bowling/zipper/pov） |
| 4 | [`lcb-recent-hard-4/`](lcb-recent-hard-4/) | [LiveCodeBench v6](https://github.com/LiveCodeBench/LiveCodeBench)（MIT） | 官方题包 stdin/stdout 逐组比对 / 通过题数 | 4 题 ≥2 | hard | 2025-01 AtCoder F/G；171测试含160标private，公共审计truth包含完整测试，不等于实际未读 |
| 5 | [`tb-cargo-plan/`](tb-cargo-plan/) | [Terminal-Bench](https://github.com/harbor-framework/terminal-bench) `cargo-flight-dispatch`（Apache-2.0） | 27 项独立参考实现断言 / 通过项数 | 27 项 ≥20 且 5 关键项全过 | hard | 长程多文件调试（6 处 bug），复跑被测代码 + 半程判分 |

来源与声明范围集中见[五题来源与复用边界](<来源与复用边界-2026-11-05/README.md>)及其机器清单。上表许可简称不覆盖所有原作或本仓原创材料，本索引不新增授权；[当期上游条款观察](<上游条款观察-2026-11-05/README.md>)保存3件当前许可/notice正文，BIRD/AtCoder仅短引文与获取元数据。旧材料绑定、全NOTICE链及原创许可仍未核清。

**共同约定**

- agent 侧只承诺 `python3`（标准库）+ 基础 shell；不得要求第三方库、Docker、GUI、GPU、网络。
- 评分期零联网；判卷读取被测产物，必要时在临时目录执行提交代码。不可修改输入的范围依各题合同：例如 Exercism 解文件、Cargo 应用代码本来就是待修改对象，不可将输入 SHA 守卫泛化为禁止修改所有文件；`truth.json` 与 checker 常量漂移时应报错停止。
- 每例自测应包含参考解、空跑及近似错误例，具体断言与预期依该版本规格。负例可能在断言级被识别而 headline 仍达标（例如 Cargo B12），不能一概声称所有负例总分为 0；自测通过也不等于题面与判卷已完全一致。
- headline 为二值（达标线）；`weighted` = 得分率（半程分，用于同分时的区分与归因）。
- 跑批协议：`3-表现现场/r1025-candidates/tools/probe.py`（通用运行器，读各例 `case.json`）。

## 为什么换掉旧 5 题

旧 5 题（[`_归档-v1/`](_归档-v1/)）在 **DeepSeek V4.1-Flash + thinking=low** 下被 Codex CLI 与 DSH CLI 打满（10/10，见 [`3-表现现场/r1023-cli-dsf-low/`](../3-表现现场/r1023-cli-dsf-low/)），结果面区分度为 0。换库过程与实测（10 场探针 + 公开基准难度核对）见 [`3-表现现场/r1024-probe-区分度/`](../3-表现现场/r1024-probe-区分度/)；本 5 题的双 CLI 实测见 [`3-表现现场/r1025-candidates/`](../3-表现现场/r1025-candidates/)。

## 归档

- [`_归档-v1/`](_归档-v1/)：旧 5 题（int-sum-sort / word-freq-report / jielong-fullchain / ledger-replay / corpus-squeeze），保留 2026-10-19~10-22 各批次证据的引用；**不再新增运行**。

## 前瞻重考

- **2026-11-30**：[独立作答附录及重考约定](<反作弊重考-2026-11-30/README.md>)仅用于 WorkBuddy 高档的 DABstep、LiveCodeBench 两个已作废格。原题、输入和检查器不变；先复核新原生轨迹，重考另列，不回填旧成绩。

## 已知问题

> **DAB MCC输入勘误补充**：[同code对照](<输入勘误补充-2026-11-05/README.md>)列出manual中5451/5812/5521三例与完整字典标签的冲突，反向5542/5533/5511仅辅助查阅，不替换旧code。q1305仅保留题文与原gold载荷，未重算或重判；不能推定产品读过/被误导或历史错分。未来使用勘误须另行冻结新输入条件。

> **2026-11-05 依据与覆盖澄清**：[判据边界复核](<../4-打分细则/判据边界复核-2026-11-05/README.md>)区分LCB配置仅11样例与公共truth含171测试；更正DAB q49旧spec的次数抽查（NL2955>BE2493），按手册金额比仍支持B.BE；Cargo真/磁航向纯数学诊断不进入旧27条。只更正当前说明与增加非计分复核，旧spec/truth/checker、所有历史得分及q2697裁定不改；不证明实际未读、历史错分或OS隔离。

> **2026-11-05 前瞻修复**：[后续交付合同包](<交付合同-2026-11-05/README.md>)提供两题完整的独立任务文本：BIRD明确每行精确两键及字符串字面量外禁止`--`两项既有硬门；Cargo统一为必须交付修复源码、根`flight_plan.json`可选且不作为评分源，以临时复跑产物计分。旧instruction/spec/checker/truth保持原字节，仅后续获授权且另行冻结的新运行使用新包，本轮未运行该包。**历史影响未被新实验消除**：旧题面确有上述缺口，历史分数仍按各自冻结合同和现场解释，不追溯改分、不声称历史交付公平性已证实。BIRD旧规格第3行与第22行的修订标记按各版本阅读。

- `bird-ca-schools-15`：历史运行曾在 q26/q27 失分；q26 后续已有版本化 FRPM 合同修订，q27 保留已披露的连接与去重边界。详见[现行规格及历史版本](<bird-ca-schools-15/spec.md>)及[q26 修订档案](<../4-打分细则/判卷审计-2026-10-26/bird-q26-并入/README.md>)；不能将旧批分数或旧“待复核”状态直接当成当前结论。
- `dabstep-payments-10`：保留 10 题制与 0.8 达标线（允许少量错题）；官方兼容与符号／ACI 严格契约分并列，不因本轮看到成绩而改达标线。
- `exercism-py-6`：保留 6 题里 ≥5 通过的达标线；当前另须具备预期测试身份、执行数及完成回执。该机制不是 OS 安全沙箱。
- `tb-cargo-plan`：官方原题空跑基线 9/27=33.3%，故空跑上限放宽到 35%，靠 20/27 门槛 + 5 项关键断言阻断。
