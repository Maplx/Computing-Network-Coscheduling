#!/bin/bash
# trace_hold.sh [seconds]   (ES3, root; 10-21 evening)
# Kernel trace of every frame handed to the ES3 NIC qdisc (net_dev_queue) and every frame handed to the driver
# (net_dev_xmit) on enp1s0, TAI timestamps -> /home/pwh24004/xmit_trace.txt.  xmit - queue per skb = how long the host
# shaper (software taprio) held the frame; this is invisible to tcpdump, which stamps frames BEFORE the qdisc.
cd /sys/kernel/tracing || exit 1
echo tai > trace_clock; echo 16384 > buffer_size_kb; echo > trace
echo 'name == "enp1s0"' > events/net/net_dev_queue/filter; echo 'name == "enp1s0"' > events/net/net_dev_xmit/filter
echo 1 > events/net/net_dev_queue/enable; echo 1 > events/net/net_dev_xmit/enable; echo 1 > tracing_on
sleep ${1:-20}
echo 0 > tracing_on; echo 0 > events/net/net_dev_queue/enable; echo 0 > events/net/net_dev_xmit/enable
cat trace > /home/pwh24004/xmit_trace.txt; echo > trace; echo local > trace_clock; echo 1408 > buffer_size_kb
wc -l /home/pwh24004/xmit_trace.txt
