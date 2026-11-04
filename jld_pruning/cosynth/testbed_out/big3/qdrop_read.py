#!/usr/bin/env python3
"""qdrop_read.py [baseline.json] -- read 'Q DROP' (= tx_errors) of every port of the 8 DE-IP switches through ES1's
tools/sw_read.py (read-only; never during a run) and print the delta against the baseline file, then store the new values.
10-25: ~half of the 3-MB cloud's datagrams from ES3 never reach ES2's IP layer although ES3 drops nothing."""
import json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "big2"))
import tb
base_f = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "qdrop_baseline_1025.json")
base = json.load(open(base_f)) if os.path.exists(base_f) else {"t": None, "q": {}}
res = {}
for i in range(1, 9):
    ip = f"192.168.0.{i}"
    cmd = "; ".join(f"echo PORT {p}; ethtool -S {p} 2>/dev/null | grep 'Q DROP'" for p in ("sw0p1", "sw0p2", "sw0p3", "sw0p4", "sw0p5"))
    o = tb.sh(tb.ES1, f"cd {tb.D1}; {tb.PY1} tools/sw_read.py {ip} \"{cmd}\"", timeout=120)
    port = None
    for l in o.splitlines():
        m = re.match(r"\s*PORT (sw0p\d)", l)
        if m:
            port = m.group(1); continue
        m = re.search(r"Q DROP:\s*(\d+)", l)
        if m and port:
            res[f"{ip}:{port}"] = int(m.group(1))
dt = time.time() - base["t"] if base.get("t") else None
print(f"Q DROP delta over {dt:.0f} s:" if dt else "Q DROP (no baseline):")
for k in sorted(res):
    d = res[k] - base["q"].get(k, 0)
    if d:
        print(f"  {k:22s} +{d}")
json.dump({"t": time.time(), "q": res}, open(base_f, "w"), indent=1)
