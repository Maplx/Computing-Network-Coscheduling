#!/usr/bin/env python3
"""big3_verdict.py <run_dir> [tb.json]   (local) -- the BIG3 completion criterion on a run's analysis.txt
(the BIG2 report's verdict needs vehicle laps, which do not exist in the rosbag setup, so it is always INVALID there).
PASS only if
  * every chain of the instance has measured data ages in >= 90 % of the analysed cycles (n >= 0.9 x cycles x sink
    jobs per cycle),
  * chain bound, two criteria (env BIG3_CRITERION):
      "frac90" (default since the 10-26 loop, user: "job chain 小于 DA bound 百分之 90 以上"): every JUDGED chain has
               >= 90 % of its measured sink jobs within L;
      "max"    (10-25 ruling): every JUDGED chain meets its bound for EVERY sink job -- measured MAX data age <= L;
    report-only chains (REPORT_ONLY, env BIG3_REPORT_ONLY) are shown but not judged; max and the within-L share are
    printed under both criteria,
  * 10-26 (user): every JLD of the table is realized by >= 90 % of its measured consumer jobs (analyzer section
    "JLD realization"), and every JLD of tb.json has such a line,
  * every flow delivered >= 90 % of its expected messages in the analysed cycles,
  * every flow's stream was matched to its producer by GUID prefix (analyzer line "[producer prefix ok]").
Prints one line per chain and per failing flow, then PASS / FAIL with the reasons."""
import json, os, re, sys
rd = sys.argv[1]
an = open(os.path.join(rd, "analysis.txt"), errors="replace").read()
pj = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else None
m = re.search(r"cycles analysed: (\d+)\.\.(\d+) \((-?\d+)\)", an)
cycles = int(m.group(3)) if m else 0
reasons = []
REPORT_ONLY = set(os.environ.get("BIG3_REPORT_ONLY", "P1,P2,E2E").split(","))   # 10-25: big3g report-only chains
CRIT = os.environ.get("BIG3_CRITERION", "frac90")   # "frac90" (10-26 loop) | "max" (10-25 ruling), see the docstring
# 10-25 (plan 7.1 D): a lap window (analyze_cap --lap) is ~24 s by construction -> 200 cycles (20 s) minimum there
min_cycles = 200 if re.search(r"^lap \d+: bag started", an, re.M) else 300
if cycles < min_cycles:
    reasons.append(f"only {cycles} analysed cycles (< {min_cycles})")
chains = {}
for l in an.splitlines():
    mm = re.match(r"\s+([A-Z][A-Z0-9]*)\s+(\S+->\S+)\s+n=\s*(\d+)\s+min\s+([\d.]+)\s+med\s+([\d.]+)\s+p99\s+([\d.]+)\s+max\s+([\d.]+)\s+L\s+(\d+)\s+violations\s+(\d+)", l)
    if mm:
        chains[mm.group(1)] = dict(path=mm.group(2), n=int(mm.group(3)), med=float(mm.group(5)), max=float(mm.group(7)),
                                   L=int(mm.group(8)), viol=int(mm.group(9)))
expected_chains, per_cycle = sorted(chains), {}
if pj:
    lst = pj["chains"] if isinstance(pj["chains"], list) else [dict(name=k, **v) for k, v in pj["chains"].items()]
    expected_chains = [c["name"] for c in lst]
    for c in lst:
        per_cycle[c["name"]] = 100000 // pj["tasks"][c["tasks"][-1]]["T"]     # sink jobs per 100-ms cycle
print(f"analysed cycles: {cycles}   chain criterion: {CRIT}")
print(f"{'chain':5s} {'n':>6s} {'need':>6s} {'med ms':>8s} {'max ms':>8s} {'L ms':>6s} {'viol':>6s} {'within':>7s}")
for name in sorted(set(expected_chains) | set(chains), key=lambda s: (len(s), s)):   # 10-25: P1..P8, E2E (grouped) as well as E1..E13
    c = chains.get(name)
    need = int(0.9 * cycles * per_cycle.get(name, 1))
    if c is None:
        print(f"{name:5s} {'-':>6s} {need:6d}   NOT MEASURED"); reasons.append(f"{name} not measured"); continue
    ok = c["n"] >= need
    judged = name not in REPORT_ONLY
    within = (c["n"] - c["viol"]) / c["n"] if c["n"] else 0.0      # share of the measured sink jobs with data age <= L
    over = judged and (c["max"] > c["L"] if CRIT == "max" else within < 0.9)
    print(f"{name:5s} {c['n']:6d} {need:6d} {c['med']:8.1f} {c['max']:8.1f} {c['L']:6d} {c['viol']:6d} {within * 100:6.1f}%" + ("" if ok else "   <-- too few")
          + (("   <-- max > L" if CRIT == "max" else "   <-- < 90 % within L") if over else "") + ("   (report only)" if not judged else ""))
    if not ok:
        reasons.append(f"{name} measured in {c['n']}/{need}")
    if over:
        reasons.append(f"{name} max {c['max']:.1f} > L {c['L']} ({c['viol']} sink jobs over)" if CRIT == "max"
                       else f"{name} {within * 100:.1f} % of sink jobs within L {c['L']} ({c['viol']} of {c['n']} over)")
