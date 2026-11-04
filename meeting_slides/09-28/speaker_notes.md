# 09-28 Speaker notes（详细版，按 09-28.pdf 的 17 页）

每页分三块：讲稿（可以照着说）、要强调的点、可能被问的问题和答法。

---

## 1 Overview

**讲稿。** 上周汇报了三件事。第一，把 JLD_G 分成三类，其中 latency-safe 的那一类是我们要的，因为它只要有一张可行的 schedule，latency bound 就自动满足，不用再逐个验证。第二，在 latency-safe 里面又找出最旧的那一批，叫 minimal safe，证明了只要 safe 里有能排的，minimal safe 里就一定有能排的，所以 schedulability 只需要在这一小批上检查。第三，给了一个算法，不枚举就能把这一批直接构造出来。

上周的反馈很直接：这套方法里没有网络。它在纯计算平台上就能用，网络只是最后当一个约束检查一下。这周要回答的就是这个问题。

这周分三部分。先说清楚网络平台到底多出了什么挑战，为什么纯计算的 JLD 生成方法搬到网络上会出错。然后是我们的做法：把网络任务当成链里的任务放进 JLD_G，链写成 A → N → B，网络从生成的第一步就在里面。最后回头看上周的结果，哪些原样成立，哪些要改，网络又额外给了我们什么：构造过程中就能剪枝，以及全部失败时能给出一个"这张 GCL 上没有解"的证书。

**强调。** 这周的重点不是新算法，是网络怎么进入对象和构造过程。

---

## 2 The problem

**讲稿。** 先把问题重申一遍，和上周一样。输入四样：应用的 task DAG，带 latency bound 的 cause-effect chain，任务到 CU 的 placement，以及一张固定的 TSN GCL。GCL 是给定的，不是我们设计的，这是和 TSN 那一类 co-scheduling 论文最大的不同：他们设计 GCL、流是固定的，我们 GCL 固定、去挑流所依赖的 JLD。输出是一个 JLD_G 加一张时间触发的 schedule，schedule 里既有计算 job 的开始时刻，也有网络上帧的发送时刻。必须满足两条：每个 job 在 deadline 前完成，每条链的 latency bound 成立。

**强调。** "fixed TSN GCL"这四个字要停一下：网络是共享的，别的流量和遗留的 schedule 已经占了窗口，我们的应用是后来部署的，只能改自己。

**可能的问题。** 为什么不一起设计 GCL？答：那是另一个问题，改了问题定义；在实际部署里 GCL 往往由网络那一边先定好，应用要适配它。

---

## 3 The challenge（text）

**讲稿。** 先说纯计算平台上 JLD 为什么"好生成"。一条依赖"B after A_k"能不能实现，只看三样东西：release、deadline、execution time。因为 consumer 可以推迟，最多推到自己的 deadline，只要 A_k 在 B 的 deadline 减去 B 的执行时间之前能完成，这条依赖就一定能实现。所以纯计算平台上，JLD_G 完全由任务参数生成出来，剩下的只由 latency 去挑。

网络上多了一个前提。A_k 的数据不是写进寄存器就完了，它要打成一帧，在固定 GCL 开着的 gate 里一跳一跳送过去，最后落在 B 所在 ECU 的 buffer 里。"B after A_k"要成立，这一帧必须在 B 开始之前到达。我们把这个叫 transport guarantee。gate 什么时候开是别人定的，不归我们管。

纯计算的生成方法根本不看这个前提。所以它生成的 JLD_G 可能规定了根本实现不了的依赖，它声称的 DA 也就无效了。为什么无效：运行时 consumer 是按时间表执行的，到点就跑，帧没到它就读 buffer 里上一次的数据，也就是更旧的 producer job 的数据，真实的 DA 比声称的大，而且不是大一点，是大一个周期的量级。

