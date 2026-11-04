# 论文框架：每章说什么、起什么作用、放什么图

状态：2026-10-09 草案。Related work 一章等文献综述完成后再定。章节编号按这个顺序；正文现在的 `main.tex` 要照此重排。

读者：审稿人（RTSS/RTAS/ECRTS 一类）。他们知道 cause-effect chain、data age、TSN，不一定知道 JLD。

---

## I. Introduction（1.25 页）

**说什么（按文献综述修正后的段落计划；10-09 的草稿要照此改）。**
- P1 场景：分布式实时应用 = 多速率 chain + data age；任务分布在多个节点，节点间走 TSN；任务 + TSN 联合调度已有工作（Craciunas & Serna Oliver'14、McLean'22、Li'25）。
- P2 多速率为什么难："读谁"由 schedule 决定，不由任务图决定；例一（C → D，age 20 对 10）。
- P3 两类现有办法：LET 固定读写时刻（Maia、fLET），JLD 固定顺序（Becker，scheduler 执行，schedule-agnostic）。JLD 的两个开放问题，措辞要准：(a) 完备性——Becker 是带回溯的 DFS，最坏指数，"unsuccessful" 不证明无解；Craciunas 用生成 + 多项式 DP 检查避开枚举，但仍不完备；(b) 可调度性——Becker 不查；Klaus 在 partitioned EDF 上执行给定的 JLD；Craciunas 查单核 EDF enforceability + demand bound；全部是单核或共享内存多核，没有网络。
- P4 网络化平台：现有 co-scheduling 为给定的流排任务表和 GCL，链是单速率或存在性约束，不决定 job 级依赖；FIFO 在 TSN 调度里靠 isolation 约束处理（Craciunas'16、Xue'24）。新观察是 FIFO 对 JLD 集合的后果：Fig. 1 反例，普通网络排得出、TSN 对任何计算顺序都排不出 ⇒ 可调度性是整组 + 平台的性质，不能按边、按对判，延迟不是常数。
- P5 我们做什么：一段讲完循环（设计对象、两个要求、先便宜后贵、极小集合、从 sink 往回、每加一条查一次、幸存者交精确求解）。
- P6 四条贡献：(1) 两个要求 + 偏序 + 两个引理 + 定理（引 fLET 作类比）；(2) 直接构造全部极小集合，完备：找不到即不存在；(3) 链路不是处理器 + 整个平台上的 sound 检查；(4) 评估（接上端到端后换数字）。
- P7 结构。

**作用。** 让审稿人在翻页前记住两句话："哪组 JLD 排得出是整组 + 平台的性质"和"只需要看极小的 DA-guaranteed 集合"。

**图。**
- Fig. 1：FIFO 反例，三条时间线并排（普通网络排得出 / TSN f 先 D 超时 / TSN g 先 B 超时）。来源 `meeting_slides/09-30/fifo_schedules.png`，改成论文风格（黑白可读、字号）。

**要注意。** 对 Craciunas 2026 的描述要准确（他们已经查 EDF 下的可执行性和可调度性，单核）；不说"必须先生成 JLD"。

---

## II. System Model（0.75 页）

**说什么。**
- 应用：任务（周期 T、WCET C、deadline = T、放在哪个节点的哪个 CU）、数据边、流（帧长、queue 由 PCP 给定、路径给定）、链和上限 L。
- 时间：一个 hyperperiod 从 0 起；job τ_k 的 release/deadline；每个 producer job 发一帧；同一条流的帧按序号；帧在 hyperperiod 内送到。
- 平台：节点（每个 CU 一次一个 job，启动时间自由，不是 EDF）；TSN 交换机（每端口若干 queue、GCL 由我们合成、queue 内 FIFO、store-and-forward、一条链路一次一帧）。
- data age 定义：sink job 结束 − 它用的数据的 source job 开始，沿链回溯；要求 ≤ L。
- 输出：一组 JLD + 每个 job 的开始时间 + 每一帧在每条链路上的开始时间（GCL 由此得出）。

**作用。** 把后面所有定义用到的东西一次说清；明确"GCL 是输出不是输入"、"帧长和 queue 是输入不改"——这两点老师定过。

**图。**
- Fig. 2：running example 的平台 + 应用（4 节点 3 交换机，f/g/h 三条流，两个 queue，三个共用端口）。来源 `jld_pruning/cosynth/figures/tsn_walk_setup.png`。
- Table I：符号表。

