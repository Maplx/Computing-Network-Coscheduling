# experiment cload

x = core_util; n per point = 20; budget 60.0 s

| x | ours ok% (any%) / median t ok [s] / mean t all [s] | ours_table ok% (any%) / median t ok [s] / mean t all [s] | becker ok% (any%) / median t ok [s] / mean t all [s] | verucchi ok% (any%) / median t ok [s] / mean t all [s] | mclean ok% (any%) / median t ok [s] / mean t all [s] | mclean_iso ok% (any%) / median t ok [s] / mean t all [s] | direct ok% (any%) / median t ok [s] / mean t all [s] | any method |
|---|---|---|---|---|---|---|---|---|
| (0.1, 0.2) | 70 (70) / 0.8 / 13.2 | 70 (70) / 0.2 / 12.3 | 15 (15) / 0.1 / 0.1 | 40 (65) / 60.0 / 60.0 | 10 (15) / 3.1 / 51.4 | 15 (15) / 2.7 / 51.7 | 70 (70) / 20.0 / 15.4 | 17/20 |
| (0.2, 0.4) | 75 (75) / 0.2 / 3.6 | 75 (75) / 0.1 / 12.2 | 10 (10) / 0.2 / 0.1 | 50 (60) / 60.0 / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 75 (75) / 20.0 / 15.6 | 17/20 |
| (0.4, 0.6) | 55 (55) / 0.3 / 0.8 | 55 (55) / 0.2 / 22.9 | 15 (15) / 0.2 / 0.1 | 25 (30) / 60.0 / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 55 (55) / 20.0 / 8.6 | 11/20 |

instance statistics (mean over instances): flows, locals, frames/hp, max link load, max core load, chain lengths
- core_util=(0.1, 0.2): flows 6.9, locals 5.0, frames/hp 34, max link load 17.7 %, max core load 18.4 %, chain len 4.5, remote edges/chain 2.0
- core_util=(0.2, 0.4): flows 7.5, locals 4.6, frames/hp 34, max link load 17.4 %, max core load 37.9 %, chain len 4.5, remote edges/chain 2.1
- core_util=(0.4, 0.6): flows 7.9, locals 4.8, frames/hp 37, max link load 16.1 %, max core load 57.2 %, chain len 4.8, remote edges/chain 2.3

failure reasons (method's output not accepted), counts:
- ours: 14 x no set survives the check
- ours: 4 x budget exhausted during generation
- ours: 1 x set 8
- ours: 1 x no DA-guaranteed JLD set
- ours_table: 3 x budget exhausted during generation
- ours_table: 2 x no set survives the check
- ours_table: 1 x no DA-guaranteed JLD set
- ours_table: 1 x set 1041
- ours_table: 1 x set 1019
- ours_table: 1 x set 182
- ours_table: 1 x set 229
- ours_table: 1 x set 678
- becker: 45 x Becker
- becker: 7 x Becker's JLD set
- verucchi: 7 x selected DAG's list schedule fails the referee: frames not delivered within one hyperperio
- verucchi: 1 x no schedulable in-bound candidate among 7439 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 10730 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 6327 seen (budget 60
- verucchi: 1 x selected DAG's list schedule fails the referee: chain E3: data age 148846 > L 113624
- verucchi: 1 x no schedulable in-bound candidate among 35375 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 48045 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 11178 seen (budget 6
- mclean: 57 x SA found no solution satisfying its constraints within the b
- mclean: 1 x first valid SA solution fails the referee: frames not delivered within one hyperperiod aft
- mclean_iso: 57 x SA found no solution satisfying its constraints within the b
- direct: 11 x CP-SAT INFEASIBLE
- direct: 5 x chain E1
- direct: 2 x chain E4
- direct: 2 x chain E2
