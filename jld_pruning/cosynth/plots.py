"""Figures for the cosynth experiments (reads figures/*.json).
python plots.py  -> figures/fig_scaling.png, fig_frontier.png, fig_groundtruth.png,
                    fig_dag.png, fig_heuristic.png (whichever JSONs exist)."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parent / "figures"
C = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"]   # fixed slots
GRID = dict(color="#d9d9d9", lw=0.6)


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(True, axis="y", **GRID)
    ax.set_axisbelow(True)


def fig_scaling():
    files = [("w1_wrap", "W = 1"), ("t4_wrap", "W = T/4")]
    data = [(tag, lab, json.load(open(OUT / f"exp_scaling_{tag}.json")))
            for tag, lab in files if (OUT / f"exp_scaling_{tag}.json").exists()]
    if not data:
        return
    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for ci, (tag, lab, rows) in enumerate(data):
        by = defaultdict(list)
        for r in rows:
            by[r["n"]].append(r)
        ns = sorted(by)
        col = C[ci]
        # (a) solve time feasibility + optimum
        ax = axes[0]
        ax.plot(ns, [sum(r["t_solve"] for r in by[n]) / len(by[n]) for n in ns], "o-", color=col,
                lw=2, ms=6, label=f"feasibility, {lab}")
        ax.plot(ns, [sum(r["t_opt"] for r in by[n]) / len(by[n]) for n in ns], "s--", color=col,
                lw=2, ms=6, label=f"proved optimum DA*, {lab}")
        ax.fill_between(ns, [min(r["t_opt"] for r in by[n]) for n in ns],
                        [max(r["t_opt"] for r in by[n]) for n in ns], color=col, alpha=0.12, lw=0)
        # (b) candidate space vs jobs
        ax = axes[1]
        ax.plot(ns, [sum(r["log10_raw"] for r in by[n]) / len(by[n]) for n in ns], "o-", color=col,
                lw=2, ms=6, label=f"log10 raw graph JLDs, {lab}")
        # (c) DA*/L
        ax = axes[2]
        vals = [[r["dastar"] / r["L"] for r in by[n] if r["dastar"] is not None] for n in ns]
        ax.plot(ns, [sum(v) / len(v) if v else float("nan") for v in vals], "o-", color=col, lw=2,
                ms=6, label=f"mean DA*/L, {lab}")
        ax.plot(ns, [max(v) if v else float("nan") for v in vals], ":", color=col, lw=1.5,
                label=f"max DA*/L, {lab}")
        feas = [sum(1 for r in by[n] if r["status"] in ("OPTIMAL", "FEASIBLE")) / len(by[n]) for n in ns]
        print(f"[scaling {tag}] feasible fraction per N:", dict(zip(ns, feas)))
    axes[0].set_yscale("log")
    axes[0].set_title("CP-SAT time (mean; band = min..max of optimum)")
    axes[0].set_ylabel("seconds")
    axes[1].set_title("size of the enumerated candidate space")
    axes[1].set_ylabel("log10 #graph JLDs")
    axes[2].axhline(1.0, color="#888", lw=1, ls="--")
    axes[2].set_title("exact optimum vs bound (alpha units)")
    axes[2].set_ylabel("DA* / L  (L = sum of distinct periods)")
    for ax in axes:
        ax.set_xlabel("chain length N")
        _style(ax)
        ax.legend(fontsize=8, frameon=False)
    fig.suptitle("Exact co-synthesis on single chains: NONHARM pool [10,30,50,100], hp <= 300, "
                 "10 chains/N, random placement + queues + GCL, periodic steady state",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "fig_scaling.png", dpi=180, facecolor="white")
    print("saved fig_scaling.png")


def fig_frontier():
    f = OUT / "exp_frontier_w1.json"
    if not f.exists():
        return
    rows = json.load(open(f))
    by = defaultdict(list)
    for r in rows:
        by[r["n"]].append(r)
    ns = sorted(by)
    keys = [("a_poss", "analytic lower frontier (any pivot, as coded)", C[3], "v"),
            ("a_poss_last", "analytic lower frontier (last-segment pivot, sound)", C[0], "o"),
            ("da_ncnn", "DA*  no contention, no network (analytic world)", C[2], "s"),
            ("da_wr", "DA*  full model, periodic", C[1], "D"),
            ("a_safe", "analytic latency-safe threshold (freshest JLD)", C[4], "^")]
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    for key, lab, col, mk in keys:
        ys = []
        for n in ns:
            v = [r[key] / r["base"] for r in by[n] if r[key] is not None and r[key] != float("inf")]
            ys.append(sum(v) / len(v) if v else float("nan"))
        ax.plot(ns, ys, marker=mk, color=col, lw=2, ms=6, label=lab)
    ax.axhline(1.0, color="#888", lw=1, ls="--")
    ax.text(ns[-1] + 0.05, 1.0, "alpha = 1", va="center", fontsize=8, color="#666")
    ax.set_xlabel("chain length N")
    ax.set_ylabel("data age / sum of distinct periods")
    ax.set_title("Latency frontier per chain (mean over 8 chains/N, W = 1): analytic thresholds vs exact optimum")
    _style(ax)
    ax.legend(fontsize=8, frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_frontier.png", dpi=180, facecolor="white")
    print("saved fig_frontier.png")


def fig_groundtruth():
    f = OUT / "exp_groundtruth2_w1.json"
    if not f.exists():
        return
    rows = json.load(open(f))
    labels = [f"{r['per']}\n{''.join(e[0]+e[1] if len(e)>1 else e for e in r['ecu'])}" for r in rows]
    x = range(len(rows))
    fig, axes = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
    ax = axes[0]
    w = 0.2
    ax.bar([i - 1.5 * w for i in x], [r["raw"] for r in rows], w, color="#bbb", label="raw graph JLDs")
    ax.bar([i - 0.5 * w for i in x], [r["raw"] - r["dead"] for r in rows], w, color=C[0], label="not dead (analytic)")
    ax.bar([i + 0.5 * w for i in x], [r["sched_ncnn"] for r in rows], w, color=C[2], label="schedulable, no contention / no network")
    ax.bar([i + 1.5 * w for i in x], [r["sched_full"] for r in rows], w, color=C[1], label="schedulable, CU contention + GCL network")
    ax.set_yscale("log")
    ax.set_ylabel("#graph JLDs (log)")
    ax.set_title("Ground truth per instance (pool [10,20,30], W = 1, one-shot model): candidate sets vs exact schedulability")
    _style(ax)
    ax.legend(fontsize=8, frameon=False, ncol=2)
    ax = axes[1]
    ax.bar([i - w for i in x], [r["unsound_all"] / max(r["sched_ncnn"], 1) for r in rows], w, color=C[3],
           label="LB any-pivot > true optimum (UNSOUND)")
    ax.bar([i for i in x], [r["unsound_last"] / max(r["sched_ncnn"], 1) for r in rows], w, color=C[0],
           label="LB last-pivot > true optimum")
    ax.bar([i + w for i in x], [(r["gcl_ok"] / r["gcl"]) if r["gcl"] else 0 for r in rows], w, color=C[1],
           label="GCL-pruned that are truly infeasible")
    ax.set_ylabel("fraction of graph JLDs")
    ax.set_ylim(0, 1.05)
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=7)
    _style(ax)
    ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "fig_groundtruth.png", dpi=180, facecolor="white")
    print("saved fig_groundtruth.png")


def fig_dag():
    files = [("w1", "W = 1"), ("t4", "W = T/4")]
    data = [(tag, lab, json.load(open(OUT / f"exp_dag_{tag}.json")))
            for tag, lab in files if (OUT / f"exp_dag_{tag}.json").exists()]
    if not data:
        return
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for ci, (tag, lab, rows) in enumerate(data):
        col = C[ci]
        xs = [r["jobs"] * r["chains"] for r in rows]
        ax = axes[0]
        for r in rows:
            mk = {"OPTIMAL": "o", "FEASIBLE": "o", "INFEASIBLE": "x", "UNKNOWN": "^"}[r["status"]]
            ax.scatter(r["jobs"] * r["chains"], r["t_solve"], marker=mk, color=col, s=36,
                       facecolors="none" if r["status"] == "INFEASIBLE" else col)
        ax.scatter([], [], marker="o", color=col, label=f"{lab}: feasible")
        ax.scatter([], [], marker="x", color=col, label=f"{lab}: proved infeasible")
        ax.scatter([], [], marker="^", color=col, label=f"{lab}: timeout (unknown)")
        ax = axes[1]
        for r in rows:
            if r["slack"] is None:
                continue
            gap = (r["slack"] - r["slack_bound"])
            ax.scatter(r["jobs"] * r["chains"], gap, color=col, s=36,
                       marker="o" if r["opt_status"] == "OPTIMAL" else "^")
        ax.scatter([], [], marker="o", color=col, label=f"{lab}: proved optimal")
        ax.scatter([], [], marker="^", color=col, label=f"{lab}: gap left at time limit")
    axes[0].set_xscale("log")
    axes[0].set_yscale("log")
    axes[0].set_xlabel("#jobs x #chains")
    axes[0].set_ylabel("feasibility solve time [s] (limit 120)")
    axes[0].set_title("Layered multi-chain DAGs: exact feasibility at alpha = 1")
    axes[1].set_xscale("log")
    axes[1].set_xlabel("#jobs x #chains")
    axes[1].set_ylabel("optimality gap of min max_c(DA_c - L_c) [ms]")
    axes[1].set_title("min-slack optimisation: remaining gap after 120 s")
    for ax in axes:
        _style(ax)
        ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "fig_dag.png", dpi=180, facecolor="white")
    print("saved fig_dag.png")


def fig_heuristic():
    f = OUT / "exp_heuristic_w1.json"
    if not f.exists():
        return
    rows = json.load(open(f))
    by = defaultdict(list)
    for r in rows:
        by[r["n"]].append(r)
    ns = sorted(by)
    rules = [("latest-release", "Layer-1 rule: latest producer released before the consumer", C[1]),
             ("freshest", "freshest usable producer (analytic p_latest)", C[3]),
             ("induced", "implicit communication, EDF at release (JLD induced)", C[2])]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    ax = axes[0]
    for key, lab, col in rules:
        ax.plot(ns, [sum(1 for r in by[n] if r[key]["meets"]) / len(by[n]) for n in ns], "o-",
                color=col, lw=2, ms=6, label=lab)
    ax.plot(ns, [sum(1 for r in by[n] if r["exact"]["dastar"] is not None and r["exact"]["dastar"] < r["L"])
                 / len(by[n]) for n in ns], "s-", color=C[0], lw=2, ms=6, label="exact co-synthesis")
    ax.set_ylim(-0.02, 1.05)
    ax.set_ylabel("fraction of instances meeting all deadlines and DA < L")
    ax.set_title("Success rate at alpha = 1 (10 chains/N, W = 1)")
    ax = axes[1]
    for key, lab, col in rules:
        ys = []
        for n in ns:
            v = [r[key]["maxda"] / r["exact"]["dastar"] for r in by[n]
                 if r[key]["feasible"] and r[key]["maxda"] and r["exact"]["dastar"]]
            ys.append(math.exp(sum(math.log(x) for x in v) / len(v)) if v else float("nan"))
        ax.plot(ns, ys, "o-", color=col, lw=2, ms=6, label=lab)
    ax.axhline(1.0, color=C[0], lw=1.5, ls="--", label="exact optimum DA*")
    ax.set_ylabel("max data age / DA*  (geo-mean, feasible runs only)")
    ax.set_title("Data age of the constructive schedule vs the exact optimum")
    for ax in axes:
        ax.set_xlabel("chain length N")
        _style(ax)
        ax.legend(fontsize=7.5, frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "fig_heuristic.png", dpi=180, facecolor="white")
    print("saved fig_heuristic.png")


def fig_theory():
    f = OUT / "exp_theory.json"
    if not f.exists():
        return
    rows = json.load(open(f))
    by = defaultdict(list)
    for r in rows:
        by[r["n"]].append(r)
    ns = sorted(by)
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.2))
    # (a) lower-bound gap ladder in alpha units
    ax = axes[0]
    def m(key, n, idx=None):
        v = []
        for r in by[n]:
            x = r[key] if idx is None else (r[key][idx] if idx < len(r[key]) else None)
            if x is not None:
                v.append(x / r["base"])
        return sum(v) / len(v) if v else float("nan")
    ax.plot(ns, [m("gap_edge", n) for n in ns], "v-", color=C[3], lw=2, ms=6, label="compositional per-edge LB (sound pivot)")
    ax.plot(ns, [m("gap_pair", n) for n in ns], "o-", color=C[1], lw=2, ms=6, label="compositional 2-edge-segment LB (sound pivot)")
    ax.plot(ns, [m("gap_suffix", n, 0) for n in ns], "s--", color=C[0], lw=1.5, ms=5, label="exact suffix relaxation, w = 1")
    ax.plot(ns, [m("gap_suffix", n, 1) for n in ns], "s--", color=C[2], lw=1.5, ms=5, label="exact suffix relaxation, w = 2")
    ax.plot(ns, [m("gap_suffix", n, 2) for n in ns], "s--", color=C[4], lw=1.5, ms=5, label="exact suffix relaxation, w = 3")
    ax.set_ylabel("D* − LB  (alpha units, mean over gjlds)")
    ax.set_title("Lower-bound slack against the exact optimum D*")
    # (b) UB slack
    ax = axes[1]
    ax.plot(ns, [m("gap_ub_edge", n) for n in ns], "v-", color=C[3], lw=2, ms=6, label="compositional per-edge UB − D*")
    ax.plot(ns, [m("gap_ub_pair", n) for n in ns], "o-", color=C[1], lw=2, ms=6, label="compositional 2-edge-segment UB − D*")
    if all("gap_ub_exact" in r for r in rows):
        ax.plot(ns, [m("gap_ub_exact", n) for n in ns], "s-", color=C[0], lw=2, ms=6,
                label="exact worst case D^max − D*  (width of the realizable interval)")
    ax.set_ylabel("value − D*  (alpha units)")
    ax.set_title("Certificate side: compositional UB vs exact worst case")
    # (c) B&B nodes vs raw
    ax = axes[2]
    for r in rows:
        ax.scatter(r["raw"], r["nodes"], color=C[0], s=30)
    xs = sorted(r["raw"] for r in rows)
    ax.plot(xs, xs, ":", color="#888", lw=1, label="nodes = raw (full enumeration)")
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("raw #graph JLDs"); ax.set_ylabel("B&B nodes visited")
    ax.set_title("B&B with exact suffix bounds: nodes vs raw space")
    ok = sum(1 for r in rows if r["bnb_opt"] == r["cp_opt"])
    ax.text(0.03, 0.95, f"optimum == CP-SAT: {ok}/{len(rows)}", transform=ax.transAxes, va="top", fontsize=9)
    for ax in axes[:2]:
        ax.set_xlabel("chain length N")
    for ax in axes:
        _style(ax)
        ax.legend(fontsize=7.5, frameon=False)
    fig.suptitle("Difference-constraint calculus vs compositional bounds (single chains, no contention, network ignored)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "fig_theory.png", dpi=180, facecolor="white")
    print("saved fig_theory.png")


if __name__ == "__main__":
    fig_theory()
    fig_scaling()
    fig_frontier()
    fig_groundtruth()
    fig_dag()
    fig_heuristic()
