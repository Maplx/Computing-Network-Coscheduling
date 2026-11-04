#!/usr/bin/env python3
"""big2_logstats.py <logdir>: per role (tt_load csv) the job count, exec_us max / p99 / mean, late_us max.
The csv has a header line when written by tt_load; otherwise the tt_gate column order is assumed:
hyper_idx,release_idx,planned_ns,start_ns,end_ns,late_us,exec_us,..."""
import csv, glob, os, sys

d = sys.argv[1]
rows = []
for f in sorted(glob.glob(os.path.join(d, "*.csv"))):
    name = os.path.basename(f).rsplit("_", 1)[0]
    try:
        lines = [l for l in open(f) if l.strip()]
    except OSError:
        continue
    if not lines:
        rows.append((name, 0, "-", "-", "-", "-"))
        continue
    head = lines[0].strip().split(",")
    if "exec_us" in head:
        ie, il = head.index("exec_us"), head.index("late_us") if "late_us" in head else None
        data = lines[1:]
    else:
        ie, il = 6, 5
        data = lines
    ex, la = [], []
    for l in data:
        p = l.strip().split(",")
        try:
            ex.append(float(p[ie]))
            if il is not None:
                la.append(float(p[il]))
        except (ValueError, IndexError):
            pass
    if not ex:
        rows.append((name, 0, "-", "-", "-", "-"))
        continue
    # WCET candidate = max over the LAST 60 % of the jobs: the first 40 % hold the start-up transients (map arrival,
    # route arrival, first objects), which are one-off and not part of the periodic work
    steady = max(ex[len(ex) * 4 // 10:]) if len(ex) > 20 else max(ex)
    ex.sort()
    rows.append((name, len(ex), f"{ex[-1] / 1000:.2f}", f"{steady / 1000:.2f}", f"{ex[int(0.99 * (len(ex) - 1))] / 1000:.2f}",
                 f"{sum(ex) / len(ex) / 1000:.2f}", f"{max(la) / 1000:.2f}" if la else "-"))
print(f"{'role':10s} {'jobs':>6s} {'max ms':>8s} {'maxTail':>8s} {'p99 ms':>8s} {'mean ms':>8s} {'late max':>9s}")
for r in rows:
    r = r if len(r) == 7 else r + ("-",)
    print(f"{r[0]:10s} {r[1]:6d} {r[2]:>8s} {r[3]:>8s} {r[4]:>8s} {r[5]:>8s} {r[6]:>9s}")
