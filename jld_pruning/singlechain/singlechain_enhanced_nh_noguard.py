"""UNBIASED non-harmonic experiment: pool [10, 15, 20, 50], N = 5..12, 5 draws
per N with NO size-guard redraws -- now powered by the pair-level histogram DP
twin (ejld_pair_hist), so astronomically large segments are computed EXACTLY
without enumerating their pair spaces.

The old "size-guarded draws" silently REDREW any chain whose edge EJLD sets or
segment pair spaces were too big to enumerate -- biasing the sample toward small
chains.  Here every draw is kept:
  * small segments (pair space <= EXPL_PAIR) use the explicit streaming loop;
  * everything larger uses pair_hists_dp -- verified bucket-identical to the
    explicit enumeration on a 68-case battery; handles pair spaces up to
    ~1e18-1e19 in these pools (e.g. 10->20->15 @hp=300: 6.7e18 pairs, ~150 s);
  * an odd tail edge beyond EXPL_SET uses edge_triple_histogram (the verified
    single-edge DP twin);
  * the ONLY remaining failure mode is a DP state explosion (> MAX_STATES,
    seen for some X->Y->50 @hp=300 shapes) -- such chains are REPORTED as not
    computable with the offending segment, never redrawn.

Per-chain records (periods, hp, computable?, rtas, raw, latency-possible gjld,
latency-safe gjld) are cached to figures/singlechain_enhanced_nh_noguard_results
.json; --replot re-renders without recomputing.  Aggregates (geo-mean, zeros
floored to 1) are over the computable subset only -- the table shows raw gjld
over ALL draws next to it so the gap is visible.
-> figures/singlechain_enhanced_nh_noguard.png (+ _table.png)
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/

import json
import random
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt

from ejld_core import (DataEdge, EPS, build_ejld_set, count_ejlds,
                       edge_triple_histogram)
from ejld_pair import pair_chain_bounds, pair_feasible
from ejld_pair_hist import StateExplosion, pair_hists_dp

import ejld_core
# Pinned to the LEGACY data-age semantics (DA = f(C_{j+1}) - s(P_i)): the pair
# histogram DP twin this script depends on is not ported to the "sink" semantics yet
# (it settles a chain one placement LATE and finalises a wrap chain, neither of which
# exists there), and pinning keeps the recorded run reproducible. Port
# ejld_pair_hist._sweep to lift this.
ejld_core.DA_SEMANTICS = "next"
from jld_pruning_core import rtas_arrangement_count
from jld_pruning_singlechain_jld import SEED, _lcm
from singlechain_enhanced_n5_10 import POSS_DEF, SAFE_DEF, _gmean_floor, surv_dp_step

POOL = [10, 15, 20, 50]
NS = list(range(5, 13))
REPS = 5
EXPL_PAIR = 60_000        # explicit streaming up to this pair count; DP twin beyond
EXPL_SET = 200_000        # tail edge: explicit set up to here; triple-hist DP beyond
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
RESULTS_JSON = OUT / "singlechain_enhanced_nh_noguard_results.json"

_cache = {}


def spans_of(ne):
    spans, k = [], 0
    while k < ne:
        spans.append((k, k + 1) if k + 1 < ne else (k,))
        k += 2 if k + 1 < ne else 1
    return spans


def seg_hists_two(Ta, Tb, Tc, hp, last_seg):
    """(h_sur, h_cer) of a 2-edge segment: explicit streaming for small pair
    spaces, the verified pair DP twin beyond; a StateExplosion is cached and
    returned so the caller can report the chain as not computable."""
    key = ("2", Ta, Tb, Tc, hp, last_seg)
    if key in _cache:
        return _cache[key]
    e1, e2 = DataEdge(Ta, Tb, hp), DataEdge(Tb, Tc, hp)
    if count_ejlds(e1) * count_ejlds(e2) <= EXPL_PAIR:
        S1, S2 = build_ejld_set(e1), build_ejld_set(e2)
        h_sur, h_cer = defaultdict(int), defaultdict(int)
        for q in S2:
            jlb, jub = (0.0, 0.0) if last_seg else q.junc_span
            for p in S1:
                if not pair_feasible(p, q):
                    continue
                rows = pair_chain_bounds(p, q)
                maxlb = max(lb for lb, _ in rows)
                minlb = min(lb for lb, _ in rows)
                ub = max(u for _, u in rows)
                h_sur[(minlb - jub, maxlb - minlb)] += 1
                h_cer[ub - jlb] += 1
        out = (dict(h_sur), dict(h_cer))
    else:
        try:
            out = pair_hists_dp(e1, e2, last_seg)
        except StateExplosion as ex:
            out = ex
    _cache[key] = out
    return out


def seg_hists_one(Tp, Tc, hp, last_seg):
    """Tail (single-edge) segment; always last, so junc = (0,0). Uses the
    verified single-edge triple-histogram DP when the set is too large."""
    assert last_seg
    key = ("1", Tp, Tc, hp)
    if key in _cache:
        return _cache[key]
    edge = DataEdge(Tp, Tc, hp)
    h_sur, h_cer = defaultdict(int), defaultdict(int)
    if count_ejlds(edge) <= EXPL_SET:
        for p in build_ejld_set(edge, cap=EXPL_SET):
            h_sur[(p.da_min_lb, p.da_max_lb - p.da_min_lb)] += 1
            h_cer[p.da_max_ub] += 1
    else:
        for (ub, mlb, mn), c in edge_triple_histogram(edge).items():
            h_sur[(mn, mlb - mn)] += c
            h_cer[ub] += c
    out = (dict(h_sur), dict(h_cer))
    _cache[key] = out
    return out


def gjld_counts(per):
    """(latency-possible gjld, latency-safe gjld) via segment-histogram DPs.
    Raises StateExplosion if some segment's pair DP exceeded MAX_STATES."""
    hp = _lcm(sorted(set(per)))
    L = float(sum(per))
    ne = len(per) - 1
    hists = []
    for span in spans_of(ne):
        last_seg = span[-1] == ne - 1
        if len(span) == 2:
            h = seg_hists_two(per[span[0]], per[span[0] + 1],
                              per[span[1] + 1], hp, last_seg)
        else:
            h = seg_hists_one(per[span[0]], per[span[0] + 1], hp, last_seg)
        if isinstance(h, StateExplosion):
            raise h
        hists.append(h)
    st = {(0.0, 0.0): 1}
    for h_sur, _h in hists:
        st = surv_dp_step(st, h_sur, L)
    poss = float(sum(st.values()))
    dc = {0.0: 1}
    for _h, h_cer in hists:
        nd = defaultdict(int)
        for s, c in dc.items():
            if s >= L - EPS:
                continue
            for u, m in h_cer.items():
                nd[s + u] += c * m
        dc = nd
    safe = float(sum(c for s, c in dc.items() if s < L - EPS))
    return poss, safe


