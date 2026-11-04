# 有 gate 的网络上的 JLD 合成：挑战与方法论

写于 09-28。目的：把"网络到底带来了什么挑战"和"方法论怎么解决它"写成一份能直接变成 slide 和论文骨架的文档。
只写理论，不写代码。已有的 antichain 结果（ANTICHAIN.md）在这里只是一个部件。

---

## 0 一句话

**远程 consumer 的读取是由一帧数据在别人定好的 gate 窗口里送到的。这个"送到"既是所有 DA 分析成立的前提，
也是一个自己要解的调度问题。纯计算的 JLD 合成对这两点都是盲的。**

方法论只解这一个问题：**在固定 GCL 上为一个 latency-safe 的 JLD_G 构造出"传输保证"，或者证明构造不出来。**

---

## 1 挑战：为什么原来的分析在网络上不成立

### 1.1 一个远程读取在运行时是怎么发生的

- 本地边（同一 CU/ECU）：producer job k 结束时把值写进寄存器，consumer job l 开始时读寄存器。只要 s(l) ≥ f(k)，
  读到的一定是 k 或更新的值。**读取的实现是自动的**，只取决于两个 job 的先后。
- 远程边：producer job k 结束后，它的值要打成一帧，在源 ECU 的出端口上等它所在 queue 的 gate 打开才能发，
  每一跳都如此，最后到达 consumer 的 ECU，写进一个 last-value buffer。consumer job l 开始时读这个 buffer。
  **l 读到 k 的值，当且仅当 k 的帧在 s(l) 之前到达。** 帧什么时候到，取决于 GCL。

### 1.2 传输保证（transport guarantee）

定义：JLD_G 里一条远程 precedence "l after k" 被**保证**，指 schedule 满足
  存在一个被发送的 producer job k' ≥ k，它的帧在 s(l) 之前到达 l 所在的 ECU。

所有已有的 DA 分析（Becker 的 D'/R'，Verucchi 的 EST/LFT，以及我们的最坏 DA 证书 d(sink) − r(source)）都隐含假设
每条 precedence 都被实现了。本地边这是自动的；远程边这就是传输保证。**没有传输保证，JLD 不再决定 DA。**

### 1.3 保证失效时发生什么（DA 膨胀）

consumer 按时间表照常执行。若 k 的帧还没到，它读到 buffer 里上一次到达的帧，来自某个更旧的 producer job k_prev < k，
真实的 source 变旧，DA 变大：

  DA_actual − DA_claimed ≈ (k − k_prev) · T_p

在"只发被读的 producer"的稀疏发送下，k_prev 是上一个被指定发送的 job，k − k_prev 可以到 T_c / T_p，
即一次失效就让 DA 膨胀大约一个 consumer 周期。所以最小 DA 和最大 DA 都会涨，涨幅不是一跳的延迟，而是一个周期量级。
这一点纠正了"网络只抬高最小 DA"的说法：那句话只在传输保证成立时才对。

### 1.4 固定 GCL 让"提供保证"成为一个受约束的问题

- 链路不是一直可用。一个流只能在它所在 queue 的 gate 打开的窗口里发；每个出端口、每个 queue 各有一张周期为 TG 的窗口表。
- 每跳的窗口相位不同，所以一帧从"就绪"到"到达"的延迟是就绪时刻的**阶梯函数**，不是常数；沿多跳累加。
- 同一个窗口的 slot 被同 queue 的其他流共享：有容量。
- GCL 的周期和任务周期无关，所以这个阶梯在应用的 hyperperiod 内不重复。

### 1.5 最小例子（放 slide 用）

A 在 ECU1，周期 10，WCET 4；C 在 ECU2，周期 20，WCET 5；一跳链路；GCL：该 queue 每 5 ms 开一个 1 ms 的窗口，offset 3；
链 A→C，L = 15。帧就绪时刻 t 的到达时刻 arr(t) = next₃(t) + 1，next₃(t) 是 ≥ t 且 ≡ 3 (mod 5) 的最小值。

- 纯计算合成：C0 after A1。A1 最早 14 结束，C0 取 [14, 19]，deadline 20 满足；最坏 DA = 20 − 10 = 10 < 15，safe。
- 放到网络上：A1 就绪 14，下一个窗口 18，到达 19，C0 最早 19 开始、24 结束，超 deadline。**不可实现。**
- 运行时实际发生：C0 仍在 14 开始，buffer 里是 A0 的帧（A0 在 4 就绪，窗口 8，到达 9），真实 source 是 A0，
  DA = 19 − 0 = 19 ≥ 15。**声称 10，实际 19，违反 bound。**
