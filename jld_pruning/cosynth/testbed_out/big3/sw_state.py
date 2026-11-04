#!/usr/bin/env python3
"""sw_state.py <switch ip> [...]   (local, read-only; one SSH session per switch, sequential with a pause --
NEVER in parallel: 10-14 the management plane died for five days)
Per switch: the forwarding-table ports of the three hosts' MACs (where ES1 / ES2 / ES3 frames really leave) and, per
port sw0p1..sw0p5, GatesEnabled / cycle / list length / ConfigChangeTime / Q DROP -- shows gate lists that are NOT
ours (10-26: s1 sw0p5 carried a 21-entry 1/1250-s list installed 16:52 TAI by someone else)."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "big2"))
import tb

MAC = {"ES1": "6c:b3:11:52:a8:c4", "ES2": "6c:b3:11:52:a2:ff", "ES3": "6c:b3:11:52:a2:e6"}
PORTS = ("sw0p1", "sw0p2", "sw0p3", "sw0p4", "sw0p5")


def state(ip):
    fdb = "bridge fdb show | grep -i -E '" + "|".join(MAC.values()) + "' | grep -v permanent"
    gates = "; ".join(f"echo PORT {p}; tsntool st show {p} 2>&1 | grep -E 'GatesEnabled|OperCycleTime:|OperControlListLength|ConfigChangeTime' | tr -s ' '; "
                      f"ethtool -S {p} 2>&1 | grep -E 'Q DROP' | tr -s ' '" for p in PORTS)
    o = tb.sh(tb.ES1, f'cd {tb.D1}; {tb.PY1} tools/sw_read.py {ip} "{fdb}; echo ==; {gates}"', timeout=120)
    print(f"=== {ip}")
    for l in o.splitlines():
        l = l.strip()
        if not l or l.startswith("=="):
            continue
        for h, m in MAC.items():
            if m in l.lower():
                l = f"fdb {h}: {l}"
        print("  " + l)


if __name__ == "__main__":
    for i, ip in enumerate(sys.argv[1:]):
        if i:
            time.sleep(3)
        state(ip)
