# 09-30 汇报：为什么只看 latency 的 JLD 构造在 TSN 上不成立（slide text + 讲法）

今天只讲问题，不讲方法。方法下周。图都在本目录：
`fifo_setup.png`、`fifo_generic.png`、`fifo_f_first.png`、`fifo_g_first.png`（叠在一起的版本 `fifo_schedules.png`）。

建议 9 页，20 分钟以内。主线一句话：**旧构造只用 latency 和任务参数，会生成在平台上根本实现不了的 JLD_G，
而 TSN 的 FIFO queue 让"把 link 当 CU、把网络任务当计算任务"这条捷径也走不通；所以资源约束必须进构造。**

---

## 页 1 — Where we are

Title: From last week: the network must enter the JLD construction, not only the final check

- Last two weeks: latency-safe JLD_G, minimal-safe antichain, construction from thresholds θ. Inputs used: release, deadline, WCET, L. Nothing else.
- Feedback: no network inside; a given GCL is not the setting. Target: generate compute schedule + network schedule + GCL together.
- This week's question: does TSN change what a valid JLD_G is, or is a link just one more computing unit?
- Answer: it changes it. Two claims, one example.
  1. A latency-only construction outputs JLD_G that no compute + network schedule can realize. Such a JLD_G is not "hard to schedule", it is wrong: its latency claim is void.
  2. TSN's FIFO queues make "link = CU, network task = compute task" unsound. There are JLD_G realizable on a generic network but not on TSN.

讲法：先说清楚今天不讲方法，只把问题钉死。第 2 条是老板上周的问题"到底哪里不一样"，今天用一个最小例子正面回答。

---

## 页 2 — What the old construction looks at

Title: The latency-only construction never sees a resource

- Candidate producers of a consumer job: from release, deadline, WCET of the two tasks (timing feasibility, order-preserving, register freshness).
- Demand per sink: θ = ⌊(d(sink) − L)/T_src⌋ + 1; propagated backwards; minimal elements constructed without enumeration.
- Never consulted: CU contention, link occupancy, queues, gates. Realizability was a separate check after construction.
- Consequence: on a networked platform the output can be a JLD_G with NO realization. At run time the consumer starts on schedule and reads whatever is in the buffer: the DA it was certified for never happens.

讲法：强调"wrong"而不是"hard"：一个没有任何实现的 JLD_G，它带的 latency 证书是空话。所以问题不是"再加一个检查"，是构造本身少了输入。

---

## 页 3 — Can we just treat the link as a CU?

Title: The natural fix, and where it breaks

- Natural abstraction: a link is one non-preemptive resource; a frame on a hop is a job with C = frame time; a remote edge is a chain of such jobs. When we synthesize the GCL ourselves, the GCL looks like the link's TT table.
- Where it breaks: a TT table on a CU picks a **job**. A GCL picks a **queue**. Inside a queue the order is FIFO by enqueue time. Closing a gate holds the whole queue, not one frame.
- Three consequences a CU never has:
  - no overtaking inside a queue along consecutive shared hops (enqueue order at hop h+1 = departure order at hop h);
  - order can only be changed upstream (talker offset) or by using another queue; queues are a resource: 8 PCPs per port, typically 2–4 free for TT;
  - a frame's delay on a hop depends on what is ahead of it in the queue, i.e. on other chains' JLDs, not on the edge alone.

讲法：这一页是概念，下一页开始用例子落实。"picks a job / picks a queue"这两句是全场最重要的两句话。

---

## 页 4 — The example: setup

Title: Two chains through one FIFO queue

Figure: `fifo_setup.png`

- Platform: ECU1 (CU1) → SW1 → ECU2 (CU2). One TT queue on SW1's port to ECU2. Links carry nothing else. GCL is ours.
- Application: A → B (frame f, 3 ms on the wire) and C → D (frame g, 1 ms). A, C on CU1; B, D on CU2. All periods and deadlines 10, all released at 0. Same PCP ⇒ same queue. L = 12 on both chains.
- Extended DAG: A → N^A₁ → N^A₂ → B, C → N^C₁ → N^C₂ → D. The two N₂ share the port and the queue.
- The JLD_G under study: B₀ after N^A_{2,0}, D₀ after N^C_{2,0}. Latency-safe: worst-case DA = d(sink) − r(source) = 10 < 12. It makes f due at ECU2 by 9 and g by 7.
- This is exactly what the latency-only construction outputs here (one job per task per period, nothing else to choose).

讲法：把三样东西说清楚：帧不等长（f 是 g 的三倍）、同一个 queue、链路空闲。然后说这个 JLD_G 在旧构造眼里是完美的：safe，而且是唯一候选。问题只剩"能不能实现"。

---

## 页 5 — Generic network: feasible

Title: If the link were a plain resource, the JLD_G is realizable

Figure: `fifo_generic.png`

