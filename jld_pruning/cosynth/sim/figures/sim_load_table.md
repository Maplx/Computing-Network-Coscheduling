# experiment load

x = frame_mult; n per point = 20; budget 60.0 s

| x | ours ok% (any%) / median t ok [s] / mean t all [s] | becker ok% (any%) / median t ok [s] / mean t all [s] | verucchi ok% (any%) / median t ok [s] / mean t all [s] | mclean ok% (any%) / median t ok [s] / mean t all [s] | any method |
|---|---|---|---|---|---|
| 1 | 70 (70) / 4.6 / 25.0 | 0 (0) / nan / 0.1 | 35 (60) / 60.0 / 60.0 | 100 (100) / 0.0 / 0.2 | 20/20 |
| 4 | 70 (70) / 3.1 / 23.4 | 10 (10) / 0.3 / 0.1 | 15 (30) / 60.0 / 60.0 | 85 (100) / 0.1 / 0.3 | 20/20 |
| 16 | 65 (65) / 0.7 / 24.5 | 5 (5) / 0.3 / 0.1 | 20 (30) / 60.0 / 60.0 | 75 (85) / 0.1 / 12.9 | 17/20 |
| 32 | 50 (50) / 9.2 / 24.3 | 5 (5) / 0.3 / 0.1 | 10 (15) / 60.0 / 60.0 | 30 (35) / 0.8 / 36.4 | 12/20 |

instance statistics (mean over instances): flows, locals, frames/hp, max link load, max core load, chain lengths
- frame_mult=1: flows 10.9, locals 5.0, frames/hp 50, max link load 1.2 %, max core load 16.1 %, chain len 4.5, remote edges/chain 2.4
- frame_mult=4: flows 11.2, locals 5.7, frames/hp 52, max link load 4.8 %, max core load 15.5 %, chain len 4.7, remote edges/chain 2.4
- frame_mult=16: flows 11.4, locals 4.6, frames/hp 50, max link load 23.4 %, max core load 17.4 %, chain len 4.6, remote edges/chain 2.6
- frame_mult=32: flows 11.0, locals 5.2, frames/hp 50, max link load 32.0 %, max core load 14.9 %, chain len 4.6, remote edges/chain 2.4

failure reasons (method's output not accepted), counts:
- ours: 21 x budget exhausted during generation
- ours: 7 x instance infeasible
- ours: 1 x no set survives the check
- becker: 76 x Becker
- verucchi: 10 x selected DAG's list schedule fails the referee: frames not delivered within one hyperperio
- verucchi: 2 x no schedulable in-bound candidate among 8680 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 5762 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 8811 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 9671 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 16966 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 10393 seen (budget 6
- verucchi: 1 x selected DAG's list schedule fails the referee: chain E5: data age 91650 > L 70000
- mclean: 15 x SA found no solution satisfying its constraints within the b
- mclean: 7 x first valid SA solution fails the referee: frames not delivered within one hyperperiod aft
