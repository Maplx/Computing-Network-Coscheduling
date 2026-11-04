#!/bin/bash
# Runbook §4.3-4.5 for one table: RT setup on all three hosts (expires!), then the run.  Run on ES1.
#   bash run_tb.sh <table_basename> <tag> <run_s>
set -u
T=$1; TAG=$2; RUN=$3
export PATH=/home/ubuntu/anaconda3/bin:$PATH          # es.py needs the conda python (paramiko)
cd /home/ubuntu/Documents/Kefan/experiments/distributed_tt
ES2=62cr5k3.engr.uconn.edu; ES3=137.99.253.167
echo "== table checksums"; md5sum tables/$T.csv
for ip in $ES2 $ES3; do ES_HOST=$ip python3 tools/es.py "docker exec ttdev md5sum /ws/tables/$T.csv"; done
echo "== stale processes"
docker exec ttdev bash -c 'pkill -9 -x tt_load; pkill -9 -x dag_driver; true'
for ip in $ES2 $ES3; do
  ES_HOST=$ip python3 tools/es.py "docker exec ttdev bash -c 'pkill -9 -x tt_load; pkill -9 -x dag_driver; true'"
  ES_HOST=$ip python3 tools/es.py "docker exec ttdev bash -c 'ps -o stat= -C tt_load | grep -vc Z'"
done
echo "== core isolation"
sudo -n bash tools/isolate_cores.sh 0,1,5,6,7 | tail -2
ES_HOST=$ES2 python3 tools/es.py --put tools/isolate_cores.sh /home/pwh24004/isolate_cores.sh >/dev/null
ES_HOST=$ES2 python3 tools/es.py "sudo -n bash /home/pwh24004/isolate_cores.sh 0,1,4,5,6,7,8,9,10,11,12,13,14,15" | tail -2
ES_HOST=$ES3 python3 tools/es.py --put tools/isolate_cores.sh /home/pwh24004/isolate_cores.sh >/dev/null
ES_HOST=$ES3 python3 tools/es.py "sudo -n bash /home/pwh24004/isolate_cores.sh 0,1,5" | tail -2
echo "== C-state cap for $((RUN + 160)) s"
DUR=$((RUN + 160))
sudo -n bash -c "nohup /usr/bin/python3 /home/ubuntu/Documents/Kefan/experiments/distributed_tt/tools/pm_latency.py $DUR >/dev/null 2>&1 &"
for ip in $ES2 $ES3; do
  ES_HOST=$ip python3 tools/es.py --put tools/pm_latency.py /home/pwh24004/pm_latency.py >/dev/null
  ES_HOST=$ip python3 tools/es.py "sudo -n bash -c 'nohup /usr/bin/python3 /home/pwh24004/pm_latency.py $DUR >/dev/null 2>&1 &'"
done
sleep 2
echo "== run $T tag $TAG for $RUN s"
bash tools/run_dag_exp.sh $T $TAG $RUN
echo "== done; logs in logs/dag/$TAG"
ls logs/dag/$TAG logs/dag/$TAG/es2 logs/dag/$TAG/rs 2>/dev/null
