# 10-07 汇报：方法（slide text + 讲法）

上周讲问题，这周讲方法。主线一句话：**一条一条加 JLD，每次选 latency 允许的最旧的那个 producer job，加进去就在 TSN 平台上检查；被拒就换一个选法；剩下的交给 scheduler。选最旧的不会漏解，因为 JLD 越弱越容易排。**

不再用 JLD_G。设计对象是一组 JLD，和 Becker 一样。

图都在本目录。

页 3 是单独回答上周的问题：为什么 JLD 是"B0 after A0"而不是"B0 uses A0's data"。

共 19 页。时间紧的话，页 12 和页 18 可以放到备用。

---

## 页 1 — Where we are

Title: From the problem to a method

- Last week, two findings.
  1. A construction that looks only at latency can output JLDs that no schedule realizes.
  2. A TSN link is not a computing unit: the GCL picks a queue, FIFO picks the frame.
- Consequence: whether JLDs can be scheduled is a property of the whole set of JLDs and of the platform.
- This week: the method.
  - Add JLDs one at a time. Each time take the oldest producer job that the latency bound allows.
  - After each one, check on the TSN platform whether the JLDs added so far can still be scheduled.
  - Rejected: take the next choice. What is left goes to an exact scheduler.
- One change of formulation: no JLD_G any more.

讲法：先把上周的两条结论各用一句话带过，然后直接给出这周的循环。后面每一页都是在展开这个循环的某一步。

---

## 页 2 — A set of JLDs

Title: The design object is a set of JLDs

- JLD (k, l) on an edge, as in Becker: job l of the consumer uses the data of job k of the producer, or of a later job.
- Realized by a schedule:
  - local edge: the consumer job starts after the producer job has finished;
  - remote edge: the consumer job starts after the frame of the producer job has arrived.
- Before: a JLD_G had one JLD for every consumer job on every edge. Now: only the JLDs that are needed.
  - A consumer job without a JLD reads what is there.
  - A later job of the same task inherits the JLD of an earlier job.
- Goal: as few and as weak as possible. Weaker = wait for an older producer job, or no JLD at all.
- Output: the set of JLDs, the start time of every job, the start time of every frame on every link. The GCL follows from the frame times.

讲法：强调这是往 Becker 的形式靠，定义没变，只是不再要求每个 job 都填一条。"继承"一句话解释：同一个任务的 job 按序执行，同一条流的帧按序到达，所以前一个 job 等到的数据，后一个 job 开始时一定也在。

---

## 页 3 — What a JLD is, and why it says "after"

Title: A JLD is a precedence constraint, not a statement about data

Figure: `jld_after_vs_exact.png`

**Why we generate JLDs**

> task-level chain → possible job-level data paths → **JLD** → constraints for the scheduler → schedule

- The task graph says A → B. With different periods it does not say which job of A has to come before B0.
- A scheduler knows releases, deadlines, precedence and resources. It does not know which jobs must be ordered for the chain to meet its data-age bound.
- A JLD is that missing piece, written as a precedence: "A0 before B0". The scheduler can enforce it.

**Why "B0 after A0" and not "B0 uses A0's data"**

- These answer two different questions.
  - "Which job of A does B0 read?"
  - "Which precedence constraints must be added so that B0 never reads data that is too old, in any schedule?" This is the question Becker asks, and it is ours.
- If "A0 before B0" already removes every bad data path, the stronger "B0 reads exactly A0" is not needed. It takes scheduling freedom away and gains nothing for data age.
- So the JLDs are nested on purpose: "after A1" is stronger than "after A0". We add as few and as weak as the bound allows.

讲法：这一页回答上周的问题，按两段讲。

第一段，我们为什么要生成 JLD。不是因为没有 JLD 就排不出 schedule，而是因为 scheduler 最后能执行的是时间和先后。周期不同的时候，A → B 这条边没有告诉 scheduler 到底是 A0 还是 A1 要排在 B0 前面。JLD 就是把"数据应该怎么传"翻译成 scheduler 能执行的先后关系。

第二段，为什么是 after。Becker 是在设计阶段、不知道具体 scheduler 的情况下做这件事，目标是加尽量少的先后约束，让所有可能的 schedule 都不会读到太旧的数据。所以他问的不是"B0 到底读谁"，而是"要加哪些先后约束，B0 才不会读到太旧的"。这是两个不同的问题。"A0 before B0"够用，就没必要规定"B0 恰好读 A0"。