一条依赖有两种死法。第一种，这一帧本身就来不及：producer 结束后要等 gate，等到了送到时 consumer 已经必须开始了。第二种更隐蔽：这一帧本身来得及，但它的 producer 因为要等自己上游的帧，晚了一拍，结果错过了自己那班 gate，下一班就太晚了。这两种纯计算的方法都看不见。所以结论是：网络必须放进 JLD_G 的生成过程里，不能生成完了再拿网络检查。接下来两页各举一个例子。

**强调。** "void latency claims"这一点要说透：不是 schedule 排不出来这么简单，是生成出来的 JLD_G 声称的 latency 是假的。

**可能的问题。** 为什么 consumer 不等帧到了再跑？答：时间触发的 schedule 里 consumer 的开始时刻是定死的，等帧就是改 schedule，那就要在设计时把帧到达考虑进去，也就是我们要做的事；运行时动态等待会破坏时间触发的可预测性。

（slide 上 Network 第二个子条末尾少了 "transport guarantee"，要补。）

---

## 4 Example 1 — the frame itself cannot arrive in time

**讲稿。** 两个任务。A 在 ECU1，周期 10，WCET 4；B 在 ECU2，周期 20，WCET 5，所以 B0 最晚 15 开始。A 到 B 的 stream 走交换机出端口的 queue q3，这个 queue 的 gate 每 5 ms 开一次，offset 3，也就是 3、8、13、18 各开一个 1 ms 的 slot，帧 1 ms。

纯计算生成会给出 B0 after A1，因为 A1 最早 14 结束，B0 可以 14 开始 19 结束，deadline 20 满足；最坏 DA 是 20 − 10 = 10。看上去很好。

现在看网络。A1 14 结束，15 到交换机，下一班 gate 是 18，19 到 ECU2。B0 最晚 15 开始，来不及。要等 A1 的话，B0 19 开始 24 结束，超过 deadline 20，红色虚线那个。所以没有任何 schedule 能实现 "B0 after A1"。

运行时会发生什么：B0 照表在 14 开始，这时 buffer 里是 A0 的帧，A0 4 结束、5 到交换机、8 那班 gate、9 到。所以 B0 实际用的是 A0 的数据，DA = f(B0) − s(A0) = 19 − 0 = 19，不是声称的 10。这条依赖在这张 GCL 下根本不存在，纯计算的方法既给出了它，也不知道它不存在。

**强调。** gate 的相位差 1 ms 结论就会翻转：offset 改成 4，A1 的帧 15 到，B0 15 开始 20 结束，就可行了。固定 GCL 是真约束，不是"加一个常数延迟"。

---

## 5 Example 2 — the producer is late because it waited for its own upstream frame

**讲稿。** 三个任务 A、B、C 各在一个 ECU，周期都是 20，WCET 1，所以都是最晚 19 开始。SW1 到 ECU2 的 gate 只在 11 开一次，SW2 到 ECU3 的 gate 在 0、12、24 开。JLD_G 是 B0 after A0 的帧、C0 after B0 的帧。

先单看每条依赖，就是灰色虚线那个视角。A0 到 B0：A0 1 结束，2 到 SW1，等到 11 那班 gate，12 到，B0 最晚 19 开始，来得及。B0 到 C0：B0 如果 1 结束，2 到 SW2，12 那班 gate，13 到，C0 最晚 19 开始，也来得及。两条都过。

再串起来看，黑色和红色。B0 要等 A0 的帧，12 才能开始，13 结束。它的帧 14 到 SW2，12 那班 gate 已经关了，下一班是 24，25 到。C0 最早 25 开始，deadline 是 20，超了。

问题出在 B0：单看它"最早 1 结束"，实际上它得等上游，晚了 12 个单位，正好错过自己那班 gate。这种失败只有把整条链的最早时间表算一遍才看得见，单条依赖的检查永远看不见。

**强调。** 这就是为什么后面构造的时候要有一步"把整条链的最早时间表算一遍"，而不只是逐条依赖看窗口。

---

## 6 Our approach: extend the application graph with network tasks

