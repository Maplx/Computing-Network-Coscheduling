#!/bin/bash
# big3_env.sh <run_s>   (ES2, inside ttdev; started by chain_node.sh role env3)   -- v2 (10-24): SLIM environment
# Only what the scheduled nodes cannot provide themselves, as few DDS participants as possible (the full logging
# simulator launch put ~45 participants on ES2 and endpoint discovery between 83 participants took minutes):
#   1. vehicle TF + map loaders (pointcloud map with the differential-load service, lanelet2 map, map projection,
#      map tf): the logging-simulator launch with everything else off  (~7 processes)
#   2. gnss_poser (GNSS -> map-frame pose for the initialization)
#   3. pose_initializer (align service to the scheduled NDT, activation of the scheduled NDT/EKF)
# Then /localization/initialize is called until the EKF reports initialized.
source /opt/autoware/setup.bash
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp HOME=${HOME3:-/home2/big2_deploy/sample}
MAP3=${MAP3:-/home2/big2_deploy/sample/sample-map-rosbag}
RUN_S=${1:-300}
S=/opt/autoware/share
ros2 launch autoware_launch logging_simulator.launch.xml map_path:=$MAP3 vehicle_model:=sample_vehicle sensor_model:=sample_sensor_kit \
  rviz:=false vehicle:=true map:=true sensing:=false localization:=false perception:=false planning:=false control:=false system:=false \
  > /tmp/big3_env_launch.log 2>&1 &
LP=$!
ros2 run autoware_gnss_poser gnss_poser --ros-args -r __ns:=/sensing/gnss -r __node:=gnss_poser \
  --params-file $S/autoware_gnss_poser/config/gnss_poser.param.yaml -p use_sim_time:=true -p use_gnss_ins_orientation:=true \
  -r fix:=/sensing/gnss/ublox/nav_sat_fix -r autoware_orientation:=/autoware_orientation -r gnss_pose:=/sensing/gnss/pose \
  -r gnss_pose_cov:=/sensing/gnss/pose_with_covariance -r gnss_fixed:=/sensing/gnss/fixed > /tmp/big3_env_gnss.log 2>&1 &
GP=$!
ros2 run autoware_pose_initializer autoware_pose_initializer_node --ros-args -r __ns:=/localization/util \
  --params-file /ws/pose_initializer_big3.param.yaml -p use_sim_time:=true \
  -p map_height_fitter.map_loader_name:=/map/pointcloud_map_loader -p map_height_fitter.target:=pointcloud_map \
  -r yabloc_align:=/localization/pose_estimator/yabloc/initializer/yabloc_align_srv -r ndt_align:=/localization/pose_estimator/ndt_align_srv \
  -r stop_check_twist:=/sensing/vehicle_velocity_converter/twist_with_covariance -r gnss_pose_cov:=/sensing/gnss/pose_with_covariance \
  -r pose_reset:=/initialpose3d -r ekf_trigger_node:=/localization/pose_twist_fusion_filter/trigger_node \
  -r ndt_trigger_node:=/localization/pose_estimator/trigger_node \
  -r '~/pointcloud_map:=/map/pointcloud_map' -r '~/partial_map_load:=/map/get_partial_pointcloud_map' -r '~/vector_map:=/map/vector_map' \
  > /tmp/big3_env_poseinit.log 2>&1 &
