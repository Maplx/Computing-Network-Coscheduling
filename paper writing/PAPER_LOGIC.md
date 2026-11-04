
## 1 Introduction

**本节作用。** 说清三件事：问题和别人的差在哪、为什么难、我们走哪条路。JLD 只在"我们走哪条路"和贡献里出现。

- **第一段：应用。** autonomous driving 的 task 链；三个特征立住：multi-rate（各 task 周期不同）、分布式（多 ECU、车内网络）、DAG（边 = 数据依赖，sensor 到 actuator 是一条路径）。
- **第二段：平台。** TSN：802.1AS 同步 + 802.1Qbv；GCL 周期性开关队列的 gate，gate 开时发队头；配好 GCL 每个 frame 发送时刻在设计期确定。埋两点：GCL 是要合成的输出；gate 开的是队列不是 frame。
- **第三段：要求。** 端到端：cause-effect chain；每个 sink job 的 data age（它依赖的 source job 开始 → 它结束）；每条 chain 一个上界。
- **第四段：为什么难。** 满足所有 deadline 的 schedule 不一定满足 data age，因为 data age 取决于每个 consumer job 读到哪个 producer job，而这由 schedule 间接决定，没有一条约束直接管它。网络让它跨平台：远程读取取决于 frame 何时到；TSN 里同队列按进队顺序发、GCL 选不了 frame，所以一个 frame 的到达取决于别的流先不先进队，也就取决于别的 ECU 上那些流的 producer job 何时跑完。于是一条 chain 的 data age 牵涉不共用任何 task 的 job：不能按 chain 拆，不能 compute 和 network 分开排。现有工作各做一半：data-age 合成没有网络，TSN co-scheduling 把 job 间 precedence 当输入。
- **第五段：我们的路。** 用 JLD 把 data age 变成 scheduler 能处理的约束：一条 JLD 规定 consumer 某 job 用 producer 某 job 或更晚的数据，是两个固定 job 之间的 precedence；选一组 JLD 使所有遵守它们的 feasible schedule 都满足 data age，剩下的就是普通的带 precedence 的调度。一组 JLD 够不够保证 data age，只看 release 和 deadline；排不排得出来才要真排。所以只生成 minimal 的 DA-guaranteed JLD set，剪掉一定排不出的，剩下的才排。
- **贡献。** C1 只需检查 minimal 集合（更强的不会更容易排；都排不出则无解）。C2 直接构造全部 minimal 集合，无解时报无解。C3 不排 schedule 就判"一定排不出"的 check，含 TSN 的 FIFO，拒掉的一定排不出。C4 仿真 + testbed。
- **结构段。**



## 3 System Model

**承接。** Intro 用提到应用、平台、要求，这节把它们定义清楚；另外，3.4 说清什么是 feasible schedule，3.5 说清 data age，3.6 problem statement，我们要的 schedule 既需要feasible 也要满足data age要求，并引出 JLD 这条路。

- **开头：** 输入 = 应用 + 平台 + chain 的 bound；输出 = 所有 job 和 frame 的 schedule，GCL 由它导出。指向符号表和例子图。
- **3.1 Platform。** 三个部件：link（每方向一次一个 frame）；computing unit（离线时间表、一次一个 job、不抢占；frame 发出时刻属于 schedule）；switch（存储转发；每出口 port 每 priority 一个 FIFO 队列；GCL 开 gate，发队头）。给定：priority、路由、时钟同步。
- **3.2 Application。** 任务模型：DAG、周期、WCET、同步释放、deadline<=period、mapping给定；hyperperiod 内每个任务的 job。边的两类：local 走共享内存；remote = 一个 flow，每个 producer job 一个 frame，大小、路由、priority 给定。
- **3.3 Communication Semantics。** implicit communication：开始读、结束写、单值寄存器覆盖、读写互不等待。可用时刻：local = producer 结束，remote = frame 到达。
- **3.4 Feasible Schedule。** feasible = 两类约束：**语义约束**（job 在 release 和 deadline 之间完成；frame 在 producer 结束后发出、逐跳先收完再转发）和**实现约束**（同一队列的 frame 按进队顺序发出，TSN 特有。
- **3.5 Chains and Data Age。** 读谁的规则：开始时已可用的最新 producer job。定义cause-effect chain、source、sink；job chain；data age = sink 结束 − source 开始；da要求是每个cause-effect chain的 job chain的da ≤ bound。
- **3.6 Problem Statement。** 给定以上全部，求一个 feasible 且所有 sink job 满足 bound 的 schedule。**接着指出两点：** feasible 不保证 data age：满足 deadline 和 FIFO 的 schedule 照样可以让 consumer 读到很旧的数据。要控制 data age，就得规定每个 consumer job 至少读到哪个 producer job，这就是下一节的 JLD。

