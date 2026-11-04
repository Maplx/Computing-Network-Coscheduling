"""Table N = 3..8: best-case fixed-GCL prune vs ENHANCED prune vs both.

Default run = SWEEP over GCL (TG, window) x placement x alpha (SWEEP_REPS chains/N),
rank configs by mean union gain (both - max(gcl, enh)), then render the full
table (REPS chains/N) for the top-2 (GCL, placement) configs
-> figures/gcl_enh_table_1.png, _2.png.  --no-sweep: just TG5/w2, random, alpha=1.

Per N and pool: REPS random chains (each task's period drawn from the pool, task
placement on {S1,S2,RS} of topo.txt random, edge queue q3|q4 random) x GCL_DRAWS
random port-offset draws.  GCL model = the sweep's sweet spot: TG=5, window
width 2 (q3 [o,o+2), q4 [o+2,o+4)), frame 1.  alpha = 1 (L = sum of periods).
Per gjld: GCL best-case test (gcl_solo_prune), enhanced DA test (dead pair /
LB >= L).  Chains with raw <= EXACT_CAP are enumerated, larger ones sampled
(SAMPLES uniform gjlds).  Reported: mean over chains of the pruned fractions.
-> figures/gcl_enh_table.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent))

import itertools
import random
from collections import defaultdict

import matplotlib.pyplot as plt

import ejld_core
from ejld_core import DataEdge, EPS, build_ejld_set

# Chains here have remote edges (placement is randomized over S1/S2/RS), where the
# LOCAL-edge freshness floor of ejld_core.p_oldest does not hold -- the consumer's
# copy is refreshed on frame arrival, so the overwrite instant carries an unknown
# network delay. Keep the legacy candidate space so the recorded tables stay valid.
ejld_core.FRESHNESS_POLICY = "off"

# Pinned to the LEGACY data-age semantics: the recorded tables were produced under
# it. The GCL test itself is DA-definition-independent -- only the "enh" column would
# move -- so re-run with "sink" when the enhanced column should be refreshed.
ejld_core.DA_SEMANTICS = "next"
from gcl_net import ECUS, LINKS, QUEUES, ROUTES, arrival
from singlechain_enhanced_n5_10 import seg_two, seg_one, draw_chain
from jld_pruning_singlechain_jld import _lcm

W = 1
NS = range(3, 9)
REPS = 20
SWEEP_REPS = 8
GCL_DRAWS = 3
EXACT_CAP = 20_000
SAMPLES = 5_000
SEED = 5
POOLS = {"harmonic [10,20,40]": [10, 20, 40], "non-harmonic [10,15,20]": [10, 15, 20]}
OUT = _Path(__file__).resolve().parent / "figures"
# sweep grid
GCLS = [(5, 1), (5, 2), (4, 1), (4, 2), (3, 1), (3, 2), (2, 1)]      # (TG, window)
ALPHAS = [1.0, 0.8]
PLACEMENTS = ["random", "S1/S2 alternate (all 2-hop)", "S1/RS alternate (all 4-hop)"]


def place(mode, n, rng):
    if mode == "random":
        return [rng.choice(ECUS) for _ in range(n)]
    a, b = ("S1", "S2") if "S2" in mode else ("S1", "RS")
    return [a if k % 2 == 0 else b for k in range(n)]


def enhanced_lookup(per, hp):
    ne = len(per) - 1
    segs, spans, k = [], [], 0
    while k < ne:
        if k + 1 < ne:
            segs.append(seg_two(per[k], per[k + 1], per[k + 2], hp, k + 2 >= ne))
            spans.append((k, k + 1)); k += 2
        else:
            segs.append(seg_one(per[k], per[k + 1], hp, True))
            spans.append((k,)); k += 1
    lookups = []
    for seg, span in zip(segs, spans):
        items, _, lmap, rmap, _ = seg
        d = {}
        if len(span) == 2:
            inv = {idx: rr for rr, idxs in rmap.items() for idx in idxs}
            for lr, idxs in lmap.items():
                for idx in idxs:
                    d[(lr, inv[idx])] = items[idx]
        else:
            for lr, idxs in lmap.items():
                d[(lr,)] = items[idxs[0]]
        lookups.append(d)
    return lookups, spans


def analyse(per, rng, TG, OPEN, alphas, pmode):
    """-> {alpha: dict(raw, exact, remote, gcl, enh, both, overlap)}"""
    hp = _lcm(sorted(set(per)))
    ne = len(per) - 1
    sets = [[p.reads for p in build_ejld_set(DataEdge(a, b, hp))] for a, b in zip(per, per[1:])]
    raw = 1
    for s in sets:
        raw *= len(s)
    lookups, spans = enhanced_lookup(per, hp)

    def enh_term(g):
        sv, md = 0.0, 0.0
        for lk, span in zip(lookups, spans):
            it = lk.get(tuple(g[e] for e in span))
            if it is None:
                return float("inf")                 # dead pair
            v, dd, _ = it
            sv += v; md = max(md, dd)
        return sv + md

    if raw <= EXACT_CAP:
        gjlds = list(itertools.product(*sets))
    else:
        gjlds = [tuple(rng.choice(s) for s in sets) for _ in range(SAMPLES)]
    term = [enh_term(g) for g in gjlds]

    ecu = place(pmode, len(per), rng)
    queue = [rng.choice(QUEUES) for _ in range(ne)]
    routes = [ROUTES[(ecu[e], ecu[e + 1])] if ecu[e] != ecu[e + 1] else () for e in range(ne)]
    n_remote = sum(1 for r in routes if r)
    res = []
    for _ in range(GCL_DRAWS):
        ports = {l: rng.randrange(TG) for l in LINKS}
        ok_e = []
        for e, s in enumerate(sets):
            Tp, Tc = per[e], per[e + 1]
            if not routes[e]:
                ok_e.append(set(s)); continue
            ok_e.append({r for r in s if all(
                arrival(ports, routes[e], queue[e], TG, OPEN, i * Tp + W) <= (j + 1) * Tc - W
                for j, i in enumerate(r))})
        gcl = [not all(g[e] in ok_e[e] for e in range(ne)) for g in gjlds]
        n = len(gjlds)
        for a in alphas:
            L = a * sum(per)
            enh = [t >= L - EPS for t in term]
            res.append((a, sum(gcl) / n, sum(enh) / n,
                        sum(x or y for x, y in zip(gcl, enh)) / n,
                        sum(x and y for x, y in zip(gcl, enh)) / n))
    out = {}
    for a in alphas:
        rs = [r for r in res if r[0] == a]
        m = lambda k: sum(r[k] for r in rs) / len(rs)
        out[a] = dict(raw=raw, exact=raw <= EXACT_CAP, remote=n_remote / ne,
                      gcl=m(1), enh=m(2), both=m(3), overlap=m(4))
    return out


def run_config(TG, OPEN, alphas, pmode, reps, verbose=False):
    """-> {pool: {alpha: [row per N]}}"""
    rows_all = {}
    for pname, pool in POOLS.items():
        rng = random.Random(SEED)                     # chain draws only
        rows = {a: [] for a in alphas}
        for n in NS:
            acc = {a: defaultdict(list) for a in alphas}
            for k in range(reps):
                per = draw_chain(pool, n, rng)
                if per is None:
                    continue
                # placement / queues / offsets / sampling from a per-chain stream so
                # that every (TG, window) config sees the IDENTICAL chains
                arng = random.Random(f"{SEED}-{pool[0]}-{n}-{k}")
                r = analyse(per, arng, TG, OPEN, alphas, pmode)
                for a in alphas:
                    for k, v in r[a].items():
                        acc[a][k].append(v)
            for a in alphas:
                ac = acc[a]
                mean = lambda k: sum(ac[k]) / len(ac[k])
                rows[a].append(dict(n=n, reps=len(ac["raw"]), raw=mean("raw"),
                                    exact=sum(ac["exact"]), remote=mean("remote"),
                                    gcl=mean("gcl"), enh=mean("enh"), both=mean("both"),
                                    overlap=mean("overlap")))
                if verbose:
                    print(f"[{pname}] a={a} N={n}: {rows[a][-1]}", flush=True)
        rows_all[pname] = rows
    return rows_all


def sweep():
    """Rank (GCL, placement, alpha) by mean-over-N union gain = both - max(gcl, enh)."""
    ranked = []
    for pmode in PLACEMENTS:
        for TG, OPEN in GCLS:
            res = run_config(TG, OPEN, ALPHAS, pmode, SWEEP_REPS)
            for a in ALPHAS:
                gains, boths = [], []
                for pname, rows in res.items():
                    for r in rows[a]:
                        gains.append(r["both"] - max(r["gcl"], r["enh"]))
                        boths.append(r["both"])
                g, b = sum(gains) / len(gains), sum(boths) / len(boths)
                ranked.append((g, b, TG, OPEN, pmode, a))
                print(f"  TG{TG}/w{OPEN} {pmode:>28} alpha={a}: mean gain {g:6.1%}  "
                      f"mean both {b:6.1%}", flush=True)
    ranked.sort(reverse=True)
    return ranked


def table_figure(rows_all, a, TG, OPEN, pmode, fname, tag):
    OUT.mkdir(exist_ok=True)
    fig, axes = plt.subplots(2, 1, figsize=(11, 6.2))
    cols = ["N", "chains", "mean raw\ngjld", "remote\nedges", "GCL test\npruned",
            "enhanced\npruned", "both\npruned", "overlap", "GCL-only", "enh-only", "exact\nk/n"]
    for ax, (pname, rows_by_a) in zip(axes, rows_all.items()):
        rows = rows_by_a[a]
        body = [[str(r["n"]), str(r["reps"]), f"{r['raw']:.3g}", f"{r['remote']:.0%}",
                 f"{r['gcl']:.1%}", f"{r['enh']:.1%}", f"{r['both']:.1%}", f"{r['overlap']:.1%}",
                 f"{r['gcl']-r['overlap']:.1%}", f"{r['enh']-r['overlap']:.1%}",
                 f"{r['exact']}/{r['reps']}"] for r in rows]
        tab = ax.table(cellText=body, colLabels=cols, loc="center", cellLoc="center")
        tab.auto_set_font_size(False); tab.set_fontsize(9); tab.scale(1, 1.5)
        tab.auto_set_column_width(list(range(len(cols))))
        for j in range(len(cols)):
            tab[0, j].set_facecolor("#dbe9f6"); tab[0, j].set_text_props(fontweight="bold")
            tab[0, j].set_height(tab[0, j].get_height() * 1.6)
        for i in range(1, len(body) + 1):
            if i % 2 == 0:
                for j in range(len(cols)):
                    tab[i, j].set_facecolor("#f2f2f2")
        ax.axis("off"); ax.set_title(pname, fontsize=11, fontweight="bold", pad=8)
    fig.suptitle(f"{tag}: pruned fraction of raw gjlds (mean over {REPS} random chains/N × "
                 f"{GCL_DRAWS} GCL draws; alpha={a})\nGCL = best-case per-dependency window test, "
                 f"TG={TG}, window {OPEN} ms (q3 [o,o+{OPEN}), q4 [o+{OPEN},o+{2*OPEN})), topo.txt, "
                 f"placement = {pmode}, random queues; enhanced = DA-layer (dead pairs + LB ≥ L)",
                 fontsize=10, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    out = OUT / fname
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out}")


def main():
    if "--no-sweep" in _sys.argv:
        picks = [(5, 2, "random", 1.0)]
    else:
        print(f"SWEEP (N=3..8, both pools, {SWEEP_REPS} chains/N):")
        ranked = sweep()
        print("\nranking by mean union gain:")
        for g, b, TG, OPEN, pmode, a in ranked:
            print(f"  gain {g:6.1%} both {b:6.1%}  TG{TG}/w{OPEN} {pmode} alpha={a}")
        picks, seen = [], set()
        for g, b, TG, OPEN, pmode, a in ranked:      # top-2 distinct (GCL, placement)
            if (TG, OPEN, pmode) in seen:
                continue
            seen.add((TG, OPEN, pmode)); picks.append((TG, OPEN, pmode, a))
            if len(picks) == 2:
                break
    for rank, (TG, OPEN, pmode, a) in enumerate(picks, 1):
        print(f"\nFULL TABLE #{rank}: TG{TG}/w{OPEN}, {pmode}, alpha={a}")
        res = run_config(TG, OPEN, [a], pmode, REPS, verbose=True)
        table_figure(res, a, TG, OPEN, pmode, f"gcl_enh_table_{rank}.png",
                     f"best config #{rank}")


if __name__ == "__main__":
    main()
