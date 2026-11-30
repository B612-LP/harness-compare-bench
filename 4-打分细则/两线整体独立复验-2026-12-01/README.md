# 两线整体独立复验：规则包×捕获组内全部槽位（内部，非作者盲算）

这是 [冻结门清单](<../观测规范冻结门清单-2026-11-23/README.md>) G7 两项的内部收口：此前「只更新已核子集」升级为**规则包×捕获组内全部槽位**，Codex 线首次达到「从原件独立生成投影」同级（此前只有镜像执行复审）。本页零新运行、零模型/产品接触；材料为既有捕获的匿名副本。

## 预注册与流程

求解前冻结的作业计划固定：四个既有捕获组（Chat 两组、Codex 两组，共 11 请求体+11 响应体）逐组成案，另加 8 个挑战案（整对对调／批准紧凑视图／同值非许可表示／撤销响应锚／物理副本／末帧缺 dispatch／名单外事件名／两响应对调）。规则包 = 此前位置绑定盲验作业规则（sha256 `4f31355…`，全值见下表）逐字不变，仅加附录：A 全槽化（每案分母=组内全部体）、B Codex 线 Responses SSE 门（两行帧+空行 dispatch+末帧须 dispatch+事件名限 13 种 `response.*` 名单（名单外按修订候选 R2 记 unknown_preserve 不静默拒）+`type` 一致+无 `[DONE]`；`q_shape=na_codex`）、C 修订候选 R1–R4 入包、D 整体标签优先序（reject_binding > coverage_unknown > reject_shape > supported_with_view > registered_bytes_match）、E 歧义申报出口。

流程与此前各环同款：作者构建匿名候选包与许可表（锚=各体元数据中先于本包存在的逐体 SHA-256，不含用户正文、真实路径或产品标识）→ 双跑逐字节同后封存 → 非作者只读规则与许可表独立重投影 → 封后逐体对账。

## 两侧封存与对账

| 交付 | 求解者 A（作者） | 求解者 B（独立） |
|---|---|---|
| 作业规则 RULES-G7.md | `28d994c68d6e88e3c4478df007067dbbb763b61c24f7025c420a34b9ed17591b` | 同左（复算一致） |
| 许可表 custody.json | `5bf08e41e424a2e22c44535271b766bb9e3969bbf30c44eb640bfe2441eb9476` | 同左（复算一致） |
| 裁定实现 | 私有留档 | solver.py `76e56308ea50fce95563977e5517ac06fb70bc9e603c3bca06d2817b3c1e677d` |
| 裁定结果 | 私有留档 | result.json `967d88f0f8609c204de1201b90f715173657e28d8b30d3b50a8f3c6d442aa049` |

**对账结论（AGREE）**：封后逐体比对，66 体六判据（bind／原字节／选值等／形状／流门）与 12 案整体标签**零分歧**；独立侧歧义申报 **0**；双跑（普通与 -O）逐字节同。

## 结果

| 案 | 内容 | 整体标签 |
|---|---|---|
| g7c01 | Chat 组甲（3 请求+3 响应，明文 SSE）全集 | registered_bytes_match |
| g7c02 | Chat 组乙（3+3，响应 gzip）全集 | **reject_shape**（真实发现，见下） |
| g7c03 | Codex 组甲（3+3）全集 | registered_bytes_match |
| g7c04 | Codex 组乙（2+2）全集 | registered_bytes_match |
| g7c05 | 组乙整对对调 | reject_binding |
| g7c06 | 组甲批准紧凑视图 | supported_with_view |
| g7c07 | 同值非许可表示（选值相等但表示不许可） | reject_binding |
| g7c08 | 撤销 title 响应锚 | coverage_unknown |
| g7c09 | 物理副本 | registered_bytes_match（与原件同标签，不冒称独立样本） |
| g7c10 | 末帧缺空行 dispatch（该案位置承诺=变换后体） | reject_shape |
| g7c11 | 名单外事件名（`response.queued`，锚撤销） | coverage_unknown（R2：unknown_preserve，不静默拒） |
| g7c12 | 两响应对调 | reject_binding |

**真实发现（两侧一致）**：Chat 组乙的第二个请求体声明角色为 title，但该体 989 字节、无 `tools`、也无 `reasoning_effort`，按规则 title 判据（须有 `reasoning_effort`）判 `unsupported`→角色形不合→该案 reject_shape；同族组甲的 title 体（1042 字节）有该字段判 `title`。「已锚（字节同）」与「形状合角色」两轴分离，均被规则唯一裁定。这是对既有组role声明的真实形状复核，不是合成反例。

## 它能说明什么、不能说明什么

- 说明：两线作业规则（含修订候选 R1–R4 与 Codex SSE 门）在**四个既有捕获组内全部槽位**上的裁定可由两名求解者从规则文本独立复现；Codex 线首次完成同级内部独立生成；R2「名单外→unknown_preserve」经第二次盲验（此前申报的修订候选得到实证支撑，但仍为候选，不自动升版）。
- 不能说明：DSH 页自身声明槽已由其页记载的受限原件独立投影覆盖（其页行53）；本环覆盖的是规则包×四个代理捕获组的全部槽位，不重复其页分账；外部受控第三方复验（G8）仍缺；不证明物理原件身份（逐字节同不等于同一物理件）；不构成新跑批或机制结论。
- 公开只含匿名派生与哈希；四组捕获的原件与其元数据留私有档。

复现：以本页哈希固定规则与许可表，任何求解者可在私有档上重放 12 案裁定并与两侧结果比对。
