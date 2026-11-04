# Slide 3 — The main result in one slide

Figure: `slide3_order.png` (right half of the slide; text on the left).

## Slide text

Title: The main result in one slide

- A JLD is one of three kinds:
  - **latency-safe**: the bound holds under every deadline-feasible schedule
  - **possible**: the bound holds under some schedule
  - **impossible**: no schedule meets it
- Order JLDs by freshness: g ≤ h if every read of h is at least as fresh
  - for every JLD_G: fresher precedences never increase the worst-case DA; staler precedences never break schedulability
  - hence latency-safe (worst-case DA < L) is upward closed
- **Minimal safe JLD**: safe, and making any one read one step staler breaks safety
- **Theorem**: if any safe JLD is schedulable, then some minimal safe JLD is schedulable
  → only the minimal safe JLDs need a schedulability check
- We construct all minimal safe JLDs directly, without enumerating JLDs

## 讲法

图从上往下讲：菱形是一个实例的全部 JLD，越往上读得越新。绿色是 safe 的，只会往上长；蓝色是能排出表的，只会往下长。红点是 safe 区的下边界，就是 minimal safe JLD。黄方块是随便一个 safe 且能排的 JLD，把它的读取往旧拧，绿色保持到红点为止，蓝色一路保持，所以红点也能排。结论：只查红点。
