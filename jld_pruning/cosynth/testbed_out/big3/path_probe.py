#!/usr/bin/env python3
"""path_probe.py [es2>es1] [es1>es3] [es3>es2] [es2>es3] [es1>es2] [es3>es1]   (local; read-only on the switches)
Which switch ports does a host-to-host stream REALLY traverse?  Per direction: read the per-port tx packet counters
of all 8 switches (sequential SSH, 3-s pauses), send ONE paced burst of 17 x 61,000-B datagrams (714 frames, 1500 us
between datagrams so that no gate drops them) to the consumer port of the direction, read again, print every port
whose tx counter rose by >= 600.  10-26: the switches forward ES2->ES1 over s1 sw0p5 / s2 sw0p5 (STP blocks s2 sw0p4),
not over the 9-hop chain of `link_to_port`."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "big2"))
import tb

SW = [f"192.168.0.{i}" for i in range(1, 9)]
PORTS = ("sw0p1", "sw0p2", "sw0p3", "sw0p4", "sw0p5")
HOST = {"es1": (tb.ES1, "192.168.0.10", "/home/ubuntu/probe_train.py"), "es2": (tb.ES2, "192.168.0.12", "/home/pwh24004/probe_train.py"),
        "es3": (tb.ES3, "192.168.0.11", "/home/pwh24004/probe_train.py")}
DPORT = {"es1": 7613, "es2": 7607, "es3": 7453}     # a consumer port of the deployment on that host (class 6 / 6 / 7 rules)


def tx_counters():
    out = {}
    # DE-IP stat names: 'RX UNICAST', 'TX UNICAST', 'Q DROP' (ethtool -S sw0pN)
    cmd = "; ".join(f"echo PORT {p}; ethtool -S {p} 2>&1 | grep -E 'TX UNICAST|RX UNICAST|Q DROP'" for p in PORTS)
    for ip in SW:
        o = tb.sh(tb.ES1, f'cd {tb.D1}; {tb.PY1} tools/sw_read.py {ip} "{cmd}"', timeout=90)
        cur = None
        for l in o.splitlines():
            l = l.strip()
            if l.startswith("PORT "):
                cur = l.split()[1]
            elif cur and ":" in l:
                k, v = l.rsplit(":", 1)
                try:
                    out[(ip, cur, k.strip())] = int(v.strip())
                except ValueError:
                    pass
        time.sleep(3)
    return out


def main(dirs):
    for d in dirs:
        src, dst = d.split(">")
        host, _, script = HOST[src]
        tb.put(os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe_train.py"), host, script)
    before = tx_counters()
    if not before:
        print("no counters read -- check the ethtool stat names on the switch"); return
    print("counter names seen:", sorted({k[2] for k in before})[:6])
    for d in dirs:
        src, dst = d.split(">")
        host, _, script = HOST[src]
        o = tb.sh(host, f"python3 {script} {HOST[dst][1]} {DPORT[dst]} 17 61000 1 0.2 1500", timeout=60)
        print(f"--- {d}: {o.strip().splitlines()[-1] if o.strip() else o}")
        after = tx_counters()
        hits = [(k, after[k] - before.get(k, 0)) for k in after if after[k] - before.get(k, 0) >= 600 and "DROP" not in k[2]]
        drops = [(k, after[k] - before.get(k, 0)) for k in after if "DROP" in k[2] and after[k] != before.get(k, 0)]
        print("    ports with >= 600 new unicast frames (s<switch>:<port> rx/tx):", [(f"s{k[0].split('.')[-1]}:{k[1]} {k[2].split()[0].lower()}", v) for k, v in sorted(hits)] or "none")
        print("    queue drops changed:", [(f"{k[0].split('.')[-1]}:{k[1]}", v) for k, v in sorted(drops)] or "none")
        before = after


if __name__ == "__main__":
    main(sys.argv[1:] or ["es2>es1", "es1>es3", "es3>es2"])
