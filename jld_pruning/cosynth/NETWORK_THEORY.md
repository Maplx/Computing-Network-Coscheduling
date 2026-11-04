# 理论层：固定 GCL 网络上的 latency-safe JLD 合成

写于 09-28。这是论文的理论骨架：定义、定理、证明、以及每条结果的新颖性和风险评估。
模型来自 NETWORK_METHOD.md §2（传输保证），antichain 的构造来自 ANTICHAIN.md §5。

---

## 0 主线一句话和主定理

**主线**：latency 把 JLD_G 往新推（safe 是一个 up-set），网络把 JLD_G 往旧推（realizable 是一个 down-set）。
解存在当且仅当两个前沿相交。latency 前沿可以不借助任何 schedulability 调用、精确且非枚举地构造出来；
网络前沿在无争用时可以精确判定，有争用时是 NP-hard 的，但需要调用的次数被 latency 前沿的大小限制住。

**主定理（Main Theorem）**：
设 Min(Safe) 是 latency 前沿（全部 minimal safe JLD_G），R_cf 是无争用下 realizable 的 JLD_G 集合。
1. Min(Safe) ∩ R_cf 恰好是无争用下全部"最旧的解"，可以在 output-polynomial 时间内枚举，过程中不需要任何 NP-hard 调用。
2. 一般（有 CU 争用、有 slot 容量）情况下，解存在 ⇔ Min(Safe) ∩ R_cf 中某个元素在有争用下 realizable；
   因此需要的 NP-hard schedulability 调用次数 ≤ |Min(Safe) ∩ R_cf| ≤ |Min(Safe)|。
3. 若 Min(Safe) ∩ R_cf = ∅，则在这张 GCL 上不存在任何 latency-safe 的时间触发部署，且存在多项式可验证的证书。

---

## 1 模型与记号

- 任务 τ_i：周期 T_i，WCET C_i，隐式 deadline，job (i, a) 的 release r = a·T_i，deadline d = (a+1)·T_i。
  **A1**：同一任务的 job 按 index 顺序执行（s(i,a+1) ≥ f(i,a)）。
- 数据边 e = (p → c)。每个 consumer job l 有一个 producer 窗口 W_e(l) = [lo_e(l), hi_e(l)]（整数区间）。
  本地边：hi 由 deadline 可行性给出，lo 由寄存器覆盖（strict）给出；远程边：hi 由最好情况到达给出（§4），lo = 0。
- **网络任务（用户 09-28 定案，扩展应用图）**：远程边 e = (A → B) 经 h 跳时，应用图扩展为 A → N₁ → … → N_h → B。
  每一跳 N_i 是一个周期任务，周期 T_A；job N_{i,k} 把 A_k 的帧送过第 i 跳，执行 τ。gate 与 queue 只在交换机的出端口上：
  ECU → 交换机的第一跳没有 gate（就绪即发，占 τ），交换机出端口的跳只能在该 queue 的开窗 slot 里执行。
  流内部的依赖固定：A_k → N_{1,k} → … → N_{h,k}（帧跟着自己的 producer job 走）。consumer 不再和 producer 建依赖，
  只和最后一跳建：B_l after N_{h,k}，即 A_k 的帧已到。下文把 N_{h,k} 简记为 N_k，"到达"指 N_{h,k} 结束。
  **A2**：同一条边的帧按 index 顺序到达（同 queue FIFO，N_{i,k} 先于 N_{i,k+1} 就绪）。
- **JLD_G** g：每个 consumer job l 一条 JLD，记 k_e(l) ∈ W_e(l)，读作"l after 第 k_e(l) 个 producer job"：
  本地边是 B_l after A_k，远程边是 B_l after N_k。语义（Becker Def. 1）：l 使用的是第 k_e(l) 个 job **或更新的 job** 的数据。
  同一条边上 k_e(l) 非减（order-preserving）。