图：第一行"after A0"，B0 在这一段里任何时候开始都行；第二行"exactly A0"把后半段禁掉了，而后半段正是数据更新、data age 更小的那一段。这就是"多限制了自由，对 latency 没好处"。

老板说的"这些 JLD 不是 independent 的"是对的，直接承认：after A1 确实包含在 after A0 里。我们要的就是这个强弱关系，页 6 会用到。

如果被追问"B0 到底读了谁"：schedule 定了之后可以直接读出来，它是结果，不是设计时的输入。

---

## 页 4 — Two questions

Title: Two questions about a set of JLDs

- **DA-guaranteed?** Does every schedule that realizes the set meet every data-age bound?
  - Needs release times and deadlines only. No schedule. No network.
- **Schedulable?** Is there a schedule of jobs and frames that meets all deadlines and realizes the set?
  - Needs the platform: computing units, links, queues.
- A solution is a set of JLDs with "yes" to both. Then any schedule that realizes it is correct; data age is never checked on the schedule.

讲法：这一页是整个方法的骨架。第一个问题是前几周做的，第二个问题是这周做的。后面的内容就是这两个问题怎么配合。

---

## 页 5 — DA-guaranteed

Title: The latency bound becomes "at least which producer job"

- Worst data age if sink job l uses the data of source job k: deadline(l) − release(k). It must be below L.
- So every sink job needs a source job with index at least θ = ⌊(deadline(l) − L) / T_source⌋ + 1, and at least 0: every job reads real data.
- Network delay needs no extra term: it lies between the release of the source job and the deadline of the sink job.
- Example, C → D, both periods 10.
  - D0 after C0: worst data age 10 − 0 = 10. D1 after C0: 20 − 0 = 20. D1 after C1: 20 − 10 = 10.
  - L = 30: 20 is below 30, so D1 can use C0. One JLD (C0, D0); D1 inherits it.
  - L = 20: 20 is not below 20, so D1 needs C1. JLDs (C0, D0) and (C1, D1).

讲法：公式和之前一样。重点是例子里 L 从 30 变到 20 多出来一条 (C1, D1)，页 16 会用到它。

---

## 页 6 — Two facts about DA-guaranteed JLD sets

Title: Two facts about DA-guaranteed JLD sets

- **Fact 1.** Take a DA-guaranteed JLD set. Make one of its JLDs stronger, or add a JLD: the set is still DA-guaranteed. (Fresher data, smaller data age.)
- **Fact 2.** Take a schedulable JLD set. Make one of its JLDs weaker, or remove a JLD: the set is still schedulable. (The same schedule still realizes it.)
- Two consequences for the DA-guaranteed JLD sets.
  - **Only the minimal DA-guaranteed sets matter.** (Minimal: drop or weaken any one JLD and the guarantee is lost.) If some DA-guaranteed set is schedulable, then a minimal DA-guaranteed set below it is schedulable too (Fact 2). If none of the minimal DA-guaranteed sets is schedulable, no DA-guaranteed set is.
  - **One rejection removes a family.** If a DA-guaranteed set is not schedulable, no stronger set and no superset is (Fact 2 again).
- Both facts also hold on our platform, computing units plus a TSN network. (Fact 2: weakening or removing a JLD only removes a constraint. The schedule of jobs and frames that realized the stronger set, with the same order in every queue, still realizes the weaker one.)

讲法：这是把 latency 那一半和 TSN 那一半连起来的一页。第一个结论说明为什么每步只选最旧的；第二个结论说明为什么检查值得做。这就是 9 月 22 日的"极小元"，现在叫 minimal DA-guaranteed set。

---

## 页 7 — What the minimal DA-guaranteed sets look like

Title: Two tasks: one minimal set. Three tasks: there can be several

Figure: `minimal_net.png`（`fig_minimal_net.py` 生成）。左边两张时间图是两个极小集合，每张都画了 job 和帧（A、B、C 在三个 ECU 上，每条边两跳）；右边是全部 14 个 JLD 集合按新旧排的图，绿色 DA-guaranteed，红框极小。版式和 9 月 22 日那页一样：图占右半，文字在左。

- Page 6: only the minimal DA-guaranteed sets have to be examined. What are they?
  - Chain of two tasks (page 5): each sink job has its own threshold, so there is exactly one minimal set.
  - Three tasks or more: the sink job's requirement has to go through a job of the middle task, and there can be more than one way to do that.