- 唯一可实现的读取是 C0 after A0（到达 9，C0 ∈ [9, 15]），但它的最坏 DA 是 20，不 safe。
  所以这个实例在这张 GCL 上**没有** latency-safe 的部署；纯计算方法既给出了错误的解，也无法知道无解。
- 相位敏感：offset 改成 4，A1 的帧 14 就绪、14 发、15 到，C0 ∈ [15, 20]，safe 且可实现。同一个任务集，GCL 相位差 1 ms 结论翻转。

---

## 2 问题重新定义

### 2.1 输入

- 应用 DAG G：任务 τ_i（周期 T_i，WCET C_i，隐式 deadline），数据边 e = (τ_p → τ_c)，任务到 CU/ECU 的 placement，hyperperiod hp。
- cause-effect chain c，每条一个 latency bound L_c（DA 语义 f(sink) − s(source)）。
- 网络：拓扑，每对 ECU 的固定路由，每条远程边的 queue，**固定 GCL**：每个 (出端口, queue) 一张周期窗口表；帧定长，每窗口 1 个 slot
  （或给定容量）；store-and-forward。
- 运行时：时间触发。每个 job 在排定时刻开始；远程数据到达时写入 last-value buffer；consumer 开始时读 buffer；
  一个 hyperperiod 从 t = 0 开始，无历史，没有帧到过就读初始值、不算链。

### 2.2 输出

- JLD_G：每个 consumer job l 一条 JLD k(l)，读作"l after 第 k(l) 个 producer job"，语义是 l 用第 k(l) 个 job 或更新的 job 的数据（Becker Def. 1）。
  远程边 A → B 经 h 跳时应用图扩展为 A → N₁ → … → N_h → B，每跳一个周期网络任务（周期 = T_A），
  流内依赖固定 A_k → N_{1,k} → … → N_{h,k}；consumer 只和最后一跳建依赖：B_l after N_{h,k}（A_k 的帧已到）。
- 计算时间表：每个 job 的开始时刻 s(j)。
- 网络 job 时间表：每个网络 job N_{i,k} 用哪个开窗 slot。

### 2.3 约束

- (a) 时序：r(j) ≤ s(j)，s(j) + C_j ≤ d(j)；同一 CU 上不重叠。
- (b) **传输保证**：远程 consumer l：arr_e(N_{k(l)}) ≤ s(l)（第 k(l) 帧在 l 开始前到达；帧按序到达，所以更晚的帧也已到）。本地 consumer l：s(l) ≥ f(k(l))（寄存器，相等时保留新值的 strict 规则）。
- (c) 网络 job：N_k 在 f(A_k) 之后才能离开源 ECU；每跳只能占该 queue 的开窗 slot；每个 slot 至多一帧；下一跳在上一跳结束后；同一条边的帧按序到达。
- (d) latency：每条链 c 的每个 sink job m，DA(m) < L_c。

### 2.4 三个定义

- **realization（实现）**：满足 (a)(b)(c) 的一组 (s, 帧窗口)。R(g) = JLD_G g 的全部实现。
- **latency-safe**：g 的每个实现都满足 (d)。
- **realizable**：R(g) ≠ ∅。

目标：找一个 latency-safe 且 realizable 的 g 及其一个实现；找不到时给出证据。

---

## 3 理论：哪些是已经有的，哪些是网络专属的

（完整的定义、定理、证明和新颖性评估见 NETWORK_THEORY.md；本节只是速览。）

| 编号 | 陈述 | 状态 |
|---|---|---|
| T1 解耦 | 在传输保证下，g 是否 latency-safe 与网络无关：safe ⇔ 每个 sink job m 的复合 source 满足 index ≥ θ_m = ⌊(d(m) − L_c)/T_src⌋ + 1。source→sink 链上精确。 | 已证（ANTICHAIN.md §4） |
| T2 网络单调 | g ≤ h（h 更新）⇒ R(h) ⊆ R(g)。即 realizable 在 freshness 序下往下封闭，**网络约束 (c) 和容量都包含在内**。 | 证明见 3.1，两行 |
| T3 负载无关 | 每个 producer job 都发帧，链路负载与 g 无关；容量是 GCL 自身的预检查。 | 定义即得，见 3.2 |
| T4 只查 antichain | ∃ safe ∧ realizable ⇔ 某个 minimal safe 元素 realizable。 | T1 + T2，已证 |
| P1 膨胀 | 若保证对 l 失效，真实 DA ≥ 声称 DA + (k − k_prev)·T_p − (start 偏差)；纯计算 schedule 在网络上有效 ⇔ 每条远程读取的 slack s(l) − f(k) ≥ 窗口等待 + 跳延迟。 | 本周写出并验证 |
| T5 不动点 | 固定 g，可用时刻算子单调 ⇒ ASAP 迭代收敛到最小不动点；无 CU 争用、无窗口争用时，g realizable ⇔ 最小不动点满足所有 deadline（必要且充分）；有争用时是必要条件。 | 本周证；充分性的争用版本用 CP-SAT 验证 |

