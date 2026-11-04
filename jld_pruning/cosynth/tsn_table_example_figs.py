"""Figures for TSN_TABLE_EXAMPLE.md (numbers come from tsn_table_example.py, nothing is typed in by hand)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyBboxPatch
from pathlib import Path

import tsn_table_example as E
from tsn_table_example import TASKS, FLOW, HP, hop, job, n_jobs, fname

OUT = Path(__file__).resolve().parent / "figures"
BLUE, ORANGE, GREY, RED, GREEN = "#5b7fa6", "#e67e22", "#8a8a8a", "#c0392b", "#2e7d32"
LBLUE, LGRN, LORG = "#dfe9f5", "#e3f2e3", "#fff3d6"
LINKS = {"L1": "L1  ECU1→SW1", "L2": "L2  ECU2→SW1", "L3": "L3  SW1→SW2", "L4": "L4  SW2→ECU3"}


def col(node):
    return BLUE if node[0] == "f" else ORANGE if node[0] == "g" else GREY


def lanes_compute(tasks):
    return [(f"{TASKS[t]['cu']}  ({TASKS[t]['ecu']})", t, [job(t, k) for k in range(n_jobs(t))]) for t in tasks]


def lanes_link(link):
    out = []
    for fl, e in FLOW.items():
        if link in e["route"]:
            for k in range(n_jobs(e["src"])):
                out.append((LINKS[link], f"{fl}{k}", [hop(fl, k, link)]))
    return out


FULL = lanes_compute(["S", "A", "B"]) + lanes_link("L1") + lanes_link("L2") + lanes_link("L3") + lanes_link("L4") \
    + lanes_compute(["F", "H"])
QUEUE = lanes_link("L3") + lanes_link("L4")


# --------------------------------------------------------------------------------------------------
def draw_windows(ax, lanes, tb, prev=None, title=None, xmax=43.5, mark=()):
    """one lane per row: bar = [earliest start, latest start + length]; label = name [est, lst]."""
    n = len(lanes)
    last_group = None
    for i, (group, sub, nodes) in enumerate(lanes):
        y = n - 1 - i
        if group != last_group:
            ax.plot([-9.5, xmax], [y + 0.5, y + 0.5], color="#bbbbbb", lw=0.8)
            ax.text(-9.3, y + 0.28, group, ha="left", va="top", fontsize=7.6, fontweight="bold")
            last_group = group
        ax.text(-0.4, y, sub, ha="right", va="center", fontsize=8)
        ax.plot([0, HP], [y, y], color="#e3e3e3", lw=0.6, zorder=0)
        for nd in nodes:
            e, l, d = tb.est[nd], tb.lst[nd], tb.dur[nd]
            changed = prev is not None and (prev.est[nd], prev.lst[nd]) != (e, l)
            if changed:
                pe, pl = prev.est[nd], prev.lst[nd]
                ax.add_patch(Rectangle((pe, y - 0.36), pl + d - pe, 0.72, fc="none", ec="#999999", lw=0.9, ls="--", zorder=2))
            hot = changed or nd in mark
            ax.add_patch(Rectangle((e, y - 0.3), l + d - e, 0.6, fc=col(nd), alpha=0.28, ec="none", zorder=3))
            ax.add_patch(Rectangle((e, y - 0.3), l + d - e, 0.6, fc="none", ec=RED if hot else col(nd),
                                   lw=1.8 if hot else 1.0, zorder=4))
            name = nd.split("@")[0]
            txt = f"{name} [{e},{l}]"
            w = l + d - e
            if w >= 6.2:
                ax.text(e + w / 2, y, txt, ha="center", va="center", fontsize=7.2, color=RED if hot else "black", zorder=5)
            else:
                ax.text(l + d + 0.25, y, txt, ha="left", va="center", fontsize=7.2, color=RED if hot else "black", zorder=5)
    for t in range(0, HP + 1, 5):
        ax.plot([t, t], [-0.6, n - 0.5], color="#dddddd", lw=0.6, zorder=0)
        ax.text(t, -0.75, str(t), ha="center", va="top", fontsize=7.5, color="#555555")
    ax.set_xlim(-9.6, xmax)
    ax.set_ylim(-1.3, n - 0.3)
    ax.axis("off")
    if title:
        ax.set_title(title, fontsize=9.6, loc="left")


def draw_pairs(ax, snap, fifo=True, title="Order of the frames in the shared queue (L3 then L4)"):
    """matrix f-frames x g-frames: who is ahead, or open."""
    fs = [("f", k) for k in range(n_jobs("A"))]
    gs = [("g", k) for k in range(n_jobs("B"))]
    new = {(d["first"], d["second"]) for d in snap["log"]}
    ax.set_xlim(-1.0, len(gs))
    ax.set_ylim(-0.4, len(fs) + 0.75)
    for j, g in enumerate(gs):
        ax.text(j + 0.5, len(fs) + 0.12, fname(g), ha="center", va="bottom", fontsize=9, color=ORANGE, fontweight="bold")
    for i, f in enumerate(fs):
        y = len(fs) - 1 - i
        ax.text(-0.1, y + 0.5, fname(f), ha="right", va="center", fontsize=9, color=BLUE, fontweight="bold")
        for j, g in enumerate(gs):
            key = (f, g, ("L3", "L4"))
            d = snap["decided"].get(key)
            if d is None:
                fc, ec, lw, txt, tc = "#f0f0f0", "#aaaaaa", 1.0, "open\n(both orders\npossible)", "#666666"
            else:
                is_new = (d["first"], d["second"]) in new
                fc, ec, lw = LGRN, (RED if is_new else GREEN), (2.4 if is_new else 1.0)
                txt = f"{fname(d['first'])} first\n(other order\nfails on {d['port']})"
                tc = RED if is_new else "black"
            ax.add_patch(Rectangle((j + 0.04, y + 0.05), 0.92, 0.9, fc=fc, ec=ec, lw=lw))
            ax.text(j + 0.5, y + 0.5, txt, ha="center", va="center", fontsize=6.7, color=tc, linespacing=1.2)
    ax.axis("off")
    ax.set_title(title, fontsize=9.2)


def fig_queue(snap, prev, name, title):
    fig = plt.figure(figsize=(16.5, 6.4))
    gs = fig.add_gridspec(1, 2, width_ratios=[2.5, 1.0], wspace=0.04)
    ax = fig.add_subplot(gs[0, 0])
    draw_windows(ax, QUEUE, snap["tb"], prev["tb"] if prev else None, title)
    ax2 = fig.add_subplot(gs[0, 1])
    draw_pairs(ax2, snap)
    fig.savefig(OUT / name, dpi=160, bbox_inches="tight")
    plt.close(fig)


def fig_full(tb, prev, name, title, mark=()):
    fig, ax = plt.subplots(figsize=(15.5, 9.6))
    draw_windows(ax, FULL, tb, prev, title, mark=mark)
    fig.savefig(OUT / name, dpi=160, bbox_inches="tight")
    plt.close(fig)


# --------------------------------------------------------------------------------------------------
def fig_system():
    def box(ax, x, y, w, h, text, fc="white", fs=9, ec="black", lw=1.2):
        ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                    fc=fc, ec=ec, lw=lw, zorder=2))
        ax.text(x, y, text, ha="center", va="center", fontsize=fs, zorder=3, linespacing=1.3)

    def arrow(ax, x0, y0, x1, y1, text=None, col="black", lw=1.5, ty=0.28, fs=8.3, tx=0.0):
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=lw, color=col), zorder=1)
        if text:
            ax.text((x0 + x1) / 2 + tx, (y0 + y1) / 2 + ty, text, ha="center", va="center", fontsize=fs, color=col)

    fig, axes = plt.subplots(2, 1, figsize=(12.5, 8.6), gridspec_kw=dict(height_ratios=[1.0, 0.95]))
    for ax in axes:
        ax.set_xlim(0, 13)
        ax.axis("off")
    # ---- platform
    ax = axes[0]
    ax.set_ylim(0, 5.2)
    ax.set_title("(a) Platform: three ECUs, two switches.  A FIFO queue sits on each switch egress port (L3 and L4)",
                 fontsize=10.5, loc="left")
    box(ax, 1.6, 4.0, 2.4, 1.3, "ECU1\n\n", fc=LBLUE)
    box(ax, 1.6, 3.8, 1.6, 0.5, "CU1:  S, A", fs=8.5)
    box(ax, 1.6, 1.2, 2.4, 1.3, "ECU2\n\n", fc=LBLUE)
    box(ax, 1.6, 1.0, 1.6, 0.5, "CU2:  B", fs=8.5)
    box(ax, 5.3, 2.6, 1.5, 0.9, "SW1", fc=LBLUE)
    box(ax, 8.3, 2.6, 1.5, 0.9, "SW2", fc=LBLUE)
    box(ax, 11.4, 2.6, 2.4, 2.1, "", fc=LBLUE)
    ax.text(11.4, 3.38, "ECU3", ha="center", va="center", fontsize=9, zorder=3)
    box(ax, 11.4, 2.75, 1.6, 0.45, "CU3:  F", fs=8.5)
    box(ax, 11.4, 2.1, 1.6, 0.45, "CU4:  H", fs=8.5)
    arrow(ax, 2.8, 3.8, 4.6, 2.9, "L1", ty=0.3)
    arrow(ax, 2.8, 1.4, 4.6, 2.3, "L2", ty=-0.3)
    arrow(ax, 6.05, 2.6, 7.55, 2.6, "L3  (queue at SW1)", ty=0.52, col=RED)
    arrow(ax, 9.05, 2.6, 10.2, 2.6, "L4  (queue at SW2)", ty=0.52, col=RED)
    ax.plot([2.8, 4.55, 6.0, 7.5, 9.0, 10.2], [4.05, 3.15, 2.8, 2.8, 2.8, 2.8], color=BLUE, lw=2.2, alpha=0.6, zorder=1.5)
    ax.plot([2.8, 4.55, 6.0, 7.5, 9.0, 10.2], [1.15, 2.05, 2.4, 2.4, 2.4, 2.4], color=ORANGE, lw=2.2, alpha=0.7, zorder=1.5)
    ax.text(3.3, 4.45, "flow f: frames of A, 3 ms each", color=BLUE, fontsize=8.6)
    ax.text(3.3, 0.75, "flow g: frames of B, 1 ms each", color=ORANGE, fontsize=8.6)
    ax.text(7.7, 1.55, "f and g come from different ECUs, meet at SW1,\nand share L3 and L4 in the same queue (same PCP)",
            ha="center", va="center", fontsize=8.8, color=RED)
    # ---- application
    ax = axes[1]
    ax.set_ylim(0, 4.6)
    ax.set_title("(b) Application: two chains, periods 10 and 20, hyperperiod 40", fontsize=10.5, loc="left")
    box(ax, 1.5, 3.3, 2.1, 0.95, "S   T = 10, C = 2\non CU1", fc=LGRN)
    box(ax, 5.2, 3.3, 2.1, 0.95, "A   T = 20, C = 4\non CU1", fc=LGRN)
    box(ax, 11.2, 3.3, 2.1, 0.95, "F   T = 20, C = 3\non CU3", fc=LGRN)
    arrow(ax, 2.55, 3.3, 4.15, 3.3, "local\n(same ECU)", ty=0.42)
    arrow(ax, 6.25, 3.3, 10.15, 3.3, "remote: frame f (3 ms) over L1, L3, L4", ty=0.3, col=BLUE)
    box(ax, 5.2, 1.4, 2.1, 0.95, "B   T = 10, C = 1\non CU2", fc=LGRN)
    box(ax, 11.2, 1.4, 2.1, 0.95, "H   T = 10, C = 5\non CU4", fc=LGRN)
    arrow(ax, 6.25, 1.4, 10.15, 1.4, "remote: frame g (1 ms) over L2, L3, L4", ty=0.3, col=ORANGE)
    ax.text(6.5, 2.35, "chain 1:  S → A → F,  latency bound 25          chain 2:  B → H,  latency bound 25",
            ha="center", va="center", fontsize=9.2)
    ax.text(6.5, 0.35, "Every producer job sends one frame.  Jobs per hyperperiod:  S 4,  A 2,  B 4,  F 2,  H 4;   frames: f0 f1, g0 g1 g2 g3.",
            ha="center", va="center", fontsize=8.8, color="#333333")
    fig.tight_layout()
    fig.savefig(OUT / "tsn_ex_system.png", dpi=170, bbox_inches="tight")
    plt.close(fig)


# --------------------------------------------------------------------------------------------------
def attempt(ready3, due, length, order3, order4):
    """two frames on L3 then L4, earliest placement for the given order on each link."""
    s3, e3 = {}, {}
    t = None
    for x in order3:
        s3[x] = ready3[x] if t is None else max(ready3[x], t)
        e3[x] = s3[x] + length[x]
        t = e3[x]
    s4, e4 = {}, {}
    t = None
    for x in order4:
        s4[x] = e3[x] if t is None else max(e3[x], t)
        e4[x] = s4[x] + length[x]
        t = e4[x]
    return s3, e3, s4, e4, {x: e4[x] <= due[x] for x in ready3}


def fig_attempts(name, frames_, ready3, due, variants, suptitle, xlim):
    length = {x: FLOW[x[0]]["length"] for x in frames_}
    fig, axes = plt.subplots(1, len(variants), figsize=(5.6 * len(variants), 3.5))
    for ax, (title, o3, o4, kind) in zip(axes, variants):
        s3, e3, s4, e4, ok = attempt(ready3, due, length, o3, o4)
        for y, lab in ((2, "L3  SW1→SW2"), (1, "L4  SW2→ECU3")):
            ax.plot([xlim[0], xlim[1]], [y, y], color="#cccccc", lw=0.8)
            ax.text(xlim[0] - 0.2, y, lab, ha="right", va="center", fontsize=8.2)
        for idx, x in enumerate(sorted(frames_, key=lambda z: due[z])):
            c = BLUE if x[0] == "f" else ORANGE
            ax.add_patch(Rectangle((s3[x], 2 - 0.28), length[x], 0.56, fc=c, ec="black", lw=0.8, zorder=3))
            ax.text(s3[x] + length[x] / 2, 2, fname(x), ha="center", va="center", fontsize=8.5, zorder=4)
            ax.add_patch(Rectangle((s4[x], 1 - 0.28), length[x], 0.56, fc=c, ec="black", lw=0.8, zorder=3))
            ax.text(s4[x] + length[x] / 2, 1, fname(x), ha="center", va="center", fontsize=8.5, zorder=4)
            ax.plot([due[x], due[x]], [0.45, 1.45], color=c, lw=1.3, ls=":")
            ax.text(due[x] + (-0.15 if idx == 0 else 0.15), 0.42, f"{fname(x)} by {due[x]}",
                    ha="right" if idx == 0 else "left", va="top", fontsize=7.8, color=c, fontweight="bold")
            ax.annotate("", xy=(ready3[x], 2.3), xytext=(ready3[x], 2.75), arrowprops=dict(arrowstyle="->", lw=1.0, color=c))
            ax.text(ready3[x], 2.8, f"{fname(x)} at SW1\nfrom {ready3[x]}", ha="center", va="bottom", fontsize=7.2, color=c)
        lines = [f"{fname(x)} arrives {e4[x]}  " + ("✓" if ok[x] else f"✗  (> {due[x]})") for x in frames_]
        good = all(ok.values())
        ax.text((xlim[0] + xlim[1]) / 2, -0.95, "\n".join(lines), ha="center", va="top", fontsize=8.6,
                color=GREEN if good else RED, fontweight="bold")
        for t in range(xlim[0], xlim[1] + 1):
            ax.text(t, -0.18, str(t), ha="center", va="top", fontsize=6.6, color="#777777") if t % 2 == 0 else None
            ax.plot([t, t], [0.1, 2.4], color="#eeeeee", lw=0.5, zorder=0)
        ax.set_xlim(xlim[0] - 3.4, xlim[1] + 0.6)
        ax.set_ylim(-2.0, 3.55)
        ax.axis("off")
        ax.set_title(title, fontsize=9.2, color=("black" if kind == "tsn" else "#555555"), loc="left")
    fig.suptitle(suptitle, fontsize=10, y=1.02)
    fig.savefig(OUT / name, dpi=170, bbox_inches="tight")
    plt.close(fig)


# --------------------------------------------------------------------------------------------------
def fig_schedule(res, name, title, note=None):
    sch, chk = res["sched"], res["check"]
    s = sch.est
    end = lambda n: s[n] + sch.dur[n]
    rows = ["CU1  (ECU1)", "CU2  (ECU2)", LINKS["L1"], LINKS["L2"], "queue at SW1", LINKS["L3"], "queue at SW2",
            LINKS["L4"], "CU3  (ECU3)", "CU4  (ECU3)"]
    Y = {r: len(rows) - 1 - i for i, r in enumerate(rows)}
    fig, ax = plt.subplots(figsize=(16, 7.4))
    for r in rows:
        ax.plot([0, HP], [Y[r], Y[r]], color="#d5d5d5", lw=0.7, zorder=0)
        ax.text(-0.5, Y[r], r, ha="right", va="center", fontsize=8.5)
    for t in range(0, HP + 1):
        ax.plot([t, t], [-0.5, len(rows) - 0.4], color="#f0f0f0" if t % 5 else "#d8d8d8", lw=0.5, zorder=0)
        if t % 5 == 0:
            ax.text(t, -0.65, str(t), ha="center", va="top", fontsize=7.5, color="#555555")
    cu_row = {"CU1": rows[0], "CU2": rows[1], "CU3": rows[8], "CU4": rows[9]}
    for t, p in TASKS.items():
        for k in range(n_jobs(t)):
            n = job(t, k)
            y = Y[cu_row[p["cu"]]]
            ax.add_patch(Rectangle((s[n], y - 0.3), sch.dur[n], 0.6, fc="white", ec="black", lw=1.1, zorder=3))
            ax.text(s[n] + sch.dur[n] / 2, y, n, ha="center", va="center", fontsize=7.6, zorder=4)
    over = {(p, a) for p, a, b in chk["overtakes"]}
    for fl, k in E.frames():
        c = BLUE if fl == "f" else ORANGE
        r = FLOW[fl]["route"]
        for i, link in enumerate(r):
            n = hop(fl, k, link)
            y = Y[LINKS[link]]
            if link in E.SWITCH_PORTS:                                        # gate open while the frame is sent
                ax.add_patch(Rectangle((s[n], y - 0.42), sch.dur[n], 0.84, fc=LBLUE, ec="none", zorder=1))
            hot = (link, f"{fl}{k}") in over
            ax.add_patch(Rectangle((s[n], y - 0.3), sch.dur[n], 0.6, fc=c, ec=RED if hot else "black",
                                   lw=2.2 if hot else 0.8, zorder=3))
            ax.text(s[n] + sch.dur[n] / 2, y, f"{fl}{k}", ha="center", va="center", fontsize=7.4, zorder=4)
            if i == 0:
                ax.text(s[n], y + 0.36, f"offset {s[n]}", ha="left", va="bottom", fontsize=6.8, color=c)
            else:                                                             # time spent in the queue of this port
                arr = chk["arrival"][(fl, k, link)]
                qy = Y["queue at SW1" if link == "L3" else "queue at SW2"]
                if s[n] > arr:
                    ax.add_patch(Rectangle((arr, qy - 0.22), s[n] - arr, 0.44, fc="white", ec=c, lw=1.1, hatch="////", zorder=3))
                    ax.text((arr + s[n]) / 2, qy + 0.3, f"{fl}{k} waits", ha="center", va="bottom", fontsize=6.6, color=c)
                else:
                    ax.plot([arr, arr], [qy - 0.22, qy + 0.22], color=c, lw=2.0, zorder=3)
    for src, k, dst, l in res["jlds"]:                                        # realized dependencies
        e = E.edge_of(src, dst)
        if e["kind"] == "local":
            x0, y0 = s[job(src, k)] + sch.dur[job(src, k)] / 2, Y[cu_row[TASKS[src]["cu"]]] + 0.3
            x1 = s[job(dst, l)] + sch.dur[job(dst, l)] / 2
            ax.annotate("", xy=(x1, y0), xytext=(x0, y0),
                        arrowprops=dict(arrowstyle="->", lw=1.3, color=RED, connectionstyle="arc3,rad=-0.6"))
            ax.text((x0 + x1) / 2, y0 + 0.45, f"({src}{k},{dst}{l})", fontsize=7, color=RED, ha="center")
        else:
            x0 = chk["arrival"][(e["flow"], k, "dst")]
            y0 = Y[LINKS[e["route"][-1]]] - 0.3
            y1 = Y[cu_row[TASKS[dst]["cu"]]] + 0.3
            ax.annotate("", xy=(s[job(dst, l)], y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=1.3, color=RED))
            ax.text((x0 + s[job(dst, l)]) / 2 + 0.2, (y0 + y1) / 2, f"({src}{k},{dst}{l})", fontsize=7, color=RED, ha="left")
    ax.set_xlim(-6.6, HP + 0.8)
    ax.set_ylim(-1.9 if note else -1.1, len(rows) + 0.2)
    ax.axis("off")
    ax.set_title(title, fontsize=10, loc="left")
    if note:
        ax.text(HP / 2 - 3, -1.15, note, ha="center", va="top", fontsize=8.6, color="#333333")
    fig.savefig(OUT / name, dpi=160, bbox_inches="tight")
    plt.close(fig)


# --------------------------------------------------------------------------------------------------
def dump(snaps):
    """text summary of what changed at every step (used to write the document)."""
    prev = None
    for sn in snaps:
        print(f"--- {sn['title']}   JLDs: {['(%s%d,%s%d)' % j for j in sn['jlds']]}")
        tb = sn["tb"]
        if prev is not None:
            for n in tb.est:
                if (prev.est[n], prev.lst[n]) != (tb.est[n], tb.lst[n]):
                    print(f"      {n:8s} [{prev.est[n]:2d},{prev.lst[n]:2d}] -> [{tb.est[n]:2d},{tb.lst[n]:2d}]")
        for d in sn["log"]:
            print(f"      fixed: {fname(d['first'])} ahead of {fname(d['second'])}  (other order fails on {d['port']}: "
                  f"{d.get('est_second')} + {d.get('len_second')} > {d.get('lst_first')})")
        prev = tb


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    fig_system()

    main = E.run(25, fifo=True)
    sn = main["snaps"]
    dump(sn)
    t0 = sn[0]["tb"]
    print("\ninitial table")
    for n in t0.est:
        print(f"   {n:8s} [{t0.est[n]:2d},{t0.lst[n]:2d}] len {t0.dur[n]}")

    fig_full(t0, None, "tsn_ex_table_init.png",
             "Step 1.  The table before any JLD.  One row per compute job and per (frame, link).  "
             "Bar = time the row may occupy;  [a, b] = earliest start, latest start.")
    fig_full(sn[2]["tb"], t0, "tsn_ex_chain1.png",
             "Step 3.  After JLD (A1, F1) and JLD (S2, A1).  Red = rows whose numbers changed (dashed = before).")
    fig_queue(sn[2], None, "tsn_ex_pairs_a.png",
              "Step 4.  The two queue ports after chain 1.  Which pairs of frames (one f, one g) already have a fixed order?")
    fig_queue(sn[3], sn[2], "tsn_ex_pairs_b.png",
              "Step 5.  After JLD (B1, H2): g1 must arrive by 25.  Red = changed rows / newly fixed pairs.")
    fig_queue(sn[4], sn[3], "tsn_ex_pairs_c.png",
              "Step 6.  After JLD (B2, H3): g2 must arrive by 35.  The pair (g2, f1) becomes fixed because of L4.")
    pre = sn[4]["pre"]
    f1, g2, g3 = ("f", 1), ("g", 2), ("g", 3)
    ready = {f1: pre.est[hop("f", 1, "L3")], g2: pre.est[hop("g", 2, "L3")]}
    due = {f1: pre.lst[hop("f", 1, "L4")] + 3, g2: pre.lst[hop("g", 2, "L4")] + 1}
    print("\npair g2/f1: ready", {fname(k): v for k, v in ready.items()}, "due", {fname(k): v for k, v in due.items()})
    fig_attempts("tsn_ex_pair_g2f1.png", [f1, g2], ready, due,
                 [("TSN, f1 ahead of g2 (on both ports)", [f1, g2], [f1, g2], "tsn"),
                  ("TSN, g2 ahead of f1 (on both ports)", [g2, f1], [g2, f1], "tsn"),
                  ("plain network only: f1 first on L3, g2 first on L4", [f1, g2], [g2, f1], "plain")],
                 "The pair (g2, f1) after JLD (B2, H3).  On a FIFO queue the order is the same on L3 and L4.", (20, 38))
    fig_full(main["tb"], t0, "tsn_ex_table_final.png",
             "Step 7.  The table when the construction ends (red = changed since step 1).  "
             "This table + the fixed queue orders go to the scheduler.")
    fig_schedule(main, "tsn_ex_schedule.png",
                 "Step 8.  The schedule: compute start times, frame offsets (first link), per-hop send times; light blue = gate open (GCL).  "
                 "Red arrows = the four JLDs being realized.")
    print("\nmain schedule: ages", main["check"]["ages"], "reads", main["check"]["reads"])

    # ---- what-if: chain B -> H with latency bound 15 -------------------------------------------
    tsn = E.run(15, fifo=True)
    plain = E.run(15, fifo=False)
    tb = tsn["tb"]
    print("\nwhat-if TSN: candidates of H3:", E.candidates(tb, "B", "H", 3), " g3 earliest arrival",
          tb.est[hop("g", 3, "L4")] + 1, " H3 latest start", tb.lst["H3"])
    print("what-if plain: JLDs", plain["jlds"], "ages", plain["check"]["ages"], "overtakes", plain["check"]["overtakes"])
    ready = {f1: tb.est[hop("f", 1, "L3")], g3: 32}
    due = {f1: tb.lst[hop("f", 1, "L4")] + 3, g3: tb.lst["H3"]}
    print("pair g3/f1: ready", {fname(k): v for k, v in ready.items()}, "due", {fname(k): v for k, v in due.items()})
    fig_attempts("tsn_ex_whatif_pair.png", [f1, g3], ready, due,
                 [("TSN, f1 ahead of g3", [f1, g3], [f1, g3], "tsn"),
                  ("TSN, g3 ahead of f1", [g3, f1], [g3, f1], "tsn"),
                  ("plain network: f1 first on L3, g3 first on L4", [f1, g3], [g3, f1], "plain")],
                 "What if chain B→H had latency bound 15?  H3 would then need g3 by 35, while F1 needs f1 by 37.", (26, 40))
    fig_schedule(plain, "tsn_ex_whatif_plain.png",
                 "What-if (bound 15) on a PLAIN network: a schedule exists.  Red-edged frames are sent before a frame that arrived earlier (overtaking).",
                 note="On L4, g3 arrives at SW2 after f1 but is sent first.  A FIFO queue cannot do this, so on TSN this task set has no latency-safe JLD set.")
    print("done")
