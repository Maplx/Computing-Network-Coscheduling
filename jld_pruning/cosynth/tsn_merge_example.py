"""Walk-through example: from the latency requirements to the JLDs to a schedule, one step at a time.
Documentation: TSN_QUEUE_CHECK.md.

  python tsn_merge_example.py          prints every step and writes figures/tsn_walk_*.png

Platform   ECU1, ECU2 -- SW1 -- SW2 -- SW3 -- ECU4,   ECU3 on SW2.   Routes are given by hand.
Flows      f: A -> B, frame 3 ms, queue 0, ECU1 > SW1 > SW2 > SW3 > ECU4
           g: C -> D, frame 1 ms, queue 0, ECU2 > SW1 > SW2 > SW3 > ECU4
           h: E -> F, frame 4 ms, queue 1,        ECU3 > SW2 > SW3 > ECU4
Chains     A -> B (L = 30),  E -> F (L = 30),  C -> D (L = 30;  second run: L = 20)
Every task has its own computing unit.  One hyperperiod (20 ms) from t = 0.

Run 1 (L(C->D) = 30): three JLDs are needed, all are accepted, a schedule exists.
Run 2 (L(C->D) = 20): a fourth JLD (C1, D1) is needed; with it the set is not schedulable on TSN
                      (it is on a plain network).
"""
from __future__ import annotations
import itertools
import math
from pathlib import Path

import tsn_merge as M
from tsn_merge import Task, Flow, Instance

OUT = Path(__file__).resolve().parent / "figures"
HP = 20
TASKS = [Task("A", 20, 1, "CU_A"), Task("B", 20, 2, "CU_B"), Task("C", 10, 1, "CU_C"),
         Task("D", 10, 3, "CU_D"), Task("E", 20, 2, "CU_E"), Task("F", 20, 2, "CU_F")]
R_F = ("E1>S1", "S1>S2", "S2>S3", "S3>E4")
R_G = ("E2>S1", "S1>S2", "S2>S3", "S3>E4")
R_H = ("E3>S2", "S2>S3", "S3>E4")
FLOWS = [Flow("f", "A", "B", 3, R_F, 0), Flow("g", "C", "D", 1, R_G, 0), Flow("h", "E", "F", 4, R_H, 1)]
SWITCH_LINKS = ("S1>S2", "S2>S3", "S3>E4")
LINKS = ("E1>S1", "E2>S1", "E3>S2") + SWITCH_LINKS
LINK_NAME = {"E1>S1": "ECU1>SW1", "E2>S1": "ECU2>SW1", "E3>S2": "ECU3>SW2",
             "S1>S2": "SW1>SW2", "S2>S3": "SW2>SW3", "S3>E4": "SW3>ECU4"}
CHAIN_ORDER = ("f", "h", "g")                 # the order in which the chains are handled (does not change the result)
COLOR = {"f": "#3b6fb6", "g": "#e08a1e", "h": "#4a9d5b"}
FLOW_OF = {"A": "f", "B": "f", "C": "g", "D": "g", "E": "h", "F": "h"}
RED = "#c62828"


def instance():
    return Instance(HP, {t.name: t for t in TASKS}, {f.name: f for f in FLOWS}, frozenset(SWITCH_LINKS))


def frame(row):
    return row.split("@")[0].replace(".", "")


def nice(row):
    """'f.0@S1>S2' -> 'f0 on SW1>SW2',  'A.0' -> 'A0'."""
    if "@" in row:
        fr, link = row.split("@")
        return fr.replace(".", "") + " on " + LINK_NAME[link]
    return row.replace(".", "")


def jld_name(inst, j):
    f = inst.flows[j[0]]
    return f"({f.src}{j[1]}, {f.dst}{j[2]})"


def row_order(inst):
    rows = [M.job(t, k) for t in ("A", "C", "E", "B", "D", "F") for k in range(inst.n(t))]
    for link in LINKS:
        for f in FLOWS:
            if link in f.route:
                rows += [M.hop(f.name, k, link) for k in range(inst.nf(f.name))]
    return rows