**讲稿。** 我们的做法是把网络放进应用图里。一条远程边 A → B，如果要经过 h 跳，就写成 A → N₁ → … → N_h → B。每一跳是一个网络任务，周期和 A 一样，它的第 k 个 job N_{i,k} 就是把 A_k 的帧送过第 i 跳。网络 job 和计算 job 的差别只有一个：它只能在自己 queue 开着的 gate 里跑，开始时刻没有自由。

网络 job 的时序是这样定的。它和 A_k 一起 release；能开始的最早时刻是上一跳结束的时候，第一跳就是 A_k 结束，最早 r(A_k) + C_A；并且只能在 GCL 给的开窗 slot 里。所以一个网络 job 什么时候能结束，由两样东西决定：前一个 job 什么时候结束，以及 GCL 里下一个开着的 gate 在哪。它没有自己的 deadline，它的最晚时刻由用它的 consumer 决定，这就是 transport guarantee。

producer 和它自己的 stream 之间的依赖是固定的：A_k → N_{1,k} → … → N_{h,k}，帧跟着自己的 producer job 走，没有选择。关键的变化在 consumer 这边：B 不再和 A 建依赖，而是和最后一跳建，"B_l after N_{h,k}"，这条依赖成立就等于 A_k 的帧已经到了。

JLD_G 就在这张扩展图上生成。网络 job 什么时候能结束由 gate 算出来，所以生成 consumer 的候选列表时，来不及到达的帧根本不会出现；生成过程中还能按整条链的最早时间表把排不出的分支砍掉。challenge 里那两种死法，一种在候选列表这一步就没了，一种在构造过程中被砍掉。从这页开始，计算 job 和网络 job 在 JLD_G 里一视同仁。

**强调。** "consumer 只和最后一跳建依赖"和"网络 job 零自由度"是两句关键的话。零自由度意味着一条 precedence 不能靠推迟 consumer 来实现，只能让 producer 早点结束赶上足够早的 gate，约束往上游传，这就是纯计算方法失效的形式原因。

**可能的问题。** 每个 producer job 都发帧，带宽够吗？答：这是 TT 流的常规做法，每条流有自己的预留窗口；带宽是对 GCL 本身的预检查，和 JLD 无关，装不下的 GCL 对任何 JLD_G 都不行。

---

## 7 Extended DAG（图）

**讲稿。** 用图把上一页落实一下。(a) 平台：ECU1 里有 CU1，ECU2 里有 CU2，中间一个交换机 SW1。注意 gate 和 queue 只在交换机的出端口上，ECU 到交换机这一跳没有 gate，就绪了就发；SW1 到 ECU2 这一跳走 queue q3，gate 每 5 ms 开一次。(b) 应用 DAG：A 周期 10 在 CU1，B、C 周期 20 在 CU2；A → B 是远程边，两跳，走 SW1 的 q3；B → C 在同一个 CU 上，是本地边。(c) 扩展图：A → N₁ → N₂ → B → C。N₁ 是 ECU1 到 SW1 那一跳，没有 gate；N₂ 是 SW1 到 ECU2 那一跳，走 q3，有 gate；两个的周期都是 10，和 A 一样。黑色箭头是固定依赖 A_k → N_{1,k} → N_{2,k}，红色箭头是 JLD 要选的：B_l after N_{2,k}，C_l after B_k。

**强调。** 只有红色的两处是选择，其余都是固定的。

---

## 8 Job-Level Dependency

**讲稿。** 定义按 Becker 那篇 RTCSA'16 的 Definition 1。τ_i 到 τ_j 的一条 JLD 记作 (k, l)，意思是 τ_j 的第 l 个 job 用的是 τ_i 第 k 个 job 或更晚 job 的数据。注意是"或更晚"，它是一个新鲜度的下限，不是"恰好读第 k 个"。为什么这样定义：有网络的时候 consumer 实际读到哪一份取决于帧什么时候到，我们能保证的只有"至少这么新"；读到更新的只会让 DA 更小，不影响任何结论。

