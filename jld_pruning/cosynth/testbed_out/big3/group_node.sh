#!/bin/bash
# group_node.sh <group> <table> <run_s>     (BIG3 DAG scale-down, 10-25; called by chain_node.sh for roles "g_<group>")
# One tt_load process running SEVERAL Autoware components with intra-process communication as ONE scheduled task.
# Component argument lists live here (single source for the merged pipelines); the single-component roles in
# chain_node.sh are unchanged and still valid.  Env: RT, TT_LOG, TT_EXTRA_ARGS (appended to EVERY component),
# CYCLONEDDS_URI, WS.  Groups:
#   lidar_top | lidar_left | lidar_right : dec -> cbs (self crop) -> cbm (mirror crop) -> dc (distortion) -> rof (ring outlier)
WS=${WS:-$([ -d /ws/install ] && echo /ws || echo /exp/distributed_tt/ws)}   # ES2/ES3 container: /ws, ES1: /exp/distributed_tt/ws
source /opt/autoware/setup.bash; source $WS/install/setup.bash
export CYCLONEDDS_URI=${CYCLONEDDS_URI:-file:///cfg/cyclonedds.xml} RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
L=$WS/install/dist_tt/lib/dist_tt; S=/opt/autoware/share
VI=$S/autoware_vehicle_info_utils/config/vehicle_info.param.yaml
TK=$S/autoware_launch/config/perception/object_recognition/tracking/multi_object_tracker
PC=$S/autoware_launch/config/perception
C=$S/autoware_launch/config/planning/scenario_planning/common
BP=$C/../lane_driving/behavior_planning/behavior_path_planner; BV=$C/../lane_driving/behavior_planning/behavior_velocity_planner
MP=$C/../lane_driving/motion_planning
G=$1; TABLE=$2; RUN_S=$3
X=${TT_EXTRA_ARGS:-}                      # e.g. "-p=use_sim_time:=true /system/operation_mode/state:=/tt/op_mode_state"
LOG=${TT_LOG:+--log=$TT_LOG}
PP=/opt/autoware/lib/libpointcloud_preprocessor_filter.so

# ---- lidar pipeline components (mirror of chain_node_big3.inc dec_* / cbs_* / cbm_* / dc_* / rof_*) ----
lidar_comps() {   # $1 = top|left|right [$2 = pre: without the ring outlier filter | post: without the decoder]
  local LID=$1 PRE=$2 LM LP LR LB
  case $LID in top) LM=VLS128; LP=300.0; LR=250.0; LB=128;; *) LM=VLP16; LP=180.0; LR=5.0; LB=16;; esac
  [ "$PRE" = post ] || echo "-- /opt/autoware/lib/libvelodyne_driver_ros_wrapper.so VelodyneDriverRosWrapper --name=dec_$LID
   -p=calibration_file:=/opt/autoware/share/nebula_decoders/calibration/velodyne/$LM.yaml -p=sensor_model:=$LM -p=frame_id:=velodyne_$LID
   -p=return_mode:=SingleStrongest -p=scan_phase:=$LP -p=min_range:=0.5 -p=max_range:=$LR -p=cloud_min_angle:=0 -p=cloud_max_angle:=360
   -p=launch_hw:=false -p=setup_sensor:=false $X
   velodyne_packets:=/sensing/lidar/$LID/velodyne_packets velodyne_points:=/sensing/lidar/$LID/pointcloud_raw_ex
   aw_points:=/sensing/lidar/$LID/aw_points aw_points_ex:=/sensing/lidar/$LID/aw_points_ex"
  echo "-- $PP CropBoxFilterComponent --name=cbs_$LID
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=true -p=max_queue_size:=5
   -p=min_x:=-1.1 -p=max_x:=3.79 -p=min_y:=-0.948 -p=max_y:=0.948 -p=min_z:=0.0 -p=max_z:=2.5 $X
   input:=/sensing/lidar/$LID/pointcloud_raw_ex output:=/sensing/lidar/$LID/self_cropped/pointcloud_ex
  -- $PP CropBoxFilterComponent --name=cbm_$LID
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=true -p=max_queue_size:=5
   -p=min_x:=1.8 -p=max_x:=3.2 -p=min_y:=-1.4 -p=max_y:=1.4 -p=min_z:=0.8 -p=max_z:=1.5 $X
   input:=/sensing/lidar/$LID/self_cropped/pointcloud_ex output:=/sensing/lidar/$LID/mirror_cropped/pointcloud_ex
  -- $PP DistortionCorrectorComponent --name=dc_$LID
   -p=base_frame:=base_link -p=use_imu:=true -p=use_3d_distortion_correction:=false $X
   ~/input/pointcloud:=/sensing/lidar/$LID/mirror_cropped/pointcloud_ex ~/input/twist:=/sensing/vehicle_velocity_converter/twist_with_covariance
   ~/input/imu:=/sensing/imu/imu_data ~/output/pointcloud:=/sensing/lidar/$LID/rectified/pointcloud_ex"
  [ "$PRE" = pre ] && return
  echo "-- $PP RingOutlierFilterComponent --name=rof_$LID
   -p=output_frame:=velodyne_$LID -p=distance_ratio:=1.03 -p=object_length_threshold:=0.1 -p=num_points_threshold:=4
   -p=max_rings_num:=128 -p=max_points_num_per_ring:=4000 -p=publish_outlier_pointcloud:=false -p=vertical_bins:=$LB -p=horizontal_bins:=36
   -p=noise_threshold:=2 -p=max_queue_size:=5 $X
   input:=/sensing/lidar/$LID/rectified/pointcloud_ex output:=/sensing/lidar/$LID/pointcloud_before_sync"
}