- **freshness 格** 𝓛 = ∏_l W_e(l)，逐分量比较：g ≤ h 读作"h 处处至少和 g 一样新"。𝓛 是链的乘积，分配格。
- **schedule** σ = (s, ω)：每个计算 job 的开始时刻 s，每个网络 job N_k 每跳的 slot ω。
- **约束**：
  - (a) 时序：r ≤ s，s + C ≤ d，同一 CU 不重叠，A1。
  - (c) 网络 job：N_k 第一跳 slot ≥ f(A_k)；各跳按序；slot 只能是该 queue 的开窗；每 slot 至多一帧（容量）；A2。
  - (b_g) **传输保证**：本地 l：s(l) ≥ f(A_{k_e(l)})；远程 l：arr_σ(N_{k_e(l)}) ≤ s(l)
    （第 k_e(l) 帧在 l 开始前到达；由 A2 这等价于"第 k_e(l) 帧或更晚的帧已到"）。
- R(g) = {σ 满足 (a)(c)(b_g)}。**realizable(g)** ⇔ R(g) ≠ ∅。
- **无争用松弛**：CU 专用（每任务一个 CU），slot 无容量限制。对应的集合记 R_cf(g)，realizable_cf(g)。
- 链 c 的 sink job m 的 **复合 source** src_g(m)：从 m 沿各条 JLD 往上走到 source 任务得到的 job（经过 N_k 时走到 A_k）。
  **safe(g)** ⇔ ∀ σ ∈ R(g)，∀ c，∀ m：DA_σ(m) = f(m) − s(src_σ(m)) < L_c，其中 src_σ(m) 是 σ 下实际读到的 source。

---

## 2 两个单调性与前沿定理

**引理 1（实际 source 不旧于复合 source）。** σ ∈ R(g) ⇒ src_σ(m) ≥ src_g(m)。
证明：沿链归纳。sink 本身相等。设某一层实际 job a' ≥ JLD 指定的 a。由 order-preserving，k(a') ≥ k(a)；
由 (b_g)，a' 实际读到的 job ≥ k(a') ≥ k(a)（远程边：第 k(a') 帧已到，由 A2 更旧的帧也已到，buffer 里是 ≥ k(a') 的值）。∎

**定理 2（safe 的精确证书，T1）。** safe(g) ⇔ ∀ c, m：d(m) − r(src_g(m)) < L_c ⇔ src_g(m) ≥ θ_m := ⌊(d(m) − L_c)/T_src⌋ + 1。
证明：(⇐) 由引理 1，DA_σ(m) ≤ f(m) − s(src_g(m)) ≤ d(m) − r(src_g(m))。
(⇒，精确性) 若 R(g) 中存在 source 在 release 开始、sink 在 deadline 结束的实现（无争用时总存在，因为 source 无上游、sink 无下游），
该实现使 DA = d(m) − r(src_g(m))。∎
**注**：证书不含任何网络量。这不是疏忽：在 (b_g) 之下，网络只能推迟 job，推迟不改变"source 最早、sink 最晚"的最坏情形。

**引理 3（safe 是 up-set）。** g ≤ h ∧ safe(g) ⇒ safe(h)。
证明：src_g(m) 关于 g 单调（同样的归纳），阈值条件保持。∎

**引理 4（realizable 是 down-set，网络约束包含在内）。** g ≤ h ⇒ R(h) ⊆ R(g)，对 R_cf 同样成立。
证明：(a)(c) 不含 g。(b_h) ⇒ (b_g)：远程由 A2，k_h(l) ≥ k_g(l) ⇒ arr(N_{k_g}) ≤ arr(N_{k_h}) ≤ s(l)；本地由 A1，f(A_{k_h}) ≥ f(A_{k_g})。∎
**注**：CU 争用、GCL 窗口、slot 容量全在 (a)(c) 里，所以这条单调性在网络下不需要任何附加假设。