# --------------------------------------------------------------------------------------------------
# step 2 and 3: Follows, and what the latency bound asks of every consumer job
# --------------------------------------------------------------------------------------------------
def threshold(inst, edge, l, L):
    """smallest producer index whose data keeps the age of consumer job l below L:
    worst age = deadline(consumer job) - release(producer job) < L."""
    f = inst.flows[edge]
    d = (l + 1) * inst.tasks[f.dst].T
    return math.floor((d - L) / inst.tasks[f.src].T) + 1


def needed_jlds(inst, tb0, bounds):
    """for every chain (here: one edge) and every consumer job: the weakest JLD that meets the requirement."""
    out = []
    for edge in CHAIN_ORDER:
        f, prev = inst.flows[edge], None
        for l in range(inst.n(f.dst)):
            th = threshold(inst, edge, l, bounds[edge])
            fol = M.candidates(inst, tb0, edge, l)
            need = max(th, 0)                       # every consumer job reads real data if it can
            ok = [k for k in fol if k >= need]
            rec = dict(edge=edge, l=l, theta=th, need=need, follows=fol, pick=None, note="")
            if not ok:
                rec["note"] = "nothing to read" if th <= 0 else "NO producer job meets the requirement"
            elif prev is not None and prev >= ok[0]:
                rec["note"] = f"already guaranteed by the JLD of {f.dst}{l - 1}"
            else:
                rec["pick"] = (edge, ok[0], l)
                prev = ok[0]
            out.append(rec)
    return out


# --------------------------------------------------------------------------------------------------
# step 4..: add the JLDs one at a time
# --------------------------------------------------------------------------------------------------
def walk(inst, jlds, fifo=True):
    """returns the list of stages: (title, kind, est, lst, events, ok)."""
    stages = []
    c = M.Checker(inst, fifo=fifo, trace=[])
    stages.append(dict(title="table without any JLD", kind="table", est=dict(c.tb.est), lst=dict(c.tb.lst), events=[], ok=True))
    c.trace = tr = []
    ok = c.run()
    stages.append(dict(title="rules on the table without any JLD", kind="rules", est=dict(c.tb.est), lst=dict(c.tb.lst),
                       events=[e[:-2] for e in tr], ok=ok))
    for j in jlds:
        if not ok:
            break
        c.trace = tr = []
        ok = c.add_jld(*j)
        stages.append(dict(title=f"JLD {jld_name(inst, j)}: direct effect", kind="jld", jld=j, est=dict(c.tb.est),
                           lst=dict(c.tb.lst), events=[], ok=ok))
        if not ok:
            break
        c.trace = tr = []
        ok = c.run()
        stages.append(dict(title=f"JLD {jld_name(inst, j)}: after the rules", kind="rules", jld=j, est=dict(c.tb.est),
                           lst=dict(c.tb.lst), events=[e[:-2] for e in tr], ok=ok))
    return stages, c


def arrangements(est, lst, dur, chains, before):
    """every order of the rows of one resource that respects the streams and the known orders; with its first miss."""
    labels = [c for c, ch in enumerate(chains) for _ in ch]
    out = []
    for perm in sorted(set(itertools.permutations(labels))):
        pos, order = [0] * len(chains), []
        for c in perm:
            order.append(chains[c][pos[c]])
            pos[c] += 1
        if any(a in order and b in order and order.index(a) > order.index(b) for a, b in before):
            continue
        t, plan, miss = 0, [], None
        for x in order:
            s = max(est[x], t)
            plan.append((x, s))
            if s > lst[x] and miss is None:
                miss = x
            t = s + dur[x]
        out.append((order, plan, miss))
    return out


