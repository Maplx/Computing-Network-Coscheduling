#!/usr/bin/env python3
"""grid_probe_corr.py <TAG>: per g_grid job of the analysed window -- did the independent probe subscriber (probe_sub.txt)
receive the left / right clouds that this job should consume (recv in [job start - 40 ms, job start])?  And did ES2 send
NACK_FRAG / ACKNACK to ES3 around the job (es2_rtps_tx.txt from rtps_ids.py)?  Empty jobs (exec < 8 ms) are listed."""
import bisect, csv, os, re, sys
TAG = sys.argv[1]; rd = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs", TAG)
lo, hi = map(int, re.search(r"cycles analysed: (\d+)\.\.(\d+)", open(os.path.join(rd, "analysis.txt")).read()).groups())
jobs = sorted((int(x["planned_ns"]), int(x["exec_us"]) / 1000) for x in csv.DictReader(open(os.path.join(rd, "es2", "g_grid_es2.csv")))
              if x.get("exec_us") and x.get("end_ns") and lo <= int(x["planned_ns"]) // 100_000_000 <= hi)
probe = {}
for l in open(os.path.join(rd, "probe_sub.txt")):
    p = l.split()
    if len(p) == 5:
        probe.setdefault(p[1].split("/")[3], []).append((int(p[0]), int(p[2]), int(p[4])))
for k in probe: probe[k].sort()
print("probe samples:", {k: len(v) for k, v in probe.items()})
nack = []
rt = os.path.join(rd, "es2_rtps_tx.txt")
if os.path.exists(rt):
    for l in open(rt):
        p = l.split()
        if len(p) == 4 and ("12" in p[3].split(",") or "06" in p[3].split(",")):
            nack.append((int(p[0]), p[3]))
    nack.sort()
print("ES2->ES3 ACKNACK/NACK_FRAG packets:", len(nack), "of which NACK_FRAG:", sum(1 for t, ids in nack if "12" in ids.split(",")))
def seen(side, p):
    v = probe.get(side, []); ts = [x[0] for x in v]
    a = bisect.bisect_left(ts, p - 40_000_000); b = bisect.bisect_left(ts, p)
    return [(round((x[0] - p) / 1e6, 1), x[2]) for x in v[a:b]]
nt = [t for t, _ in nack]
print(f"{'job':>4s} {'exec':>5s}  probe left (ms rel start, bytes)      probe right                         NACK/ACKNACK from ES2 in [-100,+100] ms")
for i, (p, ex) in enumerate(jobs):
    if ex < 8 or i in (10, 11, 30):
        a = bisect.bisect_left(nt, p - 100_000_000); b = bisect.bisect_left(nt, p + 100_000_000)
        nk = [(round((t - p) / 1e6, 1), ids) for t, ids in nack[a:b]]
        print(f"{i:4d} {ex:5.1f}  {str(seen('left', p)):36s} {str(seen('right', p)):36s} {nk[:6]}{' ...' if len(nk) > 6 else ''}  {'<-- EMPTY' if ex < 8 else '(normal)'}")
miss_l = sum(1 for p, ex in jobs if ex >= 8 and not seen("left", p)); miss_r = sum(1 for p, ex in jobs if ex >= 8 and not seen("right", p))
print(f"normal jobs where the probe saw NO left cloud in the 40 ms before the job: {miss_l}; no right: {miss_r}")
