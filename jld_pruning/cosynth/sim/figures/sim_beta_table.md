# experiment beta

x = beta; n per point = 20; budget 60.0 s

| x | ours ok% (any%) / median t ok [s] / mean t all [s] | ours_table ok% (any%) / median t ok [s] / mean t all [s] | becker ok% (any%) / median t ok [s] / mean t all [s] | verucchi ok% (any%) / median t ok [s] / mean t all [s] | mclean ok% (any%) / median t ok [s] / mean t all [s] | mclean_iso ok% (any%) / median t ok [s] / mean t all [s] | direct ok% (any%) / median t ok [s] / mean t all [s] | any method |
|---|---|---|---|---|---|---|---|---|
| 3.0 | 95 (95) / 0.2 / 0.4 | 95 (95) / 0.1 / 1.6 | 75 (75) / 0.2 / 0.2 | 70 (80) / 60.0 / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 95 (95) / 20.0 / 17.2 | 19/20 |
| 2.0 | 85 (85) / 0.3 / 8.1 | 95 (95) / 0.1 / 5.0 | 10 (10) / 0.2 / 0.1 | 65 (80) / 60.0 / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 75 (75) / 20.0 / 17.0 | 19/20 |
| 1.5 | 65 (65) / 0.3 / 16.0 | 85 (85) / 0.3 / 8.9 | 5 (5) / 0.1 / 0.1 | 60 (65) / 60.0 / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 60 (60) / 20.1 / 17.1 | 18/20 |
| 1.25 | 25 (25) / 0.7 / 29.6 | 40 (40) / 1.6 / 19.8 | 0 (0) / nan / 0.1 | 15 (15) / 60.0 / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 15 (15) / 20.0 / 16.8 | 11/20 |
| 1.0 | 0 (0) / nan / 19.0 | 0 (0) / nan / 18.1 | 0 (0) / nan / 0.1 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 60.0 | 0 (0) / nan / 17.0 | 0/20 |

instance statistics (mean over instances): flows, locals, frames/hp, max link load, max core load, chain lengths
- beta=3.0: flows 7.5, locals 5.5, frames/hp 32, max link load 16.5 %, max core load 37.8 %, chain len 4.8, remote edges/chain 2.2
- beta=2.0: flows 7.5, locals 5.5, frames/hp 32, max link load 16.5 %, max core load 37.8 %, chain len 4.8, remote edges/chain 2.2
- beta=1.5: flows 7.5, locals 5.5, frames/hp 32, max link load 16.5 %, max core load 37.8 %, chain len 4.8, remote edges/chain 2.2
- beta=1.25: flows 7.5, locals 5.5, frames/hp 32, max link load 16.5 %, max core load 37.8 %, chain len 4.8, remote edges/chain 2.2
- beta=1.0: flows 7.5, locals 5.5, frames/hp 32, max link load 16.5 %, max core load 37.8 %, chain len 4.8, remote edges/chain 2.2

failure reasons (method's output not accepted), counts:
- ours: 22 x budget exhausted during generation
- ours: 17 x no set survives the check
- ours: 7 x no DA-guaranteed JLD set
- ours_table: 13 x no set survives the check
- ours_table: 12 x budget exhausted during generation
- ours_table: 7 x no DA-guaranteed JLD set
- ours_table: 1 x set 551
- ours_table: 1 x set 724
- ours_table: 1 x set 2388
- ours_table: 1 x set 44
- ours_table: 1 x set 1
- becker: 77 x Becker
- becker: 5 x Becker's JLD set
- verucchi: 6 x selected DAG's list schedule fails the referee: frames not delivered within one hyperperio
- verucchi: 2 x no schedulable in-bound candidate among 13033 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 21137 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 9418 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 13235 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 27563 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 12992 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 12012 seen (budget 6
- mclean: 100 x SA found no solution satisfying its constraints within the b
- mclean_iso: 100 x SA found no solution satisfying its constraints within the b
- direct: 24 x chain E1
- direct: 15 x chain E2
- direct: 5 x CP-SAT INFEASIBLE
- direct: 4 x chain E3
- direct: 3 x chain E4
