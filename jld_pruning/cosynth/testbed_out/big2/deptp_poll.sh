#!/bin/bash
# deptp_poll.sh <seconds>   (ES1): every 15 s read the PTP current dataset (offset-from-master) of the first and the last
# switch of the ES3->ES1 path (192.168.0.8, 192.168.0.2) with the read-only helper -> /home/ubuntu/deptp_poll.log.
# Shows whether the switches' PTP offsets move during a run.  10-21 evening.
cd /home/ubuntu/Documents/Kefan/experiments/distributed_tt
export PATH=/home/ubuntu/anaconda3/bin:$PATH
END=$(( $(date +%s) + ${1:-300} ))
while [ $(date +%s) -lt $END ]; do
  for sw in 192.168.0.8 192.168.0.2; do
    o=$(timeout 30 python3 tools/sw_read.py $sw "deptp_tool --get-current-dataset" 2>/dev/null | grep -o "offset-from-master-ns *-\?[0-9]*" | awk '{print $2}')
    echo "$(date +%H:%M:%S) $sw offset-from-master-ns ${o:-?}" >> /home/ubuntu/deptp_poll.log
  done
  sleep 15
done
