# experiment ucore2: n per point = 40, budget 120.0 s, alpha = 1.5, n_tasks = 16, n_chains = 6, same seeds at every point

| target | realised load | Ours ok% / median t ok [s] | Becker'16 ok% / median t ok [s] | Verucchi'20 ok% / median t ok [s] | McLean'22 ok% / median t ok [s] | any method |
|---|---|---|---|---|---|---|
| 0.1 | 10.2 % | 90 / 1.6 | 30 / 1.7 | 18 / 120.1 | 55 / 0.7 | 38/40 |
| 0.2 | 20.1 % | 92 / 1.8 | 22 / 1.4 | 18 / 120.1 | 45 / 1.4 | 39/40 |
| 0.3 | 30.2 % | 60 / 1.4 | 18 / 1.0 | 10 / 120.0 | 12 / 3.7 | 26/40 |
| 0.4 | 40.2 % | 42 / 1.3 | 8 / 0.9 | 2 / 120.1 | 2 / 5.3 | 17/40 |
| 0.5 | 50.1 % | 18 / 2.5 | 2 / 3.9 | 0 / nan | 0 / nan | 7/40 |
| 0.6 | 60.1 % | 2 / 19.3 | 0 / nan | 0 / nan | 0 / nan | 1/40 |
| 0.7 | 70.1 % | 0 / nan | 0 / nan | 0 / nan | 0 / nan | 0/40 |
| 0.8 | 80.2 % | 0 / nan | 0 / nan | 0 / nan | 0 / nan | 0/40 |

# experiment ulink2: n per point = 40, budget 120.0 s, alpha = 1.5, n_tasks = 16, n_chains = 6, same seeds at every point

| target | realised load | Ours ok% / median t ok [s] | Becker'16 ok% / median t ok [s] | Verucchi'20 ok% / median t ok [s] | McLean'22 ok% / median t ok [s] | any method |
|---|---|---|---|---|---|---|
| 0.1 | 9.4 % | 75 / 1.4 | 20 / 1.2 | 8 / 120.0 | 20 / 1.7 | 31/40 |
| 0.2 | 18.8 % | 68 / 1.8 | 15 / 1.2 | 15 / 120.1 | 18 / 3.1 | 28/40 |
| 0.3 | 28.0 % | 60 / 1.5 | 18 / 1.1 | 8 / 120.0 | 12 / 3.4 | 26/40 |
| 0.4 | 36.5 % | 55 / 1.7 | 12 / 1.0 | 2 / 120.0 | 8 / 2.7 | 24/40 |
| 0.5 | 43.9 % | 35 / 2.7 | 8 / 1.7 | 2 / 120.1 | 5 / 3.2 | 16/40 |
| 0.6 | 50.3 % | 18 / 1.6 | 5 / 2.4 | 0 / nan | 0 / nan | 9/40 |
| 0.8 | 60.9 % | 2 / 1.2 | 0 / nan | 0 / nan | 0 / nan | 1/40 |
| 1.0 | 69.0 % | 0 / nan | 0 / nan | 0 / nan | 0 / nan | 0/40 |

