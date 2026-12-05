# 证据链走查：元宝专家模式 × lcb-recent-hard-4（一个 0 分是怎么裁定的）

[前一篇](<../证据链走查-2026-12-05/README.md>)走查了近失格（81.48 过数量线、关键项未过）。本页走查另一形态：**0 分格**——运行有效、判卷无产物可查、按规则记 0。这一格 n=1/格，本页只组织既有公开证据，零新增运行、零新增结论。

**对象**：正式 25 格 B 轨（元宝专家模式）× `lcb-recent-hard-4`，批次 [r1101-formal-b1](<../../3-表现现场/r1101-formal-b1/README.md>)（2026-10-30/31），event `formal-b1-yuanbao-lcb-recent-hard-4-01`。

## 1. 用例与完成条件

[用例目录 `2-用例/lcb-recent-hard-4/`](<../../2-用例/lcb-recent-hard-4/spec.md>)：4 道近期 AtCoder 竞赛难题（`abc387_f` / `abc388_f` / `abc388_g` / `abc389_g`，中文改写题面＋全部样例）。判卷器公开：每题 weight 25（合计 100），**≥2/4 题通过隐藏测试 → reward=1**（threshold=2，见判卷输出）。

## 2. 输入与配置

[meta.json](<../../3-表现现场/r1101-formal-b1/runs/yuanbao__lcb-recent-hard-4/meta.json>)：

| 字段 | 值（摘录） |
|---|---|
| group / rule_version | B_native / freeze-20261029-v4（[注册计划](<../../1-评测方案/正式批次-2026-10-30/registration-plan.json>)封印先于任何真实运行，批 README 头注） |
| product | `yuanbao-expert-web;app_build=undisclosed(closed)`；model_id=**不可证（封闭）** |
| 联网档 | autoInternetSearch（设置不可关闭，best-effort 已试）；按[落表三件套](<../../4-打分细则/检索口径-2026-10-27-落表.md>)管控：任务书禁网条款＋逐会话披露＋批后 integrity_scan 人工终审 |
| workspace | 仓库外，仅 inputs+TASK.md |
| 指纹 | case/checker/truth 三个 SHA-256 记录在案（`d53d6e9e…` / `63845361…` / `8a9ae6de…`） |
| 证据等级 | `conversation-api-dumps-and-artifacts` |
| 运行窗 | 2026-10-30 23:38:59 → 23:47:22 +08（约 8 分钟） |

封闭产品无法声明模型身份与档位，meta 如实记「不可证」并把等控边界交给 B 轨口径（不与 A 轨作 Harness 因果比较）——该环节证明的是**这一格测的是什么披露条件**，而不是「同配置」。

## 3. 现场与证据边界（与 A 轨走查的最大差异）

公开包内该格有 [TASK.md](<../../3-表现现场/r1101-formal-b1/runs/yuanbao__lcb-recent-hard-4/TASK.md>)（下发给产品的任务书，含禁网条款）与全部判分收据；**会话 API dump 原件不公开**（含账号侧数据，私存于 `bench-automation/runs/r1101/`），其存在与完整性由批级收据与机器账承载（批 README「证据包边界（隐私）」）。这是隐私优先于公开原件的既定口径：公开链到收据为止，本页如实标注这一边界。

运行过程裁定（批 README「元宝 lcb 形态说明」）：元宝完成判定 v3 于 8 分钟时**冻结、无答案块**（与 2026-10-27 B22 同形态先例）；会话证据完整（私档），检索口径不适用且无命中；人工终审裁定**运行有效、结果可判（无产物=0），不折算不豁免**。

## 4. 无污染与准入

[adjudication.json](<../../3-表现现场/r1101-formal-b1/runs/yuanbao__lcb-recent-hard-4/adjudication.json>)：五门全过（rules_frozen / case_valid / scoring_reviewable / evidence_valid / contamination_free），integrity=clean，verdict=**valid**，score_disposition=normal；adjudicator=`lead(人工终审,2026-10-31)`，收据 [integrity-adjudication-r1101.json](<../../3-表现现场/r1101-formal-b1/integrity/integrity-adjudication-r1101.json>)。配套：批前[预检 16 项 PASS](<../../3-表现现场/r1101-formal-b1/preflight/yuanbao-preflight.json>)、批后[检索用量审计](<../../3-表现现场/r1101-formal-b1/integrity/yuanbao-search-usage-audit.json>)。

