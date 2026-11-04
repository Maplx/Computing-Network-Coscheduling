"""Effect of the minimal-safe construction, from figures/exp_antichain.json (strict freshness).

fig_antichain_effect_exact.png : Part A instances (brute force possible): raw JLD_G vs latency-safe
                                 vs minimal safe, one column per instance, log scale.
fig_antichain_effect_scale.png : Part B single chains (main-experiment draws, N=5..8): raw JLD_G
                                 (DP count) vs #minimal safe vs candidates visited, per chain.
Also prints the Part B DAG rows as a markdown table.
Usage: python plots_antichain_effect.py [--boundary vacuous|unbounded] [--copy DIR]"""
import argparse
import json
import math
import shutil
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
FIG = HERE / "figures"


def gmean(xs):
    xs = [x for x in xs if x and x > 0]
    return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else float("nan")


def fig_exact(rows, boundary, out):
    a = [r for r in rows if r["part"] == "A" and r["boundary"] == boundary]
    a.sort(key=lambda r: (r["raw"], r["cert_exact"]))
    x = list(range(len(a)))
    raw = [r["raw"] for r in a]
    safe = [max(r["cert_exact"], 0.5) for r in a]
    mins = [max(r["n_min_bf"], 0.5) for r in a]
    fig, ax = plt.subplots(figsize=(13, 5.2))
    ax.vlines(x, mins, raw, color="#dddddd", lw=0.8, zorder=1)
    ax.scatter(x, raw, s=16, color="black", label="all JLD$_G$ (raw)", zorder=3)
    ax.scatter(x, safe, s=16, color="#2e7d32", label="latency-safe JLD$_G$", zorder=3)
    ax.scatter(x, mins, s=22, color="#c0392b", marker="s", label="minimal safe JLD$_G$  (= what must be checked)", zorder=4)
    ax.set_yscale("log")
    ax.set_xlabel(f"{len(a)} small instances (single chains N=3–5 and layered DAGs), sorted by #JLD$_G$")
    ax.set_ylabel("count (log)")
    ax.set_xticks([])
    n_safe0 = sum(1 for r in a if r["cert_exact"] == 0)
    ax.set_title("Exactly enumerated instances: every JLD$_G$ listed and classified by brute force\n"
                 f"totals: raw {sum(raw):,}   latency-safe {sum(r['cert_exact'] for r in a):,}   "
                 f"minimal safe {sum(r['n_min_bf'] for r in a):,}     "
                 f"(instances with no safe JLD$_G$: {n_safe0}/{len(a)}; values 0 drawn at 0.5)", fontsize=10)
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(axis="y", color="#eeeeee")
    fig.tight_layout()
    fig.savefig(out, dpi=180)
    print("written", out)
    # per-label summary
    by = defaultdict(list)
    for r in a:
        by[r["label"]].append(r)
    print("\n| instance class | n | raw (geo-mean) | latency-safe (geo-mean) | minimal safe (median / max) | safe / raw | minimal / safe |")
    print("|---|---|---|---|---|---|---|")
    for lab, rs in by.items():
        rs_pos = [r for r in rs if r["cert_exact"] > 0]
        mins_ = sorted(r["n_min_bf"] for r in rs)
        med = mins_[len(mins_) // 2]
        sr = sum(r["cert_exact"] for r in rs) / sum(r["raw"] for r in rs)
        ms = (sum(r["n_min_bf"] for r in rs_pos) / sum(r["cert_exact"] for r in rs_pos)) if rs_pos else float("nan")
        print(f"| {lab} | {len(rs)} | {gmean([r['raw'] for r in rs]):.3g} | {gmean([r['cert_exact'] for r in rs]):.3g} | "
              f"{med} / {mins_[-1]} | {sr*100:.2g} % | {ms*100:.2g} % |")


def fig_scale(rows, out):
    b = [r for r in rows if r["part"] == "B" and r["label"].startswith("chain")]
    fig, ax = plt.subplots(figsize=(9, 5.2))
    byN = defaultdict(list)
    for r in b:
        byN[int(r["label"].split("=")[1])].append(r)
    Ns = sorted(byN)
    for i, N in enumerate(Ns):
        rs = byN[N]
        jit = [(k - (len(rs) - 1) / 2) * 0.04 for k in range(len(rs))]
        ax.scatter([N + j for j in jit], [10 ** r["raw_log10"] for r in rs], s=18, color="black", zorder=3,
                   label="all JLD$_G$ (raw, DP count)" if i == 0 else None)
        ax.scatter([N + j for j in jit], [max(r["n_min"], 0.5) for r in rs], s=26, color="#c0392b", marker="s", zorder=4,
                   label="minimal safe JLD$_G$ (constructed)" if i == 0 else None)
        ax.scatter([N + j for j in jit], [r["candidates"] for r in rs], s=14, color="#e67e22", marker="^", zorder=3,
                   label="candidates visited by the construction" if i == 0 else None)
    ax.plot(Ns, [gmean([10 ** r["raw_log10"] for r in byN[N]]) for N in Ns], color="black", lw=1, alpha=0.5)
    ax.plot(Ns, [gmean([max(r["n_min"], 1) for r in byN[N]]) for N in Ns], color="#c0392b", lw=1, alpha=0.5)
    ax.set_yscale("log")
    ax.set_xticks(Ns)
    ax.set_xlabel("chain length N   (NONHARM pool [10, 30, 50, 100], L = Σ distinct periods, 10 chains per N)")
    ax.set_ylabel("count (log)")
    tmax = max(r["t_alg"] for r in b)
    ntr = sum(1 for r in b if r["truncated"])
    ax.set_title("Single chains of the main experiment: the construction never lists the raw space\n"
                 f"lines = geo-means;  max construction time {tmax:.1f} s;  truncated runs: {ntr}/{len(b)}", fontsize=10)
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(axis="y", color="#eeeeee")
    fig.tight_layout()
    fig.savefig(out, dpi=180)
    print("written", out)
    print("\n| N | chains | raw JLD$_G$ (geo-mean) | minimal safe (median / max) | chains with a safe JLD$_G$ | max time |")
    print("|---|---|---|---|---|---|")
    for N in Ns:
        rs = byN[N]
        m = sorted(r["n_min"] for r in rs)
        print(f"| {N} | {len(rs)} | 1e{math.log10(gmean([10 ** r['raw_log10'] for r in rs])):.1f} | "
              f"{m[len(m) // 2]} / {m[-1]} | {sum(1 for r in rs if r['n_min'] > 0)}/{len(rs)} | {max(r['t_alg'] for r in rs):.1f} s |")


def table_dag(rows):
    d = [r for r in rows if r["part"] == "B" and r["label"].startswith("dag")]
    print("\n| DAG layers | tasks | chains | jobs | raw JLD$_G$ | components | minimal safe per component | minimal safe total | time |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in d:
        print(f"| {r['label'][4:]} | {len(r['per'])} | {r['chains']} | {r['jobs']} | 1e{r['raw_log10']:.1f} | "
              f"{r['components']} | {r['factor_sizes']} | {r['n_min']:.3g}{' (truncated)' if r['truncated'] else ''} | {r['t_alg']:.1f} s |")


def _draw_table(ax, title, header, body, col_w):
    ax.axis("off")
    ax.set_title(title, fontsize=10.5, loc="left", pad=6)
    tb = ax.table(cellText=body, colLabels=header, colWidths=col_w, bbox=[0, 0, 1, 1], cellLoc="center")
    tb.auto_set_font_size(False)
    tb.set_fontsize(9)
    n = len(body) + 2.2                      # header counts as 2.2 rows
    for (r, c), cell in tb.get_celld().items():
        cell.set_edgecolor("#bbbbbb")
        cell.set_height((2.2 if r == 0 else 1) / n)
        if r == 0:
            cell.set_facecolor("#e8e8e8")
            cell.set_text_props(weight="bold")
        elif c == 0:
            cell.set_text_props(ha="left")
            cell.set_facecolor("#f7f7f7")


def _rng(lo, hi):
    return f"{lo}" if lo == hi else f"{lo}–{hi}"


def fig_table(rows, boundary, out):
    a = [r for r in rows if r["part"] == "A" and r["boundary"] == boundary]
    b = [r for r in rows if r["part"] == "B"]
    # ---- table 1: exact small instances --------------------------------------------
    groups = [("single chain, N = 3", lambda r: r["label"].startswith("chain N=3")),
              ("single chain, N = 4", lambda r: r["label"].startswith("chain N=4")),
              ("single chain, N = 5", lambda r: r["label"].startswith("chain N=5")),
              ("DAG, 2–3 layers, 4–8 tasks", lambda r: r["label"].startswith("dag"))]
    body1 = []
    for name, f in groups:
        rs = [r for r in a if f(r)]
        if not rs:
            continue
        raw = sum(r["raw"] for r in rs)
        safe = sum(r["cert_exact"] for r in rs)
        mins = sum(r["n_min_bf"] for r in rs)
        per = sorted(r["n_min_bf"] for r in rs)
        body1.append([name, str(len(rs)), f"{raw:,}", f"{safe:,}  ({safe / raw * 100:.1f} %)",
                      f"{mins:,}  ({mins / raw * 100:.2g} %)", f"{per[len(per) // 2]} / {per[-1]}",
                      f"{sum(1 for r in rs if r['cert_exact'] == 0)}", f"{sum(1 for r in rs if r['same'])}/{len(rs)}"])
    raw = sum(r["raw"] for r in a); safe = sum(r["cert_exact"] for r in a); mins = sum(r["n_min_bf"] for r in a)
    per = sorted(r["n_min_bf"] for r in a)
    body1.append(["all", str(len(a)), f"{raw:,}", f"{safe:,}  ({safe / raw * 100:.1f} %)",
                  f"{mins:,}  ({mins / raw * 100:.2g} %)", f"{per[len(per) // 2]} / {per[-1]}",
                  f"{sum(1 for r in a if r['cert_exact'] == 0)}", f"{sum(1 for r in a if r['same'])}/{len(a)}"])
    head1 = ["instances (brute force)", "#", "all JLD$_G$", "latency-safe", "minimal safe",
             "minimal safe\nper instance\nmedian / max", "instances\nwith no safe\nJLD$_G$", "construction\n= brute force"]
    # ---- table 2: scale -----------------------------------------------------------------
    body2 = []
    byN = defaultdict(list)
    for r in b:
        if r["label"].startswith("chain"):
            byN[int(r["label"].split("=")[1])].append(r)
    for N in sorted(byN):
        rs = byN[N]
        m = sorted(r["n_min"] for r in rs)
        lg = [r["raw_log10"] for r in rs]
        body2.append([f"single chain, N = {N}", str(len(rs)), f"10^{min(lg):.0f} – 10^{max(lg):.0f}",
                      f"{m[len(m) // 2]} / {m[-1]}", f"{sum(1 for r in rs if r['n_min'] > 0)}/{len(rs)}",
                      f"{max(r['candidates'] for r in rs):,}", f"{max(r['t_alg'] for r in rs):.1f} s",
                      f"{sum(1 for r in rs if r['truncated'])}"])
    byS = defaultdict(list)
    for r in b:
        if r["label"].startswith("dag"):
            byS[r["label"][4:]].append(r)
    for shape, rs in byS.items():
        m = sorted(r["n_min"] for r in rs)
        lg = [r["raw_log10"] for r in rs]
        body2.append([f"DAG {shape}, {len(rs[0]['per'])} tasks, {_rng(min(r['chains'] for r in rs), max(r['chains'] for r in rs))} chains",
                      str(len(rs)), f"10^{min(lg):.0f} – 10^{max(lg):.0f}", f"{m[0]:.3g} – {m[-1]:.3g}",
                      f"{sum(1 for r in rs if r['n_min'] > 0)}/{len(rs)}", f"{max(r['candidates'] for r in rs):,}",
                      f"{max(r['t_alg'] for r in rs):.1f} s", f"{sum(1 for r in rs if r['truncated'])}"])
    head2 = ["instances (construction only)", "#", "all JLD$_G$\n(DP count, never listed)", "minimal safe\nmedian / max\n(DAG: min – max)",
             "instances\nwith a safe\nJLD$_G$", "candidates\nvisited (max)", "time\n(max)", "truncated\n(50k cap)"]
    h1, h2 = 0.34 * (len(body1) + 2.2), 0.34 * (len(body2) + 2.2)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(15, h1 + h2 + 1.5),
                                   gridspec_kw=dict(height_ratios=[h1, h2], hspace=0.28))
    _draw_table(ax1, "Small instances: every JLD$_G$ enumerated and classified by brute force  "
                     "(chains N = 3–5, layered DAGs; pools {10,20,30} / {10,30,50} / {20,30,60}; W = 1 and W = T/4)",
                head1, body1, [0.20, 0.04, 0.12, 0.15, 0.15, 0.12, 0.11, 0.11])
    _draw_table(ax2, "Scale: main-experiment chains (NONHARM pool, L = Σ distinct periods, 10 per N) and layered DAGs (W = 1); "
                     "all JLD$_G$ only counted, minimal safe constructed",
                head2, body2, [0.26, 0.04, 0.14, 0.14, 0.10, 0.11, 0.09, 0.10])
    fig.text(0.01, 0.005, "strict freshness (register tie keeps the new value), one hyperperiod from t = 0, all-local edges.  "
                          "truncated = construction stopped at 50,000 candidates, the minimal count is then a lower bound.",
             fontsize=8.5, color="#555555")
    fig.subplots_adjust(left=0.02, right=0.98, top=0.93, bottom=0.05)
    fig.savefig(out, dpi=180)
    print("written", out)


def fig_table_scale(rows, out, drop_shapes=("(1, 3, 1)",)):
    """One clean table: single chains N=5..8 and layered DAGs, no parentheticals."""
    b = [r for r in rows if r["part"] == "B"]

    def pw(lo, hi):
        return f"10$^{{{lo:.0f}}}$ – 10$^{{{hi:.0f}}}$"

    body = []
    byN = defaultdict(list)
    for r in b:
        if r["label"].startswith("chain"):
            byN[int(r["label"].split("=")[1])].append(r)
    for N in sorted(byN):
        rs = byN[N]
        m = sorted(r["n_min"] for r in rs)
        lg = [r["raw_log10"] for r in rs]
        body.append([f"single chain, {N} tasks", str(len(rs)), pw(min(lg), max(lg)),
                     f"{m[len(m) // 2]} / {m[-1]}", f"{sum(1 for r in rs if r['n_min'] > 0)}/{len(rs)}",
                     f"{max(r['candidates'] for r in rs):,}", f"{max(r['t_alg'] for r in rs):.1f} s",
                     f"{sum(1 for r in rs if r['truncated'])}"])
    byS = defaultdict(list)
    for r in b:
        if r["label"].startswith("dag") and r["label"][4:] not in drop_shapes:
            byS[r["label"][4:]].append(r)
    for shape, rs in byS.items():
        m = sorted(r["n_min"] for r in rs)
        lg = [r["raw_log10"] for r in rs]
        layers = "-".join(shape.strip("()").split(", "))
        body.append([f"DAG, layers {layers}, {len(rs[0]['per'])} tasks, {_rng(min(r['chains'] for r in rs), max(r['chains'] for r in rs))} chains",
                     str(len(rs)), pw(min(lg), max(lg)), f"{m[len(m) // 2]:,.0f} / {m[-1]:,.0f}",
                     f"{sum(1 for r in rs if r['n_min'] > 0)}/{len(rs)}", f"{max(r['candidates'] for r in rs):,}",
                     f"{max(r['t_alg'] for r in rs):.1f} s", f"{sum(1 for r in rs if r['truncated'])}"])
    head = ["instances", "#", "all JLD$_G$", "minimal safe JLD$_G$\nmedian / max"]
    body = [row[:4] for row in body]
    fig, ax = plt.subplots(figsize=(10, 0.36 * (len(body) + 2.2) + 1.1))
    _draw_table(ax, "", head, body, [0.46, 0.08, 0.22, 0.24])
    fig.text(0.01, 0.01, "strict freshness, one hyperperiod from t = 0, all-local edges, W = 1;\n"
                         "DAG rows with 10+ tasks were cut at 50,000 candidates, their minimal counts are lower bounds.",
             fontsize=8.5, color="#555555")
    fig.subplots_adjust(left=0.02, right=0.98, top=0.97, bottom=0.14)
    fig.savefig(out, dpi=180)
    print("written", out)


def rows_from_log(path):
    """Part B rows parsed from the log (for plotting while the run is still going)."""
    import re
    rows = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\[B\] chain N=(\d+) per=(\[.*?\]) L=(\d+) hp=(\d+) jobs=(\d+): raw=1e([\d.]+) minimal=(\d+) "
                     r"cand=(\d+)( TRUNC)? ([\d.]+)s", line)
        if m:
            rows.append(dict(part="B", label=f"chain N={m[1]}", per=json.loads(m[2]), L=int(m[3]), hp=int(m[4]),
                             jobs=int(m[5]), chains=1, raw_log10=float(m[6]), n_min=int(m[7]),
                             candidates=int(m[8]), truncated=bool(m[9]), t_alg=float(m[10])))
            continue
        m = re.match(r"\[B\] dag (\(.*?\)) tasks=(\d+) edges=(\d+) chains=(\d+) jobs=(\d+) hp=(\d+): raw=1e([\d.]+) "
                     r"components=(\d+) factor sizes=(\[.*?\]) product=([\d.e+]+) cand=(\d+)( TRUNC)? ([\d.]+)s", line)
        if m:
            rows.append(dict(part="B", label=f"dag {m[1]}", per=[0] * int(m[2]), edges=int(m[3]), chains=int(m[4]),
                             jobs=int(m[5]), hp=int(m[6]), raw_log10=float(m[7]), components=int(m[8]),
                             factor_sizes=json.loads(m[9]), n_min=float(m[10]), candidates=int(m[11]),
                             truncated=bool(m[12]), t_alg=float(m[13])))
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--boundary", default="vacuous")
    ap.add_argument("--copy", default=None)
    ap.add_argument("--from-log", action="store_true", help="take Part B rows from the log instead of the JSON")
    args = ap.parse_args()
    rows = json.loads((FIG / "exp_antichain.json").read_text())
    if args.from_log:
        rows = [r for r in rows if r["part"] != "B"] + rows_from_log(FIG / "exp_antichain.log")
    outs = [FIG / "fig_antichain_effect_exact.png", FIG / "fig_antichain_effect_scale.png",
            FIG / "fig_antichain_effect_table.png"]
    if any(r["part"] == "A" for r in rows):
        fig_exact(rows, args.boundary, outs[0])
    if any(r["part"] == "B" for r in rows):
        fig_scale(rows, outs[1])
        table_dag(rows)
    fig_table(rows, args.boundary, outs[2])
    outs.append(FIG / "fig_antichain_scale_table.png")
    fig_table_scale(rows, outs[3])
    if args.copy:
        for o in outs:
            if o.exists():
                shutil.copy(o, Path(args.copy) / o.name)
