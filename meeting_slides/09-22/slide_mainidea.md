# Slide (new, goes right after "The problem") — Main idea

Figure: `slide_mainidea.png` (left = all JLD$_G$ ⊃ latency-safe, right = the property we want; no minimal-safe yet).

## Slide text

Title: Main idea: try to schedule a few JLD$_G$, not every safe one

- A latency-safe JLD$_G$ guarantees the latency bound under every deadline-feasible schedule
  → once it has a schedule (compute on CUs + frames in the fixed GCL), we are done
- But finding a schedule is the expensive step, and there can be thousands to millions of safe JLD$_G$
  → trying them one by one is the cost we want to avoid
- What we want: a small subset R of the safe JLD$_G$ such that
  **if any safe JLD$_G$ is schedulable, then some member of R is schedulable**
  - one member of R schedulable → done
  - all of R unschedulable → no safe JLD$_G$ is schedulable, without trying the rest
- This talk: such an R exists, it is small, and it can be constructed directly without listing any other JLD$_G$

## Speaker note（中文）

这一页是整个 talk 的主线，先把目的说清楚。latency-safe 的 JLD$_G$ 的好处是：只要它排得出 schedule，latency 自动满足，不用再验。所以问题变成"找一个 safe 且能排 schedule 的 JLD$_G$"。

但排 schedule 是贵的那一步：每个 JLD$_G$ 都要在 CU 上排计算、在固定 GCL 里排帧，本质上是一个 CP 问题。而 safe 的 JLD$_G$ 可能有几千到几百万个，一个个试不现实。

所以我们真正要的不是"所有 safe 的"，而是 safe 里面一个小的子集 R，满足一条性质：只要 safe 里有任何一个能排，R 里就一定有一个能排。有了这条性质，只在 R 上试就够了：R 里有一个排出来，直接用；R 全排不出来，就证明了所有 safe 的都排不出，剩下的根本不用碰（一个 5 个任务的 DAG 就有 10^9 到 10^25 个 JLD_G，12 个任务 10^42 到 10^52）。

今天要讲的就是：这样的 R 存在，就是 minimal safe JLD$_G$，也就是 safe 里面 precedence 最旧的那些，直觉是越旧的 precedence 约束越松、越容易排；R 很小；而且 R 可以直接构造出来，不用列举其他任何 JLD$_G$。后面几页分别讲为什么（一个偏序和两个单调性）、怎么构造、和一个例子。