JLD_G 是一个应用图在一个 hyperperiod 里的全部 job 级依赖的集合：每个 consumer job 对它读的每个 producer task 各一条。一个 consumer job 可能有多条输入边，所以它可能和好几个 producer task 的 job 有依赖。在扩展图里，远程边上的 producer 是最后一跳的网络 job；网络 job 自己作为 consumer 的 JLD 是固定的，就是它自己的 producer job。

**强调。** JLD 是约束，不是读取记录；JLD_G 是"一个候选"，一个 JLD_G 对应一个候选的 job 级依赖图。

---

## 9 Three kinds of JLD_G

**讲稿。** 先定义什么叫一张 JLD_G 的可行 schedule：两条，每个 job 在 deadline 前结束，JLD_G 里的每条依赖都被实现。对本地依赖，"实现"就是 consumer 在 producer 结束后开始；对远程依赖，就是那一帧在 consumer 开始前到了，也就是最后一跳的网络 job 在 consumer 开始前结束。

然后三类。latency-safe：在每一张可行 schedule 下 DA bound 都成立。possible：在某张可行 schedule 下成立。impossible：任何 schedule 下都不成立。上周有人对这里不太清楚，我再说一遍为什么我们盯着 latency-safe：一个 latency-safe 的 JLD_G，只要给它找到一张可行 schedule，latency 就自动满足，不需要再对 schedule 做 DA 分析；而 possible 的那一类，找到 schedule 之后还得逐个验 DA，而且 possible 没有后面要用的单调结构。所以后面所有的东西都只对 latency-safe 说。

**强调。** "可行 schedule"的第二条把网络包含进来了：帧到达是依赖实现的一部分。

（建议：possible 去掉 may，写 "holds under some feasible schedule"；impossible 写 "holds under no feasible schedule"，三条句式对齐。）

---

## 10 Main idea（图）

**讲稿。** 这页是整个方法的主线。灰色框是一个应用图的全部 JLD_G，数量非常大，5 个任务就是 10^9 到 10^25，12 个任务到 10^52。绿色是其中 latency-safe 的，占 0.1% 到 50%，绝对数还是巨大。我们并不知道绿色里哪些有可行 schedule，也可能一个都没有。给每个绿色的去找一张 schedule，每一次都是一个 CP 问题，一个个试不现实。

所以我们真正要的不是"所有 latency-safe 的"，而是绿色里一个小子集 R，满足右边黄框那条性质：只要 latency-safe 里有任何一个有可行 schedule，R 里就一定有一个有。有了这条性质，只在 R 上找 schedule 就够了。两种结果：R 里找到一个，直接用，它是 latency-safe 的，所以 DA bound 成立；R 里一个都找不到，就证明了所有 latency-safe 的都没有可行 schedule，剩下的根本不用试。

接下来几页要回答：这样的 R 存在吗，是什么，怎么不枚举就把它构造出来。

**强调。** 第二种结果也是有用的结果：它是"这个应用在这张 GCL 上部署不了"的证明，而不是"没找到"。

---

## 11 Two monotonicity properties of JLD_G

**讲稿。** 这页是后面所有东西的基础，两条性质，对所有 JLD_G 都成立，不只是 latency-safe 的。

第一条：把任何一条 precedence 换成更新的 producer job，任何一条链的 worst-case DA 都不会变大。原因下一页用图说：worst-case DA 等于 sink 的 deadline 减去 source 的 release，precedence 变新只会让 source 的 release 更晚。第二条：把任何一条 precedence 换成更旧的 producer job，schedulability 不会被破坏。这里 schedulability 就是"存在可行 schedule"，可行 schedule 的两条要求，deadline 和依赖实现，都不因为 precedence 变旧而变难，网络 job 的 gate 也算在里面，不需要额外假设。