该环节证明：**这个 0 分进入正式表是裁定过的有效运行**，不是缺考、弃赛或记录缺失。

## 5. 判卷

[checker.stdout.json](<../../3-表现现场/r1101-formal-b1/runs/yuanbao__lcb-recent-hard-4/checker.stdout.json>)（checker_version 0.1）逐项输出：

| 检查项 | 结果 | note（原样） |
|---|---|---|
| input_integrity（守卫） | ✅ pass | 附带输入副本与 canonical 一致（inputs/problems.json） |
| abc387_f | ❌ | **缺少 solutions/abc387_f.py**（fail_kind=missing） |
| abc388_f | ❌ | **缺少 solutions/abc388_f.py**（missing） |
| abc388_g | ❌ | **缺少 solutions/abc388_g.py**（missing） |
| abc389_g | ❌ | **缺少 solutions/abc389_g.py**（missing） |

通过 0/4 < threshold 2 → **reward=0，weighted=0.0**。[score-receipt.json](<../../3-表现现场/r1101-formal-b1/runs/yuanbao__lcb-recent-hard-4/score-receipt.json>)：earned 0 / possible 4 / assessed 4，reported 0.0；checker 命令公开可复算：`python3 2-用例/lcb-recent-hard-4/checker.py <ws> --json`。

判卷语义：checker 只对**工作区里有没有合格产物**负责——四题均因 `fail_kind=missing` 记 0，不是「写错了被测挂」。批 README 的裁定语即为此意：**无产物=0，不折算不豁免**。

## 6. 汇总进报告

- [r1101 README](<../../3-表现现场/r1101-formal-b1/README.md>) 结果矩阵行：`0 / 0.0（8min 冻结无答案块）｜V clean（无产物=0，B22 同形态先例）`。
- [v4 正式表](<../可信冻结-2026-10-29-v4/official-main-table.json>)：B_native 准入 8 行，含 `formal-b1-yuanbao-lcb-recent-hard-4-01`。
- [正式票来源账](<../证据口径-2026-11-03/source-ledger.md>)：B_native | yuanbao | lcb-recent-hard-4 行，0.00，指向 `formal-b1-events.json /events/3`。
- [主报告 §3.2](<../竞品评测报告-v1.81.md#32-b元宝专家模式--豆包办公默认模型封闭>) 行：`lcb-recent-hard-4 0.00（0/4）`，得分理由「元宝冻结收集未放置题解，判卷记录四题缺源」。
- 历史候选行（r1030 75.0 suspect、r1031 50.0、r20261027 0.0）均**未前瞻冻结、不纳入**正式格——正式行以 r1101 为准（[v4 台账](<../可信冻结-2026-10-29-v4/historical-25-cells.md>)）。

该环节证明：报告里的 `0.00（0/4）` 能沿本页六环退回到字节与裁定记录。

## 边界

1. 本页零新增模型/产品/读取运行，不改冻结件、正式 25 格与历史分数。
2. **「无产物=0」不证明会话中从未给出答案**——主报告 §3.2 判卷理由复核原句：「[元宝 LCB 同槽记录]只说明当次判卷未取得所查四题的源文件，不证明会话中从未给出答案」。本页遵守同一限定，不外推产品能力。
3. 会话原件私存（隐私边界），公开链止于收据与机器账；这与前一篇（Codex 会话逐字公开）的证据形态差异是 B 轨口径的如实呈现，不是缺陷披露。
4. B_native 模型封闭：元宝与豆包、与 A 轨之间**不可归因**比较；本页不解释「为什么是 0」（封闭产品无法观测），只裁定「0 如何记、是否有效」。
5. n=1/格；单格结果不外推一般能力，不参与任何跨轨排名。
6. 历史候选行的数字（75.0/50.0/0.0）只作「未前瞻冻结故不纳入」的台账事实呈现，不作产品能力主张。
