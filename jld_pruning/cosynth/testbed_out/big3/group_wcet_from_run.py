#!/usr/bin/env python3
"""group_wcet_from_run.py <run dir> [--write]: per task of the grouped instance, measured job time p99 (skipping the first
quarter) and the WCET candidate ceil(p99 x 1.1); --write updates big3/group_wcet.json (only the g_* tasks and occ_out)."""
import csv, glob, json, math, os, sys
rd = sys.argv[1]; here = os.path.dirname(os.path.abspath(__file__))
out = {}
for f in sorted(glob.glob(os.path.join(rd, "*", "*.csv")) + glob.glob(os.path.join(rd, "*.csv"))):
    t = os.path.basename(f).rsplit("_", 1)[0]
    r = [x for x in csv.DictReader(open(f)) if x.get("exec_us") and x.get("end_ns")]
    r = r[len(r)//4:]
    if len(r) < 50:
        continue
    ex = sorted(int(x["exec_us"]) for x in r)
    a = [e for e in ex if e > 300]
    p99 = ex[int(len(ex) * .99)]
    out[t] = (len(r), len(a) / len(r) * 100, (a[len(a)//2] if a else 0) / 1000, p99 / 1000, int(math.ceil(p99 * 1.1 / 1000)))
for t, (n, act, med, p99, w) in sorted(out.items()):
    print(f"  {t:13s} jobs {n:5d} active {act:5.1f}%  med {med:6.1f}  p99 {p99:6.1f}  -> WCET {w}")
if "--write" in sys.argv:
    p = os.path.join(here, "group_wcet.json"); w = json.load(open(p))
    for t, v in out.items():
        if t.startswith("g_") or t == "occ_out":
            w[t] = max(1, v[4])
    json.dump(w, open(p, "w"), indent=1); print("written", w)