PP=$!
# v7 (10-25): compare-map filter with the STATIC whole map (/map/pointcloud_map, 5 MB): with dynamic loading it called the
# map loader's service from its timer callback and waited in the same single-threaded executor -> 'Waiting for response...'
# forever (Q19-Q27), so cluster..olf never got input.
# v6 (10-24): NDT / compare-map filter with their FIXED participant index configs (ndt.xml / det_cmap.xml, in every
# scheduled node's peer list) -- with the env's auto-index config the scheduled loc_rand publisher reached NDT only after
# 5-6 min (TBBIG3_15-17) or never (TBBIG3_18: 'No InputSource' for 12 min, every align failed)
# NDT and the compare-map filter as free processes (see export_big3.py ENV_FREE): same parameters / remaps as chain_node.sh
if [ "${NDT_FREE:-0}" = 1 ]; then   # v9 (10-25): NDT is scheduled (tt_load TT_CLIENT_THREAD); the free copy only on request
CYCLONEDDS_URI=file:///ws/cfg/ndt.xml taskset -c 5-8 ros2 run ndt_scan_matcher ndt_scan_matcher_node --ros-args -r __ns:=/localization/pose_estimator -r __node:=ndt_scan_matcher   --params-file $S/ndt_scan_matcher/config/ndt_scan_matcher.param.yaml -p use_sim_time:=true   -p initial_pose_estimation.particles_num:=50 -p initial_pose_estimation.n_startup_trials:=25 -p score_estimation.converged_param_nearest_voxel_transformation_likelihood:=1.5   -r points_raw:=/localization/util/downsample/pointcloud -r ekf_pose_with_covariance:=/localization/pose_twist_fusion_filter/biased_pose_with_covariance   -r regularization_pose_with_covariance:=/sensing/gnss/pose_with_covariance -r trigger_node_srv:=/localization/pose_estimator/trigger_node   -r ndt_align_srv:=/localization/pose_estimator/ndt_align_srv -r ndt_pose:=/localization/pose_estimator/pose   -r ndt_pose_with_covariance:=/localization/pose_estimator/pose_with_covariance -r pcd_loader_service:=/map/get_differential_pointcloud_map   > /tmp/big3_env_ndt.log 2>&1 &
NP=$!
fi
if [ "${CMAP_FREE:-0}" = 1 ]; then   # v8 (10-25): det_cmap is scheduled again; the free copy only on request
CYCLONEDDS_URI=file:///ws/cfg/det_cmap.xml ros2 run autoware_compare_map_segmentation voxel_based_compare_map_filter_node --ros-args -r __ns:=/perception/object_recognition/detection -r __node:=voxel_based_compare_map_filter   -p use_sim_time:=true -p input_frame:=map -p distance_threshold:=0.5 -p downsize_ratio_z_axis:=0.6 -p map_loader_radius:=150.0   -p map_update_distance_threshold:=10.0 -p timer_interval_ms:=100 -p use_dynamic_map_loading:=false -p publish_debug_pcd:=false -p max_queue_size:=5   -r input:=/perception/obstacle_segmentation/pointcloud_map_filtered/downsampled/pointcloud -r output:=/perception/object_recognition/detection/pointcloud_map_filtered/pointcloud   -r map:=/map/pointcloud_map -r map_loader_service:=/map/get_differential_pointcloud_map -r kinematic_state:=/localization/kinematic_state   > /tmp/big3_env_cmap.log 2>&1 &
CP=$!
fi
echo "env3 v2: launch pid $LP, gnss_poser $GP, pose_initializer $PP at $(date +%T)"
# initialization (v5, 10-24): big3_reinit.py = watchdog node: calls /localization/initialize when the state is not 3 or the
# EKF pose is > 20 m from the GNSS pose for 2 s (the 30-s drive teleports back to its start every 30 s and the EKF
# rejects the jump), one call at a time (v4 history: stock 200-particle align took minutes and the 45-s re-trigger
# queued aligns -> state 2 forever; 50 particles / acceptance 1.5 since v4).  Runs in the foreground until RUN_S-15 s.
python3 /ws/big3_reinit.py --run=$((RUN_S > 115 ? RUN_S - 15 : 100)) --start=${REINIT_START_S:-100} ${REINIT_POSE:+--start-pose=$REINIT_POSE} --dist=20 --hold=1 2>&1 | grep --line-buffered -v "^$"
kill $LP $GP $PP $NP $CP 2>/dev/null; sleep 2; pkill -9 -f "logging_simulator.launch.xml"; pkill -9 -f component_container; pkill -9 -f gnss_pose[r]; pkill -9 -f pose_initialize[r]; pkill -9 -f ndt_scan_matcher_nod[e]; pkill -9 -f compare_map_filter_nod[e]; echo "env3 done"
