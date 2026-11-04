# 9-22 Speaker notes（按新版 slide 页码，共 13 页）

## 1 Overview

这周只讲一件事：怎么不枚举就把 latency-safe 的 JLD 直接合成出来。顺序是：问题和代价，两个定义改动，JLD_G 的三类，main idea，一个结构性质，构造算法，例子，最后是数字。

## 2 The problem

输入是 task DAG、带 latency bound 的 cause-effect chain、任务到 CU 的 placement 和一个固定的 TSN GCL；输出是一个 JLD（每个 consumer job 跟哪个 producer job）加一张时间触发的 schedule，包括计算和帧。要同时满足 deadline 和每条链的 latency bound。

总代价是两个因子的乘积：候选 JLD 的个数，乘以每个候选的分析代价。之前的工作要么在第二个因子上做，要么用 compositional bound 去剪第一个因子；单链上候选数 10^9 到 10^13，compositional 剪完仍然剩 35% 到 73%，本质上还是枚举。今天的方法针对第一个因子：不枚举候选，直接构造出需要看的那几个。

（备注：这两个数字来自早先 loose 窗口的实验；严格 tie 规则下单链 raw 是 10^1 到 10^12，被问到可以说明。）

## 3 Two changed definitions

后面的东西都建立在这两个改动上。

第一，JLD 改成 freshness 约束，照 Becker RTCSA'16 的 Definition 1：τ_i 到 τ_j 的 (k, l) 依赖，意思是 τ_j 的第 l 个 job 用 τ_i 第 k 个 job 或更晚 job 的数据。不再指定"读的就是第 k 个"，只给下界。为什么改：有网络时 consumer 实际读到哪一份取决于帧什么时候到，我们能保证的只有"至少这么新"。于是一条 precedence 就是一条时序约束：consumer 在 producer 第 k 个 job 完成后才开始（本地），或者带着第 k 个 job 数据的帧到达后才开始（远程）。

第二，data age 改成 f(C_j) − s(P_i)：从 source job 开始到消费它数据的 sink job 结束，图上绿色那段。以前用 Günzel 的完整定义会延伸到下一个 sink job；改了之后 junction 项从区间变成点，分析干净很多。代价是 MRT = MDA 不再直接适用，reaction time 以后单独处理。

## 4 Three kinds of JLD_G

JLD_G 就是整个 application graph 里每个 consumer job 一条 JLD 约束的集合，也就是以前说的 gjld。

三类：latency-safe，在任何满足 deadline 的 schedule 下 bound 都成立；possible，存在某个 schedule 成立；impossible，没有 schedule 成立。以前的 pruning 都是想删 impossible，剩下的还得逐个排 schedule 再验 latency。这次反过来盯住 latency-safe：它只要排得出 schedule，latency 自动满足，不用再验。

## 5 Main idea

这页是主线。既然 safe 的 JLD_G 排出 schedule 就完事，问题就变成"找一个 safe 且能排的"。但排 schedule 是贵的那一步：CU 上排计算、固定 GCL 里排帧，本质是一个 CP 问题。左图：一个 5 个任务的 DAG 就有 10^9 到 10^25 个 JLD_G，12 个任务 10^42 到 10^52；safe 的占 0.1% 到 50%，绝对数仍然是几千到几百万，一个个试不现实。

所以我们要的不是"所有 safe 的"，而是 safe 里一个小子集 R，满足右边黄框那条性质：只要 safe 里有任何一个能排，R 里就一定有一个能排。有了它，只在 R 上试就够了：R 里排出一个，直接用；R 全排不出，就证明所有 safe 的都排不出，剩下的根本不用碰。今天要讲的就是这样的 R 存在、很小、而且能直接构造出来不用列举。它是什么，接下来几页引出来。

## 6 A property of latency-safe JLD_G

