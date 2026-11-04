# experiment hops

x = n_sw; n per point = 20; budget 60.0 s

| x | ours ok% (any%) / median t ok [s] / mean t all [s] | becker ok% (any%) / median t ok [s] / mean t all [s] | verucchi ok% (any%) / median t ok [s] / mean t all [s] | mclean ok% (any%) / median t ok [s] / mean t all [s] | any method |
|---|---|---|---|---|---|
| 2 | 85 (85) / 0.4 / 13.1 | 10 (10) / 0.2 / 0.1 | 50 (80) / 60.0 / 60.0 | 100 (100) / 0.0 / 0.1 | 20/20 |
| 4 | 90 (90) / 0.4 / 8.7 | 5 (5) / 0.8 / 0.2 | 75 (90) / 60.0 / 60.0 | 100 (100) / 0.0 / 0.0 | 20/20 |
| 8 | 90 (90) / 0.5 / 7.7 | 30 (30) / 0.4 / 0.2 | 75 (85) / 60.0 / 60.0 | 95 (100) / 0.0 / 0.0 | 20/20 |

instance statistics (mean over instances): flows, locals, frames/hp, max link load, max core load, chain lengths
- n_sw=2: flows 8.9, locals 4.2, frames/hp 40, max link load 0.9 %, max core load 13.0 %, chain len 4.7, remote edges/chain 2.5
- n_sw=4: flows 8.0, locals 4.0, frames/hp 37, max link load 1.1 %, max core load 12.7 %, chain len 4.4, remote edges/chain 2.2
- n_sw=8: flows 8.2, locals 3.9, frames/hp 36, max link load 1.0 %, max core load 14.3 %, chain len 4.6, remote edges/chain 2.4

failure reasons (method's output not accepted), counts:
- ours: 7 x budget exhausted during generation
- becker: 50 x Becker
- becker: 1 x Becker's JLD set
- verucchi: 9 x selected DAG's list schedule fails the referee: frames not delivered within one hyperperio
- verucchi: 1 x no schedulable in-bound candidate among 28523 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 32109 seen (budget 6
- verucchi: 1 x selected DAG's list schedule fails the referee: chain E1: data age 81050 > L 70000
- verucchi: 1 x no schedulable in-bound candidate among 15609 seen (budget 6
- verucchi: 1 x selected DAG's list schedule fails the referee: chain E1: data age 191550 > L 160000
- verucchi: 1 x no schedulable in-bound candidate among 35853 seen (budget 6
- verucchi: 1 x selected DAG's list schedule fails the referee: chain E4: data age 120250 > L 80000
- mclean: 1 x first valid SA solution fails the referee: frames not delivered within one hyperperiod aft
