# experiment ucore2: n per point = 40, budget 120.0 s, alpha = 1.5, n_tasks = 16, n_chains = 6, same seeds at every point

| target | realised load | Ours ok% / median t ok [s] | Becker'16 ok% / median t ok [s] | Verucchi'20 ok% / median t ok [s] | McLean'22 (+frame isolation) ok% / median t ok [s] | any method |
|---|---|---|---|---|---|---|
| 0.1 | 10.2 % | 75 / 4.0 | 45 / 2.1 | 18 / 120.1 | 55 / 0.7 | 38/40 |
| 0.2 | 20.1 % | 75 / 6.9 | 45 / 1.8 | 18 / 120.1 | 45 / 1.4 | 37/40 |
| 0.3 | 30.2 % | 55 / 4.3 | 28 / 1.7 | 10 / 120.0 | 12 / 3.7 | 24/40 |
| 0.4 | 40.2 % | 40 / 2.7 | 10 / 1.6 | 2 / 120.1 | 2 / 5.3 | 17/40 |
| 0.5 | 50.1 % | 15 / 5.6 | 2 / 4.1 | 0 / nan | 0 / nan | 6/40 |
| 0.6 | 60.1 % | 0 / nan | 2 / 0.8 | 0 / nan | 0 / nan | 1/40 |
| 0.7 | 70.1 % | 0 / nan | 0 / nan | 0 / nan | 0 / nan | 0/40 |
| 0.8 | 80.2 % | 0 / nan | 0 / nan | 0 / nan | 0 / nan | 0/40 |

# experiment ulink2: n per point = 40, budget 120.0 s, alpha = 1.5, n_tasks = 16, n_chains = 6, same seeds at every point

| target | realised load | Ours ok% / median t ok [s] | Becker'16 ok% / median t ok [s] | Verucchi'20 ok% / median t ok [s] | McLean'22 (+frame isolation) ok% / median t ok [s] | any method |
|---|---|---|---|---|---|---|
| 0.1 | 9.4 % | 28 / 4.7 | 30 / 1.3 | 8 / 120.0 | 20 / 1.7 | 25/40 |
| 0.2 | 18.8 % | 45 / 6.1 | 28 / 1.6 | 15 / 120.1 | 18 / 3.1 | 24/40 |
| 0.3 | 28.0 % | 32 / 7.6 | 28 / 1.3 | 8 / 120.0 | 12 / 3.4 | 22/40 |
| 0.4 | 36.5 % | 40 / 6.2 | 12 / 5.4 | 2 / 120.0 | 8 / 2.7 | 19/40 |
| 0.5 | 43.9 % | 20 / 14.0 | 10 / 2.2 | 2 / 120.1 | 5 / 3.2 | 12/40 |
| 0.6 | 50.3 % | 10 / 0.9 | 5 / 6.9 | 0 / nan | 0 / nan | 6/40 |
| 0.8 | 60.9 % | 0 / nan | 0 / nan | 0 / nan | 0 / nan | 0/40 |
| 1.0 | 69.0 % | 0 / nan | 0 / nan | 0 / nan | 0 / nan | 0/40 |

