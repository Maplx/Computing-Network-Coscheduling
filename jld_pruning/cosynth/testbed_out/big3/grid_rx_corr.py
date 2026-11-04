#!/usr/bin/env python3
"""grid_rx_corr.py <TAG>: for every g_grid job of the analysed window, when did its inputs reach ES2 (side capture of
diag_grid_run.py): completion of the 3-MB top cloud train (last fragment of the last 64-KB datagram from ES3 to g_grid's
port) and arrival of the local left / right clouds on lo -- relative to the job's start.  Empty jobs (no input seen by
concat) are marked, so the question "did the data arrive before the job?" is answered per cycle.  The capture clock is the
host's CLOCK_REALTIME; its offset to the schedule clock is calibrated on the median top-cloud completion of normal cycles
(model: train end 99.98 ms of the previous cycle, job start 15 ms)."""
import csv, os, re, sys
TAG = sys.argv[1]; rd = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs", TAG)
lo, hi = map(int, re.search(r"cycles analysed: (\d+)\.\.(\d+)", open(os.path.join(rd, "analysis.txt")).read()).groups())
jobs = [(int(x["planned_ns"]), int(x["exec_us"]) / 1000) for x in csv.DictReader(open(os.path.join(rd, "es2", "g_grid_es2.csv")))
        if x.get("exec_us") and x.get("end_ns") and lo <= int(x["planned_ns"]) // 100_000_000 <= hi]
def load(name):
    out = []
    for l in open(os.path.join(rd, name)):
        p = l.split()
        if len(p) >= 7:
            out.append((int(p[0]), int(p[1]), p[2], int(p[4]), int(p[5]), p[6]))
    return out
nic = sorted(load("es2_nic_dg.txt")); lo_ = sorted(load("es2_lo_dg.txt"))
print(f"NIC datagrams to g_grid from ES3: {len(nic)} ({sum(1 for d in nic if d[5] == 'partial')} partial); lo datagrams to g_grid: {len(lo_)}")
# per job: top train = NIC datagrams with t_first in [job_start - 60 ms, job_start + 85 ms] grouped: take the train that ENDS
# before the next job start; report completion relative to job start (negative = before)
import bisect
nic_t0 = [d[0] for d in nic]; lo_t0 = [d[0] for d in lo_]
rows = []
for planned, ex in jobs:
    a = bisect.bisect_left(nic_t0, planned - 60_000_000); b = bisect.bisect_left(nic_t0, planned + 40_000_000)
    train = nic[a:b]
    comp = max((d[1] for d in train), default=None)
    nbytes = sum(d[3] for d in train)
    la = bisect.bisect_left(lo_t0, planned - 60_000_000); lb = bisect.bisect_left(lo_t0, planned + 40_000_000)
    locs = lo_[la:lb]
    lo_times = sorted((d[1] - planned) / 1e6 for d in locs)
    rows.append((planned, ex, (comp - planned) / 1e6 if comp else None, nbytes, len(train), lo_times, sum(d[3] for d in locs)))
normal = [r[2] for r in rows if r[1] > 8 and r[2] is not None]
normal.sort()
med = normal[len(normal) // 2] if normal else 0
print(f"top-cloud completion relative to g_grid start (capture clock): median {med:+.1f} ms over {len(normal)} normal jobs "
      f"(model: -15.0 -> clock offset ~{med + 15:+.1f} ms), p99 {normal[int(len(normal) * .99)]:+.1f}, max {normal[-1]:+.1f}")
print("\nempty jobs (exec < 8 ms):")
print(f"{'cyc':>4s} {'exec':>5s} {'top_completion':>14s} {'bytes':>8s} {'ndg':>4s}  lo clouds (ms rel. start, bytes)")
for i, (planned, ex, comp, nb, nd, lts, lb) in enumerate(rows):
    if ex < 8:
        print(f"{i:4d} {ex:5.1f} {('%+.1f' % comp) if comp is not None else 'none':>14s} {nb:8d} {nd:4d}  {[round(t, 1) for t in lts]} {lb}")
print("\nnormal jobs with the latest top completion (top 5) and with partial/short trains:")
for i, r in sorted(enumerate(rows), key=lambda ir: -(ir[1][2] or -1e9))[:5]:
    print(f"{i:4d} exec {r[1]:5.1f} completion {r[2]:+.1f} bytes {r[3]} ndg {r[4]} lo {[round(t, 1) for t in r[5]]}")
short = [(i, r[3], r[4]) for i, r in enumerate(rows) if r[3] < 3_000_000]
print("jobs whose train carried < 3 MB:", short[:12], "(count", len(short), ")")
