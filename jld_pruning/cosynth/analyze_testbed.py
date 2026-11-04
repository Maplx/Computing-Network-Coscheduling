"""Measured reads and data ages of a testbed run, against the JLD set and bounds of testbed_pipeline.

usage: python analyze_testbed.py <logdir> <pipeline json>

Inputs (runbook §4.6): per node  <role>_<host>.csv  (hyper_idx, release_idx, planned_ns, start_ns, end_ns, ...)
        observers: dag_cnc_arrivals.csv (ES1), rs/obs_rs.csv (ES3), es2/obs_es2.csv (ES2):
                   topic, stamp_ns, arrival_ns, cycle, ...
Cycles: every node's hyper_idx counts from its OWN t0, so cycles are taken as planned_ns // H (absolute).
Reads: a consumer job reads the latest message that ARRIVED at its host before its start (implicit
communication); the producer job of a message = the producer's job running at the arrival instant
(local edges) or the last job that ended before it.
f_obj (harness -> tracker): the observer does not log /tt/objects_detected; the tracker copies the stamp of
the objects it processed into its output, so the cycle of that stamp (track output seen at ES2) tells
which harness job the tracker job read.
Data age of a sink job = its end - the start of the source job at the end of the measured job chain,
walked edge by edge through the measured reads (f_obj: the tracker job's output carries the stamp of the
objects it processed = the harness job's start).  NOTE (2026-10-19): the earlier shortcut that took the harness
stamp carried by pred/cruise/mid/out was wrong for E1 - ObstacleCruise copies the stamp of its trajectory
input (also from the harness), so a cruise job that read a stale prediction still carried the current stamp.
"""
import csv, json, os, sys, bisect

MS = 1_000_000  # ns
H_NS = 100 * MS

ROLE_FILE = {"track": "es2/track_es2.csv", "pred": "es2/pred_es2.csv", "cruise": "cruise_cnc.csv",
             "vs": "vs_cnc.csv", "pv": "pv_cnc.csv", "ctrl": "rs/ctrl_rs.csv", "gate": "rs/gate2_rs.csv",
             "sim": "rs/sim_rs.csv"}
OBS_FILES = ("dag_cnc_arrivals.csv", "rs/obs_rs.csv", "es2/obs_es2.csv")
# edge -> (observer file, topic): the producer's output arriving at the consumer's host
EDGE_OBS = {"e_tp": ("es2/obs_es2.csv", "track"),
            "f_pred": ("dag_cnc_arrivals.csv", "pred"), "e_cv": ("dag_cnc_arrivals.csv", "cruise"),
            "e_vp": ("dag_cnc_arrivals.csv", "mid"), "f_traj": ("rs/obs_rs.csv", "out"),
            "e_cg": ("rs/obs_rs.csv", "ctrl"), "e_gs": ("rs/obs_rs.csv", "gate"),
            "e_sc": ("rs/obs_rs.csv", "odom"), "f_odom": ("dag_cnc_arrivals.csv", "odom")}
EDGE_ENDS = {"f_obj": ("dag", "track"), "e_tp": ("track", "pred"), "f_pred": ("pred", "cruise"),
             "e_cv": ("cruise", "vs"), "e_vp": ("vs", "pv"), "f_traj": ("pv", "ctrl"), "e_cg": ("ctrl", "gate"),
             "e_gs": ("gate", "sim"), "e_sc": ("sim", "ctrl"), "f_odom": ("sim", "cruise")}
STAMPED = {"e_tp", "f_pred", "e_cv", "e_vp", "f_traj"}     # messages that carry the harness stamp
CHAINS = {"E1": (["dag", "track", "pred", "cruise", "vs", "pv", "ctrl", "gate", "sim"],
                 ["f_obj", "e_tp", "f_pred", "e_cv", "e_vp", "f_traj", "e_cg", "e_gs"]),
          "E2": (["sim", "ctrl"], ["e_sc"]), "E3": (["sim", "cruise"], ["f_odom"])}
TRIM = 40  # cycles trimmed at both ends


