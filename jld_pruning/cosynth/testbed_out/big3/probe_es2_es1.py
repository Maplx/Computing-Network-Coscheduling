#!/usr/bin/env python3
"""probe_es2_es1.py [pace_us ...]   (local; testbed must be DEPLOYED: shapers, mark rules, GCL)
Where does the 1-MB class-6 train from ES2 to ES1 lose frames?  (TBBIG3H_2: 59 % of occ_out's 65-KB datagrams never
reached ES1's capture.)  For each pace value: capture at ES1 (tcpdump -e, VLAN PCP visible on RX, with its own
"dropped by kernel" line), send 3 bursts of 17 x 61,000-B datagrams to 192.168.0.10:7613 from ES2's host (marked 6 by
the deployment's netfilter rule -> tc fw -> prio 3 + PCP 6 -> taprio class-6 window, exactly occ_out's path), then
count the frames per PCP and the first fragments at ES1; the switch queue-drop counters (ethtool 'Q DROP') of every
port of s2 (last switch before ES1) and s1 (first switch after ES2) are read before and after (sequential SSH, 2
switches).  Expected per burst: 17 datagrams x 42 fragments = 714 frames."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "big2"))
import tb

PORTS = "sw0p1 sw0p2 sw0p3 sw0p4 sw0p5"
SW_CMD = "; ".join(f"echo {p}; ethtool -S {p} 2>&1 | grep -E 'Q DROP|tx_errors'" for p in PORTS.split())


SWITCHES = os.environ.get("SW", "192.168.0.2 192.168.0.1").split()   # read sequentially, never in parallel


def qdrop():
    out = {}
    for ip in SWITCHES:
        o = tb.sh(tb.ES1, f'cd {tb.D1}; {tb.PY1} tools/sw_read.py {ip} "{SW_CMD}"', timeout=90)
        cur = None
        for l in o.splitlines():
            l = l.strip()
            if l.startswith("sw0p"):
                cur = l
            elif cur and ("DROP" in l or "tx_errors" in l):
                out[f"{ip}:{cur}:{l.split(':')[0].strip()}"] = int(l.split(":")[-1].strip() or 0)
        time.sleep(2)
    return out


def probe(pace_us):
    tb.sh(tb.ES1, "sudo -n pkill -x tcpdump; sudo -n rm -f /tmp/probe.pcap /tmp/probe_td.txt; "
                  "sudo -n bash -c \"nohup timeout 14 tcpdump -i enp1s0 -e -nn -s 100 -w /tmp/probe.pcap 'src host 192.168.0.12 and dst host 192.168.0.10' > /tmp/probe_td.txt 2>&1 &\"; sleep 2; echo cap", timeout=30)
    o = tb.sh(tb.ES2, f"python3 /home/pwh24004/probe_train.py 192.168.0.10 7613 17 61000 3 0.5 {pace_us}", timeout=60)
    print("  sender:", " | ".join(l.strip() for l in o.strip().splitlines()))
    time.sleep(13)
    o = tb.sh(tb.ES1, "cat /tmp/probe_td.txt; echo == pcp; sudo -n tcpdump -nn -e -r /tmp/probe.pcap 2>/dev/null | grep -o 'vlan [0-9]*, p [0-9]' | sort | uniq -c; "
                      "echo == untagged; sudo -n tcpdump -nn -e -r /tmp/probe.pcap 2>/dev/null | grep -vc vlan; "
                      "echo == first fragments / all frames; sudo -n tcpdump -nn -r /tmp/probe.pcap 'ip[6:2] & 0x1fff = 0' 2>/dev/null | wc -l; sudo -n tcpdump -nn -r /tmp/probe.pcap 2>/dev/null | wc -l", timeout=60)
    print("  ES1:", " | ".join(l.strip() for l in o.strip().splitlines() if l.strip()))


if __name__ == "__main__":
    paces = [int(x) for x in sys.argv[1:]] or [0]
    q0 = qdrop()
    print("switch Q DROP / tx_errors before:", {k: v for k, v in q0.items() if v})
    for p in paces:
        print(f"--- pace {p} us between datagrams (0 = back to back), 3 bursts x 17 x 61000 B, expected 714 frames per burst")
        probe(p)
        q1 = qdrop()
        d = {k: q1[k] - q0.get(k, 0) for k in q1 if q1[k] != q0.get(k, 0)}
        print("  switch counters changed:", d or "none")
        q0 = q1
