"""Measured data ages and JLD realization of a testbed run of the 14-task instance (testbed_pipeline --big).

usage: python analyze_big.py <logdir> <tb_big_jld.json>

Same method as analyze_testbed.py, driven by the chains / edges stored in the JSON:
  * per node  <role>_<host>.csv  (hyper_idx, release_idx, planned_ns, start_ns, end_ns, ...); cycle = planned_ns // H
  * observers: dag_cnc_arrivals.csv (ES1), rs/obs_rs.csv (ES3), es2/obs_es2.csv (ES2): topic, stamp_ns, arrival_ns, ...
  * a consumer job reads the latest message of the edge's topic that arrived at its host before its start; the producer
    job of a message = the producer's job running at (last started before) the arrival instant.  For a local edge
    without an observed topic the producer job is the last one that ended before the consumer's start.
  * the harness (dag) publishes at the cycle start: its job = the cycle of the arrival.
  * DA of a sink job = its end - the start of the source job at the end of the measured job chain.
"""
import bisect, csv, json, os, sys

MS = 1_000_000
H_NS = 100 * MS
ROLE_FILE = {"olf": "rs/olf_rs.csv", "track": "es2/track_es2.csv", "pred": "es2/pred_es2.csv", "cruise": "cruise_cnc.csv",
             "vs": "vs_cnc.csv", "pv": "pv_cnc.csv", "ctrl": "rs/ctrl_rs.csv", "gate": "rs/gate2_rs.csv", "veh": "rs/sim_rs.csv",
             "sf": "sf_cnc.csv", "sd": "sd_cnc.csv", "cv": "es2/cv_es2.csv", "pe": "rs/pe_rs.csv"}
ES1, ES2, ES3 = "dag_cnc_arrivals.csv", "es2/obs_es2.csv", "rs/obs_rs.csv"
# edge -> (observer file at the consumer's host, topic).  None = local edge without an observed topic.
EDGE_OBS = {"f_obj": (ES3, "objs"), "f_olf": (ES2, "olf"), "f_pred": (ES1, "pred"), "f_traj": (ES3, "out"),
            "f_traj_pe": (ES3, "out"), "f_traj_cv": (ES2, "out"), "f_odom": (ES1, "veh"), "f_accel": (ES1, "accel"),
            "f_gear": (ES1, "gearrep"), "f_ctrl": (ES1, "ctrl"), "f_sd": (ES3, "sd"), "f_sf_ctrl": (ES3, "odom"),
            "f_sf_pe": (ES3, "odom"), "f_sf_cv": (ES2, "odom"), "f_ptraj": (ES2, "predtraj"), "f_pred_pe": (ES3, "pred"),
            "e_tp": (ES2, "track"), "e_cv": (ES1, "cruise"), "e_vp": (ES1, "mid"), "e_cg": (ES3, "ctrl"),
            "e_sfc": (ES1, "odom"), "e_sfv": (ES1, "odom"), "e_vc": None}
TRIM = 40  # cycles trimmed at both ends


def load_jobs(d):
    jobs = {}
    for role, f in ROLE_FILE.items():
        p = os.path.join(d, f)
        if not os.path.exists(p):
            continue
        rows = []
        for r in csv.DictReader(open(p)):
            rows.append((int(r["start_ns"]), int(r["end_ns"]), int(r["planned_ns"]) // H_NS, int(r["release_idx"]),
                         int(r["exec_us"]), int(r["late_us"])))
        rows.sort()
        jobs[role] = rows
    return jobs


def load_arrivals(d):
    arr = {}
    for f in (ES1, ES2, ES3):
        p = os.path.join(d, f)
        if not os.path.exists(p):
            continue
        for r in csv.DictReader(open(p)):
            arr.setdefault((f, r["topic"]), []).append((int(r["arrival_ns"]), int(r["stamp_ns"])))
    return {k: (sorted(v), sorted(a for a, _ in v)) for k, v in arr.items()}


