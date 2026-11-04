# BIG3: sensing + localization + perception from a rosbag, on top of BIG2 (started 10-23)

User's goals (10-23): add every Autoware task that does not need a GPU; raise network utilization with real
sensor data crossing the TSN links (BIG2's max link load is 0.5 %).

## 1. Facts established 10-23

* **No GPU on any host** (ES1 i7-7700 8 thr / 7 GB, ES2 i7-11700 16 thr / 14 GB, ES3 i5-8500 6 thr / 15 GB).
  Out of reach: lidar_centerpoint / transfusion / apollo, tensorrt_yolox, pointpainting, traffic-light fine
  detector + classifier.  Usable: the whole CPU lidar pipeline (`lidar_detection_model:=clustering`,
  `perception_mode:=lidar`), NDT / EKF / gyro-odometer localization, pointcloud preprocessing.
* **Official sample rosbag has NO image data** (privacy; docs say so).  3 Velodyne lidars as raw packets
  (`/sensing/lidar/{top,left,right}/velodyne_packets`, 10 Hz; top = VLS128, left/right = VLP16), IMU ~28 Hz,
  GNSS 1 Hz, vehicle status ~29 Hz, /clock.  Duration 29.9 s.  Sources (the Google-Drive ids in older docs are
  dead): `https://autoware-files.s3.us-west-2.amazonaws.com/recordings/bags/demos/sample-rosbag.zip`
  (sha256 5f9d3635…cf88, 202 MB) and `.../maps/demos/sample-map-rosbag.zip` (sha256 07e2da0b…3bc8, 3 MB).
  On ES2: `/home/pwh24004/big2_deploy/sample/` (= `/home2/big2_deploy/sample` inside `ttdev`).
* **Message sizes at 10 Hz (measured with `ros2 topic bw` on ES2):** top lidar decoded cloud 65.7 MB/s
  (~6.5 MB per scan = 52 % of a 1 Gbps link), concatenated cloud 31.7 MB/s (~3.5 MB), VLP16 cloud 2.9 MB/s,
  localization downsampled cloud 0.2 MB/s.  One lidar topic across the network is the utilization lever.
* **Node inventory** of the logging simulator: `launch_nodes_logging_sim.tsv` (static expansion by
  `launch_walk.py`; 190 nodes actually came up on ES2 in lidar/clustering mode).
* **Topology (Remote Runbook):** chain .1-.3-.5-.7-.8-.6-.4-.2; ES2 at .1 p2, ES3 at .8 p2, ES1 at .2 p2.
  ES2<->ES3 = 5 switches (.1 .3 .5 .7 .8), ES3<->ES1 = 4 (.8 .6 .4 .2, the four ports with the 256-s class-7
  gate freeze), ES2<->ES1 = all 8.
* **Big-message test (10-23, `scratchpad/burst_sender.py`, ES3->ES1, 1-ms gate cycle, class 7):** 4.2 MB
  messages (2,800 x 1,500 B) at 10 Hz pass a half-open gate with 0 switch drops when the host places frames only
  inside the open windows (294/300 complete, the 6 incomplete = Python sender too slow for the etf delta);
  unshaped bursts lose 8.3 % (sw08 p4 tx_errors +69,776 = exactly the lost frames: the 31-frame class queue).
  Always-open gate, unshaped: 300/300.  => big flows are fine iff host shaping windows match the gate windows.

## 2. Bring-up on ES2 (CPU-only logging simulator)

`run_logsim.sh start|stop|status|probe|bagstop|bagonce|bagloop|hz` (inside ttdev; copies in
`/home/pwh24004/big2_deploy/sample/`).  Launch: `ros2 launch autoware_launch logging_simulator.launch.xml
map_path:=... vehicle_model:=sample_vehicle sensor_model:=sample_sensor_kit rviz:=false perception_mode:=lidar
lidar_detection_model:=clustering use_traffic_light_recognition:=false`.
* Needs its own CycloneDDS config (`cyclonedds_es2_local.xml`: MaxAutoParticipantIndex 300, peer = self only);
  the default allows 10 participants per host -> "Failed to find a free participant index".
* `ros2 bag play --loop` breaks localization every 30 s ("jump back in time", EKF not activated, NDT silent).
  Fix = `bag_extend.py`: writes the bag N times with all stamps shifted (bag time, every Header, /clock,
  VelodyneScan packet stamps) -> `sample-rosbag-300s` (monotonic time; the car teleports back every 30 s, so
  localization must be re-initialized per repeat -> automatic_pose_initializer / a small re-init helper).
* Trap: `pkill -f "<pattern>"` inside `docker exec bash -c "..."` kills the shell itself when the pattern
  appears in its own command line (lost three runs to this) -> use the script.

## 3. Open (next steps)
1. Localization converging on the 300-s bag; per-node execution times (WCET) of the sensing/localization/
   perception nodes on ES2.
2. Task list for the BIG3 instance: BIG2's 25 + decoders (3), preprocessing (crop/distortion/outlier x3,
   concat), NDT, EKF, gyro_odometer, stop_filter(already), twist2accel, obstacle segmentation (crop, ground
   filter, outlier), occupancy grid, euclidean cluster, shape estimation, object merger/filters.
3. Placement for utilization: rosbag replay + packet decoders on one host, preprocessing/localization/
   perception on another so decoded clouds (6.5 MB @ 10 Hz) cross the links; make_gcl windows sized by
   message bytes; host taprio windows the same.

## 4. Instance, schedule and first testbed runs (10-23 evening)

