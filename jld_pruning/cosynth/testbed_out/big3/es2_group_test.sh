#!/bin/bash
# es2_group_test.sh [run_s]   (inside ttdev on ES2; single-host test of the merged ES2 groups, 10-25, plan section 7 step C)
# bag (ES2 copy) -> lidar_top/left/right groups -> g_grid (concat, obs_crop, ground, occ_raw, occ_obs, occ_grid) -> occ_out
#                                               -> g_loc (loc_crop, loc_vox, loc_rand)
# Environment: vehicle TF launch, imu + vvc (single roles).  No map / localization (g_det needs them: tested in a 2-host run).
# Prints per-task job times and the rates of the concatenated cloud, the grid map, occ_out's cloud and the loc downsample.
set +u
RUN_S=${1:-90}
D=/tmp/egt; rm -rf $D; mkdir -p $D
source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash; source /ws/install/setup.bash
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
sed -e 's#<ParticipantIndex>[0-9]*</ParticipantIndex>#<ParticipantIndex>auto</ParticipantIndex>#' \
    -e 's#<MaxAutoParticipantIndex>32</MaxAutoParticipantIndex>#<MaxAutoParticipantIndex>300</MaxAutoParticipantIndex>#' /ws/cfg/concat.xml > $D/auto.xml
export CYCLONEDDS_URI=file://$D/auto.xml
PIDS=()
leftovers() { pkill -9 -f 'ros2 bag pla[y]'; pkill -9 -f 'robot_state_publishe[r]'; pkill -9 -f 'web_server.p[y]'; pkill -9 -f 'initial_pose_adaptor_nod[e]'; pkill -9 -f 'component_containe[r]'; pkill -9 -x tt_load; pkill -9 -f 'topic_probe.p[y]'; pkill -9 -f 'stamp_probe.p[y]'; pkill -9 -f 'static_transform_publishe[r]'; sleep 1; }
cleanup() { for p in "${PIDS[@]}"; do kill $p 2>/dev/null; done; sleep 2; for p in "${PIDS[@]}"; do kill -9 $p 2>/dev/null; done; leftovers; }
trap cleanup EXIT
leftovers
echo "live ros processes before the test: $(ps -eo stat,args | grep -v '^Z' | grep -c -E 'ros-arg[s]|ros2 ba[g]|tt_loa[d]')"
taskset -c 1 ros2 launch autoware_launch logging_simulator.launch.xml map_path:=/home2/big2_deploy/sample/sample-map-rosbag vehicle_model:=sample_vehicle \
  sensor_model:=sample_sensor_kit rviz:=false vehicle:=true map:=false sensing:=false localization:=false perception:=false \
  planning:=false control:=false system:=false > $D/env.log 2>&1 &
PIDS+=($!)
# no localization in this test: a static identity map -> base_link stands in for the EKF (occ_grid / occ_out / det_cmap look it up)
taskset -c 1 ros2 run tf2_ros static_transform_publisher --frame-id map --child-frame-id base_link --x 0 --y 0 --z 0 --yaw 0 --pitch 0 --roll 0 > $D/tf.log 2>&1 & PIDS+=($!)
sleep 12
export TT_PRIO=80 TT_SPIN_ALL_MS=90 TT_EXTRA_ARGS="-p=use_sim_time:=true" WS=/ws
T=$((RUN_S + 30))
RT="taskset -c 14" TT_LOG=$D/imu.csv bash /ws/chain_node.sh imu 50:0 $T > $D/imu.log 2>&1 & PIDS+=($!)
RT="taskset -c 14" TT_LOG=$D/vvc.csv bash /ws/chain_node.sh vvc 50:1 $T > $D/vvc.log 2>&1 & PIDS+=($!)
RT="taskset -c 5" TT_LOG=$D/lidar_top.csv   bash /ws/group_node.sh lidar_top   100:0  $T > $D/lidar_top.log   2>&1 & PIDS+=($!)
RT="taskset -c 6" TT_LOG=$D/lidar_left.csv  bash /ws/group_node.sh lidar_left  100:0  $T > $D/lidar_left.log  2>&1 & PIDS+=($!)
RT="taskset -c 6" TT_LOG=$D/lidar_right.csv bash /ws/group_node.sh lidar_right 100:5  $T > $D/lidar_right.log 2>&1 & PIDS+=($!)
RT="taskset -c 7" TT_LOG=$D/g_grid.csv      bash /ws/group_node.sh grid        100:45 $T > $D/g_grid.log      2>&1 & PIDS+=($!)
RT="taskset -c 9" TT_LOG=$D/g_loc.csv       bash /ws/group_node.sh loc         100:50 $T > $D/g_loc.log       2>&1 & PIDS+=($!)
RT="taskset -c 13" TT_LOG=$D/occ_out.csv    bash /ws/chain_node.sh occ_out     100:60 $T > $D/occ_out.log     2>&1 & PIDS+=($!)
sleep 8
taskset -c 15 ros2 bag play /home2/big2_deploy/sample/sample-rosbag-1200s --loop -r 1.0 -s sqlite3 > $D/bag.log 2>&1 & PIDS+=($!)
sleep $((RUN_S / 2))
PROBE_CFG=$D/auto.xml timeout 60 python3 /ws/stamp_probe.py 20 /sensing/lidar/concatenated/pointcloud /perception/occupancy_grid_map/map \
  /perception/obstacle_segmentation/pointcloud /localization/util/downsample/pointcloud > $D/probe.txt 2>&1
sleep $((RUN_S / 2))
cleanup; trap - EXIT; sleep 1
echo "== output rates"; grep -v -E "Warn|timeline|^    |shared" $D/probe.txt | tail -4 | cut -c1-200
echo "== job times (ms), skipping the first 1/4"
python3 - "$D" <<'PY'
import csv, glob, os, sys
for f in sorted(glob.glob(os.path.join(sys.argv[1], "*.csv"))):
    r = [x for x in csv.DictReader(open(f)) if x.get("exec_us")]
    r = r[len(r)//4:]
    if not r: print(os.path.basename(f), "no jobs"); continue
    ex = sorted(int(x["exec_us"]) / 1000 for x in r)
    a = [e for e in ex if e > 0.3]
    print(f"  {os.path.basename(f)[:-4]:11s} jobs {len(r):4d} active {len(a)/len(r)*100:5.1f}%  exec med {a[len(a)//2] if a else 0:6.1f} p99 {a[int(len(a)*.99)] if a else 0:6.1f} max {ex[-1]:6.1f}")
PY
echo "== node messages (grouped)"
for f in g_grid g_loc occ_out lidar_top; do echo "-- $f"; grep -v -E "Found remap|  SUB |  PUB |^  \[" $D/$f.log | sed -E 's/\[[0-9.]+\]//' | sort | uniq -c | sort -rn | head -6 | cut -c1-180; done