def load_jobs(d):
    jobs = {}
    for role, f in ROLE_FILE.items():
        p = os.path.join(d, f)
        if not os.path.exists(p):
            continue
        rows = []
        for r in csv.DictReader(open(p)):
            planned = int(r["planned_ns"])
            rows.append((int(r["start_ns"]), int(r["end_ns"]), planned // H_NS, int(r["release_idx"])))
        rows.sort()
        jobs[role] = rows
    return jobs


def load_arrivals(d):
    arr = {}
    for f in OBS_FILES:
        p = os.path.join(d, f)
        if not os.path.exists(p):
            continue
        for r in csv.DictReader(open(p)):
            arr.setdefault((f, r["topic"]), []).append((int(r["arrival_ns"]), int(r["stamp_ns"])))
    return {k: (sorted(v), sorted(a for a, _ in v)) for k, v in arr.items()}


def producer_job_of(jobs, role, t_pub):
    """index of the producer job running at (or the last one ended before) the publish/arrival instant."""
    js = jobs[role]
    return bisect.bisect_right([j[0] for j in js], t_pub) - 1


def main(d, pipeline_json):
    pj = json.load(open(pipeline_json))
    jobs = load_jobs(d)
    arr = load_arrivals(d)
    missing = [r for r in ROLE_FILE if r not in jobs]
    if missing:
        print("missing node logs:", missing)
    print("observers:", sorted({k[0] for k in arr}))
    cyc_lo = max(min(j[2] for j in js) for js in jobs.values()) + TRIM
    cyc_hi = min(max(j[2] for j in js) for js in jobs.values()) - TRIM
    print(f"cycles analysed: {cyc_lo}..{cyc_hi}")

    def read_of(edge, c_start):
        """(arrival_ns, stamp_ns) of the latest message of the edge's topic that arrived before c_start."""
        obs = EDGE_OBS.get(edge)
        if obs is None or obs not in arr:
            return None
        lst, starts = arr[obs]
        i = bisect.bisect_left(starts, c_start) - 1
        return lst[i] if i >= 0 else None

    def next_output(topic_key, t_start, t_end):
        """the message on topic_key published in [t_start, t_end + 2 ms] (a job's own output)."""
        if topic_key not in arr:
            return None
        lst, starts = arr[topic_key]
        i = bisect.bisect_left(starts, t_start)
        if i < len(lst) and lst[i][0] <= t_end + 2 * MS:
            return lst[i]
        return None

    Ls = dict(zip(["E1", "E2", "E3"], [x / 1000 for x in pj["L"]]))
    for cname, (tasks, edges) in CHAINS.items():
        sink = tasks[-1]
        ages, viol = [], []
        for (s_start, s_end, cyc, ri) in jobs.get(sink, []):
            if not (cyc_lo <= cyc <= cyc_hi):
                continue
            cur_start, cur_end = s_start, s_end
            path = [(sink, cyc, ri)]
            src_start, ok = None, True
            for q in range(len(tasks) - 1, 0, -1):
                e, prod = edges[q - 1], tasks[q - 1]
                if e == "f_obj":
                    # harness -> tracker: the tracker job's own output carries the stamp of the objects it read
                    m = next_output(("es2/obs_es2.csv", "track"), cur_start, cur_end)
                    if m is None:
                        ok = False
                        break
                    src_start = m[1]             # harness stamp = cycle start = source job start
                    path.append(("dag", m[1] // H_NS, 0))
                    break
                rd = read_of(e, cur_start)
                if rd is None:
                    ok = False
                    break
                a_ns, stamp = rd
                i = producer_job_of(jobs, prod, a_ns)
                if i < 0:
                    ok = False
                    break
                p_start, p_end, p_cyc, p_ri = jobs[prod][i]
                path.append((prod, p_cyc, p_ri))
                cur_start, cur_end, src_start = p_start, p_end, p_start
            if not ok or src_start is None:
                continue
            da_ms = (s_end - src_start) / MS
            ages.append(da_ms)
            if da_ms > Ls[cname]:
                viol.append((cyc, ri, round(da_ms, 2), path))
        if ages:
            ages.sort()
            print(f"{cname}: n={len(ages)} DA ms min {ages[0]:.2f} median {ages[len(ages)//2]:.2f} "
                  f"p99 {ages[int(0.99*len(ages))]:.2f} max {ages[-1]:.2f}  bound {Ls[cname]:.0f}  "
                  f"violations {len(viol)}")
            for v in viol[:5]:
                print("   violation:", v)
        else:
            print(f"{cname}: no measurable sink jobs")

    print("\nJLD realization (hyperperiods where the consumer job read producer job k or later / measured):")
    for e, k, l in pj["jlds"]:
        prod, cons = EDGE_ENDS[e]
        n_ok = n = 0
        worst = None
        if e == "f_obj":
            # tracker job -> its own output's stamp -> cycle of the objects it processed
            key = ("es2/obs_es2.csv", "track")
            for (c_start, c_end, cyc, ri) in jobs.get("track", []):
                if ri != l or not (cyc_lo <= cyc <= cyc_hi):
                    continue
                m = next_output(key, c_start, c_end)
                if m is None:
                    continue
                idx = m[1] // H_NS - cyc            # harness index relative to the tracker's cycle (n_dag = 1)
                n += 1
                n_ok += idx >= k
                worst = idx if worst is None else min(worst, idx)
            print(f"  {e}({k}->{l}): {n_ok}/{n}  (oldest index read: {worst})  [via the stamp of the tracker's output]")
            continue
        if e not in EDGE_OBS or EDGE_OBS[e] not in arr or cons not in jobs or prod not in jobs:
            print(f"  {e}({k}->{l}): no observer for this edge")
            continue
        n_prod = len({j[3] for j in jobs[prod]})
        for (c_start, c_end, cyc, ri) in jobs[cons]:
            if ri != l or not (cyc_lo <= cyc <= cyc_hi):
                continue
            rd = read_of(e, c_start)
            if rd is None:
                continue
            i = producer_job_of(jobs, prod, rd[0])
            if i < 0:
                continue
            p_start, p_end, p_cyc, p_ri = jobs[prod][i]
            idx = p_ri + (p_cyc - cyc) * n_prod       # producer index in the consumer's hyperperiod frame
            n += 1
            n_ok += idx >= k
            worst = idx if worst is None else min(worst, idx)
        print(f"  {e}({k}->{l}): {n_ok}/{n}  (oldest index read: {worst})")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
