# Speaker draft — 10-28 (8 slides)

Numbers: deployment big3i, run TBBIG3I_1 (10-26), `jld_pruning/cosynth/testbed_out/big3/BIG3_PLAN.md` §8.
Chains on the slides are E1–E38: E1–E8 top lidar, E9–E16 left lidar, E17–E24 right lidar, E25–E31 IMU, E32–E38 wheel speed.

## 1 — Platform
Three PCs, eight switches; measured this week which ports the frames really use: only five switches are on the paths, ES2→ES1 crosses two, ES3→ES2 four, ES1→ES3 five. Loads: the three point clouds ES3→ES2 take 30 % of each link on their path, ES2→ES1 10 %, everything towards ES3 is tiny; mean 13 %.

## 2 — Task graph
Five sources (three lidars, IMU, wheel speed), one sink (ctrl). Lidar data goes to ES2, becomes an occupancy grid, then localization (g_loc, NDT, EKF) and detection (occ_out, g_det); both end in the planner on ES1, whose trajectory returns to ctrl on ES3. Grey = same host, colours = the three network paths, grey boxes = 50-ms tasks.

## 3 — Tasks
Each task is a group of Autoware components run one after another in one job; grouping removed the copying of multi-megabyte clouds between processes. C = worst-case execution time used by the schedule. 100 ms everywhere except the vehicle-state tasks and ctrl at 50 ms.

## 4 — Flows
Thirteen flows; the heavy ones are the clouds (3 MB, 2 × 300 KB, 1 MB). Class = the queue used on every port: 7 for the controller's inputs, 6 for the rest. All of them scheduled.

## 5 — Chains
Every path from a sensor to ctrl: 38 chains. Bound L = WCETs + transmission times on the chain, rounded up to 50 ms, plus 200 ms.

## 6 — Schedule
One hyperperiod from our method: 16 JLDs (Generate, under 1 s), jobs and frames placed by CP-SAT (6 s). Eleven compute rows, three network rows; the top cloud takes the last quarter of the hyperperiod on its path. Switch gates run a 1-ms cycle; each PC shapes its sending to the planned windows.

## 7 — Job chains within / outside the bound
One bar per chain, one job chain per sink job, 478 per chain over 239 hyperperiods. 24 chains entirely within the bound; the others have 0.2–7.1 % outside, the most on E8, E16, E24 (grid → occ_out → plan → ctrl).

## 8 — JLDs and frames
All 16 JLDs kept in 99.7 % of the consumer jobs; 13 flows, zero sequence gaps, nothing lost.