### 3.1 T2 的证明

约束 (a)(c) 不含 g。(b) 是唯一含 g 的约束：远程 l 要求 arr(N_{k(l)}) ≤ s(l)。h 更新意味着 k_h(l) ≥ k_g(l)，帧按序到达，
arr(N_{k_g}) ≤ arr(N_{k_h}) ≤ s(l)，所以 h 的任何实现都是 g 的实现。本地边同理：同一任务的 job 按序执行，
k_h ≥ k_g ⇒ f(k_h) ≥ f(k_g)，所以 s(l) ≥ f(k_h) 蕴含 s(l) ≥ f(k_g)。∎

### 3.2 T3

每条 (链路, queue) 每个 hyperperiod 的帧数 = Σ_{经过它的远程边 e} hp / T_p(e)，与 g 无关；超过该 (链路, queue) 的 slot 数则任何 JLD_G 都不可行。∎

### 3.3 T5 的证明思路

变量 s(j) 和帧的每跳开始时刻。定义算子 Φ：给定当前 (s, 帧时刻)，
- 帧侧：每帧每跳取 ≥ 就绪时刻的最早开窗 slot（无争用版）；
- 计算侧：s(l) := max(r(l), 本地 producer 的 f，远程第 k(l) 帧的 arr)。
Φ 在逐点序下单调（就绪越晚，最早窗口只会越晚；到达越晚，开始只会越晚），起点取 s = r，帧时刻取最早。
Tarski/Kleene：迭代收敛到最小不动点 x*。任何实现 x 都满足 x ≥ Φ(x) ≥ … ≥ x*，所以若 x* 违反某个 deadline，
则不存在实现（必要）。无争用时 x* 本身满足 (a)(b)(c)，所以 x* 满足 deadline 就是一个实现（充分）。
有 CU 争用或窗口容量时，Φ 加上"按 EDF 排队"的规则仍单调、仍收敛，但只给出一个实现（充分）或失败（不能推出不可实现）。

---

## 4 方法论：流程

```
输入: G, chains + L, placement, 路由, queue, 固定 GCL
  │
  ├─ Step 1  到达函数 arr_e(t)                       每条远程边一张阶梯表          O(#边 · hp/TG · 跳数)
  ├─ Step 2  网络感知的 producer 窗口                 远程边用 arr，本地边用寄存器规则  O(#consumer job · w)
  ├─ Step 3  minimal safe antichain 构造（已有算法）  在这些窗口上                   output-polynomial
  ├─ Step 4  给每个 minimal 元素构造传输保证
  │     4.0  必要检查: 无争用最小不动点 (T5)          失败 ⇒ 该元素不可实现，换下一个   O(J + 帧数·跳数) 每轮
  │     4.1  构造: 有争用的 EDF 不动点                成功 ⇒ 得到实现，结束            O(J log J + 帧数·跳数) 每轮
  │     4.2  兜底: CP-SAT 只对 4.0 过、4.1 败的元素   精确
  │     顺序: 按 4.0 的最小 slack 从大到小，或按帧数从少到多
  └─ Step 5  全部失败 ⇒ 由 T4，该应用在这张 GCL 上没有 latency-safe 的部署；输出证据（哪条链路/窗口/CU 卡住）
```

### 4.1 Step 1：到达函数

对远程边 e，路由 (h₁, …, h_n)，queue q。就绪时刻 t 的无争用到达：
  w₁ = 第一个 ≥ t 的 h₁ 上 q 的开窗 slot 起点；w_{i+1} = 第一个 ≥ w_i + τ 的 h_{i+1} 上的开窗 slot 起点；arr_e(t) = w_n + τ。
τ 是一帧的传输时间。arr_e 是非减的阶梯函数，一个 hp 内 O(hp/TG) 个台阶，预先列表。有争用时用同样的规则但跳过已占用的 slot。

### 4.2 Step 2：网络感知的窗口

远程 consumer job l 允许的 producer：
  k_latest(l) = max{k : arr_e(r(k) + C_p) ≤ d(l) − C_c}，k_oldest(l) = 0（无寄存器覆盖；one-shot 无历史）。
本地边沿用 ANTICHAIN.md 的窗口（deadline 可行性 + strict 寄存器覆盖）。
效果：网络只砍窗口的**新**端。minimal safe 元素在 safe 类的**旧**端，所以 antichain 是被网络砍得最少的那批候选，
但一条链只要有一个 sink 的 θ 超过了网络允许的 k_latest，这条链就没有 safe 元素，Step 3 会直接报出来。

