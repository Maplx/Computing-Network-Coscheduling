#!/bin/bash
# big2_local.sh <tag> <run_s> [--engage]   (run on ES1)
# Bring-up of the whole BIG2 DAG on THIS host only: every role of tables/big2_local.csv in the ttdev container
# (no TSN schedule, no core pinning), plus the environment helper big2_env.py (dummy inputs, initial pose, route,
# optionally the AUTONOMOUS mode).  Logs: logs/big2/<tag>/ (per-node csv + log, big2_env.log, run_table.log).
set -u
TAG=$1; RUN=$2; shift 2; ENGAGE=${1:-}
D=/home/ubuntu/Documents/Kefan/experiments/distributed_tt; cd $D
OUT=$D/logs/big2/$TAG; COUT=/exp/distributed_tt/logs/big2/$TAG
sudo -n rm -rf $OUT; mkdir -p $OUT
docker exec ttdev bash -c 'pkill -9 -x tt_load; pkill -9 -x dag_driver; pkill -9 -f big2_env.py; true'
docker exec -d ttdev bash -c "export WS=/exp/distributed_tt/ws CYCLONEDDS_URI=file:///exp/distributed_tt/cyclonedds_cnc_local.xml LOGDIR=$COUT CHAIN_NODE=/exp/distributed_tt/tools/chain_node.sh DRIVER_DELAY_S=25 MAPS_DELAY_S=8; python3 /exp/distributed_tt/tools/run_table.py /exp/distributed_tt/tables/${TABLE:-big2_local}.csv cnc $RUN > $COUT/run_table.log 2>&1"
sleep 22
ENV_URI=${ENV_URI:-file:///exp/distributed_tt/cyclonedds_cnc_local.xml}     # ENV_URI=file:///exp/distributed_tt/cfg/env.xml with testbed-cfg tables
docker exec -d ttdev bash -c "source /opt/autoware/setup.bash; export CYCLONEDDS_URI=$ENV_URI RMW_IMPLEMENTATION=rmw_cyclonedds_cpp; python3 /exp/distributed_tt/tools/big2_env.py --poses=/exp/distributed_tt/map/poses.json --run=$((RUN + 20)) $ENGAGE > $COUT/big2_env.log 2>&1"
sleep $((RUN / 2 + 20))
docker exec ttdev bash -c "source /opt/autoware/setup.bash; export CYCLONEDDS_URI=${SNAP_URI:-$ENV_URI} RMW_IMPLEMENTATION=rmw_cyclonedds_cpp; python3 /exp/distributed_tt/tools/big2_snapshot.py 5 > $COUT/snapshot.log 2>&1"
sleep $((RUN / 2 + 8))
docker exec ttdev bash -c 'pkill -9 -x tt_load; pkill -9 -x dag_driver; pkill -9 -f big2_env.py; true'
echo "== snapshot (mid-run)"; cat $OUT/snapshot.log
sudo -n chown -R ubuntu:ubuntu $OUT
echo "== env helper"; grep -v "^$" $OUT/big2_env.log | tail -14
echo "== per-node jobs / exec_us"; python3 tools/big2_logstats.py $OUT
echo "== node messages"; for f in $OUT/*_cnc.log; do n=$(grep -ci "error\|exception\|waiting for\|failed" $f); [ "$n" != 0 ] && echo "$(basename $f): $n  $(grep -i "error\|exception\|waiting for\|failed" $f | sort | uniq -c | sort -rn | head -2 | tr -s ' ' | cut -c1-150 | tr '\n' '|')"; done; true