**要定的。** data age 算到用这份数据的 sink job（现在的定义）还是下一个 sink job；只看一个 hyperperiod。两个都在"open issues"里提一句。

---

## III. Job-Level Dependencies and the Two Requirements（1 页）

**说什么。**
- JLD (k, l) 定义（Becker）：l 用 k 或更新的数据；实现 = 先后约束（local：在 producer job 之后；remote：在帧到达之后）；为什么是"或更新"不是"恰好"（一句）；继承；没有 JLD 的 job 读手头的。
- 集合 Ψ 是设计对象；schedule 实现 Ψ 的定义（走 METHOD_WALKTHROUGH 第 3 节那段）。
- 两个要求：schedulable；DA-guaranteed；第二个以第一个为前提。
- DA-guaranteed 怎么判：最坏 age = d(sink) − r(source)；θ = ⌈(d − L)/T_source⌉（至少 0）；多任务链沿 JLD 回溯 source（例二三个集合的表）。
- Follows（成对、只用传输时间）和 reach（沿 Follows 能追到的最新 source）。

**作用。** 给出 IV 节定理和 VI 节检查都要用的词汇；把"便宜的要求"和"贵的要求"分开。

**图。**
- Fig. 3：例一 C → D 的时间线，D1 读 C0（age 20）对读 C1（age 10），L = 30 / 15。小图。
- 可选：`jld_after_vs_exact.png`（"之后"和"恰好"的区别），如果篇幅允许。

---

## IV. Only the Minimal DA-Guaranteed Sets Matter, and How to Build Them（1.5 页）

**说什么。**
- 集合的偏序（更弱 / 更强）。
- Lemma 1：加强保持 DA-guaranteed。Lemma 2：减弱保持 schedulable（含 TSN：同一 schedule、同样 queue 顺序）。Theorem 1：存在 DA-guaranteed 且 schedulable 的集合 ⇔ 某个极小 DA-guaranteed 集合 schedulable。Corollary：一次拒绝排除所有更强的集合。
- 为什么先 DA 后可调度（代价）。
- GENERATE：JOBS 顺序（sink 任务所有 job → 前一任务 → …）、CHOICES 三种情况、reach、伪代码（Algorithm 1）、例二完整 trace（两条分支、两组）。
- Proposition：对链，GENERATE 输出恰好是全部极小 DA-guaranteed 集合（证明或证明梗概）。DAG 的情况在 open issues。
- 复杂度一句：分支只在中间任务、极小集合数通常很少（实验里中位数 1），最坏指数。

**作用。** 这是"理论贡献"一章：回答 Craciunas 说的"propagation tree 枚举指数"和"失败不证明无解"。

**图。**
- Fig. 4：例二的 10 个集合按强弱排的图，绿色 DA-guaranteed，红框极小（`minimal_net.png` 右半）。
- Algorithm 1：GENERATE（`generate_pseudocode` 的内容，排成 algorithmic）。
- 可选 Fig.：搜索树（`generate_tree.png`）。

**要兑现。** Lemma 2 在 TSN 上的证明要写出来；Proposition 的证明至少对链写完整。

---

## V. A Link Is Not a Processor（0.75 页）

**说什么。**
- CU 上的时间表选 job；GCL 选 queue；queue 内 FIFO；关 gate 关整个 queue。
- Fig. 1 的反例完整推导：三种情况全死（f 先、g 先、换计算顺序）。
- 三个结论：可调度性是整组 + 平台的性质；网络延迟不是边上的常数（同一帧 1 ms 或 4 ms）；什么时候 TSN 和普通网络没区别（等长帧、链路空闲、queue 够多）——诚实的边界。
- 推论：任何按边、按对判断的方法在 TSN 上不 sound；这就是 VI 节检查必须看整组的原因。

**作用。** 全文最容易让审稿人点头的一节；也是 related work 里 TSN co-scheduling 那一线没做的事。

**图。** Fig. 1 已在 intro；这里可加一张小图说明"GCL 选 queue、FIFO 选帧"的机制（可选）。

---

## VI. The Check（2 页）