def main(d, pipeline_json):
    pj = json.load(open(pipeline_json))
    jobs = load_jobs(d)
    arr = load_arrivals(d)
    starts = {r: [j[0] for j in js] for r, js in jobs.items()}
    ends = {r: [j[1] for j in js] for r, js in jobs.items()}
    n_jobs = {r: len({j[3] for j in js}) for r, js in jobs.items()}
    missing = [r for r in ROLE_FILE if r not in jobs]
    if missing:
        print("missing node logs:", missing)
    # the observers join the topics some seconds after the nodes start: analyse only cycles in which every node log
    # and every observed topic is live
    first_obs = max(v[1][0] // H_NS for v in arr.values())
    last_obs = min(v[1][-1] // H_NS for v in arr.values())
    cyc_lo = max(max(min(j[2] for j in js) for js in jobs.values()), first_obs) + TRIM
    cyc_hi = min(min(max(j[2] for j in js) for js in jobs.values()), last_obs) - TRIM
    print(f"observers: {sorted({k[0] for k in arr})}; cycles analysed: {cyc_lo}..{cyc_hi} ({cyc_hi - cyc_lo + 1})")

    print("\nnode timing (cycles analysed): exec_us p99 / max, release jitter p99 (us)")
    for r, js in jobs.items():
        sel = [j for j in js if cyc_lo <= j[2] <= cyc_hi]
        ex = sorted(j[4] for j in sel); la = sorted(j[5] for j in sel)
        if ex:
            print(f"  {r:7s} n={len(ex):5d}  exec p99 {ex[int(.99 * len(ex))]:6d} max {ex[-1]:6d}   late p99 {la[int(.99 * len(la))]:4d}")

    def read_of(edge, c_start):
        obs = EDGE_OBS[edge]
        if obs is None or obs not in arr:
            return None
        lst, st = arr[obs]
        i = bisect.bisect_left(st, c_start) - 1
        return lst[i] if i >= 0 else None

    def producer_at(prod, t):
        """index into jobs[prod] of the job running at (last started before) t."""
        return bisect.bisect_right(starts[prod], t) - 1

    def producer_ended_before(prod, t):
        return bisect.bisect_right(ends[prod], t) - 1

    def producer_of(e, prod, c_start):
        """(index into jobs[prod], arrival) of the producer job read by a consumer job starting at c_start."""
        if EDGE_OBS[e] is None:
            return producer_ended_before(prod, c_start), None
        rd = read_of(e, c_start)
        if rd is None:
            return -1, None
        return producer_at(prod, rd[0]), rd[0]

    print("\nchains: data age of every sink job (ms)")
    for ch in pj["chains"]:
        name, tasks, edges, L = ch["name"], ch["tasks"], ch["edges"], ch["L"] / 1000
        sink = tasks[-1]
        ages, viol, fail = [], [], 0
        fail_at = {}
        for (s_start, s_end, cyc, ri, _, _) in jobs.get(sink, []):
            if not (cyc_lo <= cyc <= cyc_hi):
                continue
            cur_start = s_start
            path = [(sink, cyc, ri)]
            src_start, ok = None, True
            for q in range(len(tasks) - 1, 0, -1):
                e, prod = edges[q - 1], tasks[q - 1]
                if prod == "dag":
                    rd = read_of(e, cur_start)
                    if rd is None:
                        ok = False
                        fail_at[e] = fail_at.get(e, 0) + 1
                        break
                    src_start = (rd[0] // H_NS) * H_NS          # the harness job starts at the cycle start
                    path.append(("dag", rd[0] // H_NS, 0))
                    break
                i, _ = producer_of(e, prod, cur_start)
                if i < 0:
                    ok = False
                    fail_at[e] = fail_at.get(e, 0) + 1
                    break
                p = jobs[prod][i]
                path.append((prod, p[2], p[3]))
                cur_start, src_start = p[0], p[0]
            if not ok or src_start is None:
                fail += 1
                continue
            da = (s_end - src_start) / MS
            ages.append(da)
            if da > L:
                viol.append((cyc, ri, round(da, 2), path))
        if ages:
            ages.sort()
            print(f"  {name:3s} {'->'.join(tasks):52s} n={len(ages):4d} min {ages[0]:7.2f} med {ages[len(ages)//2]:7.2f} "
                  f"p99 {ages[int(.99*len(ages))]:7.2f} max {ages[-1]:7.2f}  L {L:4.0f}  violations {len(viol)}"
                  + (f"  (walk failed {fail} at {fail_at})" if fail else ""))
            for v in viol[:3]:
                print("      violation:", v)
        else:
            print(f"  {name}: no measurable sink jobs (walk failed {fail})")

    print("\nJLD realization: consumer jobs that read producer job k or later / measured  (oldest index read)")
    for e, k, l in pj["jlds"]:
        src, dst = (pj["flows"][e]["src"], pj["flows"][e]["dst"]) if e in pj["flows"] else pj["locals"][e]
        n_ok = n = 0
        worst = None
        for (c_start, c_end, cyc, ri, _, _) in jobs.get(dst, []):
            if ri != l or not (cyc_lo <= cyc <= cyc_hi):
                continue
            if src == "dag":
                rd = read_of(e, c_start)
                if rd is None:
                    continue
                idx = rd[0] // H_NS - cyc
            else:
                i, _ = producer_of(e, src, c_start)
                if i < 0:
                    continue
                p = jobs[src][i]
                idx = p[3] + (p[2] - cyc) * n_jobs[src]
            n += 1
            n_ok += idx >= k
            worst = idx if worst is None else min(worst, idx)
        flag = "" if n and n_ok == n else "   <-- "
        print(f"  {e:10s}({k}->{l}) {src:6s}->{dst:6s}: {n_ok:4d}/{n:4d}  oldest {worst}{flag}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