# ---- ES2 perception groups (mirror of chain_node_big3.inc concat / loc_* / obs_crop / ground / occ_* / det_* / cluster /
# shape / dofr / valid / dbt / mrg* and of chain_node.sh olf / track / pred) ----
loc_comps() {     # g_loc: concat cloud -> measurement range crop -> voxel downsample -> random downsample (-> ndt)
  echo "-- $PP CropBoxFilterComponent --name=loc_crop
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=false -p=max_queue_size:=5
   -p=min_x:=-60.0 -p=max_x:=60.0 -p=min_y:=-60.0 -p=max_y:=60.0 -p=min_z:=-30.0 -p=max_z:=50.0 $X
   input:=/sensing/lidar/concatenated/pointcloud output:=/localization/util/measurement_range/pointcloud
  -- $PP ::VoxelGridDownsampleFilterComponent --name=loc_vox
   -p=voxel_size_x:=3.0 -p=voxel_size_y:=3.0 -p=voxel_size_z:=3.0 -p=max_queue_size:=5 $X
   input:=/localization/util/measurement_range/pointcloud output:=/localization/util/voxel_grid_downsample/pointcloud
  -- $PP RandomDownsampleFilterComponent --name=loc_rand
   -p=sample_num:=1500 -p=max_queue_size:=5 $X
   input:=/localization/util/voxel_grid_downsample/pointcloud output:=/localization/util/downsample/pointcloud"
}
grid_comps() {    # g_grid: concat -> (obs_crop -> ground -> occ_obs) + occ_raw -> occ_grid   (occ_out stays its own task)
  echo "-- $PP PointCloudConcatenateDataSynchronizerComponent --name=concat
   -p=input_topics:=[/sensing/lidar/top/pointcloud_before_sync,/sensing/lidar/left/pointcloud_before_sync,/sensing/lidar/right/pointcloud_before_sync]
   -p=output_frame:=base_link -p=timeout_sec:=${CONCAT_TIMEOUT:-0.1} -p=input_twist_topic_type:=twist -p=publish_synchronized_pointcloud:=true
   -p=keep_input_frame_in_synchronized_pointcloud:=true -p=max_queue_size:=5 $X
   ~/input/twist:=/sensing/vehicle_velocity_converter/twist_with_covariance output:=/sensing/lidar/concatenated/pointcloud
  -- $PP CropBoxFilterComponent --name=obs_crop
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=false -p=max_queue_size:=5
   -p=min_x:=-100.0 -p=max_x:=150.0 -p=min_y:=-70.0 -p=max_y:=70.0 -p=min_z:=-2.5 -p=max_z:=2.5 $X
   input:=/sensing/lidar/concatenated/pointcloud output:=/perception/obstacle_segmentation/range_cropped/pointcloud
  -- /opt/autoware/lib/libautoware_ground_segmentation.so ScanGroundFilterComponent --name=ground --params-file=$VI
   -p=input_frame:=base_link -p=output_frame:=base_link -p=global_slope_max_angle_deg:=10.0 -p=local_slope_max_angle_deg:=13.0
   -p=radial_divider_angle_deg:=1.0 -p=split_points_distance_tolerance:=0.2 -p=split_height_distance:=0.2 -p=use_virtual_ground_point:=true
   -p=use_recheck_ground_cluster:=true -p=use_lowest_point:=true -p=elevation_grid_mode:=true -p=grid_size_m:=0.1 -p=grid_mode_switch_radius:=20.0
   -p=gnd_grid_buffer_size:=4 -p=detection_range_z_max:=2.5 -p=non_ground_height_threshold:=0.2 -p=low_priority_region_x:=-20.0
   -p=center_pcl_shift:=0.0 -p=max_queue_size:=5 $X
   input:=/perception/obstacle_segmentation/range_cropped/pointcloud output:=/perception/obstacle_segmentation/single_frame/pointcloud
  -- $PP PickupBasedVoxelGridDownsampleFilterComponent --name=occ_raw
   -p=voxel_size_x:=0.125 -p=voxel_size_y:=0.125 -p=voxel_size_z:=0.125 -p=max_queue_size:=5 $X
   input:=/sensing/lidar/concatenated/pointcloud output:=/perception/occupancy_grid_map/raw/downsample/pointcloud
  -- $PP PickupBasedVoxelGridDownsampleFilterComponent --name=occ_obs
   -p=voxel_size_x:=0.125 -p=voxel_size_y:=0.125 -p=voxel_size_z:=0.125 -p=max_queue_size:=5 $X
   input:=/perception/obstacle_segmentation/single_frame/pointcloud output:=/perception/occupancy_grid_map/obstacle/downsample/pointcloud
  -- /opt/autoware/lib/libpointcloud_based_occupancy_grid_map.so PointcloudBasedOccupancyGridMapNode --name=occ_grid
   --params-file=$PC/occupancy_grid_map/pointcloud_based_occupancy_grid_map.param.yaml
   --params-file=$PC/occupancy_grid_map/binary_bayes_filter_updater.param.yaml -p=updater_type:=binary_bayes_filter $X
   ~/input/obstacle_pointcloud:=/perception/occupancy_grid_map/obstacle/downsample/pointcloud ~/input/raw_pointcloud:=/perception/occupancy_grid_map/raw/downsample/pointcloud
   ~/output/occupancy_grid_map:=/perception/occupancy_grid_map/map"
}
det_comps() {     # g_det: occ_out cloud -> det_vox -> det_cmap -> cluster -> shape -> dofr -> valid / dbt -> mrg2 -> mrg1 -> olf -> track -> pred
  echo "-- $PP ::VoxelGridDownsampleFilterComponent --name=det_vox
   -p=voxel_size_x:=0.1 -p=voxel_size_y:=0.1 -p=voxel_size_z:=0.1 -p=max_queue_size:=5 $X
   input:=/perception/obstacle_segmentation/pointcloud output:=/perception/obstacle_segmentation/pointcloud_map_filtered/downsampled/pointcloud
  -- /opt/autoware/lib/libautoware_compare_map_segmentation.so ::VoxelBasedCompareMapFilterComponent --name=det_cmap
   -p=input_frame:=map -p=distance_threshold:=0.5 -p=downsize_ratio_z_axis:=0.6 -p=map_loader_radius:=150.0
   -p=map_update_distance_threshold:=10.0 -p=timer_interval_ms:=100 -p=use_dynamic_map_loading:=false -p=publish_debug_pcd:=false -p=max_queue_size:=5 $X
   input:=/perception/obstacle_segmentation/pointcloud_map_filtered/downsampled/pointcloud output:=/perception/object_recognition/detection/pointcloud_map_filtered/pointcloud
   map:=/map/pointcloud_map map_loader_service:=/map/get_differential_pointcloud_map kinematic_state:=/localization/kinematic_state
  -- /opt/autoware/lib/libautoware_euclidean_cluster_voxel_grid_node_core.so VoxelGridBasedEuclideanClusterNode --name=cluster
   --params-file=$PC/object_recognition/detection/clustering/voxel_grid_based_euclidean_cluster.param.yaml $X
   input:=/perception/object_recognition/detection/pointcloud_map_filtered/pointcloud output:=/perception/object_recognition/detection/clustering/clusters
  -- /opt/autoware/lib/libautoware_shape_estimation.so ShapeEstimationNode --name=shape
   --params-file=$S/autoware_shape_estimation/config/shape_estimation.param.yaml $X
   input:=/perception/object_recognition/detection/clustering/clusters objects:=/perception/object_recognition/detection/clustering/objects_with_feature
  -- /opt/autoware/lib/libautoware_detected_object_feature_remover.so DetectedObjectFeatureRemover --name=dofr $X
   ~/input:=/perception/object_recognition/detection/clustering/objects_with_feature ~/output:=/perception/object_recognition/detection/clustering/objects
  -- /opt/autoware/lib/libobstacle_pointcloud_based_validator.so ObstaclePointCloudBasedValidator --name=valid
   --params-file=$S/autoware_detected_object_validation/config/obstacle_pointcloud_based_validator.param.yaml $X
   ~/input/detected_objects:=/perception/object_recognition/detection/clustering/objects
   ~/input/obstacle_pointcloud:=/perception/object_recognition/detection/pointcloud_map_filtered/pointcloud
   ~/output/objects:=/perception/object_recognition/detection/clustering/validation/objects
  -- /opt/autoware/lib/libautoware_detection_by_tracker.so DetectionByTracker --name=dbt
   --params-file=$S/autoware_detection_by_tracker/config/detection_by_tracker.param.yaml $X
   ~/input/tracked_objects:=/tt/objects_tracked ~/input/initial_objects:=/perception/object_recognition/detection/clustering/objects_with_feature
   ~/output:=/perception/object_recognition/detection/detection_by_tracker/objects
  -- /opt/autoware/lib/libautoware_object_merger.so ObjectAssociationMergerNode --name=mrg2
   --params-file=$S/autoware_object_merger/config/data_association_matrix.param.yaml
   --params-file=$S/autoware_object_merger/config/overlapped_judge.param.yaml
   --params-file=$S/autoware_object_merger/config/object_association_merger.param.yaml -p=priority_mode:=2 $X
   input/object0:=/perception/object_recognition/detection/clustering/objects input/object1:=/perception/object_recognition/detection/clustering/validation/objects
   output/object:=/perception/object_recognition/detection/temporary_merged_objects
  -- /opt/autoware/lib/libautoware_object_merger.so ObjectAssociationMergerNode --name=mrg1
   --params-file=$S/autoware_object_merger/config/data_association_matrix.param.yaml
   --params-file=$S/autoware_object_merger/config/overlapped_judge.param.yaml
   --params-file=$S/autoware_object_merger/config/object_association_merger.param.yaml -p=priority_mode:=2 $X
   input/object0:=/perception/object_recognition/detection/detection_by_tracker/objects input/object1:=/perception/object_recognition/detection/temporary_merged_objects
   output/object:=/tt/objects_detected
  -- /opt/autoware/lib/libobject_lanelet_filter.so LaneletFilter --name=olf
   --params-file=$PC/object_recognition/detection/object_filter/object_lanelet_filter.param.yaml $X
   /input/object:=${OLF_IN:-/tt/objects_detected} /input/vector_map:=/map/vector_map /output/object:=/tt/objects_filtered
  -- /opt/autoware/lib/libautoware_multi_object_tracker.so MultiObjectTracker --name=track
   --params-file=$TK/multi_object_tracker_node.param.yaml --params-file=$TK/data_association_matrix.param.yaml
   -p=selected_input_channels:=[detected_objects] -p=publish_rate:=100.0
   -p=input_channels.detected_objects.topic:=${TRACK_IN:-/tt/objects_filtered} -p=input_channels.detected_objects.can_spawn_new_tracker:=true
   -p=input_channels.detected_objects.optional.name:=det -p=input_channels.detected_objects.optional.short_name:=all $X
   /output:=/tt/objects_tracked
  -- /opt/autoware/lib/libmap_based_prediction_node.so MapBasedPrediction
   --params-file=$PC/object_recognition/prediction/map_based_prediction.param.yaml --params-file=$VI $X
   /map_based_prediction/input/objects:=/tt/objects_tracked /map_based_prediction/output/objects:=/tt/objects_pred /vector_map:=/map/vector_map"
}

