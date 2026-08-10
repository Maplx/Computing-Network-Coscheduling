"""Smoke test of the ENHANCED pruning ladder on chains N = 2..8 (one chain per N).

Enhanced = today's layers generalized to long chains:
  * edges are grouped left-to-right into 2-edge SEGMENTS (odd edge count -> the
    last segment is a single edge);
  * each 2-edge segment is analyzed at PAIR level (ejld_pair: exact per-chain
    LB/UB, zero slack inside the segment) and DEAD pairs (no feasible schedule,
    chained-wait deadline miss) are pruned outright;
  * segment boundaries use the per-ejld JUNCTION bounds (junc_span of the left
    segment's last-edge ejld) instead of the generic [2W, 2T];
  * the two-sided tests run at segment granularity via the extended compositional
    property:
        impossible:  Sum(SEG_minLB - junc_ub) + max pivot delta  >= L
        certified :  Sum(SEG_UB    - junc_lb)                    <  L
    counted exactly by convolution/DP over segment histograms (no gjld enumeration).

Compared column-by-column with the ORIGINAL framework counts (counts_for).
Explicit-set prototype: chains are redrawn (up to 60 tries) until every edge set
and segment pair space fit the caps -- reported in the table.
-> figures/singlechain_enhanced_smoke.png (+ _table.png)
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/

import random
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt

from ejld_core import DataEdge, EPS, build_ejld_set, count_ejlds
from ejld_pair import pair_chain_bounds, pair_feasible
from jld_pruning_singlechain_jld import HARM, NONHARM, SEED, _lcm
from singlechain_ejld import counts_for

NS = list(range(2, 9))
SET_CAP = 3000
PAIR_CAP = 300_000
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def draw_chain(pool, n, rng, tries=60):
    """One random chain whose edge sets / segment pair spaces are enumerable."""
    for _ in range(tries):
        per = [rng.choice(pool) for _ in range(n)]
        hp = _lcm(sorted(set(per)))
        sizes = [count_ejlds(DataEdge(Tp, Tc, hp)) for Tp, Tc in zip(per, per[1:])]
        if any(s > SET_CAP for s in sizes):
            continue
        ok = all(a * b <= PAIR_CAP for a, b in zip(sizes[0::2], sizes[1::2]))
        if ok:
            return per
    return None


def segment_items(per, hp):
    """Per segment: list of (ub, maxlb, minlb, junc_lb, junc_ub) for LIVE choices,
    plus (n_total, n_dead). Segments = consecutive edge pairs; odd tail = 1 edge."""
    edges = [DataEdge(Tp, Tc, hp) for Tp, Tc in zip(per, per[1:])]
    sets = [build_ejld_set(e) for e in edges]
    segs = []
    k = 0
    while k < len(edges):
        two = k + 1 < len(edges)
        last_seg = (k + 2 >= len(edges)) if two else True
        items, dead = [], 0
        if two:
            for p in sets[k]:
                for q in sets[k + 1]:
                    if not pair_feasible(p, q):
                        dead += 1
                        continue
                    rows = pair_chain_bounds(p, q)
                    maxlb = max(lb for lb, _ in rows)
                    minlb = min(lb for lb, _ in rows)
                    ub = max(u for _, u in rows)
                    assert maxlb <= ub + EPS
                    jlb, jub = (0.0, 0.0) if last_seg else q.junc_span
                    items.append((ub, maxlb, minlb, jlb, jub))
            total = len(sets[k]) * len(sets[k + 1])
            k += 2
        else:
            for p in sets[k]:
                jlb, jub = (0.0, 0.0) if last_seg else p.junc_span
                items.append((p.da_max_ub, p.da_max_lb, p.da_min_lb, jlb, jub))
            total = len(sets[k])
            k += 1
        segs.append((items, total, dead))
    return segs


def enhanced_counts(per):
    """(raw, dead_pruned, surviving, certified) at segment granularity, exact."""
    hp = _lcm(sorted(set(per)))
    L = float(sum(per))
    segs = segment_items(per, hp)
    raw = 1
    live_total = 1
    for items, total, _dead in segs:
        raw *= total
        live_total *= len(items)
    dead_pruned = raw - live_total

    # certified: convolve (ub - junc_lb), threshold < L
    dp = {0.0: 1}
    for items, _t, _d in segs:
        h = defaultdict(int)
        for ub, _ml, _mn, jlb, _jub in items:
            h[ub - jlb] += 1
        nd = defaultdict(int)
        for s, c in dp.items():
            if s >= L - EPS:
                continue
            for v, m in h.items():
                nd[s + v] += c * m
        dp = nd
    certified = sum(c for s, c in dp.items() if s < L - EPS)

    # surviving: DP over (sum (minlb - junc_ub), max pivot delta); impossible iff
    # sum + delta >= L  (extended compositional lower bound, junction-aware)
    dp2 = {(0.0, 0.0): 1}
    for items, _t, _d in segs:
        h = defaultdict(int)
        for _ub, ml, mn, _jlb, jub in items:
            h[(mn - jub, ml - mn)] += 1
        nd = defaultdict(int)
        for (s, d), c in dp2.items():
            for (v, dd), m in h.items():
                s2, d2 = s + v, max(d, dd)
                if s2 + d2 >= L - EPS:
                    continue
                nd[(s2, d2)] += c * m
        dp2 = nd
    surviving = sum(dp2.values())
    return raw, dead_pruned, surviving, certified


def brute_check(per):
    """Exhaustive per-gjld classification with the same segment formulas (small
    chains only) -- verifies the convolution/DP counting."""
    hp = _lcm(sorted(set(per)))
    L = float(sum(per))
    segs = segment_items(per, hp)
    if any(len(it) == 0 for it, _t, _d in segs):
        return None
    prod = 1
    for it, _t, _d in segs:
        prod *= len(it)
    if prod > 20000:
        return None
    import itertools
    surv = cert = 0
    for combo in itertools.product(*[it for it, _t, _d in segs]):
        su = sum(mn - jub for _u, _ml, mn, _jl, jub in combo)
        dd = max(ml - mn for _u, ml, mn, _jl, _ju in combo)
        if su + dd < L - EPS:
            surv += 1
        if sum(u - jl for u, _ml, _mn, jl, _ju in combo) < L - EPS:
            cert += 1
    return surv, cert


def main():
    results = {}
    for pool, title in [(HARM, f"HARMONIC pool {HARM}"),
                        (NONHARM, f"NON-HARMONIC pool {NONHARM} (size-guarded draws)")]:
        rng = random.Random(SEED)
        rows = []
        for n in NS:
            per = draw_chain(pool, n, rng)
            if per is None:
                print(f"  N={n}: no enumerable chain found -> skipped")
                continue
            hp = _lcm(sorted(set(per)))
            r_old = counts_for(per)          # (rtas, raw, pruned, surviving, certified)
            raw, deadp, surv, cert = enhanced_counts(per)
            assert abs(raw - r_old[1]) < 0.5, "raw must match the original framework"
            bc = brute_check(per)
            if bc is not None:
                assert bc == (surv, cert), (per, bc, (surv, cert))
            rows.append(dict(n=n, per=tuple(per), hp=hp, rtas=r_old[0], raw=raw,
                             old_surv=r_old[3], old_cert=r_old[4],
                             dead=deadp, surv=surv, cert=cert,
                             checked=bc is not None))
        results[title] = rows
        print(f"\n{title}")
        print(f"  {'N':>2} {'periods':<26} {'hp':>4} {'RTAS':>9} {'raw':>9} "
              f"{'oldSurv':>9} {'oldCert':>7} {'deadPruned':>10} {'NEWsurv':>9} "
              f"{'NEWcert':>8} {'bf':>3}")
        for r in rows:
            print(f"  {r['n']:>2} {str(r['per']):<26} {r['hp']:>4} {r['rtas']:>9.2e} "
                  f"{r['raw']:>9.2e} {r['old_surv']:>9.2e} {r['old_cert']:>7.0f} "
                  f"{r['dead']:>10.2e} {r['surv']:>9.2e} {r['cert']:>8.0f} "
                  f"{'ok' if r['checked'] else '-':>3}")

    # ---- line figure -------------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.4), sharey=True)
    LSTY = [("rtas", "RTAS'20", "black", "s", 2.2, "-"),
            ("raw", "raw GJLD", "#999999", "", 4.6, "-"),
            ("old_surv", "surviving (original)", "#2ca02c", "", 2.6, "--"),
            ("surv", "surviving (ENHANCED)", "#2ca02c", "o", 1.6, "-"),
            ("old_cert", "certified (original)", "#d62728", "", 2.6, "--"),
            ("cert", "certified (ENHANCED)", "#d62728", "D", 1.6, "-")]
    for ax, (title, rows) in zip(axes, results.items()):
        xs = [r["n"] for r in rows]
        for z, (k, label, color, mk, lw, ls) in enumerate(LSTY):
            ys = [max(r[k], 1.0) for r in rows]
            ax.plot(xs, ys, marker=mk, linestyle=ls, color=color, lw=lw, ms=4,
                    label=label, zorder=2 + z)
        ax.set_yscale("log")
        ax.set_xlabel("chain length N (one chain per N)", fontsize=10)
        ax.set_title(title, fontsize=10.5, fontweight="bold")
        ax.set_xticks(xs)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=8, loc="upper left")
    axes[0].set_ylabel("# candidates (log; zeros drawn at 1)", fontsize=11)
    fig.suptitle("ENHANCED ladder (pair segments + junction bounds + dead pairs) vs "
                 "original — one chain per N, alpha=1", fontsize=12, fontweight="bold")
    out = OUT / "singlechain_enhanced_smoke.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")

    # ---- table figure ------------------------------------------------------------
    fig2, axes2 = plt.subplots(2, 1, figsize=(12.5, 8))
    for ax, (title, rows) in zip(axes2, results.items()):
        cols = ["N", "periods", "hp", "RTAS'20", "raw GJLD", "surviving\n(original)",
                "cert\n(orig)", "dead-pair\npruned", "surviving\n(ENHANCED)",
                "cert\n(ENH)"]
        body = [[str(r["n"]), str(r["per"]), str(r["hp"]), f"{r['rtas']:.2e}",
                 f"{r['raw']:.2e}", f"{r['old_surv']:.2e}", f"{r['old_cert']:.0f}",
                 f"{r['dead']:.2e}", f"{r['surv']:.2e}", f"{r['cert']:.0f}"]
                for r in rows]
        tab = ax.table(cellText=body, colLabels=cols, loc="center", cellLoc="center")
        tab.auto_set_font_size(False)
        tab.set_fontsize(8.5)
        tab.scale(1, 1.5)
        tab.auto_set_column_width(list(range(len(cols))))
        for j in range(len(cols)):
            tab[0, j].set_facecolor("#dbe9f6")
            tab[0, j].set_text_props(fontweight="bold")
            tab[0, j].set_height(tab[0, j].get_height() * 1.7)
        for i in range(1, len(body) + 1):
            if i % 2 == 0:
                for j in range(len(cols)):
                    tab[i, j].set_facecolor("#f2f2f2")
        ax.axis("off")
        ax.set_title(title, fontsize=11.5, fontweight="bold", pad=10)
    fig2.suptitle("ENHANCED pruning ladder vs original framework — exact counts, "
                  "one chain per N (alpha=1, L = sum of periods)",
                  fontsize=12, fontweight="bold")
    fig2.tight_layout(rect=(0, 0, 1, 0.93))
    out2 = OUT / "singlechain_enhanced_smoke_table.png"
    fig2.savefig(out2, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out2}")


if __name__ == "__main__":
    main()