**定理 5（前沿定理）。** 令 S = Safe ∩ Realizable（全部解）。
  Min(S) = Min(Safe) ∩ Realizable，  Max(S) = Max(Realizable) ∩ Safe，  S ≠ ∅ ⇔ Min(Safe) ∩ Realizable ≠ ∅。
证明：h ∈ S ⇒ 存在 g ∈ Min(Safe)，g ≤ h（有限格）；由引理 4，g realizable，故 g ∈ S；h 是 S 的极小元当且仅当 h = g。
对偶同理。∎

**解释**：解的"最旧一端"恰好是 latency 前沿里能实现的那些。算法只需要枚举 Min(Safe)（不需要 schedulability oracle），
对每个元素问一次 realizable。对偶方向（枚举 Max(Realizable)）每个元素都要 oracle，所以不选。

---

## 3 latency 前沿的精确构造

**定理 6（antichain 构造，ANTICHAIN.md §5.6）。** 存在算法在 O(K·J·w·#chains) 时间内输出恰好 Min(Safe)，
K 为访问的候选数（≥ |Min(Safe)|），J 为 consumer job 数，w 为最大窗口宽度。不访问候选之外的任何 JLD_G，
不调用任何 schedulability oracle。（已证、已验证 504 实例。）

**命题 7（极小元的局部刻画）。** g ∈ Min(Safe) ⇔ safe(g) 且对每个 consumer job l，把 k_e(l) 减一（若仍在窗口且仍 order-preserving）
得到的 g' 不 safe。（ANTICHAIN.md 已证；它是 Phase 2 检查的依据。）

---

## 4 网络进入 latency 前沿的方式：只删不加，且可以在构造中剪枝

远程边 e 的**无争用到达函数** arr_e(t)：就绪时刻 t 的帧沿路由每跳取 ≥ 当前时刻的最早开窗 slot，末跳结束时刻。
arr_e 是非减阶梯函数。**网络感知窗口**：hi'_e(l) = max{k : arr_e(r(k) + C_p) ≤ d(l) − C_c}，lo 不变。记 𝓛' = ∏[lo, hi']。

**引理 8（网络窗口是必要条件）。** realizable(g) ⇒ g ∈ 𝓛'。
证明：第 k(l) 帧的实际到达 ≥ arr_e(f(A_{k(l)})) ≥ arr_e(r(k(l)) + C_p)（arr_e 单调），且 ≤ s(l) ≤ d(l) − C_c。∎

**命题 9（网络只删不加）。** Min(Safe ∩ 𝓛') = Min(Safe) ∩ 𝓛'。
证明：𝓛' 是 𝓛 的 down-set（只降低了上端）。若 g ∈ Min(Safe) ∩ 𝓛'，则 g ∈ Safe ∩ 𝓛'，任何 h ≤ g 且 h ∈ Safe ∩ 𝓛' 也在 Safe 中，故 h = g。
反之 g ∈ Min(Safe ∩ 𝓛')，若存在 h < g，h ∈ Safe，则 h ∈ 𝓛'（down-set），与极小矛盾。∎
**推论**：Min(S) = Min(Safe) ∩ 𝓛' ∩ Realizable。网络永远不会制造新的 minimal safe 元素，只会删掉那些有一条读取来不及到达的。
纯计算的 latency 前沿是网络前沿的超集；网络在前沿上逐元素起作用。

**定理 10（构造中剪枝）。** antichain 构造是从 sink 往 source 的 DFS，节点是部分赋值 P。令 P↓ 为 P 的**最旧补全**
（未处理的 consumer job 取窗口下端，保持 order-preserving）。若 ¬realizable_cf(P↓)，则 P 的任何补全都不 realizable（在任何争用模型下）。
在 DFS 中用 realizable_cf(P↓) 作剪枝，输出恰好为 Min(Safe) ∩ R_cf。
证明：P 的任何补全 h ≥ P↓；由引理 4，realizable(h) ⇒ realizable(P↓) ⇒ realizable_cf(P↓)。所以剪枝只删无解子树。
完备性：若 g ∈ Min(Safe) ∩ R_cf，g 的每个祖先 P 满足 P↓ ≤ g，故 realizable_cf(P↓)，不会被剪。叶子上再做命题 7 的极小性检查与 realizable_cf(g) 检查。∎

---

## 5 网络前沿：无争用精确判定与不可行证书

**定理 11（无争用精确判定，T5）。** 固定 g。定义算子 Φ_g 作用于开始时刻向量 x：
  Φ_g(x)(l) = max( r(l), x(l−1) + C [A1], max_{本地输入} x(k) + C_p, max_{远程输入} arr_e(x(k) + C_p) )。
Φ_g 单调且 ≥ 恒等；从 x₀ = r 迭代得到最小不动点 x*（时间有界：任一分量超过 d − C 即停止）。
  realizable_cf(g) ⇔ x* 满足所有 deadline。
证明：(⇐) x* 连同各帧的无争用最早 slot 满足 (a)(c)(b_g)：开始 ≥ release，A1 由第二项保证，CU 专用故不重叠；
帧取开窗 slot、按跳有序、无容量限制；(b_g) 由第三、四项保证。
(⇒) 任意 σ ∈ R_cf(g)：s 满足 s ≥ Φ_g(s)（每一项都是 σ 的一条约束；远程项：第 k(l) 帧的实际到达 ≥ 无争用到达 arr_e(s(k(l)) + C_p)）。归纳得 s ≥ x_n 对所有 n，故 s ≥ x*；s 满足 deadline ⇒ x* 满足。∎
每轮 O(J + #帧·跳数)，轮数 ≤ job 图最长路径。

**推论 12（一般情形的必要条件）。** realizable(g) ⇒ realizable_cf(g)。有争用时定理 11 是 sound 的否定测试。

**定理 13（不可行证书）。** 若 ∀ g ∈ Min(Safe)：¬realizable_cf(g)，则在该 GCL 上不存在 latency-safe 的时间触发部署（任何争用模型）。
证书 = Min(Safe) 的列表加上每个元素的最小不动点中第一个违反 deadline 的 job 及其关键路径（沿 max 项回溯）。
每一项多项式可验证；列表的完备性由定理 6 保证。
证明：定理 5 + 推论 12。∎

**主定理的证明**：(1) 定理 6 + 定理 10 + 定理 11。(2) 定理 5 + 推论 12：解存在 ⇔ 某 g ∈ Min(Safe) realizable ⇒ g ∈ R_cf，
所以只需对 Min(Safe) ∩ R_cf 的元素做精确检查。(3) 定理 13。∎

**注（EDF 不动点）。** 有 slot 容量时把"最早开窗 slot"换成"按 consumer 最晚开始排序的 EDF slot 分配"，算子仍收敛，
但**不再单调**（推迟一帧可能让另一帧拿到更早的 slot），所以只给出实现（充分），不能给出否定。这就是 CP-SAT 兜底的原因。

---

## 6 定量结果（网络专属）

**命题 14（DA 膨胀）。** 纯计算设计 (g, s) 放到网络上，无争用到达 arr。若远程 l 的第 k(l) 帧 arr(N_{k(l)}) > s(l)，
则 l 实际读到 k_prev = max{k' : arr(N_{k'}) ≤ s(l)}（若无则读初始值、链断）。经过 l 的 sink m 的 DA 增加
  Δ = s(src_g(m)) − s(src_actual(m)) ≥ (a − b − 1)·T_src + C_src，
其中 a、b 为两个 source 的 index。每个 producer job 都发帧时 a − b 通常为 1：每漏一帧，DA 约涨一个 T_src。
(g, s) 在网络上仍然有效 ⇔ ∀ 远程 l：s(l) − f(k(l)) ≥ arr_e(f(k(l))) − f(k(l))，即 slack ≥ 窗口等待 + 跳延迟。
证明：直接代入定义。∎

**命题 15（临界 gate 周期）。** 对嵌套的 GCL 族（TG 加倍时开窗是原来的子集），arr_e 关于 TG 单调非减，
因此"∃ g ∈ Min(Safe)：realizable_cf(g)"关于 TG 单调。存在临界 TG*：TG ≤ TG* 时无争用下有解，否则无解。
给定 Min(Safe)，TG* 可由二分加定理 11 求出。这是应用对网络提出的、不依赖 schedule 的要求。

**命题 16（保证余量与鲁棒性）。** 实现 σ 的余量 μ(σ) = min_{远程 l} (s(l) − 服务 l 的帧的到达)。
无争用下，对固定 g，μ*(g) = max{μ : 把远程项换成 arr + μ 后的最小不动点满足 deadline}，可二分求出；
μ*(g) 关于 g 单调非增（越新余量越小）。因此最鲁棒的 latency-safe 部署在某个 minimal safe 元素上取到。
证明：把 μ 加进算子后定理 11 的论证逐字成立；单调性由引理 4 的论证。∎

**命题 17（网络负载与 JLD 无关，容量是 GCL 的预检查）。** 每个 producer job 都发帧，所以每条 (链路, queue) 每个 hyperperiod 的帧数
= Σ_{经过它的远程边 e} hp / T_p(e)，与 g 无关。若它超过该 (链路, queue) 一个 hyperperiod 内的 slot 数，则这张 GCL 对任何 JLD_G 都不可行；
这是不依赖 schedule、也不依赖 JLD 的必要条件，先于一切构造。

---

## 7 复杂度边界

**定理 18。**
(i) 无争用：realizable_cf(g) 多项式（定理 11）；三类（safe / possible / impossible）在无争用下都多项式可判：
    safe 用定理 2，possible ⇔ 最小不动点下的 DA < L（最小不动点给出每个 job 的最早时刻，也就是最小 DA，且可达）。
(ii) 共享链路（slot 容量）、CU 专用：realizable(g) NP-complete。归约来源：单位时长 job shop 的可行性
    （帧 = 单位操作串，链路 = 机器，TG = 1 时窗口恒开）。[引文待核：unit-time job shop 三机以上 NP-hard]
(iii) 共享 CU：realizable(g) 强 NP-complete（1|r_j, d_j| 可行性）。
(iv) **开放**：∃ g ∈ Safe ∩ R_cf（无争用下解的存在性）的复杂度。单个 sink job 的单链是多项式（carrier 路径上的 DP）；
    多 sink 与 DAG 时 carrier 选择通过共享 job 相互作用，猜想 NP-hard。若能证明，它说明枚举 Min(Safe) 在最坏情形下不可避免，
    并且是**这个问题特有的**难度（不继承自调度）。

---

## 8 新颖性与风险评估（诚实版）

| 结果 | 新颖性 | 风险 |
|---|---|---|
| 定理 2 证书 + 定理 6 构造 + 命题 7 | 新（Becker 只给一个解、无完备性；Verucchi 枚举） | 已证已验证 |
| 引理 3、4 | 单看是 folklore；价值在引理 4 把 GCL 与容量无假设地包含进来 | 无 |
| 定理 5 前沿定理 | 格论标准事实，但把"只查 antichain"和"对偶方向要 oracle"说清楚是论文需要的 | 无 |
| 命题 9 只删不加 + 定理 10 构造中剪枝 | 新，网络与 antichain 的结合点；定理 10 是论文主算法 | 证明简单，需实现验证 |
| 定理 11 无争用精确 | 技术上是带窗口的 EST 传播；新在"精确"与"作为一般情形的 sound 否定" | 审稿人可能说"就是 EST"；靠定理 13 和主定理的用法立住 |
| 定理 13 证书 | 新的产物形式：不用 CP 就能证明"这张 GCL 上没有 latency-safe 部署" | 无 |
| 主定理 (2) NP-hard 调用次数上界 | 这是用户一直要的"减少候选数"的严格版本 | 无 |
| 命题 14 膨胀 | 分析结果，解释纯计算方法失效；实验直接量 | 无 |
| 命题 15、16、17 | 网络专属的定量陈述，锦上添花 | 可放附录 |
| 定理 18 (ii)(iii) | 继承性结果 | 引文要核 |
| 定理 18 (iv) | 若证出是真正的新复杂度结果 | 高，一周内不保证 |

---

## 10 网络任务作为周期任务进入 JLD_G（用户 09-28 定案）

应用图扩展：远程边 e = (A → B) 经 h 跳时写成 A → N₁ → … → N_h → B。每一跳 N_i 是周期任务，周期 T_A；
job N_{i,k} 把 A_k 的帧送过第 i 跳，只能在该跳的开窗 slot 里执行 τ。流内部依赖固定：A_k → N_{1,k} → … → N_{h,k}。
consumer 只和最后一跳建依赖：B_l after N_{h,k}，即 A_k 的帧已到。一条远程边 = 一条 (h + 2) 任务的多速率链。

**JLD_G 在扩展图上的形状。**
- 边 A → N₁ 和各跳之间：每个 N_{i,k} 只有一个候选（A_k 或 N_{i−1,k}），没有选择。
- 边 N_e → B：B_l after N_k，候选窗口 W(l) = {k : arr_e(r(A_k) + C_A) ≤ d(B_l) − C_B}（第 k 帧在最好情况下能在 B_l 最晚开始前到达）。
  这就是 §4 的网络感知窗口：把标准的窗口计算用在 N_e 上，N_k 的最早结束 = arr_e(r(A_k) + C_A)，一个由 gate 决定的阶梯函数。
- 所以 JLD 的自由选择只在 B 这一侧，"B_l after N_k"与"B_l after A_k"是同一条约束；构造算法在扩展图上不需要任何改动。

**网络 job 与计算 job 的结构差异：开始时刻没有自由。** 计算 job 可以在 [r, d − C] 内任选开始时刻，所以纯计算平台上任何 precedence 都能靠推迟 consumer 来实现，
可实现性是一遍前向传播。N_k 只能在开窗 slot 里跑，"B_l after N_k"要成立只能让 A_k 早点结束、赶上足够早的 slot，约束变成加在上游的 deadline，往两个方向传。
这是纯计算方法在网络上失效的形式原因，也是定理 11 用不动点的原因。

**网络何时重要。** 若每个 A_k 在其 deadline 之后有一个专属 slot（LET 式对齐），则 arr(N_k) 是常数，远程边退化为"本地边 + 固定延迟"，
纯计算方法修正窗口即可用，代价是每条远程边固定多等一个周期。gate 节奏与任务周期不对齐时（本文设定），arr 是 producer 结束时刻的阶梯函数，
相位敏感，约束往上游传，网络才真正参与。

**改动记录。** 09-16 的规则"只发被读的 producer"于 09-28 由用户改为"每个 producer job 都发"。后果：无发送集合变量；每个 JLD_G 的帧集合相同，
链路容量成为与 JLD 无关的 GCL 预检查（命题 17）；DA 分析是标准三任务链；放弃"新鲜度花带宽"这条线。

## 9 建议的论文定理顺序

1. 定义：传输保证、R(g)、safe、freshness 格。
2. 定理 2（证书，网络无关，注明为什么）。
3. 引理 3、4，定理 5（前沿定理）。
4. 定理 6 + 命题 7（latency 前沿构造）。
5. 引理 8、命题 9、定理 10（网络进入前沿：只删不加、构造中剪枝）。
6. 定理 11、推论 12、定理 13、主定理。
7. 命题 14（膨胀）作为实验的分析基础；15–17 视篇幅。
8. 定理 18 与开放问题。
