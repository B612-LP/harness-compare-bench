# 正式 25 格与 12-04 离线判分分账 · 2026-12-07

回应 2026-12-04 整改节登记的遗留项：「正式 25 格与本轮判分的分账未合并（12-04 判分仅覆盖 LCB 四题、该判卷器口径）」。本页把两本账并在一处：正式 LCB 列五格的判卷锚点逐行列出，与 2026-12-04 离线判分（[判卷隔离与离线判分-2026-12-04](<../判卷隔离与离线判分-2026-12-04/README.md>)）对齐，写明**同判卷器、同金标、判分对象零交集**，并给出跨批对照的不可比边界。本页只整理既有公开档案：无新增运行，不改正式 25 格、历史分数与任何冻结件。

## 1. 同判卷器、同金标

判卷器与金标字节（当前仓库文件，SHA-256，与 [12-04 判卷页](<../判卷隔离与离线判分-2026-12-04/README.md>)「版本绑定」一致）：

- 判卷器 `2-用例/lcb-recent-hard-4/checker.py` = `63845361deb0949eba4193b7a2fff34569d7750d9e1b1b29405b28c0223b8ee9`
- 真值 `2-用例/lcb-recent-hard-4/truth.json` = `8a9ae6deb4d088b011348d5245d18697f5df5b8b65390c7679c6a8d539c90d14`
- 题面 `2-用例/lcb-recent-hard-4/case.json` = `ac6b7b901cb5192285f26dd31db03ce4af55611d163a18fb27f3596018f298df`

正式 25 格的 LCB 列五行，其 events `score` 字段钉定的 `checker_sha256` 均为上列同一判卷器：

| 产品 | 轨 | weighted（reward，题数） | 冻结合同 | 现场锚点（events 文件 / 指针） | 判卷器 SHA 前缀 |
|---|---|---|---|---|---|
| codex | A | 100.00（1，4/4） | freeze-20261029-v2 | [formal-a1-events.json](<../../3-表现现场/r1030-formal-a1/formal-a1-events.json>) `/events/3` | `63845361deb0949e` |
| dsh | A | 100.00（1，4/4） | freeze-20261029-v2 | [formal-a1-events.json](<../../3-表现现场/r1030-formal-a1/formal-a1-events.json>) `/events/8` | `63845361deb0949e` |
| yuanbao | B | 0.00（0，0/4，判卷记录四题缺源） | freeze-20261029-v4 | [formal-b1-events.json](<../../3-表现现场/r1101-formal-b1/formal-b1-events.json>) `/events/3` | `63845361deb0949e` |
| doubao | B | 75.00（1，3/4） | freeze-20261029-v4 | [formal-b1-events.json](<../../3-表现现场/r1101-formal-b1/formal-b1-events.json>) `/events/8` | `63845361deb0949e` |
| workbuddy | W | 100.00（1，4/4） | freeze-20261031-wb-v2 | [formal-wb-replacement-events.json](<../../3-表现现场/r20261031-wb-replacement/formal-wb-replacement-events.json>) `/events/1` | `63845361deb0949e` |

正式行的机器账（逐行准入锚点、合同 SHA）见 [source-ledger.md](<../../5-评测报告/证据口径-2026-11-03/source-ledger.md>) 正式 25 行表；本表是其 LCB 子集加判卷器列。逐行抽取命令见 §6。

## 2. 12-04 离线判分行

| 项 | 值 |
|---|---|
| 判分对象 | [r20261125-five-lcb](<../../3-表现现场/r20261125-five-lcb/README.md>) 四产品 16 份冻结解答（11-25 产物，16 = 4 题 × 4 产品，勘误后口径） |
| 判卷器 / 真值 / 题面 | 与 §1 三 SHA 完全相同 |
| 判分环境 | seatbelt deny-default 沙箱（23 项验收矩阵两轮 23/23，详见判卷页） |
| 结果 | codex / dsh / doubao / yuanbao 每产品 reward=1、weighted=100、4/4 |
| 对正式 25 格的影响 | **无**——不改格、不改分、不并入，见 §3 |