### 4.3 Step 3：antichain

不变，输入换成 Step 2 的窗口。输出全部 minimal safe JLD_G。

### 4.4 Step 4：构造传输保证

给定 g。每个 producer job 都有自己的网络 job，没有发送集合要选。

4.0 无争用最小不动点：
  s ← r；重复 { 帧就绪 f(k') = s(k') + C_p → 每帧按 4.1 节的规则取最早 slot（不计其他帧）→ arr；
  远程 l: s(l) ← max(s(l), arr(k(l)))；本地 l: s(l) ← max(s(l), f(k(l))) } 直到不变。
  任一 s(j) + C_j > d(j) ⇒ g 不可实现（T5 必要性）。

4.1 EDF 不动点（构造实现）：
  同上，但计算侧每个 CU 上按 (deadline, release) 非抢占排队，s(l) ≥ 前一个 job 的 f；
  帧侧每条链路上争同一 slot 的帧按"最晚允许到达 = min 被服务 consumer 的 d(l) − C_c"排序，先到先占。
  收敛后全部 deadline 满足 ⇒ 输出实现；否则进 4.2 或换元素。

4.2 CP-SAT：现有 cosynth 模型，只对这个 g（σ 固定为 g 的 JLD）。

（每个 producer job 都发帧，所以没有发送集合的选择；链路容量不够时这张 GCL 本身不可行，见 NETWORK_THEORY.md 命题 17，先于一切构造检查。）

### 4.5 Step 5：无解证据

T4 保证：全部 minimal 元素不可实现 ⇒ 没有 safe 且 realizable 的 JLD_G。
证据形式：对每个 minimal 元素，4.0 第一个违反 deadline 的 job，以及它的关键路径（哪条远程读取在哪个窗口等了多久）。
这比"CP-SAT 说 infeasible"可解释得多，也是纯计算方法给不出的东西。

---

## 5 复杂度小结

| 步骤 | 代价 |
|---|---|
| 到达函数 | O(#远程边 · hp/TG · 跳数) |
| 窗口 | O(#consumer job · w) |
| antichain | O(K · J · w · #chains)，K = 候选数 |
| 4.0 / 4.1 每个元素 | 每轮 O(J log J + #帧 · 跳数)，轮数 ≤ 链的最长 job 路径长度 |
| CP-SAT | 只在 4.0 过、4.1 败时调用；实验里统计调用比例 |

---

## 6 这周实验（只做能支撑 challenge 和方法的最小集合）

用现有 CP-SAT 模型当 ground truth，不用 testbed。

1. **gap 实验（支撑 challenge）**：随机分层 DAG，任务随机放到几个 ECU，固定 GCL 取几组 (TG, 窗口宽度, offset)。
   每个实例跑两条线：纯计算合成（本地窗口 + 无帧 schedulability）和本方法。量三个数：
   纯计算判可行但网络下不可实现的实例比例；纯计算给出的 JLD_G 在网络上运行时的 DA 膨胀分布（用 1.3 的公式和 Step 1 的到达函数直接算）；
   不可实现的原因归类（关掉到达约束 vs 关掉容量约束，看哪个关掉就可行）。
2. **方法实验**：同一批实例，统计 4.0 直接否定的比例、4.1 直接构造出实现的比例、需要 CP 的比例、总时间 vs 单用 CP-SAT；
   验证 T5：4.0 判"不可实现"的元素 CP-SAT 也必须 infeasible（0 反例）。
3. **相位敏感性**：固定任务集，扫 GCL offset，看可行/不可行的翻转频率。这是"固定 GCL 是真约束"的最直观证据。

---

## 7 这周汇报的骨架

1. 挑战一页：1.1–1.4 的文字 + 1.5 的例子图（timeline 画法，两个 GCL offset 并排）。
2. 问题一页：2.1–2.4，重点是约束 (b) 传输保证。
3. 理论一页：T1 解耦、T2 网络单调、T4 只查 antichain、P1 膨胀、T5 不动点，各一行，标已证/本周证。
4. 方法一页：§4 的流程图。
5. 实验计划一页：§6。

---

## 8 明确不做的（放论文的 future work 或附录）

- homogeneity 失效（GCL 周期不整除 super-period 时 RTAS 的同构主导性不成立）：独立小结果，另写。
- testbed 的时基同步和 FIFO buffer：实现问题，等 simulation 的 gap 立住再做。
- possible 类（保证失效时靠实际读取仍满足 bound 的 JLD_G）：需要网络感知的最小 DA 分析，后续工作。
- GCL 共同合成：改问题定义，不在本文范围。
