# 同分产物故障链绑定（2026-12-10）

## 研究问题

r20261125-five-lcb 四产品 16 份 reward=1 冻结产物，能否各自从**其已归档原生轨迹/捕获件的已有事件字节**确定性重建（零新增运行、不重生成答案）？回答的是「同分产物是否真由对应会话产生」这一证据真实性判断。

预注册：作者侧私档 PREREG（含判定带与仪器预声明，路径不公开）；诚实注记：预注册时点晚于轨迹结构摸底，绑定判据在正式重放判定前锁定。

## 判定带与结果

四档判定（逐件）：`verbatim`（产物全文为单轨迹写事件的连续子串）／`replay_equal`（写事件起底＋轨迹内确定性变换重放后与产物一致；豆包为逐字节相等，Codex 为**去尾部换行后**逐字节相等——两形态的文件/重放 SHA 列在结果 JSON 中分列如实记录）／`capture_verbatim`（无本地轨迹产品，产物与捕获件+MANIFEST 哈希对齐，形态较弱、如实标注）／`unbound`。

**结果：16/16 绑定成功，零 unbound。**

| 产品 | 用例 | 产物 SHA256（前 16） | 判定 |
|---|---|---|---|
| codex | abc387_f | `4ff13ed6cc434da2` | replay_equal |
| codex | abc388_f | `d1702fae6ce60470` | replay_equal |
| codex | abc388_g | `959138871953840a` | replay_equal |
| codex | abc389_g | `6abcbda98be451f1` | replay_equal |
| dsh | abc387_f | `f03cfec68342d20c` | verbatim |
| dsh | abc388_f | `7297268ac7abb6c0` | verbatim |
| dsh | abc388_g | `9c57caff3eecac28` | verbatim |
| dsh | abc389_g | `e6ac90a8a434a315` | verbatim |
| doubao | abc387_f | `6acce673ef56f3dc` | replay_equal |
| doubao | abc388_f | `67551b01b51cfc67` | replay_equal |
| doubao | abc388_g | `c06fab5d468d7977` | replay_equal |
| doubao | abc389_g | `21ab73626e5960dc` | replay_equal |
| yuanbao | abc387_f | `c8e1ff0a5aaf802d` | capture_verbatim |
| yuanbao | abc388_f | `6da7914ee9931843` | capture_verbatim |
| yuanbao | abc388_g | `b65eee963adca0b5` | capture_verbatim |
| yuanbao | abc389_g | `10dba9ebc139eaa4` | capture_verbatim |

各产品绑定形态：

- **codex（replay_equal×4）**：单事件绑定不成立——`item_25` 批量 heredoc 写入的初版与四份终态**全部不等**；终态由轨迹内修正链确定性生成：`item_28`（python `str.replace` 修 abc387_f 语义＋abc388_g 边界：`right - mid + 1` → `right - mid + 1 - left`）→ `item_34`（修 abc388_f 掩码饱和）→ `item_43`（apply_patch 删注释＋`column`→`binom` 重命名）。链重放四份在**去尾部换行后**与产物逐字节相等（结果 JSON 中文件 SHA 与重放 SHA 分列，差异仅为尾部换行），重放零模糊兜底。终态自证事件 `item_37`（sed 回显）的输出为 `item_43` 前状态的**完整**回显（四段和恰为 8538 字节，非截断），先于最后一轮修正故不能作终态单事件绑定——如实登记。
- **dsh（verbatim×4）**：产物全文逐字出现在写事件中（abc387_f/388_f/388_g 同一写事件 call_00_qztIeqpMaAPWrPbzGNDN0674，abc389_g 独立写事件 call_00_CwapfyXDTtlHE4L6ei815793）；身份链 sessionId stdout↔postflight 一致。
- **doubao（replay_equal×4）**：Write 工具参数 `content` 起底＋Edit 唯一替换重放（Edit 数 1/3/0/0，全部应用成功）；身份链 trajectory CID 38455827958268674 ↔ release.probe.path 一致。
- **yuanbao（capture_verbatim×4）**：元宝无本地会话轨迹，绑定对象为捕获件 `codes-evaluate-capture-1852.json`＋`MANIFEST.json` 哈希对齐。**取证形态弱于其余三款（无事件流可重放）**，此差距如实计入取证能力维度，不回填 reward。

## 判读（本环改变的判断）

1. **产物来源真实性**：16 份同分产物均可从对应轨迹/捕获件逐字节确定性重建——「产物确由该次会话产生」从部分/未知收口为逐字节成立（yuanbao 限定为捕获件形态）。
2. **取证链形态分层是 Harness 差异的又一维度**：同为 reward=1，四产品绑定形态不同——codex 需 4 事件链重放（1 写＋3 修正）、dsh 单事件 verbatim、doubao 写＋Edit 重放、yuanbao 仅捕获件。此分层呼应主报告取证能力分账，不改历史分数。
3. **codex 满分来自轨迹内可见的自愈链**：初版 4/4 全部不等于终态（语义错误→运行样例→修正→删注释），「一次写对」未发生；修正链每一跳都在轨迹内、可确定性重放——这本身是故障链证据，佐证判卷时「过程现场」与「终态产物」必须分开看（对第七轮 #18 证据面关切的补充）。

## 仪器注记

- **行级覆盖不可作主判据**：逐行 anywhere 匹配被通用行（`import sys` 等）假阳性污染（曾在 codex 初判中给出误导性 1.0 覆盖）。主判据用全文子串或链重放一致性（豆包逐字节、Codex 去尾部换行后逐字节）。
- **zsh 双引号折叠**：codex 轨迹命令字节经 `/bin/zsh -lc "…"` 包裹，提取的 heredoc/脚本须先折叠（`\\`→`\`、`\"`→`"`、`\$`→`$`）才是 python 实际收到的字节；不折叠则含转义序列的多行 replace 全部落空（曾在公开脚本首跑中把 codex 两题误判为 unbound，修复后 4/4）。
- 重放器只用确定性字符串/结构变换，不执行产物语义、不联网、不重生成任何答案。

## 老师反馈对照与边界

- 对齐第七轮 #18 与第六轮评分表「证据」列关切：只收口证据真实性，不新增运行；对齐第五轮 #17 要求 3 的分账口径：**内部非作者确定性检查 ≠ 受控第三方核验**，后者仍未完成。
- yuanbao 形态限定不因本环消失：其绑定对象是捕获件而非服务器会话事件流。
- 不改冻结原件、正式 25 格与历史分数；yuanbao 形态较弱、如实计入取证能力维度。

## 复核入口

```bash
python3 "4-打分细则/同分产物故障链绑定-2026-12-10/scripts/loop2-bind.py"
```

输出 16 件判定 JSON（含各件 SHA256、重放链与身份链明细）；机器可读结果：[loop2-bind-results-20261210.json](<loop2-bind-results-20261210.json>)。
