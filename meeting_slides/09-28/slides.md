# 本周汇报：网络下的挑战与方法论（slide text + 讲法）

上周的 13 页保留为背景（问题、定义、三类、main idea、单调性、minimal safe、构造、例子、表）。
本周在其后加 5 页。图在本目录：`challenge_example.png`、`two_frontiers.png`。

---

## 页 A — The challenge on a networked platform

Title: The challenge: a remote read is realized by a frame in someone else's gate schedule

Figure: `challenge_example.png`

- Local edge: the value is in a register when the producer finishes; "consumer after producer" is realized automatically.
- Remote edge: the value travels as a frame that can leave only in an open gate of its queue, hop by hop, and lands in a last-value buffer.
  "consumer after producer" is realized only if that frame arrives before the consumer starts — the **transport guarantee**.
- Every existing DA analysis (Becker's D'/R', Verucchi's EST/LFT, our worst-case bound) silently assumes the read is realized.
  Without the guarantee the consumer runs on time and reads the previous frame: both min and max DA rise, by about one consumer period
  under sparse designated sending.
- A fixed GCL makes providing the guarantee a constrained problem: the link is usable only in the open windows of that queue,
  window phases differ per hop (step-function delay), slots are shared (capacity), the GCL cycle is unrelated to task periods.

讲法：先说本地边为什么从来不用担心"读取有没有实现"，再说远程边多了一个"帧要送到"的条件。然后用图：offset 3 时纯计算方法给出 C0 after A1 并声称 DA 10，
实际 C0 在 14 执行读到 A0，DA 19，违反 15；等 A1 又超 deadline；唯一能实现的 A0 又不 safe，所以这个实例在这张 GCL 上无解，纯计算方法既给错答案也不知道无解。
offset 改成 4 结论翻转，说明固定 GCL 是真约束，不是"网络延迟加一个常数"。

---

## 页 B — Problem restated: the network task is event-triggered

Title: Our approach: extend the application graph with network tasks

- Extend the application graph: a remote edge A → B with h hops becomes A → N₁ → … → N_h → B
- Each hop is a network task with the period of A; job N_{i,k} carries A_k's frame over hop i, and can run only in the open gates of its queue
- Dependencies inside a stream are fixed: A_k → N_{1,k} → … → N_{h,k}
- The consumer no longer depends on the producer: B_l depends on the last hop, "B_l after N_{h,k}", i.e. A_k's frame has arrived before B_l starts
- JLD_G are generated on the extended graph, with the gate schedule deciding when a network job can finish: dependencies that cannot be realized never become candidates
- From here on, compute jobs and network jobs are treated alike
- Output = JLD_G + compute start times + gate assignment of every N_k; constraints = deadlines, CU non-overlap,
  **transport guarantee** (N_k arrives before B_l starts), gated frames, slot capacity; every chain's DA bound.
- Every producer job sends, so link load does not depend on the JLD_G: capacity is a precheck of the GCL itself.
- When does the network matter? If each A_k has a dedicated slot right after its deadline (LET-style), every arrival is a constant
  and the network is a delay table. With an unaligned gate cadence, arrival is a step function of A_k's finish, phase-sensitive,
  and "B_l after N_k" can only be met by finishing A_k earlier: constraints propagate upstream. This is our setting.

讲法：网络任务是链里的一个周期任务，job 和 producer 的 job 一一对应，只是它动不了。JLD 的选择是 B after 哪一帧，构造算法不用改。
最后一条说清网络什么时候重要：对齐时不重要，不对齐时才重要。

---

## 页 C — Theory: two frontiers

Title: Two frontiers: latency pushes fresher, the network pushes staler

Figure: `two_frontiers.png`

- Latency-safe is an **up-set** (fresher never hurts) with an exact certificate that contains no network quantity — a theorem, not a choice:
  under the guarantee the network can delay jobs but cannot change "source earliest, sink latest".
- Realizable is a **down-set** (staler never hurts) — and the GCL windows, slot capacity and CU contention are all inside it, with no extra assumption.
- Frontier theorem: solutions = safe ∩ realizable;  Min(solutions) = Min(safe) ∩ realizable.
  The stalest solutions are exactly the minimal safe JLD_G that the network can realize.
- The network only **deletes** minimal safe JLD_G, never creates new ones (it cuts the fresh end of every consumer's candidate list).
- In the example: 12 JLD_G, 9 safe, 4 realizable on this GCL, 2 solutions; of the 2 minimal safe ones the network deletes one and keeps one.

讲法：图上绿色是 safe（往上封闭），蓝色斜线是这张 GCL 下能实现的（往下封闭），两个红框是 minimal safe。
网络把左边那个红框删了（B0 after A1 的帧 10 才到，B0 最晚 9 开始），右边那个留下，它就是最旧的解。
强调：网络不会造出新的红框，所以纯计算算出的红框名单在任何 GCL 下都是完整的超集。

---

## 页 D — Theory: main theorem and the method

Title: Main theorem: the network check runs inside the construction, and the NP-hard calls are bounded

- **Prune inside the construction**: the antichain DFS builds JLD_G from sinks to sources; at any partial assignment, if its stalest
  completion is not realizable (contention-free), no completion is → cut the subtree. Deleted elements are never built.
- **Contention-free realizability is exact and cheap**: start every job as early as possible, send every frame in the earliest gate,
  iterate to the least fixpoint; deadlines met ⇔ realizable. With contention it stays a sound negative test.
- **Main theorem**: (1) all stalest contention-free solutions are enumerated output-polynomially with zero NP-hard calls;
  (2) in general, #CP-SAT calls ≤ |Min(safe) ∩ R_cf| ≤ |Min(safe)|;
  (3) if that set is empty, no latency-safe TT deployment exists on this GCL, with a polynomially checkable certificate (which link, which gate, which job).
- What the network changes structurally: gate jobs have **zero start freedom**, so a precedence on a frame can only be met by advancing
  the producer, never by delaying the consumer → constraints propagate upstream → a fixpoint, not a forward pass.

讲法：三句话。删可以边长边删，被删的枝不生成；无争用时"最早时间表"超 deadline 就没救，这是精确的；所以贵检查的次数有上界，
全部失败时给出证书。最后一句回答"和纯计算平台有什么不同"：窗口不能推迟，约束只能往上游传，纯计算方法只会往后推 consumer，所以在网络上失效。

---

## 页 E — Plan

Title: What is next

- Proofs to finish this week: prune-in-construction (stalest completion under order-preserving), fixpoint exactness (strict register + same-task order).
- Gap experiment (simulation, CP-SAT as ground truth): compute-only synthesis vs network-aware on random DAGs, random placement,
  several (TG, offset): fraction of "compute-feasible but no realization", DA inflation distribution, cause (arrival vs capacity).
- Then: implement arrival function + network-aware windows + prune-in-construction + fixpoint test on top of the antichain code.
- Parked: GCL cycle vs super-period (homogeneity), testbed time base and receive buffer, possible class.

讲法：理论先定，实验只做支撑挑战和方法各一个，testbed 放后面。
