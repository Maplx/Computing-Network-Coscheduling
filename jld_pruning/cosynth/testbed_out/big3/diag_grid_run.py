#!/usr/bin/env python3
"""diag_grid_run.py <tag> <TAG>  -- a normal `tb3.py run` plus a side capture on ES2 of everything g_grid receives:
NIC (all UDP from ES3 = the 3-MB top cloud train, all fragments, 80-B snaplen) and loopback (UDP to g_grid's port 7607 =
the local left/right clouds).  The side tcpdumps start once the run's own capture is up (the pre-flight requires no
tcpdump) and stop after 170 s (before the run's leftover check).  Afterwards pcap_lastfrag.py summarises the pcaps on ES2
and the per-datagram lines are fetched into runs/<TAG>/es2_nic_dg.txt / es2_lo_dg.txt.  10-28, TBBIG3IW6_1: 9/228 cycles
in which g_grid received none of its three clouds."""
import os, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(OUT, "big2")); import tb
tag, TAG = sys.argv[1], sys.argv[2]
GPORT = 7607

def side_capture():
    t0 = time.time()
    while time.time() - t0 < 600:
        n = tb.sh(tb.ES2, "pgrep -c -x tcpdump").strip()
        if n.isdigit() and int(n) >= 1:
            break
        time.sleep(3)
    else:
        print("side capture: the run's tcpdump never appeared on ES2", flush=True); return
    print(f"side capture: run tcpdump seen on ES2 after {time.time() - t0:.0f} s, starting NIC + lo captures (170 s)", flush=True)
    # NIC: both directions ES3 <-> ES2 (the reverse direction carries g_grid's ACKNACK / NACKFRAG = "I am missing fragments")
    tb.sh(tb.ES2, "rm -f /tmp/es2_nic.pcap /tmp/es2_lo.pcap /tmp/probe_sub.txt; "
                  "nohup timeout 170 tcpdump -i enp1s0 -s 160 -B 131072 -w /tmp/es2_nic.pcap 'udp and (src host 192.168.0.11 or dst host 192.168.0.11)' >/tmp/es2_nic.log 2>&1 & "
                  f"nohup timeout 170 tcpdump -i lo -s 80 -w /tmp/es2_lo.pcap 'udp and dst port {GPORT}' >/tmp/es2_lo.log 2>&1 & sleep 1; pgrep -c -x tcpdump")
    # independent reader of the left / right clouds in another process (probe_sub.py, diag.xml participant)
    tb.put(os.path.join(HERE, "probe_sub.py"), tb.ES2, "/tmp/probe_sub.py")
    tb.sh(tb.ES2, "docker cp /tmp/probe_sub.py ttdev:/tmp/probe_sub.py; docker exec -d -e CYCLONEDDS_URI=file:///ws/cfg/probe.xml ttdev bash -c "
                  "'source /opt/ros/humble/setup.bash; python3 /tmp/probe_sub.py 165 /tmp/probe_sub.txt /sensing/lidar/left/pointcloud_before_sync /sensing/lidar/right/pointcloud_before_sync "
                  ">/tmp/probe_sub.log 2>&1'; sleep 1; docker exec ttdev pgrep -fc probe_sub")
    # 10-28 (TBBIG3IW6_2): the clouds reach the host on time in the empty cycles -> are they dropped at g_grid's UDP socket?
    # kernel UDP counters before / after (RcvbufErrors, InErrors) and the socket's own drop counter mid-run (ss skmem d...)
    udp0 = tb.sh(tb.ES2, "awk '/^Udp:/{print}' /proc/net/snmp | tail -1").strip()
    time.sleep(100)
    sock = tb.sh(tb.ES2, f"ss -ulnpm 'sport = :{GPORT}' | tail -n +2")
    udp1 = tb.sh(tb.ES2, "awk '/^Udp:/{print}' /proc/net/snmp | tail -1").strip()
    with open(os.path.join(HERE, "runs", TAG + "_udp.txt"), "w") as f:
        f.write("Udp counters at side-capture start / +100 s (InDatagrams NoPorts InErrors OutDatagrams RcvbufErrors SndbufErrors InCsumErrors IgnoredMulti MemErrors):\n"
                + udp0 + "\n" + udp1 + "\n--- g_grid socket (ss -ulnpm) at +100 s:\n" + sock + "\n")
    print("udp counters:", udp0, "->", udp1, flush=True); print("g_grid socket:", sock.strip()[:400], flush=True)

th = threading.Thread(target=side_capture, daemon=True); th.start()
env = dict(os.environ, BIG3_GROUPED="1")
r = subprocess.run([sys.executable, "-u", os.path.join(HERE, "tb3.py"), "run", tag, "180", TAG], stdin=subprocess.DEVNULL, env=env)
th.join(timeout=5)
print("run exit", r.returncode, flush=True)
tb.put(os.path.join(HERE, "pcap_lastfrag.py"), tb.ES2, "/tmp/pcap_lastfrag.py")
print(tb.sh(tb.ES2, "ls -la /tmp/es2_nic.pcap /tmp/es2_lo.pcap; cat /tmp/es2_nic.log /tmp/es2_lo.log | tail -4; "
                    f"python3 /tmp/pcap_lastfrag.py /tmp/es2_nic.pcap {GPORT} > /tmp/es2_nic_dg.txt; python3 /tmp/pcap_lastfrag.py /tmp/es2_lo.pcap {GPORT} > /tmp/es2_lo_dg.txt; "
                    "wc -l /tmp/es2_nic_dg.txt /tmp/es2_lo_dg.txt", timeout=900))
rd = os.path.join(HERE, "runs", TAG); os.makedirs(rd, exist_ok=True)
tb.get(tb.ES2, "/tmp/es2_nic_dg.txt", os.path.join(rd, "es2_nic_dg.txt")); tb.get(tb.ES2, "/tmp/es2_lo_dg.txt", os.path.join(rd, "es2_lo_dg.txt"))
print(tb.sh(tb.ES2, "docker cp ttdev:/tmp/probe_sub.txt /tmp/probe_sub.txt; docker cp ttdev:/tmp/probe_sub.log /tmp/probe_sub.log; wc -l /tmp/probe_sub.txt; tail -3 /tmp/probe_sub.log"))
tb.get(tb.ES2, "/tmp/probe_sub.txt", os.path.join(rd, "probe_sub.txt"))
tb.put(os.path.join(HERE, "rtps_ids.py"), tb.ES2, "/tmp/rtps_ids.py")
print(tb.sh(tb.ES2, "python3 /tmp/rtps_ids.py /tmp/es2_nic.pcap 192.168.0.12 > /tmp/es2_rtps_tx.txt; python3 /tmp/rtps_ids.py /tmp/es2_nic.pcap 192.168.0.11 | grep ' 7607 ' > /tmp/es2_rtps_rx7607.txt; "
                    "wc -l /tmp/es2_rtps_tx.txt /tmp/es2_rtps_rx7607.txt", timeout=1200))
tb.get(tb.ES2, "/tmp/es2_rtps_tx.txt", os.path.join(rd, "es2_rtps_tx.txt")); tb.get(tb.ES2, "/tmp/es2_rtps_rx7607.txt", os.path.join(rd, "es2_rtps_rx7607.txt"))
print("fetched datagram summaries + probe log into", rd)
