"""Per-chain Gantt charts of the testbed schedule: PLANNED (tb_big_jld.json) vs MEASURED (job logs + packet capture
of one run).   python plot_chains_tb.py <run_dir> <tb_big_jld.json> [out_dir] [cycle]

Top panel: the planned schedule of the chain's tasks in one hyperperiod (jobs as bars at start .. start + WCET, the
frames of every remote edge as thin bars from the first hop to the delivery at the consumer), and the planned job
chain of every sink job (arrows producer -> consumer, following the planned reads: a job reads the latest data
available at its start) with its data age.
Bottom panel: the same hyperperiod as measured in the run (cycle = one hyperperiod of the analysed window): bars at
the logged start .. end of every job (planned slot as a dashed outline), every message of the chain's flows as a
marker at its arrival at the consumer host (first .. last fragment), and the measured job chains (reads = the
latest message / producer job that arrived / finished before the consumer started) with their data ages.
"""
import contextlib, io, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import analyze_cap as ac

MS = 1000
H = 100 * MS            # us
DDS_RX = ac.DDS_RX
COLORS = ["tab:red", "tab:green", "tab:purple", "tab:brown", "tab:pink", "tab:olive", "tab:cyan", "tab:orange"]


def planned_reads(pj):
    """(edge, consumer job l) -> (producer index k, hp shift) with k in [0, n_src), shift in {0, -1}."""
    tasks, flows, sched = pj["tasks"], pj["flows"], pj["sched_us"]
    out = {}
    for e in list(flows) + list(pj["locals"]):
        if e in flows:
            src, dst = flows[e]["src"], flows[e]["dst"]
            f = flows[e]
            av = [sched[f"{e}.{k}@{f['route'][-1]}"] + f["length"] + DDS_RX for k in range(H // tasks[src]["T"])]
        else:
            src, dst = pj["locals"][e]
            av = [sched[f"{src}.{k}"] + tasks[src]["C"] for k in range(H // tasks[src]["T"])]
        for l in range(H // tasks[dst]["T"]):
            s = sched[f"{dst}.{l}"]
            ks = [k for k, a in enumerate(av) if a <= s]
            if ks:
                out[(e, l)] = (ks[-1], 0)
            else:
                ks = [k for k, a in enumerate(av) if a - H <= s]
                out[(e, l)] = (ks[-1], -1) if ks else None
    return out


def planned_chain(pj, chain, l):
    """job chain of sink job l: [(task, k, shift)] from sink to source, planned."""
    tasks, edges = chain["tasks"], chain["edges"]
    reads = planned_reads(pj)
    path = [(tasks[-1], l, 0)]
    for q in range(len(tasks) - 1, 0, -1):
        e = edges[q - 1]
        t, k, sh = path[-1]
        r = reads.get((e, k))
        if r is None:
            return path, False
        path.append((tasks[q - 1], r[0], sh + r[1]))
    return path, True


def draw_planned(ax, pj, chain):
    tasks, flows, sched = pj["tasks"], pj["flows"], pj["sched_us"]
    rows = []                     # (label, kind, name)
    for i, t in enumerate(chain["tasks"]):
        rows.append((t, "task", t))
        if i < len(chain["edges"]):
            e = chain["edges"][i]
            if e in flows:
                rows.append((e, "flow", e))
    y_of = {r[2]: len(rows) - 1 - i for i, r in enumerate(rows)}
    for label, kind, name in rows:
        y = y_of[name]
        if kind == "task":
            T, C = tasks[name]["T"], tasks[name]["C"]
            for m in (-1, 0, 1):
                for k in range(H // T):
                    s = sched[f"{name}.{k}"] + m * H
                    ax.add_patch(Rectangle((s / MS, y - 0.35), C / MS, 0.7, color="steelblue", alpha=0.9 if m == 0 else 0.3))
        else:
            f = flows[name]
            n = H // tasks[f["src"]]["T"]
            for m in (-1, 0, 1):
                for k in range(n):
                    a = sched[f"{name}.{k}@{f['route'][0]}"] + m * H
                    b = sched[f"{name}.{k}@{f['route'][-1]}"] + f["length"] + m * H
                    ax.plot([a / MS, b / MS], [y, y], color="gray", lw=4, alpha=0.9 if m == 0 else 0.3, solid_capstyle="butt")
    # job chains of the sink jobs of hyperperiod 0
    sink = chain["tasks"][-1]
    das = []
    for l in range(H // tasks[sink]["T"]):
        path, ok = planned_chain(pj, chain, l)
        if not ok:
            continue
        col = COLORS[l % len(COLORS)]
        pts = []
        for (t, k, sh) in path:
            s = sched[f"{t}.{k}"] + sh * H
            pts.append((t, s, s + tasks[t]["C"]))
        for (t1, s1, e1), (t0, s0, e0) in zip(pts, pts[1:]):      # consumer (t1) <- producer (t0)
            ax.annotate("", xy=(s1 / MS, y_of[t1] + 0.35), xytext=(e0 / MS, y_of[t0] - 0.35),
                        arrowprops=dict(arrowstyle="->", color=col, lw=1.2))
        da = (pts[0][2] - pts[-1][1]) / MS
        das.append((l, da))
        ax.text(pts[0][2] / MS + 0.5, y_of[sink], f"DA {da:.1f}", color=col, fontsize=7, va="center")
    ax.set_yticks([y_of[r[2]] for r in rows])
    ax.set_yticklabels([r[0] for r in rows], fontsize=8)
    ax.set_ylim(-0.7, len(rows) - 0.3)
    return das


def measured_chain(data, pj, chain, cyc, l):
    """job chain of sink job l in cycle cyc from the logs: [(task, start_ns, end_ns)] sink -> source; None if unknown."""
    jobs, msgs = data["jobs"], data["msgs"]
    tasks, flows, edges = chain["tasks"], pj["flows"], chain["edges"]
    sink = tasks[-1]
    sj = [j for j in jobs.get(sink, []) if j[2] == cyc and j[3] == l]
    if not sj:
        return None
    path = [(sink, sj[0][0], sj[0][1])]
    for q in range(len(tasks) - 1, 0, -1):
        e, prod = edges[q - 1], tasks[q - 1]
        c_start = path[-1][1]
        if e in flows:
            ms = [m for m in msgs.get(e, []) if m[0] <= c_start]
            if not ms:
                return None
            m = ms[-1]
            if prod == "dag":                                   # harness: no job log, publishes at the cycle start
                t0 = (m[1] // ac.H_NS) * ac.H_NS
                path.append((prod, t0, t0 + pj["tasks"]["dag"]["C"] * 1000))
                continue
            js = [j for j in jobs.get(prod, []) if j[0] <= m[1]]
        else:
            js = [j for j in jobs.get(prod, []) if j[1] <= c_start]
        if not js:
            return None
        j = js[-1]
        path.append((prod, j[0], j[1]))
    return path


def draw_measured(ax, data, pj, chain, cyc):
    tasks, flows, sched = pj["tasks"], pj["flows"], pj["sched_us"]
    jobs, msgs = data["jobs"], data["msgs"]
    t0 = cyc * ac.H_NS
    rows = []
    for i, t in enumerate(chain["tasks"]):
        rows.append((t, "task", t))
        if i < len(chain["edges"]):
            e = chain["edges"][i]
            if e in flows:
                rows.append((e, "flow", e))
    y_of = {r[2]: len(rows) - 1 - i for i, r in enumerate(rows)}
    for label, kind, name in rows:
        y = y_of[name]
        if kind == "task":
            T, C = tasks[name]["T"], tasks[name]["C"]
            for m in (-1, 0, 1):
                for k in range(H // T):
                    s = sched[f"{name}.{k}"] + m * H
                    ax.add_patch(Rectangle((s / MS, y - 0.35), C / MS, 0.7, fill=False, ls="--", lw=0.8, edgecolor="steelblue",
                                           alpha=0.9 if m == 0 else 0.3))
            if name == "dag":
                continue
            for j in jobs.get(name, []):
                if cyc - 1 <= j[2] <= cyc + 1:
                    a, b = (j[0] - t0) / 1000 / MS, (j[1] - t0) / 1000 / MS
                    ax.add_patch(Rectangle((a, y - 0.3), max(b - a, 0.15), 0.6, color="darkorange", alpha=0.95 if j[2] == cyc else 0.3))
        else:
            for m in msgs.get(name, []):
                c = m[1] // ac.H_NS
                if cyc - 1 <= c <= cyc + 1:
                    a, b = (m[1] - t0) / 1000 / MS, (m[0] - t0) / 1000 / MS
                    ax.plot([a, b], [y, y], color="dimgray", lw=4, alpha=0.95 if c == cyc else 0.3, solid_capstyle="butt")
                    ax.plot([b], [y], marker="v", color="dimgray", ms=4, alpha=0.95 if c == cyc else 0.3)
    sink = chain["tasks"][-1]
    das = []
    for l in range(H // tasks[sink]["T"]):
        path = measured_chain(data, pj, chain, cyc, l)
        if not path:
            continue
        col = COLORS[l % len(COLORS)]
        pts = [(t, (s - t0) / 1000, (e - t0) / 1000) for (t, s, e) in path]
        for (t1, s1, e1), (t0_, s0, e0) in zip(pts, pts[1:]):
            ax.annotate("", xy=(s1 / MS, y_of[t1] + 0.35), xytext=(e0 / MS, y_of[t0_] - 0.35),
                        arrowprops=dict(arrowstyle="->", color=col, lw=1.2))
        da = (pts[0][2] - pts[-1][1]) / MS
        das.append((l, da))
        ax.text(pts[0][2] / MS + 0.5, y_of[sink], f"DA {da:.1f}", color=col, fontsize=7, va="center")
    ax.set_yticks([y_of[r[2]] for r in rows])
    ax.set_yticklabels([r[0] for r in rows], fontsize=8)
    ax.set_ylim(-0.7, len(rows) - 0.3)
    return das


def main():
    run_dir, pj_path = sys.argv[1], sys.argv[2]
    out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(run_dir, "figs")
    os.makedirs(out, exist_ok=True)
    with contextlib.redirect_stdout(io.StringIO()):
        data = ac.main(run_dir, pj_path)
    pj = data["pj"]
    cyc = int(sys.argv[4]) if len(sys.argv) > 4 else (data["cyc_lo"] + data["cyc_hi"]) // 2
    print(f"analysed cycles {data['cyc_lo']}..{data['cyc_hi']}, drawing cycle {cyc}")
    for chain in pj["chains"]:
        n_rows = len(chain["tasks"]) + sum(1 for e in chain["edges"] if e in pj["flows"])
        fig, axes = plt.subplots(2, 1, figsize=(13, 1.4 + 0.42 * n_rows * 2), sharex=True)
        d1 = draw_planned(axes[0], pj, chain)
        d2 = draw_measured(axes[1], data, pj, chain, cyc)
        axes[0].set_title(f"{chain['name']}: {' -> '.join(chain['tasks'])}   L = {chain['L'] / MS:.0f} ms   planned "
                          f"(max DA {max((d for _, d in d1), default=0):.1f} ms)", fontsize=9, loc="left")
        axes[1].set_title(f"measured, hyperperiod #{cyc} of run {os.path.basename(os.path.normpath(run_dir))} "
                          f"(max DA {max((d for _, d in d2), default=0):.1f} ms); bars = logged start..end, dashed = planned slot, "
                          f"gray = message first..last fragment at the consumer", fontsize=8, loc="left")
        # x range: show the previous hyperperiod as far back as the drawn chains reach
        lo = -10
        for (das, panel) in ((d1, 0), (d2, 1)):
            for _, d in das:
                lo = min(lo, -d - 5 + 100 * 0)      # a chain of DA d ending inside [0,100) starts at >= -d
        for ax in axes:
            ax.set_xlim(max(lo, -105), 130)
            ax.axvline(0, color="k", lw=0.5); ax.axvline(100, color="k", lw=0.5)
            ax.grid(axis="x", alpha=0.3)
        axes[1].set_xlabel("time in the hyperperiod [ms]")
        fig.tight_layout()
        p = os.path.join(out, f"chain_{chain['name']}.png")
        fig.savefig(p, dpi=150)
        plt.close(fig)
        print(f"  {chain['name']}: planned DAs {[(l, round(d, 1)) for l, d in d1]}  measured {[(l, round(d, 1)) for l, d in d2]} -> {p}")


if __name__ == "__main__":
    main()