**说什么。**
- 大体怎么做（METHOD_WALKTHROUGH 10.1 那段）：整个系统一张时间表 + 每个资源上已确定的先后；每一条都是任何实现 Ψ 的 schedule 必须遵守的；空了就"一定排不出"；不排 schedule。
- 时间表怎么建；把时间范围连在一起的约束；推时间（两步公式）。
- 规则一：一个资源上所有排得下的顺序；精确（任意帧长、任意 queue 数）；实现为按"每条流发到第几帧"计数的 DP；状态上限。
- 规则二 (a)(b)(c)：FIFO 沿共用端口；不同 queue 没有这条。
- 循环与判决；Algorithm 2。
- Theorem 2（soundness）：写进表的每一条在任何实现 Ψ 的 schedule 里成立 ⇒ "一定排不出"不会错。要写成正式证明（现在是论证）。
- 不完备：一次只看一个资源；四帧例子一段；"试一层"作为可选第三条规则。
- 复杂度：推时间和规则二多项式；规则一每个资源指数（按流数）。
- running example 浓缩版：第 0–4 步每步的结论（一张"先后"图 + 一张表），第四条被拒。

**作用。** 方法的核心机制；要让审稿人相信它是 sound 的，并且知道它为什么便宜、为什么会漏。

**图。**
- Fig. 5：每步得出的先后（`check_orders.png`，一列一步、一行一个端口）。
- Fig. 6：最后一跳的三种顺序（`tsn_walk_last_hop.png`）——说明"两帧两帧看不出来"。
- Algorithm 2：CHECK。
- Table II：running example 每步的时间范围变化（只列变了的）。

---

## VII. The Method End to End（0.5 页）

**说什么。** GENERATE 和 CHECK 怎么交替（每加一条就查；被拒回退；完整集合交给精确求解；求解失败换下一个极小集合）；精确求解器的模型一句话（CP-SAT：job/帧的开始时间、每资源不重叠、FIFO 布尔、JLD 约束）；独立验证；总体保证：输出的 schedule 实现一个 DA-guaranteed 集合 ⇒ 所有链满足上限；完备性相对于检查 sound + 求解器精确。代价 = 集合数 × 每个集合的代价。

**图。** Fig. 7：方法总览（`method_flow.png` 改成论文风格）。

---

## VIII. Evaluation（1.5 页）

**说什么。**
- 设置：平台（4 节点 3 交换机一条线）；instance 生成（链 k×n、分层 DAG、周期池、WCET、放置、帧长、queue）；JLD 集合怎么抽（四种模式）；裁判（CP-SAT 带 / 不带 FIFO）；"只因 FIFO"的定义。
- RQ1：检查拒掉多少精确求解判为排不出的集合，错杀多少。Table III（现在 `eval_dag_table`）。
- RQ2：只因 FIFO 的那一类覆盖多少；规则二 (c) 的贡献。
- RQ3：时间——中位数、平均、尾部；和 CP-SAT 比；规模增长。
- **端到端实验（投稿前必须补）**：GENERATE + CHECK 对 GENERATE + 每步 CP-SAT，在 CP-SAT 开始变慢的规模上：多少条链/DAG 得到解、省了多少次求解、总时间。
- **对 Becker 的对照（可选，compute-only）**：他的贪心找到 / 报失败的情况里，我们各找到几个极小集合；他报失败而我们有解的比例。
- 诚实段：JLD 集合是随机的（除非端到端做了）；"0 错杀"相对于共享模型的裁判；规模上限。

**这个领域的评估惯例（从 20 篇里归纳，照着做审稿人不会挑）：**
- Benchmark：几乎都用 WATERS'15 生成器——周期 {1,2,5,10,20,50,100,200,1000} ms、份额 3/2/2/25/25/3/20/1/4 %（angle-sync 15 % 通常丢掉再归一化）、ACET 按周期 Weibull + BCET/WCET 因子、每系统 30–60 条链、每链 1/2/3 个激活周期（70/20/10 %）× 每周期 2–5 个 runnable（30/40/20/10 %）、无循环周期转换、**L = 所涉不同周期之和**；每个利用率点 1000 组任务集，UUniFast。我们的 36 任务 DAG 和重复周期不符合 WATERS，要写 "WATERS-inspired" 并列出偏差。
- Baseline：Becker'16 / MECHAniSer（Craciunas、Verucchi 都拿它比）、Verucchi'20、SMT 精确求解（Li、McLean、TAS 综述）。我们至少要有 Becker 贪心（compute-only 对照）和 CP-SAT 每步求解（时间对照）。
- 指标：成功 / 有效比例（Craciunas 的 DA / Enforceable / Fully valid 三级）、延迟归一化（对 HP、对 LET、对精确下界）、运行时间（中位数、CDF、箱线，对数轴）、每链 JLD 数、尝试次数。
- 图：成功率分组柱状、运行时间 CDF / 箱线（log）、成功率随任务数 / 利用率 / 上限系数的折线、两种方法逐实例散点、计数表。

