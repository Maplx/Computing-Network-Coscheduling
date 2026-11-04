"""Figures and tables from the runner's jsonl files:  python plot_sim.py [--out figures] [--exp alpha,size,..]
Per experiment: sim_<exp>.png (success rate | time) and sim_<exp>_table.md."""
from __future__ import annotations
import argparse
import json
import os
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

STYLE = {"ours": ("Ours", "black", "o"),
         "ours_table": ("Ours, table pruning only", "dimgray", "x"),
         "ours_nocheck": ("Ours, no pruning", "silver", "+"),
         "becker": ("Becker'16", "tab:blue", "s"),
         "verucchi": ("Verucchi'20", "tab:green", "^"),
         "mclean": ("McLean'22 as published", "tab:red", "D"),
         "mclean_iso": ("McLean'22", "tab:orange", "v"),
         "mclean_lenient": ("McLean'22, generous reading", "tab:brown", "<"),
         "direct": ("Direct CP-SAT timetable, no JLDs", "tab:purple", "P")}
XLABEL = {"alpha": "alpha  (L = alpha * sum of distinct periods)", "n_tasks": "number of tasks",
          "frame_mult": "message size multiplier", "n_sw": "number of switches",
          "beta": "beta  (L = beta * physical lower bound of the chain's data age)",
          "core_util": "core utilisation (range per core)", "link_util": "load of the busiest link"}


def load(path):
    recs = []
    with open(path) as f:
        for line in f:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r.get("value"), list):
                r["value"] = tuple(r["value"])        # tuple-valued x (core_util ranges) comes back as a JSON list
            recs.append(r)
    return recs


def aggregate(recs):
    """(value, method) -> dict(n, ok, any, t_ok (times of ok runs), t_all, errors)"""
    agg = {}
    inst_ok = {}
    for r in recs:
        k = (r["value"], r["method"])
        a = agg.setdefault(k, dict(n=0, ok=0, any=0, t_ok=[], t_all=[], err=0, wall=[]))
        a["n"] += 1
        a["ok"] += 1 if r.get("ok") else 0
        a["any"] += 1 if r.get("ok_any") else 0
        a["err"] += 1 if "error" in r else 0
        if r.get("time") is not None:
            a["t_all"].append(r["time"])
            if r.get("ok"):
                a["t_ok"].append(r["time"])
        if r.get("wall") is not None:
            a["wall"].append(r["wall"])
        ik = (r["value"], r["rep"])
        inst_ok[ik] = inst_ok.get(ik, False) or bool(r.get("ok_any"))
    union = {}
    for (v, rep), ok in inst_ok.items():
        u = union.setdefault(v, [0, 0])
        u[0] += 1
        u[1] += 1 if ok else 0
    return agg, union


MAIN = ["ours", "becker", "verucchi", "mclean_iso"]  # the four compared methods (10-30: McLean with frame isolation, the
                                                      # as-published variant ignores same-queue order and its first solution is
                                                      # FIFO-backlogged in the referee); the other records are variants


