# BIG2: the whole periodic data path of Autoware's planning simulator on few cores (10-21)

User's goals: (1) all data-path nodes of the planning simulator as ONE DAG, (2) fewer cores, busiest core >= 40 %,
(3) every task strictly periodic (every job publishes once), (4) our method produces the schedule, (5) producer
jobs traceable by RTPS sequence number.  Status of each item at the end of this file.

## 1. Inventory (from `/opt/autoware` in the `ttdev` container; all are shipped component libraries that `tt_load` can load)

| task | component class (rclcpp_components) | library | period | WCET (ms) | source |
|---|---|---|---|---|---|
| dag | harness `dag_driver` (ours): objects + reference trajectory at 0 ms | – | 100 | 1 | measured |
| olf | `autoware::detected_object_validation::lanelet_filter::ObjectLaneletFilterNode` | libobject_lanelet_filter.so | 100 | 2 | measured |
| track | `autoware::multi_object_tracker::MultiObjectTracker` | libautoware_multi_object_tracker.so | 100 | 3 | measured |
| pred | `autoware::map_based_prediction::MapBasedPredictionNode` | libmap_based_prediction_node.so | 100 | 1 | measured |
| **bpp** | `autoware::behavior_path_planner::BehaviorPathPlannerNode` | libautoware_behavior_path_planner_lib.so | 100 | 15 | estimate |
| **bvp** | `autoware::behavior_velocity_planner::BehaviorVelocityPlannerNode` | libautoware_behavior_velocity_planner_lib.so | 100 | 6 | estimate |
| **ebs** | `autoware::path_smoother::ElasticBandSmoother` | libautoware_path_smoother.so | 100 | 3 | estimate |
| **popt** | `autoware::path_optimizer::PathOptimizer` | libautoware_path_optimizer.so | 100 | 12 | estimate |
| **mvp** | `autoware::motion_velocity_planner::MotionVelocityPlannerNode` | libautoware_motion_velocity_planner_node_lib.so | 100 | 3 | estimate |
| cruise | `autoware::motion_planning::ObstacleCruisePlannerNode` | libautoware_obstacle_cruise_planner_core.so | 100 | 3 | measured |
| **ss** | `autoware::scenario_selector::ScenarioSelectorNode` | libautoware_scenario_selector.so | 100 | 1 | estimate |
| **evls** | `autoware::external_velocity_limit_selector::ExternalVelocityLimitSelectorNode` | libexternal_velocity_limit_selector_node.so | 100 | 1 | estimate |
| vs | `autoware::velocity_smoother::VelocitySmootherNode` | libautoware_velocity_smoother_node.so | 100 | 6 | measured |
| pv | `autoware::planning_validator::PlanningValidator` | libautoware_planning_validator_component.so | 100 | 3 | measured |
| **soc** | `autoware::surround_obstacle_checker::SurroundObstacleCheckerNode` | libautoware_surround_obstacle_checker.so | 100 | 2 | estimate |
| ctrl | `autoware::motion::control::trajectory_follower_node::Controller` | libcontroller_node.so | 50 | 4 | measured |
| **ldc** | `autoware::lane_departure_checker::LaneDepartureCheckerNode` | libautoware_lane_departure_checker.so | 100 | 1 | estimate |
| **aeb** | `autoware::motion::control::autonomous_emergency_braking::AEB` | libautoware_autonomous_emergency_braking_node.so | 100 | 2 | estimate |
| **omtm** | `autoware::operation_mode_transition_manager::OperationModeTransitionManager` | libautoware_operation_mode_transition_manager_node.so | 100 | 1 | estimate |
| gate | `autoware::vehicle_cmd_gate::VehicleCmdGate` (our `tt_gate` wrapper) | libvehicle_cmd_gate_node.so | 100 | 2 | measured |
| sd | `autoware::shift_decider::ShiftDecider` | libautoware_shift_decider_node.so | 100 | 1 | measured |
| cv | `autoware::control_validator::ControlValidator` | libautoware_control_validator_component.so | 100 | 1 | measured |
| pe | `planning_diagnostics::PlanningEvaluatorNode` | libplanning_evaluator_node.so | 100 | 1 | measured |
| veh | simple_planning_simulator (the vehicle; sensor source) | libsimple_planning_simulator.so | 25 | 1 | measured |
| sf | `autoware::stop_filter::StopFilter` | libautoware_stop_filter.so | 25 | 1 | measured |

