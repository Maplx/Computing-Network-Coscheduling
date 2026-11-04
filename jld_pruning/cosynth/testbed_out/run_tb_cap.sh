#!/bin/bash
# run_tb_cap.sh <table_basename> <tag> <run_s>   (on ES1)
# Passive packet capture at every host (every UDP datagram arriving at the host's TSN address, kernel timestamps on
# the PTP-synchronized clocks) around run_tb.sh: the measurement without any observer traffic.  The captures are
# collected into logs/dag/<tag>/cap_{cnc,es2,rs}.pcap and converted to text for analyze_cap.py.
set -u
T=$1; TAG=$2; RUN=$3
export PATH=/home/ubuntu/anaconda3/bin:$PATH
cd /home/ubuntu/Documents/Kefan/experiments/distributed_tt
ES2=62cr5k3.engr.uconn.edu; ES3=137.99.253.167
echo "== captures on"
sudo -n rm -f /tmp/cap_cnc.pcap
sudo -n bash -c "nohup tcpdump -i enp1s0 -s 160 -w /tmp/cap_cnc.pcap udp and dst host 192.168.0.10 >/dev/null 2>&1 &"
for h in $ES2:192.168.0.12 $ES3:192.168.0.11; do ip=${h%%:*}; me=${h##*:}
  ES_HOST=$ip python3 tools/es.py "sudo -n rm -f /home/pwh24004/cap.pcap /home/pwh24004/cap_out.pcap; sudo -n bash -c 'nohup tcpdump -i enp1s0 -s 160 -w /home/pwh24004/cap.pcap udp and dst host $me >/dev/null 2>&1 &'; [ $me = 192.168.0.11 ] && sudo -n bash -c 'nohup tcpdump -i enp1s0 -s 160 -w /home/pwh24004/cap_out.pcap udp and src host $me and dst host 192.168.0.10 >/dev/null 2>&1 &'; true" >/dev/null
done
sleep 1
bash /home/ubuntu/run_tb.sh $T $TAG $RUN
echo "== captures off"
sudo -n pkill -INT -x tcpdump; sleep 2
OUT=logs/dag/$TAG
sudo -n cp /tmp/cap_cnc.pcap $OUT/cap_cnc.pcap; sudo -n chown ubuntu:ubuntu $OUT/cap_cnc.pcap
for h in $ES2:es2 $ES3:rs; do ip=${h%%:*}; host=${h##*:}
  ES_HOST=$ip python3 tools/es.py "sudo -n pkill -INT -x tcpdump; sleep 2; sudo -n chown pwh24004 /home/pwh24004/cap.pcap /home/pwh24004/cap_out.pcap 2>/dev/null; true" >/dev/null
  ES_HOST=$ip python3 tools/es.py --get /home/pwh24004/cap.pcap $OUT/cap_$host.pcap >/dev/null
  # ES3 also captures its OUTBOUND frames to ES1 (10-21, departure_check.py: was a late frame held on the host or in the switches?)
  [ $host = rs ] && ES_HOST=$ip python3 tools/es.py --get /home/pwh24004/cap_out.pcap $OUT/cap_rs_out.pcap >/dev/null
done
for f in cnc es2 rs rs_out; do [ -f $OUT/cap_$f.pcap ] && tcpdump -nn -tt -x -r $OUT/cap_$f.pcap > $OUT/cap_$f.txt 2>/dev/null; done   # -x: hex payload, analyze_cap.py reads the RTPS submessage ids
wc -l $OUT/cap_*.txt
