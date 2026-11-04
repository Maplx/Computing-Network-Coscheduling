#!/usr/bin/env python3
"""onset.py <run_dir>   (local): when did each scheduled node first do real work?  From the job CSVs only: a job is
"busy" when its execution time is well above the node's idle level (5 x the 10th percentile, at least +200 us).
Prints per node: idle level, busy jobs, first / last busy job in s after the earliest planned job of the run.  A node
whose input arrives late (discovery, initialization) shows a late first busy job; an always-busy node shows +0 s."""
import csv, glob, os, sys
d = sys.argv[1]
rows_all = {}
for f in sorted(glob.glob(os.path.join(d, "*.csv")) + glob.glob(os.path.join(d, "rs", "*.csv")) + glob.glob(os.path.join(d, "es2", "*.csv"))):
    try:
        rows = [r for r in csv.DictReader(open(f)) if (r.get("exec_us") or "").isdigit() and (r.get("planned_ns") or "").isdigit()]
    except Exception:
        continue
    if rows:
        rows_all[os.path.basename(f)[:-4]] = rows
t0 = min(int(r["planned_ns"]) for rows in rows_all.values() for r in rows) / 1e9
print(f"earliest planned job {t0:.0f}")
print(f"{'node':16s} {'idle us':>8s} {'busy':>11s} {'first':>8s} {'last':>8s}")
for name, rows in sorted(rows_all.items(), key=lambda kv: kv[0].split("_")[-1] + kv[0]):
    ex = sorted(int(r["exec_us"]) for r in rows)
    idle = ex[len(ex) // 10] or 1
    thr = max(5 * idle, idle + 200)
    busy = [int(r["planned_ns"]) / 1e9 - t0 for r in rows if int(r["exec_us"]) > thr]
    print(f"{name:16s} {idle:8d} {len(busy):5d}/{len(rows):5d}" + (f" {busy[0]:+7.0f}s {busy[-1]:+7.0f}s" if busy else "    never"))