- Example: A (period 5) → B (10) → C (20), execution times 1, L = 18. A, B, C on three ECUs; every job's output is one frame, 1 ms per link, two links per edge. Jobs in one hyperperiod: A0..A3, B0, B1, C0.
  - Step 1, the sink job. C0's deadline is 20. Source A0 (release 0): worst data age 20 − 0 = 20, not below 18. Source A1 (release 5): 15. So C0 needs A1 or later.
  - Step 2, hand this to the middle task. C0 can wait for B0 or for B1. Whichever B job C0 waits for must itself use A1 or later.
  - Choice 1 (figure, top left): C0 waits for B0, B0 waits for A1. JLDs (A1, B0), (B0, C0). B1 inherits A1. Frame a1 arrives at 8, B0 starts at 8; frame b0 arrives at 11, C0 starts at 11.
  - Choice 2 (figure, bottom left): C0 waits for B1, B1 waits for A1; B0 still reads real data, so (A0, B0). JLDs (A0, B0), (A1, B1), (B1, C0). Frame b1 arrives at 13, C0 starts at 13.
- Right of the figure: all 10 JLD sets, fresher upward (B0 may wait for A0 or A1; B1 for A0, A1 or A2, since a3 arrives at 18 and B1 must start by 17 to deliver its own frame in time; C0 for B0 or B1). 6 are DA-guaranteed (green): C0's source is A1 or later. The two red boxes are the minimal ones, choice 1 and choice 2. Every green set lies above one of them.
- Neither red box is below the other: choice 1 asks more of B0 (A1 instead of A0), choice 2 asks more of C0 (B1 instead of B0). So by page 6 both have to be examined.
- The data-age bound cannot rank them: choice 1 makes B0 start late (at 8, with latest start 9), choice 2 makes C0 start late (at 13). Which one can be scheduled depends on the platform. The network does not change the picture on the right; it decides which red box can be scheduled.
- How the choices are generated: for the job that holds the requirement, try the jobs of the previous task from the oldest on; every job it can wait for and that can itself meet the requirement gives one choice.

讲法：承接页 6 的"只看极小的"。先讲左上：C0 要 A1 或更新的，这个要求交给 B0，B0 等 a1 到了（8）才开始，离它最晚的 9 只剩 1 ms；再讲左下：要求交给 B1，B0 可以早早读 a0，但 C0 要等到 13。两张图里箭头都是"帧到了，job 才开始"，网络就在这里。然后讲右图，和 9 月 22 日一样从上往下：越往上越新，绿色是 DA-guaranteed，只会往上长；红框是绿色区域的下边界，就是极小的两个；每个绿色都在某个红框上面，所以只查红框。最后一句：右图和有没有网络无关，网络只决定两个红框哪个排得出，这就是接下来的方法。

---

## 页 8 — The method, top-down

Title: Two procedures that alternate

Figure: `method_flow.png`（`fig_method_flow.py` 生成）

- Preparation, once: the timing table without JLDs, Follows for every consumer job, the threshold of every sink job (page 5).
- **GENERATE** decides which JLD to add next: take the requirement of a sink job, hand it down toward the source, and at every task take the oldest producer job that can still meet it (page 9).
- **CHECK** decides whether the JLDs added so far can still be scheduled on the platform: timing table, Rule 1, Rule 2. Answer: "certainly not" or "not rejected" (pages 10 to 14).
- They alternate: every new JLD is checked at once. Rejected: that choice is dead, and so is every fresher choice for the same job (it would be stronger, Fact 2); go back to the previous job and take its next choice.
- A complete set that was never rejected goes to the exact scheduler. Schedule found: output. None: next minimal set.
- Effort = (number of sets examined) × (cost of scheduling one set). GENERATE keeps the first factor small: only minimal sets (page 6). CHECK cuts dead branches before the scheduler is ever called.

讲法：这一页只说"有两个独立的程序，交替运行"，不展开。图里绿框是构造，蓝框是判定，红框是被拒之后怎么办，最下面才是真正排 schedule。接下来两页分别展开绿框和蓝框。

---

## 页 9 — GENERATE: building a minimal set one JLD at a time

Title: Hand the requirement down, take the oldest job that meets it

Figures: `generate_pseudocode.png`（算法本身，`fig_generate_pseudocode.py` 生成）；`generate_tree.png`（页 7 那条链上跑一遍的样子，`fig_generate_tree.py` 生成）。两张图可以分两页放：先伪代码，再例子。9 月 22 日那张流程图不再用。