**图。**
- Table III：按应用类型的拒绝率表。
- Fig. 8：拒绝率 / 漏掉数随任务数变化。
- Fig. 9：每组时间分布（检查 vs CP-SAT，箱线或 CDF）。
- 端到端实验的表。

---

## IX. Related Work（0.75–1 页，按主题分四段，每段末尾一句对比）

这个领域的 related work 全是按主题、不按时间；放在第 II 节（Becker、Verucchi、Klaus、Maia、fLET、Li、Xu）或倒数第二节（Craciunas、DAC'26、Sun、ECRTS'23）都有；每段最后一句是对比句（"but their work assumes the JLD set is already given"）。我们放倒数第二节。

**第 1 段 — cause-effect chain 的端到端延迟分析。** Davare'07、Feiertag'09（MRT/MDA 语义）、Dürr'19、Kloda'18、Becker'17、Günzel RTAS'21 / TECS'23（augmented job chain、cutting theorem、分布式用 communication task 组合）、Günzel ECRTS'23（MRT = MDA）、tutorial TECS'24（定义、20 种分析的表）、DAC'26（timing anomaly、固定 job 级通信）。*定位句：* 这些工作分析**给定** schedule 或调度器的延迟，分布式情形把网络抽象成一个带响应时间上界的通信任务；都不决定 consumer 该读哪个 producer job。我们沿用它们的定义（job chain、reduced data age）和等价结果。

**第 2 段 — job 级依赖 / 先后约束的合成与执行。** Forget'10 / Pagetti'11 / PRELUDE（extended precedence 编码进 release/deadline，设计者给定）；Becker'16 + MECHAniSer（JLD 定义、Follows、propagation tree、贪心、schedule-agnostic、不完备、只给一组）；Klaus'18/'21（在多核上执行给定 JLD 的变换、开销、交叉链）；Becker ASP-DAC'24（task merging）；Craciunas'26（generate-and-verify、多项式 DP checker、EDF enforceability + demand bound、GNN 生成器）；Verucchi'20 和 Saidi'17（枚举全部 job arrangement 成单速率 DAG，挑最好的可调度的）；Sun'23（丢 job）；fLET（communication pattern 的偏序和单调性，LET 下）。*定位句：* 都是单核或共享内存多核；JLD 集合的可调度性要么不查（Becker）、要么只查单核 enforceability（Craciunas、Klaus、Forget）、要么用枚举代替（Verucchi）；没有方法构造**全部极小**集合或证明不存在；都没有网络。我们补的是：极小性理论、从 sink 往回的直接构造、网络化平台上的整组可调度性。

**第 3 段 — LET 与确定性通信。** Giotto/LET；Biondi'18；Martinez'18/'20；Bradatsch'16；Ernst'18 system-level LET；Kordon'20；Maia'23（schedule-aware LET + JLD）；fLET；Bini'23；DAC'26 DDF / 多缓冲。*定位句：* LET 靠固定读写**时刻**固定数据流；JLD 靠固定**顺序**，保留 implicit communication 的延迟；我们的 JLD 同时作用于节点上的 implicit communication 和网络上的帧。

**第 4 段 — TSN 调度与 task–network co-scheduling。** TAS 调度（Craciunas'16 SMT + frame/stream isolation；Serna Oliver'18；Dürr'16；Pop'16；Xue'24 综述，含 FIFO / queue isolation 问题）；任务 + 网络联合调度（Craciunas & Serna Oliver'14/'16 TTEthernet；Zhang'14；Lukasiewycz'12 / Sagstetter'14；Feng'21；Wang'24；Minaeva'20；Li'25 SMT + 单速率 task tree + 每 queue 单流隔离；McLean'22 元启发 + list scheduling + 多速率 task chain + GCL；Xu'24 placement + CQF）。*定位句：* 这些为**给定**的流合成任务表和 GCL，链是单速率或存在性约束（"每个 source job 存在一条按序执行的 job 链"），FIFO 干扰靠隔离约束绕开，从不决定 job 级依赖；我们证明 FIFO 顺序改变哪些 JLD 集合排得出，并把 JLD 和 GCL 一起合成。