- Compute table: A [0,1], C [1,4] on CU1. f ready at 1, g ready at 4.
- Link 1: f [1,4], g [4,5]. Link 2: g [5,6], then f [6,9]. g arrives 6 ≤ 7, f arrives 9 ≤ 9. D [6,9], B [9,10]. Everything meets its deadline.
- The one thing this schedule needs: at SW1, g (arrived at 5) is sent before f (arrived at 4). g overtakes f inside the switch.

讲法：先给可行的那张，让大家看到关键动作是"后到的超过先到的"。

---

## 页 6 — TSN, one queue, f first: D misses

Title: On TSN the switch cannot do that: FIFO order f, g

Figure: `fifo_f_first.png`

- f enters the queue at 4, g at 5. f is at the head. When the gate opens, f goes: f [4,7], g [7,8]. g arrives 8 > 7. D cannot finish by 10.
- Holding f by closing the gate holds g as well: same queue.

讲法：指着 queue 那一行说"队首是 f"，gate 只能选 queue 不能选帧。

---

## 页 7 — TSN, one queue, g first: B misses

Title: The only other FIFO order fails too

Figure: `fifo_g_first.png`

- To put g ahead, f must enter the queue after g: f is held at ECU1 until g has left link 1. f on link 1 [5,8], link 2 [8,11]. f arrives 11 > 9. B misses.
- The other compute order (C before A): A ends at 4 at the earliest, f needs 3 + 3 ms of wire, arrives 10 > 9 on ANY network. So no compute table helps.
- Conclusion: with one queue this JLD_G has no compute table + link schedule + GCL at all. With two queues (different PCP) it has one: the schedule of page 5, GCL opens q_g at 5 and q_f at 6.

讲法：这一页把"对所有 schedule"说满：两种 FIFO 顺序、两种计算顺序，全部列出、全部死。最后一句点出差别就是 queue 的个数。

---

## 页 8 — What the example proves

Title: Three things the example settles

- **Link ≠ CU, network task ≠ compute task.** Compute alone: feasible. Network as a plain resource: feasible. TSN with the given PCP: infeasible. The gap is exactly "the GCL picks a queue, FIFO picks the frame", and the resource it exposes is the number of queues.
- **Network delay is not a constant of the edge.** g's delay on link 2 is 1 ms if it is ahead of f and 4 ms if behind: a function of the other chain's JLD and of the compute table. An optimistic constant accepts this dead JLD_G; a pessimistic one kills live ones (D reading the previous C has no conflict at all).
- **When TSN does NOT differ (the boundary):** equal-size frames without link contention: FIFO loses nothing (arrive exactly when you depart); or enough queues (PCP free and queues ≥ flows per port). So the phenomenon is triggered by frame-size heterogeneity or by contention. We take frame sizes as given, bounded by the min/max Ethernet frame, and assume no frame preemption (802.1Qbu).

讲法：第二条回答"为什么不能把网络延迟当常数加进构造"；第三条是诚实的边界，也是老板问的"什么情况下会不一样"。fragmentation 如果被问到：拆成等长帧就落进第三条的"等长帧"情形，两流例子确实会活，但那等于假设 frame preemption，而且要靠拥塞才能再出现；帧大小是输入、拆分有 ~42 B/帧 的固定开销和 GCL 表项代价，文献都当给定。

---

## 页 9 — Consequence and next week

Title: The construction must carry the resources

- Every committed dependency "B_l after N_k" is a frame with a release (producer finish) and a due time (consumer's latest start) on every hop of its route; every committed local dependency is a window on a CU.
- The construction must maintain these windows on partial JLD_G and prune a branch as soon as its staleast completion violates a necessary condition: capacity per CU and per link, order consistency inside a queue along shared hops, number of queues.
- What survives from the antichain work: safe is still an up-set; realizable is still a down-set under FIFO (a staler read asks for an earlier frame, which is earlier in the queue anyway). So "check only minimal safe elements" still holds; what changes is that the minimal elements are built under resource pruning, not after.
- Next week: the pruning rules (window propagation, queue-order closure, queue-count bound) and how they enter the sink-to-source construction without enumeration.

讲法：只说方向，不承诺细节。三条剪枝规则的名字点一下就够，下周展开。

---

## 可能被问的问题

- **为什么不给两条流两个 PCP？** PCP 是应用给定的输入；就算可选，端口一共 8 个、TT 能用 2 到 4 个，流一多就分不开。例子取"同一个 queue"是为了最小化，现象本身是"queue 不够用"。
- **拆帧（fragmentation）不就行了？** 见页 8 讲法。
- **换计算顺序？** 页 7 已穷举：C 先 A 后让 f 在任何网络上都 10 才到。
- **抖动呢？** 今天的例子不需要抖动，全程 WCET、talker 用 offset。抖动只会让 FIFO 更难对付，不是现象的来源。
- **这和 Steiner / Craciun-Oliver 的 frame isolation 有什么关系？** 他们的 isolation 约束就是把"同 queue 不可超车"在有抖动时写成约束，用在给定流、合成 GCL 的问题上；我们的不同在于 JLD 是变量，帧的 due time 由 JLD 决定，所以这个约束要进 JLD 的构造。