**What it does.** Every sink job starts with its number "source index at least θ". The search then goes through the consumer jobs one at a time, task by task: all jobs of the sink task (oldest first), then all jobs of the task before it, down to the second task. Each job picks the producer job it waits for: the JLD is added and checked at once, and the job's number is handed to that producer job. Where more than one producer job can take the number, branch. When every job has picked, the JLDs in hand are one complete set; back up, undo, take the next branch.

**Why it is built this way.**
- DA-guaranteed is a condition on sink jobs only. An intermediate job has no θ of its own; what it must read can only come from passing the sink's number back, one job at a time. So the construction runs from the sink to the source.
- Minimal means no JLD can be weakened, and weaker is older: every step takes the oldest producer job that is still enough.
- "Enough" is one choice when the producer is the source (index ≥ θ) or when the job has no requirement (just the oldest).
- For an intermediate producer, "enough" means "it can still pass the requirement on", and that costs that job a JLD. An older taker keeps this JLD weak but is forced to wait for fresher data; a newer taker pays nothing there but makes this JLD stronger. Neither set is below the other, both are minimal, both are generated. This is the only source of branches.
- One set for all sink jobs, not one search per sink job: the set must satisfy all of them at once, and they share JLDs.
- Task by task, not one sink job traced down to the source: a producer job can be waited for by several consumer jobs, and its requirement is the strictest of theirs. It is final only when all jobs of the consumer task have picked. Inside a task, oldest job first, because later jobs inherit.
- One JLD at a time, so every JLD is checked the moment it is added.

讲法：先放伪代码，指着说三件事：SEARCH 是一次深度优先搜索；CHOICES 的三种情况里只有第三种会分支；CHECK 那一行被拒直接 return，因为同一个 job 更新的选法只会更强。

最容易被问的是"分支在哪儿"：for 循环一次把整个循环体做完才轮到下一个 p，而 SEARCH(i+1) 在循环体中间，要等下面所有层走完、退回来、把这条 JLD 拿掉，才轮到下一个 p。所以同一个 job 的两个选法从来不同时在 Ψ 里，两条分支都从同一个 Ψ 出发。按时间线说：

```
SEARCH(1)  j = C0（要求：A1 或更新），能选 B0、B1
           试 p = B0：加 (B0, C0)，CHECK 过，要求交给 B0        Ψ = {(B0,C0)}
    SEARCH(2)  j = B0（要求：A1 或更新），只能选 A1
               试 p = A1：加 (A1, B0)，CHECK 过                 Ψ = {(B0,C0), (A1,B0)}
        SEARCH(3)  j = B1（没有要求，不能比 B0 等的旧），只能选 A1
                   试 p = A1：已被 (A1, B0) 盖住，不用加
            SEARCH(4)  4 > 3，队伍走完：把 Ψ 拷贝进 OUT，回去    OUT = {第一组}
        回到 SEARCH(3)：没加东西，不用拿；没有别的 p，回去
    回到 SEARCH(2)：remove (A1, B0)；没有别的 p，回去            Ψ = {(B0,C0)}
回到 SEARCH(1)：remove (B0, C0)，B0 的要求还原                   Ψ = { }
           试 p = B1：加 (B1, C0)，CHECK 过，要求交给 B1        Ψ = {(B1,C0)}
    SEARCH(2)  j = B0（没有要求），只能选最旧的 A0
               试 p = A0：加 (A0, B0)，CHECK 过                 Ψ = {(B1,C0), (A0,B0)}
        SEARCH(3)  j = B1（要求：A1 或更新），只能选 A1
                   试 p = A1：加 (A1, B1)，CHECK 过             Ψ = {(B1,C0), (A0,B0), (A1,B1)}
            SEARCH(4)  4 > 3，队伍走完：把 Ψ 拷贝进 OUT，回去    OUT = {第一组, 第二组}
        回到 SEARCH(3)：remove (A1, B1)；没有别的 p，回去        Ψ = {(B1,C0), (A0,B0)}
    回到 SEARCH(2)：remove (A0, B0)；没有别的 p，回去            Ψ = {(B1,C0)}
回到 SEARCH(1)：remove (B1, C0)，B1 的要求还原                   Ψ = { }
           没有第三个 p，SEARCH(1) 回去，搜索结束。OUT 里两组，Ψ 空。
```

