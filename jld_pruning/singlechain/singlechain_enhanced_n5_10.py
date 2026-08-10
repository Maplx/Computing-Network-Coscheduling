"""ENHANCED-framework experiment, N = 5..12, 100 chains per N.

Enhanced ladder only (no legacy tests): 2-edge segments analyzed at PAIR level
(exact per-chain LB/UB, DEAD pairs removed), junction-aware boundary constants
(junc_span of the left segment's last-edge ejld), two-sided tests at segment
granularity via the extended compositional property, counted exactly by segment
histogram convolution/DP.

Reported per chain (aggregated as geo-mean over REPS chains/N, zeros floored to 1):
  raw ejld  = sum over edges of |EJLD_e|           (feasible, order-preserving)
  raw gjld  = prod over edges of |EJLD_e|
  LATENCY-POSSIBLE gjld = not provably latency-infeasible (raw minus dead
      pairs minus lower-bound >= L).  "latency-possible" scopes the claim to
      latency only -- it is NOT "feasible in reality": besides truly valid
      gjlds it can contain (i) gjlds whose every deadline-feasible schedule
      violates some DA bound but our lower bound is too loose to prove it,
      and (ii) gjlds with no deadline-feasible schedule at all.
  LATENCY-SAFE gjld = forall S: deadline-feasible(g,S) => every chain DA bound
      met ("schedulable => latency OK").  Does NOT assert schedulability --
      the implication is vacuously true if no feasible schedule exists.
      SUBSET of latency-possible (structural: the safe test firing,
      Sum(ub-jlb) < L, forces Sum(minlb-jub)+maxDelta < L, so safe gjlds are
      never pruned); the non-safe rest needs schedule + exact DA check.
  LATENCY-POSSIBLE ejld = ejlds appearing in >= 1 latency-possible gjld
(naming history: latency-possible was "survived"/"possible"/"unpruned";
 latency-safe was "certified"/"guaranteed"; internal keys keep surv/cert.)
Figure: RTAS'20 job-DAG count, latency-possible gjld, latency-safe gjld.
Explicit-set prototype: chains redrawn until edge sets / pair spaces fit caps.
The cache figures/singlechain_enhanced_n5_10_results.json stores PER-CHAIN
values; --replot re-renders (and re-aggregates) without recomputing.
-> figures/singlechain_enhanced_n5_10.png (+ _table.png)
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/

import json
import math
import random
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt

from ejld_core import DataEdge, EPS, build_ejld_set, count_ejlds
from ejld_pair import pair_chain_bounds, pair_feasible
from jld_pruning_core import rtas_arrangement_count
from jld_pruning_singlechain_jld import HARM, NONHARM, SEED, _lcm

NS = list(range(5, 13))
REPS = 10
SET_CAP = 2000
PAIR_CAP = 60_000
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
RESULTS_JSON = OUT / "singlechain_enhanced_n5_10_results.json"

_seg_cache = {}


def draw_chain(pool, n, rng, tries=200):
    for _ in range(tries):
        per = [rng.choice(pool) for _ in range(n)]
        hp = _lcm(sorted(set(per)))
        sz = [count_ejlds(DataEdge(Tp, Tc, hp)) for Tp, Tc in zip(per, per[1:])]
        if any(s > SET_CAP for s in sz):
            continue
        if all(a * b <= PAIR_CAP for a, b in zip(sz[0::2], sz[1::2])):
            return per
    return None


def seg_two(Ta, Tb, Tc, hp, last_seg):
    """Cached 2-edge segment data: (items, total, left_map, right_map, sizes).
    items: list of (v=minlb-jub, d=maxlb-minlb, u=ub-jlb) per LIVE pair;
    left/right_map: ejld reads -> list of item indices (for membership)."""
    key = ("2", Ta, Tb, Tc, hp, last_seg)
    if key in _seg_cache:
        return _seg_cache[key]
    S1 = build_ejld_set(DataEdge(Ta, Tb, hp))
    S2 = build_ejld_set(DataEdge(Tb, Tc, hp))
    items, lmap, rmap = [], defaultdict(list), defaultdict(list)
    for p in S1:
        for q in S2:
            if not pair_feasible(p, q):
                continue
            rows = pair_chain_bounds(p, q)
            maxlb = max(lb for lb, _ in rows)
            minlb = min(lb for lb, _ in rows)
            ub = max(u for _, u in rows)
            jlb, jub = (0.0, 0.0) if last_seg else q.junc_span
            idx = len(items)
            items.append((minlb - jub, maxlb - minlb, ub - jlb))
            lmap[p.reads].append(idx)
            rmap[q.reads].append(idx)
    out = (items, len(S1) * len(S2), dict(lmap), dict(rmap), (len(S1), len(S2)))
    _seg_cache[key] = out
    return out


def seg_one(Tp, Tc, hp, last_seg):
    key = ("1", Tp, Tc, hp, last_seg)
    if key in _seg_cache:
        return _seg_cache[key]
    S = build_ejld_set(DataEdge(Tp, Tc, hp))
    items, lmap = [], defaultdict(list)
    for p in S:
        jlb, jub = (0.0, 0.0) if last_seg else p.junc_span
        idx = len(items)
        items.append((p.da_min_lb - jub, p.da_max_lb - p.da_min_lb,
                      p.da_max_ub - jlb))
        lmap[p.reads].append(idx)
    out = (items, len(S), dict(lmap), dict(lmap), (len(S),))
    _seg_cache[key] = out
    return out


def surv_dp_step(states, hist, L):
    nd = defaultdict(int)
    for (s, d), c in states.items():
        for (v, dd), m in hist.items():
            s2, d2 = s + v, max(d, dd)
            if s2 + d2 >= L - EPS:
                continue
            nd[(s2, d2)] += c * m
    return nd


def analyse(per):
    hp = _lcm(sorted(set(per)))
    L = float(sum(per))
    ne = len(per) - 1
    segs, spans = [], []                       # spans: edge indices per segment
    k = 0
    while k < ne:
        if k + 1 < ne:
            segs.append(seg_two(per[k], per[k + 1], per[k + 2], hp, k + 2 >= ne))
            spans.append((k, k + 1))
            k += 2
        else:
            segs.append(seg_one(per[k], per[k + 1], hp, True))
            spans.append((k,))
            k += 1

    sizes = {}
    for seg, span in zip(segs, spans):
        if len(span) == 2:
            sizes[span[0]], sizes[span[1]] = seg[4]
        else:
            sizes[span[0]] = seg[4][0]
    raw_ejld = sum(sizes.values())
    raw_gjld = 1.0
    for e in range(ne):
        raw_gjld *= sizes[e]

    hists = []
    for seg in segs:
        h = defaultdict(int)
        for v, d, _u in seg[0]:
            h[(v, d)] += 1
        hists.append(dict(h))

    # surviving gjld count
    st = {(0.0, 0.0): 1}
    for h in hists:
        st = surv_dp_step(st, h, L)
    surv_gjld = float(sum(st.values()))

    # certified gjld count
    dc = {0.0: 1}
    for seg in segs:
        h = defaultdict(int)
        for _v, _d, u in seg[0]:
            h[u] += 1
        nd = defaultdict(int)
        for s, c in dc.items():
            if s >= L - EPS:
                continue
            for u, m in h.items():
                nd[s + u] += c * m
        dc = nd
    cert_gjld = float(sum(c for s, c in dc.items() if s < L - EPS))

    # surviving ejld count: appears in >= 1 surviving gjld.
    # prefix/suffix DP states around each segment, merged to a pareto front
    # (min combined sum per max-delta level), then existence check per ejld.
    pre = [{(0.0, 0.0): 1}]
    for h in hists[:-1]:
        pre.append(surv_dp_step(pre[-1], h, L))
    suf = [{(0.0, 0.0): 1}]
    for h in reversed(hists[1:]):
        suf.append(surv_dp_step(suf[-1], h, L))
    suf = suf[::-1]

    surv_ejld = 0
    for i, (seg, span) in enumerate(zip(segs, spans)):
        combo = defaultdict(lambda: float("inf"))       # maxd -> min sum
        for (s1, d1) in pre[i]:
            for (s2, d2) in suf[i]:
                dmax = max(d1, d2)
                if s1 + s2 < combo[dmax]:
                    combo[dmax] = s1 + s2
        front = sorted(combo.items())                   # (dmax, min sum)
        best = float("inf")                             # prefix-min over front
        pareto = []
        for dmax, sm in front:
            best = min(best, sm)
            pareto.append((dmax, best))                 # min sum with dc <= dmax

        def alive(idxs):
            for idx in idxs:
                v, dd, _u = seg[0][idx]
                for dmax, sm in pareto:
                    if sm + v + max(dmax, dd) < L - EPS:
                        return True
            return False

        maps = [seg[2]] if len(span) == 1 else [seg[2], seg[3]]
        for mp in maps:
            surv_ejld += sum(1 for reads, idxs in mp.items() if alive(idxs))

    rtas = float(rtas_arrangement_count(per, psi0=False))
    return rtas, float(raw_ejld), raw_gjld, float(surv_ejld), surv_gjld, cert_gjld


def _gmean_floor(xs):
    xs = [x if x > 0 else 1.0 for x in xs]
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def compute_results():
    keys = ("rtas", "raw_ejld", "raw_gjld", "surv_ejld", "surv_gjld", "cert_gjld")
    results = {}
    for pool, title in [(HARM, f"HARMONIC pool {HARM}"),
                        (NONHARM, f"NON-HARMONIC pool {NONHARM} ")]:
        rng = random.Random(SEED)
        rows = []
        for n in NS:
            acc = {k: [] for k in keys}
            done = 0
            for _ in range(REPS):
                per = draw_chain(pool, n, rng)
                if per is None:
                    continue
                vals = analyse(per)
                for k, v in zip(keys, vals):
                    acc[k].append(v)
                done += 1
            rows.append({"n": n, "reps": done, "vals": acc})   # per-chain values
            print(f"  [{title.split()[0]}] N={n}: {done} chains done", flush=True)
        results[title] = rows
    RESULTS_JSON.write_text(json.dumps(results, indent=1))
    print(f"results cached to {RESULTS_JSON}")
    return results


POSS_DEF = ("latency-possible gjld = cannot be proven to violate any chain latency "
            "bound (raw minus dead pairs minus lower bound ≥ L); latency only — NOT "
            "\"feasible in reality\" (may even lack a deadline-feasible schedule); "
            "the non-safe rest needs schedule + exact DA check")
SAFE_DEF = ("latency-safe gjld = schedulable ⇒ latency OK (every deadline-feasible "
            "schedule meets all chain DA bounds; does NOT assert schedulability); "
            "subset of latency-possible")


def _agg(r):
    """Aggregate one row's per-chain values (geo-mean, zeros floored to 1)."""
    v = r["vals"]
    a = {k: _gmean_floor(xs) for k, xs in v.items()}
    a["ratio_poss"] = a["surv_gjld"] / a["raw_gjld"]   # latency-possible / raw
    a["ratio_safe"] = a["cert_gjld"] / a["raw_gjld"]   # latency-safe / raw
    a["frac_safe"] = (sum(1 for c in v["cert_gjld"] if c > 0)
                      / max(len(v["cert_gjld"]), 1))
    a["n"] = r["n"]
    a["reps"] = r.get("reps", len(v["cert_gjld"]))
    return a


