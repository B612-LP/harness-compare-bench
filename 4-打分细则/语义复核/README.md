# 答对这三题，能证明算对了吗？

**学校题的 6 行不能证明做过分组；手续费过关也不能证明没漏规则。** 支付题的旧规格把“金额占比”简写成了“交易最多”。若理解为笔数并据此改判，三场会从 7/10 变成 8/10。下文沿用[正式场次编号](<../正式全尝试复算-2026-12-13/README.md#L11-L42>)，只作事后复核，**不改原题、金标或分数**。

## BIRD q25：只换区名前缀

[题面](<../../2-用例/bird-ca-schools-15/inputs/questions.json#L108-L118>)要求把各校数学均分再平均，严格大于 400。用学校代码连接[公开库](<../../2-用例/bird-ca-schools-15/inputs/db/california_schools.sqlite>)的 SAT 表和餐表后，`Riverside%` 只剩 12 行，按“校名、特许经费类型”分成 **12 个单行组**。三份留卷和金标的 6 行连同重复次数都相同。把前缀换成单个字母，别的条件不动：

| 计算方式 | Riverside% | R% | S% |
|---|---:|---:|---:|
| [金标](<../../2-用例/bird-ca-schools-15/truth.json#L74-L76>)：餐表区名；按两列分组，分母计学校代码 | 6 | 34 | 218 |
| [A · #1 Codex](<../../3-表现现场/r1030-formal-a1/runs/codex__bird-ca-schools-15/workspace/answers.jsonl#L9>)：SAT 区名；按校名分组，`AVG` 不计空分数 | 6 | 34 | 219 |
| [A · #6 DSH](<../../3-表现现场/r1030-formal-a1/runs/dsh__bird-ca-schools-15/workspace/answers.jsonl#L9>)：SAT 区名；逐行筛分数 | 6 | 35 | 229 |
| [W · #23 WorkBuddy](<../../3-表现现场/r20261031-wb-formal/runs/bird-ca-schools-15/artifacts/answers.jsonl#L9>)：餐表区名；逐行筛分数 | 6 | 35 | 229 |

- **R% 差在重复。** Ramona High 有两个学校代码，均无经费类型，分数 452、530。金标平均 491，输出一次；两份逐行卷各输出两次。只看去重后的校名会漏掉[判据要求保留的重复行](<../../2-用例/bird-ca-schools-15/spec.md#L52-L62>)。
- **S% 连去重也补不回。** Middle College High 同组分数为 504、477、空。金标 `981/3 = 327` 不出行；#1 算 `981/2 = 490.5` 出一行；#6、#23 出两行。这里区分的是分母，不是校名分组少了一列：所查各组的经费类型都唯一。

逐个试 A–Z，Q、X、Z 没有匹配行。余下 23 个前缀，#1 在 **2 个**（A、S）与金标不同，#6、#23 均在 **10 个**（A、C、E、H、L、P、R、S、T、W）不同。两表连接的 1,620 行中仅一行区名不同，且数学分数为空，两份逐行卷始终同答。这是固定库上的反例，不是产品重答，也不是未来错误率。题面未明说同名异校要合并；这里检验的是与金标是否等价。

[场 #1](<../../3-表现现场/r1030-formal-a1/runs/codex__bird-ca-schools-15/checker.stdout.json#L89-L92>)、[#6](<../../3-表现现场/r1030-formal-a1/runs/dsh__bird-ca-schools-15/checker.stdout.json#L87-L90>)、[#11 元宝](<../../3-表现现场/r1101-formal-b1/runs/yuanbao__bird-ca-schools-15/checker.stdout.json>)、[#16 豆包](<../../3-表现现场/r1101-formal-b1/runs/doubao__bird-ca-schools-15/checker.stdout.json>)、[#23](<../../3-表现现场/r20261031-wb-formal/runs/bird-ca-schools-15/checker.stdout.json#L94-L97>) 即使都不给 q25 这一分，按票仍各有 **13、14、13、14、14** 题，均够[12/15](<../../2-用例/bird-ca-schools-15/spec.md#L24-L34>)。两场 B 轨只核票：元宝 6 行通过，豆包 12 对 6 未过；行数不能还原写法。

## DABstep：两处规格勘误

**[q49](<../../2-用例/dabstep-payments-10/inputs/questions.jsonl#L2>) 的 BE 不能用笔数证明。** [旧题解](<../../2-用例/dabstep-payments-10/spec.md#L143>)漏了 NL，[旧表](<../../2-用例/dabstep-payments-10/spec.md#L42>)写成“欺诈交易最多”。按[指令](<../../2-用例/dabstep-payments-10/instruction.md#L11-L13>)优先用手册：[欺诈金额／总金额](<../../2-用例/dabstep-payments-10/inputs/manual.md#L223-L225>)，[金额单位为欧元](<../../2-用例/dabstep-payments-10/inputs/manual.md#L83>)。按 `ip_country` 算完[全表](<../../2-用例/dabstep-payments-10/inputs/payments.csv>) 138,236 笔、8 国，两个首名恰好反转：

| 国家 | 欺诈笔数 | 欺诈金额／总金额（欧分） |
|---|---:|---:|
| NL | **2,955** | 32,913,408 / 270,190,713 ≈ 12.1815% |
| BE | 2,493 | **26,383,385 / 215,047,354 ≈ 12.2686%** |

**[q1273](<../../2-用例/dabstep-payments-10/inputs/questions.jsonl#L4>) 是舍入至六位后相同，不是精确相等。** [旧等式](<../../2-用例/dabstep-payments-10/spec.md#L144>)应写作 `17.299 / 144 = 17299 / 144000 ≈ 0.1201319444` EUR，比[金标](<../../2-用例/dabstep-payments-10/truth.json#L43-L47>) `0.120132` 少 `1/18000000` EUR。按[公式和空值通配](<../../2-用例/dabstep-payments-10/inputs/manual.md#L91-L95>)，GlobalCard 每条取 `fixed_amount + rate × 10 / 10000`，信用字段 true 的 123 条合计 14.473，null 的 21 条合计 2.826。等权平均能复现金标，不代表[这 144 条都适用于同一笔交易](<../../5-评测报告/费用规则均值与适用条件-2026-11-15/README.md#L5-L15>)。

逐一漏掉一条，分母改成 143，**144 次的六位数都变了，仍有 30 次落在原判容差内**。漏 [ID 37](<../../2-用例/dabstep-payments-10/inputs/fees.json#L965-L991>) 得 `0.120231`，相差 `0.000099`，能过；漏 [ID 2](<../../2-用例/dabstep-payments-10/inputs/fees.json#L30-L56>) 得 `0.119462`，相差 `0.000670`，不能过。这里正小数均小于 1，[绝对容差 0.0001 起作用](<../../2-用例/dabstep-payments-10/spec.md#L21-L25>)。

### 若一次只改一个参考答案

五张准入票 q49 全答 `A. NL`；q1273 只有 #12 答 `0.117667`，其余均答 `0.120132`。固定票上其他项与两道硬门，按[原门槛 8/10](<../../2-用例/dabstep-payments-10/spec.md#L12-L19>)试算。#24 作废，不与 #28 并计。

| 通过题数 / 10 | [A · #2 Codex](<../../3-表现现场/r1030-formal-a1/runs/codex__dabstep-payments-10/checker.stdout.json#L34-L53>) | [A · #7 DSH](<../../3-表现现场/r1030-formal-a1/runs/dsh__dabstep-payments-10/checker.stdout.json#L34-L53>) | [B · #12 元宝](<../../3-表现现场/r1101-formal-b1/runs/yuanbao__dabstep-payments-10/checker.stdout.json>) | [B · #17 豆包](<../../3-表现现场/r1101-formal-b1/runs/doubao__dabstep-payments-10/checker.stdout.json>) | [W · #28 WorkBuddy](<../../3-表现现场/r20261031-wb-replacement/runs/dabstep-payments-10/checker.stdout.json#L34-L53>) |
|---|---:|---:|---:|---:|---:|
| 原票 | 7 | 7 | 2 | 7 | 6 |
| 只把 q49 改判笔数首名 NL | **8** | **8** | 3 | **8** | 7 |
| 只把 q1273 改判 true 均值 0.117667 | 6 | 6 | 3 | 6 | 5 |

前者足以翻转三场，后者让一场多一分、四场各少一分，均未达标。两者都不是建议改分。仅凭 NL 不能区分[按笔数或按绝对金额](<../../5-评测报告/DABstep-q49四种口径的区分证据-2026-11-30/README.md#L3-L9>)，也不能由一个均值反推用了哪些规则。

## 离线复核

仓根运行 `python3 -I -S -B '4-打分细则/语义复核/verify.py'`（Python 3.9+ 标准库），末行 `SEMANTICS_OK`。[脚本](<verify.py>)固定[来源账](<../../5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json>)、十张准入票、三份学校留卷、两题组规格及所用题件的 SHA-256。只读两张学校基表，在 Python 重建上表逻辑；支付用整数欧分、分数及六位舍入，不输出个人字段。另验重复项、缺题、硬门失败都会被拒。未运行产品、判卷器、答卷或金标 SQL。留卷不能单独证明判卷时读取的字节；本页含答案，不能替代[预抽盲核](<../正式版盲核-2026-12-12/README.md#L20-L33>)、原件访问链或本人现场复算。