---

## 4 Job-Level Dependencies

**承接（第 3 → 4 节最重要的连接）。** 一条 JLD "consumer 的 job l 在 producer 的 job k 的输出可用之后才开始"是两个固定 activity 之间的 precedence，任何 scheduler 都会处理。如果选一组 JLD，使得**所有遵守它们的 feasible schedule 都满足 data age**，那么排 schedule 时就不用再管 data age，只要遵守这组 JLD，剩下的是普通的带 precedence 的调度；而“这组 JLD 够不够”只看 release 和 deadline 就能判断，不需要 schedule。这是 Becker 提出 JLD 的理由：和具体 scheduler 无关，平台未定时就能做（Becker RTCSA'16）。代价是这组 JLD 本身得排得出来（Craciunas 2026 指出满足 data age 的 JLD set 不一定 schedulable）。于是 JLD set 有两个性质：DA-guaranteed（本节）和 schedulable（后面）。

- **4.1 JLD 和 JLD set。** 一条 JLD 的定义（consumer job l 用 producer job k 或更晚；realize = 开始时 k 的输出已可用）；怎么被执行（local 是 job 间 precedence，remote 是 frame 最后一跳到 job）。哪些 JLD 根本不可能 realize：k 的输出最早可用时刻（release + WCET + 各跳传输）晚于 l 的最晚开始 ⇒ Follows 列表（连续到某个最新 k）。JLD set：每个 consumer job 至多一条 JLD，指定的 producer job 沿 consumer job 非递减（后一个 job 要求更旧没有意义，normal form），没有 JLD 的 consumer job 不受约束。于是每个 consumer job 实际读到的 producer job ≥ 它的 JLD 指定的那个。一组 JLD schedulable = 存在一个 feasible schedule 让其中每条 JLD 都 realize。
- **4.2 DA Upper Bound。** 从 sink job 沿每条 JLD 指定的 producer job 往回走得 guaranteed source；Lemma：真实 job chain 的 source 不比它旧，所以 data age upperbound= sink deadline − guaranteed source release。由上界 ≤ bound 反推：guaranteed source 的 release ≥ sink deadline − bound，满足这个的最小 source 下标记作 θ（只由 release、deadline、bound 算出）。定义 DA-guaranteed set：每个 sink job 的 guaranteed source 下标 ≥ θ。

---

## 5 Minimal DA-Guaranteed JLD Sets

**承接。** 我们需要的一个 JLD set要满足两件事：
 1. da-guranteed 2. schedulable
DA-guaranteed 看 release 和 deadline 就能判断，而schedulablity 判定要真排，计算上很贵。DA-guaranteed 的 JLD set 有很多，不可能每一组都拿去排schedule。本节证明不用都排：JLD 越多越强，data age 越有保证，但 scheduler 的约束也越多，越难排；所以只要把**最弱**的那些 DA-guaranteed 集合（minimal）排一遍，它们都排不出，别的也排不出。第 6 节只生成和检查 minimal 的集合。

- 序：偏序"至少一样强"（每个 consumer job 指定的 producer job 都 ≥）。
- Lemma up：更强保 DA-guaranteed。Lemma down：更弱保 schedulable（同一 schedule 即 realize）。
- 定义 minimal；Theorem：存在 DA-guaranteed 且 schedulable ⇔ 存在 minimal 的 schedulable；Corollary：一个minimal set排不出，所有更强的都排不出。
- Scope：不 DA-guaranteed 但某个特定 schedule 恰好满足 bound 的jld set不在搜索范围内；好处：选定 JLD set 后不依赖具体 schedule，任何遵守它的 feasible schedule 都满足 data age。