def plot_exp(recs, exp, out, methods=None):
    if not recs:
        return
    x = recs[0]["x"]
    values = sorted({r["value"] for r in recs}, reverse=(x in ("alpha", "beta")))
    wanted = methods or MAIN
    recs = [r for r in recs if r["method"] in wanted]
    methods = [m for m in STYLE if m in wanted and any(r["method"] == m for r in recs)]
    agg, union = aggregate(recs)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    ax = axes[0]
    xs = list(range(len(values)))
    for m in methods:
        label, color, marker = STYLE[m]
        ys = [agg[(v, m)]["ok"] / agg[(v, m)]["n"] * 100 if (v, m) in agg else float("nan") for v in values]
        ax.plot(xs, ys, color=color, marker=marker, label=label)
    ax.set_xticks(xs)
    ax.set_xticklabels([str(v) for v in values])
    ax.set_xlabel(XLABEL.get(x, x))
    ax.set_ylabel("instances solved on TSN [%]")
    ax.set_ylim(-3, 103)
    ax.grid(alpha=0.3)
    ax.set_title("success rate (the method's output passes the referee)")
    ax = axes[1]
    for m in methods:
        label, color, marker = STYLE[m]
        ys = [statistics.median(agg[(v, m)]["t_ok"]) if (v, m) in agg and agg[(v, m)]["t_ok"] else float("nan") for v in values]
        ax.plot(xs, ys, color=color, marker=marker, label=label)
    ax.set_xticks(xs)
    ax.set_xticklabels([str(v) for v in values])
    ax.set_xlabel(XLABEL.get(x, x))
    ax.set_ylabel("median time of successful runs [s]")
    ax.set_yscale("log")
    ax.grid(alpha=0.3, which="both")
    ax.set_title("time to the method's output (successful runs)")
    n = max(a["n"] for a in agg.values())
    budget = recs[0].get("budget", "?")
    fig.suptitle(f"experiment '{exp}': {n} instances per point, budget {budget} s per run; referee = TSN simulation "
                 f"(FIFO class queues, derived GCL), success = valid schedule + every chain DA <= L", fontsize=9)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=4, fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0.11, 1, 1))
    fig.savefig(os.path.join(out, f"sim_{exp}.png"), dpi=150)
    plt.close(fig)
    # table
    lines = [f"# experiment {exp}", "", f"x = {x}; n per point = {n}; budget {budget} s", "",
             "| x | " + " | ".join(f"{m} ok% (any%) / median t ok [s] / mean t all [s]" for m in methods) + " | any method |",
             "|" + "---|" * (len(methods) + 2)]
    for v in values:
        cells = []
        for m in methods:
            a = agg.get((v, m))
            if not a:
                cells.append("-"); continue
            tok = statistics.median(a["t_ok"]) if a["t_ok"] else float("nan")
            tall = statistics.mean(a["t_all"]) if a["t_all"] else float("nan")
            cells.append(f"{a['ok'] / a['n'] * 100:.0f} ({a['any'] / a['n'] * 100:.0f}) / {tok:.1f} / {tall:.1f}"
                         + (f" err {a['err']}" if a["err"] else ""))
        u = union.get(v, [0, 0])
        lines.append(f"| {v} | " + " | ".join(cells) + f" | {u[1]}/{u[0]} |")
    # instance statistics
    lines += ["", "instance statistics (mean over instances): flows, locals, frames/hp, max link load, max core load, chain lengths"]
    for v in values:
        rs = [r for r in recs if r["value"] == v and "inst" in r and r["method"] == methods[0]]
        if not rs:
            continue
        f = lambda k: statistics.mean(r["inst"][k] for r in rs)
        lines.append(f"- {x}={v}: flows {f('n_flows'):.1f}, locals {f('n_locals'):.1f}, frames/hp {f('n_frames'):.0f}, "
                     f"max link load {f('max_link_load') * 100:.1f} %, max core load {f('max_core_load') * 100:.1f} %, "
                     f"chain len {statistics.mean(statistics.mean(r['inst']['chain_len']) for r in rs):.1f}, "
                     f"remote edges/chain {statistics.mean(statistics.mean(r['inst']['remote_edges']) for r in rs):.1f}")
    # failure reasons
    lines += ["", "failure reasons (method's output not accepted), counts:"]
    for m in methods:
        reasons = {}
        for r in recs:
            if r["method"] == m and not r.get("ok"):
                key = (r.get("reason") or r.get("error") or "?")
                key = key.split(":")[0][:60] if "referee" not in key else key[:90]
                reasons[key] = reasons.get(key, 0) + 1
        for k, c in sorted(reasons.items(), key=lambda kv: -kv[1])[:8]:
            lines.append(f"- {m}: {c} x {k}")
    with open(os.path.join(out, f"sim_{exp}_table.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def plot_dyn(recs, out):
    """sim v2: each method's own output executed by the dynamic runtime (runtime_sim.run_dynamic): share of sink jobs
    whose data age exceeds L and deadline misses, over the instances the method solved (5 execution-time draws each)."""
    import matplotlib.pyplot as plt  # noqa: F811
    rows = {}
    for r in recs:
        if not r.get("ok") or not r.get("dyn"):
            continue
        a = rows.setdefault(r["method"], dict(inst=0, viol=0, sinks=0, miss=0, runs=0, clean_runs=0))
        a["inst"] += 1
        for viol, sinks, miss, _w in r["dyn"]:
            a["viol"] += viol; a["sinks"] += sinks; a["miss"] += miss; a["runs"] += 1
            a["clean_runs"] += (viol == 0 and miss == 0)
    methods = [m for m in STYLE if m in rows]
    lines = ["# experiment dyn: the method's own solution executed WITHOUT its timetable", "",
             "(work-conserving non-preemptive EDF per core, execution time U(0.5, 1) x WCET, ungated priority ports;",
             "a JLD set is enforced as precedence; 5 draws per solved instance)", "",
             "| method | solved instances | sink jobs over L | runs without any violation or miss | deadline misses per run |",
             "|---|---|---|---|---|"]
    for m in methods:
        a = rows[m]
        lines.append(f"| {STYLE[m][0]} | {a['inst']} | {a['viol']}/{a['sinks']} ({100 * a['viol'] / max(1, a['sinks']):.1f} %) | "
                     f"{a['clean_runs']}/{a['runs']} | {a['miss'] / max(1, a['runs']):.1f} |")
    with open(os.path.join(out, "sim_dyn_table.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    if methods:
        fig, ax = plt.subplots(figsize=(7, 3.6))
        ys = [100 * rows[m]["viol"] / max(1, rows[m]["sinks"]) for m in methods]
        ax.bar(range(len(methods)), ys, color=[STYLE[m][1] for m in methods])
        ax.set_xticks(range(len(methods)))
        ax.set_xticklabels([STYLE[m][0].split(" (")[0].split(",")[0] for m in methods], fontsize=8)
        ax.set_ylabel("sink jobs with data age > L [%]")
        ax.set_title("solutions executed by a dynamic runtime (EDF, variable execution times)", fontsize=9)
        ax.grid(alpha=0.3, axis="y")
        fig.tight_layout()
        fig.savefig(os.path.join(out, "sim_dyn.png"), dpi=150)
        plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures"))
    ap.add_argument("--exp", default="alpha,size,load,hops")
    ap.add_argument("--methods", default=",".join(MAIN), help="methods to plot (default: the four compared ones)")
    a = ap.parse_args()
    for exp in a.exp.split(","):
        p = os.path.join(a.out, f"sim_{exp}.jsonl")
        if os.path.exists(p):
            if exp == "dyn":
                plot_dyn(load(p), a.out)
            else:
                plot_exp(load(p), exp, a.out, a.methods.split(","))