Not periodic / not data path, left out: mission_planner (route once per goal), freespace_planner (parking scenario),
obstacle_stop_planner (alternative to cruise), path_sampler (alternative to popt), costmap_generator (parking),
default_adapi, monitors, rviz plugins, pose_initializer, ekf/gyro (no sensors in the planning simulator).

Parameter files (all under `/opt/autoware/share/autoware_launch/config/`): bpp `planning/scenario_planning/lane_driving/
behavior_planning/behavior_path_planner/{behavior_path_planner,scene_module_manager,drivable_area_expansion}.param.yaml`
+ one file per module dir; bvp `.../behavior_velocity_planner/*.param.yaml` (15 modules); ebs `.../motion_planning/
path_smoother/elastic_band_smoother.param.yaml`; popt `.../autoware_path_optimizer/path_optimizer.param.yaml`; mvp
`.../motion_velocity_planner/*.param.yaml`; soc `.../surround_obstacle_checker/surround_obstacle_checker.param.yaml`;
ldc `control/lane_departure_checker/lane_departure_checker.param.yaml`; omtm `control/operation_mode_transition_manager/
operation_mode_transition_manager.param.yaml`; plus the common `common.param.yaml`, `nearest_search.param.yaml`,
`vehicle_info.param.yaml` every node takes.  ss / aeb / evls have no autoware_launch config dir (package defaults).

## 2. Topic wiring (from `tier4_planning_launch`; `/tt/...` names to be assigned in `chain_node.sh`)

bpp: in route (`~/input/route`), odometry, objects, accel, vector map, occupancy grid (module-dependent), traffic
signals; out `path_with_lane_id` -> bvp (in `~/input/path_with_lane_id`; also odometry, objects, occupancy grid,
traffic signals, accel) -> `path` -> ebs (in `~/input/path`, odometry) -> `path_smoother/path` -> popt (odometry) ->
`path_optimizer/trajectory` -> mvp (odometry, accel, objects, vector map, occupancy grid, traffic signals) ->
`motion_velocity_planner/trajectory` -> cruise (odometry, accel, objects) -> `.../lane_driving/trajectory` -> ss ->
`scenario_selector/trajectory` -> vs (+ max velocity from evls <- soc) -> pv -> ctrl -> gate.  Odometry (`sf`) fans
out to every planning and control node; the harness must supply the ROUTE (today it supplies objects and a reference
trajectory only) or `mission_planner` + a goal pose must run once at start-up.

## 3. Placements and loads (`big2_instance.py`)

| placement | cores | load |
|---|---|---|
| 2cores | ES1:c1 = all planning + sf, sd; ES3:c1 = perception + control + vehicle; harness on ES1:c0 | **ES1:c1 60 %**, ES3:c1 26 % |
| 3cores | ES2:c1 = perception + bpp, bvp; ES1:c1 = motion planning + sf, sd; ES3:c1 = control + vehicle | ES2 27 %, ES1 39 %, ES3 20 % |

20 flows / 28 local edges (2cores), 48 frames per hyperperiod, 12 chains with L = sum of distinct periods
(E1 15 tasks, L = 150 ms).  Link load stays < 1 % (planning messages are 8–30 KB at 10 Hz).

## 4. Strictly periodic tasks and sequence-number tracing

* `tt_load` runs a job as `spin_some()` at the planned release: a timer-driven node publishes if its timer is due,
  a subscription-driven node publishes iff a new input arrived.  So: timer periods = release spacing (as done for
  ctrl with `ctrl_period 20 ms`), and for subscription-driven nodes the schedule must give every job a new input:
  `testbed_pipeline.py --one-to-one` raises every entry of an equal-period edge to "job l reads job l" where
  timing-feasible (`one_to_one()`), and no consumer runs faster than its producer (bpp..gate all 100 ms; sf at 25
  ms reads veh at 25 ms).
