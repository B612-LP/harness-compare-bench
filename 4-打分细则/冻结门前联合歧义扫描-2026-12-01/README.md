# 冻结门前联合歧义扫描（G6，2026-12-01）

对[冻结门清单](<../观测规范冻结门清单-2026-11-23/README.md>) G6 项「冻结前最后一轮跨两线联合歧义扫描未做」的一次预注册收口：把[DSH 观测口径校准](<../DSH观测口径校准-2026-11-19/README.md>)与[Codex Responses 观测口径](<../CodexResponses观测口径-2026-11-23/README.md>)两页积累的形状语料（反例、等价、负控、残余格与规范 §4 留账的控制面缺口，共 29 个形状）首次同置于[统一观测规范](<../Harness统一观测规范-2026-11-19/README.md>)一套规则下逐格裁决，两个求解者从规则文本**独立**导出预期矩阵再对账。分歧不现场改规则——登记为规范文本歧义清单，作为冻结前修订输入。

## 预注册与先封后揭

- 固定对象：17 个公开文件锚定在同一公开提交 `9049071f39139df2382939ae576115fffb229b19`（规范三件、两页校准、冻结门清单、首轮双线校准、等价表示校准、组合反例与分轴校准、数字口径候选、试行对齐、第五周验收对照）。
- 求解前预注册 PLAN v1.1（04:03+08 定稿）：形状清单、双线定义与同构格政策、预期词表六值（reject / unknown_preserve / accept_flag / detect_different / na / ambiguous）、页面词归一化（「拒／不可核／unknown／置空」为同类 gated 词，不构成内容分歧）、五个控制实例的字节级配方、输出 schema 与对账语义（矩阵分歧=预注册有效科学结局；仅封存或字节不符=流程失败）。PLAN 与 pins 不含任何预期矩阵。
- 作者解先封（SEAL-AUTHOR-v1，含 v1→v2 重封记录：v2 仅把泄漏词集参数化为本地私件，`suite.json` 字节未变）；独立子代理在同 PLAN/pins、禁读作者件的条件下盲算后封（SEAL-INDEP-v1）；封后对账。
- 双方各自双跑（普通与 -O）逐字节相同；双侧解的 sha256：

| 侧 | suite.json | verify.py |
| --- | --- | --- |
| 作者（本页发布的 [suite.json](<suite.json>) 与 [verify.py](<verify.py>)） | `e39d17f09230ff5fb8c3587cd17dcba6d57462c438af221c7d7ac67cdecb2f84` | `0c9a72a07080dfb59a499d41853b9a74ce4c7d18c751fb755219c3d43a1b6e4d` |
| 独立（留存私有档，不发布） | `55a2edc5bde9632d3d034ee626f3959082c57aeae400e6ee6b8055ffc7055283` | `901fa88aa97f6d4b938dcb221401d3172f36b225b9a106db3c4ec8c46d75dd45` |

## 流程层结论：29 项检查全部一致

封后对账（逐项含收据留存）确认：pins 提交与 schema 一致；形状空间相等（29 形状 × 双线 = 58 格，无缺无重）；counts 各自自洽；**五个控制实例的种子字节逐字节相同、ops 重放产物 sha256/size 全同、S2 截断偏移双侧同值（103）、X10 改写串同长且在种子中恰一次**；双侧 self-test（好例过门、两类坏例必败）通过；双侧 verify 交叉运行因 role 词表与参数用法差异拒绝执行，属信息性记录不判败。

## 矩阵层结论：19/58 格预期分歧（歧义发现，预注册有效结局）

作者 0 个 na、2 个 ambiguous；独立 1 个 na、7 个 ambiguous。19 格分歧分四类根因：

1. **「拒」态的有无（7 格，全在 codex 线）**：D2、D4、X1、X2、X3、X4、X8@codex——作者按统一规范三态（存在／确认缺失／不可核，规范 §5 三态行）不设独立「拒」结局，页面拒词按预注册归一化落 unknown_preserve；独立按两页格式门明文「拒」取 reject。
2. **accept_flag 的适用面（5 格）**：D1@dsh、D1@codex、D14@dsh、D14@codex、X7@dsh——作者把合法等值表示、名字陷阱类与 wire 字段集登记读作「接纳但标注」；独立分别读作 unknown_preserve、detect_different 或 ambiguous。
3. **ambiguous 的触发面（6 格）**：D13@codex、D15r@dsh、D15r@codex、D16r@codex、X5@codex（作者 unknown_preserve vs 独立 ambiguous）、X8@dsh（作者 ambiguous vs 独立 unknown_preserve）——两页对「两种读法均有文本支撑时是否强制申报歧义」无统一条款。
4. **同构格判定不一致（1 格）**：X2@dsh——作者判 representable=true（unknown_preserve），独立判 false/na；这正是预注册同构格政策明文「两侧判定不一致即歧义发现」的实例。

每格双侧的词值、读法与 pinned 行号引用完整登记在对账收据的 ambiguity_register（留存私有档）；此清单是规范另版收敛的直接输入，本页不裁决孰对孰错。

## 控制实例（控制面缺口补齐）

规范 §4 三条留账对应的确定性合成实例全部构造成功且双侧字节一致：S1 跨运行借证在 pair/coverage 层的合成控（预期 unknown_preserve）、S2 捕获截断精确控（截断点为第二行闭合花括号后、行尾换行前）、S3 unknown_view×reference_bound=false 组合实例（预期 unknown_preserve）、X10 本线同尺寸真改负控（Codex 线此前只有不同尺寸真改对照；假设 A=事件名视作名单族内、唯一操纵维度为 arguments 字段内 12 字节同长替换）、R1 非末尾记录类型改写（DSH 线 11-23 订正后的残余开放格，预期由规则文本独立导出）。

已声明的双侧差异：控制实例 ops 的 JSON 信封形态不同（作者嵌套式、独立平铺式），词汇与参数语义相同，产物逐字节同；X10 替换串匹配跨度一方按 11 字节计、一方按 12 字节计（含尾随引号口径差），产物与「同长恰一次」性质不受影响。

## 边界

- 不修改两页校准正文、规范冻结件、历史分数与正式 25 格；不改判任何旧票。
- 本扫描是规则文本对合成形状的裁决一致性检验，不是新的产品运行；不产生新的模型或产品证据。
- G6 完成不等于规范已冻结：19 格歧义清单待收敛后另版，随后仍需冻结门清单余项（G7 内部独立生成、G8 外部受控第三方核验需另行授权）。
- 发布件为作者侧解（其对 verify 的泄漏词集扫描以本地私件提供，公开运行时该面降级为静态词面）；独立侧 verify.py 因含私域字面不入公开仓，仅发布其 sha256 供封存链核对。
- 对账收据、双侧 SEAL 与 PLAN/pins 留存私有档；本页只登记结论、哈希与分歧类别。

## 复现

```bash
python3 verify.py --self-test
python3 verify.py --suite suite.json            # 门+完备性+控制实例复算
python3 verify.py --suite suite.json --repo <本仓根>   # 另加 cites 行号预查
```
