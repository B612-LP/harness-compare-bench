# R3 不稳定来源分解 · 执行记录（2026-11-16）

本文件是 [R3不稳定来源分解](<README.md>) 包的执行记录。预注册 README（SHA256 `c4546f35…e6ea00`）被包内 verify.py 钉定、字节冻结不改；本批次页 `3-表现现场/r1109-mech-n3/README.md` 亦被 [v1.1 澄清包](<../机制重复口径澄清-2026-11-12/README.md>) evidence.json 作 normative 源钉定（首版执行记录曾误写入该页并破坏钉定，已回退——事件经独审 MINOR-1 提示后由验收复验捕获，登记于此）。执行记录按 v1.1 先例改记本文件。2026-12-05 勘误：本记录 1 条同型链接已由 `../../机制…` 改为 `../机制…`，目标与文字未改。另登记（2026-12-05 独审发现、非本环引入）：verify.py L221-222 的 prereg 绑定为 fail-closed 读工作区 README 验 `c4546f35…`，而 R3 README 已于 2026-11-30 09:57（commit 6149f5e 勘误段）漂移为 `1274557b…`，该绑定自 11-30 起断裂、与本记录 L3「README 字节冻结不改」自述冲突；包内 pins.json 与 reproduce.py 走 git 对象按 commit 锚定（不读工作区），复算不受影响。绑定断裂的处置（改锚或改验证）留待专门环处理，本记录只登记不改。

## 执行流程

1. builder（r3dec-builder）按冻结预注册实现 `verify.py`/`test_verify.py`/`result.json`，真实数据零分类歧义（1,578 个 response_item、4 种 payload 类型、166 条 message 全部有可识别 role），无 STOP 条件。
2. Lead 验证：双模式 exit 0、stdout 摘要跨模式逐字一致、`--output` 全量输出与存量 result.json 逐字节相等、测试 20/20 双模式通过、隐私扫描清洁（仅 token_usage_record 用语命中）、v1.1 verify/result SHA 钉定核验通过。
3. 非作者独审（r3dec-auditor）：**PASS-WITH-FINDINGS**，11/11 检查全过——独立自写解析器重算 15 槽 0 差；v1.1 逐槽硬等复核；6 组近错探针全为安全向（字节翻转 exit 2、v1.1 result 篡改双层拦截、roleless→ClassifierStop、turn_context→E 兜底精确分族、net==Δ/2 不判主导）；预注册忠实逐行核对、无事后数值；两条已触发反证分支如实并录。MINOR-1=包 README 钉定不可追加执行记录（已按上文处置）。
4. Lead 验收后复验捕获：执行记录误写批次页导致 v1.1 normative SHA 失配——回退批次页字节至钉定原样（复验 v1.1 独立运行与本包流水线均恢复 exit 0，15 槽硬等不变），记录移入本文件并登记事件。
5. 收据（builder RUN-RECEIPT、LEAD-VALIDATION、LEAD-ACCEPT、独审报告）存私档，`archive://until12-20261116/loop2/` 定位。

## 结果摘要（与本包 result.json 一致）

- **M\*（assistant message+reasoning+function_call）4/5 组主导**：bird 93.70%（Δ=154,301）、dabstep 83.26%（Δ=296,848）、lcb 94.43%（Δ=165,538）、tb 89.41%（Δ=471,897）。
- **exercism-py-6 唯 E 族主导**：Δ=31,431 中 E 净 +27,407（87.20%），其中 `function_call_output` +27,406；三对两两分解均 E 主导（r1vsr3 对 Δ=10,942 中 E 占 9,626）。
- **对账**：逐组 Δ 与 v1.1 记录值全等；15 槽 R3 总和与 v1.1 result.json 逐槽硬等；五组首三条 message 哈希组内一致（稳定核复验通过）。robustness 附注：dabstep r2vsr3 对 E 族亦主导（28,596=59.26%），已如实入档。
- **解释边界**：族分类按 payload 类型机械划分；`function_call_output` 内容依赖模型所选调用，故 exercism 的 E 主导只把漂移定位在工具结果面，不构成环境独立漂移的证据。不动任何门判定与分数，无新增运行。

## 2026-12-05 登记：prereg 绑定断裂处置（loop5，PREREG-loop5.md 冻结 23:44+08）