再放例子图：根是 C0 的要求。先试 B0：加 (B0, C0)，查一次；要求落到 B0 上，B0 能等 A0 或 A1，A0 不够新，取 A1；加 (A1, B0)，查一次；完成，这是极小集合 1。再试 B1：加 (B1, C0)，查一次，要求落到 B1 上。按顺序先轮到 B0，它没有要求但要读真数据，取最旧的 A0，加 (A0, B0)，查一次；再轮到 B1，够用的里最旧的是 A1，加 (A1, B1)，查一次；这是极小集合 2。最后一条是 9 月 28 日的问题"极小元里没有网络"的回答：构造本身确实只通过 Follows 看到传输时间，网络的影响全在检查里，而且只会删分支。

---

## 页 10 — CHECK: what happens when one JLD is added

Title: One question, two possible answers

Figure: `check_pseudocode.png`（`fig_check_pseudocode.py` 生成），和页 9 的伪代码同一个样子。

**What it does.** A table: earliest and latest start of every job and of every frame on every link, plus the known "y after x" relations. The new JLD is one more relation. Push times along all relations; on every link and CU list all orders that fit and keep what they share; carry queue orders along shared paths; repeat until nothing changes. A window with earliest > latest, or a link with no fitting order: "certainly not". Otherwise: "not rejected".

**Why it is built this way.**
- "Schedulable" needs a schedule, i.e. search. "Certainly not" needs one contradiction, i.e. deduction. The check only does the second; that is what keeps it cheap.
- Every constraint has the same shape, "y starts after x finishes": release, deadline, execution and transmission times, hop after hop, task and flow order, JLDs. Pushing earliest starts forward and latest starts backward gives the tightest windows they all imply, in polynomial time; an empty window is the contradiction. This already sees chained waiting, which pairwise Follows cannot.
- Windows do not see that a resource serves one thing at a time, and such conflicts are not visible two frames at a time (page 13). Rule 1 lists every order that fits on one link or CU and keeps only what holds in all of them. One resource at a time: cheap, and the reason it can miss (page 18).
- An order lives on one resource; pushing times never carries it to another link. FIFO is exactly cross-link: queue order is fixed on arrival and holds on every shared port. Rule 2 is the rule that carries orders: from arrival into the queue, along the path, and back (page 14).
- The three feed each other: tighter windows, fewer fitting orders, more known orders, tighter windows. So repeat until nothing changes; windows only shrink and orders only grow, so it stops. "Not rejected" is not "schedulable": the exact scheduler still runs.

讲法：先放伪代码，指着说输入、输出和三步：写进表推时间；规则一对每个资源、规则二对每对同 queue 的帧，轮到表不变；判决。规则一里"所有排得下的顺序"当黑盒讲，怎么算的在页 13。后面几页再展开。强调两点：它只会说"一定排不出"或"没发现问题"，"没发现问题"不等于"排得出"；每写进表里的东西都是任何可行 schedule 必须满足的，所以拒绝不会错。

---

## 页 11 — Running example

Title: Three flows, two queues, three shared hops

Figure: `tsn_walk_setup.png`

- f: A → B, frame 3 ms, queue 0. g: C → D, frame 1 ms, queue 0. h: E → F, frame 4 ms, queue 1.
- f and g share three switch ports in the same queue. h joins at SW2 in another queue.
- Periods 20, 10, 20. Hyperperiod 20. Frames f0, g0, g1, h0. One computing unit per task.
- Data-age bound 30 on every chain. JLDs needed: (A0, B0), (E0, F0), (C0, D0).

讲法：帧长不等、两个 queue、三跳，这三样都是老板关心的。每个任务一个 CU 是为了让例子里所有现象都来自网络。

---

## 页 12 — The check: timing table

Title: A timing table for jobs and frames

Figure: 主图用 `check_orders.png`（`fig_check_orders.py` 生成）的第一列：只画每条链路上哪些帧的先后已经定了、哪些还没定，不画时间条。`tsn_walk_t0.png`（时间条）放备用，被问到窗口具体是多少时再翻。

- For every job, and for every frame on every link of its route: an earliest start and a latest start.
- Filled from releases, deadlines, execution times and transmission times: a frame leaves after its producer job, goes hop by hop, and frames of one flow stay in order.
- Adding a JLD adds one relation: the consumer job starts after the frame has arrived. Earliest starts move later, latest starts move earlier.
- Earliest start after latest start somewhere: not schedulable.
- This is Becker's interval calculus with the frames added. It sees transmission times. It does not see contention or queues. That is what the two rules add.

讲法：图里每条横条是一个 job 或一帧在一条链路上可能占用的时间。这一页只说表是什么，不用逐个数讲。

