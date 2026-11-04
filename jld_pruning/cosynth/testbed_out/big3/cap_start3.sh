#!/bin/bash
# cap_start3.sh <my TSN address>   (ES2 / ES3, run with sudo by run_tb3_cap.sh)  -- BIG3 10-25
# filtered passive capture: first IP fragments of datagrams to this host's DDS data ports (odd 7411..7999); ES3 also its
# outbound frames to ES1.  A script instead of an inline command: the nested quotes of the BPF broke the remote command
# in TBBIG3_21 (nothing ran, not even the rm, and the previous run's pcap was fetched and analysed).
me=$1
rm -f /home/pwh24004/cap.pcap /home/pwh24004/cap_out.pcap
nohup tcpdump -i enp1s0 -s 160 -w /home/pwh24004/cap.pcap "udp and dst host $me and (ip[6:2] & 0x1fff = 0) and udp[2:2] >= 7411 and udp[2:2] < 8000 and (udp[2:2] & 1 = 1)" >/dev/null 2>&1 &
if [ "$me" = 192.168.0.11 ]; then
  nohup tcpdump -i enp1s0 -s 160 -w /home/pwh24004/cap_out.pcap "udp and src host $me and dst host 192.168.0.10" >/dev/null 2>&1 &
fi
sleep 1
echo "captures running: $(pgrep -c -x tcpdump)"