# --------------------------------------------------------------------------------------------------
# independent check of a schedule
# --------------------------------------------------------------------------------------------------
def verify(inst, s, jlds, fifo=True):
    dur = {}
    for t in inst.tasks.values():
        for k in range(inst.n(t.name)):
            dur[M.job(t.name, k)] = t.C
            assert k * t.T <= s[M.job(t.name, k)] and s[M.job(t.name, k)] + t.C <= (k + 1) * t.T, (t.name, k)
    arrive = {}
    for f in inst.flows.values():
        for k in range(inst.nf(f.name)):
            prev_end = s[M.job(f.src, k)] + inst.tasks[f.src].C
            for link in f.route:
                x = M.hop(f.name, k, link)
                dur[x] = f.length
                assert s[x] >= prev_end, x                     # after the producer job / the previous hop
                arrive[x] = prev_end                           # when the frame is at the sender of this link
                prev_end = s[x] + f.length
                if k:
                    assert s[x] >= s[M.hop(f.name, k - 1, link)] + f.length, x
            arrive[(f.name, k)] = prev_end                     # at the consumer
            assert prev_end <= inst.hp
    for r, chains in M.resources(inst).items():                # one thing at a time per CU / link
        rows = sorted((x for ch in chains for x in ch), key=lambda x: s[x])
        for a, b in zip(rows, rows[1:]):
            assert s[a] + dur[a] <= s[b], (r, a, b)
    overtakes = []
    for link in inst.switch_links:                             # FIFO inside every queue of every switch port
        for a, b in itertools.combinations([f for f in inst.flows.values() if link in f.route], 2):
            for ka in range(inst.nf(a.name)):
                for kb in range(inst.nf(b.name)):
                    x, y = M.hop(a.name, ka, link), M.hop(b.name, kb, link)
                    if (arrive[x] - arrive[y]) * (s[x] - s[y]) < 0:
                        overtakes.append((LINK_NAME[link], frame(x), frame(y), a.queue == b.queue))
    if fifo:
        assert not any(same for *_, same in overtakes), overtakes
    for name, k, l in jlds:
        assert s[M.job(inst.flows[name].dst, l)] >= arrive[(name, k)], (name, k, l)
    reads = {}
    for f in inst.flows.values():                              # what every consumer job really reads, and its age
        for l in range(inst.n(f.dst)):
            got = [k for k in range(inst.nf(f.name)) if arrive[(f.name, k)] <= s[M.job(f.dst, l)]]
            k = got[-1] if got else None
            age = None if k is None else s[M.job(f.dst, l)] + inst.tasks[f.dst].C - s[M.job(f.src, k)]
            reads[f"{f.dst}{l}"] = (None if k is None else f"{f.src}{k}", age)
    return dict(reads=reads, overtakes=overtakes, arrive=arrive)


# --------------------------------------------------------------------------------------------------
# text output (everything the document quotes)
# --------------------------------------------------------------------------------------------------
def print_table(inst, est, lst, prev=None):
    for x in row_order(inst):
        mark = ""
        if prev is not None and (prev[0][x], prev[1][x]) != (est[x], lst[x]):
            mark = f"   <- was [{prev[0][x]}, {prev[1][x]}]"
        print(f"      {nice(x):<18s} [{est[x]:>2d}, {lst[x]:>2d}]{mark}")


def print_events(events):
    for ev in events:
        if ev[0] == "first":
            print(f"      queue entry: {frame(ev[1])} surely enters the first shared queue before {frame(ev[2])}")
        elif ev[0] == "always":
            print(f"      table of {LINK_NAME.get(ev[1][1], ev[1][1])}: {frame(ev[2])} before {frame(ev[3])} in every arrangement that fits")
        elif ev[0] == "tighten":
            print(f"      table of {LINK_NAME.get(ev[1][1], ev[1][1])}: {nice(ev[2])}  {list(ev[3])} -> {list(ev[4])}")
        elif ev[0] == "order":
            ports = sorted({LINK_NAME[a.split('@')[1]] for a, b, w in ev[3] if "@" in a and a.split("@")[1] in SWITCH_LINKS})
            print(f"         -> {frame(ev[1])} before {frame(ev[2])} on {', '.join(ports)}" + ("" if ev[4] else "   EMPTY ROW"))
        elif ev[0] == "reject":
            print(f"      REJECT: {ev[1:]}")