---

## 页 13 — Rule 1

Title: Rule 1: all frames of a link together

Figure: `check_orders.png` 的第三列（加 (E0, F0) 之后，SW3>ECU4 上多出 h0 → g1）。`tsn_walk_last_hop.png` 那张三种排法的时间条放备用：规则一要说明"为什么只剩两种顺序"时才需要时间。

- For one link, take every frame that crosses it, whatever its flow or queue. Find every send order that fits: each frame starts between its earliest and its latest start.
- No order fits: not schedulable.
- Otherwise keep two things: for each frame, the earliest and latest start over the orders that fit; and every "x before y" that holds in all of them.
- The same for a computing unit and its jobs.
- Example, link SW3>ECU4 after (E0, F0) is added. f0 can start from 10 to 15, h0 from 10 to 14, g1 from 14 to 19, and f0 is ahead of g1. Two orders fit. In both, g1 is last and starts at 17.
- Any two of these three frames alone would let g1 start at 14.
- Exact for one link: any number of frames, any frame lengths, any number of queues.

讲法：指着图说三行：第一行排不下，后两行排得下，而且 g1 都是 17 才开始。然后说"只看两帧看不出来"，这就是为什么之前一次看两帧的规则不够。h0 在另一个 queue，但它占这条链路，所以必须放进来一起看。

---

## 页 14 — Rule 2

Title: Rule 2: a queue sends in the order of arrival

- For two frames of different flows in the same queue: the one that reaches the switch first is sent first, and the order is the same on every port the two frames share.
  - (a) If x certainly arrives first, x is ahead.
  - (b) An order found on one shared port holds on all of them, and for the arrival at the first switch.
  - (c) If both come over the same link, the order on that link is the order in the queue. (Prototype.)
- Frames in different queues have no such rule: the GCL is ours, any queue may be served first. They still share the link, which is Rule 1.
- Example: f0 reaches SW1 at 11 at the latest, g1 at 12 at the earliest. So f0 is ahead of g1 on all three ports, and f0 must have left the last hop before g1.
- Soundness: every time and every order written into the table holds in every schedule that realizes the JLDs. A rejection is final.

讲法：这是上周"GCL 选 queue、FIFO 选帧"变成的规则。例子里 f0 和 g1 的先后是在 SW1 入口定的，页 13 里它在 SW3 起了作用，这就是多跳。两条规则反复用到时间不再变为止。

---

## 页 15 — Example, bounds 30

Title: Three JLDs, none rejected, schedule found

Figures: `check_orders.png`（整张，前四列）讲检查的过程；`tsn_walk_schedule.png` 只在最后一条"exact scheduler 找到 schedule"时出现，它才是真正的 schedule。

- Before any JLD: f0 ahead of g1 (Rule 2).
- Add (A0, B0): nothing new.
- Add (E0, F0): on SW3>ECU4, g1 cannot start before 17 (Rule 1).
- Add (C0, D0): g0 ahead of f0 (Rule 1 on SW1>SW2, carried to all ports by Rule 2). Queue 0 is now g0, f0, g1.
- "Not rejected" is not "schedulable", so the exact scheduler runs on the same constraints. It finds a schedule.
- Checked independently: deadlines, no overlap on any CU or link, arrival order in every queue, the three JLDs. Data ages 19, 16, 8, 13, all below 30.

讲法：图里看最后一条链路：g0、h0、f0、g1，g1 正好 17 开始，和页 13 算的一样。

---

## 页 16 — Example, bound of C → D tightened to 20

Title: A fourth JLD that cannot be added on TSN

Figures: `check_orders.png` 的最后一列（红色，g1 被 f0 和 h0 排在前面，17 才能开始）；`tsn_walk_plain.png`（普通网络上的 schedule，对照用）。`tsn_walk_t5.png` 放备用。

- D1 now needs C1 (page 5). Fourth JLD: (C1, D1).
- Follows allows it: g1 can arrive at 15, D1 must start by 17.
- With the other three JLDs: on SW3>ECU4, g1 is sent after f0 and after h0. Both start at 10 at the earliest and take 3 + 4, so g1 starts at 17 and arrives at 18.
- D1 (deadline 20, runs 3) must start by 17. 18 > 17: rejected.
- Each of the four JLDs is the only choice for its job. So no DA-guaranteed set of JLDs is schedulable on this TSN platform. The exact solver agrees.
- On a plain network a schedule exists: g1 overtakes f0 at SW3.
- The earlier rule that tries the two orders of two same-queue frames reports nothing here. It never looks at h.

