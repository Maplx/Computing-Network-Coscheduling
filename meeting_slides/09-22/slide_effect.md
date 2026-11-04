# Slide — What the minimal safe JLD$_G$ buy us (numbers)

Figure for the slide: `fig_antichain_scale_table.png` (scale table only, DAG 1-3-1 dropped, no parentheticals; use this).
Older combined table: `fig_antichain_effect_table.png`.
Backup figures: `fig_antichain_effect_exact.png` (small instances, every JLD$_G$ enumerated) and
`fig_antichain_effect_scale.png` (the main-experiment chains, N = 5..8).
Source: `jld_pruning/cosynth/exp_antichain.py` + `plots_antichain_effect.py`, strict freshness
(register tie keeps the new value), one hyperperiod from t = 0, all-local, W = 1 / W = T/4.

## Slide text

Title: The effect: from all JLD$_G$ to the few that need a schedulability check

Left figure (small instances, brute force possible, 252 instances):
- all JLD$_G$: 525,504 in total → latency-safe: 64,684 (12 %) → minimal safe: 390 (0.07 %)
- per instance the median number of minimal safe JLD$_G$ is 1, the maximum 28
- 68 of 252 instances have no latency-safe JLD$_G$ at all: the construction reports that in milliseconds
- brute force and construction agree on every instance (504 comparisons, 0 mismatches)

Right figure (main-experiment single chains, N = 5..8, 10 chains per N):
- all JLD$_G$: 10^5 – 10^12 per chain (DP count; never listed)
- minimal safe JLD$_G$: median 1 – 104, maximum 1,434; construction time ≤ 1.2 s
- every chain has a latency-safe JLD$_G$; the candidates visited ≈ minimal safe (no wasted work)

DAGs (layered, 5–12 tasks, 3–15 chains, up to 151 jobs):
- raw 10^9 – 10^52; minimal safe 22 – 6·10^9, factored into edge-disjoint components (e.g. 3125 × 100 × 19683)
- coupled DAGs with ≥ 10 tasks hit the 50,000-candidate cap (30–50 s): open engineering item

Take-away: schedulability (CU + fixed GCL) only has to be tested on the red squares; everything
above them is safe by monotonicity, everything else is unsafe.

## Tables (paste if a table is preferred over the figure)

| N | chains | raw JLD$_G$ (geo-mean) | minimal safe (median / max) | chains with a safe JLD$_G$ | max time |
|---|---|---|---|---|---|
| 5 | 10 | 1e4.8 | 4 / 80 | 10/10 | 0.1 s |
| 6 | 10 | 1e4.1 | 1 / 97 | 10/10 | 0.1 s |
| 7 | 10 | 1e5.6 | 1 / 1328 | 10/10 | 1.2 s |
| 8 | 10 | 1e7.5 | 104 / 1434 | 10/10 | 0.8 s |

| DAG layers | tasks | chains | jobs | raw JLD$_G$ | components | minimal safe per component | minimal safe total | time |
|---|---|---|---|---|---|---|---|---|
| (1, 3, 1) | 5 | 3 | 32 | 1e8.9 | 3 | [4, 16, 16] | 1.02e+03 | 0.0 s |
| (1, 3, 1) | 5 | 3 | 79 | 1e25.0 | 3 | [3125, 100, 19683] | 6.15e+09 | 3.9 s |
| (1, 3, 1) | 5 | 3 | 35 | 1e12.6 | 3 | [32, 16, 6] | 3.07e+03 | 0.0 s |
| (2, 2, 2) | 6 | 4 | 41 | 1e11.4 | 2 | [19, 72] | 1.37e+03 | 0.2 s |
| (2, 2, 2) | 6 | 3 | 89 | 1e15.0 | 2 | [100, 1] | 100 | 0.0 s |
| (2, 2, 2) | 6 | 4 | 109 | 1e28.0 | 2 | [200, 16] | 3.2e+03 | 0.2 s |
| (2, 3, 3, 2) | 10 | 7 | 131 | 1e35.4 | 1 | [5896] | 5.9e+03 (truncated) | 33.6 s |
| (2, 3, 3, 2) | 10 | 6 | 98 | 1e30.6 | 1 | [176] | 176 (truncated) | 24.2 s |
| (2, 3, 3, 2) | 10 | 6 | 81 | 1e18.6 | 1 | [256] | 256 | 0.2 s |
| (3, 3, 3, 3) | 12 | 15 | 116 | 1e44.0 | 1 | [296] | 296 (truncated) | 42.5 s |
| (3, 3, 3, 3) | 12 | 15 | 151 | 1e52.3 | 1 | [22] | 22 (truncated) | 52.3 s |
| (3, 3, 3, 3) | 12 | 14 | 131 | 1e42.2 | 2 | [13, 54] | 702 (truncated) | 50.5 s |

"truncated" = the construction stopped at 50,000 candidates; the minimal count shown is a lower bound.

## 讲法

左图：每个实例一列，黑点是全部 JLD$_G$，绿点是 latency-safe 的，红方块是 minimal safe 的。红方块基本都是 1 到几个，绿点到红点又掉一到两个数量级。68 个实例根本没有 safe 的，算法毫秒级就报出来。504 次和暴力枚举比对全部一致。

右图：主实验的链，黑点是 raw（10^5 到 10^12，只是 DP 数出来的，从没列过），红方块是构造出来的 minimal safe，大多数是 1 到几百，最多 1434，最长 1.2 秒。橙三角是算法访问的候选数，和红方块几乎重合，说明没有白干。

结论一句话：schedulability 只需要在红方块上检查。