def compute_records():
    rng = random.Random(SEED)
    records = []
    for n in NS:
        for rep in range(REPS):
            per = [rng.choice(POOL) for _ in range(n)]
            hp = _lcm(sorted(set(per)))
            sz = [count_ejlds(DataEdge(Tp, Tc, hp))
                  for Tp, Tc in zip(per, per[1:])]
            rec = dict(n=n, per=per, hp=hp,
                       rtas=float(rtas_arrangement_count(per, psi0=False)),
                       raw_ejld=float(sum(sz)), raw_gjld=1.0)
            for s in sz:
                rec["raw_gjld"] *= float(s)
            try:
                rec["poss"], rec["safe"] = gjld_counts(per)
                rec["ok"], rec["why"] = True, ""
            except StateExplosion as ex:
                rec["poss"] = rec["safe"] = None
                rec["ok"], rec["why"] = False, str(ex)
            records.append(rec)
            tag = (f"poss {rec['poss']:.3e} safe {rec['safe']:.3e}" if rec["ok"]
                   else f"NOT COMPUTABLE ({rec['why']})")
            print(f"  N={n} rep{rep + 1}: {tuple(per)} hp={hp} "
                  f"raw {rec['raw_gjld']:.2e}  {tag}", flush=True)
    RESULTS_JSON.write_text(json.dumps(records, indent=1))
    print(f"records cached to {RESULTS_JSON}")
    return records


NOGUARD_DEF = ("no size guard: every draw is kept — segments beyond explicit "
               "enumeration use the verified pair-histogram DP twin (exact, no "
               "pair enumeration); a chain fails only on DP state explosion and "
               "is then reported, never redrawn; aggregates are geo-means over "
               "the computable subset")