def main():
    if "--replot" in _sys.argv and RESULTS_JSON.exists():
        results = json.loads(RESULTS_JSON.read_text())
        print(f"re-plotting from {RESULTS_JSON} (no recompute)")
    else:
        results = compute_results()
    results = {title: [_agg(r) for r in rows] for title, rows in results.items()}
    nrep = max(r["reps"] for rows in results.values() for r in rows)

    for title, rows in results.items():
        print(f"\n{title}  (geo-mean over {nrep} chains/N, zeros floored to 1)")
        print(f"  {'N':>3} {'raw ejld':>10} {'raw gjld':>10} {'poss ejld':>10} "
              f"{'poss gjld':>10} {'safe gjld':>10} {'poss/raw':>8} "
              f"{'safe/raw':>9} {'chains safe>0':>13}")
        for r in rows:
            print(f"  {r['n']:>3} {r['raw_ejld']:>10.3g} {r['raw_gjld']:>10.3e} "
                  f"{r['surv_ejld']:>10.3g} {r['surv_gjld']:>10.3e} "
                  f"{r['cert_gjld']:>10.3e} {r['ratio_poss']:>8.1%} "
                  f"{r['ratio_safe'] * 100:>8.2g}% {r['frac_safe']:>13.0%}")

    # ---- figure: RTAS / surv gjld / cert gjld only -------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.2), sharey=True)
    for ax, (title, rows) in zip(axes, results.items()):
        xs = [r["n"] for r in rows]
        ax.plot(xs, [r["rtas"] for r in rows], "s-", color="black", lw=2.4, ms=5,
                label="RTAS'20 job-DAG count")
        ax.plot(xs, [max(r["surv_gjld"], 1.0) for r in rows], "o-", color="#2ca02c",
                lw=2.2, ms=5, label="latency-possible gjld (⊇ latency-safe)")
        ax.plot(xs, [max(r["cert_gjld"], 1.0) for r in rows], "D-", color="#d62728",
                lw=2.2, ms=5,
                label="latency-safe gjld (schedulable ⇒ latency OK)")
        ax.set_yscale("log")
        ax.set_xlabel("chain length N", fontsize=11)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.set_xticks(xs)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9, loc="upper left")
    axes[0].set_ylabel("# candidates (log; zeros drawn at 1)", fontsize=11)
    fig.suptitle(f"ENHANCED framework: N={NS[0]}..{NS[-1]}, geo-mean over {nrep} "
                 "chains/N (alpha=1, L = sum of periods)",
                 fontsize=12, fontweight="bold")
    fig.text(0.5, -0.03, f"{POSS_DEF}\n{SAFE_DEF}",
             ha="center", fontsize=8.5, style="italic", color="#444444")
    out = OUT / "singlechain_enhanced_n5_10.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")

    # ---- table figure ------------------------------------------------------------
    fig2, axes2 = plt.subplots(2, 1, figsize=(11, 6.8))
    for ax, (title, rows) in zip(axes2, results.items()):
        cols = ["N", "raw gjld set", "latency-possible\ngjld",
                "latency-safe\ngjld", "possible\n/ raw", "safe\n/ raw"]
        body = [[str(r["n"]), f"{r['raw_gjld']:.3e}", f"{r['surv_gjld']:.3e}",
                 ("0" if r["frac_safe"] == 0 else f"{r['cert_gjld']:.3e}"),
                 f"{r['ratio_poss']:.1%}",
                 f"{r['ratio_safe'] * 100:.2g}%"] for r in rows]
        tab = ax.table(cellText=body, colLabels=cols, loc="center", cellLoc="center")
        tab.auto_set_font_size(False)
        tab.set_fontsize(9)
        tab.scale(1, 1.5)
        tab.auto_set_column_width(list(range(len(cols))))
        for j in range(len(cols)):
            tab[0, j].set_facecolor("#dbe9f6")
            tab[0, j].set_text_props(fontweight="bold")
            tab[0, j].set_height(tab[0, j].get_height() * 1.6)
        for i in range(1, len(body) + 1):
            if i % 2 == 0:
                for j in range(len(cols)):
                    tab[i, j].set_facecolor("#f2f2f2")
        ax.axis("off")
        ax.set_title(title, fontsize=11.5, fontweight="bold", pad=10)
    fig2.suptitle(f"ENHANCED framework — N={NS[0]}..{NS[-1]}, geo-mean over {nrep} "
                  "chains/N (alpha=1)", fontsize=11.5, fontweight="bold")
    fig2.text(0.5, 0.015, f"{POSS_DEF}\n{SAFE_DEF}",
              ha="center", fontsize=8, style="italic", color="#444444")
    fig2.tight_layout(rect=(0, 0.055, 1, 0.92))
    out2 = OUT / "singlechain_enhanced_n5_10_table.png"
    fig2.savefig(out2, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out2}")


if __name__ == "__main__":
    main()