讲法：这一页是整场的例证。三点：一，单看 D1 和 C1 这一对是可以的，不行的是四条合在一起；二，不用 scheduler 就得出了"无解"；三，同样的四条在普通网络上有解，差别就是 FIFO。往回追原因：g1 晚是因为 f0 和 h0 都在它前面，h0 在前是 (E0, F0) 要求的，f0 在前是 FIFO。

---

## 页 17 — How strong is the check

Title: Evaluation of the check

- 7,321 random sets of JLDs. 3 to 12 flows, 1 to 3 queues, frame lengths 1 to 6, hyperperiod 60. Reference: an exact solver, run with and without the FIFO rule.
- 2,748 sets are not schedulable: 2,646 for lack of capacity on a link or a CU, 102 only because of FIFO.

| Check | rejected of 2,748 | of the 102 FIFO-only | false rejections |
|---|---|---|---|
| Two orders of two same-queue frames | 1,274 (46%) | | 0 |
| Rule 1 + Rule 2 (a), (b) | 2,722 (99.1%) | 84 | 0 |
| Rule 1 + Rule 2 (a), (b), (c), prototype | 2,739 (99.7%) | 101 | 0 |

- Capacity is the bulk. Rule 1 has to cover links and CUs: when tasks share computing units, links alone reject only 48% to 76%.
- FIFO is what makes TSN different, but it is the only cause in under 4% of the failures.
- The sets are drawn at random, not produced by the loop. This measures the check, not the whole method.

**Second experiment: chains and layered DAGs** (figure `eval_dag_table.png`, `fig_eval_dag_table.py` 生成，数据 `exp_tsn_merge_dag.jsonl`). The network is fixed: 4 ECUs and 3 switches in a line. An instance is one random draw of tasks, their mapping to ECUs, edges, frame lengths and queues; tasks have several edges, and an edge whose two tasks sit on one ECU is local. Half of the instances have one CU per ECU, half one CU per task (frames 1 to 6). JLDs drawn one at a time against the table, four ways (every consumer job, biased fresh or old; half of them; a quarter). Only platforms that are schedulable without JLDs are kept. Rejected = Rule 1 + Rule 2 (a)(b)(c).

| Application | instances | tasks | JLD sets | not schedulable | rejected | missed |
|---|---|---|---|---|---|---|
| chains 2 × 4 | 90 | 8 | 1,080 | 47 | 47 (100%) | 0 |
| chains 3 × 5 | 72 | 15 | 864 | 108 | 108 (100%) | 0 |
| chains 3 × 8 | 50 | 24 | 600 | 225 | 225 (100%) | 0 |
| chains 4 × 8 | 65 | 32 | 780 | 442 | 437 (98.9%) | 5 |
| DAG 3-4-3 | 87 | 10 | 1,044 | 193 | 192 (99.5%) | 1 |
| DAG 3-4-4-3 | 71 | 14 | 852 | 302 | 297 (98.3%) | 5 |
| DAG 4-5-5-4 | 59 | 18 | 708 | 349 | 343 (98.3%) | 6 |
| DAG 4-6-6-6-4 | 67 | 26 | 804 | 543 | 533 (98.2%) | 10 |
| DAG 5-7-7-7-5 | 74 | 31 | 888 | 571 | 559 (97.9%) | 12 |
| DAG 6-8-8-8-6 | 52 | 36 | 624 | 424 | 422 (99.5%) | 2 |
| **all** | 687 | | 8,244 | 3,204 | 3,163 (98.7%) | 41 |

- Only because of FIFO: 46 sets, 41 rejected (36 without Rule 2(c)). Rule 1 + Rule 2(a)(b) alone: 3,157 (98.5%). False rejections: 0.
- The rejection rate does not fall with size. Sparse JLD sets are harder: 99.5% for a JLD on every consumer job biased to the freshest, 97.3% to 97.6% when half or a quarter of the jobs have one.
- Of the 41 missed, one level of trying rejects 26; 15 ran out of their 60 s.
- Time per set, check vs CP-SAT: median 0.04 s vs 0.15 s, the check is faster on 74% of the sets; but mean 3.2 s vs 0.25 s, the slowest 1% of the sets take 57% of the check's time (large DAGs with one CU per ECU). CP-SAT never needed more than a few seconds here, so the check has not saved time at this scale.