# 10-26 (loop criterion, user): every JLD realized by >= 90 % of its measured consumer jobs; analyzer line
# "  <edge>(k->l) src->dst:  n_ok/n  oldest i"
jl = re.findall(r"^\s+(\S+)\s*\((-?\d+)->(\d+)\)\s+(\S+?)\s*->\s*(\S+?)\s*:\s+(\d+)/\s*(\d+)\s+oldest", an, flags=re.M)
n_jld = len(pj["jlds"]) if pj and "jlds" in pj else len(jl)
bad_jld = [f"{e}({k}->{l}) {ok}/{n}" for e, k, l, s, d, ok, n in jl if int(n) == 0 or int(ok) < 0.9 * int(n)]
tot_ok, tot_n = sum(int(x[5]) for x in jl), sum(int(x[6]) for x in jl)
print(f"JLDs: {len(jl)} of {n_jld} reported, realized {tot_ok}/{tot_n} consumer jobs" + (f" ({tot_ok / tot_n * 100:.1f} %)" if tot_n else "")
      + f", {len(bad_jld)} below 90 %" + (": " + ", ".join(bad_jld) if bad_jld else ""))
if len(jl) < n_jld:
    reasons.append(f"JLD lines {len(jl)}/{n_jld}")
if bad_jld:
    reasons.append(f"{len(bad_jld)} JLDs realized below 90 %")
# flows: NETWORK delivery = messages seen at the consumer / messages the producer published (RTPS sequence numbers:
# "seq gaps" = published but never captured); must be >= 90 %.  The older ratio n / expected (expected = producer
# JOBS) is printed as information only: an event-driven producer (g_grid publishes only when a new 3-cloud set is
# complete; the bag's top lidar runs at 9.61 Hz) publishes less than once per cycle without any loss (10-26, TBBIG3I_1:
# f_g_grid_g_plan 214/239 jobs, 0 seq gaps).
gaps = {m.group(1): int(m.group(3)) for m in re.finditer(r"^\s+(f_\S+)\s+\S+\s*:\s+(\d+)/\s*(?:\d+)\s+seq gaps\s+(\d+)", an, flags=re.M)}
gaps = {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s+(f_\S+)\s+\S+\s*:\s+\d+/\s*\d+\s+seq gaps\s+(\d+)", an, flags=re.M)}
bad_flows, low_cov, n_flows = [], [], 0
for l in an.splitlines():
    mm = re.match(r"\s+(f_\S+)\s+\S+\s*->\S+\s+q\d\s+n=\s*(\d+)\s+expected\s+(\d+)", l)
    if mm:
        n_flows += 1
        name, n, ex = mm.group(1), int(mm.group(2)), int(mm.group(3))
        if name in gaps:
            pub = n + gaps[name]
            if pub and n < 0.9 * pub:
                bad_flows.append(f"{name} delivered {n}/{pub}")
        elif ex and n < 0.9 * ex:          # no sequence data for this flow: fall back to the job-based ratio
            bad_flows.append(f"{name} {n}/{ex} (no seq data)")
        if ex and n < 0.9 * ex:
            low_cov.append(f"{name} {n}/{ex}")
print(f"flows: {n_flows} analysed, {len(bad_flows)} with network delivery below 90 % (seq-based)" + (": " + ", ".join(bad_flows) if bad_flows else "")
      + (f"; info: {len(low_cov)} below 90 % of producer jobs: " + ", ".join(low_cov) if low_cov else ""))
if bad_flows:
    reasons.append(f"{len(bad_flows)} flows with network delivery below 90 %")
chosen = re.findall(r"^\s+(f_\S+)\s+[\d.]+\s+\S+\s+\d+\s+\S+\s+n=.*$", an, flags=re.M)
sec = an.split("stream chosen per flow", 1)[1].split("cycles analysed", 1)[0] if "stream chosen per flow" in an else ""
ok_gid = sec.count("[producer prefix ok]"); not_gid = sec.count("NOT the producer"); lines = [l for l in sec.splitlines() if l.strip().startswith("f_")]
print(f"stream attribution: {ok_gid} of {len(lines)} chosen streams matched by producer GUID prefix, {not_gid} not the producer")
if ok_gid < len(lines) or not lines:
    reasons.append(f"GID match {ok_gid}/{len(lines)}")
print("=== BIG3 " + ("PASS" if not reasons else "FAIL: " + "; ".join(reasons)))
sys.exit(0 if not reasons else 1)