* `testbed_out/big3_instance.py`: 63 tasks, 32 flows, 69 local edges, 13 chains (E1 = 32-task lidar->perception->
  planning->control, L = alpha * sum of distinct periods, alpha 3 => 450 ms for {100,50}; E13 17 tasks 300 ms).
  Placement: decoders ES3 c2, control ES3 c3, sensing/localization/perception ES2 c2,c3,c4,c10,c11,c12, planning ES1 c1.
  Link load ES3->ES2 58.4 % (the decoded top-lidar cloud, 6.5 MB at 10 Hz).  Multi-frame messages are modelled as
  frame trains (`Flow.hop` = one frame's wire time between hops, tsn_merge.build); make_gcl keeps a class open on a
  port when a window is longer than the gate cycle.
* Schedule `tb_big3_nocheck.json` (Generate 4 s, CP-SAT OPTIMAL 14 s): planned max DA E1 335/450, E2 235/450,
  E13 272/300 ms.  The CP model was infeasible until `ground` was moved off the NDT core (per-core NoOverlap).
  With the WCETs measured under tt_load (top-lidar filters 18-31 ms each, incl. deserialising 6.5 MB) no schedule
  was found at alpha 3 or 3.5 within 2-5 min -> the deployed schedule keeps the self-reported (smaller) WCETs;
  expect the top-lidar jobs on ES2 c2 to overrun.
* Deployment `deploy/big3a` (`tb3.py make/deploy/run/restore` = big2/tb.py with HERE here; probes keyed on
  f_veh_sf skipped): 1-ms gate cycle, 165 consumer ports on ES2 -> make_cfg pref ranges widened (10001+/20001+/
  30001+/31001+; the old 901../1001../1101.. collided).  chain_node.sh gained the BIG3 roles (`chain_node_big3.inc`,
  `patch_chain_node3.py`: also SF_IN/OLF_IN switches and TT_EXTRA_ARGS -> every node runs with use_sim_time so the
  bag's /clock drives TF and timers), `big3_env.sh` (Autoware vehicle/map/sensing/localization launch as the
  environment, the scheduled duplicates killed after 40 s), roles bag (ES3), env3 (ES2), wait3 (CNC foreground).
  ES1's run_table.py treats wait3 as the driver row.
* Load test (`scratchpad t3_test.sh`, every role under tt_load on ES2 with the bag looping): all 32 tested roles load
  and process; exec max dec_top 20.7, cbs_top 30.7, cbm_top 17.9, dc_top 31.1, rof_top 30.4, concat 28, ground 23,
  occ_raw 19, cluster 23, valid 19, occ_out 12, det_vox 11, loc_crop 10 ms (unpinned, logging simulator running).
* **TBBIG3_1 (150 s): deployment and run mechanics work end to end (preflight OK, 17 gates, 3 shapers, PTP, 0 crashes,
  0 leftovers), ES3 decoders decoded the bag (dec_top 6.6 ms median), BUT the whole ES2 half never started:
  `/ws/chain_node.sh` in the ES2 container had lost its executable bit (run_table.py: Permission denied).**
  Fixed (chmod), re-run as TBBIG3_2.
* Not yet: a route for the planners on the rosbag map (mission planner + goal), so E1's planning part stays idle;
  WCET re-measurement from the run logs and a schedule with the measured values; analysis of DATA_FRAG streams
  (6.5 MB messages) in analyze_cap.py.

## 5. Bring-up log 10-24 (TBBIG3_2 .. Q17) — every layer that had to be fixed before data flowed

Deployed schedule: `tb_big3_nocheck_nojld.json` (`--nojld`: CP-SAT over the periodic jobs + flows, no Generate set;
Generate's sets at alpha 3.5/4 were infeasible on a single core, the table propagation does not see core contention).
Deployments big3c..big3j; quick runs (`tb3.py quick`, 150 s, no captures) Q12..Q17.

| run | what blocked the data path | fix |
|---|---|---|
| TBBIG3_2 | 6.5 MB cloud as 4,500 RTPS fragments: 120 ms per publish, 1 s per receive | IP fragmentation (MaxMessageSize 65500 B) for the point-cloud roles |
| TBBIG3_2/3 | ES2 env launch (~45 auto-indexed participants) took the scheduled nodes' ports | ES2 roles renumbered 60..97 (Cyclone max index 119; +100 was rejected) |
| TBBIG3_3 | 6.5 MB bursts dropped at the 212 KB UDP socket buffer (millions of RcvbufErrors) | SocketReceiveBufferSize/SocketSendBufferSize min 16 MB, sysctl rmem/wmem 64 MB |
| TBBIG3_4 | top-lidar filters 18-31 ms each incl. deserialisation -> schedule with measured WCETs infeasible | top-lidar preprocessing moved to ES3 (link load 58 % -> 30 %) |
| TBBIG3_5 | only the first IP fragment carries the UDP port: gating it in class 6 while the other 43 ride class 5 -> 6 of 1500 clouds reassembled | IP-fragmenting flows unclassified (class 5), small flows stay gated |
| TBBIG3_8..10 | nodes started before the env launch never received the static TF (unicast discovery is start-order dependent) | env3 first (55 s), explicit peers for the env's auto range, finally multicast SPDP (`AllowMulticast=spdp`, tc rule 224.0.0.0/4 -> PCP 5) |
| Q13 | 390k loopback datagrams/s on ES2: N^2 reliable /parameter_events pairs at a 10-ms heartbeat | HeartbeatInterval back to 100 ms |
| Q14..Q16 | leftover env launches / ros2 daemons from the previous run held DDS ports -> random nodes failed at start | `clean_testbed.py`: kill + VERIFY (live ros processes 0, DDS ports 7400-7999 bound 0) before every deploy/run |
| Q16 | 90 % IP reassembly failures on ES2 (ipfrag_high_thresh 4 MB vs 3 MB clouds in flight) | sysctl ipfrag_high_thresh 256 MB on all hosts |

Still open after Q16: rof_top's publish of the 3 MB cloud costs 68 ms (WCET 30 in the schedule); EKF/NDT never activated
(the env's automatic initializer aligned the launch's own NDT before it was killed; the re-trigger from big3_env.sh
needs NDT to have scans); planners have no route; the CNC "vehicle did not complete a lap" verdict is BIG2-specific.

### 5.1 Q18..Q22 (10-24 evening): slim environment, free NDT, first successful initialization
* Endpoint discovery on ES2 took 1-3 min in the runs (publishers of scheduled nodes appear in the graph minutes after
  start) although 38 pinned tt_load nodes alone discover each other in 5 s (`disc_bench2.sh`); the full logging-simulator
  environment (45 participants) made it worse -> `big3_env.sh` v2 = map + vehicle TF launch only (14 processes) +
  gnss_poser + pose_initializer run directly (`pose_initializer_big3.param.yaml`), initialization re-triggered every 45 s
  until `/localization/initialization_state` is 3.  Still ~90-200 s until the localization downsample chain is matched.
* **NDT (and the voxel compare-map filter) deadlock under tt_load**: their callbacks call the map loader's differential-
  load service and wait for the reply, which needs a second executor thread (Autoware runs them with a
  MultiThreadedExecutor); with spin_some the align never returns and the initialization stays in state 2.  Interim:
  `export_big3.ENV_FREE = {ndt, det_cmap}` run as free processes of the environment (same params/remaps), not in the table.
* Q22 (big3l, 300 s): `/localization/initialize` returned success at +320 s, EKF activated, kinematic_state flowing
  (sf 457/458 jobs processing in the last window).  Downstream detection (cluster..olf) still idle (needs the map
  filter output + map->base_link TF, which only existed in the last 40 s).  Next: 480-s full run TBBIG3_12.

### 5.2 TBBIG3_12 / _13 (10-24 night): first measured chains, then the 300-s bag loop broke localization
* TBBIG3_12 (big3l, 480 s, captures): first measured BIG3 flows and chains.  Lidar flows 96-99.9 % of the expected
  frames (arrival - planned +0.1 / +2.6 / +13.5 ms for the 0.3 / 0.3 / 3 MB clouds), sf / t2a flows 99.8 %; chains
  E3 155 ms, E5 154, E8 48, E9 5, E10 56, E12 2 ms (L 600, 0 violations).  Detection stage (det_vox onwards) and
  planning (no route, dummy inputs unpublished) still idle.
* big3m = measured WCETs (dec_top 12, cbs/cbm_top 17, dc_top 24, rof_top 72, concat 22 ...), rof_top alone on es3:c5,
  CP-SAT OPTIMAL 71 s (alpha 4).  **TBBIG3_13 (480 s) INVALID: `/localization/initialize` never left state 2** (4 attempts,
  each timed out).  Cause in the logs: `Detected jump back in time. Clearing TF buffer` at +5:36, +10:36, +15:36 = the
  300-s bag looping; the first loop end fell into the first alignment, after that NDT/EKF never recovered (EKF "period
  5.7 s" warnings).  sf flows 0 in the analysed window, chains E3/E7/E8/E9/E11/E12 "115 s" = stale last sample.
  The success in _12 was luck of the timing.
* big3n (this round, one change in the environment + the route): (1) bag = `sample-rosbag-1200s` on ES3 (copied 17:21,
  11 GB) -> no loop inside a 480-s run; (2) planning environment on ES1: `mission` (BIG2 role, tt_load 100:50, core 2)
  + `route3` = `big3_route.py` (learns the goal from the odometry = pose 1.5 s before the first jump back to the start,
  requests `/tt/set_waypoint_route`, re-routes after each jump, one AUTONOMOUS attempt per route, publishes the empty
  traffic-light dummy + velocity limit); (3) the shipped planners' obstacle inputs switched from BIG2's dummies to the
  real perception (`PC_IN=/perception/obstacle_segmentation/pointcloud`, `GRID_IN=/perception/occupancy_grid_map/map`,
  ES1 chain_node.sh patched by `patch_chain_node3b.py`; these two ES2->ES1 flows are NOT in the instance yet: best-effort
  class 5 until the edges occ_out->{bvp,mvp,soc,aeb} and occ_grid->{bpp,bvp,mvp} are added and the schedule redone).
  Run: TBBIG3_14 (480 s).
* **TBBIG3_14 (big3n, 480 s): initialization again stuck in state 2 for the whole run** (no bag loop this time), route
  helper and mission planner waited for odometry all run (`waiting odometry... Route API is not ready`); sf flows
  467/8356, chains stale.  Side effect: `tb.run` crashed in `env_times` on a corrupt CSV row (fixed: rows without a
  numeric planned_ns are skipped).  **Root cause found with a live probe (env alone, no scans):** the direct call of
  `/localization/pose_estimator/ndt_align_srv` answers in 1 s ("No InputSource") and the map-loader client is matched,
  so the hang is the alignment itself: the stock `initial_pose_estimation.particles_num: 200` / `n_startup_trials: 100`
  runs 200 NDT alignments on the loaded CPU (minutes), the pose initializer blocks in state 2 meanwhile, and
  `big3_env.sh` re-triggered every 45 s with a 60-s timeout, QUEUING further 200-particle aligns behind the running one
  (the _12 success after 3 attempts was the first align finishing late).  Fix = `big3_env.sh` v3: NDT with
  `particles_num 20 / n_startup_trials 10`, pinned to the free ES2 cores 5-8, ONE initialize call at a time (240-s
  timeout), retried only after the previous call returned.  Run: TBBIG3_15 (same deployment big3n).
* **TBBIG3_15 (big3n, env v3): initialization SUCCEEDED at +5:20** (attempt 1 blocked 143 s = NDT had no scans yet,
  the free NDT discovered the scheduled loc_rand only after ~5 min; attempts 2/3 "align server failed" in 1 s = No
  InputSource; attempt 4 success in 2 s), state 3 until the end.  **But NDT lost track at once**: 1298 x "Score is below
  the threshold. Score: 0" after a few scores of 2.29 < 2.3 (stock acceptance threshold) -> every NDT pose rejected,
  the EKF dead-reckoned on the gyro odometer and drifted, sf produced only ~300 odometry messages, route helper / mission
  planner never saw odometry.  Analyzer side issue noted: f_sf_cruise's "chosen stream" was pred's (same consumer port,
  10 Hz, similar size) -> flow/chain numbers through cruise are misattributed; fix later by mapping the producer's fixed
  participant index (source port 7411+2i) to the stream.  Change for TBBIG3_16: env v4 = 50 particles / 25 trials,
  `score_estimation.converged_param_nearest_voxel_transformation_likelihood 2.3 -> 1.5`; run length 720 s so that
  >= 6 min of post-initialization data exist.
* **TBBIG3_16 (big3n, env v4, 720 s): initialization at +6.7 min (first call blocked 240 s = NDT still without scans,
  second call success in 13 s), state 3 for the remaining 5 min — but the EKF pose JUMPED 15-50 m every 100 ms**
  (route helper logged 10 "jumps" per second and learned a goal in the middle of the drive; mission planner "planned
  route is empty"); NDT: 161 scores below 1.5, 101 `update_ndt failed`, 12 "Lidar has gone out of the map range".
  **Root cause found in the gyro-odometer log: `Vehicle twist msg is timeout, dt 3.4-3.6 s`** (also in _12 and _15,
  119/175 times): the twist reached the gyro odometer 3.5 s late.  The bag is consistent (recorded /clock and every
  header stamp agree within 40 ms, checked over 6000 messages), so the lag is OURS: **tt_load's `spin_some()` executes
  ONE message per subscription per release**; the vehicle velocity report arrives at 30 Hz, the converter has 2
  releases per 100 ms -> its queue filled to ~100 messages and every output was 3.5 s stale -> the gyro odometer
  dropped the twist -> the EKF had no velocity -> NDT's initial guess ran away -> tracking lost.  (The same mechanism
  applies to every input faster than the consumer's release rate.)  Fix: `tt_load.cpp` gets `TT_SPIN_ALL_MS=<budget>`
  (rclcpp `spin_all`, drains all pending work per release, default off = old behaviour); rebuilt on ES1/ES2/ES3 at 23:34
  (ES2's source was the Oct-19 version without TT_JOB_CPU; all three now identical); `export_big3` sets
  `TT_SPIN_ALL_MS=50` on every scheduled BIG3 task.  Side fixes: analyzer identifies each flow's stream by the
  producer's fixed participant port (sf/pred confusion) and falls back to the job-log window when a flow starts late
  (the -3122-cycle window); `tb.run` analysis ssh timeout 900 -> 2400 s; route helper ignores pose jumps inside a drive
  shorter than 20 s / 150 samples.  Deployment big3o, run TBBIG3_17 (720 s).
* **TBBIG3_17 (big3o = TT_SPIN_ALL_MS=50, 720 s): gyro-odometer twist timeouts 0 (was 119-175), initialization at
  +5.9 min, odometry reached ES1 (route helper saw 20 Hz ego poses, no jumps/glitches), chains E5 154 ms / E10 56 ms /
  E12 53 ms measured with 0 violations.**  Remaining: (1) the EKF rejected the NDT pose after the 30-s teleport
  (`Mahalanobis distance 76 over the limit 49.5`) and dead-reckoned away (ego ended 100 m off the drive, NDT scores
  fell 1.35 -> 0.85 < 1.5) -> the route helper never saw a loop end, mission planner idle; (2) the analyzer still picks
  wrong streams for sf/pred/t2a flows (chains E3/E7/E8/E9/E11 "261-648 s" = attribution, not data): Cyclone sends
  from an EPHEMERAL port, not the participant's fixed port (my port rule penalised every stream equally), and the
  captures' snaplen 160 truncates SPDP, so the prefix cannot be read from the capture either.
  Round changes: (A) `big3_env.sh` v5 runs `big3_reinit.py` = watchdog node: /localization/initialize whenever the
  state is not 3 or |EKF - GNSS| > 20 m for 2 s, one call at a time, 5-s cooldown (expected: a 3-15 s re-init after
  every 30-s teleport); (B) `big3_route.py` v3 detects the loop end on the GNSS pose and takes the goal heading from
  the GNSS track; mission planner gets `check_footprint_inside_lanes:=false`; (C) `tb3.run3` dumps `ros2 topic info -v`
  on ES2 at +300 s (publisher GID -> node name) into `runs/<TAG>/gid_map_es2.txt`, and the analyzer maps role -> node
  name (from the job log's "node:" line) -> GUID prefixes and penalises streams from any other prefix.
  Deployment big3p (mission row changed), run TBBIG3_18 (720 s).
* **TBBIG3_18 (big3p, env v5 watchdog, 720 s): NDT never received a scan in 12 min** ("No InputSource" x39, every
  align failed in 0.2 s, the watchdog retried every 5 s as designed), so no initialization at all; the GID dump
  produced no file (quoting of the inline ros2 loop), route helper classified the real GNSS loop-end jumps as glitches
  (GNSS is 1 Hz: 30 samples per drive < the 150-sample threshold).  E5 154 ms / E10 56 ms measured again; E12 now
  misattributed.  **The free NDT ran with the env's AUTO-index Cyclone config, so the scheduled loc_rand (fixed index)
  only found it through multicast SPDP -- after 5-6 min in _15-_17, never in _18.**  Round changes: env v6 starts NDT /
  compare-map filter with their FIXED-index configs (`/ws/cfg/ndt.xml`, `det_cmap.xml`: in every scheduled node's peer
  list, 200 peers); route helper MIN_SAMPLES 150 -> 10; GID dump = `gid_dump.py` (one rclpy participant with the unused
  fixed-index `obs.xml`, `get_publishers_info_by_topic`; tested: 39 publishers listed) copied into the ES1 run dir at
  +330 s so the on-host analysis uses it.  Run TBBIG3_19 (same deployment big3p).
* **TBBIG3_19 (big3p, env v6 fixed-index NDT, 720 s): the route helper WORKS (goal learned from the GNSS loop end
  (89546.0, 42385.8, yaw 2.11), re-route every 30 s) but the mission planner answered "route cannot be set in the
  current state" = it never received odometry in 12 min; initialization only succeeded at +725 s (NDT without scans
  until +354 s).**  Job-log timing (first job with real work): loc_vox +262 s, loc_rand +329 s, ekf/sf +333 s,
  gyro +384 s, t2a +343 s -- i.e. even the LOCAL fixed-index pair loc_crop -> loc_vox on the same core only matched
  after 4.4 min.  **Endpoint discovery between the scheduled Cyclone participants on ES2 takes minutes under the BIG3
  load** (disc_bench2's "5 s" measured participant/topic visibility without the environment and without traffic);
  the fixed-index NDT config changed nothing (scans at +354 s vs +300-400 s before).  GID dump failed again ("rcl
  node's rmw handle is invalid" with the fixed index 97 during the run; works when idle); analyzer window inverted
  again (a flow starting at the very end).  Round changes (diagnostic): Cyclone `Tracing` category `discovery` on
  loc_vox + ndt (ES2) and mission (ES1), in place in the deployed cfg files (-> /tmp/cdds_<role>.log on the host), to
  see whether SPDP or SEDP is late and whether retransmissions are involved; gid_dump falls back to an automatic
  index and runs at +300 and +560 s; analyzer window ignores short/late streams.  Run TBBIG3_20 (same deployment).

## 6. Overnight plan (10-24 night, user decision: merge per core) -- the loop works through these steps in order

Status at the start: TBBIG3_20 done (discovery tracing on loc_vox + ndt in ES2 /tmp/cdds_<role>.log, mission on ES1
/tmp/cdds_mission.log), not yet read.  Blocker: DDS endpoint discovery between the ~83 participants takes 4-6 min
(even same-core loc_crop -> loc_vox), so localization starts late and detection / planning / E1 never get data.
Measured c3 load is ~17 % (WCET budget 57 %), so CPU starvation alone is unlikely.

Step 0  Read the TBBIG3_20 traces: when does SPDP find the peer, when does SEDP match the endpoint, retransmits?
        Record the answer here (which layer is slow decides how much steps 1-2 matter).
Step 1  Cheap, one quick run (`tb3.py quick <tag> 360 Q<n>`, time-to-first-real-job per node from the job logs):
        (a) tt_load: env TT_SLIM=1 -> NodeOptions start_parameter_services(false), start_parameter_event_publisher(false),
            and `--disable-rosout-logs`; (b) make_cfg: peer lists only the participant indices that exist in the BIG3
            run table (not all ~200 BIG2/BIG3 indices); (c) optionally TT_JOB_CPU (job thread on the compute core, DDS
            threads on a spare core).
Step 2  Per-core merge: `tt_load_multi` = one process per (host, core, consumer traffic class): loads every component of
        that group with its own NodeOptions arguments (params files + remaps, from chain_node.sh in a print mode),
        one executor per node, ONE FIFO job thread with the merged table (sleep to the next release of any node, spin
        only that node's executor; CP-SAT already guarantees no overlap on the core), one CSV log per node with the
        same columns as now (slot check / analyzer unchanged).  Groups must not mix class-6 and class-7 consumers
        (tc classifies by consumer port = one port per participant; ES3 c3 has ctrl/gate/sd/aeb q7 + cv/pe/ldc/omtm q6).
        Build on all three hosts by docker cp + colcon (NEVER es_build.sh / rs_build.sh: they overwrite the patched
        /ws/chain_node.sh).  Verify locally first with quick runs.
Step 3  When discovery < ~60 s: full runs (720 s): localization init, detection stage (det_vox..olf..pred), route set by
        big3_route.py, planners active, E1 measured.  Fix what appears.
Step 4  Put the perception -> planning obstacle edges (occ_out -> bvp/mvp/soc/aeb, occ_grid -> bpp/bvp/mvp) into
        big3_instance.py, re-solve, make/deploy, final run.  Done = one run where all 13 chains have measured data age
        over >= 90 % of the analysed cycles, all flows >= 90 % of expected frames, analyzer streams matched by producer
        GID.  Then update BIG3_PLAN / TESTBED_HOWTO / memory, leave the testbed DEPLOYED, stop the loop.

### 6.1 Step 0 result (TBBIG3_20 discovery traces, read 10-25 01:00) -- the root cause of the minutes-long discovery
* **Lease-expiry churn.**  loc_vox (ES2) learned loc_crop's participant 13 s after start; 13 s later loc_crop's lease
  (Cyclone default 10 s) expired, the proxy participant and all its endpoints were deleted, re-learned 2 min later,
  expired again 12-27 s later, and so on (6 times in 12 min).  Over all peers loc_vox logged **421 "new participant"
  events for ~83 real participants, 392 lease expiries, 0 "(known)" SPDP receipts, 2.5 M lines of the gc thread**: a
  peer's periodic SPDP arrived only every ~2 min instead of every 5 s, so every lease ran out first and every
  re-discovery re-sent and re-matched ~25 endpoints.  ES2-local peers re-learned most (221 of 421).
* **ES1 suffered through it**: the mission planner learned sf's participant at +38 s but sf's odometry WRITER (SEDP)
  only at +471 s (endpoint exchange from the churning ES2 side trickled in at 100-150 endpoints per 20 s).
* Not CPU: measured ES2 c3 load ~17 %.  Why the periodic SPDP is so rare is not proven (sender timed-event thread
  backlogged by the churn itself is the likely loop); the lease change breaks the loop either way.
* **Round change (Step 1, first part): participant lease 10 s -> 1 h** (`Discovery/LeaseDuration`, verified accepted by
  this Cyclone 0.10.4: config trace "LeaseDuration 1 hr"), in `make_cfg.py` for every BIG3 config incl. env3, and
  patched in place into all 218 deployed configs on the three hosts; discovery tracing removed (it wrote ~300 MB per
  traced process).  Run Q23 (quick, 360 s); measured with `onset.py` = first job with real work per node.
* **Q23 (quick 360 s, lease 1 h): no improvement.**  loc_crop processed from +102 s, loc_vox (same core) got its first
  input only at +387 s, ES1 saw no odometry, NDT never had a scan (every align failed).  So lease expiry was a symptom,
  not the cause: the periodic SPDP itself does not arrive (TBBIG3_20: ~35 multicast SPDP receipts per minute per
  process where ~1000 are expected).  Also seen: a quick run's environment processes outlive the run (killed by
  clean_testbed before the next one).  Next (diagnostic, no change): Q24 with ES2 probes of per-socket UDP drops
  (multicast 7400 / unicast discovery / data sockets), kernel UDP counters and busiest threads at +100/+190/+310 s.
* **Q24 never ran: ES1's Tailscale SSH asked for an interactive re-authentication at ~23:11** ("Tailscale SSH requires an
  additional check", login URL) -- only the user can do that; every pipeline step (run_tb.sh, captures, analysis,
  clean_testbed) goes through ES1.  ES2 / ES3 stay reachable.  Workaround for the discovery diagnosis (which is between
  ES2 and ES3 nodes anyway): `es23.py <tag> <secs> <TAG>` = clean ES2/ES3, start their rows of the deployed table with
  run_table.py directly in the containers (LOGDIR /ws/logs/<TAG>), probe ES2, fetch logs, onset.py.  No planners, no ES1
  map loader; GCL / shapers / PTP untouched.  Run Q25 (300 s).

### 6.2 ROOT CAUSE of the minutes-long discovery (Q25-Q26 + the TBBIG3_20 trace, 10-25 ~00:00)
* **Q26 (ES2 + ES3 only, es23.py, lease 1 h): everything matched within 30-40 s** -- loc_crop/loc_vox +36 s, ground /
  occ_grid / occ_out +33 s, EKF/sf +71 s -- versus loc_vox at +387 s in Q23 with ES1 present.  (Q25 was void: the
  driver did not pass WS=/ws, the scheduled nodes never started.)  No UDP socket drops anywhere in the probes.
* **The flood source is a node that keeps creating temporary nodes.**  Distinct endpoints per participant in loc_vox's
  TBBIG3_20 trace: cbs_left 613, cbs_right 503 (a normal node has 25-50).  Their endpoints are `rt/rosout` writer +
  `rt/parameter_events`, `rt/tf`, `rt/tf_static` readers, ~147 times each, about every 4 s for 10 min = a fresh
  internal node every time.  cbs_left's log in TBBIG3_20: 29 x "failed to get transform from base_link to velodyne_left:
  base_link does not exist"; in Q26 only 1.  This Autoware build (pointcloud_preprocessor, Sep 2024, autoware
  universe_utils TransformListener -> tf2_ros::TransformListener with its OWN node) re-creates the listener on a failed
  lookup.  Only the first TF-dependent filter of each lidar chain churns (downstream nodes get no data while it fails).
* **The loop**: many participants start at once -> the static TF (robot_state_publisher, env3) is not matched within
  a few seconds -> cbs_left/right create a new node per callback -> every creation/deletion is announced by SEDP to
  ~80 participants -> discovery slows further -> the static TF arrives even later.  With ES1 absent (fewer
  participants) the system escapes the loop; with ES1 present it did not.
* **Fix (prepared, needs ES1 back to verify)**: start the rosbag only after discovery has settled (`BAG_DELAY_S`, chain_node
  `bag)` case): with no input the filters do no lookups and create no nodes; when data starts, /tf_static is already
  there.  Meanwhile ES2+ES3 runs continue on the detection stage: Q26 showed det_vox..cluster..olf never busy although
  occ_out processed 2455 jobs; Q27 measures the topic rates along that stage (topic_probe.py).
* **Q27 (ES2+ES3, 360 s): det_vox now processes from +72 s** (right after EKF activation at +71 s: the occupancy grid needs
  map->base_link), so obstacle segmentation -> occupancy grid -> outlier filter -> det_vox works.  **The chain stops at
  the compare-map filter** (free process): its log is 257 x "Waiting for response..." -- with `use_dynamic_map_loading`
  it calls the map loader's differential-load service from its timer callback and waits in the same single-threaded
  executor of the standalone `*_node` executable (the same nested-service deadlock as under tt_load).  cluster, shape,
  dofr, valid, mrg2, mrg1, olf never get input.  (Topic probe void: Git Bash converted the topic names into Windows
  paths; fixed with MSYS_NO_PATHCONV.)  Change: env v7 = compare-map filter with the STATIC whole map
  (`use_dynamic_map_loading:=false`, /map/pointcloud_map is 5 MB and published whole by the env's map loader); the same
  change prepared for the scheduled det_cmap role, so det_cmap can go back into the table (no service call -> no
  deadlock under tt_load).  Run Q28.
* **Q28 (ES2+ES3, env v7 static-map compare filter): THE WHOLE DETECTION STAGE FLOWS.**  Topic rates seen from ES2 at
  +150 s and +280 s: kinematic_state 18-20 Hz, occupancy grid 6.9 Hz, obstacle cloud 7 Hz (1.0 MB), det_vox output
  7 Hz (0.58 MB), compare-map output 7 Hz, clusters / objects / validated objects 6.3-7 Hz, objects_detected 5.9-7 Hz,
  objects_filtered 5.9-6.5 Hz, objects_tracked / objects_pred 10 Hz.  Job logs: cluster, shape, dofr, valid, mrg2,
  mrg1, dbt, olf all with real work from +72 s (EKF active at +71 s).  (~7 Hz instead of 10 Hz: the occupancy grid
  publishes at 6.9 Hz and the outlier filter pairs cloud + grid; not investigated yet.)
* Deployment **big3q** (made locally, identical GCL to big3p): det_cmap back in the table (static map; ENV_FREE = {ndt}),
  env v8 starts the free compare filter only with CMAP_FREE=1, rosbag start delayed `BAG_DELAY_S=150` (the discovery-
  flood fix, 6.2), 1-h lease in every generated config.  Installed on ES2/ES3 by hand (table + cfg + chain_node.sh bag
  and det_cmap lines; ES1 still unreachable).  Run Q29 (ES2+ES3, 480 s).
* **Q29 (ES2+ES3, big3q, 480 s): the bag delay works.**  Nothing had input until the bag started (+122 s after the
  earliest planned job); then every ES2/ES3 node had real work within 8 s: all three lidar chains +122 s, EKF +128 s,
  the whole detection stage incl. the SCHEDULED det_cmap +129-130 s.  Localization initializes ~6 s after data starts
  (it took 5-12 min before).  Topic rates at +280 / +430 s: kinematic_state 20 Hz, obstacle cloud 6 Hz, compare-map
  output 6 Hz, clusters 5.5-6 Hz, objects_detected 5.2-5.4 Hz, objects_pred 10 Hz.  Only ES3's control nodes stay
  idle (their trajectory comes from the planners on ES1).  => Step 1/2 (endpoint slimming, per-core merge) are not
  needed for discovery any more; parked.
* **Step 4 prepared while ES1 is unreachable**: `big3_instance.py` gets the 7 perception->planning edges (occ_out ->
  bvp/mvp/soc/aeb 1.05 MB, occ_grid -> bpp/bvp/mvp 92 KB), re-solved with CP-SAT (alpha 4, --nojld); previous instance
  kept as tb_big3_nocheck_nojld_big3q.json.  Next when ES1 is back: deploy big3q (or the Step-4 deployment big3r if the
  solve succeeds) with the normal pipeline, full 720-s run with captures, then planning/route/E1.
* Step 4 solve: 63 tasks, **41 flows**, CP-SAT FEASIBLE at its 300-s limit, busiest link 37.6 % (es2->s1..s8 path),
  planned max DA within every L (E1 302/600, E13 335/400, E4 354/600 ms).  Deployment **big3r** made locally
  (instance tb_big3_nocheck_nojld_big3r.json; GCL differs from big3p -> needs the full pipeline incl. ES1).
* `big3_verdict.py` = the completion criterion (all 13 chains measured in >= 90 % of the analysed cycles x sink jobs per
  cycle, every flow >= 90 %, every stream GID-matched); `tb3.py run` now ends with it (runs/<TAG>/verdict_big3.txt).
  Checked on TBBIG3_17: reports 5 chains unmeasured, 14 flows < 90 %, 0/34 GID-matched (as known).
* ES1 still asks for the Tailscale login (checked 00:20).  Ready to go when it is back: `tb3.py deploy big3r`,
  `tb3.py run big3r 720 TBBIG3_21`.
* **Q30 (ES2+ES3, big3q): where the detection rate is lost.**  Stage rates at +260/+380 s: top cloud 9 Hz, concat
  9.7-9.9, loc crop 9.8-9.9, obstacle crop 9.7-10, ground output 9.6-9.9, both occupancy-grid inputs (raw / obstacle
  downsample) 9.6-10.1 Hz -- but the occupancy grid 4.2-4.3 Hz and the outlier-filter output 4.3 Hz.  The grid node
  (ExactTime pairing of the two clouds, transform into `map` at the cloud stamp) does nothing in ~48 % of its jobs
  (< 2 ms vs 8-22 ms when it works); its throttled warnings are map->base_link lookup failures ("unconnected trees",
  "extrapolation into the past").  This matters for the completion criterion: in big3r the grid and the obstacle
  cloud are flows to ES1/ES3 and would fail the 90 % check.  Q31 measures, per obstacle cloud, cloud stamp minus the
  newest map->base_link stamp at arrival (tf_probe.py), plus the TF and /clock rates.

### 6.3 Plan from 10-25 01:00 (user stopped TBBIG3_21 during its deploy; ES1 logged in again) -- the loop follows this
State: discovery fixed (bag delay, 6.2), detection stage flows (static-map det_cmap), big3r made (Step 4 schedule, 41
flows).  The aborted deploy may have left big3r host shapers on some hosts with big3p switch gates -> next run needs a
FULL deploy of big3r.  Measured so far in full runs: credible E3/E5/E8/E9/E10/E12 (TBBIG3_12); never E1/E2/E4/E6/E13.
Occupancy-grid stage processes ~half the cycles (Q32: concat 83 %, obs_crop / ground 65 %, occ_raw 60 %, occ_grid 49 %).
Steps, in order (one change per round, record every round here):
  A. Faster runs.  (1) deploy skips unchanged parts: compare md5 of gcl.json / host_tas / tsn rules with what is
     installed, no PTP restart and no GCL rewrite when unchanged; (2) captures only the UDP ports of the instance's flows
     (not discovery/heartbeats); (3) analyze_cap reads the pcap directly (no tcpdump -x text).  Validate (3) on an
     existing run's captures: same flows / chains / numbers as the old analysis before using it.  Run length 480 s.
  B. Full deploy big3r, run 480 s with captures, big3_verdict.  Expect E2-E5, E7-E13 measurable.
  C. Upstream drops on ES2 (concat -> obs_crop / loc_crop / occ_raw -> ground -> occ_obs -> occ_grid): find why consumers
     skip cycles (release before the producer's data arrives? subscription depth? WCET overruns of concat?) and fix
     (schedule / WCET / QoS), so the occupancy grid and obstacle flows reach >= 90 %.
  D. Planning on ES1: route set (big3_route), planners publish every cycle with real obstacles, ctrl gets trajectories;
     E1 and E6 measured.
  E. Analyzer matches every stream by producer GID (gid_dump at +300 s; verify "[producer prefix ok]" for all flows).
  F. Done = big3_verdict PASS in one run.  Then update BIG3_PLAN / TESTBED_HOWTO / memory, leave the testbed DEPLOYED.
Debug iterations may use `tb3.py quick` or `es23.py` (ES2+ES3 only) to save time.

### 6.4 Step A (faster runs), 10-25 ~01:00
* Measured where post-processing goes: TBBIG3_18's captures on ES1 = cap_es2.pcap **4.8 GB** (14.4 GB as text), cnc 1.0 GB
  (3.0 GB), rs 0.95 GB (2.9 GB).  Cause: every IP fragment of the 3-6.5 MB point clouds is captured, although only the
  first fragment carries the UDP/RTPS header the analysis uses; plus all discovery traffic.  Then tcpdump -x turns it into
  text and Python parses it line by line.
* Changes: (1) `run_tb3_cap.sh` (generated on ES1 by `mk_cap3.py` from run_tb_cap.sh): BPF `(ip[6:2] & 0x1fff = 0) and
  udp dst port odd in 7411..7999` = first fragments of datagrams to DDS data ports only; no text conversion except ES3's
  outbound capture.  (2) analyze_cap `--pcap` reads the pcap directly (`iter_pcap`, Ethernet/VLAN/cooked, same per-packet
  processing as the text path).  (3) tb.py deploy: ONE tar archive per host instead of one scp per file (~220 SSH
  connections); shapers + rules skipped per host when the scripts equal the last installed ones (marker
  installed_shaper.md5) and taprio is up, then no PTP restart / 50-s settle / verify; GCL install skipped when gcl.json
  equals the installed one (installed_gcl.md5) and the read-back shows all gates enabled, 0 DIFF (the run's preflight
  re-installs it anyway).  tb.py knobs CAP_SCRIPT / ANALYZE_EXTRA (defaults = BIG2 behaviour); tb3 sets them.
* Validation in progress: TBBIG3_18 analysed from pcap and from text with the same analyzer, outputs compared before
  the pcap path replaces the deployed analyzer.
* **Validation of the pcap path passed** (TBBIG3_18, same analyzer, unfiltered captures): all 42 flow / chain rows identical
  in counts and chain values; 11 flows differ by 1 us in the median arrival (the text path's float timestamp rounding).
  The pcap path also sees ~9 k more ES1 messages (VLAN-tagged frames the text regex skipped) without changing any row.
  Time on the old 6.8 GB captures: pcap 216 s vs text 433 s (plus the tcpdump -x conversion the text path needed);
  with the new capture filter the files shrink further.  Installed as /home/ubuntu/analyze_cap.py (old kept as .bak_1025).

### 6.5 Step C: why the occupancy grid runs at half rate (Q31-Q33, 10-25 ~01:15)
* Ruled out one by one: the map->base_link transform (Q31: every obstacle cloud arrives ~800 ms BEHIND the newest TF,
  interpolation always possible, TF 19 Hz); the input stamps (Q32: raw and obstacle clouds carry identical stamps, 99 %
  pairable); the ExactTime queue (Q33: produced and dropped pairs have the same input lag, med ~160 ms, and drops happen
  with 0 newer raw clouds in between).  The job-log "processed" fractions upstream were misleading: Q30's topic rates show
  occ_raw, obs_crop, ground, occ_obs all publishing ~10 Hz -- they process in bursts (0 inputs in one release, 2 in the
  next).
* **Root cause candidate: WCETs far below the measured execution times** now that the nodes process real data.  Q32/Q33
  p99 vs instance WCET: dc_top 47.6 vs 24, det_cmap 25.8 vs 10, concat 37.1 vs 22, cbs_top 30.4 vs 17, dec_left 12.6 vs 3,
  loc_crop 15 vs 6, ground 32.9 vs 25, cluster 21.5 vs 15, valid 13.1 vs 5, ... (27 tasks over).  E.g. concat starts at
  12 ms, finishes 32-37 ms (p90 37.8) while occ_raw is released at 35 ms -> ~40 % of cycles occ_raw sees nothing and two
  clouds next time; the bursts propagate to the grid node.  The schedule's slots are simply not respected by the jobs.
* Change: `big3_wcet.json` (p99 x 1.1, ceil, only raised; loaded by big3_instance.py after big2_wcet.json), and cores split
  where the new WCETs overload them: dc_top -> es3:c1 (c4 would be 103 %), loc_crop/loc_vox/loc_rand -> es2:c13 (c3 80 %),
  det_cmap -> es2:c14 (c10 84 %).  Same hosts -> no network change.  Re-solving (alpha 4; alpha 5 if E13 no longer fits).
* Re-solve with the measured WCETs: first attempt "table inconsistent" because the rule (ceil(p99 x 1.1) > WCET) also
  raised rof_top 72 -> 79 ms although its p99 is 71.1 (79 ms + 25 ms to send the 3 MB cloud no longer fits the 100-ms
  period).  Rule corrected: raise only where p99 > WCET (24 tasks).  Then CP-SAT FEASIBLE (300-s limit), alpha 4, all
  chains within L (E1 281/600, E13 300/400, E4 340/600, E6 308/600 ms), cores <= 72 %, busiest link 37.6 %.
  Deployment **big3s** (instance tb_big3_nocheck_nojld_big3s.json): Step-4 edges + measured WCETs + core split.
  Running: full deploy (first use of the faster deploy) + TBBIG3_21 (480 s, filtered captures, pcap analysis, verdict).

### 6.6 TBBIG3_21 / _22 (big3s, first full runs with ES1 since the discovery fix), 10-25 ~01:20-02:00
* Faster deploy works: full deploy (everything reinstalled, no markers yet) 4.5 min instead of ~10.
* **TBBIG3_21 analysis void**: the ES2/ES3 capture command broke on the nested quotes of the new BPF -> nothing ran on
  those hosts (not even the rm) and the PREVIOUS run's pcaps (TBBIG3_20, first packet 3.5 h earlier) were fetched and
  analysed: empty stream window, flows into ES2/ES3 = 0.  Fix: /home/pwh24004/cap_start3.sh on ES2/ES3 holds the
  filter (no nested quotes), the remote pcaps are deleted after the fetch; tested start/stop through es.py.
* **But TBBIG3_21's job logs show the fix works with ES1 present**: every node incl. ES1's planners started at +129 s
  (bag start); bpp, soc, aeb, gate active; the route helper learned the goal; the mission planner now ANSWERS but
  refuses: "Operation mode state is not received."  The operation-mode transition manager (ES3) advertises
  /system/operation_mode/state but never sends it (needs a vehicle control-mode report -- BIG2's simulator -- and the
  controller's command, which needs a trajectory, which needs a route, which needs this state).  Change (prepared,
  deploy after TBBIG3_22): big3_route.py publishes OperationModeState (AUTONOMOUS, transient local, 1 Hz) on
  /tt/op_mode_state; the five consumers (vs, ss, mission on ES1; ctrl, gate on ES3) read it via OPMODE_IN (chain_node
  `:=/system/operation_mode/state` made switchable) -- the environment stands in for the missing vehicle, as BIG2's harness did.
* TBBIG3_22 (same deployment, fixed captures) running.
* **TBBIG3_22 (big3s, working filtered captures): 9 of 13 chains measured** -- E3 med 153 ms, E8 2, E9 6, E10 56, E11 80,
  E12 4 ms credible; E5 / E7 / E13 measured but with huge ages (174 s / 291 s / 1.2 s); E1, E2, E4, E6 not measured.
  Run step 17 min (was 21-40).  Captures now ES2 2.1 M messages / 2084 streams (was 9 k streams).
  - E2/E4: "no job log for role ndt" -- NDT runs as a free process (nested map-loader service call deadlocks under
    tt_load's single-threaded spin), so these chains cannot be measured until NDT is scheduled (open item, needs tt_load
    to service the nested call).
  - E1/E6 (analyzer `--why`): walking back from the gate, the ES1 planner chain reads ever older messages because the
    planners publish rarely (no route) -> the bpp job reached is ~118 s before the first pred message.  Same mechanism
    makes E5/E7 huge (ctrl reads stale pv / t2a messages).  => the route is the blocker for E1, E5, E6, E7.
  - GID map: gid_dump.py worked (97 KB, auto-index fallback) but wrote inside the container's /tmp; tb3 now docker-cps it
    out before the fetch.
  - Occupancy grid still at ~54 % (f_occ_grid_* 1750/3257) after the WCET recalibration: not caused by slot overruns.
* Deployment **big3t** = big3s + OPMODE_IN rows (same schedule: GCL and host shapers identical -> deploy skips them);
  chain_node.sh on all hosts: the six `:=/system/operation_mode/state` remaps switchable.  Running TBBIG3_23.
* Prepared for E2/E4 (apply after TBBIG3_23): tt_load `TT_CLIENT_THREAD=1` -- callback groups that contain a service
  client go to a background executor thread (only delivers replies), all other groups stay on the time-triggered job
  thread (NDT's scan matching still runs only at its releases); NDT role gets the 50-particle / 1.5-threshold settings;
  env v9 starts the free NDT only with NDT_FREE=1; export schedules NDT (ENV_FREE empty, EXTRA ndt TT_CLIENT_THREAD=1).
  Needs a tt_load rebuild on the three hosts (docker cp + colcon).
* **TBBIG3_23 (big3t): the ROUTE IS SET** -- mission planner "route response: success=True", AUTONOMOUS accepted,
  re-routed after every 30-s loop.  Fast deploy: 53 s (shapers, PTP, GCL unchanged -> skipped).  GID matching 40/41.
  Chains: E5 now credible (med 155 ms), E3/E8/E9/E10/E11/E12 as before; E7 huge, E13 med 1.2 s; E1/E2/E4/E6 unmeasured.
  Planners after bpp still idle: bpp logs 66 x "waiting for operation_mode" -- it subscribes /system/operation_mode/state by
  its absolute name (no launch remap), and "waiting for scenario_topic" (scenario selector: "Waiting for route / pose").
* big3u: every scheduled node except omtm gets the global remap `/system/operation_mode/state:=/tt/op_mode_state`
  (TT_EXTRA_ARGS); NDT kept free for this round (ENV_FREE {ndt}) to keep it one change.  tt_load rebuilt on all hosts with
  the opt-in TT_CLIENT_THREAD (first build failed: Humble has for_each_callback_group, not get_callback_groups; groups
  collected first, only auto-add groups split).  Running TBBIG3_24.
* **TBBIG3_24 (big3u, global op-mode remap): THE WHOLE PLANNING PIPELINE RUNS** -- bpp, bvp, ebs, popt, mvp, cruise, ss, vs,
  pv all with real work in ~2/3 of their jobs, controller active (MPC warnings: the bag drives, not our controller), gate.
  **11 of 13 chains measured** (E1, E6, E7 now too); only E2/E4 missing (NDT free).  Verdict: FAIL on E2/E4 + 16 flows < 90 %.
  `--path` (median sink job hop by hop) shows: E1/E6/E7 = 136 s because the ctrl<-pv hop reads a 136-s-old trajectory:
  **pv publishes only ~231 times in 480 s** (all three pv flows 231/3452, class 6 and 7 alike; sf->ctrl class 7 94 % -> not a
  network/class issue; host shaper 0 drops).  E13 = 1.2 s is real: ~12 hops each one release later (the schedule's own
  latency at 100-ms periods; L 400 is too tight for this chain).  t2a flows uniformly at half rate (10 of 20 Hz).
* big3v = big3u + NDT scheduled (TT_CLIENT_THREAD=1, 50 particles / 1.5 threshold in ES2's ndt role, env v9 without the free
  NDT); same schedule and GCL.  Running TBBIG3_25.
* **TBBIG3_25 (big3v, NDT scheduled): ALL 13 CHAINS MEASURED.**  NDT under tt_load with TT_CLIENT_THREAD (1 group with service
  clients on the background thread, 3 on the job thread); initialization success 5.2 s after the first call.  Verdict FAIL
  only on flows (30 < 90 %) and GID 40/41.  Flow groups: 15 sf flows 82.5 % -- the watchdog re-inits every 30 s (drive jumps
  back 120 m; 2-s hold + ~5-s NDT align = EKF/sf silent ~7 s per loop; also the 5-s spikes in E3/E5/E8/E9/E12); 6 t2a flows
  41.5 % (t2a only processes in release 0, release 1 finds no input); 7 occ_grid/occ_out flows ~44 %; 3 pv flows 7.9 %.
* This round's change: big3_reinit DIRECT re-init after a jump (GNSS position + heading of the two newest GNSS fixes, EKF reset
  at once, no align; AUTO for the first init and after a failed DIRECT), hold 2 -> 1 s.  ES2 only (no table change, no
  deploy).  Also an ES1 topic probe at +330 s for the planner trajectories (why pv publishes so rarely).  Run TBBIG3_26.
* **TBBIG3_26**: 13/13 chains measured again; DIRECT never fired -- GNSS is 1 Hz, 1 s after the jump the two newest fixes straddle
  it (120 m apart) -> fallback AUTO (5.0-5.6 s each, as before).  Fix: wait up to 3 s for the 2nd post-jump fix, then DIRECT.
  **ES1 probe: the planner chain publishes 6.5 Hz on ES1** (traj_mvp/cruise/ss/mid/out all 6.5 Hz), kinematic_state 20 Hz,
  acceleration (t2a) 10.1 Hz -- yet only ~8 % of pv's trajectories arrive complete at ES3, and ES1's host shaper sent only
  ~2.7 k class-7 + ~3.9 k class-6 packets per run (0 drops) where ~25 k per reader are expected -> pv's DDS writer sends far
  fewer samples to the ES3 readers than it publishes.  Next run (TBBIG3_27): DIRECT-wait fix + ES3 topic probe of what ES3
  really receives.
* **TBBIG3_27**: DIRECT still never used (after the jump the car stands still at the drive start -> two GNSS fixes give no
  heading; fallback AUTO after 3 s).  Probes: pv publishes 7.3 Hz on ES1, an unshaped probe on ES3 received 0 trajectories in
  10 s, the controller ~1.4 Hz -> pv's writer barely sends to remote readers at all (not the shaper).  Every ES1 planner had
  one 79-s job at the same moment (a stall of the planning core).  **ES1 receive path never got the BIG3 kernel settings:**
  UdpRcvbufErrors 12.3 M on ES1; rmem_default 212 KB (ES2: 8 MB), wmem_max 212 KB (ES2: 64 MB); since Step 4 bpp/bvp/mvp/soc
  receive the 1-MB obstacle cloud with default buffers.  Change (this round only): ES1 sysctl rmem_default 8 MB,
  rmem_max/wmem_max 64 MB (runtime, as on ES2/ES3).  Next round: DIRECT re-init with the stored start yaw.

### 6.7 Placement per physical core, consistent reads (10-25 ~03:45-04:00)
* **Why t2a runs at half rate (offline, `read_pattern.py <tb.json>`):** the table has NO JLDs (`--nojld`), so reads are
  whatever the start times induce.  In big3v sf.0 runs at 0 ms and t2a.0 at 3 ms, but sf.1 at 52 ms and t2a.1 at 50 ms: t2a.0
  finds two new odometry messages, t2a.1 none, and twist2accel publishes only on new input.  `read_pattern.py` counts, for
  every edge, the new producer messages each consumer job finds; in big3v only e_sf_t2a has a job with 0 (the occupancy
  edges are all 1 -> their half rate is ground overrunning its slot, not the table).
* **Fix prepared:** `testbed_pipeline.schedule(..., consistent_reads=True)` (default False, `big3_instance.py --consistent`):
  one boolean per equal-period edge fixes the read offset for ALL jobs -- either every consumer job l starts after producer
  job l's output (frame arrival + DDS_RX + GUARD for flows), or every consumer job l starts before producer job l starts
  (first hop for flows) and after job l-1's output.  Each consumer job then finds exactly one new message.
* **big3w** = hyperthread-aware placement (one group per physical ES2 core, cpus 1-7, no sibling pairs): CP-SAT FEASIBLE in
  302 s, planned max DA within L for all 13 chains (E13 283/400).  `read_pattern`: e_sf_t2a [2, 0] again, plus f_sf_ctrl and
  f_t2a_ctrl [2, 0].  Backup `tb_big3_nocheck_nojld_big3w.json`.  big3x = same placement + `--consistent` (solving).
* Order of the next rounds (one change each): big3w (placement) -> big3x (consistent reads) -> start-pose DIRECT re-init
  (ES2 file only) -> ES3 aeb role PC_IN (one-line substitution in ES3's chain_node.sh).
* **TBBIG3_28 (big3v + ES1 sysctl rmem/wmem): no change** (pv flows 306/3271, 13/13 chains measured, 31 flows < 90 %).
  **pv's low rate is NOT the network.**  RTPS sequence numbers of pv's trajectory writer (entity 0x1803) in ES3's capture run
  1..306 with no gaps: the writer WROTE only 306 samples, 224 in 153-179 s and 82 in 349-357 s, and every one arrived.  ES1's
  kernel trace (20 s mid-run) shows no data sends from any job thread at all, only Cyclone's timer threads.
  **Root cause: the velocity smoother (vs) ran ONE job of 169.9 s (t=179.3 s) and one of 141.3 s (t=359.2 s)** (TBBIG3_27:
  159 s and 205 s).  All ES1 planners share es1:c1 at FIFO 80, so every planner starves behind it (worst lateness 169.8 s
  on every ES1 task), pv publishes nothing, ss logs "trajectory is delayed ... 169.9 s".  The stalled job ends with
  "optimization failed : PROXQP_MAX_ITER_REACHED": JerkFiltered resamples every 0.1 m over 200 m (thousands of QP
  variables) and, when it does not converge, iterates to the solver limit.  The ES1 probe at +330 s (TBBIG3_26/27, "pv 6.5-7.3
  Hz") happened to fall inside one of the short windows between stalls.
  Also seen: every route request uses the STALE end-of-drive pose (the EKF is re-initialized ~5 s after the jump, the helper
  re-routes after 3 s) -> one-lanelet route, bpp "ego pose is beyond goal" / "Ego is out of route" (next fix, later round).
* Change (this round only): vs smoother Analytical (no iterative solver) instead of JerkFiltered, switchable by VS_ALGO
  (`patch_vs_algo.py` on ES1's tools/chain_node.sh, backup .bak_vsalgo).  Same table (big3v), no redeploy.  Run TBBIG3_29.
* **TBBIG3_29 (big3v + vs Analytical): pv FIXED.**  vs max job 6.0 ms (was 141-205 s), every ES1 task's worst lateness
  <= 92 ms except one soc start-up job; pv flows 3062/3070 (99.7 %, were 9 %).  Chains: E7 med 94 ms / max 194 ms, 0
  violations; E6 med 306 ms (was 60 s); E1 med 1.9 s (was 62 s).  13/13 measured, GID 40/41, 28 flows < 90 % (was 31):
  14 sf (82 %, re-init gaps), 6 t2a (41 %, read flip -> big3x), 3 occ_grid + 4 occ_out (44-73 %, ground overrun ->
  big3w), f_occ_out_aeb attribution (ES3 aeb has no PC_IN -> patch_pcin_es3.py).
* Change (this round only): full deploy of **big3w** (per-physical-core ES2 placement; the read flip stays).  Run TBBIG3_30.
* **TBBIG3_30 (big3w, per-physical-core ES2 placement): the obstacle chain is NOT fixed** (occ_grid 56 %, occ_out 35 %,
  f_occ_out_aeb 1/3073; 28 flows < 90 %, 13/13 measured, GID 40/41).  Deploy PASS (PTP x3, GCL 17/17 0 diffs, phase 0 us).
  ES2 job logs: concat / occ_raw / loc_* 96 % active, but ground 64 %, occ_obs 64 %, occ_out 35 %.  Mechanism (pattern
  "XX.XX." on ground, occ_out active every 3rd release with ~75 ms = ~2.5 queued input pairs, 31 ms per pair; planned WCET
  18): occ_out's 75-ms job on es2:c4 runs into the next period; ground (same core, release 9 ms) starts ~14 ms late and is
  IDLE although obs_crop finished long before -- the whole process is pinned to cpu 4, so its DDS receive thread (normal
  priority) could not run under the FIFO job threads and the cloud was not yet received.  Self-sustaining: in the last 12 s
  the loop broke (occ_out 31 ms every release) and ground / occ_grid / occ_out / det_* ran at 94-97 %.
  Also: NDT has one 4.3-4.8-s job per 30-s loop (the AUTO align inside the scheduled NDT) -> obs_crop (same core) 75 % for
  ~10 s per loop.
* Change (this round only): **big3y = big3w + ES2 core split** -- every ES2 process starts on the sibling hyperthread n+8
  (DDS threads stay there), only the job thread moves to n (tt_load TT_JOB_CPU, BIG2's fix; `export_big3.py`
  BIG3_SPLIT_ES2=1).  Only the 37 ES2 run-table rows change (GCL / shapers identical -> fast deploy).  Run TBBIG3_31.
* **TBBIG3_31 (big3y, ES2 core split): ground FIXED, the bottleneck moved** (31 flows < 90 %, 13/13 measured, GID 40/41).
  Every ES2 job log shows "job thread pinned to cpu n".  ground 93 % active (was 64 %), occ_obs 93 %, but **occ_raw 49 %
  ("X.X.", 25 ms per active job = two clouds; was 96 % at 13.4 ms)**, occ_grid 66 %, occ_out 43 % (79 ms jobs), det_vox 43 %;
  occ_grid's idle releases do not line up with missing inputs (898 releases with both inputs and no output).  pv flows 86 %.
  ES2 topology found: general processes may use only cpus 0-1,5-9,13-15 (`nproc` 10; 2-4 and siblings 10-12 are reserved),
  and the NIC queues interrupt on cpus 9, 5, 6, 7 (TxRx-0..3) -- ground's group (job 4, DDS 12) sits on a reserved core,
  occ_raw's group (job 5, DDS 13) shares cpu 5 with a NIC queue and cpu 13 with every unpinned environment process.
  (tt_load lists topics by node NAME: occ_raw and occ_obs are both "/PickupBasedVoxelGridDownsampleFilterComponent", so
  occ_raw's log shows occ_obs's topics; the deployed remaps are correct.)
* Change (this round only): **start-pose DIRECT re-init** on ES2 (`big3_reinit.py`: the first /initialpose3d after an AUTO
  init that followed a jump is stored; later jumps use DIRECT with it when GNSS is within 10 m).  Same table (big3y), no
  deploy.  Read-only diagnosis in the same run: `stamp_probe.py` on ES2 at +330 s (STAMP_ES2: header stamps and arrival
  pattern of the occupancy-grid inputs).  Run TBBIG3_32.
* **TBBIG3_32 (big3y + start-pose DIRECT re-init): sf FIXED -- 12 flows < 90 % (was 31).**  All 14 sf flows and the pv
  flows >= 90 %; the 5-s localization spikes are gone (E3/E5/E8/E9/E12 violations ~450 -> ~40).  Left: 6 t2a flows 49 %
  (read flip), 3 occ_grid + 3 occ_out 47-48 %, GID 40/41.  13/13 measured.
  Stamp probe on ES2 (+330 s, 20 s): occ_grid's map and occ_out's cloud come exactly every 200 ms (4.7 Hz) and carry only
  every other obstacle-cloud stamp (94 of 196 shared) -- the grid's exact-time synchronizer fires only on stamps that the
  RAW branch also has, and occ_raw passes only every other concatenated cloud ("X.X.", see TBBIG3_31).  Its input is a
  best-effort 6.5-MB sample (100 x 65 KB datagrams): one lost datagram loses the cloud -> suspected socket-buffer overflow on
  occ_raw's reader (ES2 UdpRcvbufErrors 19.8 M since boot).  (The raw topic itself was not probed: Git Bash rewrote the
  first "/perception/..." argument -> MSYS_NO_PATHCONV=1 from now on.)
* Change (this round only): **big3z = big3x table (consistent reads on equal-period edges) + ES2 core split**; full deploy
  (GCL and two shapers change).  Read-only diagnosis: `ss -uamp` drop counters on ES2 at +300 s (SS_ES2) + stamp probe incl.
  the raw topic.  Run TBBIG3_33.
* big3z deploy attempt 1 (10-25 05:42) stopped at "PTP rs FAIL": ES1 (grandmaster) and ES2 restarted PTP for their new shapers,
  ES3's shaper was unchanged and skipped; ES3's ptp4l re-locked (51 ns) but phc2sys slewed the system clock back from ~0.4 s
  at its maximum rate (rms 1 s after 50 s).  `systemctl restart tsn-phc2sys` on ES3 -> PASS (22 ns).  tb.py deploy now
  restarts phc2sys on every host whose shaper was skipped whenever the grandmaster restarted.  Attempt 2 (shapers already
  installed, GCL install only) + TBBIG3_33 running.
* **TBBIG3_33 (big3z = consistent reads + ES2 core split): t2a FIXED -- 10 flows < 90 %** (pv x3 89.4 %, occ_grid x3 56 %,
  occ_out x4 51 % incl. aeb 1/3081 = attribution), 13/13 measured, GID 40/41.
  - Socket drops: NONE during the run (ES2 UdpRcvbufErrors unchanged at 19,775,349; no socket with d>0 at +300 s) -> the
    "best-effort cloud lost in the socket buffer" suspicion was wrong.
  - Stamp probe: raw and obstacle downsampled clouds BOTH at 9.9 Hz and they share all 198 stamps, but the grid map only
    5.6 Hz.  Cause = a read RACE: in big3z occ_obs (es2:c4) starts at 1 ms while occ_grid's job (es2:c5) runs 0-20 ms, and
    tt_load's spin_all keeps taking new messages for the whole job -> sometimes the newer obstacle stamp completes a set
    first and the exact-time synchronizer deletes the older incomplete one.  `read_pattern.py --races` (producer publish
    window overlapping a consumer job window) flags 19 such edges in big3z.
  - pv 89.4 %: frames arrive +38 ms (median): pv starts late (planned 6 ms, measured median 7.5) behind bvp, whose WCET is
    3 ms but p99 17.2 ms now that the planners work; pv then misses its 9.4-ms host-shaper window and waits for a later one.
* Fix prepared (ONE new table): `consistent_reads="strict"` -- in the "reads job l-1" mode the producer's new value may become
  visible only after the consumer job's WCET end (local: producer start >= consumer end; flow: arrival >= consumer end);
  local pairs whose WCETs exceed the period are exempt (dc_top 53 + rof_top 72 > 100 ms made the model INFEASIBLE in 2 s --
  found with a deletion-filter minimal infeasible set).  Together with measured per-input WCETs (big3_wcet.json, backup
  .bak_1025b): bvp 18, popt 14, occ_out 35, occ_grid 25, occ_raw 27, det_vox 18, ekf 5, cbm_left 2, shape 6, cluster 25,
  valid 16 (p99 values inflated by batching -- occ_out 120 ms = 3 queued pairs -- were not used).  Solving -> big3za.
* **big3za** (strict consistent reads + raised WCETs + ES2 core split): CP-SAT FEASIBLE (609 s), planned max DA within L for
  all chains; core loads es1:c1 73 %, es2:c4 81 %, es2:c5 70 %.  read_pattern: 0 empty reads; 14 racy edges left, all
  50-ms producer -> 100-ms consumer (or ndt 100 -> ekf 50) -- outside the equal-period rule, consumers timer-driven; the
  grid chain (occ_obs -> occ_grid etc.) is race-free.  Change (this round): full deploy of big3za.  Run TBBIG3_34.
* **TBBIG3_34 (big3za): pv FIXED -- 6 flows < 90 %** (occ_grid x3 54 %, occ_out bvp/soc/mvp 52 %), 13/13 measured, GID 40/41.
  The grid still runs at 5.3 Hz although both inputs share all 198 stamps, i.e. the read race was not the main cause.
  Mechanism (job logs): occ_out (es2:c4, 18 ms) runs 60-110 ms jobs (2-3 queued pairs at ~35 ms); in 1461 of 1731 such
  periods ground (same core, 53 ms) starts > 10 ms late (late median 29 ms, p90 125 ms) and then processes 2 clouds
  (ground 57 % active, exec median 44 ms) -> occ_obs / occ_grid get bursts -> occ_out batches again.  A feedback loop on one
  core (c4 81 % loaded).  Change (this round): occ_out moved to es2:c6 (with its own downstream det chain, not part of the
  loop); re-solve big3zb (strict reads, same WCETs).
* **TBBIG3_35 (big3zb, occ_out on es2:c6): the grid loop is broken -- 3 flows < 90 %** (occ_out -> soc/bvp/mvp 2737/3077 =
  89.0 %), occ_grid flows >= 90 %, grid map 8.8 Hz with every stamp, 13/13 measured, GID 40/41 (aeb).  occ_out is active in
  89 % of releases but its single-pair job now takes 84 ms median (31 ms on cpu 4 in TBBIG3_30): cpu 6 serves NIC queue 2.
  ES2 NIC interrupts (irqbalance inactive, static): TxRx-0 cpu 9 (260 M since boot), TxRx-1 cpu 5 (3 M), TxRx-2 cpu 6 (129 M),
  TxRx-3 cpu 7 (140 M) -- i.e. on the job cores of the c6 / c7 groups and the DDS sibling of c1.
* Change (this round only): ES2 NIC queue interrupts moved to the OS cpus (154 -> 0, 155 -> 8, 156 -> 0, 157 -> 8; runtime
  only, originals in /home/pwh24004/irq_affinity_before_1025.txt on ES2: all "0-1,5-9,13-15", effective 9 / 5 / 6 / 7).
  Same table (big3zb), no deploy.  Run TBBIG3_36.
* **TBBIG3_36 (ES2 NIC interrupts on cpus 0/8): WORSE -- reverted.**  ES2 PTP failed the first preflight (passed after the
  60-s retry), concat itself fell to 70 % active (input from ES3 less reliable), occ_grid 70 %, occ_out 69 %; occ_out's job
  still 83 ms -> the interrupts were not its cause.  Affinities restored exactly (effective 9 / 5 / 6 / 7, list
  0-1,5-9,13-15).  (Side effect worth noting: short chains had 0 violations in this run.)
* occ_out's 80-ms jobs re-examined: in TBBIG3_30 ES1's planners stopped at ...981 s while ES2 ran until ...992 s -- the
  "31 ms in the last 12 s" was exactly the time WITHOUT occ_out's three remote readers on ES1.  Cyclone's Internal/SendAsync
  does not exist in 0.10.4 ("unknown element", tested).  Suspect writer throttling: a reliable writer blocks in write()
  while > WhcHigh (default 500 kB) is unacknowledged; one 1-MB cloud exceeds it and ES1's readers ACK slowly (their DDS
  threads share ES1's FIFO planning core).
* Change (this round only): `Internal/Watermarks/WhcHigh` 8 MB for the BIG3_BIG (cloud) roles (make_cfg.py, knob
  BIG3_WHC_HIGH; accepted by Cyclone, tested) -> deployment big3zc = big3zb + this cfg; table / GCL / shapers identical
  (fast deploy).  Run TBBIG3_37.
* **TBBIG3_37 (big3zc, WhcHigh 8 MB): no help -- reverted next round.**  occ_out still 81 ms per job (throttling is NOT the
  cause); 6 flows < 90 % (occ_grid 66 %, occ_out 65 %).  Since TBBIG3_36 concat itself is only ~68 % active (TBBIG3_34/35:
  92 %) although the schedule is identical (big3zb) and ES3's top pipeline (95-96 %) and the 3-MB cloud's first fragments
  (95.8 %, arrival -28 ms) are unchanged in all four runs.
  ES2 NIC: ALL receive traffic goes to ring 0 (RSS indirection table all 0; UDP hashed on IPs only), ring size 256 of max
  4096 (~3 ms at line rate, a 3-MB cloud is a ~25-ms burst of ~2100 frames), ring-0 interrupt on cpu 9 = since the core
  split also the DDS cpu of concat's group.  Since boot: rx_missed_errors 207,108, IpReasmFails 2,249,730 (a lost
  non-first fragment kills its 65-KB datagram; the capture only sees first fragments, so the flow stays "95.8 %").
  Leftover finding: our bag player outlives the run on ES3 (killed by clean_testbed before the next run, so harmless).
* Change (this round): back to big3zb exactly (WhcHigh reverted) -- reproducibility of TBBIG3_35 -- with read-only counter
  deltas (NET_ES2: IP reassembly / UDP / NIC drops on ES2 and ES3, +60 s -> +420 s).  Run TBBIG3_38.  Next if the deltas
  show ring overflow: ES2 RX ring 256 -> 4096 (ethtool -G; resets the link -> PTP check).
* **TBBIG3_38 (big3zb again, reproducibility): TBBIG3_35 did NOT reproduce** -- occ_grid 69 %, occ_out 68 %, concat 73 %
  (TBBIG3_35: 92 %).  Counters (+60 -> +420 s): ES2 rx_missed +1954, IpReasmFails / IpReasmTimeout +0 -> the NIC ring is not
  losing cloud datagrams (no ring change needed).  concat alternates "X.X." while ALL its inputs arrive: left/right
  pipelines 96 % (they take < 1 ms; the earlier "1 % active" used a 1-ms threshold), top cloud 95.8 %.  concat's jobs:
  p10 0.5 ms (nothing), median 24 ms (one set), p90 50 ms (two sets).  The bag's lidars run at ~9.6 Hz (stamp step 104 ms)
  against the 10-Hz table, so some releases lack a scan and concat publishes through its timeout timer (sim time).
  timeout_sec 0.1 = one period expires right at concat's next job; the bag's start phase decides whether it fires in that
  job or the one after -> the run-to-run lottery (same table: 92 % / 68 % / 73 %).
* Change (this round only): concat timeout_sec 0.1 -> 0.05 (`patch_concat_timeout.py` on ES2 /ws/chain_node.sh, backup
  .bak_concat_to; knob CONCAT_TIMEOUT).  Same table (big3zb), no deploy.  Run TBBIG3_39.
* **TBBIG3_39 (concat timeout 0.05 s): better, not enough** -- occ_grid 79 %, occ_out 78 % (were 69/68); concat 80 % active,
  drifting between 96 % and 54-75 % over 10-s windows, "X.X." in the poor stretches.  Under tt_load a node's sim clock only
  advances when its job processes /clock, so an incomplete set's timeout fires at some /clock update in a later job --
  before or after the next set's clouds, depending on callback order and clock phase.  Incomplete sets come from the bag:
  its lidars run at ~9.6 Hz (scan stamps 104 ms apart) against the 100-ms table, each lidar pipeline misses ~4 % of
  releases independently (the ~95-96 % ceiling of dec_* and the other lidar tasks), so ~12 % of concat's sets lack a cloud.
* Change (this round only): bag played at rate 1.04 (~10 Hz lidars = the period the schedule assumes; all sensors and
  /clock 4 % faster) -- `patch_bag_rate.py` on ES3 /ws/chain_node.sh (backup .bak_bagrate, knob BAG_RATE).  concat timeout
  stays 0.05.  Same table (big3zb), no deploy.  Run TBBIG3_40.
* **TBBIG3_40 (bag rate 1.04): inputs fixed, concat not** -- rof_top 100 %, dec_* / rof_left/right 96-99 %, but concat 72 %
  (occ_grid 71 %, occ_out 70 %; run-to-run spread is large: same setup gave 92 / 73 / 80 / 72 %).  concat's jobs: ~28 %
  publish nothing (0.5-0.7 ms), the rest one set (25 or 48 ms) -- sets are lost although all three clouds are present,
  i.e. the concatenation node's own set / timer logic under time-triggered execution.  Bag rate 1.04 kept.
* Change (this round only): concat timeout_sec 0.05 -> 1.0 (ES2 /ws/chain_node.sh default CONCAT_TIMEOUT, backup
  .bak_concat_to005): the timer cannot fire during normal operation; a complete set publishes as soon as its three clouds are
  processed, an incomplete one is replaced by the next complete set (at most one set lost per missing cloud).  This is the
  3rd attempt on concat's timer; if concat stays < ~95 % the approach changes (concat on the top lidar only).  Run TBBIG3_41.
* **TBBIG3_41 (concat timeout 1.0 s): worse** -- concat 62 % active (p25 0.5 ms, i.e. a quarter of its jobs publish nothing),
  occ_grid 60 %, occ_out 59 %.  Third failure of the "tune concat's timer" approach (0.05 / bag rate / 1.0) -> switch approach.
* Change (this round only): **concat on the top lidar only** (`patch_concat_inputs.py`: input_topics ->
  ${CONCAT_INPUTS:-[/sensing/lidar/top/pointcloud_before_sync]} on ES2, backup .bak_concat_in) -- every top cloud is a
  complete set, published at once, no timer.  The left / right pipelines keep running (their flows stay measured), their
  clouds are just not merged into the concatenated cloud (a parameter of the real Autoware node, no synthetic task).  Bag
  rate 1.04 and timeout 1.0 unchanged (the timer no longer matters).  Same table, no deploy.  Run TBBIG3_42.
* **TBBIG3_42 (concat on the top lidar only): BROKEN RUN, reverted at once** -- the node refuses one input ("Only one topic
  given. Need at least two topics to continue.", no subscription at all) -> no concatenated cloud -> NDT align failed 63x
  ("align server failed") -> EKF never activated -> almost every ES2 flow 0, GID 13/41.  Restored from .bak_concat_in.
* Timing check (big3zb): rof_top finishes ~69-72 ms on ES3, its 3-MB cloud is on the wire ~70-97 ms (the "-28 ms" of the flow
  is the first fragment vs the planned END of transmission), left/right clouds are ready by ~3 ms, concat runs 45-70 ms ->
  all three inputs are present at every concat job, no race.  Yet concat publishes nothing in 20-40 % of its jobs.
* Next run = diagnosis, NO new change: concat timeout 0.1 and bag rate 1.0 restored (the original values; backups
  .bak_concat_to10 / .bak_bagrate104), stamp probe in raw mode (header stamp read from the serialized bytes) on concat's three
  inputs and its output, with a per-message timeline of the first 3 s.  Run TBBIG3_43.
* **TBBIG3_43 (diagnosis, original settings): the cloud from ES3 is LOST IN TRANSIT.**  Stamp probe (raw mode): concat's
  output stamp = the top cloud's stamp (left/right in the same cycle are 60-140 ms newer; top is the last input).  (The probe
  itself slowed rof_top: a second 3-MB unicast copy -> rof_top 129 ms during the window; rof_top spends ~59 of its 69 ms
  SENDING one copy -- 10.5 ms in TBBIG3_42 when concat had no subscription.)  Kernel counters of TBBIG3_38 re-read: ES2's IP
  layer got ~3.7 M fragments / 87 k reassembled datagrams in 360 s, about HALF of what the top cloud alone should deliver
  (~49 datagrams x 45 fragments per cloud at 10 Hz), with 0 reassembly failures and only ~2 k NIC misses -> whole datagrams
  are missing before ES2.  ES3 drops nothing (taprio / pfifo dropped 0, TX dropped 19).  The capture's "95.8 %" only means
  >= 1 datagram of each cloud arrived; concat reads best-effort, so one missing datagram loses the cloud -> concat 55-70 %.
  Switch "Q DROP" since boot (baseline 09:53, `qdrop_baseline_1025.json`): .8 sw0p4 861 k, .8 sw0p5 531 k, .1 sw0p4 401 k,
  .2 sw0p4 275 k -- the ES3 -> ES2 path starts at .8 and ends at .1.
* Next run = measurement, NO change (original settings): Q DROP per port before / after (`qdrop_read.py`, read only,
  outside the run).  Run TBBIG3_44.
* **TBBIG3_44 (measurement): the switches are NOT where the cloud is lost.**  Q DROP over the whole run (1082 s incl. deploy /
  analysis): s8>s7 (.8 sw0p5, first hop ES3 -> ES2) +535, s8>s6 (.8 sw0p4, ES3 -> ES1 path) +7800, s8>es3 +15, every other
  port +0.  535 frames could kill at most ~16 % of the clouds; concat loses 30-40 %.  Flows: occ_grid 71 %, occ_out 70 %, pv
  83 % (pv to look at separately).  Ports <-> links from make_gcl.LINK_TO_PORT.
* Next run = measurement, NO change: FRAG_ES2 -- at +300 s a 10-s capture on ES2 of every frame from ES3 (snaplen 64),
  `frag_check.py` groups the fragments per IP datagram (complete / missing first / missing last / holes, per UDP port), plus
  ES3's TX packet count over the same window.  Run TBBIG3_45 (+ Q DROP deltas).
* **TBBIG3_45 (measurement): the network delivers the clouds intact.**  10-s capture on ES2 of every frame from ES3:
  29.4 k frames/s, 58 k datagrams, **100 % complete on every port** (concat's port 7531: 5685 datagrams, 0 missing first /
  last / holes).  Q DROP +547 on s8>s7 as before.  (The earlier "half the fragments missing" was a wrong expected count.)
  So concat's losses are a TIMING RACE the model does not see: rof_top sends its 3-MB cloud synchronously INSIDE its job
  (10 ms of work + ~59 ms of sending, unshaped -- ES3 has no class rules for IP-fragmenting senders), so the cloud completes
  at ES2 around 60-72 ms, while the model plans the transmission AFTER the job (72-97 ms) and accepted concat at 45-86 ms as
  race-free.  concat really runs 45-~70 ms: whether the cloud completes before or after concat's job ends decides whether a
  set is published -> the "X.X." alternation and the 60-92 % run-to-run spread.
* Fix (model, one change): `testbed_pipeline.SYNC_SEND_SRC` (= make_cfg.BIG3_BIG, read from its source): for flows from these
  senders the strict "not yet" rule uses the earliest possible completion (producer start + flow length) instead of the
  modelled arrival.  For rof_top -> concat this forces concat to end before rof_top's cloud can be complete (concat start
  <= rof_top start - ~17 ms).  Solving -> big3zd.
* Solving the in-job sending rule: (1) with earliest completion = start + transmission time it was INFEASIBLE in 2 s even for
  rof_top alone -- the modelled frame must arrive within the period, so rof_top starts at 0-3 ms, and concat (41 ms) cannot
  end before rof_top start + 25 ms; also the "previous sample available" bound still used the late modelled hops.  (2) Fixed:
  for in-job senders, availability = producer WCET end (+ DDS_RX + GUARD) for both the current and the previous job, and
  earliest completion = WCET end - SYNC_EARLY (15 ms; the send is at the END of the job: rof_top 10 ms work + 59 ms
  sending, actual 67-71 of 72 ms), never earlier than start + transmission.  Feasible for rof_top alone (concat 0 ms,
  rof_top 0 ms) and for all 32 cloud senders (OPTIMAL in 11 s, feasibility run).  Full solve -> big3zd.
* **big3zd** = strict consistent reads + in-job sending rule (all 32 cloud senders) + raised WCETs + ES2 core split + occ_out
  on c6: CP-SAT OPTIMAL (315 s), all chains within L.  concat at 4 ms (ends <= 45 ms WCET, ~29 ms actual) -- before rof_top's
  cloud can complete (rof_top 0 ms, cloud done ~60-72 ms); concat reads the PREVIOUS cycle's cloud, race-free.  Full deploy
  (GCL / shapers change).  Run TBBIG3_46.
* **TBBIG3_46 (big3zd): ALL 41 FLOWS >= 90 %, 13/13 chains measured -- the only failure left is GID 40/41** (f_occ_out_aeb:
  ES3's aeb still reads /tt/none_pc, so the analysis picks another participant's stream).  The race fix worked: the grid and
  obstacle flows are no longer below 90 %.  Deploy PASS (PTP x3, GCL 17/17 0 diffs, phase 0 us).
* Change (this round only): `patch_pcin_es3.py` on ES3 /ws/chain_node.sh (backup .bak_pcin): the placeholders become
  ${PC_IN:-/tt/none_pc} / ${GRID_IN:-/tt/none_grid}; the run table already sets PC_IN for aeb.  Same table (big3zd), no
  deploy.  Run TBBIG3_47.
* **TBBIG3_47 (aeb PC_IN on ES3): GID 41/41 -- but the 4 occ_out flows fell to 83.7 %.**  aeb now subscribes the obstacle
  cloud, so occ_out sends a 4th 1-MB copy from inside its job: occ_out median job 82 -> 108 ms (> its 100-ms period), its
  c6 core-mates' lateness up to seconds.  occ_out's job: ~31 ms of work + ~18-19 ms per remote 1-MB copy; rof_top on ES3
  sends at the same ~50 MB/s (3 MB in ~59 ms).  ES2's egress drops nothing (taprio/pfifo dropped 0, requeues 4281); TX ring
  256 descriptors (a 1-MB copy = ~720 frames), tx-usecs 0.
* Change (this round only): ES2 NIC TX ring 256 -> 4096 (`ethtool -G enp1s0 tx 4096`, runtime, record in
  /home/pwh24004/tx_ring_before_1025.txt) so a job can hand its copies to the NIC without being paced by TX completions.
  The ring change reset the NIC clock (~36 s off, ptp4l does not step again) -> ES2 ptp4l + phc2sys restarted (shaper-script
  order), PTP PASS 72 / 28 ns.  ES3 left at 256 on purpose (a faster rof_top send would complete earlier than SYNC_EARLY
  assumes).  Same table (big3zd), no deploy.  Run TBBIG3_48.
* **TBBIG3_48 (ES2 TX ring 4096): BROKEN RUN, reverted.**  After the ring change ES2's class-6 taprio child queue stopped
  dequeuing (backlog 1000p, dropped 7.3 M) -> every shaped ES2 flow 0, 8 chains unmeasured.  occ_out's job did not shrink
  (median 113 ms).  Ring back to 256, ES2 shaper + rules + PTP reinstalled via deploy (marker removed).  Lesson: a NIC ring
  change silently kills the software taprio's classified queues -- reinstall the shaper after any ethtool -G.
* **Why 2-14 s data ages (per-hop median paths of TBBIG3_47, `--path`):**
  - The SCHEDULE itself already gives E1 ~1.7 s, E2 ~0.77 s, E13 ~0.88 s: recomputing the table's DA with the analyzer's own
    walk (newest producer job ended / arrived before the consumer's start) gives E2 774 ms planned vs 772 measured (every hop
    reads the previous cycle, +47..104 ms per hop), E1 1674, E13 879, E3 155.  The "planned max DA" printed by
    big3_instance (E1/E2 274, E13 279) is WRONG -- bug in `testbed_pipeline.measured_reads_and_da` (to fix).  The --nojld
    solve has NO data-age constraint, and the consistent-read rule puts many edges in "read job l-1" mode.
  - On top: the c6 core (occ_out 108 ms jobs) starves dofr / shape / cluster / valid: E1 mrg2@-701 reads dofr@-2106 (+1.4 s),
    E13 mrg2@-105 reads valid@-1302 (+1.2 s); spikes to 10-15 s.
  - ~1 % spikes of 2-5 s on every chain through sf: the 30-s bag loop re-init.
  - Lower bound sum(WCET)+transmission: E13 449 ms > L 400 (cannot meet L under any schedule), E1 577 vs L 600 (only if all 32
    hops run back-to-back in one pass), E2 360 vs 600 (feasible).
  - User decision (11:40): remove the readers that do not use the obstacle cloud (soc, aeb: use_pointcloud(_data)=false).
* ES2 repaired (deploy big3zd with ES2's marker removed): shaper + 176 rules reinstalled, all queues empty, PTP PASS x3,
  GCL unchanged.  TX ring 256 again.
* `testbed_pipeline.measured_reads_and_da` FIXED: the producer search window was absolute [-3 hp, +1 hp); on long chains
  the walk went past -3 hp and the fallback picked a job newer than the consumer.  Now relative to the consumer's
  hyperperiod.  big3zd re-evaluated: E1 1774, E2 774 (measured 772), E13 979, E4 540, E6 356, E3 155 ms.
* Next round = the occ_out fix (user-approved part + what it forces):  occ_out readers soc / aeb removed (instance edges and
  their PC_IN; both run with use_pointcloud(_data):=false) -> occ_out sends 2 copies (~31 + 2 x 18 = ~67 ms);  occ_out alone
  on es2:c6, WCET 80 ms (90 is infeasible: the model delivers the frame after the job within the period, 90 + 8.6 ms
  transmission + hops > 100);  det chain cluster / shape / dofr / valid moved to es2:c4 (95 % WCET, ~55 % measured).
  Backups big3_instance.py.bak_1025c, export_big3.py.bak_1025c.  Solving -> big3ze.
* **big3ze** solved: CP-SAT OPTIMAL (246 s) with occ_out WCET 80 alone on es2:c6, det chain on es2:c4 (95 %), soc / aeb no
  longer read the obstacle cloud (39 flows).  Corrected planned max DA: E1 1874, E13 976, E2 774, E4 538, E6 358, E7 200,
  E3 155 ms (E1 / E2 / E13 above L by construction: no DA constraint in the --nojld solve).  Full deploy, run TBBIG3_49.
* Data-age lever prepared: `testbed_pipeline.schedule(..., prefer_same_cycle=edges)` (PREFER_W = 1e7 per previous-cycle read
  on those edges, above the compact start-time term; `big3_instance.py --prefer-chains` = all chain edges).  Solved on the
  big3ze instance: **big3zf** OPTIMAL in 96 s, planned max DA E1 1874 -> 1094, E13 976 -> 720, E2 774 -> 594 (< L 600),
  E4 538 -> 326, E6 358 -> 248, E3 155 -> 57, E11 94 -> 6 ms.  E13 cannot reach L 400 (sum WCET + transmission 469 ms).
  Table saved as tb_big3_nocheck_nojld_big3zf.json; to be deployed after TBBIG3_49 (one change per round).
* **How far can E1 go down in this model?** (`compact_flows` added to `schedule`: FLOW_W per us of first-hop -> last-hop time
  of chosen flows.)  Same instance as big3ze, strict reads + in-job sending rule, previous-cycle penalty on all chain edges:
  A (= big3zf idea) E1 994 / E2 594 / E13 720 / E4 326;  B (+ chain flows compacted) identical -- frame waiting in switches
  does not change which producer job a consumer reads here;  C (+ WCETs = measured p99 x 1.1, only lowered: dc_top 53->35,
  concat 41->32, ground 37->28, cbm_top 28->18, track 12->4, ...) E1 907 / E2 507 / E13 612 / E4 239 ms.  E1's WCET sum
  597 -> 522 ms; even then ~350 ms of waiting remains (32 tasks with fixed 100-ms slots on shared cores).
  Facts for the user (10-25 noon): HP 100 ms; 7 tasks at 50 ms (imu, vvc, gyro, ekf, sf, t2a, ctrl), 56 at 100 ms; E1 = 31 x
  100 ms + ctrl.  Earlier instances (BIG / BIG2) used L = sum of distinct periods (alpha 1); BIG3 uses alpha 4.  Of the 63
  tasks 20 do heavy work every cycle, 35 light (incl. tiny < 0.3-ms jobs), 8 practically idle (evls, ldc, cv, omtm, aeb,
  gate, pe, sd: no vehicle in the bag-driven setup) -- chains through them (E9, E10) measure schedule timing, not data.
* E1's floor: variant C with the previous-cycle penalty ONLY on E1's edges -> E1 908 ms (= C's 907), others worse (E2 708,
  E13 812, E4 418).  The optimal E1 path crosses 9 cycle boundaries (dec_top at -9 hp ... gate at 0).  => With this task set,
  placement and periods E1 cannot get below ~900 ms; L 600 needs a structural change (relax L / split the chain / faster
  periods) -- user to decide.

### 6.8 BIG3 PASS (10-25 12:14, TBBIG3_49, deployment big3ze) -- testbed left DEPLOYED with big3ze
* **`big3_verdict` PASS:** 13/13 chains measured in >= 90 % of the analysed cycles, 39/39 flows >= 90 %, 39/39 streams
  matched by the producer's GUID prefix.  Deploy PASS (PTP x3, GCL 17/17 0 diffs).
* Measured = planned now: E1 med 1772 (planned 1874), E2 772 (774), E13 973 (976), E4 488, E6 256, E3 153, E7 99, E11 93 ms;
  E1 max 2.3 s (was 14.8 s), E13 max 1.6 s (was 13.2 s).  Remaining spikes (2-5 s, ~1 % of cycles) on chains through sf =
  the 30-s bag loop re-init.  E1 / E2 / E13 are above L by construction (--nojld solve has no data-age constraint).
* occ_out alone on es2:c6: median 59 ms, p99 97 ms (2 remote copies), 98 % active, no lateness; det chain on es2:c4 85 %
  active (was 13-16 %), lateness <= 12 ms.
* What made it pass (in order): vs Analytical smoother (pv), start-pose DIRECT re-init (sf), consistent reads (t2a), ES2 core
  split (DDS threads on the sibling), occ_out off ground's core, strict reads + in-job sending rule (concat race), aeb PC_IN
  (GID), soc / aeb readers removed + occ_out alone with WCET 80 (occ_out flows).
* Ready, not deployed: big3zf (chain preference: planned E1 1094 / E2 594 / E13 720).  E1's floor in this model ~907 ms
  (measured-p99 WCETs + chain preference), E13 >= 469 ms > L 400: meeting L for E1 / E13 needs a structural decision
  (relax L, split chains, or faster periods).

## 7. DAG scale-down (10-25 13:00, user decision: "改 DAG 是最关键的"; L = alpha * sum of distinct periods must make sense at alpha <= 2)
Motivation (6.8): E1 = 32 tasks, WCET sum 597 ms, floor ~907 ms in this model vs L 600; E13 >= 469 vs 400.  Most of the
WCET is per-process copying/parsing of MB-sized clouds (each DDS hop serialises + reassembles + converts the whole cloud).
Plan: A tt_load multi-component mode (one process, several components, intra-process comms, one job thread runs the
pipeline in order) -> B top-lidar pipeline dec_top..rof_top as ONE task, single-host test on ES3 (bag + this process,
minutes, no deploy) -> C other pipelines -> D drop the 8 idle nodes, chains by function -> E instance/export/analyzer ->
F solve (strict + prefer-chains), one full run.  Cross-host edges rof_top->concat and occ_out->planners stay (link load
must not drop below ~30 %).  Event-driven nodes stay event-driven (user: no hard-periodic mode).
* **A done (13:00):** `tt_load.cpp` group mode (`--group <table> <run_s> [--log] -- lib class [--name=n] args -- ...`),
  one ClassLoader per library, every node on one executor, `use_intra_process_comms(true)` (TT_INTRA=0 off), TT_CLIENT_THREAD
  per node; single mode byte-for-byte the same path.  Built on ES3 (`build_ttload.sh`, 4 s; backup tt_load.bak_1025).
* **B, first runs (`lidar_group_test.sh group|split 90` on ES3: vehicle-TF launch + imu + vvc + bag + pipeline, probes
  the final topic only):** group WORKS -- 5 components in one process, all "(intra-process)", one 100-ms job, exec median
  57-59 ms, p99 107, 99 % active.  Measurement artefacts fixed on the way: `set -u` breaks the ROS setup scripts; split
  mode's single-mode argument order; a 2nd bag player (the deployed run's, outlives its run) + the children of killed test
  launches were still alive -> two interleaved stamp sequences 734 s apart = "18 Hz"; the bag shared cpu 2 with dec_top
  (104 ms).  Script now kills those leftovers (all ours inside ttdev) first; bag on cpu 1.  Rerunning split + group.
* **B RESULT (13:20, clean runs, test cfg = dec_top.xml with auto index):** split (5 processes, 1 DDS hop each, local
  probe as the only remote reader) dec 9.2 / cbs 14.9 / cbm 9.3 / dc 21.2 / rof 8.0 ms median = 62.7 ms of compute, output
  9.5 Hz;  GROUP (one process, intra-process) 28.8 ms median, p99 57.5, max 62, 94 % active, output 9.6 Hz with every stamp
  distinct (= the bag's lidar rate).  => intra-process comms work, 2.2x less compute, 4 fewer slots / hops.  Caveat: in the
  deployment rof_top's 3-MB send to ES2 costs ~59 ms inside the job -> the merged task would be ~88 ms median (p99 may
  exceed 100): to be measured in a 2-host test; fallback = 2 tasks (dec..dc ~21 ms + rof 67 ms).
* `group_node.sh` (component lists, `lidar_top|left|right`) + role `g_<group>` in chain_node_big3.inc written (not deployed).
* **B/C lidar (13:35): all three lidar groups together on ES3 (`lidar_group_test.sh all3`, via group_node.sh):** lidar_top
  28.9 ms median / p99 57, lidar_left 1.4, lidar_right 1.3 ms; outputs 9.5-9.9 Hz, distinct stamps.  => lidar_left/right
  move WHOLE to ES3 (today dec_* on ES3, cbs..rof on ES2; the cross-host bytes stay the same: rof_* output ~ dec_* output).
* tt_load: per-component fallback -- a component whose constructor rejects intra-process comms (transient-local
  subscription: map / route readers) is re-created without it (`--nointra` = explicit opt-out).  Building on ES2 + ES3.
* **ES1 requires a Tailscale login again (13:35, "Tailscale SSH requires an additional check")** -> continuing on ES2 / ES3;
  the ES1 planning group (bpp..pv) and the ES1 build wait for the login.
* **E drafted (13:30, `BIG3_GROUPED=1` block in big3_instance.py):** 16 tasks (g_lidar_top/left/right on ES3, imu vvc gyro
  ekf sf t2a ndt g_loc g_grid occ_out g_det on ES2, g_plan on ES1, ctrl on ES3), 17 flows / 13 local edges, idle nodes
  dropped, chains by function P1 perception, P2/P7 localization (top / left lidar), P3 imu, P4 objects->planning->control,
  P5 velocity, P6 pose->planning, P8 grid->planning, E2E (reported separately); L = alpha * sum of distinct periods.
  Placeholder WCETs (g_lidar_top 90 incl. the 3-MB send, g_grid 60, g_loc 20, g_det 40, g_plan 35, occ_out 55) ->
  `big3/group_wcet.json` overrides them once measured.  At alpha 2: P1 L 200 vs WCET sum 245 (the send inside
  g_lidar_top's job is the problem), E2E L 300 vs 284; everything else fits.  Link load stays 27 % (3-MB cloud ES3->ES2).
  Also: group roles registered in testbed_pipeline (ROLE + participant indices, es2 max 100), analyzer merges all "node:"
  lines of a group log (one participant per process).
* ES2 single-host test, 1st run (`es2_group_test.sh`): lidar_top 22.5 / left 1.2 / right 1.6 ms, g_loc 14.6 ms (31 % active
  = only when a new concat cloud arrived), but g_grid 416 ms per job: occ_grid looks up map -> base_link, which only the
  EKF provides (217 "map does not exist"), the lookup timeout dominated the job and concat published in bursts.  Harness
  now publishes a static identity map -> base_link; rerunning.
* **ES2 single-host test, 2nd run (static map tf; 13:40):** g_grid (concat+obs_crop+ground+occ_raw+occ_obs+occ_grid)
  38.7 ms median / p99 47.8, 98 % active (the 6 single nodes summed 26+8+21+14+3+19 = 91 ms); g_loc (3 nodes) 7.2 / 10.5
  (was 9+8+0.4 = 18); occ_out 6.4 / 37 (no remote reader here; +~18 ms per 1-MB copy in the deployment); lidar_top 22.3 /
  30; all outputs ~10 Hz with distinct stamps.  `big3/group_wcet.json`: g_lidar_top 90 (3-MB send inside the job, to be
  measured in a 2-host run), g_grid 53, g_loc 12, occ_out 55, lidar_left/right 3, g_det 40 / g_plan 35 (placeholders: need
  localization / ES1).
* First grouped solve: "table inconsistent" -- g_lidar_top WCET 90 + the modelled 24.7-ms train AFTER the job > 100-ms period.
  Model fix (tsn_merge.build + schedule send_at_finish): for SYNC_SEND_SRC producers the frame train ENDS with the job
  (first hop >= start + C - length), because the send is inside the job (3-MB cloud: ~30 ms compute + ~60 ms send).
* **F, first grouped solve (13:50, `tb_big3g_a2.json`, deployment big3g):** 16 tasks, OPTIMAL in 3 s (was 250-600 s).
  Planned max DA / L: P1 295/300 (alpha 3), P2 363/450 (3), E2E 416/450 (3), P3 19/50 (alpha 1), P5 18/50 (1), P4 161/300,
  P6 154/300, P7 263/300, P8 204/300 (alpha 2).  Per-chain alpha = `CHAIN_ALPHA` in big3_instance (grouped block): P1 / P2 /
  E2E cannot meet alpha 2 because their WCET sums alone exceed it (P1: 90 + 53 + 55 + 40 = 238 > 200; the 90 of g_lidar_top
  is 30 ms of compute + ~60 ms of sending the 3-MB cloud inside the job).  Where the DA goes (P1): lidar [0,90] cycle 0 ->
  g_grid [12,65] cycle 1 (cloud complete ~+97) -> occ_out [0,55] cycle 2 (55 ms do not fit after 65) -> g_det [55,95].
* **TBBIG3G_1 (14:00, two-host ES2+ES3 run of big3g via es23.py, 300 s): the groups run with real localization.**  p99 /
  median: g_det 52 / 30 ms (77 % active = the bag's 9.6 Hz + loop restarts), g_grid 60 / 37, g_loc 16 / 6.5, occ_out 16 / 6
  (no ES1 reader yet: +~18 ms per remote copy), ndt 53 / 14, lidar_left 8.5 / 4.3, lidar_right 7.4 / 3.8, BUT g_lidar_top
  107 / 87: the 3-MB send to ES2 (~60 ms) inside the job exceeds the 100-ms period at p99.  Fix: g_lidarpre_top = dec..dc
  (one job, ~22 ms) + rof_top as its own task (the existing single role, 72 ms, in-job sender) -- one more local hop on ES3,
  otherwise as before.  group_wcet.json from this run (p99 x 1.1): g_grid 66, g_loc 18, g_det 58, left 10, right 9,
  occ_out 40 (18 + one remote copy), g_lidarpre_top 33, rof_top 72.
* Grouped solve with the split (14:10): strict reads on EVERY equal-period edge were INFEASIBLE (minimal set rof_top->g_grid,
  g_grid->g_plan, occ_out->g_plan, occ_out->g_det) -> strict only for g_grid's inputs (concat synchronises three clouds
  from other processes; occ_grid's pair is inside g_grid now), plain consistent elsewhere (`tp.STRICT_FILTER`).  Then the
  pre (28) + rof (72) pair could not share a period (the 24.7-ms train must end inside it: rof <= 27 ms) -> rof read the
  previous cycle (+100 ms on P1).  g_lidarpre_top WCET 26 (its p99 ~25): pre [0,26] rof [26,98], OPTIMAL in 2 s,
  planned DA / L: P1 298/300, P2 360/450, E2E 416/450, P3 16/50, P4 176/300, P5 16/50, P6 157/300, P7 260/300, P8 204/300
  -- all within L.  Two-host run TBBIG3G_2 (es23) to confirm the split lidar jobs.
* **TBBIG3G_2 (14:20, two-host, split lidar):** rof_top 65.8 / p99 67.8 (WCET 72 OK), g_lidarpre_top 24.3 / p99 48.7 (WCET
  26: the p99 tail to be classified -- loop-restart spikes vs. steady), g_grid 37 / 60, g_det 32 / 53, g_loc 6.5 / 14,
  occ_out 6 / 14 (no ES1 reader), ndt 12.5 / 54, lidar_left 4 / 8, lidar_right 4 / 7.
  g_lidarpre_top tail: p95 25.2, 29 of 1744 jobs (1.7 %) at 35-64 ms, scattered over the 30-s loop (not only restarts).
  Kept WCET 26 (pre [0,26] + rof [26,98] is the only placement that keeps both in one period): in those ~2 % of cycles rof_top
  starts before pre has finished (separate cores) and reads the previous cycle's cloud -> +100 ms of DA on P1/P2/E2E for
  that cycle only; the median criterion is unaffected.  g_det is bimodal (15 / 50 ms; WCET 59 covers it).
* **STATE 14:25 -- everything left needs ES1 (Tailscale login pending since 13:35):** (1) fetch the planning roles
  bpp..pv from ES1's tools/chain_node.sh and write `g_plan` in group_node.sh (union of their args; PERC_IN / VS_IN /
  CRUISE_IN / OPM / BVP_MODULES come from export EXTRA), (2) build tt_load on ES1 (docker cp + colcon in
  /exp/distributed_tt/ws, package dist_tt), (3) `patch_group_dispatch.py tools/chain_node.sh` + group_node.sh next to it,
  (4) `tb3.py deploy big3g` (full: new flows -> new GCL / shapers / rules), (5) `tb3.py run big3g 480 TBBIG3G_3` with
  captures + big3_verdict, (6) the planned-vs-measured DA table (analysis.txt + tb.json) and the link utilization.
  ES2 / ES3 are ready (tt_load with group mode + fallback, group_node.sh, g_* dispatch, tables/cfg of big3g pushed; the
  deployed GCL / shapers are still big3ze's).
* **CORRECTION (14:00): "all within L" above used alpha 3 for P1 / P2 / E2E -- that does NOT meet the alpha <= 2 criterion.**
  At alpha 2 (current schedule): P1 298 / 200 (impossible for ANY schedule: WCET sum 262 > 200), P2 360 / 300 (WCET sum 231:
  a scheduling issue, the --nojld solve ignores DA), E2E 416 / 300 (reported separately); P3 16 / 50 and P5 16 / 50 meet
  alpha 1; P4 176, P6 157, P7 260, P8 204 meet 300.  Candidate re-segmentation of P1 on the same schedule: S1 sensing
  (pre -> rof -> g_grid) 178 / 200, Q1 perception (g_grid -> occ_out -> g_det) 186 / 200 -- asked the user.
  Link load: 27.2 % on ES3 -> ES2 (was 29.6 %): left / right now send the 150-KB filtered clouds instead of the 300-KB raw
  ones -> below the 30 % floor of the loop prompt; fix = decoders stay on ES3, cbs..rof of left / right on ES2.
* **USER RULING (14:25): network time must not be inside execution time.**  Capture split of rof_top's ~70-ms job (TBBIG3_45
  frag.pcap on ES2, 94 clouds, `scratchpad/cloud_wire.py`): job start -> first frame at ES2 10.3 ms (compute), first -> last
  frame 59.3 ms, of which the 3.18 MB need 26.5 ms at 1 Gb/s, last frame -> job end 0.2 ms.  Per 64-KB datagram the 44
  frames take 1.14 ms (line rate 0.54), gaps between datagrams 0.035 ms; ES3 rx PAUSE (xoff) = 0; 322 egress tc filters on
  ES3 enp1s0.  => the send runs in the job thread (Cyclone synchronous write) and ES3's TX path runs at half line rate.
  The SYNC_SEND_SRC rule and today's "train ends with the job" change only model around this; the right split is
  execution = compute + hand-off, network = frames on links.  Proposed fix (not started, waiting for the user):
  (1) Cyclone `Internal/SendAsync` (sending on Cyclone's send thread, pinned off the job core), (2) line-rate TX path
  (suspect: every non-first IP fragment walks all 322 tc filters).  Loop stopped by the user's interrupt.
* Send path facts (14:40): BIG3_BIG senders use MaxMessageSize 65500 / FragmentSize 65000 (one 65-KB UDP datagram per RTPS
  fragment, 49 per 3.18-MB cloud, 44 IP fragments each) and SocketSendBufferSize min 16 MB (ES3 wmem_max 64 MB) -> the socket
  buffer is NOT what holds the job: the per-frame transmit work (IP fragmentation, egress tc chain, taprio enqueue, driver)
  runs inside sendmsg in the job thread at ~26 us per frame (line rate 12 us).
* **CORRECTION (14:55): ES3 has 161 egress filters, not 322** (`tc filter show` prints two lines per filter).  All flower,
  ONE FILTER PER PREF (161 prefs) -> the kernel walks them in pref order, each doing its own header dissection + compare:
  prefs 1190-1300 2 x (dst ip + udp + dst port -> prio 7); 1200-30116 154 x (dst ip + udp + dst port -> prio 5: the DDS
  ports of every participant on the other hosts); 31001-31050 3 x (dst ip only -> prio 5: per-host catch-all);
  49151-49152 2 x (dst ip + proto -> prio 6).  No prio-3 (class 6) rule on ES3.  A non-first IP fragment of the cloud has
  no UDP header -> passes ~158 filters before the dst-ip catch-all; at an estimated 0.1-0.2 us per flower instance that is
  16-32 us per frame, matching the measured 26 us.  Not yet measured directly (perf on a test send would confirm).
* ES3 filter list in detail (15:05, deployed big3ze): 152 x (dst ES1/ES2 + discovery port 7410+2i -> PCP 5), 2 x (data
  port -> PCP 5), 2 x (ES1 port 7999 probe -> PCP 7), 3 catch-alls (dst ES1 / dst ES2 / multicast -> PCP 5), 2 lab
  defaults at the end (-> PCP 6, never reached).  No application flow is classified on ES3 (all its senders are point-cloud
  senders -> class 5).  The 152 discovery-port rules give the same class (5) as the per-peer catch-all behind them (left
  over from before the catch-all, 10-20): removing them changes no frame's class and would cut a non-first fragment's walk
  from ~158 filters to ~5.  Candidate for a single-host test of the half-rate send; not done (waiting for the user).
* 16:12: ES1 reachable again (ssh + sudo -n ok, ttdev running).  Plan agreed with the user (A perf check of the half-rate
  send, remove the 152 redundant discovery-port rules, B SendAsync with the send thread off the job core, C re-measure
  WCETs without sending + standard network model + re-solve, D short runs (bag starts after a discovery check, route goal
  precomputed, ~25-s window in lap 2), E ES1 g_plan, F keep >= 30 % link load, G full run).  New loop prompt issued.

### 7.1 Network time out of the execution time (loop of 10-25 16:15)
* **A DONE (16:30): the half-rate send was the egress filter walk; fixed, line rate on the wire.**  Test sender on ES3
  (`send_test.py`: 49 UDP datagrams x 65072 B = 3.19 MB = 2156 frames to ES2 port 9999, the same shape as rof_top's cloud):
  - before: 57.4 ms per burst, 26.6 us per frame (rof_top in TBBIG3_45: 26 us -> the DDS path adds nothing);
    `perf record -g`: 76 % of the sender's CPU in fl_mask_lookup 20.6 % + fl_classify 20.1 % + rhashtable_jhash2 18.9 % +
    __skb_flow_dissect 13.9 % + __tcf_classify 2.9 % -- one flow dissection + mask hash per flower instance, ~158 per frame.
  - deleted the 152 discovery-port -> PCP 5 rules on ES3 live (38 stale at prefs 1200/1211-1247 left by an older
    generation outside the `del` range + 114 current at 30001-30115; backup /root/tc_egress_before_1025_162056.txt);
    9 filters left (2 probe -> PCP 7, 2 observer -> 5, 2 per-peer catch-alls + multicast -> 5, 2 lab defaults -> 6).
    Every frame keeps its class (the catch-all behind them gives the same PCP 5, no skbedit).
  - after: 3.2 ms per burst, 1.7 us per frame -- but the 1000-frame pfifo child of taprio tc2 (100:4) dropped 421 frames
    in 20 bursts (the host now hands frames over ~7x faster than the wire takes them).  Children 100:3/100:4 -> pfifo
    limit 4096: 4.4 ms per burst, 1.9 us per frame, 0 drops; capture on ES2: every burst 26.4 ms first -> last frame
    (line rate 26.5), 2156/2156 frames, 0.550 ms per 44-frame datagram (line rate 0.541).
  - permanent: make_cfg.py `DISCOVERY_RULES` (default off; =1 restores) + `del` range 1200-1299 (stale rules);
    make_host_tas.py `on` sets the two always-open children to pfifo limit 4096.  ES1 / ES2 get both at the next deploy.
  - consequence for B: with this path a synchronous publish of 3 MB returns after ~4 ms (frames queued in the qdisc), so
    most of the "sending inside the job" is already gone without SendAsync -> measure rof_top's job time first (es23).
* **Real clouds after A (TBBIG3G_3, es23, 10-s capture on ES2 at +215 s, per sending socket; `burst_by_sender.py`):**
  rof_top -> g_grid (port 7607): 26.1 ms first -> last frame, 2106 frames / 48 datagrams, 0.557 ms per datagram (line
  rate 0.541) -- before (TBBIG3_45, to concat 7531): 59.3 ms, 1.136 ms per datagram.  Left / right clouds: 1.2-1.3 ms,
  ~91 frames each.  Only 70 top clouds in 10 s (TBBIG3_45: 94) -> check the job logs.
* **E (ES1) partly done (16:45):** ES1's tt_load.cpp was identical to the single-mode base (md5 0836880b) -> replaced by
  the group version (md5 94914f78, same as ES2/ES3), built in ttdev with WS=/exp/distributed_tt/ws (binary 99240 B, old
  kept as tt_load.bak_1025); `group_node.sh` (+ `plan` = bpp bvp ebs popt mvp cruise ss vs pv soc, default node names
  because cruise / vs / pv remap their absolute private names; `set -f` against [..] globbing; WS default per host) in
  /exp/distributed_tt/tools; g_* dispatch added to ES1's chain_node.sh (backup .bak_group).  g_plan not yet tested.
* Housekeeping seen: ~2000 zombie processes in the ttdev containers of ES1 and ES3 (never reaped; harmless so far);
  the bag player of an es23 run kept looping after the run (es23 does not clean up at the end) -> killed 16:20.
* **B (17:10): goal reached by A, SendAsync NOT enabled.**  TBBIG3G_3 (es23, lean ES3 filters): rof_top job median 65.8 ->
  11.4 ms, p99 67.8 -> 24.1 ms; lidar left / right 4.1 / 3.7 -> 1.9 / 1.5 ms.  The job ends after handing the cloud to the
  host queue (~4 ms for 3 MB); the rest goes out at line rate after the job.  SendAsync would only move those ~4 ms of
  local hand-off (local processing) off the job core -- not needed.
* New finding in TBBIG3G_3: rof_top found NO new cloud in 17 % of its jobs (TBBIG3G_2: 3 %) and processed two the next
  cycle.  rof_top started 1.4 ms after g_lidarpre_top's actual end (WCET forced to 26, p99 48.6), and the 5-MB cloud
  between the two processes needs 1-2 ms to be read and reassembled by rof_top's receive thread (same core, normal
  priority).  -> WCET back to the measured p99 x 1.1 (54) + `testbed_pipeline.LOCAL_GUARD` 2 ms on >= 1-MB local edges.
* **E: g_plan verified on ES1 (17:05)** in the BIG2 single-host closed loop (`big2_local.sh`, table big2_local_gplan.csv =
  big2_local_core1 with the ten planners replaced by g_plan 100:12, TT_SPIN_ALL_MS=90): the car drove lap 1 and into lap
  2 on g_plan's trajectories.  7 of 10 members fall back to non-intra (transient-local map / route subscriptions) but the
  chain still completes in one job (in-process DDS delivery is synchronous at write time): median 33.0 ms, steady p99
  41.5 -> WCET 46 (inputs are BIG2 dummies; real perception / clouds will cost more -> re-measure in the full run).
* **C (17:20): standard network model + measured WCETs.**  Removed: the "train ends with the job" lead (tsn_merge.build,
  schedule) and, for the grouped instance, the SYNC_SEND_SRC rules (BIG3_SYNC_SEND default 0 when BIG3_GROUPED).  Added:
  LOCAL_GUARD (above), UNSHAPED_SRC (class-5 frames may be visible from producer start + train length -- used by the
  strict "not yet" rule only), and a chain-span objective term (DA_SPAN / DA_W=100 on the equal-period edges of the
  judged chains).  WCETs (TBBIG3G_3 p99 x 1.1): g_lidarpre_top 54, rof_top 27, left 4, right 3, g_grid 66, g_loc 19,
  occ_out 20 (16 + estimated 1-MB send to ES1), g_det 59, ndt 58, g_plan 46.
  Solve (alpha 2): P1 335/200 (WCET sum 226 > L), P2 416/300 (lower bound ~311: 230 WCET + 27 ms cloud + up to one ekf
  period of staleness) -> split by function at the grid as agreed for P1, extended to P2: S1 sensing (pre -> rof ->
  g_grid), Q1 perception (g_grid -> occ_out -> g_det), Q2 localization (g_grid -> g_loc -> ndt -> ekf -> sf); P1 / P2 /
  E2E report-only.  Result: Q1 176/200, Q2 257/300, P3 16/50, P4 196/300, P5 16/50, P6 157/300, P7 266/300, P8 213/300,
  but S1 223/200.  S1's floor under the model is 266 - (100 - C_pre) = 220: g_grid (66) must start in [0, 34], the
  cloud train must end inside the cycle (rof ends <= 75), so the chain wraps twice; only a smaller C_pre helps.
* **Why C_pre is 54 (median 24.5): double scans.**  Histogram: 20-30 ms 1743 jobs, 45-55 ms 29 jobs (1.6 %, exactly 2x);
  24 of the 30 follow an empty job and they recur every ~27 cycles = the beat of the 9.6-Hz bag against 10-Hz releases:
  a scan lands just after a release, waits a cycle and is decoded together with the next one.  The model reads the latest
  value, so decoding the stale scan is wasted work -> tt_load `TT_LATEST_ONLY=<topics>`: at each release only the newest
  queued message of those subscriptions is handed to the callback (built on ES3 17:48; ES2 / ES1 building), set for
  g_lidarpre_top's /sensing/lidar/top/velodyne_packets.  Expected C_pre ~31 -> S1 floor ~197 <= 200.  Next: es23 run
  TBBIG3G_4 with the new schedule (pre 100:46, rof 100:45) to measure.
* **TBBIG3G_4 (17:58, latest-only decoder input + schedule with C_pre 54): the double scans are gone.**  g_lidarpre_top
  p99 48.6 -> 26.2 ms (one job at 65 ms left; histogram 20-30 ms), latest_only_dropped = 21 stale scans over the run;
  rof_top p99 24.1 -> 13.3 ms and active 76.6 % = its producer's (no missed clouds with the 2-ms local guard and the
  later slot).  WCETs: pre 29, rof 15, g_grid 65, g_det 60, g_loc 16, ndt 60.  Re-solve: every judged chain within L --
  S1 154/200, Q1 163/200, Q2 243/300, P3 16/50, P4 196/300, P5 15/50, P6 157/300, P7 250/300, P8 199/300 (report only:
  P1 252/200, P2 332/300, E2E 388/300).  Link load 27.2 %.
* **F (18:05): link load back to 29.6 %.**  Left / right decoders stay on ES3 as single tasks (dec_left / dec_right, latest
  only on their velodyne_packets), their filters cbs..rof run on ES2 as groups g_lidarpost_left / right (es2:c4, with
  g_loc): the ~300-KB raw clouds cross ES3 -> ES2 (2 new flows; the 4 imu / vvc -> lidar-group flows to ES3 and the 2
  filtered-cloud flows disappear: 13 flows, 20 local edges).  TBBIG3G_5: dec_left / right p99 1.1 / 1.0 ms, lidarpost
  left / right 1.2 / 1.6 ms (WCET 2 each); all chains within L (P7 253/300).
* **D (18:15) deployed for the grouped instance:** bag role gated by `wait_discovery.py` (ES3 /ws, chain_node.sh patched by
  `patch_bag_wait.py`: BAG_WAIT="--min=20 --quiet=10 --timeout=120", prints "bag: play starts at <UTC ns>"); route3 with
  ROUTE_FLAGS="--engage --goal=89545.979,42385.816,42.865,2.11" (goal learned in TBBIG3_49; big3_route.py now takes
  x,y,z,yaw; ES1 tools updated, backup .bak_1025); analyze_cap `--lap=2` (lap = 29.98 s from the bag start, window 5 s
  after the jump .. 1 s before the next, ~24 s; ES1 /home/ubuntu/analyze_cap.py updated, backup .bak_1025) and
  tb3.ANALYZE_EXTRA adds it for BIG3_GROUPED; tb3 GID dump once at 55 % of a short run.  Verification run: es23
  TBBIG3G_6, 180 s.
* **TBBIG3G_6 (18:25, es23 180 s, first run with the discovery gate):** "wait_discovery: SETTLED after 34.2 s: 55 nodes,
  165 topics" -> bag at +34 s instead of +150 s; every ES3 lidar task processed from ~+40 s (g_lidarpre_top 24 ms, dec
  1 ms, rof 11 ms per job; latest-only dropped 27 / 37 / 48 stale scans).  (es23's onset table showed them as "never busy":
  its idle baseline is the median job, which is now a busy job -- a reporting artefact.)  BUT the localization watchdog
  big3_reinit only starts calling after --start=100 s (tuned for the old 150-s bag delay): first AUTO init 64 s after the
  bag start, i.e. in lap 3.  Fix: big3_env.sh passes --start=${REINIT_START_S:-100}; big3g sets REINIT_START_S=15.
  Also seen: the first re-init after a jump is AUTO (~3 s align + ~3 s detection) because the start pose is only learned
  from that AUTO result; later jumps use DIRECT (~0.2 s + ~2 s detection).  big3_reinit now logs the full learned start
  pose and accepts --start-pose=x,y,z,qx,qy,qz,qw (big3_env.sh: REINIT_POSE) -> preset it from TBBIG3G_7 so that lap 2's
  re-init is DIRECT too and the lap-2 window keeps ~25 s.  Verification: es23 TBBIG3G_7 (180 s).
* **TBBIG3G_7 / _8 (18:40-19:25, es23 180 s, localization timing):** bag at +34.2 s both times.  The first AUTO init fails
  if it comes in the first seconds of the bag ("align server failed" after 16-20 s even when delayed to 4 GNSS fixes --
  most likely the first NDT align waits for the map tiles); the next call 5 s later succeeds in 2.8 s, at bag +28.5 s,
  i.e. still inside lap 1 (warm-up).  With the start pose given (REINIT_POSE from TBBIG3G_7's learned pose
  89571.156,42301.191,-3.155,q=(-0.008622,-0.001730,0.287559,0.957722)) the lap 1->2 re-init is DIRECT: localized again at
  +34.9 s (jump at +30.0).  Later jumps: DIRECT 2.1-2.5 s after the jump.  -> analysis window = lap 2 from 5 s after the
  jump to 1 s before the next: bag +35 .. +59 s (24 s), `--lap=2,5`.
* **G preparation (19:35):** g_plan / g_det were members of make_cfg.BIG3_BIG (for the large receive buffer), which also made
  them send 65-KB datagrams -> their small flows (g_det -> g_plan objects, g_plan -> ctrl trajectories) were IP-fragmented
  and left unclassified (class 5).  New make_cfg.BIG3_RECV = {g_det, g_plan}: 16-MB receive buffer, 1450-B datagrams ->
  classified again (g_plan -> ctrl class 7, g_det -> g_plan class 6).  Egress filters of the deployment: ES3 5, ES2 38,
  ES1 16 (big3ze: 119 / 328 / 153).  Re-solve unchanged (all judged chains within L, link 29.6 %).
  Full deploy of big3g started 19:37 (TB_IGNORE_PIDS=31236: the user's paper-reading Claude session, idle, never touches
  the testbed -- user statement 10-25).
* **G: DEPLOY PASS big3g (19:55):** tables identical on 3 hosts (f72a10c8); shapers + rules: cnc 11 flow rules / 15 PCP-5,
  es2 33 / 35, rs 0 / 5; PTP PASS x3; GCL attempt 1: 17 enabled, 0 diffs; ES3->ES1 class-7 phase probe ok.  (A third
  idle Claude process of the user's, PID 23136, ignored like 31236.)  Full run TBBIG3G_9: 180 s, captures, lap-2 analysis.
* **TBBIG3G_9 (20:05, first full run of big3g, 180 s, lap-2 window 239 cycles): BIG3 FAIL -- two bugs of mine, both fixed.**
  Judged chains that were measured all had median DA <= L (S1 142.6/200, Q1 160.6/200, Q2 144.2/300, P3 11/50, P5 12/50,
  P7 152.3/300) but P4 / P6 / P8 / E2E were not measured and 3 flows had 0 messages (g_det -> g_plan, g_plan -> ctrl,
  g_grid -> g_plan as matched).  (1) g_plan logged "waiting for dynamic_object" all run: g_det's PUB list had no
  /tt/objects_pred -- group_node.sh gave the prediction component `--name=pred`, but its remaps use the ABSOLUTE private
  names /map_based_prediction/input|output/objects, which only match the default node name -> pred neither read the
  tracks nor published /tt/objects_pred (es23 runs have no ES1 consumer, so it went unnoticed).  Fix: no --name for it
  (as already done for cruise / vs / pv in g_plan).  (2) GID map had only environment nodes ("10 nodes in the GID map,
  0 roles with known prefixes"): gid_dump used the container's default DDS config, whose peer list predates the group
  roles' participant indices (ES2 98-102) -> tb3 now runs it with /ws/cfg/diag.xml (current indices, multicast SPDP).
  Without GIDs the analyzer swapped streams (the 90-KB grid matched to occ_out's flow; the 1-MB cloud did arrive at ES1,
  1374 messages).  Other data from the run: bag at +34 s, PCP capture on ES1 2317 DATA PCP 5 / 15 PCP 7.
* **TBBIG3G_10 (20:40): the pipeline works end to end, the analysis does not attribute it.**  g_det now publishes
  /tt/objects_pred (map_based_prediction under its default name), g_plan no longer waits for objects and runs its chain
  every job (median 33.9 ms, p99 52.4; validator warnings near the goal: "ego pose is beyond goal" at lap ends).  Measured
  judged chains again within L (S1 142.3/200, Q1 160.2/200, Q2 144.2/300, P3 12.4/50, P5 13.4/50, P7 152.2/300) but
  the GID map STILL listed only environment nodes (also with diag.xml), so 0/13 streams were attributed and the flows into
  / out of g_plan were matched to wrong streams -> P4 / P6 / P8 / E2E "not measured", BIG3 FAIL.
  Fix that does not depend on discovery: tt_load prints "participant prefix: <12-byte GUID prefix>" of its process
  (publisher /tt/participant_gid on the inspector node; built on ES3 / ES2 / ES1, 237960 B), analyze_cap adds it to the
  role's prefixes.  Next: full run TBBIG3G_11 (no redeploy: tables / cfg / GCL unchanged).
* **TBBIG3G_11 (21:00): attribution attempt 2 failed** -- every role printed a prefix, but none matched: rmw_cyclonedds'
  publisher GID is the 8-byte instance handle ("cd7425148e7f5b17 00000000"), not the DDS GUID ("0110...").  Same chain
  numbers as TBBIG3G_10 (judged chains within L where measured).  Attempt 3 (different method): tt_load publishes on a
  per-process topic /tt/pgid_<pid> and reads the ENDPOINT GID from the ROS graph (what `ros2 topic info -v` shows = the
  GUID).  Single-host check on ES3: "participant prefix: 0110220f7efe2d1d8ed8ff4f".  Built on 3 hosts (238376 B).
  Full run TBBIG3G_12 next.
* **TBBIG3G_12 (22:16, full run, 180 s, lap-2 window 239 cycles): attribution works, BIG3 FAIL by one message.**  The
  graph-endpoint GID print works (19/19 roles).  analyze_cap then still picked heartbeat / discovery streams for some flows
  -> it now skips a candidate stream with < 30 % of the messages of the busiest stream of the same (ip, port, prefix) and
  the ros_discovery_info writer (entity 00000403).  Re-analysis (`runs/TBBIG3G_12_reanalysis/`, originals kept): 13/13
  streams matched by producer prefix; judged medians all <= L -- S1 142.7/200, Q1 160.2/200, Q2 144.2/300, P3 12.4/50,
  P4 193.2/300, P5 13.4/50, P6 104.7/300, P7 202.1/300, P8 197.4/300 (report only: P1 247.6/200, P2 281.1/300, E2E
  385.4/300).  Only failure: f_g_det_g_plan 215/239 = 89.96 % (< 90 %).  Its RTPS sequence numbers have 0 gaps in the
  window -> nothing was lost on the network; g_det published only 215 times.  The lidar chain delivers less than one
  message per cycle: the bag's top lidar has 11520 scans in 1198.9 s = 9.61 Hz (left / right 11960 = 9.98 Hz) against the
  100-ms table -> g_lidarpre_top active in 226/239 cycles; plus ~7 cycles where concat did not complete (a left / right
  cloud missing) and 3 where occ_out ran one cycle late.  Open: bag rate 1.04 (top lidar = 10 Hz) or count the expected
  messages of lidar-driven flows from the scans actually played -- to be decided.
* **WCETs from the full run, and why they are larger (10-25 ~22:45-23:00).**  group_wcet_from_run on TBBIG3G_12 (p99 x 1.1):
  ndt 94 (was 61), g_det 78 (62), g_plan 58 (46), occ_out 25 (20), g_grid 67, g_loc 14, pre 28, rof 14, ekf 5 (instance 2),
  ctrl 2.  Written to group_wcet.json (backup .bak_1025_g12 = the es23 values); big3_instance.py now takes the small tasks'
  WCETs (imu, vvc, gyro, ekf, sf, t2a, ctrl) from the file too.  Re-solve: every judged chain within L except Q1 261/200.
  testbed_pipeline.CHAIN_L (new): judged chains whose tasks all have period hp (S1, Q1) get L as a HARD constraint (their
  DA is exactly sum(span) + C_sink).  Q1 hard -> INFEASIBLE; Q1 hard without the edge occ_out -> g_plan -> OPTIMAL, Q1
  170/200 (diagnostic knobs BIG3_HARD / BIG3_DROP_EDGES).  Reason: occ_out 25 + g_det 78 > 100 (g_det cannot follow
  occ_out in one period), and occ_out right after g_grid ends after 92 ms, too late for its 1-MB cloud to ES1 to fit in
  the hyperperiod -> lower bound 245.
  **But the larger job times are an artefact of OUR run setup, not of the tasks.**  Busy-job medians, es23 tests (TBBIG3G_7
  / _8) vs every full run (TBBIG3G_9.._12): g_grid 37.6 -> 55.0, g_loc 5.5 -> 9.1, occ_out 5.3 -> 9.0, ndt 13.3 -> 16.5-18.9,
  g_det 49-50 -> 55-56 ms (ES2: 1.1-1.7x); ES3 unchanged (pre 24.2 -> 24.4, rof 11.0-11.8 -> 11.3-11.7).  The full run
  (tb.py) arms the C-state cap pm_latency.py on all hosts; es23 does not.  It writes 0 to /dev/cpu_dma_latency, so every
  idle logical CPU busy-polls (POLL state).  ES2 (i7-11700) and ES1 (i7-7700) have hyper-threading: the job core's sibling
  spins on the same physical core and takes its execution resources; ES3 (i5-8500) has none.  Measured on ES2 core 3
  (fixed Python loop, container, sibling idle): no cap 0.74 s; cap 0 us 1.05 s (x1.42 = g_grid's 37.6 -> 55.0); cap 1 /
  2 / 10 us 0.81-0.82 s (x1.10: the sibling halts in C1_ACPI; the rest is the lower all-core turbo).  ES2's idle states:
  POLL 0 us, C1_ACPI 1 us, C2_ACPI 253 us, C3_ACPI 1048 us -- a 1-us cap still forbids the deep states the cap was added
  for (10-19/20: +100-200 us RX wake-up) but stops the polling.  My mistake: the WCETs were measured (es23, no cap) under
  different conditions than the runs (cap 0).  Proposed next: cap 1 us in pm_latency.py on all hosts, es23 arms the same
  cap, re-measure the WCETs there, re-solve.
* **What-if: some tasks at 200 ms (user question 10-25 evening; offline solves only, nothing deployed).**  Knobs added:
  testbed_pipeline `TB_HP_MS` (hyperperiod, default 100) and big3_instance `BIG3_T200` (tasks whose period becomes 200).
  group_wcet.json restored to the deployed values (.bak_1025_g12; the cap-inflated full-run values are kept in the session
  scratchpad).  Planned max DA / L (alpha 2) and the alpha each chain needs (= DA / sum of distinct periods):
  V0 = deployed (all 100): S1 152/200 (1.52), Q1 167/200 (1.67), Q2 245/300 (1.63), P4 196/300 (1.31), P6 157/300 (1.05),
  P7 253/300 (1.69), P8 201/300 (1.34), P1 254/200 (2.54), P2 332/300 (2.21), E2E 388/300 (2.59); link 29.6 %.
  V1 = lidar + perception + localization at 200 (pre, rof, dec_*, lidarpost_*, g_grid, occ_out, g_det, g_loc, ndt):
  S1 140/400 (0.70), Q1 147/400 (0.74), Q2 314/500 (1.26), P4 385/700 (1.10), P6 257/300 (1.71), P7 322/500 (1.29),
  P8 470/700 (1.34), P1 222/400 (1.11), P2 389/500 (1.56), E2E 545/700 (1.56); link 14.8 %.
  V2 = V1 + g_plan 200: S1 142/400, Q1 147/400, Q2 308/500 (1.23), P4 279/500 (1.12), P6 257/500 (1.03), P7 316/500
  (1.26), P8 364/500 (1.46), P1 224/400 (1.12), P2 385/500 (1.54), E2E 441/500 (1.76); link 14.8 %.
  V3 = only ndt, g_det, g_plan at 200: S1 167/200 (1.67), Q1 157/600 (0.52), Q2 355/700 (1.01), P4 316/500 (1.26), P6
  257/500 (1.03), P7 363/700 (1.04), P8 411/700 (1.17), P1 234/600 (0.78), P2 432/700 (1.23), E2E 488/700 (1.39); link 29.6 %.
  P3 / P5 15-16/50 in all.  Reading: absolute DA goes UP for every chain that leaves the 200-ms part (a slower producer's
  output is reused by faster consumers); only chains inside it get shorter (S1 152 -> 140, Q1 167 -> 147, P1 254 -> 222,
  they fit in one period).  The needed alpha drops mainly because L = alpha * sum(distinct periods) grows with the periods.
  Costs: 5-Hz perception / localization / planning; link 14.8 % if the lidar pipelines slow down (V1/V2, below the 30 %
  rule); 200-ms consumers of 100-ms producers need latest-only inputs (else a job processes two scans); hyperperiod 200 ms
  in the export, host shapers (taprio cycle), analyzer and verdict.  Waiting for the user's decision.
  **User decision: keep every period as it is (no 200-ms tasks).**  The what-if knobs stay in the code with defaults that
  change nothing (TB_HP_MS=100, BIG3_T200 unset).
* **USER RULING (10-25 evening): the chain criterion is MAX data age <= L (every sink job), not the median.**
  big3_verdict.py now fails a judged chain whose measured max exceeds L (report-only P1 / P2 / E2E shown, not judged;
  backup .bak_1025_max).  TBBIG3G_12 under this rule -- measured max / L (sink jobs over L), planned max of the deployed
  table in brackets: S1 292.0/200 (2 of 239) [152], Q1 274.6/200 (20 of 239) [167], Q2 344.2/300 (1 of 478) [245],
  P3 161.5/50 (4) [15], P4 2142.2/300 (83) [196], P5 162.2/50 (4) [16], P6 403.2/300 (3) [157], P7 452.2/300 (12) [253],
  P8 398.4/300 (3) [201]; report only P1 493.4/200 (238), P2 481.1/300 (41), E2E 2334.2/300 (469).  Every judged chain
  fails on max although the plan (WCET) predicts max <= L for all of them -> each violating sink job is a cycle in which
  a planning assumption broke (missing / late input, overrun); to be classified.  Several fall into cycles 767-789 of the
  window (~18-20 s in), i.e. one common event; P4's 2-s tail means ~2 s without new objects.
* **CHAINS REDEFINED (user, 10-25 evening): "from ctrl walk backward along every path to its start, one chain per path",
  on the task graph as drawn (the 7 motion-compensation side inputs imu / vvc -> lidar tasks and vvc -> g_grid are not
  part of any chain) -> 38 chains: T01-T08 (top lidar), L01-L08, R01-R08, I01-I07 (imu), V01-V07 (vvc)
  (`testbed_out/chains_from_dag.py`; big3_instance builds them by default, BIG3_CHAINS=split restores S1/Q1/...).  With
  the side inputs it would be 86 chains (9 ways into g_grid x 8 ways to ctrl + 14).**  Bound (user): L = WCETs + flow
  transmission times of the chain, rounded up to a multiple of 50 ms, plus a uniform margin (chains_from_dag.MARGIN_MS).
  - Re-analysed TBBIG3G_12 (schedule made for the OLD chains) with the 38 chains (`runs/TBBIG3G_12_chains38/`): share of
    job chains over L by margin 0 / 50 / 100 / 150 / 200 ms: 86 / 62 / 39 / 23 / 12 %; at +200 still 6 chains >= 20 %
    (right-lidar chains ~100 ms worse than left: the old schedule only cared for the left lidar, chain P7).
  - Re-solve for the 38 chains (`tb_big3g38.json`, same WCETs, OPTIMAL 2 s): planned max DA needs margin 0 for the 6
    pure 50-ms chains (I01/I04/I06/V01/V04/V06), +100 for 20, +150 for 6, +200 for 6 chains (two 100->50 ms steps or a
    long 100-ms prefix) -> a uniform +200 ms makes every chain's planned max DA <= L.  Right lidar now ~ left lidar.
  - Not yet deployed / run (needs the user's go: new schedule, C-state cap, margin).

## 8. All flows in classes 6/7, 38 chains with our method, deploy and run (loop of 10-26)
User goals: (1) every application flow in class 6/7 (the IP-fragmented point clouds rode class 5); (2) reasonable
data-age bounds for the 38 chains and a schedule, preferably from the method (Generate + Check + CP-SAT, not --nojld);
(3) deploy that schedule and run it end to end.
* 10-26 start: ES1 asks for a Tailscale re-login again ("Tailscale SSH requires an additional check") -> working on
  ES2 / ES3 first (user asked to log in).
* Plan for (1): mark every flow's UDP datagram in netfilter (iptables mangle POSTROUTING, chain TSN_MARK: dst ip + udp
  dport -> MARK = class) BEFORE the kernel fragments it -- ip_fragment copies skb->mark to every fragment -- and classify
  by mark in tc (fw filters before the flower rules: mark 7 -> skb prio 7 + PCP 7, mark 6 -> skb prio 3 + PCP 6).  Then
  the clouds are host-shaped (make_host_tas includes them, class 6/7 children get a large pfifo) and the model's
  UNSHAPED_SRC becomes empty.  iptables 1.8 (nf_tables) present on ES2 / ES3, mangle table empty.
* **(1) classification test (ES3, 10-26):** test chain TSN_TEST marking UDP to ES2:9999, tc fw filter on the mark: two
  3-MB bursts (49 x 65 KB datagrams, 44 IP fragments each) -> iptables marked 98 datagrams, the fw filter matched
  4312 / 4312 fragments.  Implemented: make_cfg.py CLASSIFY_FRAGMENTED (default 1; =0 = old class-5 clouds): chain
  TSN_MARK (one MARK rule per consumer port, mark = class) + fw filters pref 15006 / 15007 (after the RTPS-control u32
  rules, before the per-port flower rules, which stay as fallback); `del` removes the chain.  make_host_tas.py shapes
  the clouds too and gives the gated taprio children 100:1 / 100:2 a pfifo of 8192 (a 3-MB cloud waits there for its
  window).  big3_instance.py: UNSHAPED_SRC empty.  (backups .bak_1026_mark)
* **(2) bounds + method (10-26):** L = WCETs + transmission times rounded up to 50 ms, + a uniform margin
  (chains_from_dag.MARGIN_MS, env BIG3_MARGIN_MS).  Margin 100 / 150: the method proves NO DA-guaranteed set exists --
  T06 (top lidar -> grid -> plan -> ctrl): ctrl job 0 can depend at the freshest on top-lidar job -3 (each of the 100-ms
  hops needs the previous output by its own latest start), so its guaranteed age is 50 + 300 = 350 ms >= L.  Margin
  200: Generate (propagation pruning, --nocheck) 947 nodes / 2 s, one minimal DA-guaranteed set with 16 JLDs, CP-SAT
  OPTIMAL 2 s -> `tb_big3h.json`.  The exact scheduler now also minimises the chains' spans (--prefer-chains in the
  Generate path: I01 53 -> 24 ms, T01 354 -> 288 ms planned).  Planned max DA / L (ms): I01 24/250, I02 215/350,
  I03 166/300, L01 212/400, L02 412/500, L03 312/450, L06 212/350, L08 312/400, R* ~ L* -3, T01 288/450, T02 488/550,
  T03 388/500, T06 288/400, T07 388/500, T08 388/450, V* ~ I*: every chain within L.  (big3_instance runs main in a
  thread with a 128-MB stack + recursion limit 200000: the 38-chain search recursed > 1000 levels.)
* **C-state cap 0 -> 1 us** (tools/pm_latency.py, deployed to ES1 tools/, ES2 / ES3 /home/pwh24004/, backups
  .bak_1026): keeps C2 / C3 forbidden, stops the busy-polling hyperthread siblings.
* Deployment big3h made (`tb3.py make big3h`, rules cnc 12 / es2 35 / rs 34, class 6 open 100 % on the cloud paths,
  host windows include the clouds, e.g. ES3 class 6 [74.3, 99.2] ms = top cloud).  Testbed clean (no ROS processes, no
  DDS ports; ~2000-3300 zombies per container, harmless).  Deploying 10-26.
* **Deploy big3h, attempt 1 (10-26 ~12:10): FAIL on ES2** -- "Invalid interval for schedule entry"; root cause: ES2's
  taprio list had 31 entries and `tc` packs them into one netlink attribute of at most 1024 bytes ("addattr_l ERROR:
  message exceeded bound of 1024"), the truncated list was rejected (6-us entries alone are accepted: tested 6 / 20 /
  40 / 50 / 60 / 100 us on ES2, all OK).  The host_tas script exits before restarting PTP -> ES2 was left with mq and
  PTP stopped.  Fix: make_host_tas.compact() merges entries < 50 us and, above 20 entries, the shortest one into its
  shorter neighbour with the union of the open gates (gates only open longer).  Now cnc 3 / es2 19 / rs 7 entries,
  shortest 212 us.  Old artefacts kept in deploy/big3h_first_attempt.  Redeploying.
* **DEPLOY PASS big3h (10-26 ~12:30):** es2 shaper reinstalled (19 entries, mark rules 3), cnc / rs unchanged since
  attempt 1 (mark rules 1 / 3), PTP PASS x3, GCL attempt 1: 17 enabled, 0 diffs, ES3->ES1 class-7 phase probe 0 us.
  plot_chain_bound.py handles the 38 DAG chains (grouped T/L/R/I/V, nothing report-only).  Full run TBBIG3H_1 (180 s).
* **STOPPED by the user (10-26, during TBBIG3H_1): "停下所有实验 立刻 restore testbed".**  TBBIG3H_1 had started 12:14:41
  (TAI clock of the hosts) and was aborted mid-run -- no analysis, no result.  clean: no ROS processes / DDS ports / run
  scripts / tcpdump on ES1-3.  `tb3.py restore big3h`: RESTORE PASS -- 17 / 17 switch ports gates disabled, original
  mqprio + etf on all three hosts, egress filters 0, PTP PASS x3; the TSN_MARK netfilter chains are gone on all hosts
  (removed by the tsn_q7 del), no pm_latency (C-state cap) holder left.  The loop is stopped.  Still on the hosts (not
  part of the testbed state, our tool files): the big3h tables / configs in the deploy folders, pm_latency.py = 1-us
  version (originals as .bak_1026).
* **10-26 ~18:00-18:45, loop (user: "testbed 都归我"; criterion for this loop = JLDs realized >= 90 % and >= 90 % of
  the sink jobs of every chain within L, `big3_verdict.py BIG3_CRITERION=frac90`, default now; `max` = the 10-25 rule).**
  ES3 had been rebooted at 13:13 (kernel 7.0.0-38 like ES2): ttdev down, BIG3 sysctls gone -> `es3_recover.py`
  (docker start + ipfrag 256 MB / rmem 32 MB / wmem 64 MB + checks).  Another user (jdg24001, RL-TSN-mesh14) runs a
  serial solver matrix on ES3 (two python3 at 100 % on cores 4/5, unpinned) -- left running per the user.
  DEPLOY PASS big3h (2nd attempt; the 1st stopped at the one-claude.exe check: a third idle claude.exe 13268 ->
  TB_IGNORE_PIDS=11328,13268).  **TBBIG3H_2 (180 s, lap-2 window 239 cycles): FAIL.**  JLDs 16/16 reported, realized
  3743/3824 consumer jobs (97.9 %), only f_g_plan_ctrl(0->1) 184/239 below 90 %; chains NOT through g_plan 99.4-100 %
  within L (I01/I04/I06, V01/V04/V06, L01/L04, R01/R04, T01/T04); EVERY chain through g_plan 80-85 % (72-94 of 478
  sink jobs over), the three via occ_out->g_plan (T08/L08/R08) 2-3 % (median DA 6 s).  Cause: g_plan's exec rose from
  34 ms (TBBIG3G_12) to 92-105 ms median / 138 max from +75 s on (jobs slip by seconds), because its occupancy-grid
  input f_occ_out_g_plan (1 MB, 17 x 65-KB datagrams, class 6) is almost never complete at ES1: ES1's first-fragment
  capture holds 10,399 65-KB first fragments (~41 % of the ~25,000 sent), only 6 complete grids in the window
  (TBBIG3G_12 with class-5 clouds: 217/239).  f_sf_g_plan / f_t2a_g_plan job-0 messages also 50 % missing, f_g_grid_g_plan
  204/239.  ES2 side clean: TSN_MARK 136 K datagrams / 1.5 GB marked 6, fw filter 1.04 M frames -> prio 3 + PCP 6,
  taprio children dropped 0.  ES1 NIC rx_no_buffer 16, queue drops 0.
  **Probe (`probe_es2_es1.py`, testbed deployed, 3 bursts x 17 x 61,000 B to ES1:7613 from ES2's host = occ_out's
  path):** back to back (line rate, as DDS sends) -> 1203 of 2091 non-first fragments arrive at ES1 (42 % lost),
  switch s1 (192.168.0.1) port sw0p5 'Q DROP' +1227 / +1431 per probe, no other port of the 8 switches changes; paced
  1500 us per datagram (~1/3 line rate) -> 2091/2091, 0 lost.  ES1's capture never shows VLAN tags (the host port
  strips them), so "PCP 5 only" in pcp_count is meaningless there.
  **s1 sw0p5 and s2 sw0p5 are NOT in our GCL table but carry gate lists installed by someone else (GatesEnabled YES,
  cycle 1/1250 s = 800 us, 21 / 9 entries, ConfigChangeTime 2026-10-26 16:52:46 TAI = 12:52 local, i.e. after our
  12:25 restore; cumulative Q DROP 10.3 M on s1 sw0p5).**  Our table assumes ES2->ES1 leaves s1 by sw0p4 ('s1>s3');
  the drops say the frames leave by sw0p5.  Reading the fdb / gate state of all 8 switches (`sw_state.py`) next.
* **10-26 ~19:00: THE SWITCHES DO NOT FORWARD ALONG OUR MODELLED CHAIN (`path_probe.py`: per-port RX/TX UNICAST deltas
  of all 8 switches around one paced 714-frame burst per direction; `sw_state.py`: fdb + gates; `bridge link show`).**
  Measured paths: ES2->ES1 = ES2 -> s1(p2 in, **p5 out**) -> s2(**p5 in**, p2 out) -> ES1 (one inter-switch link,
  s1p5-s2p5); ES1->ES3 = s2 -> s1 (p5) -> s5 (p4 in, p2 out) -> s6 (p2 in, p4 out) -> s8 (p4 in, p2 out) -> ES3;
  ES3->ES2 = s8 (p2 in, p4 out) -> s6 (p4, p2) -> s5 (p2, p4) -> s1 (p4, p2) -> ES2.  STP: s2 sw0p4 (our 's2>s4')
  and s4 sw0p2 are BLOCKING; s3, s4, s7 carry none of the three streams.  So our `link_to_port` chain
  s1-s3-s5-s7-s8-s6-s4-s2 is wrong: real inter-switch links in use are s1p5-s2p5, s1p4-s5p4, s5p2-s6p2, s6p4-s8p4.
  Our GCL sits on s3/s4/s7 ports nothing uses, and on s1p4/s5p4/s6p4/s8p4/s8p2/s2p2/s1p2 with windows computed for other
  hop counts (the +-150/250-us windows absorbed the difference in every earlier run); s5p2 / s6p2 are ungated (all open).
  **s1 sw0p5 / s2 sw0p5 carry someone else's 800-us lists (12:52 today) with class 6 open 58.5 % (list read with
  `tsntool st rdocl`: 0x40/0x7F entries sum 467.8 of 800 us) -> a line-rate class-6 train loses ~42 % there; a
  paced one passes.**  Also a continuous ~2,200 frames/s unicast stream ES3->ES2 is on the s8-s6-s5-s1 links right now
  (not ours; being identified) and s1 sw0p5 'Q DROP' grows by ~450 per 40 s without our traffic.
* **10-26 ~19:15: model corrected to the measured paths and a new package made (big3i), NOT deployed.**  `testbed_pipeline.py`
  routes: ES2<->ES1 = es2>s1>s2>es1, ES2<->ES3 = es2>s1>s5>s6>s8>es3, ES1<->ES3 = es1>s2>s1>s5>s6>s8>es3 (old chain kept
  as a comment); `make_gcl.LINK_TO_PORT` = the 11 real egress ports (s1 p2/p4/p5, s2 p2/p5, s5 p2/p4, s6 p2/p4, s8 p2/p4).
  Regenerated with the big3h flags (`BIG3_GROUPED=1 BIG3_MARGIN_MS=200 big3_instance.py --nocheck --prefer-chains
  --consistent=strict`; old json kept as `tb_big3h_copy_1026.json`): same 16 JLDs, CP-SAT OPTIMAL 6 s, planned max DA
  per chain within 1 ms of big3h (I01 23/250 ... T02 488/550), every judged chain within L; links 29.6 % on
  es3>s8, s8>s6, s6>s5, s5>s1, s1>es2 and 9.6 % on es2>s1.  `tb3.py make big3i`: class 6 open 100 % on every cloud
  port (incl. s1 sw0p5 -> s2), class 7 windows 47-51 % on the ES->ES3 ports and s2 sw0p5.  Deploying big3i writes our
  lists onto s1 sw0p5 / s2 sw0p5 = OVER the other student's lists (saved in foreign_gcl_1026.txt) -> waiting for the
  user's decision; the leftover rosbag player of TBBIG3H_2 was killed (`tb3.py clean`).  Sequence once approved:
  `tb3.py restore big3h` (17 old ports) -> `BIG3_GROUPED=1 TB_IGNORE_PIDS=... tb3.py deploy big3i` -> `run big3i 180
  TBBIG3I_1` (verdict BIG3_CRITERION=frac90).
* **USER RULING (19:35): overwrite the foreign lists ("覆盖 当然覆盖"), keep going until it passes.**  `tb3.py deploy big3i`
  started 19:36 (background).
* **DEPLOY PASS big3i (19:50; 11 ports enabled, 0 diffs -> our lists now on s1 sw0p5 / s2 sw0p5).**  Probe after the
  deploy: back-to-back 1-MB train ES2->ES1 2110/2142 frames at ES1, switch Q DROP unchanged (was 42 % lost).
* **TBBIG3I_1 (19:52, 180 s, lap-2 window 239 cycles): BIG3 PASS under the loop criterion.**  JLDs 16/16 reported,
  3814/3824 consumer jobs realized (99.7 %; lowest f_g_plan_ctrl(0->1) 233/239 = 97.5 %); every one of the 38 chains has
  >= 92.9 % of its sink jobs within L (24 chains 100 % = all I/V chains + T01/03/04/05/07 + L01/03/04/05/07; 14 chains with 0.2-7.1 % of their sink jobs over L, lowest R08 92.9 % / L08 93.1 % / T08 93.1 % / T02 95.2 %, the
  three via occ_out->g_plan and the longest top-lidar chain); measured medians within 1-4 ms of the planned max DA
  (I01 19.2 vs 23 planned, T02 484.2 vs 488, L02 367.6 vs 412); g_plan exec p99 56 ms (was 127 ms in TBBIG3H_2), every
  node's release jitter <= 44 us.  Network: 13/13 streams attributed, 0 RTPS sequence gaps on every flow into g_plan
  (f_occ_out_g_plan 214 published / 214 delivered); f_occ_out_g_plan and f_g_grid_g_plan reach only 214 of 239 producer
  JOBS because g_grid publishes only when a new 3-cloud set is complete (top lidar 9.61 Hz in the bag) -> the verdict's
  flow rule is now seq-based (delivered / published >= 90 %), the job-based ratio is printed as information
  (`big3_verdict.py`; TBBIG3H_2 still FAILS under the new rule: 26 chains < 90 %, f_occ_out_g_plan 6/67 delivered).
  Figure: `runs/TBBIG3I_1/figs/chain_da_bound.png`.  Testbed left DEPLOYED with big3i (gates on 11 ports, shapers,
  rules); the other student's lists on s1/s2 sw0p5 are overwritten (backup `foreign_gcl_1026.txt`).
* **10-27: group-meeting deck `meeting_slides/10-28/` (11 pages, pdflatex; `figures/gen_figs.py` regenerates the Gantt and the
  within/outside-bound panels from `deploy/big3i/tb.json` + `runs/TBBIG3I_1/analysis.txt`; `speaker_notes.md`).**  Pages: this week /
  platform (MEASURED paths, 5 of 8 switches, 14 directed links, mean load 12.7 %) / task graph / tasks / flows (switch counts 4-2-5-4) /
  38 chains with L and planned max DA / schedule Gantt (11 cores + 3 paths) / measured within-outside per chain / violations + JLDs +
  frames / what had to be fixed / open items.  Correction to the record above: TBBIG3I_1 has 24 chains (not 29) with every sink job
  within L (all I/V + T01/03/04/05/07 + L01/03/04/05/07); the other 14 have 0.2-7.1 % over.  Also from the run's node timing:
  g_plan exec p99 56.5 / max 59.0 ms against its WCET 46 ms (alone on its core; its trajectory frame can leave after its departure
  window -> the g_plan->ctrl(0->1) JLD at 233/239 and the few-% violations of T02/L02/R02), occ_out max 28.5 vs 20 ms.
* **10-28: WCETs raised to the measured values and the schedule regenerated (big3iw); two runs.**  Rule: new WCET =
  max(old, ceil(1.1 x p99), ceil(max in the analysed window)) from TBBIG3I_1 -> g_plan 46->64, rof_top 15->19, occ_out
  20->29 (group_wcet.json, backup .bak_1028_i; g_plan's run-wide max 511 ms is the lap-end re-plan outside the window,
  not used).  Same 16 JLDs, CP-SAT OPTIMAL 6 s, every planned DA within L; L changed by the ceil50 rule for T02 550->600
  and T06 400->450 only.  Core loads es1:c1 64 %, es2:c5 29 %.  (big3_instance prints a harmless NumPy-1.x/2.x
  "_ARRAY_API" traceback from a helper thread; the schedule is unaffected.)
  Environment found before the deploy: ES1 had been REBOOTED 10-27 ~15:35 (ttdev stopped, ipfrag 4 MB / wmem 4 MB again
  -> `scratchpad es1_bringup`: docker start + the ES2/ES3 sysctls); the switches carried the other student's 800-us lists
  again (installed 10-28 04:08 local) -- on s2 p4, s3, s4, s5 p5, s6 p5, s7, s8 p5 = NOT our 11 ports, so no conflict now;
  STP blocks s2 p4, s4 p2 and (new) s7 p5; `path_probe.py` in all 6 directions = exactly the 10-26 paths.  Tool quirk:
  ssh from the Claude PowerShell tool hangs on stdin -> run tb3.py from Bash with `< /dev/null`.
  DEPLOY PASS big3iw (11 ports 0 diff, PTP x3, phase probe 0 us).  **TBBIG3IW_1 FAIL** (L08/R08/T08 85 %, g_plan->ctrl
  JLD 190/239): g_plan ran 31 EMPTY jobs (0.3-3 ms, nothing logged) at a 2-per-13-cycles beat -> 39 cycles without a
  trajectory -> +100/+200 ms on all 26 chains through g_plan; the 12 chains not through g_plan were 100 %.  Cause: the
  planners' 100-ms timers run on sim time (use_sim_time; /clock from the bag, 98 Hz) and were "not due" at those
  releases -- a per-run phase effect, not the schedule (ES1-side the only change vs big3i is the class-7 window
  46.3->64.3 ms; inputs arrive at the same instants).  **TBBIG3IW_2 (same deployment): empty jobs gone (1/239), JLDs
  16/16 >= 90 % (g_plan->ctrl 229/239), but FAIL by a hair: L08 90.0 / R08 88.9 / T08 89.5 % (criterion 90).**  Those
  three chains' violations are the cycles in which occ_out had no new grid (top lidar 9.61 Hz): 26 such cycles in
  TBBIG3I_1 -> 33 violations (93 %), 33 in TBBIG3IW_2 -> 48-53 (89-90 %); planned DA 392 + 100 > L 450, so every missing
  scan is a violation and the 90 % line is decided by the bag, not the schedule.  All jobs within the new WCETs (g_plan
  max 61.2, rof_top 14.0, occ_out 15.9 ms).
* **10-28 afternoon: (B) more margin for the *08 chains is STRUCTURALLY impossible in this instance; (C) tt_load patch
  written; user chose option 1 = bag replayed at 1.04 -> big3iw2, TBBIG3IW2_1 = BIG3 PASS.**
  (B) `big3_instance.py` knob `BIG3_SPAN_CAP="T08:230000,..."` (hard cap on a chain's equal-period span sum; off by
  default).  With the current WCETs every cap below the present T08 span (276 ms) is INFEASIBLE for 1300-1600 JLD sets
  (the generation then dies on an `assert da_guaranteed` deep in the enumeration -- latent Generate bug, noted).  Reason:
  occ_out can follow g_grid in the same cycle only if its grid frame still fits the hyperperiod, 66 + C + 0.3 + 8.6 <= 100
  <=> C_occ_out <= 25; with occ_out = 25 the optimiser itself moves g_plan 0 -> 35 (reads occ_out same-cycle): T08 392 ->
  350, L08/R08 309 -> 267, BUT g_det -> g_plan becomes previous-cycle: L02/R02 409 -> 467 (L 500), T03/T05/T07 392 -> 450
  (L 500), T02 492 -> 550.  occ_out (0-25) and g_det (37-99, reads occ_out) are sequential, so g_plan cannot read both
  fresh inside 100 ms: one of the two edges crosses a cycle and that chain family keeps < 100 ms margin.  Not pursued;
  occ_out stays 29.  (C) `big3/tt_load.cpp` TT_FIRE_WITHIN_MS=<ms>: at each release, timers of the job thread's callback
  groups whose due instant is within the window are fired (`call()` + `execute_callback()`) before spin_all; SUMMARY
  prints timers_fired_by_release.  NOT compiled / deployed (needs docker cp + colcon on ES1).
  (1) `BIG3_BAG_RATE=1.04` -> export_big3 adds `BAG_RATE=1.04` to the bag row (chain_node knob from 10-25), tb3.make
  stores `bag_rate` in tb.json, analyze_cap LAP_S = 29.98 / bag_rate (ES1 copy updated, backup analyze_cap.py.bak_1028).
  `tb3.py make big3iw2` (only tb.csv/tb.json differ from big3iw), deploy = table copy only (shapers, rules, GCL identical,
  skipped).  **TBBIG3IW2_1 (11:56, 180 s, lap-2 window 228 cycles): BIG3 PASS** -- 38/38 chains >= 92.5 % (L08 93.2, R08
  92.5, T08 93.0; the rest 98.0-99.6 %), JLDs 16/16 >= 90 % (3630/3648 = 99.5 %, g_plan->ctrl 214/228), 13/13 flows
  seq-complete, g_plan EMPTY jobs 0/228 (the sim clock now runs 4 % faster than the releases, so the 100-ms sim-time
  timers are always due), all jobs within WCET (g_plan 58.7, rof_top 14.8, occ_out 26.6 ms).  Surprise: occ_out still had
  23/228 cycles without a new grid (rof_top->g_grid 216/228 messages) -- the 1.04 rate removes the 9.61-Hz beat but not
  the set-completion losses of the concatenation (TT_LATEST_ONLY / exact-time set), so the *08 chains sit at 93 % as on
  10-26, not higher.  One 2-cycle hiccup put 4 violations (DA +300..+400) on every chain incl. the 12 not through g_plan
  (I01/V01/L01/T01... max 421-647 ms); not analysed.
* **10-28 afternoon/evening: user wants every chain >= 98 % -> loop iw3..iw6 (all PASS except iw4), *08 chains 93 -> 97 %.**
  Loss sources found (TBBIG3IW2_1 window 228 cycles): (a) top scans missing at g_lidarpre_top 10/228 -- the bag's own top
  scan spacing jitters +-30 ms (p1 85, p99 131, max 250 ms; `/tmp/top_stamps.txt` dump + offline replay): with TT_LATEST_ONLY
  3.35 % of the releases find no scan AT ANY PHASE; (b) concat publishes a set without the top cloud ("is nullptr", 109-122
  lines/run; ES2 log clock = schedule clock - 100 ms, 105/109 lines fall in g_grid-empty cycles); (c) sf/t2a -> ctrl class-7
  frames lost and DDS-retransmitted ~300 ms later (3 frames/run, "job -6 by seq") -> 4 violations on ALL 38 chains (0.9 %).
  Fixes, one per package: **iw3** bag rate 1.040688 (top scan period exactly 100.00 ms) + `bag_start.py` (player started
  paused, resumed at a wall instant so the top scans arrive at 74 ms of the hyperperiod; BAG_PHASE_MS/BAG_SCAN_OFF_MS in the
  bag row; container chain_node.sh patched, backup .bak_1028) + 2-ms guard on local edges >= 100 KB (BIG3_LOCAL_GUARD_KB):
  PASS, *08 still 93 % -- phase does not help against the bag's jitter.  **iw4** `FLOW_EXTRA` (BIG3_TX_US_PER_MB 4600 =
  serialisation before the first fragment, BIG3_GUARD_US_PER_MB 2000; rof_top 55 -> 42, top train 75.1-99.9, g_grid slack
  2 -> 15 ms) + tt_load `TT_ONE_PER_RELEASE` (FIFO, one message per release, cap TT_FIFO_MAX 4; rebuilt on ES3, offline
  replay 0.03 % empty releases; left/right lidars run 10.38 Hz at this rate and drop 3.6 % at the cap): scan losses 0 BUT
  FAIL -- g_plan sim-time timers skipped 10 releases (rclcpp catch-up jump with sim time 4 % fast) -> g_plan->ctrl 197/227,
  T08 79.7 %.  **iw5** tt_load `TT_RELEASE_TIMERS=100` (the ten 100-ms timers of g_plan are executed by the release and
  reset; rebuilt on ES1 in /exp/distributed_tt/ws): PASS, g_plan empty 0, trajectories 228/228, L08/R08 97.4/97.1, T08 94.3;
  side effect g_plan exec p99 69.5 / max 70.5 > WCET 64 (8 jobs).  **iw6** g_plan WCET 77 (rule max(old, 1.1 p99, max);
  L by the ceil50 rule: I02/L06/R06 350->400, T03/T05/T07 500->550, T08 450->500), BIG3_GUARD_US_PER_MB 4000 (6000 is
  INFEASIBLE), CONCAT_TIMEOUT 0.5 (g_grid row; concat's 0.1-s sim-time timeout expired INSIDE the job once the pending /clock
  callbacks ran, publishing a set whose top cloud was a few ms late): **TBBIG3IW6_1 PASS -- 35 chains >= 99.6 %, L08 96.9,
  R08 96.9, T08 96.7 %; concat "nullptr" 122 -> 5/run; g_plan max 71.4 < 77; hiccup (c) absent in iw5/iw6.**
  Remaining: g_grid received NONE of its three clouds in 9/228 cycles (job 0.3 ms, next job normal -> the late clouds were
  overwritten; lidarpost/rof_top ran normally, no other ES2 task shows anything) -- g_grid-process reception, cause open;
  and T08's planned 401 vs L 500 leaves 99 ms, so every missing grid is a violation by ~2 ms (lidarpre 11 -> 13 would give
  399: still marginal).  Testbed left DEPLOYED with big3iw6.  Tools: `BIG3_SPAN_CAP`, `BIG3_LOCAL_GUARD_KB`, `BIG3_TX_US_PER_MB`,
  `BIG3_GUARD_US_PER_MB`, `BIG3_BAG_RATE`, `BIG3_BAG_PHASE_MS`, `BIG3_ONE_PER_RELEASE`, `BIG3_RELEASE_TIMERS`,
  `BIG3_CONCAT_TIMEOUT` (big3_instance / export_big3 / tb3.make), `bag_start.py`, tt_load knobs TT_ONE_PER_RELEASE /
  TT_FIFO_MAX / TT_RELEASE_TIMERS / TT_FIRE_WITHIN_MS (ES1 + ES3 binaries rebuilt 10-28; ES2 still the 10-25 binary).
* **10-30: Verucchi baseline ON THE TESTBED (user: "用 Verucchi 的方法搞个 schedule 在这个 testbed 下然后跑", goal = a schedule
  his method accepts, our referee rejects, and the testbed confirms).**  `verucchi_big3.py <A|B> [budget] [workers]` builds the
  big3iw6 instance (same WCETs / L / FLOW_EXTRA / LOCAL_GUARD knobs), runs Verucchi RTAS'20 with "every network hop is a
  computing job" (sim/method_verucchi.py), samples the 2.3e19 arrangement combinations uniformly (paper enumerates), selects
  min-sum-of-ages among acyclic / fits-hp / meets-bounds (Alg. 1) / schedulable (Alg. 2) candidates, writes
  `tb_big3_verucchi_<v>.json` (tb3.py make format; JLDs = the 'pre' edges his DAG asserts), then a testbed-model referee
  (S1/S2 + T1 first hop after producer end, T2 after finish + DDS_TX + serialisation, T3 pipelining order, T4 frame inside
  the producer's period, T5 consumer start >= visible = arrival + DDS_RX + GUARD + guard_x / local guard, T6 same-queue FIFO
  order identical on all shared links) + two DA predictions (model visibility / testbed visibility).  Model details: compute
  jobs on the ms grid; pipelined trains = first-link hop lasts the train, later hops the 12-us forwarding delay, a private
  `f|arr` pseudo job (train - hop) before the consumer (downstream links are therefore under-reserved; the referee checks
  them); variant A = as published (no DDS/guard terms), variant B = his DAG given our platform constants as fixed-precedence
  pseudo jobs (tx = DDS_TX + tx_x, rx = DDS_RX + GUARD + g_x, local guard 2 ms).
  **Results (600 s x 4 workers each):** A: 2.89e6 candidates, 40,405 fit the hp, 212 meet every bound, 3,155 schedulable,
  **0 both** -> FALLBACK = best schedulable (his own ages: T01 492/450, T02 642/600, T07 642/550, T08 542/500 OVER);
  referee NOT SCHEDULABLE: 19 T2 (every flow's first hop before the host can hand the frame over, e.g. the cloud at 19 ms
  vs finish + DDS_TX + 13.8 ms serialisation = 33.1 ms), 7 T5, 1 JLD, 1 T6; predicted over L: 6/38 (model) / 22/38
  (testbed visibility).  B: 1.42e6 candidates, 53,170 fit, 60 meet bounds, 4,251 schedulable, **0 both** -> fallback
  (his ages: 9 chains OVER, R02 649/500 ...); referee VALID (0 violations); predicted over L 4/38 (R02, R07, R08, T07).
  **Deployed A (`big3ver_a`, iw6 deploy knobs; make/deploy/run all PASS, GCL 11 ports 0 diff, PTP x3, phase probe 0 us) ->
  TBBIG3VER_A1 (180 s, 228 cycles): BIG3 FAIL.  Jobs on time (start - planned max 57 us) and within WCET; flows all
  attributed; but T02 61.8 %, T07 50.9 %, T08 61.0 % within L (medians 578/600, 501/550, 499/500, max 876/776/776),
  T01/T03-T06 92.8-94.1 %, L08/R08 96.5/96.3 %, the other 27 chains >= 99.1 %; JLDs 19 reported, 4159/4332 realized
  (96.0 %), f_imu_g_lidarpre_top(0->0) 80/228 = 35 % (the referee's T5: consumer starts 50 us before the frame is
  visible).  Reference big3iw6 (TBBIG3IW6_1): 35 chains >= 99.6 %, T08/L08/R08 96.7-96.9 %, JLDs 15/15 = 100 %.
  Reading: his analysis cannot certify any candidate at these bounds (0 of 4.3e6), the fallback plans T08 at 503 ms vs
  L 500 and T02/T07 above L, and the as-published model lets consumers start before their data can be on the host
  (T2/T5) -> the lidar chains miss on the testbed by ~100 ms per missed read.  Variant B (valid by the referee, 4 chains
  predicted over L) NOT run.  Known pre-existing bug seen here: `tb.py run` calls `slot_check_big2.py` from tb.HERE
  (= big3) where it does not exist -> `slot.txt` is an error message in every BIG3 run (the per-task `late p99/max`
  lines in analysis.txt carry the same information).  Testbed left DEPLOYED with big3ver_a.
