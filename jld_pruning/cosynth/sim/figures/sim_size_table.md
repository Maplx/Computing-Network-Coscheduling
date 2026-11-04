# experiment size

x = n_tasks; n per point = 20; budget 60.0 s

| x | ours ok% (any%) / median t ok [s] / mean t all [s] | becker ok% (any%) / median t ok [s] / mean t all [s] | verucchi ok% (any%) / median t ok [s] / mean t all [s] | mclean ok% (any%) / median t ok [s] / mean t all [s] | any method |
|---|---|---|---|---|---|
| 8 | 95 (95) / 0.1 / 3.6 | 20 (20) / 0.1 / 0.1 | 70 (80) / 60.0 / 60.0 | 100 (100) / 0.0 / 0.1 | 20/20 |
| 12 | 90 (90) / 0.5 / 8.7 | 5 (5) / 0.9 / 0.1 | 75 (90) / 60.0 / 60.0 | 100 (100) / 0.0 / 0.0 | 20/20 |
| 16 | 70 (70) / 0.7 / 23.5 | 5 (5) / 0.3 / 0.2 | 20 (45) / 60.0 / 60.0 | 95 (100) / 0.0 / 0.2 | 20/20 |
| 24 | 10 (10) / 31.0 / 70.2 | 0 (0) / nan / 0.1 | 0 (5) / nan / 60.0 | 90 (100) / 0.0 / 0.2 | 20/20 |
| 32 | 10 (10) / 24.8 / 198.0 | 0 (0) / nan / 0.2 | 0 (0) / nan / 60.0 | 90 (95) / 0.6 / 4.1 | 19/20 |

instance statistics (mean over instances): flows, locals, frames/hp, max link load, max core load, chain lengths
- n_tasks=8: flows 5.8, locals 3.0, frames/hp 27, max link load 0.7 %, max core load 10.4 %, chain len 4.9, remote edges/chain 2.6
- n_tasks=12: flows 8.0, locals 4.0, frames/hp 37, max link load 1.1 %, max core load 12.7 %, chain len 4.4, remote edges/chain 2.2
- n_tasks=16: flows 11.4, locals 4.6, frames/hp 50, max link load 1.5 %, max core load 17.4 %, chain len 4.6, remote edges/chain 2.6
- n_tasks=24: flows 17.6, locals 9.8, frames/hp 76, max link load 1.7 %, max core load 19.7 %, chain len 4.7, remote edges/chain 2.3
- n_tasks=32: flows 23.1, locals 10.6, frames/hp 101, max link load 2.1 %, max core load 24.0 %, chain len 4.5, remote edges/chain 2.4

failure reasons (method's output not accepted), counts:
- ours: 45 x budget exhausted during generation
- becker: 93 x Becker
- becker: 1 x Becker's JLD set
- verucchi: 7 x selected DAG's list schedule fails the referee: frames not delivered within one hyperperio
- verucchi: 1 x no schedulable in-bound candidate among 4321 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 4216 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 5802 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 3464 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 5163 seen (budget 60
- verucchi: 1 x selected DAG's list schedule fails the referee: chain E4: data age 120250 > L 80000
- verucchi: 1 x no schedulable in-bound candidate among 4866 seen (budget 60
- mclean: 3 x first valid SA solution fails the referee: frames not delivered within one hyperperiod aft
- mclean: 1 x SA found no solution satisfying its constraints within the b
- mclean: 1 x first valid SA solution fails the referee: chain E4: data age 141102 > L 130000
