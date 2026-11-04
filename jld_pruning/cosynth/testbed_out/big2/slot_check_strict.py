"""Whole-run slot check: every job after the first `skip_s` seconds of the run (default 5 s, the start-up where map
loading and discovery happen).  usage: python3 slot_check_strict.py <logdir> <tb_big_jld.json> [skip_s]"""
import csv, json, sys, os
d, pj = sys.argv[1], json.load(open(sys.argv[2]))
skip = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0
files = {"olf": "rs/olf_rs.csv", "track": "es2/track_es2.csv", "pred": "es2/pred_es2.csv", "cruise": "cruise_cnc.csv",
         "vs": "vs_cnc.csv", "pv": "pv_cnc.csv", "ctrl": "rs/ctrl_rs.csv", "gate": "rs/gate2_rs.csv", "veh": "rs/sim_rs.csv",
         "sf": "sf_cnc.csv", "sd": "sd_cnc.csv", "cv": "es2/cv_es2.csv", "pe": "rs/pe_rs.csv"}
jobs = {t: sorted((int(r["planned_ns"]), int(r["start_ns"]), int(r["end_ns"])) for r in csv.DictReader(open(os.path.join(d, f)))) for t, f in files.items()}
t0 = min(j[0][0] for j in jobs.values())
print("run starts at planned %d; checking every job planned later than +%.0f s" % (t0, skip))
print("task   C_ms  n     max(start-planned) us   max(end-planned) us   >C slot   >deadline   first violation at")
tot = 0
for t, rows in jobs.items():
    sel = [r for r in rows if r[0] - t0 > skip * 1e9]
    C = pj["tasks"][t]["C"] * 1000; T = pj["tasks"][t]["T"] * 1000
    late = max(s - p for p, s, e in sel); fin = max(e - p for p, s, e in sel)
    over = [(p, e - p) for p, s, e in sel if e - p > C]; dl = sum(e - p > T for p, s, e in sel)
    tot += len(over)
    first = ("+%.2f s (%d us)" % ((over[0][0] - t0) / 1e9, over[0][1] / 1e3)) if over else "-"
    print("%-6s %4d %5d %14d %20d %8d %8d   %s" % (t, C / 1e6, len(sel), late / 1e3, fin / 1e3, len(over), dl, first))
print("total jobs outside their slot:", tot)