def run(L_g, verbose=True):
    P = print if verbose else (lambda *a, **k: None)
    inst = instance()
    bounds = {"f": 30, "h": 30, "g": L_g}
    tb0, _ = M.build(inst, [])
    need = needed_jlds(inst, tb0, bounds)
    P(f"\n################ L(A->B) = 30, L(E->F) = 30, L(C->D) = {L_g}")
    P("what every consumer job needs:")
    for r in need:
        f = inst.flows[r["edge"]]
        P(f"   {f.dst}{r['l']}: Follows = {[f'{f.src}{k}' for k in r['follows']]}, threshold {r['theta']}, needs >= {f.src}{r['need']}"
          f"  ->  {'JLD ' + jld_name(inst, r['pick']) if r['pick'] else r['note']}")
    jlds = [r["pick"] for r in need if r["pick"]]
    stages, c = walk(inst, jlds)
    prev = None
    for st in stages:
        P(f"\n== {st['title']}   {'' if st['ok'] else '-> NOT SCHEDULABLE'}")
        print_events(st["events"]) if verbose else None
        if verbose:
            print_table(inst, st["est"], st["lst"], prev)
        prev = (st["est"], st["lst"])
    ok = stages[-1]["ok"]
    res = dict(inst=inst, bounds=bounds, need=need, jlds=jlds, stages=stages, ok=ok)
    res["tsn"], res["plain"] = M.exact(inst, jlds, fifo=True), M.exact(inst, jlds, fifo=False)
    res["pair_rule"] = M.check(inst, jlds, links=False, cus=False, pairs=True)
    P(f"\nexact solver: TSN {res['tsn']}, plain network {res['plain']};  old pair rule: {'not rejected' if res['pair_rule'] else 'rejected'}")
    for fifo, key in ((True, "sched"), (False, "sched_plain")):
        s = M.exact(inst, jlds, fifo=fifo, want_schedule=True, compact=True)
        if isinstance(s, dict):
            res[key], res[key + "_check"] = s, verify(inst, s, jlds, fifo)
            P(f"schedule on {'TSN' if fifo else 'a plain network'}:")
            for x in row_order(inst):
                P(f"      {nice(x):<18s} starts {s[x]}")
            P("   reads and ages:", res[key + "_check"]["reads"])
            P("   overtakes (link, later-arrived frame sent first, ..., same queue):", res[key + "_check"]["overtakes"])
    return res