要把这两条说成一个整体，先给 JLD_G 定一个偏序：g ≤ h，当且仅当 h 的每一条 precedence 指的 producer job 都至少和 g 对应那条一样新，逐条比，h 处处不比 g 旧。这样两条性质就变成了两个方向的单调性：沿着这个序往上走 worst-case DA 只减不增，往下走 schedulability 只保不破。

对 latency-safe 的推论有两句。latency-safe 的定义是每条链 worst-case DA < L，所以由第一条：g 是 latency-safe 的、g ≤ h，那 h 也是 latency-safe 的，safe 这个集合往上封闭。由第二条：h 是 schedulable 的、g ≤ h，那 g 也是 schedulable 的，schedulable 这个集合往下封闭。两个方向相反：latency 喜欢新，schedule 喜欢旧。后面 minimal safe 的定理就是把这两句合在一起。接下来两页各用一张图说明这两条性质。

**强调。** 先说性质再说序，这样序不是凭空定义的，是为了把两条性质说成一句话。

**可能的问题。** possible 那一类有这个性质吗？答：没有。possible 看的是最好 schedule 下的 DA，precedence 变新会缩小可行 schedule 的集合，最好的那个可能没了；变旧又让 source 变旧、DA 变大。两个方向都有反例，所以这套只对 latency-safe 用。

---

## 12 Fresher precedence never increases the worst-case DA（图）

**讲稿。** 例子链 A → N → B → C。A 周期 5，B 周期 10，C 周期 20，WCET 都是 1。N 是 A 的帧从交换机到 ECU2 的那一跳，gate 每 5 ms 一班，offset 4，帧到达时刻是 5、10、15、20。蓝色细箭头是固定的 A_k → N_k。

worst-case DA 怎么算：sink 最晚在它的 deadline 结束，source 最早在它的 release 开始，所以 worst-case DA = deadline(sink) − release(source)。这个量只由 JLD 决定，因为 JLD 决定了 source 是哪个 job；它和 schedule 无关，也和网络无关，网络只能把 job 推晚，推晚不改变"source 最早、sink 最晚"这个最坏情形。

图上固定 C0 after B1，比较 B1 的两条 precedence。灰色虚线是 B1 after N1，source 是 A1，worst-case DA = 20 − 5 = 15。黑色是 B1 after N2，source 变成 A2，release 从 5 变到 10，worst-case DA = 20 − 10 = 10。往新拧一格，source 的 release 只会更晚，DA 只减不增。这条链 L = 18，两个都 safe；如果 L 是 12，就只有新的那个 safe。

**强调。** 说一句"精确"：因为链从 DAG 的 source 任务到 sink 任务，sink 没有下游、source 没有上游，这个最坏情形是能被某张可行 schedule 达到的，所以 latency-safe 的判定是精确的，不是保守估计。

---

## 13 Staler precedence never breaks schedulability（图）

**讲稿。** 反方向。给更新的那个 JLD_G 一张具体的可行 schedule：A 每个 job 在 release 时跑，帧搭最近一班 gate，到达 5、10、15、20；B0 after N0，B0 在 6 开始；B1 after N2，B1 在 15 开始；C0 after B1，C0 在 16 开始，deadline 20。全部满足。

现在把 B1 的 precedence 换成更旧的 N1。它只要求 B1 在 N1 到达之后开始，也就是 ≥ 10。B1 在 15 开始，15 ≥ 10，同一张 schedule 照样满足，什么都不用动。deadline、CU 上不重叠、网络 job 走哪班 gate，这些都不随 precedence 指向谁而变。所以更旧的 precedence 永远不会更难排。

这一条把网络包含进来只用了一个自然的事实：同一条 stream 的帧按序到达，第 k 帧到了，更旧的帧早就到了。

**强调。** 两页合起来：safe 往上封闭，schedulable 往下封闭。

---

## 14 Minimal safe JLD_G

**讲稿。** 现在可以给出 R 了。minimal safe JLD_G：它是 latency-safe 的，并且没有比它更旧的 latency-safe JLD_G。等价的说法：把它任何一条 precedence 往旧拧一格，就不 safe 了。