讲法：主动说最后一条，免得被问。第三行是原型的数，主代码里还没有。"FIFO 不到 4%"要老实讲：TSN 的不同点确实在 FIFO，但数量上的主要困难是资源挤不下，旧的构造对两者都看不见。

---

## 页 18 — Limits

Title: What the check cannot see

- The check only rejects. A set that is not rejected still goes to the exact scheduler.
- It looks at one link or one CU at a time. Links tell each other the times of each frame and the orders inside a queue, nothing more.
- A time range mixes all the orders that fit on a link: the earliest time of one frame and the earliest time of another may come from two different orders. The next link cannot tell.
- Example of a miss: four frames over two links. Seven orders fit on the first link, nine on the second, and no combination of the two gives a schedule.
- Such a set reaches the exact scheduler, which finds no schedule. The price is time, not correctness.
- Exact answers need search: deciding whether a set can be scheduled is NP-hard.

讲法：为什么会漏，按这条线讲。检查一条链路时，只要有一种排法放得下，这条链路就算过。它有很多种排法，不能把哪一种当真，所以告诉别的链路的只有所有排法里都成立的事：每帧的时间范围，和所有排法共有的先后。时间范围是把所有排法叠在一起得到的，两帧的"最早"可能来自两种不同的排法。下一条链路只拿到范围，可能同时用了这两个"最早"，自己觉得放得下，可前一条链路没有哪一种排法能同时给出这两个时刻。例子里：L4 的排法让 u 在 4 开始、x 在 6 开始；u 4 到 L4 要求它在 L3 上是 2–4，x 6 到 L4 要求它在 L3 上 1–5 或 2–6，两个在 L3 上撞。所以漏掉的都是这一种：每条链路自己有办法，但这些办法配不上。

如果被问"为什么不做成精确的"：要发现配不上，就得先选定一条链路的一种排法，带着具体时刻去看下一条，不行再换，那就是搜索（例子里是 7 × 9 = 63 种组合）。检查的作用是在搜索之前尽量多剪。漏的方向是安全的：说"不行"的一定不行，漏掉的由最后的精确求解判掉。实验里 3,204 组排不出的漏了 41 组；"试一层"能再拦下其中 26 组。

---

## 页 19 — Status and next steps

Title: Status

- Done: the check; the loop end to end on chains of two tasks; the evaluation of the check.
- Not done yet.
  - The loop for chains of three or more tasks and for DAGs: handing the requirement down and retrying after a rejection, on top of the check.
  - How many minimal DA-guaranteed sets there are in practice. Worst case exponential in the chain length.
  - Rule 2 (c) in the main code.
  - Chains and layered DAGs up to 36 tasks: experiment running.
- Open decisions.
  - Data age up to the finish of the sink job, or of the next sink job.
  - One hyperperiod from a synchronous start, or the periodic steady state.
- Next: the complete loop on chains and DAGs, compared with a single exact solver for the whole problem: number of sets examined, number rejected by the check, calls to the exact scheduler.

讲法：把"没做完"的说在前面。下一步的实验才是回答"候选数减少了多少"的那个。

---

## 可能被问的问题

- **这和 Becker 有什么不同？** 表和 Follows 是他的，加了帧。不同在三处：远程边的 JLD 要靠网络把帧送到，他的平台没有网络；他不问选出来的 JLD 排不排得出；他只给一组解，失败了不能说明无解。
- **为什么不直接用一个求解器解整个问题？** 可以，实验里的参照就是这样做的。但那样 data age 的约束取决于 schedule 决定谁读谁，求解器要同时定读取关系和时间。先定 JLD 再排，latency 不用在 schedule 上检查，而且得到的保证不依赖具体的时间表。完整流程和单个求解器的对比还没做。
- **检查拒掉的会不会其实排得出？** 不会。写进表里的每个时间和每个先后，在所有实现这组 JLD 的 schedule 里都成立。7,321 组里错杀是 0。正式的证明还没写完。
- **FIFO 只占不到 4%，那 TSN 还重要吗？** 重要在于它改变了答案：页 16 的例子在普通网络上有解，在 TSN 上无解。数量上少，是因为随机生成的 JLD 组大多先被容量卡住。
- **多个 queue 是怎么处理的？** 一条链路上所有 queue 的帧一起看（规则一）；同一个 queue 里才有先后限制（规则二）。因为 GCL 由我们定，不同 queue 之间谁先发是自由的。
- **帧长、PCP 能不能改？** 都是输入，不改。
