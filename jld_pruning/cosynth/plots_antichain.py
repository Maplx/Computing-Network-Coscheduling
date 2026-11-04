"""Figures for ANTICHAIN.md -> figures/fig_antichain_{timeline,hasse,dag}.png"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import itertools
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from antichain import (brute_force, compose_sources, edge_sequences, leq, minimal_certified,
                       requirements, thresholds)
from cosynth import Instance
from envelope import windows_of

OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)

EX = Instance((5, 10, 20), (1, 1, 1), ("cu0", "cu1", "cu2"), ("S1", "S1", "S1"),
              ((0, 1), (1, 2)), ("q3", "q3"), {}, 5, 2, (((0, 1, 2), 18),))
NAMES = "ABC"


def fig_timeline():
    inst, win = EX, windows_of(EX)
    fig, ax = plt.subplots(figsize=(9, 3.6))
    rows = {0: 2, 1: 1, 2: 0}
    for t in range(3):
        T = inst.per[t]
        for k in range(inst.n_jobs(t)):
            y = rows[t]
            ax.add_patch(Rectangle((k * T, y - 0.3), T, 0.6, fc="#e8eef7", ec="#3b5998", lw=1.2))
            ax.text(k * T + T / 2, y, f"{NAMES[t]}{k}", ha="center", va="center", fontsize=11)
    for e, (p, c) in enumerate(inst.edges):
        for l, (lo, hi) in enumerate(win[e]):
            y = rows[c]
            Tp, Tc = inst.per[p], inst.per[c]
            x0, x1 = lo * Tp, (hi + 1) * Tp
            xc = l * Tc + Tc / 2
            ax.annotate("", xy=(x0, rows[p] - 0.38), xytext=(xc, y + 0.38),
                        arrowprops=dict(arrowstyle="->", color="#c0392b", lw=1.0, alpha=0.8,
                                        connectionstyle="arc3,rad=0.15"))
            ax.annotate("", xy=(x1 - Tp / 2, rows[p] - 0.38), xytext=(xc, y + 0.38),
                        arrowprops=dict(arrowstyle="->", color="#c0392b", lw=1.0, alpha=0.8,
                                        connectionstyle="arc3,rad=-0.15"))
            ax.text(xc, y + 0.42, f"{NAMES[c]}{l} 可读 {NAMES[p]}{lo}..{NAMES[p]}{hi}",
                    ha="center", va="bottom", fontsize=8.5, color="#c0392b")
    ax.set_xlim(-0.5, 20.5)
    ax.set_ylim(-0.7, 2.9)
    ax.set_yticks([2, 1, 0])
    ax.set_yticklabels(["A  周期 5", "B  周期 10", "C  周期 20"])
    ax.set_xticks(range(0, 21, 5))
    ax.set_xlabel("时间  (每个方框 = 一个 job 的 [release, deadline]，WCET = 1)")
    ax.set_title("例子：A→B→C，hyperperiod 20，L = 18。C0 的 deadline 20，阈值 θ = floor((20−18)/5)+1 = 1：source 必须是 A1 或更新",
                 fontsize=9.5)
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "fig_antichain_timeline.png", dpi=170)
    plt.close(fig)


def fig_hasse():
    inst, win = EX, windows_of(EX)
    thr = thresholds(inst)
    seqs = [list(edge_sequences(w)) for w in win]
    nodes = [tuple(map(tuple, c)) for c in itertools.product(*seqs)]

    def cert(g):
        F = compose_sources(inst, [list(r) for r in g])
        return all(F[0][(2, m)] >= th for m, th in thr[0].items())
    C = {g: cert(g) for g in nodes}
    certified = [g for g in nodes if C[g]]
    minimal = {g for g in certified if not any(h != g and leq(h, g) for h in certified)}
    covers = []
    for g in nodes:
        for h in nodes:
            if g != h and leq(g, h) and not any(k != g and k != h and leq(g, k) and leq(k, h) for k in nodes):
                covers.append((g, h))
    rank = {g: sum(x for r in g for x in r) for g in nodes}
    by_rank = defaultdict(list)
    for g in nodes:
        by_rank[rank[g]].append(g)
    pos = {}
    for r, gs in by_rank.items():
        gs.sort()
        for i, g in enumerate(gs):
            pos[g] = ((i - (len(gs) - 1) / 2) * 2.2, r)
    fig, ax = plt.subplots(figsize=(10, 6.2))
    for g, h in covers:
        (x0, y0), (x1, y1) = pos[g], pos[h]
        ax.plot([x0, x1], [y0, y1], color="#999999", lw=0.9, zorder=1)
    for g in nodes:
        x, y = pos[g]
        fc = "#c8e6c9" if C[g] else "#eeeeee"
        ec = "#c0392b" if g in minimal else ("#2e7d32" if C[g] else "#999999")
        lw = 2.6 if g in minimal else 1.2
        ax.add_patch(Rectangle((x - 0.95, y - 0.28), 1.9, 0.56, fc=fc, ec=ec, lw=lw, zorder=2))
        (b0, b1), (c0,) = g
        ax.text(x, y, f"A{b0} A{b1} B{c0}", ha="center", va="center", fontsize=9, zorder=3)
    ax.set_xlim(-8, 8)
    ax.set_ylim(-0.7, 5.8)
    ax.set_yticks(range(0, 6))
    ax.set_ylabel("新鲜度总和  (B0读+B1读+C0读 的下标和)；越往上越新")
    ax.set_xticks([])
    ax.set_title("14 个 gjld 的 Hasse 图（写法 = B0 读谁、B1 读谁、C0 读谁）。线 = 只差一格。\n"
                 "绿 = certified（9 个，向上封闭），灰 = 不 certified，红框 = 极小元（2 个，互不可比 = 反链）",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "fig_antichain_hasse.png", dpi=170)
    plt.close(fig)


def fig_dag():
    # A(5) -> B(10) -> C(20) and B -> D(20); chain 1 = A-B-C (L=18), chain 2 = A-B-D (L=13):
    # the two chains SHARE edge A->B, so B's jobs carry the max of both requirements.
    inst = Instance((5, 10, 20, 20), (1, 1, 1, 1), ("c0", "c1", "c2", "c3"), ("S1",) * 4,
                    ((0, 1), (1, 2), (1, 3)), ("q3",) * 3, {}, 5, 2,
                    (((0, 1, 2), 18), ((0, 1, 3), 13)))
    win = windows_of(inst)
    thr = thresholds(inst)
    mins = minimal_certified(inst, win)
    bf = brute_force(inst, win, exact=True)
    names = "ABCD"
    rows = {0: 3, 1: 2, 2: 1, 3: 0}
    colors = {(0, 1): "#8e44ad", (1, 2): "#1f77b4", (1, 3): "#e67e22"}
    fig, axes = plt.subplots(1, len(mins), figsize=(6.2 * len(mins), 5.0), squeeze=False)
    for ax, g in zip(axes[0], mins):
        Th = requirements(inst, g, thr)
        for t in range(4):
            T = inst.per[t]
            for k in range(inst.n_jobs(t)):
                y = rows[t]
                ax.add_patch(Rectangle((k * T, y - 0.3), T, 0.6, fc="#e8eef7", ec="#3b5998", lw=1.1))
                tags = []
                for ci in range(2):
                    v = Th[ci].get((t, k))
                    if v is not None:
                        tags.append(f"链{ci + 1}: source≥A{v}")
                ax.text(k * T + T / 2, y + 0.05, f"{names[t]}{k}", ha="center", va="center", fontsize=9.5)
                if tags:
                    ax.text(k * T + T / 2, y - 0.19, "  ".join(tags), ha="center", va="center", fontsize=6.6,
                            color="#8e44ad")
        for e, (p, c) in enumerate(inst.edges):
            Tp, Tc = inst.per[p], inst.per[c]
            for l, j in enumerate(g[e]):
                if j is None:
                    continue
                ax.annotate("", xy=(j * Tp + Tp / 2, rows[p] - 0.3), xytext=(l * Tc + Tc / 2, rows[c] + 0.3),
                            arrowprops=dict(arrowstyle="->", color=colors[(p, c)], lw=1.2, alpha=0.9))
        ax.set_xlim(-0.5, 20.5)
        ax.set_ylim(-0.6, 3.6)
        ax.set_yticks([3, 2, 1, 0])
        ax.set_yticklabels(["A 周期5", "B 周期10", "C 周期20", "D 周期20"])
        ax.set_xticks(range(0, 21, 5))
        lab = ", ".join(f"{names[c]}{l}←{names[p]}{j}" for e, (p, c) in enumerate(inst.edges)
                        for l, j in enumerate(g[e]))
        ax.set_title(f"极小元：{lab}", fontsize=9.5)
    fig.suptitle("DAG 例子：链1 = A→B→C（L=18，C0 要 source≥A1），链2 = A→B→D（L=13，D0 要 source≥A2），"
                 "两条链共用边 A→B。\n"
                 f"raw {bf['raw']} 个 gjld，certified {bf['n_cert']} 个，极小元 {len(mins)} 个。"
                 "箭头 = 读取；紫字 = 该 job 承担的要求（同一 job 上取最大）", fontsize=9.5)
    fig.tight_layout()
    fig.savefig(OUT / "fig_antichain_dag.png", dpi=170)
    plt.close(fig)
    return inst, mins, bf


if __name__ == "__main__":
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    fig_timeline()
    fig_hasse()
    inst, mins, bf = fig_dag()
    print("dag example: raw", bf["raw"], "cert", bf["n_cert"], "exact", bf["n_cert_exact"],
          "minimal", len(mins), mins)
    print("figures written")