plan_comps() {    # g_plan (ES1): bpp -> bvp -> ebs -> popt -> mvp -> cruise -> ss -> vs -> pv, plus soc.  Mirror of the
                  # planning roles of ES1 tools/chain_node.sh.  NO --name: cruise / vs / pv remap their ABSOLUTE private
                  # names (/obstacle_cruise_planner/..., /velocity_smoother/..., /planning_validator/...) = default node names.
  echo "-- /opt/autoware/lib/libautoware_behavior_path_planner_lib.so BehaviorPathPlanner
   --params-file=$BP/behavior_path_planner.param.yaml --params-file=$BP/scene_module_manager.param.yaml
   --params-file=$BP/drivable_area_expansion.param.yaml
   --params-file=$BP/autoware_behavior_path_static_obstacle_avoidance_module/static_obstacle_avoidance.param.yaml
   --params-file=$BP/lane_change/lane_change.param.yaml --params-file=$BP/side_shift/side_shift.param.yaml
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI
   -p=launch_modules:=[autoware::behavior_path_planner::StaticObstacleAvoidanceModuleManager,autoware::behavior_path_planner::LaneChangeLeftModuleManager,autoware::behavior_path_planner::LaneChangeRightModuleManager,autoware::behavior_path_planner::SideShiftModuleManager] $X
   ~/input/route:=/planning/mission_planning/route ~/input/vector_map:=/map/vector_map ~/input/perception:=/tt/objects_pred
   ~/input/occupancy_grid_map:=${GRID_IN:-/tt/none_grid} ~/input/costmap:=/tt/none_costmap ~/input/traffic_signals:=/tt/none_signals
   ~/input/odometry:=/localization/kinematic_state ~/input/accel:=/localization/acceleration
   ~/input/scenario:=/planning/scenario_planning/scenario ~/input/lateral_offset:=/tt/none_lateral
   ~/output/path:=/tt/path_lane_id ~/output/turn_indicators_cmd:=/tt/turn_cmd ~/output/hazard_lights_cmd:=/tt/hazard_cmd
   ~/output/modified_goal:=/planning/scenario_planning/modified_goal ~/output/is_reroute_available:=/tt/bpp_reroute
   ~/output/stop_reasons:=/tt/bpp_stop_reasons
  -- /opt/autoware/lib/libautoware_behavior_velocity_planner_lib.so BehaviorVelocityPlanner -p=is_simulation:=true
   --params-file=$BV/behavior_velocity_planner.param.yaml --params-file=$BV/stop_line.param.yaml --params-file=$BV/crosswalk.param.yaml
   --params-file=$BV/detection_area.param.yaml --params-file=$BV/no_stopping_area.param.yaml --params-file=$BV/blind_spot.param.yaml
   --params-file=$BV/intersection.param.yaml --params-file=$BV/walkway.param.yaml
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI
   --params-file=$C/autoware_velocity_smoother/velocity_smoother.param.yaml --params-file=$C/autoware_velocity_smoother/Analytical.param.yaml
   -p=launch_modules:=${BVP_MODULES:-[autoware::behavior_velocity_planner::StopLineModulePlugin,autoware::behavior_velocity_planner::CrosswalkModulePlugin,autoware::behavior_velocity_planner::DetectionAreaModulePlugin,autoware::behavior_velocity_planner::NoStoppingAreaModulePlugin,autoware::behavior_velocity_planner::BlindSpotModulePlugin,autoware::behavior_velocity_planner::IntersectionModulePlugin,autoware::behavior_velocity_planner::WalkwayModulePlugin]} $X
   ~/input/path_with_lane_id:=/tt/path_lane_id ~/input/vector_map:=/map/vector_map ~/input/vehicle_odometry:=/localization/kinematic_state
   ~/input/accel:=/localization/acceleration ~/input/dynamic_objects:=/tt/objects_pred ~/input/no_ground_pointcloud:=${PC_IN:-/tt/none_pc}
   ~/input/occupancy_grid:=${GRID_IN:-/tt/none_grid} ~/input/traffic_signals:=/tt/none_signals ~/input/virtual_traffic_light_states:=/tt/none_vtl
   ~/input/external_velocity_limit_mps:=/planning/scenario_planning/max_velocity
   ~/output/path:=/tt/path_bvp ~/output/stop_reason:=/tt/bvp_stop_reason
  -- /opt/autoware/lib/libautoware_path_smoother.so ElasticBandSmoother
   --params-file=$MP/path_smoother/elastic_band_smoother.param.yaml
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI $X
   ~/input/path:=/tt/path_bvp ~/input/odometry:=/localization/kinematic_state ~/output/path:=/tt/path_ebs ~/output/traj:=/tt/traj_ebs
  -- /opt/autoware/lib/libautoware_path_optimizer.so PathOptimizer
   --params-file=$MP/autoware_path_optimizer/path_optimizer.param.yaml
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI $X
   ~/input/path:=/tt/path_ebs ~/input/odometry:=/localization/kinematic_state ~/output/path:=/tt/traj_popt
  -- /opt/autoware/lib/libautoware_motion_velocity_planner_node_lib.so MotionVelocityPlanner
   --params-file=$MP/motion_velocity_planner/motion_velocity_planner.param.yaml --params-file=$MP/motion_velocity_planner/out_of_lane.param.yaml
   --params-file=$MP/motion_velocity_planner/obstacle_velocity_limiter.param.yaml --params-file=$MP/motion_velocity_planner/dynamic_obstacle_stop.param.yaml
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI
   --params-file=$C/autoware_velocity_smoother/velocity_smoother.param.yaml --params-file=$C/autoware_velocity_smoother/Analytical.param.yaml
   -p=launch_modules:=[autoware::motion_velocity_planner::OutOfLaneModule,autoware::motion_velocity_planner::ObstacleVelocityLimiterModule,autoware::motion_velocity_planner::DynamicObstacleStopModule] $X
   ~/input/trajectory:=/tt/traj_popt ~/input/vector_map:=/map/vector_map ~/input/vehicle_odometry:=/localization/kinematic_state
   ~/input/accel:=/localization/acceleration ~/input/dynamic_objects:=/tt/objects_pred ~/input/no_ground_pointcloud:=${PC_IN:-/tt/none_pc}
   ~/input/occupancy_grid:=${GRID_IN:-/tt/none_grid} ~/input/traffic_signals:=/tt/none_signals ~/input/virtual_traffic_light_states:=/tt/none_vtl
   ~/output/trajectory:=/tt/traj_mvp ~/output/velocity_factors:=/tt/mvp_velocity_factors
  -- /opt/autoware/lib/libautoware_obstacle_cruise_planner_core.so ObstacleCruise
   --params-file=$C/../lane_driving/motion_planning/obstacle_cruise_planner/obstacle_cruise_planner.param.yaml
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI $X
   /obstacle_cruise_planner/input/trajectory:=${CRUISE_IN:-/tt/traj_ref} /obstacle_cruise_planner/input/objects:=/tt/objects_pred
   /obstacle_cruise_planner/input/odometry:=/localization/kinematic_state /obstacle_cruise_planner/input/acceleration:=/localization/acceleration
   /obstacle_cruise_planner/output/trajectory:=/tt/traj_cruise
  -- /opt/autoware/lib/libautoware_scenario_selector.so ScenarioSelector
   --params-file=$S/autoware_scenario_selector/config/scenario_selector.param.yaml $X
   ~/input/lane_driving/trajectory:=/tt/traj_cruise ~/input/parking/trajectory:=/tt/none_parking ~/input/lanelet_map:=/map/vector_map
   ~/input/route:=/planning/mission_planning/route ~/input/odometry:=/localization/kinematic_state
   ~/input/operation_mode_state:=${OPMODE_IN:-/system/operation_mode/state}
   ~/output/scenario:=/planning/scenario_planning/scenario ~/output/trajectory:=/tt/traj_ss
   input/lane_driving/trajectory:=/tt/traj_cruise input/parking/trajectory:=/tt/none_parking input/lanelet_map:=/map/vector_map
   input/route:=/planning/mission_planning/route input/odometry:=/localization/kinematic_state
   input/operation_mode_state:=${OPMODE_IN:-/system/operation_mode/state} output/scenario:=/planning/scenario_planning/scenario output/trajectory:=/tt/traj_ss
  -- /opt/autoware/lib/libautoware_velocity_smoother_node.so VelocitySmoother
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml
   --params-file=$C/autoware_velocity_smoother/velocity_smoother.param.yaml
   --params-file=$C/autoware_velocity_smoother/${VS_ALGO:-Analytical}.param.yaml --params-file=$VI
   -p=algorithm_type:=${VS_ALGO:-Analytical} -p=publish_debug_trajs:=false $X
   /velocity_smoother/input/trajectory:=${VS_IN:-/tt/traj_in} /velocity_smoother/output/trajectory:=/tt/traj_mid
   /velocity_smoother/input/external_velocity_limit_mps:=/planning/scenario_planning/max_velocity
   /velocity_smoother/input/operation_mode_state:=${OPMODE_IN:-/system/operation_mode/state} /velocity_smoother/input/acceleration:=/localization/acceleration
  -- /opt/autoware/lib/libautoware_planning_validator_component.so PlanningValidator
   --params-file=$C/planning_validator/planning_validator.param.yaml --params-file=$VI $X
   /planning_validator/input/trajectory:=${PV_IN:-/tt/traj_mid} /planning_validator/input/kinematics:=/localization/kinematic_state
   /planning_validator/output/trajectory:=/tt/traj_out
  -- /opt/autoware/lib/libautoware_surround_obstacle_checker.so SurroundObstacleChecker
   --params-file=$MP/surround_obstacle_checker/surround_obstacle_checker.param.yaml
   --params-file=$C/common.param.yaml --params-file=$C/nearest_search.param.yaml --params-file=$VI
   -p=use_pointcloud:=false -p=use_dynamic_object:=true -p=publish_debug_footprints:=false $X
   ~/input/odometry:=/localization/kinematic_state ~/input/objects:=/tt/objects_pred ~/input/pointcloud:=${PC_IN:-/tt/none_pc}
   ~/output/max_velocity:=/planning/scenario_planning/max_velocity_candidates
   ~/output/velocity_limit_clear_command:=/planning/scenario_planning/clear_velocity_limit
   ~/output/stop_reasons:=/tt/soc_stop_reasons ~/output/no_start_reason:=/tt/soc_no_start_reason"
}

case $G in
  lidar_top|lidar_left|lidar_right) COMPS=$(lidar_comps ${G#lidar_}) ;;
  lidarpre_top|lidarpre_left|lidarpre_right) COMPS=$(lidar_comps ${G#lidarpre_} pre) ;;
  lidarpost_top|lidarpost_left|lidarpost_right) COMPS=$(lidar_comps ${G#lidarpost_} post) ;;   # 10-25 (plan 7.1 F): the raw
                                              # cloud of the decoder (ES3) crosses the link, the filters run on ES2   # 10-25: the 3-MB send of rof_top
                                              # inside one job made the whole top group 107 ms p99 -> rof_top stays its own task
  loc)  COMPS=$(loc_comps) ;;
  grid) COMPS=$(grid_comps) ;;
  det)  COMPS=$(det_comps) ;;
  plan) COMPS=$(plan_comps) ;;
  *) echo "group_node.sh: unknown group $G" >&2; exit 1 ;;
esac
set -f   # no pathname expansion of the [..] lists
# word splitting on purpose: every token of the lists is one argument (no quotes / spaces inside the lists)
exec $RT $L/tt_load --group $TABLE $RUN_S $LOG $COMPS
