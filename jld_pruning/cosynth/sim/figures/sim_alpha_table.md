# experiment alpha

x = alpha; n per point = 20; budget 60.0 s

| x | ours ok% (any%) / median t ok [s] / mean t all [s] | becker ok% (any%) / median t ok [s] / mean t all [s] | verucchi ok% (any%) / median t ok [s] / mean t all [s] | mclean ok% (any%) / median t ok [s] / mean t all [s] | any method |
|---|---|---|---|---|---|
| 2.0 | 100 (100) / 0.4 / 2.2 | 30 (30) / 0.3 / 0.1 | 75 (100) / 60.0 / 60.1 | 50 (50) / 4.1 / 32.4 | 20/20 |
| 1.5 | 100 (100) / 0.8 / 2.6 | 10 (10) / 0.2 / 0.1 | 85 (100) / 60.0 / 60.0 | 50 (50) / 3.9 / 32.3 | 20/20 |
| 1.2 | 95 (95) / 0.7 / 4.1 | 0 (0) / nan / 0.1 | 65 (85) / 60.0 / 60.0 | 35 (45) / 6.3 / 32.6 | 20/20 |
| 1.0 | 95 (95) / 0.8 / 4.2 | 5 (5) / 0.2 / 0.1 | 55 (70) / 60.0 / 60.0 | 30 (40) / 3.4 / 35.1 | 19/20 |
| 0.9 | 75 (75) / 1.1 / 7.0 | 0 (0) / nan / 0.1 | 20 (30) / 60.0 / 60.0 | 30 (35) / 3.9 / 35.2 | 17/20 |
| 0.8 | 45 (45) / 0.8 / 17.7 | 5 (5) / 0.4 / 0.1 | 5 (20) / 60.0 / 60.0 | 15 (20) / 6.1 / 42.9 | 11/20 |
| 0.7 | 25 (25) / 2.5 / 14.9 | 0 (0) / nan / 0.1 | 0 (5) / nan / 60.0 | 10 (15) / 4.5 / 46.1 | 7/20 |
| 0.6 | 10 (10) / 1.9 / 13.7 | 0 (0) / nan / 0.1 | 0 (5) / nan / 60.0 | 5 (5) / 9.2 / 54.6 | 3/20 |
| 0.5 | 5 (5) / 1.1 / 4.2 | 0 (0) / nan / 0.1 | 0 (0) / nan / 60.0 | 0 (0) / nan / 57.2 | 1/20 |

instance statistics (mean over instances): flows, locals, frames/hp, max link load, max core load, chain lengths
- alpha=2.0: flows 9.2, locals 3.7, frames/hp 45, max link load 1.0 %, max core load 11.7 %, chain len 4.7, remote edges/chain 2.6
- alpha=1.5: flows 9.2, locals 3.7, frames/hp 45, max link load 1.0 %, max core load 11.7 %, chain len 4.7, remote edges/chain 2.6
- alpha=1.2: flows 9.2, locals 3.7, frames/hp 45, max link load 1.0 %, max core load 11.7 %, chain len 4.7, remote edges/chain 2.6
- alpha=1.0: flows 9.2, locals 3.7, frames/hp 45, max link load 1.0 %, max core load 11.7 %, chain len 4.7, remote edges/chain 2.6
- alpha=0.9: flows 9.2, locals 3.7, frames/hp 45, max link load 1.0 %, max core load 11.7 %, chain len 4.7, remote edges/chain 2.6
- alpha=0.8: flows 9.2, locals 3.7, frames/hp 45, max link load 1.0 %, max core load 11.7 %, chain len 4.7, remote edges/chain 2.6
- alpha=0.7: flows 9.2, locals 3.7, frames/hp 45, max link load 1.0 %, max core load 11.7 %, chain len 4.7, remote edges/chain 2.6
- alpha=0.6: flows 9.2, locals 3.7, frames/hp 45, max link load 1.0 %, max core load 11.7 %, chain len 4.7, remote edges/chain 2.6
- alpha=0.5: flows 9.2, locals 3.7, frames/hp 45, max link load 1.0 %, max core load 11.7 %, chain len 4.7, remote edges/chain 2.6

failure reasons (method's output not accepted), counts:
- ours: 45 x no DA-guaranteed JLD set
- ours: 16 x budget exhausted during generation
- ours: 9 x no set survives the check
- becker: 170 x Becker
- verucchi: 16 x selected DAG's list schedule fails the referee: frames not delivered within one hyperperio
- verucchi: 2 x no schedulable in-bound candidate among 10396 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 9388 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 7358 seen (budget 60
- verucchi: 1 x no schedulable in-bound candidate among 12286 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 10814 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 10385 seen (budget 6
- verucchi: 1 x no schedulable in-bound candidate among 10957 seen (budget 6
- mclean: 118 x SA found no solution satisfying its constraints within the b
- mclean: 1 x first valid SA solution fails the referee: chain E3: data age 98939 > L 96000
- mclean: 1 x first valid SA solution fails the referee: chain E3: data age 98589 > L 84000
- mclean: 1 x first valid SA solution fails the referee: chain E1: data age 97388 > L 96000
- mclean: 1 x first valid SA solution fails the referee: chain E3: data age 98939 > L 80000
- mclean: 1 x first valid SA solution fails the referee: chain E3: data age 98589 > L 70000
- mclean: 1 x first valid SA solution fails the referee: chain E1: data age 97388 > L 80000
- mclean: 1 x first valid SA solution fails the referee: chain E3: data age 106502 > L 72000
