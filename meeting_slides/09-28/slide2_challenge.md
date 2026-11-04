# 第 2 页 — The challenge

Text 页只说 high-level，不出现具体 job 记号。两张图各占一页，紧跟其后：
`challenge_1.png`（例 1：这一帧本身来不及），`challenge_2.png`（例 2：单条依赖来得及，串起来来不及）。

## Slide text

Title: The challenge: the network takes away the freedom that compute-only JLD generation relies on

- Compute platform: a dependency is realizable iff releases, deadlines and execution times allow it
- Network: the data is a frame that can only travel in the open gates of a fixed GCL
- A dependency holds only if the frame arrives before the consumer starts — the **transport guarantee**
- Compute-only generation ignores it: unrealizable JLD_G, void latency claims
- Two ways a dependency dies:
  1. the frame cannot arrive in time
  2. the producer is late because it waited for its own upstream frame
- ⇒ the network must be inside the generation, not a check afterwards

## 图页

- 图 1 标题：Example 1 — the frame itself cannot arrive in time
- 图 2 标题：Example 2 — the producer is late because it waited for its own upstream frame

## 讲法

纯计算平台上，一条依赖能不能实现只看 release、deadline 和执行时间：consumer 最多等到自己的 deadline，所以 JLD_G 由任务参数生成，
剩下的只由 latency 挑。网络上多了一个前提：数据是一帧，只能在别人定好的 gate 里一跳一跳送到，依赖成立要求这一帧在 consumer 开始前到。
纯计算方法不检查这个前提，生成的 JLD_G 可能根本实现不了，声称的 DA 也就无效：运行时 consumer 照常执行，读到的是旧数据。

例 1（图 1）：gate 相位让第二个 producer job 的帧 19 才到，consumer 最晚 15 开始，这条依赖不存在；纯计算方法却给出它并声称 DA 10，实际 19。
唯一能实现的依赖又不 safe，这个实例无解，纯计算方法不知道。

例 2（图 2）：三个任务两条远程边。单看每条依赖都来得及；串起来，中间的 job 要等上游的帧，晚了一拍，自己的帧错过那班 gate，
下一班到得太晚，sink 超 deadline。这种失败只有把整条链的最早时间表算一遍才看得见。

结论一句：网络必须进 JLD_G 的生成过程，不能事后检查。