def main():
    if "--replot" in _sys.argv and RESULTS_JSON.exists():
        records = json.loads(RESULTS_JSON.read_text())
        print(f"re-plotting from {RESULTS_JSON} (no recompute)")
    else:
        records = compute_records()

    rows = []
    for n in NS:
        rs = [r for r in records if r["n"] == n]
        comp = [r for r in rs if r["ok"]]
        row = dict(n=n, total=len(rs), ncomp=len(comp),
                   raw_gjld_all=_gmean_floor([r["raw_gjld"] for r in rs]))
        if comp:
            row.update(
                rtas=_gmean_floor([r["rtas"] for r in comp]),
                raw_ejld=_gmean_floor([r["raw_ejld"] for r in comp]),
                raw_gjld=_gmean_floor([r["raw_gjld"] for r in comp]),
                poss=_gmean_floor([r["poss"] for r in comp]),
                safe=_gmean_floor([r["safe"] for r in comp]),
                frac_safe=sum(1 for r in comp if r["safe"] > 0) / len(comp))
            row["ratio_poss"] = row["poss"] / row["raw_gjld"]
            row["ratio_safe"] = row["safe"] / row["raw_gjld"]
        rows.append(row)

    print(f"\nNON-HARMONIC pool {POOL}, {REPS} unbiased draws/N, no size guard "
          "(geo-mean over computable chains, zeros floored to 1)")
    print(f"  {'N':>3} {'comp.':>6} {'raw gjld(all)':>13} {'raw gjld':>10} "
          f"{'poss gjld':>10} {'safe gjld':>10} {'poss/raw':>8} {'safe/raw':>9}")
    for r in rows:
        if r["ncomp"]:
            print(f"  {r['n']:>3} {r['ncomp']}/{r['total']:<4} "
                  f"{r['raw_gjld_all']:>13.3e} {r['raw_gjld']:>10.3e} "
                  f"{r['poss']:>10.3e} {r['safe']:>10.3e} "
                  f"{r['ratio_poss']:>8.1%} {r['ratio_safe'] * 100:>8.2g}%")
        else:
            print(f"  {r['n']:>3} {r['ncomp']}/{r['total']:<4} "
                  f"{r['raw_gjld_all']:>13.3e} {'—':>10} {'—':>10} {'—':>10} "
                  f"{'—':>8} {'—':>9}")

    # ---- figure ------------------------------------------------------------------
    fig, ax = plt.subplots(figsize=(8.2, 5.6))
    xs = [r["n"] for r in rows]
    for key, label, color, mk in [
            ("rtas", "RTAS'20 job-DAG count", "black", "s"),
            ("poss", "latency-possible gjld (⊇ latency-safe)", "#2ca02c", "o"),
            ("safe", "latency-safe gjld (schedulable ⇒ latency OK)", "#d62728",
             "D")]:
        ys = [max(r[key], 1.0) if r["ncomp"] else None for r in rows]
        ax.plot(xs, ys, marker=mk, ls="-", color=color, lw=2.2, ms=5, label=label)
    ax.set_yscale("log")
    ax.set_xlabel("chain length N   (bottom row: computable draws)", fontsize=11)
    ax.set_ylabel("# candidates (log; zeros drawn at 1)", fontsize=11)
    ax.set_xticks(xs)
    ax.set_xticklabels([f"{r['n']}\n{r['ncomp']}/{r['total']}" for r in rows],
                       fontsize=9)
    ax.grid(True, which="both", ls=":", alpha=0.4)
    ax.legend(fontsize=9, loc="upper left")
    ax.set_title(f"NON-HARMONIC pool {POOL} — {REPS} unbiased draws/N, "
                 "NO size guard (alpha=1)", fontsize=11.5, fontweight="bold")
    fig.text(0.5, -0.06, f"{NOGUARD_DEF}\n{POSS_DEF}\n{SAFE_DEF}",
             ha="center", fontsize=8, style="italic", color="#444444")
    out = OUT / "singlechain_enhanced_nh_noguard.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")

    # ---- table -------------------------------------------------------------------
    fig2, ax2 = plt.subplots(figsize=(12.5, 4.6))
    cols = ["N", "computable", "raw gjld\n(ALL draws)", "raw ejld set",
            "raw gjld set", "latency-possible\ngjld", "latency-safe\ngjld",
            "possible\n/ raw", "safe\n/ raw"]
    body = []
    for r in rows:
        if r["ncomp"]:
            body.append([str(r["n"]), f"{r['ncomp']}/{r['total']}",
                         f"{r['raw_gjld_all']:.3e}", f"{r['raw_ejld']:.3g}",
                         f"{r['raw_gjld']:.3e}", f"{r['poss']:.3e}",
                         ("0" if r["frac_safe"] == 0 else f"{r['safe']:.3e}"),
                         f"{r['ratio_poss']:.1%}",
                         f"{r['ratio_safe'] * 100:.2g}%"])
        else:
            body.append([str(r["n"]), f"0/{r['total']}",
                         f"{r['raw_gjld_all']:.3e}"] + ["—"] * 6)
    tab = ax2.table(cellText=body, colLabels=cols, loc="center", cellLoc="center")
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
    ax2.axis("off")
    ax2.set_title(f"NON-HARMONIC pool {POOL} — {REPS} unbiased draws/N, no size "
                  "guard (alpha=1; aggregates over computable chains only)",
                  fontsize=11, fontweight="bold", pad=12)
    fig2.text(0.5, 0.02, f"{NOGUARD_DEF}\n{POSS_DEF}\n{SAFE_DEF}",
              ha="center", fontsize=7.5, style="italic", color="#444444")
    fig2.tight_layout(rect=(0, 0.1, 1, 0.95))
    out2 = OUT / "singlechain_enhanced_nh_noguard_table.png"
    fig2.savefig(out2, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out2}")


if __name__ == "__main__":
    main()
