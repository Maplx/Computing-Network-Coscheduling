# experiment dyn: the method's own solution executed WITHOUT its timetable

(work-conserving non-preemptive EDF per core, execution time U(0.5, 1) x WCET, ungated priority ports;
a JLD set is enforced as precedence; 5 draws per solved instance)

| method | solved instances | sink jobs over L | runs without any violation or miss | deadline misses per run |
|---|---|---|---|---|
| Ours | 13 | 0/9170 (0.0 %) | 40/65 | 7.4 |
| Ours, table pruning only (Generate + CP-SAT) | 12 | 0/8610 (0.0 %) | 40/60 | 5.9 |
| Becker'16 (+ network tasks, our CP-SAT) | 4 | 0/2415 (0.0 %) | 15/20 | 2.1 |
| Verucchi'20 (+ hop tasks, his list scheduler) | 7 | 221/5180 (4.3 %) | 16/35 | 1.6 |
| Direct CP-SAT timetable, no JLDs | 13 | 604/10360 (5.8 %) | 31/65 | 1.2 |
