# ---- BIG2 (10-21): the rest of the planning-simulator data path, all shipped components under tt_load -----------------
# inserted into tools/chain_node.sh before the ` obs)` (ES1) / ` gate)` (ES2, ES3) case by big2/patch_chain_node.py.
# Topic names: /tt/<stage> between scheduled nodes; /tt/none_* = empty dummies from big2_env.py (pointcloud, occupancy
# grid, traffic signals) that the shipped nodes insist on; route from mission_planner (role `mission`, environment).
 env) exec python3 $(dirname "$0")/big2_env.py --poses=$MAP/poses.json --run=$3 ${ENV_FLAGS:---engage} ;;
 mission) exec $RT $L/tt_load /opt/autoware/lib/libautoware_mission_planner_component.so MissionPlanner $2 $3 \
   --params-file=$S/autoware_mission_planner/config/mission_planner.param.yaml --params-file=$VI $LOGARG \
   '~/input/vector_map:=/map/vector_map' '~/input/odometry:=/localization/kinematic_state' \
   '~/input/operation_mode_state:=/system/operation_mode/state' '~/input/modified_goal:=/planning/scenario_planning/modified_goal' \
   '~/input/reroute_availability:=/tt/bpp_reroute' '~/route:=/planning/mission_planning/route' '~/state:=/planning/mission_planning/state' \
   '~/set_waypoint_route:=/tt/set_waypoint_route' '~/set_lanelet_route:=/tt/set_lanelet_route' '~/clear_route:=/tt/clear_route' ;;
 bpp) exec $RT $L/tt_load /opt/autoware/lib/libautoware_behavior_path_planner_lib.so BehaviorPathPlanner $2 $3 \
   --params-file=$BP/behavior_path_planner.param.yaml --params-file=$BP/scene_module_manager.param.yaml \
   --params-file=$BP/drivable_area_expansion.param.yaml \
   --params-file=$BP/autoware_behavior_path_static_obstacle_avoidance_module/static_obstacle_avoidance.param.yaml \
   --params-file=$BP/lane_change/lane_change.param.yaml --params-file=$BP/side_shift/side_shift.param.yaml \
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI \
   -p=launch_modules:="[autoware::behavior_path_planner::StaticObstacleAvoidanceModuleManager,autoware::behavior_path_planner::LaneChangeLeftModuleManager,autoware::behavior_path_planner::LaneChangeRightModuleManager,autoware::behavior_path_planner::SideShiftModuleManager]" $LOGARG \
   '~/input/route:=/planning/mission_planning/route' '~/input/vector_map:=/map/vector_map' '~/input/perception:=/tt/objects_pred' \
   '~/input/occupancy_grid_map:=/tt/none_grid' '~/input/costmap:=/tt/none_costmap' '~/input/traffic_signals:=/tt/none_signals' \
   '~/input/odometry:=/localization/kinematic_state' '~/input/accel:=/localization/acceleration' \
   '~/input/scenario:=/planning/scenario_planning/scenario' '~/input/lateral_offset:=/tt/none_lateral' \
   '~/output/path:=/tt/path_lane_id' '~/output/turn_indicators_cmd:=/tt/turn_cmd' '~/output/hazard_lights_cmd:=/tt/hazard_cmd' \
   '~/output/modified_goal:=/planning/scenario_planning/modified_goal' '~/output/is_reroute_available:=/tt/bpp_reroute' \
   '~/output/stop_reasons:=/tt/bpp_stop_reasons' ;;
 bvp) exec $RT $L/tt_load /opt/autoware/lib/libautoware_behavior_velocity_planner_lib.so BehaviorVelocityPlanner $2 $3 -p=is_simulation:=true \
   --params-file=$BV/behavior_velocity_planner.param.yaml --params-file=$BV/stop_line.param.yaml --params-file=$BV/crosswalk.param.yaml \
   --params-file=$BV/detection_area.param.yaml --params-file=$BV/no_stopping_area.param.yaml --params-file=$BV/blind_spot.param.yaml \
   --params-file=$BV/intersection.param.yaml --params-file=$BV/walkway.param.yaml \
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI \
   --params-file=$C/autoware_velocity_smoother/velocity_smoother.param.yaml --params-file=$C/autoware_velocity_smoother/Analytical.param.yaml \
   -p=launch_modules:="${BVP_MODULES:-[autoware::behavior_velocity_planner::StopLineModulePlugin,autoware::behavior_velocity_planner::CrosswalkModulePlugin,autoware::behavior_velocity_planner::DetectionAreaModulePlugin,autoware::behavior_velocity_planner::NoStoppingAreaModulePlugin,autoware::behavior_velocity_planner::BlindSpotModulePlugin,autoware::behavior_velocity_planner::IntersectionModulePlugin,autoware::behavior_velocity_planner::WalkwayModulePlugin]}" $LOGARG \
   '~/input/path_with_lane_id:=/tt/path_lane_id' '~/input/vector_map:=/map/vector_map' '~/input/vehicle_odometry:=/localization/kinematic_state' \
   '~/input/accel:=/localization/acceleration' '~/input/dynamic_objects:=/tt/objects_pred' '~/input/no_ground_pointcloud:=/tt/none_pc' \
   '~/input/occupancy_grid:=/tt/none_grid' '~/input/traffic_signals:=/tt/none_signals' '~/input/virtual_traffic_light_states:=/tt/none_vtl' \
   '~/input/external_velocity_limit_mps:=/planning/scenario_planning/max_velocity' \
   '~/output/path:=/tt/path_bvp' '~/output/stop_reason:=/tt/bvp_stop_reason' ;;
 ebs) exec $RT $L/tt_load /opt/autoware/lib/libautoware_path_smoother.so ElasticBandSmoother $2 $3 \
   --params-file=$MP/path_smoother/elastic_band_smoother.param.yaml \
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI $LOGARG \
   '~/input/path:=/tt/path_bvp' '~/input/odometry:=/localization/kinematic_state' '~/output/path:=/tt/path_ebs' '~/output/traj:=/tt/traj_ebs' ;;
 popt) exec $RT $L/tt_load /opt/autoware/lib/libautoware_path_optimizer.so PathOptimizer $2 $3 \
   --params-file=$MP/autoware_path_optimizer/path_optimizer.param.yaml \
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI $LOGARG \
   '~/input/path:=/tt/path_ebs' '~/input/odometry:=/localization/kinematic_state' '~/output/path:=/tt/traj_popt' ;;
 mvp) exec $RT $L/tt_load /opt/autoware/lib/libautoware_motion_velocity_planner_node_lib.so MotionVelocityPlanner $2 $3 \
   --params-file=$MP/motion_velocity_planner/motion_velocity_planner.param.yaml --params-file=$MP/motion_velocity_planner/out_of_lane.param.yaml \
   --params-file=$MP/motion_velocity_planner/obstacle_velocity_limiter.param.yaml --params-file=$MP/motion_velocity_planner/dynamic_obstacle_stop.param.yaml \
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI \
   --params-file=$C/autoware_velocity_smoother/velocity_smoother.param.yaml --params-file=$C/autoware_velocity_smoother/Analytical.param.yaml \
   -p=launch_modules:="[autoware::motion_velocity_planner::OutOfLaneModule,autoware::motion_velocity_planner::ObstacleVelocityLimiterModule,autoware::motion_velocity_planner::DynamicObstacleStopModule]" $LOGARG \
   '~/input/trajectory:=/tt/traj_popt' '~/input/vector_map:=/map/vector_map' '~/input/vehicle_odometry:=/localization/kinematic_state' \
   '~/input/accel:=/localization/acceleration' '~/input/dynamic_objects:=/tt/objects_pred' '~/input/no_ground_pointcloud:=/tt/none_pc' \
   '~/input/occupancy_grid:=/tt/none_grid' '~/input/traffic_signals:=/tt/none_signals' '~/input/virtual_traffic_light_states:=/tt/none_vtl' \
   '~/output/trajectory:=/tt/traj_mvp' '~/output/velocity_factors:=/tt/mvp_velocity_factors' ;;
 ss) exec $RT $L/tt_load /opt/autoware/lib/libautoware_scenario_selector.so ScenarioSelector $2 $3 \
   --params-file=$S/autoware_scenario_selector/config/scenario_selector.param.yaml $LOGARG \
   '~/input/lane_driving/trajectory:=/tt/traj_cruise' '~/input/parking/trajectory:=/tt/none_parking' '~/input/lanelet_map:=/map/vector_map' \
   '~/input/route:=/planning/mission_planning/route' '~/input/odometry:=/localization/kinematic_state' \
   '~/input/operation_mode_state:=/system/operation_mode/state' \
   '~/output/scenario:=/planning/scenario_planning/scenario' '~/output/trajectory:=/tt/traj_ss' \
   input/lane_driving/trajectory:=/tt/traj_cruise input/parking/trajectory:=/tt/none_parking input/lanelet_map:=/map/vector_map \
   input/route:=/planning/mission_planning/route input/odometry:=/localization/kinematic_state \
   input/operation_mode_state:=/system/operation_mode/state output/scenario:=/planning/scenario_planning/scenario output/trajectory:=/tt/traj_ss ;;
 evls) exec $RT $L/tt_load /opt/autoware/lib/libexternal_velocity_limit_selector_node.so ExternalVelocityLimitSelector $2 $3 \
   --params-file=$S/autoware_external_velocity_limit_selector/config/default.param.yaml \
   --params-file=$S/autoware_external_velocity_limit_selector/config/default_common.param.yaml --params-file=$C/common.param.yaml $LOGARG \
   '~/input/velocity_limit_from_api:=/planning/scenario_planning/max_velocity_default' \
   '~/input/velocity_limit_from_internal:=/planning/scenario_planning/max_velocity_candidates' \
   '~/input/velocity_limit_clear_command_from_internal:=/planning/scenario_planning/clear_velocity_limit' \
   '~/output/external_velocity_limit:=/planning/scenario_planning/max_velocity' \
   input/velocity_limit_from_api:=/planning/scenario_planning/max_velocity_default \
   input/velocity_limit_from_internal:=/planning/scenario_planning/max_velocity_candidates \
   input/velocity_limit_clear_command_from_internal:=/planning/scenario_planning/clear_velocity_limit \
   output/external_velocity_limit:=/planning/scenario_planning/max_velocity ;;
 soc) exec $RT $L/tt_load /opt/autoware/lib/libautoware_surround_obstacle_checker.so SurroundObstacleChecker $2 $3 \
   --params-file=$MP/surround_obstacle_checker/surround_obstacle_checker.param.yaml \
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI \
   -p=use_pointcloud:=false -p=use_dynamic_object:=true -p=publish_debug_footprints:=false $LOGARG \
   '~/input/odometry:=/localization/kinematic_state' '~/input/objects:=/tt/objects_pred' '~/input/pointcloud:=/tt/none_pc' \
   '~/output/max_velocity:=/planning/scenario_planning/max_velocity_candidates' \
   '~/output/velocity_limit_clear_command:=/planning/scenario_planning/clear_velocity_limit' \
   '~/output/stop_reasons:=/tt/soc_stop_reasons' '~/output/no_start_reason:=/tt/soc_no_start_reason' ;;
 ldc) exec $RT $L/tt_load /opt/autoware/lib/libautoware_lane_departure_checker.so LaneDepartureChecker $2 $3 \
   --params-file=$S/autoware_launch/config/control/lane_departure_checker/lane_departure_checker.param.yaml \
   --params-file=$C/nearest_search.param.yaml --params-file=$VI $LOGARG \
   '~/input/odometry:=/localization/kinematic_state' '~/input/lanelet_map_bin:=/map/vector_map' '~/input/route:=/planning/mission_planning/route' \
   '~/input/reference_trajectory:=/tt/traj_out' '~/input/predicted_trajectory:=/controller/output/predicted_trajectory' ;;
 aeb) exec $RT $L/tt_load /opt/autoware/lib/libautoware_autonomous_emergency_braking_node.so AEB $2 $3 \
   --params-file=$S/autoware_launch/config/control/autoware_autonomous_emergency_braking/autonomous_emergency_braking.param.yaml --params-file=$VI \
   -p=use_pointcloud_data:=false -p=use_predicted_object_data:=true -p=use_imu_path:=false -p=publish_debug_markers:=false $LOGARG \
   '~/input/velocity:=/output/twist' '~/input/imu:=/output/imu' '~/input/objects:=/tt/objects_pred' '~/input/pointcloud:=/tt/none_pc' \
   '~/input/predicted_trajectory:=/controller/output/predicted_trajectory' ;;
 omtm) exec $RT $L/tt_load /opt/autoware/lib/libautoware_operation_mode_transition_manager_node.so OperationModeTransitionManager $2 $3 \
   --params-file=$S/autoware_launch/config/control/operation_mode_transition_manager/operation_mode_transition_manager.param.yaml \
   --params-file=$C/nearest_search.param.yaml --params-file=$VI $LOGARG \
   kinematics:=/localization/kinematic_state steering:=/vehicle/status/steering_status trajectory:=/tt/traj_out \
   control_cmd:=/tt/gate_cmd trajectory_follower_control_cmd:=/tt/control_cmd control_mode_report:=/output/control_mode_report \
   gate_operation_mode:=/output/operation_mode is_autonomous_available:=/control/is_autonomous_available \
   control_mode_request:=/input/control_mode_request ;;
