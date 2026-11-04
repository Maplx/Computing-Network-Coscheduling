#!/bin/bash
# In-run SWITCH gate map (ES3, root; 10-21 evening, v2).  PCP-7 probes to ES1:7999 that BYPASS the host shaper: tb.py adds
# `tc filter ... pref 1190 flower dst_port 7999 action vlan push id 1 priority 7` (VLAN PCP 7 on the wire, skb priority
# left at 0 = the always-open host class), so the probe measures only the switches' class-7 gates.  v1 used the sf port
# 7457, whose flow rule also set skb priority 7: the host shaper held those probes up to 22 ms (kernel trace, run 19).
# Phases 0.2 .. 99.7 ms step 0.5 = every phase of the 10-ms gate cycle, one sweep of 200 probes per 20 s, until killed.
while true; do python3 /home/pwh24004/phase_sweep.py 0 192.168.0.10 7999 0.2 99.7 0.5 >> /home/pwh24004/inrun_probe.log 2>&1; done