# --------------------------------------------------------------------------------------------------
# figures
# --------------------------------------------------------------------------------------------------
def figures(loose, tight):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch, Rectangle
    OUT.mkdir(exist_ok=True)
    inst = loose["inst"]
    tb, _ = M.build(inst, [])
    dur = tb.dur

    def color(row):
        return COLOR[row[0]] if "@" in row else COLOR[FLOW_OF[row[0]]]

    # ---- setup ------------------------------------------------------------------------------------
    fig, ax = plt.subplots(figsize=(10.2, 4.3))
    pos = {"ECU1": (0, 2.6), "ECU2": (0, 0.6), "SW1": (2.6, 1.6), "SW2": (5.2, 1.6), "SW3": (7.8, 1.6),
           "ECU4": (10.4, 1.6), "ECU3": (5.2, -0.5)}
    for n, (x, y) in pos.items():
        ax.add_patch(FancyBboxPatch((x - 0.55, y - 0.33), 1.1, 0.66, boxstyle="round,pad=0.03",
                                    fc="#eeeeee" if n.startswith("SW") else "white", ec="black", lw=1.2, zorder=3))
        ax.text(x, y, n, ha="center", va="center", fontsize=9.5, zorder=4)
    paths = {"f": ["ECU1", "SW1", "SW2", "SW3", "ECU4"], "g": ["ECU2", "SW1", "SW2", "SW3", "ECU4"],
             "h": ["ECU3", "SW2", "SW3", "ECU4"]}
    off = {"f": 0.16, "g": 0.0, "h": -0.16}
    for fn, p in paths.items():
        for a, b in zip(p, p[1:]):
            (x0, y0), (x1, y1) = pos[a], pos[b]
            dy = off[fn] if y0 == y1 else 0
            dx = off[fn] if x0 == x1 else 0
            up = 0.36 if (y1 > y0 and x0 == x1) else 0
            ax.annotate("", xy=(x1 - (0.6 if x1 > x0 else 0) + dx, y1 + dy - up),
                        xytext=(x0 + (0.6 if x1 > x0 else 0) + dx, y0 + dy + up),
                        arrowprops=dict(arrowstyle="-|>", color=COLOR[fn], lw=2.2), zorder=2)
    ax.text(0.75, 3.25, "f : A -> B   frame 3 ms   queue 0   period 20", color=COLOR["f"], fontsize=9.3, fontweight="bold")
    ax.text(-0.6, -0.45, "g : C -> D   frame 1 ms   queue 0   period 10", color=COLOR["g"], fontsize=9.3, fontweight="bold")
    ax.text(5.95, -0.6, "h : E -> F   frame 4 ms   queue 1   period 20", color=COLOR["h"], fontsize=9.3, fontweight="bold")
    ax.text(5.2, 2.55, "f and g share one queue on three ports;\nh uses another queue on two of them", ha="center",
            fontsize=8.8, color="#333333")
    ax.text(10.4, 0.75, "B, D, F\n(one CU each)", ha="center", va="top", fontsize=8.5)
    ax.text(-0.75, 2.6, "A", ha="center", va="center", fontsize=9)
    ax.text(-0.75, 0.6, "C", ha="center", va="center", fontsize=9)
    ax.text(5.2, -1.05, "E", ha="center", va="center", fontsize=9)
    ax.set_xlim(-1, 11.6)
    ax.set_ylim(-1.2, 3.7)
    ax.axis("off")
    ax.set_title("Platform and application: three flows, two queues, three shared hops", fontsize=10.5, loc="left")
    fig.savefig(OUT / "tsn_walk_setup.png", dpi=170, bbox_inches="tight")
    plt.close(fig)

    # ---- the table at every stage -------------------------------------------------------------------
    rows = row_order(inst)
    groups = [("compute jobs", [x for x in rows if "@" not in x])] + \
             [(LINK_NAME[link], [x for x in rows if x.endswith("@" + link)]) for link in LINKS]

    def table_fig(st, prev, name, title):
        n = len(rows) + len(groups)
        fig, ax = plt.subplots(figsize=(10.2, 0.27 * n + 0.9))
        y = n
        for gname, grows in groups:
            y -= 1
            ax.text(-5.6, y, gname, ha="left", va="center", fontsize=8.2, fontweight="bold")
            ax.plot([-5.6, HP + 4.6], [y - 0.42, y - 0.42], color="#cccccc", lw=0.6)
            for x in grows:
                y -= 1
                e, l = st["est"][x], st["lst"][x]
                changed = prev is not None and (prev["est"][x], prev["lst"][x]) != (e, l)
                ax.text(-0.3, y, frame(x) if "@" in x else nice(x), ha="right", va="center", fontsize=8.2)
                if changed:
                    pe, pl = prev["est"][x], prev["lst"][x]
                    ax.add_patch(Rectangle((pe, y - 0.3), pl + dur[x] - pe, 0.6, fc="none", ec="#888888", lw=0.8, ls="--", zorder=2))
                if e <= l:
                    ax.add_patch(Rectangle((e, y - 0.3), l + dur[x] - e, 0.6, fc=color(x), ec=RED if changed else "none",
                                           lw=1.4, alpha=0.55, zorder=3))
                txt = f"[{e}, {l}]" + ("  EMPTY" if e > l else "")
                ax.text(HP + 0.5, y, txt, ha="left", va="center", fontsize=8.2, color=RED if (changed or e > l) else "black",
                        fontweight="bold" if (changed or e > l) else "normal")
        for t in range(0, HP + 1, 2):
            ax.plot([t, t], [-0.6, n - 0.5], color="#e6e6e6", lw=0.6, zorder=0)
            ax.text(t, -0.8, str(t), ha="center", va="top", fontsize=7.6, color="#555555")
        ax.set_xlim(-5.8, HP + 4.8)
        ax.set_ylim(-1.4, n - 0.3)
        ax.axis("off")
        ax.set_title(title, fontsize=10.2, loc="left")
        fig.savefig(OUT / name, dpi=160, bbox_inches="tight")
        plt.close(fig)

    st = loose["stages"]
    names = ["tsn_walk_t0.png", "tsn_walk_t1.png", "tsn_walk_t2a.png", "tsn_walk_t2b.png", "tsn_walk_t3a.png",
             "tsn_walk_t3b.png", "tsn_walk_t4a.png", "tsn_walk_t4b.png"]
    titles = ["Step 1: the table without any JLD  (bar = time the row may occupy, [earliest start, latest start])",
              "Step 5: after the two rules, still without any JLD",
              "Step 6: JLD (A0, B0) added", "Step 6: JLD (A0, B0), after the two rules",
              "Step 7: JLD (E0, F0) added", "Step 7: JLD (E0, F0), after the two rules",
              "Step 8: JLD (C0, D0) added", "Step 8: JLD (C0, D0), after the two rules"]
    for i, (s_, nm, tt) in enumerate(zip(st, names, titles)):
        table_fig(s_, st[i - 1] if i else None, nm, tt + ("" if i == 0 else "   (red = changed, dashed = before)"))
    table_fig(tight["stages"][-1], tight["stages"][-2], "tsn_walk_t5.png",
              "Step 10: JLD (C1, D1) added  ->  the row of D1 is empty   (red = changed, dashed = before)")

    # ---- timelines ----------------------------------------------------------------------------------
    def lane(ax, y, label):
        ax.plot([0, HP], [y - 0.36, y - 0.36], color="#bbbbbb", lw=0.8, zorder=1)
        ax.text(-0.3, y, label, ha="right", va="center", fontsize=8.8)

    def bar(ax, y, row, s, bad=False):
        ax.add_patch(Rectangle((s, y - 0.3), dur[row], 0.6, fc=color(row), ec=RED if bad else "black",
                               lw=2.0 if bad else 0.8, alpha=0.92, hatch="//" if bad else None, zorder=3))
        ax.text(s + dur[row] / 2, y, frame(row) if "@" in row else nice(row), ha="center", va="center", fontsize=8.3,
                color="white", fontweight="bold", zorder=4)

    def axis(ax, ymax, ymin=-0.9, xmin=-3.4, xmax=HP + 0.4):
        for t in range(0, HP + 1, 2):
            ax.plot([t, t], [ymin + 0.35, ymax], color="#e6e6e6", lw=0.6, zorder=0)
            ax.text(t, ymin + 0.25, str(t), ha="center", va="top", fontsize=7.6, color="#555555")
        ax.set_xlim(xmin, xmax)
        ax.set_ylim(ymin - 0.2, ymax)
        ax.axis("off")

    # the last hop after (E0, F0): which arrangements of f0, h0, g1 fit
    s7 = st[4]                                   # table right after (E0, F0) was added, before the rules
    last = "S3>E4"
    chains = [[M.hop(f.name, k, last) for k in range(inst.nf(f.name))] for f in FLOWS]
    before = [("f.0@" + last, "g.1@" + last)]
    tries = [t for t in arrangements(s7["est"], s7["lst"], dur, chains, before) if t[0][0] == "g.0@" + last]
    fig, ax = plt.subplots(figsize=(10.2, 1.4 + 1.0 * len(tries)))
    n = len(tries)
    for i, (order, plan, miss) in enumerate(tries):
        y = n - 1 - i
        lane(ax, y, ", ".join(frame(x) for x in order))
        for x, s in plan:
            bar(ax, y, x, s, bad=(x == miss))
        if miss:
            ax.text(HP + 0.3, y, f"{frame(miss)} starts {dict(plan)[miss]},\nmust start by {s7['lst'][miss]}", ha="left",
                    va="center", fontsize=8.3, color=RED)
        else:
            ax.text(HP + 0.3, y, f"fits; g1 starts {dict(plan)['g.1@' + last]}", ha="left", va="center", fontsize=8.3, color="#2e7d32")
    marks = sorted((s7["lst"][x], x) for x in s7["est"] if x.endswith("@" + last) and frame(x) != "g0")
    for i, (t, x) in enumerate(marks):
        top = n - 0.55 + 0.34 * (len(marks) - 1 - i)
        ax.plot([t, t], [-0.42, top], color=COLOR[x[0]], lw=1.1, ls="--", zorder=2)
        ax.text(t + 0.15, top, f"{frame(x)} must start by {t}", ha="left", va="center", fontsize=7.8, color=COLOR[x[0]])
    axis(ax, n + 0.55, xmin=-6.2, xmax=HP + 5.4)
    ax.set_title("Step 7, link SW3>ECU4: f0 is ahead of g1 (same queue); h0 is in the other queue.\n"
                 "In every arrangement that fits, g1 is last and cannot start before 17", fontsize=10.0, loc="left")
    fig.savefig(OUT / "tsn_walk_last_hop.png", dpi=170, bbox_inches="tight")
    plt.close(fig)

    def sched_fig(s, name, title, note=None, only_switch=False):
        lanes = []
        if not only_switch:
            lanes += [(f"CU of {t}", [M.job(t, k) for k in range(inst.n(t))]) for t in ("A", "C", "E")]
        lanes += [(LINK_NAME[link], [x for x in rows if x.endswith("@" + link)]) for link in (SWITCH_LINKS if only_switch else LINKS)]
        if not only_switch:
            lanes += [(f"CU of {t}", [M.job(t, k) for k in range(inst.n(t))]) for t in ("B", "D", "F")]
        n = len(lanes)
        fig, ax = plt.subplots(figsize=(10.2, 0.62 * n + 1.1))
        for i, (lab, rs) in enumerate(lanes):
            y = n - 1 - i
            lane(ax, y, lab)
            for x in rs:
                bar(ax, y, x, s[x])
        if note:
            note(ax, n)
        axis(ax, n - 0.1)
        ax.set_title(title, fontsize=10.3, loc="left")
        fig.savefig(OUT / name, dpi=170, bbox_inches="tight")
        plt.close(fig)

    sched_fig(loose["sched"], "tsn_walk_schedule.png",
              "Step 9: a schedule for the three JLDs (A0,B0), (E0,F0), (C0,D0) on TSN")

    def note(ax, n):
        sp = tight["sched_plain"]
        g_last = sp["g.1@S3>E4"]
        ax.annotate("g1 leaves SW3 before f0,\nbut entered SW1 after f0", xy=(g_last + 0.5, 0.32), xytext=(15.2, 1.75),
                    fontsize=8.6, color=RED, va="center", arrowprops=dict(arrowstyle="->", color=RED, lw=1.1))
    sched_fig(tight["sched_plain"], "tsn_walk_plain.png",
              "Step 10: with (C1, D1) a schedule exists on a plain network (any order on every link)", note, only_switch=True)
    print("figures written to", OUT)


if __name__ == "__main__":
    loose = run(30)
    tight = run(20)
    figures(loose, tight)