* `analyze_cap.py` now attributes every message ALSO by RTPS sequence number (anchor = first analysed message) and
  prints agreement with the time-based attribution per flow.  On TBBIG28: 12 of 15 flows agree 2072/2072 or
  518/518 with 0 gaps (olf, pred, pv, veh, ctrl->sd, sd); the exceptions are exactly the non-"one publish per
  job" tasks: sf (3 publishes per 4 jobs: 3/1554 agree) and ctrl's predicted trajectory (1002/1036).  With
  `--one-to-one` sf's job at 0 ms reads veh's job at 0 ms and publishes too.

## 5. Status (10-21, final)

| step | state |
|---|---|
| 1 inventory + wiring | done |
| 2 periodic + one-publish-per-job | done: `--one-to-one`; TBBIG2_9 sequence-number attribution 0 gaps on every flow (veh 4392/4392, pred 1098/1098) |
| 3 measure WCETs of the 11 new nodes | done (`big2_wcet.json`, run B7, driving laps): bpp 8.8, bvp 2.2 (4 modules), ebs 4.7, popt 7.2, mvp 11.6, ss 0.3, evls 0.1, soc 0.25, ldc 0.2, aeb 0.8, omtm 0.2 ms |
| 4 rates + cores + load | done: 2cores = ES1 cpu1 57 % (13 planning tasks), ES3 cpu2 25 % (11 tasks), harness ES1 cpu6 |
| 5 schedule by our method | done: Generate 90 nodes 0 s + CP-SAT OPTIMAL 2 s, 34 JLDs (`tb_big2_2cores_1to1_nocheck.json`) |
| 6 testbed run | **done: TBBIG2_9** (120 s, 1098 hyperperiods analysed): car driving 3 laps, 5 jobs outside slot, 20/20 flows on time, 11/11 measurable chains within L (E1 82 ms vs L 150; 3 lap-restart cycles at 182 ms), logs `big2/runs/TBBIG2_9/` |

### What it took (runs TBBIG2_1..9, see TESTBED_PLAN.md §4i)
* `tsn_merge.Checker.copy()` dropped the subclass → the "no-check" generation ran the full Rule 1 tables (29 s per
  14-stream core).  Fixed; Generate is instant.
* bvp with its 7 default modules costs 50–95 ms per job: not schedulable at 10 Hz.  4 modules (StopLine, Crosswalk,
  DetectionArea, NoStoppingArea) cost 2 ms (`BVP_MODULES` in the table row).
* The scenario had to move into the map frame (route = sample-map lanelets 9235…9205, `map/route_map.csv`,
  `map/poses.json`); the mission planner gives the route (`/tt/set_waypoint_route`), the transition manager engages
  (`/system/operation_mode/change_operation_mode`, tier4_system_msgs), the env helper teleports the car back to the
  start at the goal (no return lanelet path; longest forward path 128 m).  The harness keeps publishing the AUTONOMOUS
  state (`--no-mode` stops the car after the transition manager's 10-s transition timeout).
* One map loader only (three loaders crash bpp on the second `setMap`), and the cnc loaders' auto participant indices
  must be in every peer list (`make_cfg.AUTO_INDICES["cnc"]`).
* **Shared compute core + reliable DDS = priority inversion**: a 30 KB path write blocked ~10.85 ms per bvp job while the
  readers' middleware threads (normal priority, same core) sat under the FIFO jobs.  Fix: job thread on the compute
  core (`TT_JOB_CPU`), process (middleware threads) on the sibling hyperthread (ES1 cpu 5, ES3 cpu 3).
* Pre-run phase probe (ES3→ES1 class-7, `phase_sweep.py` + tcpdump): the switch gate phase drifted twice and ES3's clock
  sat ~49 ms off once (right after a rebuild there); re-install the GCL and probe until arrival−send < ~0.3 ms.

### Open
* E10 (veh→aeb): AEB reads the simulator's VelocityReport locally; the instance now has `veh→aeb`, the deployment
  (GCL/cfg/table) was generated before that change — regenerate and rerun for a measurable E10.
* 3-core placement (`3cores`), a figure from `runs/TBBIG2_9/analysis.txt`, the paper's evaluation text.