给 JLD_G 定一个偏序：g ≤ h，当且仅当 h 的每条 precedence 指的 producer 都至少和 g 的一样新。这个序有两条单调性，对所有 JLD_G 都成立，不只是 safe 的，接下来两页各画一张图：precedence 变新永远不会让任何一条链的 worst-case DA 变大；precedence 变旧永远不会破坏 schedulability。latency-safe 的定义就是每条链 worst-case DA < L，所以第一条直接推出：g 是 safe 的、h 比 g 新，那 h 也 safe。这两条合起来就给出上一页要的 R。

如果有人问 possible 是不是也这样：不是。possible 看的是最好 schedule 下的 age，precedence 变新会缩小可行 schedule 的集合，最好的那个可能没了；变旧又会让 source 变旧、age 变大。两个方向都有反例，所以 minimal 这套只能对 safe 用。

## 7 Fresher precedence never breaks safety（图）

例子链 A→B→C，周期 5/10/20，WCET 1，L = 18。latency-safe 看最坏 age：sink job 最晚在 deadline 结束，source job 最早在 release 开始，所以最坏 age = d(sink) − r(source)，完全由 JLD 决定，跟 schedule 无关。

图上 C0 after B0 固定，B0 的 precedence 从 A0 换成 A1：source 从 A0 变成 A1，release 从 0 到 5，最坏 age 从 20 降到 15。往新拧只会让 source 更晚 release，最坏 age 只减不增，这对任何 JLD_G 都成立。这个例子里 L = 18，所以 20 不 safe、15 safe：safe 是往上封闭的。

补一句：这个最坏情况是精确的，因为链从 DAG 的 source 任务到 sink 任务，sink job 没有下游、source job 没有上游，d(sink) − r(source) 确实能被某个可行 schedule 达到。

## 8 Staler precedence never breaks schedulability（图）

反方向。取 fresher JLD_G 的一张可行 schedule：A0 在 1，A1 在 6，B0 在 8，B1 在 12，C0 在 13。它满足"B0 在 A1 完成后开始"，自然也满足"B0 在 A0 完成后开始"，因为 A0 更早完成。deadline、CU 不重叠、GCL 时隙都跟 precedence 指向谁无关。同一张 schedule 对更旧的 JLD_G 照样可行，所以 schedulable 是往下封闭的。远程边一样：变旧只是要求"更早的某个帧到了就行"，原来那个帧仍然满足。

## 9 Minimal safe JLD_G

现在给出 R。minimal safe JLD_G：它 latency-safe，而且没有比它更旧的 latency-safe JLD_G；等价地，任何一条 precedence 往旧拧一格都不安全。

Covering property：safe 是往上封闭的，所以任何 safe 的 JLD_G 往下走总会停在某个 minimal 上，每个 safe 的都在某个 minimal safe 之上。minimal safe 是 safe 类的下边界。

定理就是第 5 页那条性质：如果有一个 safe 且 schedulable 的 JLD_G，那一定有一个 minimal safe 的也 schedulable。证明两行：拿那个 safe 且 schedulable 的，往旧走到它下面的 minimal，一路上 safety 保持到 minimal 为止，schedulability 一路保持（第 8 页）。所以 schedulability 只需在 minimal safe 上检查，R 就是 minimal safe 的集合。

## 10 The 12 JLD_G of the example（图）

左边是链和一个具体的 JLD_G：B0 after A1，B1 after A1，C0 after B0。C0 的 source 是 A1，最坏 age 15 < 18，safe。这条链 safe 当且仅当 C0 的数据最终来自 A1 或更晚。

右边是全部 12 个 JLD_G 按新旧排开，越上越新，线连的是只差一格的两个。绿色 9 个 safe，灰色 3 个不 safe，绿色确实往上封闭。红框两个是 minimal safe：自己是绿的，下面直接相连的全是灰的。每个绿框顺线往下都能走到某个红框。所以这条链只需对 2 个 JLD_G 试排 schedule，而不是 12 个或 9 个。

## 11 Constructing all minimal safe JLD_G（流程图）

怎么不枚举就得到全部 minimal safe。思路是从 sink 往 source 反推需求。