---

## 6 Methodology

**承接。** 第 5 节说只看 minimal 集合。但 minimal 集合仍可能很多，每一组都交给 exact scheduler 太贵，而且大多数排不出；所以要一个便宜的必要条件，不排 schedule 就把一定排不出的拒掉，剩下的才真排。拒掉一个，Corollary 说所有更强的也不用试，所以这个判断嵌在生成过程里、每加一条 JLD 做一次最划算。这节：6.1 怎么生成 minimal 集合，6.2 这个便宜的判断是什么，6.3 合起来不漏解。

- **开头。** 流程：生成 → 每加一条 JLD 跑 check → 没被拒的完整集合交给 exact scheduler → 第一个 schedule 连同 GCL 返回。
- **6.1 Generate。** 目标：不漏地生成所有 minimal DA-guaranteed JLD set。
  - **要求在 sink 上，所以从 sink 往 source 定 JLD。** DA-guaranteed = 每个 sink job 的 job chain 起点要是 source 的第 θ 个 job 或更晚（4.2）。起点由一路上的 JLD 决定：sink 选哪个 job，那个 job 再选哪个，直到 source。所以从 sink 开始，每定一条 JLD 就把“起点至少要多新”这个要求传给被选中的 job，由它接着往上保证。
  - **只选够用的最旧 job，因为要的是 minimal。** 轮到一个 job 时，候选只有两个限制：能读到（Follows）、选它之后起点还能到要求（它往上全读最新也到不了的就不是候选）。有多个候选时，最旧的那个给出的 JLD 最弱。
  - **什么时候必须分叉。** 最旧候选如果已经达标（同 task 前一个 job 的 JLD 顺带把这个 job 的要求也保证了），就选它，不加新的更强的 JLD。不达标时，若上游是 source，直接选第 θ 个，也不用分叉。只有上游还是中间 task 时，不同候选把不同要求传上去、长成不同的集合，才每个候选开一个分支。这就是三种 case。
  - **边生成边剪。** 每加一条 JLD 跑一次 Check；被拒，更新的候选也不试（Corollary）。
  - **分叉可能长出非 minimal 的，最后过滤。** 判据（Lemma）：任一条 JLD 往旧挪一个就不再 DA-guaranteed ⇔ minimal。Algorithm Generate 对应以上。
- **6.2 Check。** 目标：不排 schedule，判出一组 JLD 一定排不出（必要条件；通过不代表能排）。
  - **为什么是窗口。** 排不出的直接表现是某个 job 或 frame 没有合法的开始时间。所以给每个 job 和每个 frame 的每一跳一个开始窗口 [最早, 最晚]，初值来自 release/deadline 和传输时间；窗口空 = 一定排不出。
  - **JLD 怎么进来。** 一条 JLD 就是一条 precedence：consumer 的最早开始 ≥ producer 输出最早可用时刻，反过来 producer 的最晚结束 ≤ consumer 最晚开始。沿 precedence 来回传到不动点，窗口只会收窄。
  - **为什么还要两条 rule。** 只传 precedence 看不到资源：几个 job 在同一个 computing unit、几个 frame 在同一条 link，窗口各自合法但挤不下。Rule 1：在一个资源上枚举所有能排进窗口的先后顺序；一个没有 ⇒ 拒；所有顺序都一致的先后，当成 precedence 加进去，窗口再收窄。
  - **TSN 在哪进来。** Rule 2：同一队列的 frame 按进队顺序发。一个 frame 必定先到共用的 port，它就在前，而且在所有共用 port 上都在前。free-order network 没有这条，这就是评估里“TSN 上排不出、free-order 上排得出”的来源。
  - **为什么可信、为什么不完备。** Theorem：每个窗口、每条 precedence 对所有遵守这组 JLD 的 feasible schedule 都成立，三种操作都保持，所以拒掉的一定排不出。不完备：资源之间只传窗口，不传顺序，有些排不出的看不出来；代价是多排一次，不是出错。Algorithm Check 对应以上。
- **6.3 Correctness。** Proposition：输出的都是 minimal DA-guaranteed；每个 minimal DA-guaranteed 要么输出要么排不出。