- 缺口：verify.py:221-222 prereg 门 fail-closed 读工作区 README 验 PREREG_SHA256=c4546f35…，而工作区 README 已于 2026-11-30 09:57（commit 6149f5e 授权勘误段）漂移为 1274557b…，绑定自 11-30 断裂（发现源：audit-loop4 环4 登记句，本节为其处置收口）。
- 修法（改锚）：钉定对象与活文档分离——新增字节冻结副本 `README.prereg-frozen-2026-11-16.txt`（= `git show 9d364292a55625e97b71fdbf449501dbbb7fd0d7` 逐字节原文，sha256=c4546f35… 自验证；.txt 后缀避开 md 链接扫描面）；verify.py 门改读冻结副本（缺失/篡改仍 fail-closed），工作区 README 降为信息性（漂移→stderr 一行注记，不报错）；PREREG_SHA256 常量与输出 schema 零改动。R3 README 本体未再改动；v1 包零触碰。
- 复算收据（2026-12-05 23:47，全部离线）：`python3 verify.py --root . --archive-root /Users/b612-lp/bench-private/harness-compare-bench/until22-20261109/launch-r1109 --output /tmp/r3-verify-rerun-20261205.json` → exit 0，15 槽重放 reproduced=yes，五组数值与 verdict `M_STAR_DOMINANT_IN_4_OF_5_GROUPS` 全复现；与存量 result.json 全输出仅 `.baseline_commit` 一字段不同（bc5c6df… vs 4b5aaecc…，该字段按设计自述执行检出 HEAD）；该字段归一化后逐字节相等。原 PREREG A 项「逐字节相等」在非冻结 HEAD 下按工具自身设计不可达，偏离见 PREREG-loop5.md VERDICT 节。
- 档案根注：原始 rollout（agent-session JSONL）按隐私边界不公开，公开树 `runs/` 仅派生件；复算 archive-root 须指向私档 `until22-20261109/launch-r1109`（11-16 audit 侧钉定副本 `until18-20261116/loop4/audit/…/archive-pin-check/archive/` 同可用）。
- 测试收据：无变量两模式（normal/-O）各 `Ran 10 tests ... OK (skipped=1)`，与修复前一致；带 `B_R3_ARCHIVE_ROOT` 两模式各 `Ran 21 tests`：18 过 3 败——三败同根因（test_verify.py:326/339/354 与存量 result.json 逐字节相等断言遇 baseline_commit 漂移），属修复前即存在、被本环门修复暴露的 HEAD 敏感断言，非本环引入；按 PREREG 负分支「查明后登记，不得跳过」处置，断言语义调整（基线感知比较）列为后续候选环，本环不改冻结断言。
- 新增探针测试 `test_b_prereg_gate_frozen_copy_probes`（冻结副本缺失/篡改 fail-closed、漂移注记非致命、与冻结件一致时静默）在 env 模式计入并通过。

### 2026-12-05（loop6 后续）：HEAD 敏感断言基线感知修正（PREREG-loop6.md 冻结 23:57+08）

- 问题：环 5 门修复暴露的三处与存量 result.json 逐字节相等断言（test_h_stored / test_g_determinism / test_g_cli）在任何 HEAD≠冻结基线 4b5aaecc… 的检出必败，env 模式套件永久红。
- 修法（仅 test_verify.py；verify.py 零改动）：新 helper `assert_matches_stored_bytes`——除自述字段 `baseline_commit` 外全部字段仍规范化字节比较；该字段改两条硬断言：存量件=FROZEN_BASELINE_COMMIT 常量（4b5aaecc04a11fd47a04af47abdcb70a520657d7，冻结时点 commit）、重算件=RV.resolve_head(ROOT)（执行检出 HEAD）。三处比较改走 helper；新增探针 test_b_stored_comparison_probes_baseline_awareness（存量件基线字段篡改→败、非基线字段篡改→败）；文件头 docstring 加 2026-12-05 loop6 注记。防篡改覆盖面：除自述基线字段外逐字节不变，基线两端显式钉定。
- 验收（全程离线）：无变量两模式各 Ran 10 tests OK (skipped=1) 不变；`B_R3_ARCHIVE_ROOT=until22-20261109/launch-r1109` 两模式各 Ran 22 tests OK（0 failures 0 errors；环 5 的 3 败清零＋新探针计入）。执行中一次接线错误（CLI 比较误以 out1 充当 stored 侧）被 helper 自身第一条断言当场拦截，修正后全绿——探针有效性顺带实证。
- 范围：本节与 PREREG-loop6.md VERDICT 节为准；verify.py、result.json、README.md、README.prereg-frozen-2026-11-16.txt、v1 包零改动。

- 建议收口（2026-12-06 00:06，audit-loop6 注记1）：helper 为规范化内容比较（双侧弹自述字段后 dumps），纯重排版（值不变、空白/键序变）不触发字节断言、字段值防篡改覆盖面完整不变；存量 result.json 字节级身份 pin 于此：sha256=8b03be40cb53f0a562d8b6b8a006a8e97d1733d8a9da15df8dfc67b0fbb83188（当前实测为规范形；如该 pin 失配即文件被改，fail-closed 复核点）。注记3（缺键探针，外观级）不扩仓：缺键走 KeyError 测试错误，仍 fail-closed。
