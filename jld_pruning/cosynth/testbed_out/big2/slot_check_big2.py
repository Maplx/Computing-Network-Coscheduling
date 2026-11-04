"""Whole-run slot check for ANY instance JSON (BIG2, 10-21): every job after the first `skip_s` seconds of the run
(default 5 s: map loading and discovery).  The job-log file of a task is <role>_<host>.csv in the log dir (cnc) or in
the host's sub-directory (es2/, rs/).  usage: python3 slot_check_big2.py <logdir> <instance.json> [skip_s]"""
import csv, json, sys, os
d, pj = sys.argv[1], json.load(open(sys.argv[2]))
skip = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0
HOST = {"es1": "cnc", "es2": "es2", "es3": "rs"}
ROLE = {"gate": "gate2", "veh": "sim"}
files = {}
for t, v in pj["tasks"].items():
    if t == "dag":
        continue
    h = HOST[v["cu"].split(":")[0]]
    r = ROLE.get(t, t)
    files[t] = f"{r}_{h}.csv" if h == "cnc" else f"{h}/{r}_{h}.csv"
jobs = {}
for t, f in files.items():
    p = os.path.join(d, f)
    if not os.path.exists(p):
        print("missing", p)
        continue
    jobs[t] = sorted((int(r["planned_ns"]), int(r["start_ns"]), int(r["end_ns"])) for r in csv.DictReader(open(p)))
t0 = min(j[0][0] for j in jobs.values())
print("run starts at planned %d; checking every job planned later than +%.0f s" % (t0, skip))
print("task   C_ms  n     max(start-planned) us   max(end-planned) us   >C slot   >deadline   first violation at")
tot = 0
for t, rows in jobs.items():
    sel = [r for r in rows if r[0] - t0 > skip * 1e9]
    if not sel:
        print("%-6s no jobs after the skip" % t)
        continue
    C = pj["tasks"][t]["C"] * 1000; T = pj["tasks"][t]["T"] * 1000
    late = max(s - p for p, s, e in sel); fin = max(e - p for p, s, e in sel)
    over = [(p, e - p) for p, s, e in sel if e - p > C]; dl = sum(e - p > T for p, s, e in sel)
    tot += len(over)
    first = ("+%.2f s (%d us)" % ((over[0][0] - t0) / 1e9, over[0][1] / 1e3)) if over else "-"
    print("%-6s %4d %5d %14d %20d %8d %8d   %s" % (t, C / 1e6, len(sel), late / 1e3, fin / 1e3, len(over), dl, first))
print("total jobs outside their slot:", tot)
