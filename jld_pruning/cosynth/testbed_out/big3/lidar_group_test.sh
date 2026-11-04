#!/bin/bash
# lidar_group_test.sh <group|split> [run_s]   (inside ttdev on ES3; single-host test, 10-25, step B of plan section 7)
# Top-lidar pipeline dec_top -> cbs_top -> cbm_top -> dc_top -> rof_top driven by the sample rosbag on this host only:
#   group = ONE tt_load process with the five components (intra-process comms, one job per 100 ms at offset 0)
#   split = the five separate tt_load processes as deployed (one DDS hop per stage, staggered releases)
# Environment started here: vehicle TF (logging_simulator launch, vehicle only), imu + vvc under tt_load (dc_top's
# twist / imu inputs), the bag.  Everything is killed by PID at the end (never pkill: ES3 is shared).
# Output: per-stage exec time median / p99 / max and active share from the tt_load CSVs, rate of the final output topic.
set +u
MODE=${1:-group}; RUN_S=${2:-90}
D=/tmp/lgt_$MODE; rm -rf $D; mkdir -p $D
source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash; source /ws/install/setup.bash
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
sed -e 's#<ParticipantIndex>[0-9]*</ParticipantIndex>#<ParticipantIndex>auto</ParticipantIndex>#' \
    -e 's#<MaxAutoParticipantIndex>32</MaxAutoParticipantIndex>#<MaxAutoParticipantIndex>300</MaxAutoParticipantIndex>#' /ws/cfg/dec_top.xml > $D/auto.xml
export CYCLONEDDS_URI=file://$D/auto.xml
L=/ws/install/dist_tt/lib/dist_tt
PIDS=()
# everything inside this container is ours: leftovers of earlier tests / runs (a bag player outlives its run; the launch's
# children survive the kill of the launch) distort the measurement (two bags -> 18 Hz clouds, 10-25) -> clear them first
leftovers() { pkill -9 -f 'ros2 bag pla[y]'; pkill -9 -f 'robot_state_publishe[r]'; pkill -9 -f 'web_server.p[y]'; pkill -9 -f 'initial_pose_adaptor_nod[e]'; pkill -9 -f 'component_containe[r]'; pkill -9 -x tt_load; pkill -9 -f 'topic_probe.p[y]'; pkill -9 -f 'stamp_probe.p[y]'; sleep 1; }
cleanup() { for p in "${PIDS[@]}"; do kill $p 2>/dev/null; done; sleep 2; for p in "${PIDS[@]}"; do kill -9 $p 2>/dev/null; done; leftovers; }
leftovers
echo "live ros processes before the test: $(ps -eo stat,args | grep -v '^Z' | grep -c -E 'ros-arg[s]|ros2 ba[g]|tt_loa[d]')"
trap cleanup EXIT
# 1. vehicle TF (robot_state_publisher of the sample sensor kit)
ros2 launch autoware_launch logging_simulator.launch.xml map_path:=/exp/sample/sample-map-rosbag vehicle_model:=sample_vehicle \
  sensor_model:=sample_sensor_kit rviz:=false vehicle:=true map:=false sensing:=false localization:=false perception:=false \
  planning:=false control:=false system:=false > $D/env.log 2>&1 &
PIDS+=($!)
sleep 12
# 2. imu + vvc (single mode, as deployed)
export TT_PRIO=80 TT_SPIN_ALL_MS=50 TT_EXTRA_ARGS="-p=use_sim_time:=true"
RT="taskset -c 1" TT_LOG=$D/imu.csv WS=/ws bash /ws/chain_node.sh imu 50:0 $((RUN_S + 30)) > $D/imu.log 2>&1 & PIDS+=($!)
RT="taskset -c 1" TT_LOG=$D/vvc.csv WS=/ws bash /ws/chain_node.sh vvc 50:1 $((RUN_S + 30)) > $D/vvc.log 2>&1 & PIDS+=($!)
# 3. the pipeline
LM=VLS128; LP=300.0; LR=250.0; LID=top; LB=128
DEC="/opt/autoware/lib/libvelodyne_driver_ros_wrapper.so VelodyneDriverRosWrapper --name=dec_top
   -p=calibration_file:=/opt/autoware/share/nebula_decoders/calibration/velodyne/$LM.yaml -p=sensor_model:=$LM -p=frame_id:=velodyne_$LID
   -p=return_mode:=SingleStrongest -p=scan_phase:=$LP -p=min_range:=0.5 -p=max_range:=$LR -p=cloud_min_angle:=0 -p=cloud_max_angle:=360
   -p=launch_hw:=false -p=setup_sensor:=false -p=use_sim_time:=true
   velodyne_packets:=/sensing/lidar/$LID/velodyne_packets velodyne_points:=/sensing/lidar/$LID/pointcloud_raw_ex
   aw_points:=/sensing/lidar/$LID/aw_points aw_points_ex:=/sensing/lidar/$LID/aw_points_ex"
CBS="/opt/autoware/lib/libpointcloud_preprocessor_filter.so CropBoxFilterComponent --name=cbs_top
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=true -p=max_queue_size:=5
   -p=min_x:=-1.1 -p=max_x:=3.79 -p=min_y:=-0.948 -p=max_y:=0.948 -p=min_z:=0.0 -p=max_z:=2.5 -p=use_sim_time:=true
   input:=/sensing/lidar/$LID/pointcloud_raw_ex output:=/sensing/lidar/$LID/self_cropped/pointcloud_ex"
