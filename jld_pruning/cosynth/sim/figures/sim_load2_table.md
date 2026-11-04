# experiment load2

x = link_util; n per point = 20; budget 60.0 s

| x | ours ok% (any%) / median t ok [s] / mean t all [s] | ours_table ok% (any%) / median t ok [s] / mean t all [s] | becker ok% (any%) / median t ok [s] / mean t all [s] | verucchi ok% (any%) / median t ok [s] / mean t all [s] | mclean ok% (any%) / median t ok [s] / mean t all [s] | mclean_iso ok% (any%) / median t ok [s] / mean t all [s] | direct ok% (any%) / median t ok [s] / mean t all [s] | any method |
|---|---|---|---|---|---|---|---|---|
| 0.05 | 80 (80) / 0.3 / 9.5 | 80 (80) / 0.2 / 6.4 | 25 (25) / 0.1 / 0.1 | 70 (80) / 60.0 / 60.0 | 5 (10) / 0.8 / 54.4 | 5 (10) / 1.0 / 54.3 | 80 (80) / 20.1 / 18.6 | 18/20 |
| 0.2 | 80 (80) / 0.2 / 3.8 | 80 (80) / 0.1 / 9.2 | 10 (10) / 0.2 / 0.1 | 45 (55) / 60.0 / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 80 (80) / 20.1 / 18.2 | 18/20 |
| 0.4 | 45 (45) / 0.5 / 0.8 | 45 (45) / 0.3 / 24.2 | 5 (5) / 0.4 / 0.1 | 15 (20) / 60.0 / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 30 (30) / 12.7 / 7.7 | 9/20 |
| 0.6 | 30 (30) / 0.3 / 3.4 | 30 (30) / 0.1 / 36.5 | 5 (5) / 0.2 / 0.1 | 5 (5) / 60.0 / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 30 (30) / 20.0 / 5.7 | 6/20 |

instance statistics (mean over instances): flows, locals, frames/hp, max link load, max core load, chain lengths
- link_util=0.05: flows 6.9, locals 5.0, frames/hp 34, max link load 4.4 %, max core load 36.9 %, chain len 4.5, remote edges/chain 2.0
- link_util=0.2: flows 7.5, locals 4.5, frames/hp 33, max link load 18.4 %, max core load 37.8 %, chain len 4.4, remote edges/chain 2.1
- link_util=0.4: flows 7.3, locals 5.1, frames/hp 32, max link load 35.2 %, max core load 37.6 %, chain len 4.6, remote edges/chain 2.1
- link_util=0.6: flows 7.7, locals 6.0, frames/hp 29, max link load 50.5 %, max core load 37.1 %, chain len 4.8, remote edges/chain 2.0

failure reasons (method's output not accepted), counts:
- ours: 25 x no set survives the check
- ours: 4 x no DA-guaranteed JLD set
- ours: 4 x budget exhausted during generation
- ours_table: 4 x no DA-guaranteed JLD set
- ours_table: 3 x budget exhausted during generation
- ours_table: 1 x set 1413
- ours_table: 1 x set 1061
- ours_table: 1 x no set survives the check
- ours_table: 1 x set 117
- ours_table: 1 x set 1142
- ours_table: 1 x set 116
- becker: 64 x Becker
- becker: 6 x Becker's JLD set
- becker: 1 x Becker's JLD set scheduled, referee: chain E4: data age 48558 > L 43950
- verucchi: 5 x selected DAG's list schedule fails the referee: frames not delivered within one hyperperio
- verucchi: 2 x no schedulable in-bound candidate among 9077 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 17762 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 6655 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 7571 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 39579 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 6697 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 6463 seen (budget 60
- mclean: 78 x SA found no solution satisfying its constraints within the b
- mclean: 1 x first valid SA solution fails the referee: chain E3: data age 141166 > L 126644
- mclean_iso: 78 x SA found no solution satisfying its constraints within the b
- mclean_iso: 1 x first valid SA solution fails the referee: chain E3: data age 141166 > L 126644
- direct: 23 x CP-SAT INFEASIBLE
- direct: 6 x chain E1
- direct: 3 x chain E3
- direct: 2 x chain E2
- direct: 2 x chain E4
