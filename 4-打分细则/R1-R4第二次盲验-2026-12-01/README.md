# R1–R4 第二次盲验（2026-12-01，G2C）

[留出原档盲验](<../留出原档盲验-2026-11-29/README.md>)行 69 登记：「R1–R4 就绪并经同类盲验通过后，才具备申报受控外部第三方核验的条件」。R1–R4（捕获序绑定/事件类型开放词表/跨捕获字段命名/覆盖完整性未知项）已固化于[两线整体独立复验](<../两线整体独立复验-2026-12-01/README.md>)所用的规则包附录 C；本页以**新的合成包**对 R1/R3/R4 及 R2 附加面做**第二次同类盲验**。规则文本不变——本环验证既有文本，不产生规则修订。

## 流程与封存

- 预注册（计划私有档，求解前冻结）→ 作者构建 9 案合成包与预期（先封后揭）→ 独立求解者仅持规则文本与匿名包盲判 → 封后对账。
- 规则包：RULES-G7 sha256 `28d994c68d6e88e3c4478df007067dbbb763b61c24f7025c420a34b9ed17591b`（同 [两线整体独立复验](<../两线整体独立复验-2026-12-01/README.md>) 封装，未改动）。
- 双侧封存哈希：

| 侧 | 文件 | sha256 |
| --- | --- | --- |
| 作者 | custody.json | `f97e9a48e75284d601b725bb9478dd91b3b33ebc8907e54addf61b807728b976` |
| 作者 | expected.json | v1 `381ff777f331258669ed112559ec242f982da5c75444fb2d310ba7ca2fa73d18` → v2 `fe4e188b30c9ff5fd3cd27815d7e527b02da8beeee0c1b352f09ac790ecff9a2` |
| 作者 | result.json | v1 `79269d4f5dc88f2c53873fefbdafb2e5327378e38c4f6d8ccf2f9fae48f1678c` → v2 `7f5b394995a7efbdc04b9c52c6a358549d6ba8a27a84e4a0cef59fe8e7641702` |
| 独立 | solver.py | `ad76873f7529646def8d2c220d38b9bf242088309df44a3a34f54c3825c871dc` |
| 独立 | result.json | `c2b3fa0de5acd521cad0743aa1f26f592959bb595daf2c0073bca99744767ed5` |

- 双方普通/-O 双跑逐字节同；独立侧申报歧义 0。
- **一轮对账的单字段词汇分歧（如实登记）**：gc09 slot2（体缺失 q）的 `q_shape`，作者 v1 记 null、独立侧记 `absent`。规则包内逐字沿用的 G7 判据函数语义为体缺失→`absent`，作者 v2 对齐该包内约定重封（整体标签与其余字段不变；v1 哈希存档于封存件）。重封后 **AGREE：39 项检查 0 流程失败 0 内容分歧**。

## 案集与结果（9 案，双侧一致）

| 案 | 线 | 考察点 | 整体标签 |
| --- | --- | --- | --- |
| gc01 | chat | 恒等对照 | registered_bytes_match |
| gc02 | chat | R1：物理文件序与槽序不一致，绑定以 custody 声明为权威 | registered_bytes_match |
| gc04 | codex | R2：名单外事件名（`response.reasoning_summary_part.added`） | coverage_unknown（unknown_preserve） |
| gc05 | codex | R2 卫兵：roster 事件名但 data.type 不一致 | reject_shape（invalid，R2 不得吞掉类型不一致） |
| gc06 | chat | R3：`error`/`isError` 同义错误标志 | registered_bytes_match（同义读法不触发覆盖损失） |
| gc08 | chat | R4：meta 承诺缺、体在档 | coverage_unknown（missing_meta） |
| gc09 | chat | R4 基础面：体文件缺席、meta 在档 | coverage_unknown（missing_body） |
| gc10 | codex | R2+R4 组合 | coverage_unknown（unknown_preserve+missing_meta） |
| gc11 | codex | 恒等对照 | registered_bytes_match |

计数：registered_bytes_match 4、coverage_unknown 4、reject_shape 1；supported_with_view/reject_binding/ambiguous_case 0。**R1–R4 各面均得到第二次独立盲验通过；R2 的开放词表读法未吞掉类型不一致卫兵案（gc05 判 reject_shape）**。

## 结论与边界

- **R1–R4 就绪项满足**：四条修订条款经第二次同类盲验（独立求解者仅凭规则文本）与作者判定逐案一致，未见影响裁定的文本歧义（独立侧另记 5 条未影响裁定的文本不足，留档私有）。
- 不冒称 G8 已满足：外部受控第三方复验仍需作者栈外参与者与授权（[门清单](<../观测规范冻结门清单-2026-11-23/README.md>)）。
- 合成包与冻结原档无关；体与包留私有，本页只发案清单、哈希与结论；不改规则文本与两试行页正文。
- 本页不改变正式 25 格、历史分数或既有冻结记录。

## 复现

无包访问权的读者可用本页案清单核对考察点与标签分布；持规则包与包哈希的复现者可按 [两线整体独立复验](<../两线整体独立复验-2026-12-01/README.md>) 同一判据文本独立重放。