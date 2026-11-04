# ---- BIG3 (10-23): sensing / localization / perception of the rosbag instance, all shipped components under tt_load --------
# Topic names = Autoware's resolved names of the logging simulator (big3/node_info.txt), so the environment nodes
# (map loaders, pose initializer, TF) interoperate.  Parameters = `ros2 param dump` of the running stack (big3/params/).
# $LID = top|left|right (role suffix), $LMODEL/$LCAL/$LPHASE/$LRANGE/$LBINS per lidar (sample sensor kit lidar.launch.xml).
 g_*) exec bash "$(dirname "$0")/group_node.sh" ${1#g_} $2 $3 ;;     # 10-25: merged pipelines (several components, one process)
 dec_top|dec_left|dec_right) LID=${1#dec_}; case $LID in top) LM=VLS128; LP=300.0; LR=250.0;; *) LM=VLP16; LP=180.0; LR=5.0;; esac
   exec $RT $L/tt_load /opt/autoware/lib/libvelodyne_driver_ros_wrapper.so VelodyneDriverRosWrapper $2 $3 \
   -p=calibration_file:=/opt/autoware/share/nebula_decoders/calibration/velodyne/$LM.yaml -p=sensor_model:=$LM -p=frame_id:=velodyne_$LID \
   -p=return_mode:=SingleStrongest -p=scan_phase:=$LP -p=min_range:=0.5 -p=max_range:=$LR -p=cloud_min_angle:=0 -p=cloud_max_angle:=360 \
   -p=launch_hw:=false -p=setup_sensor:=false $LOGARG \
   velodyne_packets:=/sensing/lidar/$LID/velodyne_packets velodyne_points:=/sensing/lidar/$LID/pointcloud_raw_ex \
   aw_points:=/sensing/lidar/$LID/aw_points aw_points_ex:=/sensing/lidar/$LID/aw_points_ex ;;
 cbs_top|cbs_left|cbs_right) LID=${1#cbs_}
   exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so CropBoxFilterComponent $2 $3 \
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=true -p=max_queue_size:=5 \
   -p=min_x:=-1.1 -p=max_x:=3.79 -p=min_y:=-0.948 -p=max_y:=0.948 -p=min_z:=0.0 -p=max_z:=2.5 $LOGARG \
   input:=/sensing/lidar/$LID/pointcloud_raw_ex output:=/sensing/lidar/$LID/self_cropped/pointcloud_ex ;;
 cbm_top|cbm_left|cbm_right) LID=${1#cbm_}
   exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so CropBoxFilterComponent $2 $3 \
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=true -p=max_queue_size:=5 \
   -p=min_x:=1.8 -p=max_x:=3.2 -p=min_y:=-1.4 -p=max_y:=1.4 -p=min_z:=0.8 -p=max_z:=1.5 $LOGARG \
   input:=/sensing/lidar/$LID/self_cropped/pointcloud_ex output:=/sensing/lidar/$LID/mirror_cropped/pointcloud_ex ;;
 dc_top|dc_left|dc_right) LID=${1#dc_}
   exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so DistortionCorrectorComponent $2 $3 \
   -p=base_frame:=base_link -p=use_imu:=true -p=use_3d_distortion_correction:=false $LOGARG \
   '~/input/pointcloud:='/sensing/lidar/$LID/mirror_cropped/pointcloud_ex '~/input/twist:='/sensing/vehicle_velocity_converter/twist_with_covariance \
   '~/input/imu:='/sensing/imu/imu_data '~/output/pointcloud:='/sensing/lidar/$LID/rectified/pointcloud_ex ;;
 rof_top|rof_left|rof_right) LID=${1#rof_}; case $LID in top) LB=128;; *) LB=16;; esac
   exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so RingOutlierFilterComponent $2 $3 \
   -p=output_frame:=velodyne_$LID -p=distance_ratio:=1.03 -p=object_length_threshold:=0.1 -p=num_points_threshold:=4 \
   -p=max_rings_num:=128 -p=max_points_num_per_ring:=4000 -p=publish_outlier_pointcloud:=false -p=vertical_bins:=$LB -p=horizontal_bins:=36 \
   -p=noise_threshold:=2 -p=max_queue_size:=5 $LOGARG \
   input:=/sensing/lidar/$LID/rectified/pointcloud_ex output:=/sensing/lidar/$LID/pointcloud_before_sync ;;
 concat) exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so PointCloudConcatenateDataSynchronizerComponent $2 $3 \
   -p=input_topics:="[/sensing/lidar/top/pointcloud_before_sync,/sensing/lidar/left/pointcloud_before_sync,/sensing/lidar/right/pointcloud_before_sync]" \
   -p=output_frame:=base_link -p=timeout_sec:=${CONCAT_TIMEOUT:-0.1} -p=input_twist_topic_type:=twist -p=publish_synchronized_pointcloud:=true \
   -p=keep_input_frame_in_synchronized_pointcloud:=true -p=max_queue_size:=5 $LOGARG \
   '~/input/twist:='/sensing/vehicle_velocity_converter/twist_with_covariance output:=/sensing/lidar/concatenated/pointcloud ;;
 imu) exec $RT $L/tt_load /opt/autoware/lib/libimu_corrector.so imu_corrector::ImuCorrector $2 $3 \
   -p=angular_velocity_offset_x:=-0.005799 -p=angular_velocity_offset_y:=-0.007148 -p=angular_velocity_offset_z:=-0.001499 \
   -p=angular_velocity_stddev_xx:=0.00339 -p=angular_velocity_stddev_yy:=0.00339 -p=angular_velocity_stddev_zz:=0.00339 \
   -p=acceleration_stddev:=10000.0 -p=base_link:=base_link $LOGARG input:=/sensing/imu/tamagawa/imu_raw output:=/sensing/imu/imu_data ;;
 vvc) exec $RT $L/tt_load /opt/autoware/lib/libvehicle_velocity_converter.so VehicleVelocityConverter $2 $3 \
   -p=frame_id:=base_link -p=speed_scale_factor:=1.0 -p=velocity_stddev_xx:=0.2 -p=angular_velocity_stddev_zz:=0.1 $LOGARG \
   velocity_status:=/vehicle/status/velocity_status twist_with_covariance:=/sensing/vehicle_velocity_converter/twist_with_covariance ;;
 gyro) exec $RT $L/tt_load /opt/autoware/lib/libautoware_gyro_odometer.so GyroOdometerNode $2 $3 \
   --params-file=/opt/autoware/share/autoware_gyro_odometer/config/gyro_odometer.param.yaml $LOGARG \
   vehicle/twist_with_covariance:=/sensing/vehicle_velocity_converter/twist_with_covariance imu:=/sensing/imu/imu_data \
   twist_raw:=/localization/twist_estimator/gyro_twist_raw twist_with_covariance_raw:=/localization/twist_estimator/twist_with_covariance_raw \
   twist:=/localization/twist_estimator/gyro_twist twist_with_covariance:=/localization/twist_estimator/twist_with_covariance ;;
 ekf) exec $RT $L/tt_load /opt/autoware/lib/libekf_localizer.so EKFLocalizer $2 $3 \
   --params-file=$S/autoware_launch/config/localization/ekf_localizer.param.yaml $LOGARG \
   in_pose_with_covariance:=/localization/pose_estimator/pose_with_covariance in_twist_with_covariance:=/localization/twist_estimator/twist_with_covariance \
   initialpose:=/initialpose3d trigger_node_srv:=/localization/pose_twist_fusion_filter/trigger_node \
   ekf_odom:=/localization/pose_twist_fusion_filter/kinematic_state ekf_pose:=/localization/pose_twist_fusion_filter/pose \
   ekf_pose_with_covariance:=/localization/pose_twist_fusion_filter/pose_with_covariance ekf_biased_pose:=/localization/pose_twist_fusion_filter/biased_pose \
   ekf_biased_pose_with_covariance:=/localization/pose_twist_fusion_filter/biased_pose_with_covariance \
   ekf_twist:=/localization/pose_twist_fusion_filter/twist ekf_twist_with_covariance:=/localization/pose_twist_fusion_filter/twist_with_covariance ;;
 t2a) exec $RT $L/tt_load /opt/autoware/lib/libautoware_twist2accel.so Twist2Accel $2 $3 \
   --params-file=$S/autoware_launch/config/localization/twist2accel.param.yaml $LOGARG \
   input/odom:=/localization/kinematic_state input/twist:=/localization/twist_estimator/twist_with_covariance output/accel:=/localization/acceleration ;;
 loc_crop) exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so CropBoxFilterComponent $2 $3 \
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=false -p=max_queue_size:=5 \
   -p=min_x:=-60.0 -p=max_x:=60.0 -p=min_y:=-60.0 -p=max_y:=60.0 -p=min_z:=-30.0 -p=max_z:=50.0 $LOGARG \
   input:=/sensing/lidar/concatenated/pointcloud output:=/localization/util/measurement_range/pointcloud ;;
 loc_vox) exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so ::VoxelGridDownsampleFilterComponent $2 $3 \
   -p=voxel_size_x:=3.0 -p=voxel_size_y:=3.0 -p=voxel_size_z:=3.0 -p=max_queue_size:=5 $LOGARG \
   input:=/localization/util/measurement_range/pointcloud output:=/localization/util/voxel_grid_downsample/pointcloud ;;
 loc_rand) exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so RandomDownsampleFilterComponent $2 $3 \
   -p=sample_num:=1500 -p=max_queue_size:=5 $LOGARG \
   input:=/localization/util/voxel_grid_downsample/pointcloud output:=/localization/util/downsample/pointcloud ;;
 ndt) exec $RT $L/tt_load /opt/autoware/lib/libndt_scan_matcher.so NDTScanMatcher $2 $3 \
   --params-file=/opt/autoware/share/ndt_scan_matcher/config/ndt_scan_matcher.param.yaml -p=initial_pose_estimation.particles_num:=50 \
   -p=initial_pose_estimation.n_startup_trials:=25 -p=score_estimation.converged_param_nearest_voxel_transformation_likelihood:=1.5 $LOGARG \
   points_raw:=/localization/util/downsample/pointcloud ekf_pose_with_covariance:=/localization/pose_twist_fusion_filter/biased_pose_with_covariance \
   regularization_pose_with_covariance:=/sensing/gnss/pose_with_covariance trigger_node_srv:=/localization/pose_estimator/trigger_node \
   ndt_align_srv:=/localization/pose_estimator/ndt_align_srv ndt_pose:=/localization/pose_estimator/pose \
   ndt_pose_with_covariance:=/localization/pose_estimator/pose_with_covariance pcd_loader_service:=/map/get_differential_pointcloud_map ;;
 obs_crop) exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so CropBoxFilterComponent $2 $3 \
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=false -p=max_queue_size:=5 \
   -p=min_x:=-100.0 -p=max_x:=150.0 -p=min_y:=-70.0 -p=max_y:=70.0 -p=min_z:=-2.5 -p=max_z:=2.5 $LOGARG \
   input:=/sensing/lidar/concatenated/pointcloud output:=/perception/obstacle_segmentation/range_cropped/pointcloud ;;
 ground) exec $RT $L/tt_load /opt/autoware/lib/libautoware_ground_segmentation.so ScanGroundFilterComponent $2 $3 --params-file=$VI \
   -p=input_frame:=base_link -p=output_frame:=base_link -p=global_slope_max_angle_deg:=10.0 -p=local_slope_max_angle_deg:=13.0 \
   -p=radial_divider_angle_deg:=1.0 -p=split_points_distance_tolerance:=0.2 -p=split_height_distance:=0.2 -p=use_virtual_ground_point:=true \
   -p=use_recheck_ground_cluster:=true -p=use_lowest_point:=true -p=elevation_grid_mode:=true -p=grid_size_m:=0.1 -p=grid_mode_switch_radius:=20.0 \
   -p=gnd_grid_buffer_size:=4 -p=detection_range_z_max:=2.5 -p=non_ground_height_threshold:=0.2 -p=low_priority_region_x:=-20.0 \
   -p=center_pcl_shift:=0.0 -p=max_queue_size:=5 $LOGARG \
   input:=/perception/obstacle_segmentation/range_cropped/pointcloud output:=/perception/obstacle_segmentation/single_frame/pointcloud ;;
 occ_raw) exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so PickupBasedVoxelGridDownsampleFilterComponent $2 $3 \
   -p=voxel_size_x:=0.125 -p=voxel_size_y:=0.125 -p=voxel_size_z:=0.125 -p=max_queue_size:=5 $LOGARG \
   input:=/sensing/lidar/concatenated/pointcloud output:=/perception/occupancy_grid_map/raw/downsample/pointcloud ;;
 occ_obs) exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so PickupBasedVoxelGridDownsampleFilterComponent $2 $3 \
   -p=voxel_size_x:=0.125 -p=voxel_size_y:=0.125 -p=voxel_size_z:=0.125 -p=max_queue_size:=5 $LOGARG \
   input:=/perception/obstacle_segmentation/single_frame/pointcloud output:=/perception/occupancy_grid_map/obstacle/downsample/pointcloud ;;
 occ_grid) exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_based_occupancy_grid_map.so PointcloudBasedOccupancyGridMapNode $2 $3 \
   --params-file=$S/autoware_launch/config/perception/occupancy_grid_map/pointcloud_based_occupancy_grid_map.param.yaml \
   --params-file=$S/autoware_launch/config/perception/occupancy_grid_map/binary_bayes_filter_updater.param.yaml -p=updater_type:=binary_bayes_filter $LOGARG \
   '~/input/obstacle_pointcloud:='/perception/occupancy_grid_map/obstacle/downsample/pointcloud '~/input/raw_pointcloud:='/perception/occupancy_grid_map/raw/downsample/pointcloud \
   '~/output/occupancy_grid_map:='/perception/occupancy_grid_map/map ;;
 occ_out) exec $RT $L/tt_load /opt/autoware/lib/libautoware_occupancy_grid_map_outlier_filter.so OccupancyGridMapOutlierFilterComponent $2 $3 \
   -p=map_frame:=map -p=base_link_frame:=base_link -p=cost_threshold:=45 -p=enable_debugger:=false -p=radius_search_2d_filter.search_radius:=1.0 \
   -p=radius_search_2d_filter.min_points_and_distance_ratio:=400.0 -p=radius_search_2d_filter.min_points:=4 -p=radius_search_2d_filter.max_points:=70 \
   -p=radius_search_2d_filter.max_filter_points_nb:=15000 -p=use_radius_search_2d_filter:=true $LOGARG \
   '~/input/pointcloud:='/perception/obstacle_segmentation/single_frame/pointcloud '~/input/occupancy_grid_map:='/perception/occupancy_grid_map/map \
   '~/output/pointcloud:='/perception/obstacle_segmentation/pointcloud ;;
 det_vox) exec $RT $L/tt_load /opt/autoware/lib/libpointcloud_preprocessor_filter.so ::VoxelGridDownsampleFilterComponent $2 $3 \
   -p=voxel_size_x:=0.1 -p=voxel_size_y:=0.1 -p=voxel_size_z:=0.1 -p=max_queue_size:=5 $LOGARG \
   input:=/perception/obstacle_segmentation/pointcloud output:=/perception/obstacle_segmentation/pointcloud_map_filtered/downsampled/pointcloud ;;
 det_cmap) exec $RT $L/tt_load /opt/autoware/lib/libautoware_compare_map_segmentation.so ::VoxelBasedCompareMapFilterComponent $2 $3 \
   -p=input_frame:=map -p=distance_threshold:=0.5 -p=downsize_ratio_z_axis:=0.6 -p=map_loader_radius:=150.0 \
   -p=map_update_distance_threshold:=10.0 -p=timer_interval_ms:=100 -p=use_dynamic_map_loading:=false -p=publish_debug_pcd:=false -p=max_queue_size:=5 $LOGARG \
   input:=/perception/obstacle_segmentation/pointcloud_map_filtered/downsampled/pointcloud output:=/perception/object_recognition/detection/pointcloud_map_filtered/pointcloud \
   map:=/map/pointcloud_map map_loader_service:=/map/get_differential_pointcloud_map kinematic_state:=/localization/kinematic_state ;;
 cluster) exec $RT $L/tt_load /opt/autoware/lib/libautoware_euclidean_cluster_voxel_grid_node_core.so VoxelGridBasedEuclideanClusterNode $2 $3 \
   --params-file=$S/autoware_launch/config/perception/object_recognition/detection/clustering/voxel_grid_based_euclidean_cluster.param.yaml $LOGARG \
   input:=/perception/object_recognition/detection/pointcloud_map_filtered/pointcloud output:=/perception/object_recognition/detection/clustering/clusters ;;
 shape) exec $RT $L/tt_load /opt/autoware/lib/libautoware_shape_estimation.so ShapeEstimationNode $2 $3 \
   --params-file=/opt/autoware/share/autoware_shape_estimation/config/shape_estimation.param.yaml $LOGARG \
   input:=/perception/object_recognition/detection/clustering/clusters objects:=/perception/object_recognition/detection/clustering/objects_with_feature ;;
 dofr) exec $RT $L/tt_load /opt/autoware/lib/libautoware_detected_object_feature_remover.so DetectedObjectFeatureRemover $2 $3 $LOGARG \
   '~/input:='/perception/object_recognition/detection/clustering/objects_with_feature '~/output:='/perception/object_recognition/detection/clustering/objects ;;
 valid) exec $RT $L/tt_load /opt/autoware/lib/libobstacle_pointcloud_based_validator.so ObstaclePointCloudBasedValidator $2 $3 \
   --params-file=/opt/autoware/share/autoware_detected_object_validation/config/obstacle_pointcloud_based_validator.param.yaml $LOGARG \
   '~/input/detected_objects:='/perception/object_recognition/detection/clustering/objects \
   '~/input/obstacle_pointcloud:='/perception/object_recognition/detection/pointcloud_map_filtered/pointcloud \
   '~/output/objects:='/perception/object_recognition/detection/clustering/validation/objects ;;
 dbt) exec $RT $L/tt_load /opt/autoware/lib/libautoware_detection_by_tracker.so DetectionByTracker $2 $3 \
   --params-file=/opt/autoware/share/autoware_detection_by_tracker/config/detection_by_tracker.param.yaml $LOGARG \
   '~/input/tracked_objects:='/tt/objects_tracked '~/input/initial_objects:='/perception/object_recognition/detection/clustering/objects_with_feature \
   '~/output:='/perception/object_recognition/detection/detection_by_tracker/objects ;;
 mrg2) exec $RT $L/tt_load /opt/autoware/lib/libautoware_object_merger.so ObjectAssociationMergerNode $2 $3 \
   --params-file=/opt/autoware/share/autoware_object_merger/config/data_association_matrix.param.yaml \
   --params-file=/opt/autoware/share/autoware_object_merger/config/overlapped_judge.param.yaml \
   --params-file=/opt/autoware/share/autoware_object_merger/config/object_association_merger.param.yaml -p=priority_mode:=2 $LOGARG \
   input/object0:=/perception/object_recognition/detection/clustering/objects input/object1:=/perception/object_recognition/detection/clustering/validation/objects \
   output/object:=/perception/object_recognition/detection/temporary_merged_objects ;;
 mrg1) exec $RT $L/tt_load /opt/autoware/lib/libautoware_object_merger.so ObjectAssociationMergerNode $2 $3 \
   --params-file=/opt/autoware/share/autoware_object_merger/config/data_association_matrix.param.yaml \
   --params-file=/opt/autoware/share/autoware_object_merger/config/overlapped_judge.param.yaml \
   --params-file=/opt/autoware/share/autoware_object_merger/config/object_association_merger.param.yaml -p=priority_mode:=2 $LOGARG \
   input/object0:=/perception/object_recognition/detection/detection_by_tracker/objects input/object1:=/perception/object_recognition/detection/temporary_merged_objects \
   output/object:=/tt/objects_detected ;;
# ---- BIG3 environment (free running, no table) ----
 wait3) exec sleep $2 ;;
 bag) [ -n "${BAG_WAIT:-}" ] && python3 "$(dirname "$0")/wait_discovery.py" $BAG_WAIT; sleep ${BAG_DELAY_S:-0}; if [ -n "${BAG_PHASE_MS:-}" ]; then exec python3 "$(dirname "$0")/bag_start.py" ${BAG:-/exp/sample/sample-rosbag-300s} ${BAG_RATE:-1.0} $BAG_PHASE_MS ${BAG_SCAN_OFF_MS:-197.8}; fi; echo "bag: play starts at $(date +%s%N)"; exec ros2 bag play ${BAG:-/exp/sample/sample-rosbag-300s} --loop -r ${BAG_RATE:-1.0} -s sqlite3 ;;   # 10-28: BAG_PHASE_MS = aligned start (bag_start.py)   # 10-25: BAG_DELAY_S = no lidar input until discovery settled (TF-lookup failures make the crop filters spawn nodes)
 env3) exec bash $(dirname "$0")/big3_env.sh $3 ;;