covering property：因为 safe 往上封闭，任何一个 safe 的 JLD_G 往旧走，总会停在某个 minimal safe 上，所以每个 safe 的 JLD_G 都在某个 minimal safe 之上。minimal safe 这一批是整个 safe 类的下边界，通常很小。

定理就是第 10 页那条性质：如果有一个 safe 且 schedulable 的 JLD_G，那一定有一个 minimal safe 的也 schedulable。证明只有两行：拿那个 safe 且 schedulable 的，往旧走到它下面的 minimal safe；这一路上 safety 保持到 minimal 为止，这是定义；schedulability 一路保持，这是上一页。所以 schedulability 检查只需要在 minimal safe 上做。R 就是 minimal safe 的集合。

**强调。** 定理不依赖网络的任何细节，因为它只用了两条单调性，而两条单调性在网络上都成立。

---

## 15 All JLD_G of this chain on this GCL（图）

**讲稿。** 看一个具体的例子，还是 A → N → B → C 这条链，gate 每 5 ms、offset 4，帧到达 5、10、15、20。候选列表是用 gate 算出来的：B0 最晚 9 开始，只有 N0 来得及，5 到；B1 最晚 19 开始，N0、N1、N2 都来得及，N3 20 到，不行；C0 可以 after B0 或 B1。

左边画了一个具体的 JLD_G：B0 after N0，B1 after N1，C0 after B1。C0 的数据来自 B1，B1 来自 N1，N1 带的是 A1，所以 source 是 A1，worst-case DA = 20 − 5 = 15 < 18，safe。

右边是这张 GCL 下全部 6 个 JLD_G，越往上越新，线连的是只差一格的两个。绿色 2 个是 safe，灰色 4 个不 safe，可以看到绿色确实往上封闭。红框 1 个是 minimal safe：自己是绿的，下面直接相连的全是灰的。所以这条链只需要对 1 个 JLD_G 找 schedule。

可以口头对比一句：如果候选列表不看 gate，按纯计算的方式算，会有 12 个 JLD_G、9 个 safe、2 个红框，另一个红框是 B0 after N1、B1 after N1、C0 after B0，而 B0 after N1 根本实现不了，N1 要 10 才到。网络在候选列表这一步就把它去掉了。

**强调。** 这一页红框和第 17 页构造的结果是同一个。

---

## 16 Constructing all minimal safe JLD_G（流程图）

**讲稿。** 怎么不枚举就把 minimal safe 全部构造出来。思路是从 sink 往 source 反推需求。

输入只要两样：每个 consumer job 允许的 producer 列表，从旧到新；每条链的 L。远程边上 producer 是最后一跳的网络 job，只保留在 gate 下来得及到达的，这是网络进入构造的第一处。状态是一个填了一半的 JLD_G 加一张 demand 表，demand 的形式是"这个 job 的 source 必须 ≥ 第几个"。起点只有 sink job 有 demand，由 L 算出来：θ = ⌊(d(sink) − L)/T_source⌋ + 1。

处理顺序：任务从 sink 往 source，这样轮到一个任务时它的 demand 已经齐了；同一条边上 job 从旧到新。网络 job 也是 consumer job，只是它只有一个候选，就是自己的 producer job。

每个 consumer job 只做一件事：算它允许的选择集合 S，分三种情况。没有 demand 的 job 只有一个选择，最旧的合法 producer。producer 是链的 source 任务，也只有一个，最旧的满足 demand 的。其他情况才可能有多个：每个合法的 p，只要 p 还有可能达到 demand，并且 p 前面那个 producer 靠自己达不到 demand，就是一个选择。第三条是剪枝：前一个白送就能达到，选前一个就够了，p 不可能是 minimal。