输入两样：每个 consumer job 允许的 producer 列表（由 deadline 可行性和寄存器覆盖算出，从旧到新），每条链的 L。状态是填了一半的 JLD_G 加一张 demand 表，demand 形式是"这个 job 的 source 必须 ≥ 第几个"。起点只有 sink job 有 demand，由 L 算出 θ = ⌊(d(sink) − L)/T_source⌋ + 1。

处理顺序：任务从 sink 往 source，同一条边上 job 从旧到新，保证轮到一个 job 时它的 demand 已经齐了。每个 job 只做一件事，算允许的选择集合 S，右边三种情况。没 demand 的 job 只有一个选择，最旧的合法 producer。producer 任务是链的 source 任务时也只有一个，最旧的满足 demand 的。其他情况才可能有多个：每个合法的 p，只要 p 还能达到 demand，并且 p 前面那个 producer 靠自己达不到 demand。第三条是剪枝：前一个白送就能达到，选前一个就够了，p 不可能是 minimal。

对 S 里每个 p：把这个 job 的 precedence 定成 p，把 demand 挪到 p 身上，p 已有同一个 source 任务的 demand 就取更新的那个；继续下一个 job，回来后撤销再试下一个。S 有多个元素就是分支，这就是"所有"minimal safe 的来源。S 为空是死路，回退。全部填完就是一个候选。

最后每个候选做一次精确检查：正向算每个 sink 的真实 source，满足 demand 且往旧拧任何一格都不满足的留下。需要这步是因为第三种情况对前一个 job 的 source 用的是估计，偶尔混进非 minimal 的候选。

输出恰好是全部 minimal safe JLD_G，有证明，和暴力枚举比过 504 个实例零不一致。复杂度是候选数 × job 数 × 窗口宽 × 链数，output-polynomial：候选之外的 JLD_G 从不访问。不共边的链互相独立，minimal 集合直接相乘。

（备注：图上写的 268 是 loose 窗口那次，严格规则下是 504。）

## 12 The construction on the example（图）

起点：C0 的 demand 是 source ≥ A1。

第一步处理 C0，第三种情况，允许的 producer 是 B0 和 B1。B0 可以，demand 挪到 B0。B1 也可以，因为 B0 单独不接 demand 会停在 A0，达不到 A1，所以选 B1 有意义，demand 挪到 B1。两个分支。

第二步处理边 A→B，A 是 source 任务。分支一：B0 带 demand，最旧的满足 ≥1 的是 A1；B1 没 demand，最旧但不能比 B0 旧，也是 A1。分支二：B0 没 demand，取 A0；B1 带 demand，取 A1。

两个候选都过检查：往旧拧任何一格 C0 的 source 就变成 A0，不安全。正是第 10 页的两个红框。只建了 2 个，另外 10 个从没碰过。

## 13 Simulation result（表）

严格 tie 规则、一个 hyperperiod、本地边、W = 1。上面四行是主实验的单链，5 到 8 个任务，每种 10 条；下面三行是分层 DAG，6 到 12 个任务，每种 3 个。

第三列是全部 JLD_G 的数量，用 DP 数出来的，从没列过：单链 10^1 到 10^12，DAG 到 10^52。第四列是构造出来的 minimal safe 数量：单链中位数 1 到 104，最大 1434；DAG 几百到几千。也就是 schedulability 只需要在这几百到几千个上检查，而不是 10^12 到 10^52 个。单链最长 1.2 秒。

要诚实说的两点：一，10 个任务以上的耦合 DAG 撞了 5 万候选的上限，那两行的 minimal 数是下界；二，这些只是 latency 侧，schedulability 检查本身还没做，是下一步。

## 结尾一句话

这个方法把"候选数"这个因子从枚举 safe 类变成直接构造它的下边界，schedulability 只需在这个下边界上检查。下一步是固定 GCL 下对 minimal safe 做 schedulability 检查，以及全部排不出时怎么办，已有一个四层方案，下次讲。