**（可选）第 5 段 — 平台。** AD 系统模型与中间件综述（Wu & Shi'26）、商用网卡上的确定性发送（KeepON）——只作"调度出的发送时刻可实现"的动机。

全部 20 篇的逐篇笔记（问题、模型、方法、评估、结构、和我们的关系）在 `paper writing/related_work_notes.md`。

---

## X. Conclusion and Open Issues（0.25 页）

GENERATE 与 CHECK 在长链 / DAG 上的集成状态；Follows 第二个条件；漏网的处理（试一层 / 联合表）；data age 定义与稳态；形式化证明；规模。

---

## 图表总清单

| 编号 | 内容 | 来源 / 要做 |
|---|---|---|
| Fig. 1 | FIFO 反例三条时间线 | `meeting_slides/09-30/fifo_schedules.png` → 重画成论文风格 |
| Fig. 2 | running example 平台 + 应用 | `jld_pruning/cosynth/figures/tsn_walk_setup.png` |
| Fig. 3 | 例一 C → D 两种读法的 age | 新画，小图 |
| Fig. 4 | 例二 10 个集合的偏序图 | `meeting_slides/10-07/minimal_net.png` 右半 |
| Fig. 5 | 检查每步得出的先后 | `meeting_slides/10-07/check_orders.png` |
| Fig. 6 | 最后一跳三种顺序 | `jld_pruning/cosynth/figures/tsn_walk_last_hop.png` |
| Fig. 7 | 方法总览 | `meeting_slides/10-07/method_flow.png` |
| Fig. 8 | 拒绝率随规模 | 新画，数据 `exp_tsn_merge_dag.jsonl` |
| Fig. 9 | 时间分布 | 新画，同上 |
| Alg. 1 | GENERATE | `generate_pseudocode` 内容 |
| Alg. 2 | CHECK | `check_pseudocode` 内容 |
| Table I | 符号 | 新写 |
| Table II | running example 每步变化 | METHOD_WALKTHROUGH 10.8 |
| Table III | 评估主表 | `eval_dag_table` |

---

## 每章要兑现的证明 / 实验（风险清单）

| 章 | 要兑现 | 现状 |
|---|---|---|
| IV | Lemma 2 在 TSN 上成立的证明 | 论证有，未写成证明 |
| IV | GENERATE 输出恰好是极小集合（链） | antichain.py 小例子暴力验证；证明未写 |
| VI | Theorem 2 soundness | 论证有，未形式化 |
| VI | 规则一的 DP 等价于枚举 | 3000 个随机资源对过（exp_tsn_merge selftest） |
| VIII | 端到端实验 | 未做；GENERATE 还没接到 Checker 上 |
| VIII | 对 Becker 的对照 | 未做 |
| III | Follows 第二个条件（local 边覆盖） | 定了，代码没加 |

---

## 措辞红线（文献里已有的东西，这样说会被打回）

