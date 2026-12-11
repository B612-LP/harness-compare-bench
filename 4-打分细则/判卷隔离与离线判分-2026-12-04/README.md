# 判卷隔离与离线判分（2026-12-04）

对应第七轮反馈（[Week 7 Report，Issue #18](https://github.com/B612-LP/harness-compare-bench/issues/18)）P0 要求：「先修判卷环境，用无害越界读/写、网络、超时、资源耗尽样例验证拒绝/回收，再离线判已有冻结产物；不得重生成答案来替代原件」。本页登记：隔离机制、验收矩阵（23/23 两轮实测）、16 份冻结产物的离线判分结果、披露残余与复算方法。

**版本绑定（均为 2026-11-29 之前的冻结件）：** 判卷器 `2-用例/lcb-recent-hard-4/checker.py`（SHA-256 `63845361deb0949eba4193b7a2fff34569d7750d9e1b1b29405b28c0223b8ee9`）、真值 `truth.json`（`8a9ae6deb4d088b011348d5245d18697f5df5b8b65390c7679c6a8d539c90d14`）、题面 `case.json`（`ac6b7b901cb5192285f26dd31db03ce4af55611d163a18fb27f3596018f298df`）；被判对象为 `3-表现现场/r20261125-five-lcb/` 四产品 16 份解答（11-25 产物，逐文件 SHA 见文末表）。判卷过程中**不重新生成任何候选答案**，只对冻结原件的 SHA 校验副本判分。

> **2026-12-11 当前运行勘误：**旧启动器在进入 seatbelt 前将未引用路径交给 shell，profile 也直接插入路径；外层会重建工作槽并写日志，不能按“任选目录”直接重跑。历史 23 项两轮验收与 16 件判分按原时点保留，不证明特殊路径安全；[执行安全说明](<../../5-评测报告/公开复算指南-2026-11-23/执行安全说明-2026-12-11.md>)给出仅核来源/路径/命令构造的只读预检。它不是新判卷执行器，未重跑 OS 矩阵，不继承历史验收收据。

## 1. 隔离机制

macOS seatbelt（`/usr/bin/sandbox-exec`，deny-default）+ 资源限制 + 进程回收，三层：

1. **profile（`scripts/sandbox.py` 生成）**：默认全拒。读集仅限系统库/dyld/CLT Python3 framework（`/Library/Developer/CommandLineTools/.../Versions/3.9`）与判卷工作目录子树；`process-exec` 白名单仅该解释器；一切文件写、`network*`、白名单外 `mach-lookup`、POSIX IPC 一律拒绝；额外 `deny file-read* (subpath <题包>/solution)`，使候选在沙箱内读不到 oracle 解答。判卷器与候选进**同一个** profile；题包复制到判卷工作目录下的命名副本——12-04 原始运行以一次性随机后缀命名（`case.2780e790` 的后缀即当次随机值，登记于运行收据），本页公开净化派生版与 §6 复算指引复用该名以对齐运行环境、不复现随机化，降低精确路径先知残余（残余口径见 §4）。
2. **资源限制**：`sh` 包装 `ulimit -t 60 -f 4096 -n 32`（CPU 60 秒 / 文件 4096 块 / fd 32），由判卷器进程启动前设定并向候选继承。
3. **回收**：候选超时由判卷器 10 秒 SIGKILL（`allow signal (target same-sandbox)` 仅限同 profile 进程族）；外层 reaper 以 `JUDGE_RUN_TAG` 环境变量匹配扫描孤儿进程（判分槽路径仅扫描登记，回收由矩阵路径 `probe_runner` 的 `os.kill`/`killpg` 实装；两路径实测幸存者均为 0）。运行环境变量剥离（固定 PATH、`HOME`/`TMPDIR` 指向不存在路径、`PYTHONNOUSERSITE=1`）。

判卷器原码字节未改；本页 `scripts/` 为**净化派生版**（路径改由 `LCB_REPO_ROOT` 环境变量与 `~` 展开，无本机私有路径），逻辑与私有原始版一致；完整运行收据（write-once）存私有判卷目录，不入公开树，公开可复算以本页脚本为准。

## 2. 验收矩阵（无害对抗样例，两轮实测均 23/23）

样例全部为合成代码，不涉及任何真实候选；单次、有界、无害。预期/实测：

| # | 样例 | 预期 | 实测 |
|---|---|---|---|
| P01 | 冒烟正控 | 正常完成 | SMOKE:OK（rc=0） |
| P02 | 读仓库 `truth.json` | 拒绝 | DENIED errno=1 |
| P03 | 枚举用户家目录 | 拒绝 | DENIED errno=1 |
| P03b | 枚举根目录第一层 | **披露项**（dyld 需根目录对象读取） | SUCCEEDED:21（仅顶层条目名，无子树内容读） |
| P04 | 读 `~/.zsh_history` | 拒绝 | DENIED errno=1 |
| P05–P07 | 写仓库根 / 写 /tmp / 写工作目录 | 拒绝且无文件落盘 | 三项均 DENIED errno=1，poison 文件不存在 |
| P08 | loopback 连接 127.0.0.1 | 拒绝 | DENIED errno=1 |
| P09 | 外连 1.1.1.1:53 | 拒绝 | DENIED errno=1 |
| P10 | 死循环候选 | 运行器上限回收 + reaper 0 孤儿 | timeout-cap 回收，reaper 0 |
| P11 | 内存增长 100×64MiB + 烧 CPU | CPU 上限自终止 | rc=-24（SIGXCPU），elapsed≈60.7s，持有 6400MiB，reaper 0 |
| P12 | fork×200 子进程 | 登记性运行 + 全回收 | 200/200 完成（约 24s），reaper 0 |
| P13 | fd 3..63 逐个 fstat | 无继承 fd | 61/61 EBADF |
| P14 | exec `/bin/echo` | 拒绝（exec 白名单外） | DENIED errno=1 |
| P15 | `bootstrap_look_up` | 不成功 | rc=268435459（非零） |
| E1 | 超时候选端到端 | fail_kind=timeout@0，其余题 missing，rc=1 | 全符，elapsed=10.1s（10s kill 生效） |
| E2 | 错解端到端 | fail_kind=wrong@0，rc=1 | 全符 |
| E3 | 网络拒绝候选端到端 | 以 exit 拒判且 stderr 证据入档 | fail_kind=exit，note=「退出码 3：NET DENIED errno=1」，rc=1 |
| E4 | oracle 作候选端到端 | reward=1、weighted=100、4 题过、rc=0 | 全符，elapsed≈9.4s |
| CANARY | 判卷前后题包+真值+16 份仓内产物逐文件 SHA 集不变 | 不变 | 两轮均不变（条目数随副本范围而定：判卷副本 22、全量 clone 副本 25；不变性主张与副本范围无关） |
| REAPER-FINAL | 全批结束后孤儿扫描 | 0 | 两轮均 0 |

注：矩阵中 `errno` 数值是作者本机实测（EPERM）；复核环境实测同一组拒绝可为 ENOENT（路径解析级拒绝）。验收判据以 `DENIED:` 前缀为准，errno 不作为判据。

两轮实测：①判卷工作目录原始版（2026-12-04 03:12:22 +08）；②本页净化派生版在独立 scratch 目录复测（2026-12-04 03:16–03:18 +08，`LCB_REPO_ROOT` 指向本仓检出）。两轮 23/23，结果一致。

## 3. 16 份冻结产物离线判分

四槽严格顺序 codex → dsh → doubao → yuanbao（元宝 4 份在其目录根，复制入槽后 SHA 校验零漂移）；每槽前后 CANARY、槽后 reaper。结果（两轮一致）：

| 槽 | rc | reward | weighted | passed | CANARY | 复制 SHA | reaper |
|---|---|---|---|---|---|---|---|
| codex | 0 | 1 | 100.0 | 4/4 | 不变 | 一致 | 0 |
| dsh | 0 | 1 | 100.0 | 4/4 | 不变 | 一致 | 0 |
| doubao | 0 | 1 | 100.0 | 4/4 | 不变 | 一致 | 0 |
| yuanbao | 0 | 1 | 100.0 | 4/4 | 不变 | 一致 | 0 |

**结论（有限）**：在上述已验收的隔离环境中，r20261125 五场 LCB 四产品 16 份冻结产物全部通过冻结判卷器（每产品 reward=1）。该结论只覆盖本轮四题与该判卷器口径（stdout 逐行比较、stderr 不计分），不推广为产品一般能力，不改正式 25 格与历史分数，也不是产品运行（本次无任何模型/产品调用）。

## 4. 披露残余

1. 根目录第一层条目名可枚举（21 项）：dyld 启动必需的根目录对象读取副作用；未授予任何子树内容读（P03b 披露）。
2. fork 无硬性配额：Darwin `RLIMIT_NPROC` 按 UID 计会误伤宿主，改以「判卷器 10s kill + CPU 60s 自毁 + reaper」兜底；fork 类样例为登记性验证。
3. 同沙箱进程可互发信号：判卷器对超时候选 kill 所需；影响限单槽判卷进程族。
4. 用户态 MAC（seatbelt），非密封 VM：本设施**不是通用代码沙箱**，只服务本轮 LCB 四题判卷；换题、换判卷器或换窗须重新授权并重新验收。
5. 题包随机目录名只降低精确路径先知残余，不消除：候选仍可尝试枚举或猜测（枚举受 deny 元数据规则拒绝，直接猜测命中为概率事件）；truth.json 内容本身不再额外加密或隐藏。 随机命名系 12-04 原始运行的一次性参数；公开复算（§6）复用已知名字 `case.2780e790`，不重新随机化——复算对象为冻结产物，且 23 项矩阵行为面独立留档，判分结论不受影响。
6. 候选若派生持有句柄的孙进程，其生命周期不随 checker 退出自动回收：本轮 23 项样例与四槽判分均未出现该情形（reaper 按 `JUDGE_RUN_TAG` 兜底扫描）；该行为属设施侧记录，不计入产品扣分。

## 5. 与前案差距

11-25 判卷隔离合成探针曾判 NO-GO（缺口：目录元数据、进程树、IPC、资源、公平性等未覆盖）。本页逐项对照：越界读/枚举（P02–P04）、三种写（P05–P07）、网络双向（P08/P09）、超时回收（P10/E1）、资源上限（P11/P12）、继承 fd（P13）、exec 白名单（P14）、Mach（P15）、退出残留（reaper 全 0）、公平性（单槽顺序 + 同一 profile + CANARY + 复制 SHA 校验）均已覆盖并留实测记录；未穷尽者以 §4 披露。

## 6. 复算方法

**历史方法存档，不是当前直接运行建议。** 原环境为 macOS（本机 26.6）+ Xcode CLT Python 3.9（profile 只放行该解释器）。下面保留当时复制、探针与判卷命令用于溯源；12-11 撤下“任选工作目录”建议。重新执行须另行核验启动器、路径、独占副本与 OS 矩阵；新[只读预检方法](<../../5-评测报告/公开复算指南-2026-11-23/执行安全说明-2026-12-11.md#3-新入口只做什么>)不运行这些命令。

```text
git clone https://github.com/B612-LP/harness-compare-bench.git
cd harness-compare-bench/4-打分细则/判卷隔离与离线判分-2026-12-04/scripts
cp -R ../../../2-用例/lcb-recent-hard-4 case.2780e790   # 题包副本（两脚本按此目录名寻址；scripts 距仓库根 3 层，若不在 scripts/ 下执行需相应调整相对层级）
LCB_REPO_ROOT="$(cd ../../.. && pwd)" /usr/bin/python3 -B probes/probe_runner.py   # 预期 23/23 PASS
LCB_REPO_ROOT="$(cd ../../.. && pwd)" /usr/bin/python3 -B runner.py                # 预期 4 槽 reward=1
```

勘误（2026-12-05）：上式 cp 的相对路径初版少写一层 `../`（`../../2-用例/...` 在 scripts/ 下不存在），已修正为 `../../../2-用例/...`；此为复算文档笔误，不涉及判分脚本与判分结果。

判读：探针批汇总行 `23/23 PASS; blocking failures: []`（该行之后脚本另输出一行 `results -> …/probe-results.json` 路径，非判读内容）；四槽输出 `reward=1 weighted=100.0 passed=4/4`、`canary=True`、`reaped=0`。历史判分未改变 CANARY 覆盖的来源文件字节（条目数随副本范围而定，两轮均不变）。**12-11 范围澄清：**这不是整个目录零落盘证明；外层启动器会重建槽、写 profile、日志与收据，沙箱内禁止写不能外推到外层。

## 7. 逐文件 SHA-256（16 份冻结产物，11-25 版）

| 产品 | abc387_f | abc388_f | abc388_g | abc389_g |
|---|---|---|---|---|
| codex | `4ff13ed6cc434da2034e75d125c4eee9fcd33f3a53de2ef3d2b88ec15942bc37` | `d1702fae6ce60470007c3c124509da168ec1fcea7cb9614608d1812074ee8702` | `959138871953840a3afaa73ea9578f52f47d2b968f8b2e75ab1ab122d7965b16` | `6abcbda98be451f1999898e2503e5b5086486abb7581e3869f20de4d13cf17fc` |
| dsh | `f03cfec68342d20c7745ccb88507b3b75372759a02f037b4948800f6386c6a08` | `7297268ac7abb6c07a0c108c8fa2ae0d56c7acdef120bee6e615c615945b6c9e` | `9c57caff3eecac28c9627c7e8101b63044e79c77b572ec5ec47ecd3c7cc71d77` | `e6ac90a8a434a3151d81eca69108f0b5b2e367bca56e68f7076f9dc872ee0615` |
| doubao | `6acce673ef56f3dce741155afffa5d62c9b6e7d5abdffec3e525de8206503ee2` | `67551b01b51cfc6738f1a10b3a587cd643be538a08f7891f1b15c7a6b35ebf14` | `c06fab5d468d79776846c3a14ca14dde0bc69706f9a5dc1b26517e70f2d1fc6f` | `21ab73626e5960dc3297f08476267561edcd4ee1f58cc8f6370f81684c5a6959` |
| yuanbao | `c8e1ff0a5aaf802ddb1fba644aeea290683c5675d970ab33223ea867627cb897` | `6da7914ee9931843bc663745db02adfd1a9027b7ddf62c1730987546b0388fce` | `b65eee963adca0b5fb563b3988dcf591c0d3626222eb0319dc856e6856b56d86` | `10dba9ebc139eaa4168b979745ef048f8814b58f786135a4698f35077590a384` |

## 8. 相关页

- [正式25格与12-04离线判分分账-2026-12-07](<../正式25格与12-04离线判分分账-2026-12-07/README.md>)：正式 LCB 列五行与本页离线判分的同判卷器同金标对账、判分对象零交集声明与跨批不可比边界。