选定 p 之后：把这个 job 的 precedence 定成 p，把 demand 挪到 p 身上，p 已经有同一个 source 任务的 demand 就取更新的那个。然后是网络进入构造的第二处：把还没定的部分按最旧补全，算一遍 gate 下的最早时间表，超 deadline 就跳过 p，这一枝不长。理由是"越旧越好排"：最旧的补法都排不出，任何补法都排不出。S 有多个元素就是分支，全部填完就是一个候选，最后逐个候选做一次精确检查，去掉偶尔混进来的非 minimal 的。

复杂度按候选数算，每条分支 O(J·w·#chains)，J 是 consumer job 数，w 是一个 consumer 最多允许几个 producer，大约 T_c/T_p + 2，不随 hyperperiod 增长。候选数不小于极小元数，候选之外的 JLD_G 从不访问。

**强调。** 网络进入构造的两处：候选列表砍来不及的帧；构造中按整条链的最早时间表砍分支。分别对应 challenge 的两种死法。

**可能的问题。** 极小元最坏多少个？答：单个 sink job 每层最多 w 个选择，w^(N−1)；多个 sink 时更多，最坏是指数，但那是输出本身的规模，任何要列全的算法都躲不掉；实验里单链 8 个任务最多一千多个，1 秒多。

---

## 17 The construction on the extended chain（图）

**讲稿。** 在同一条链上走一遍构造。候选列表：B0 只有 N0，B1 有 N0、N1、N2，C0 有 B0、B1，每个 N_k 只有 A_k。起点：C0 的 demand 是 source ≥ A1，θ = ⌊(20 − 18)/5⌋ + 1 = 1。

第一步处理 C0，第三种情况，候选是 B0 和 B1。B0 不允许：它唯一的帧是 N0，带的是 A0，达不到 demand。B1 允许：它最新可以到 N2，带 A2，能达到；而且 B0 单独不接 demand 只会停在 A0，所以选 B1 是有意义的。于是只有一个分支：C0 after B1，demand 挪到 B1。对比一下纯计算的候选表：它会多开 C0 after B0 那个分支，把 demand 交给 B0，B0 再去找 N1，而 N1 要 10 才到，B0 最晚 9 开始，那个分支最后没有可行 schedule。网络在这里省掉了它。

第二步处理边 N → B。B0 没有 demand，取最旧的 N0。B1 带 demand，第三种情况：N1 带 A1 能达到，N0 单独达不到，所以 N1 是一个选择；N2 呢，它也能达到，但它前面的 N1 靠自己就达到了，所以 N2 被排除。B1 after N1，demand 挪到 N1。

第三步处理边 A → N。每个 N_k 只有 A_k 一个候选，N1 带 A1，满足 demand。

候选是 B0 after N0、B1 after N1、C0 after B1。精确检查：C0 的 source 是 A1，满足；C0 往旧拧到 B0，source 变 A0，不 safe；B1 往旧拧到 N0，A0，不 safe；B0 动不了。所以它是 minimal safe，而且是这张 GCL 上唯一的一个，就是第 15 页的红框。

**强调。** 整个过程只建了 1 个候选，没有列举任何多余的 JLD_G，而且建出来的这个是可实现的，因为候选列表一开始就是用 gate 算的。

---

## 结尾（口头）

总结一句：网络进入 JLD_G 的方式不是最后加一个约束，是从对象定义开始就在里面。网络任务是链里的周期任务，它的 job 动不了，所以一条依赖只能靠上游早点完成来实现；这个性质在构造里体现为两处剪枝：候选列表按 gate 砍掉来不及的帧，构造过程按整条链的最早时间表砍掉排不出的分支。被砍掉的从来不会生成。上周的定理一条都不用改，因为它们只用到两条单调性，而这两条在网络上都成立。下一步是把这两处剪枝实现出来，在随机 DAG 上和纯计算的生成方法比"判可行但网络下无解"的比例和 DA 膨胀的分布。

---

## Slide 本身要改的三处

1. 第 3 页 Network 第二个子条末尾补上 "transport guarantee"。
2. 第 9 页 possible 去掉 may，impossible 改成 "holds under no feasible schedule"。
3. 第 11 页标题 Property → Properties。