| 想说的 | 为什么不行 | 改成 |
|---|---|---|
| 没有人检查 JLD 集合的可调度性 | Craciunas'26 查 EDF enforceability + demand bound；Klaus'21 partitioned EDF 变换；Forget'10 FP 精确测试 | 只在单核上查过（变成 offset/deadline 后做 EDF 测试）；没有网络；在 TSN 上整组的可调度性不能化成逐资源测试（FIFO） |
| 合成 JLD 必须枚举 propagation tree | Becker 是带回溯的 DFS（最坏指数）；Craciunas 用采样 + 多项式 DP checker 避开了枚举 | 没有一个现有方法是完备的："unsuccessful / Infeasible" 不证明无解 |
| JLD 让 data age 和 schedule 无关 | Becker 原话是 "regardless of the scheduling decisions"，且依赖 job 窗口假设；Craciunas 指出 Becker 的 Dmin = Rmin + C 假设延迟发布或固定执行时间 | JLD 对每一个实现它的 schedule 都给出上限；明确我们对什么 schedule 量化（开始在 release 之后、结束在 deadline 之前；执行时间 ≤ WCET 时结论只会更好） |
| data age = sink 结束 − source 开始（"标准定义"） | 这是 Feiertag / Dürr 的 reduced data age（MRDA）；Günzel/AUTOSAR 的 MDA 延伸到 sink 的下一次写 | 点名是 reduced data age；说明和 MDA 的关系（至多差 sink 一次写的间隔）；MRT = MDA 只对非 reduced 指标、warm-up 之后成立 |
| 第一个把任务和 TSN 一起排、带链延迟的 | Craciunas & Serna Oliver'14、Zhang'14、McLean'22、Li'25 都做了 | 第一个为多速率 data age 把 **job 级依赖**和 GCL 一起合成 |
| 现有 TSN 调度没考虑 FIFO | Craciunas'16 的 frame/stream isolation、Li'25 的每 queue 单流、Xue'24 综述都处理了 | 新的是它对 JLD 集合的后果：普通网络排得出、TSN 排不出 ⇒ 可调度性是整组 + 平台的性质 |
| "minimal JLD set" 是我们的概念 | Becker 的目标已经是 "introduced constraints minimized"；Craciunas 偏好更少的 JLD；fLET 有 communication pattern 的偏序和单调性定理 | 我们的贡献是形式化的偏序、两个单调性引理、极小 DA-guaranteed 集合的精确构造；引 fLET 作最近的类比（LET、无网络） |
| 只看一个 hyperperiod | Becker 按 pair-HP 重复、job 集延到 WCL；Craciunas ⌈WCL/HP⌉+1 个 HP；Günzel Φ + 2H 带 warm-up | 写成建模选择（one-shot 系统的第一个 hyperperiod），说明 source 在 t = 0 之前的链不在模型内 |
| 0 错杀 | 裁判是同一模型的 CP-SAT | "相对于同一模型的精确求解器没有错杀" |
| 第一个考虑共享任务 / 交叉链；第一个联合分析可调度性和延迟 | Klaus'21、Sun'23 | 不说 |
| remote 边上的 implicit communication | Becker 的 Dmax（下一个 producer 的 deadline 覆盖）对网络上的缓冲副本不适用 | remote 边上"开始时手头的值"= 最后到达的帧 |

## 定义对齐（第 II、III 节要明说的）

- JLD：和 Becker Def. 1 / Klaus / Craciunas 同一语义（k 做完 l 才能开始）；我们的"读 k 或更新的"对应 Becker 的 logical boundary；差别是我们按 t = 0 起的一个 hyperperiod 给 job 编号，不假设按 LCM 重复。
- Follows：沿用 Becker 的名字和式 (1) 的第一个条件；remote 边把 data interval 的起点换成帧到达；第二个条件（覆盖）在 local 边上同 Becker，要写进去。
- data age：reduced data age（Feiertag last-to-last、Dürr、tutorial），在实际 schedule 上量；DA-guaranteed = 对所有实现 Ψ 的 schedule 取最坏。
- 对什么 schedule 量化：开始 ≥ release，结束 ≤ deadline，执行时间固定为 WCET（或 ≤ WCET 时说明单调）。
- 一个 hyperperiod、无历史：建模选择，写在 II 节并在 open issues 里提稳态。
- 和 Verucchi 的关系：他枚举全部 arrangement 再挑；我们只生成极小集合。

---

## 写作顺序与前置事项

**先定下来（写之前）：** data age = reduced data age，上限 ≤ L；一个 hyperperiod 从 0 起，写成建模选择；Follows 第二个条件进模型（代码要加）；方法要不要起名（这个领域都起名：Generate-and-Verify、ETNS、fLET）。

**写作顺序（不按章节顺序）：** II → III → IV → V → VI → VII（这六章的内容 METHOD_WALKTHROUGH_EN 第 1–11 节已经有，主要是换成论文语气、把例子压缩、补证明）→ VIII（等实验）→ IX（按本文件第 IX 节）→ I → 摘要最后写。

**必须补的实验（投稿前）：** (1) GENERATE 接到 Checker 上，端到端跑链和 DAG：多少实例得到解、检查省了多少次求解、每步时间，对照"每步从头跑 CP-SAT"；(2) compute-only 上对 Becker 贪心：他找到 / 报失败 vs 我们的极小集合数、他报失败而我们有解的比例；(3) 生成器改成 WATERS-inspired 并写明偏差。

**必须补的证明：** Lemma 2 在 TSN 上；GENERATE 在链上输出恰好是极小集合；检查的 soundness；规则一的 DP 与枚举等价（已验证，写成命题）。