CBM="/opt/autoware/lib/libpointcloud_preprocessor_filter.so CropBoxFilterComponent --name=cbm_top
   -p=input_frame:=base_link -p=output_frame:=base_link -p=negative:=true -p=max_queue_size:=5
   -p=min_x:=1.8 -p=max_x:=3.2 -p=min_y:=-1.4 -p=max_y:=1.4 -p=min_z:=0.8 -p=max_z:=1.5 -p=use_sim_time:=true
   input:=/sensing/lidar/$LID/self_cropped/pointcloud_ex output:=/sensing/lidar/$LID/mirror_cropped/pointcloud_ex"
DC="/opt/autoware/lib/libpointcloud_preprocessor_filter.so DistortionCorrectorComponent --name=dc_top
   -p=base_frame:=base_link -p=use_imu:=true -p=use_3d_distortion_correction:=false -p=use_sim_time:=true
   ~/input/pointcloud:=/sensing/lidar/$LID/mirror_cropped/pointcloud_ex ~/input/twist:=/sensing/vehicle_velocity_converter/twist_with_covariance
   ~/input/imu:=/sensing/imu/imu_data ~/output/pointcloud:=/sensing/lidar/$LID/rectified/pointcloud_ex"
ROF="/opt/autoware/lib/libpointcloud_preprocessor_filter.so RingOutlierFilterComponent --name=rof_top
   -p=output_frame:=velodyne_$LID -p=distance_ratio:=1.03 -p=object_length_threshold:=0.1 -p=num_points_threshold:=4
   -p=max_rings_num:=128 -p=max_points_num_per_ring:=4000 -p=publish_outlier_pointcloud:=false -p=vertical_bins:=$LB -p=horizontal_bins:=36
   -p=noise_threshold:=2 -p=max_queue_size:=5 -p=use_sim_time:=true
   input:=/sensing/lidar/$LID/rectified/pointcloud_ex output:=/sensing/lidar/$LID/pointcloud_before_sync"
export TT_SPIN_ALL_MS=${TT_SPIN_ALL_MS_PIPE:-90}
if [ "$MODE" = all3 ]; then     # the three lidar groups through group_node.sh (the deployment path), cpus 3/4/5
  for LID in top left right; do
    cpu=$([ $LID = top ] && echo 4 || ([ $LID = left ] && echo 3 || echo 5))
    RT="taskset -c $cpu" TT_LOG=$D/lidar_$LID.csv TT_EXTRA_ARGS="-p=use_sim_time:=true" WS=/ws bash /ws/group_node.sh lidar_$LID 100:0 $((RUN_S + 20)) > $D/lidar_$LID.log 2>&1 & PIDS+=($!)
  done
elif [ "$MODE" = group ]; then
  taskset -c 4 $L/tt_load --group 100:0 $((RUN_S + 20)) --log=$D/lidar_top.csv -- $DEC -- $CBS -- $CBM -- $DC -- $ROF > $D/lidar_top.log 2>&1 & PIDS+=($!)
else
  # single mode: <lib> <class> <table> <run_s> [args] -- the lib/class are the first two words of each list
  one() { local v="$1" tab="$2" cpu="$3" name="$4"; set -- $v; local lib=$1 cls=$2; shift 2
          taskset -c $cpu $L/tt_load $lib $cls $tab $((RUN_S + 20)) --log=$D/$name.csv "$@" > $D/$name.log 2>&1 & PIDS+=($!); }
  one "$DEC" 100:0  2 dec_top; one "$CBS" 100:13 3 cbs_top; one "$CBM" 100:33 3 cbm_top; one "$DC" 100:45 4 dc_top; one "$ROF" 100:70 5 rof_top
fi
sleep 8
# 4. the bag (from the start: 6 participants, no discovery problem)
taskset -c 1 ros2 bag play /exp/sample/sample-rosbag-1200s --loop -r 1.0 -s sqlite3 > $D/bag.log 2>&1 & PIDS+=($!)
# 5. output rate over 20 s in the middle (the probe is the only external subscriber, as concat on ES2 would be)
sleep $((RUN_S / 2))
TOPICS=/sensing/lidar/top/pointcloud_before_sync; [ "$MODE" = all3 ] && TOPICS="$TOPICS /sensing/lidar/left/pointcloud_before_sync /sensing/lidar/right/pointcloud_before_sync"
PROBE_CFG=$D/auto.xml timeout 60 python3 /ws/stamp_probe.py 20 $TOPICS > $D/probe.txt 2>&1
sleep $((RUN_S / 2))
cleanup; trap - EXIT; sleep 1
echo "== $MODE: output rate"; grep -v -E "Warn|timeline|^    |shared" $D/probe.txt | tail -3 | cut -c1-230
echo "== $MODE: per-stage job times (ms), skipping the first 1/4"
python3 - "$D" <<'PY'
import csv, glob, os, sys
for f in sorted(glob.glob(os.path.join(sys.argv[1], "*.csv"))):
    r = [x for x in csv.DictReader(open(f)) if x.get("exec_us")]
    r = r[len(r)//4:]
    if not r: print(os.path.basename(f), "no jobs"); continue
    ex = sorted(int(x["exec_us"]) / 1000 for x in r)
    a = [e for e in ex if e > 0.3]
    print(f"  {os.path.basename(f)[:-4]:10s} jobs {len(r):4d} active {len(a)/len(r)*100:5.1f}%  exec med {a[len(a)//2] if a else 0:6.1f} p99 {a[int(len(a)*.99)] if a else 0:6.1f} max {ex[-1]:6.1f}")
PY
echo "== $MODE: pipeline log tail"; grep -v -E "Found remap|SUB |PUB " $D/lidar_*.log 2>/dev/null | grep -iE "intra|error|warn|loaded|node:" | sort | uniq -c | sort -rn | head -12 | cut -c1-200