## 3. 判分对象零交集

正式五行判的是 2026-10-29～10-31 批答卷（r1030 / r1101 / r20261031-wb-replacement 冻结现场内的答案文件）；12-04 离线判分判的是 2026-11-25 批答卷（r20261125）。两本账**没有任何共同的答卷文件**，正式 25 格中没有任何一格被重判。

因此 12-04 判分既不「确认」也不「纠正」任何正式格。它回应的是第七轮反馈新问题①：判卷隔离修复并验收后，能否对 11-25 冻结产物离线判分——能，四产品全过（[W7 增量专报](<../../5-评测报告/W7增量专报-2026-12-04.md>)结论 1/2 绑定同一判卷器）。正式 LCB 五格的分数与证据地位不变。

## 4. 跨批对照与不可比边界

同判卷器、同金标、不同批次答卷的对照（只并列描述，不合并、不平均、不外推）：

| 产品 | 正式格（10-29/31 批） | 11-25 批（12-04 判分） | 差异解读边界 |
|---|---|---|---|
| codex | 100.00（4/4） | 100（4/4） | 两批同满，属一致性观察；n=1/批，不构成排名或稳定性证据 |
| dsh | 100.00（4/4） | 100（4/4） | 同上 |
| workbuddy | 100.00（4/4） | 未发射 | 11-25 批 WorkBuddy 启动即退未发射、不计失败分（现场 README），无对照物 |
| doubao | 75.00（3/4） | 100（4/4） | 正式批 abc389_g 3/43 未过、其余三题全过；两批是不同会话（r1101 run `38450165222656514` ↔ 11-25 CID `38455827958268674`）、不同投喂路径与时点，B 轨投喂路径不可直接比较（第七轮反馈），1 题位差异不能归因任何单一变量 |
| yuanbao | 0.00（0/4） | 100（4/4） | 正式 0 分的直接原因是当次判卷四题均「缺少 solutions/*.py」（[同槽记录](<../../3-表现现场/r1101-formal-b1/runs/yuanbao__lcb-recent-hard-4/checker.stdout.json>)），不证明会话中从未给出答案（主报告 §3.2 判卷理由复核）；11-25 批原会话只读恢复并持久化四段代码后判 4/4，其限定（「完整持久化」仅指代码块、超窗完成不判按时）见 [r20261125 现场文末记录](<../../3-表现现场/r20261125-five-lcb/README.md>)与[元宝观察窗内外裁定](<../元宝观察窗内外裁定与离线包结论分账-2026-12-04/README.md>)。不构成对正式格的翻案 |

从上表不得合出的结论：两批间的能力升降、投喂路径优劣、判卷器敏感度方向——每批各 n=1 且 B 轨投喂路径不同（第七轮反馈明示不可直接比较）。

## 5. 不能得出什么（汇总）

1. 12-04 离线判分不是对正式 25 格的重判或复核；正式 LCB 五格分数不变。
2. 两批分数不可合并、平均或相减（不存在「提升 25 分」类结论的合法出处）。
3. 本页不改 A/B/W 轨口径（A 钉 DeepSeek V4.1-Flash；B 模型封闭；W 非同模型），不产生五款总排名。
4. 正式行的判卷器 SHA 是各 events 档案内钉定值，与当前仓库文件字节一致（§6 可复算）；「当时实际加载的判卷版本」的认证边界仍按主报告 §3.2 判卷理由复核原文，本页不额外认证。

## 6. 复核命令

```bash
git clone https://github.com/B612-LP/harness-compare-bench.git && cd harness-compare-bench
# 同器同金：当前文件字节
shasum -a 256 2-用例/lcb-recent-hard-4/checker.py 2-用例/lcb-recent-hard-4/truth.json 2-用例/lcb-recent-hard-4/case.json
# 正式五行 score 抽取（产品 / reported / reward / 题数 / 判卷器前缀）
python3 - <<'EOF'
import json
rows = [("3-表现现场/r1030-formal-a1/formal-a1-events.json", 3),
        ("3-表现现场/r1030-formal-a1/formal-a1-events.json", 8),
        ("3-表现现场/r1101-formal-b1/formal-b1-events.json", 3),
        ("3-表现现场/r1101-formal-b1/formal-b1-events.json", 8),
        ("3-表现现场/r20261031-wb-replacement/formal-wb-replacement-events.json", 1)]
for f, i in rows:
    e = json.load(open(f))["events"][i]
    s = e["score"]["value"]
    print(e["identity"]["value"]["product"], s["reported"], s["reward"],
          f'{s["earned"]}/{s["possible"]}', s["checker_sha256"][:16])
EOF
# 12-04 离线判分复算入口：判卷隔离页 §6
```

判读：五行判卷器前缀均为 `63845361deb0949e`；codex/dsh/workbuddy `100.0 1 4/4`，doubao `75.0 1 3/4`，yuanbao `0.0 0 0/4`；三个 shasum 与 §1 逐字符一致。

## 7. 相关页

- [判卷隔离与离线判分-2026-12-04](<../判卷隔离与离线判分-2026-12-04/README.md>)：判分环境验收与 16 份产物判分本体。
- [W7 增量专报-2026-12-04](<../../5-评测报告/W7增量专报-2026-12-04.md>)：3 条结论，绑定同一判卷器。
- [元宝观察窗内外裁定与离线包结论分账-2026-12-04](<../元宝观察窗内外裁定与离线包结论分账-2026-12-04/README.md>)：观察窗裁定口径与 61 项离线包分账。
- [证据口径-2026-11-03/source-ledger.md](<../../5-评测报告/证据口径-2026-11-03/source-ledger.md>)：正式 25 行机器账与重复观察边界。

## 8. 判卷器本体可复核对账（2026-12-07）

`formal-*-events.json` 全部行的 `score.value.checker_sha256` 共 6 个唯一指纹，逐一在公开仓定位到实测同 SHA 的判卷器文件本体（2026-12-07 实测，HEAD `9eb932e`）：

| 判卷器 SHA（16 位前缀） | events 组数/行数 | 仓内文件本体 |
|---|---|---|
| `01dfc97624f27ca7` | 4 组/6 行（dabstep-payments-10，各冻结版） | [2-用例/dabstep-payments-10/checker.py](<../../2-用例/dabstep-payments-10/checker.py>) |
| `63845361deb0949e` | 4 组/6 行（lcb-recent-hard-4，§1 五行同器） | [2-用例/lcb-recent-hard-4/checker.py](<../../2-用例/lcb-recent-hard-4/checker.py>)（同体副本见判卷审计 after 目录） |
| `8d6208aba69fc4bd` | 4 组/5 行（exercism-py-6） | [2-用例/exercism-py-6/checker.py](<../../2-用例/exercism-py-6/checker.py>) |
| `994be0b3b766e457` | 1 组/2 行（bird-ca-schools-15，freeze-20261029-v2 旧版，r1030 A 轨两行） | [r1109-mech-n3/frozen-checkers](<../../3-表现现场/r1109-mech-n3/frozen-checkers/bird-ca-schools-15/checker.py>) ＋ [判卷审计 after](<../判卷审计-2026-10-27/checker-tightening-B2-B8-B12-13-14/after/bird-ca-schools-15/checker.py>) ＋ [L6 修订 checker.pre-l6.py](<../../5-评测报告/L6判卷修订-2026-10-30/checker.pre-l6.py>) |
| `d84b1111a79000a3` | 5 组/7 行（tb-cargo-plan） | [2-用例/tb-cargo-plan/checker.py](<../../2-用例/tb-cargo-plan/checker.py>) |
| `ffa7389adef32779` | 2 组/3 行（bird-ca-schools-15，freeze-20261029-v4 现行） | [2-用例/bird-ca-schools-15/checker.py](<../../2-用例/bird-ca-schools-15/checker.py>)（pre-l6/post-l6 命名副本见 L6 判卷修订页） |

方法：遍历 `3-表现现场/**/formal-*-events.json` 全部行收集 `score.value.checker_sha256`（按 rule_version×case 分组；`score.state=unknown` 的行无该字段，如 r1101 exercism 行的指纹在 `facts.checker_sha256`，不属本表口径），对 `git ls-files '*checker*.py'` 全集逐文件实测 SHA-256 求同；bird 两代并存（v2 旧版 `994be0b3` 判 r1030 A 轨两行、v4 现行 `ffa7389a` 判 r1101 B 轨与 W 轨）与 10-27 收紧链、L6 判卷修订页的版本命名一致。边界：本节只登记「events 指纹→判卷器文件本体在场」的可复核性，不重跑判分、不新增判卷结论、不改正式 25 格与历史分数；对账脚本口径见窗口私档（只读）。

## 9. 冻结快照全量对账：题包 64 文件指纹→本体（2026-12-07）

8 个冻结版目录（`可信冻结-2026-10-29` 无后缀及 `-v2`…`-v6`、`-20261031-wb-v1/-v2`）的 config.json `case_snapshots` 携带题包全量快照 SHA：64 个唯一题包文件、66 个声明值。2026-12-07 实测（HEAD `cf1a357`）：64/64 文件在 [2-用例/](<../../2-用例>) 下在场且现行值被声明覆盖，零缺失零冲突。五包四件跨全部 8 版恒定：

| 题包 | truth.json | case.json | instruction.md | checker.py 演进 |
|---|---|---|---|---|
| lcb-recent-hard-4 | `8a9ae6deb4d088b0` | `ac6b7b901cb51922` | 恒定 | `63845361deb0949e`（§1 同器） |
| dabstep-payments-10 | `9e6e395fc7b0e5cf` | `8a2f327a6696832c` | 恒定 | `01dfc97624f27ca7` |
| exercism-py-6 | `6e4a66ad8ca47693` | `3934a0cad5dccb53` | 恒定 | `8d6208aba69fc4bd` |
| tb-cargo-plan | `982754f17eea923b` | `5be18f62549cf7b5` | 恒定 | `d84b1111a79000a3` |
| bird-ca-schools-15 | `c5bb7999079ac8f1` | `d8a4856adbc21486` | 恒定 | v2 期 `994be0b3`（三处在场，见 §8）→ v4 起 `ffa7389a`（现行），同期 spec.md 随换代更新 |

66 个声明值中 65 个有仓内文件本体（含 bird 旧判卷器 `994be0b3`，本体外 [r1109-mech-n3/frozen-checkers](<../../3-表现现场/r1109-mech-n3/frozen-checkers/bird-ca-schools-15/checker.py>)、[判卷审计 after](<../判卷审计-2026-10-27/checker-tightening-B2-B8-B12-13-14/after/bird-ca-schools-15/checker.py>) 与 [L6 修订 pre-l6](<../../5-评测报告/L6判卷修订-2026-10-30/checker.pre-l6.py>) 三处）；唯一仅存冻结声明、公开树无本体的值是 bird spec.md 的 v2 期版本 `1916b2a0d7fdfa1b`（freeze v1–v3 时点，v4 起被 `1dacc22e77955d98` 取代，旧版未单独归档）。

方法：解析 8 个冻结 config.json `case_snapshots.<题包>.files.*` 全部声明值，对 [2-用例/](<../../2-用例>) 对应文件实测 SHA-256 求同，另全仓扫描核 66 个声明值的本体在场性。边界：本节只登记「冻结快照声明→题包文件本体在场」的可复核性与恒定性事实（金标 truth 跨 8 版不变），不重跑判分、不新增判卷结论、不改正式 25 格与历史分数；对账明细见窗口私档（只读）。
