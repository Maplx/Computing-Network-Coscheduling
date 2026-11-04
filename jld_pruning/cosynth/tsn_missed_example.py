"""A small example the two rules do not reject although it is not schedulable (TSN_QUEUE_CHECK_MISSED_EXAMPLE.md).

Four frames x, y, z, u, each sent on link L3 and then on link L4.  Plain network: no FIFO queue is involved,
so only "one table per link" is at work.  Every link on its own has orders that fit; no combination fits.

  python tsn_missed_example.py        prints every number used in the write-up
"""
from __future__ import annotations
import itertools

import tsn_merge as M
from tsn_merge import Task, Flow, Instance

HP = 14
#          frame  length  producer C (= earliest start on L3)  consumer C (frame must arrive by HP - C)
FRAMES = [("x", 4, 1, 1),
          ("y", 1, 3, 1),
          ("z", 1, 2, 3),
          ("u", 2, 2, 5)]
F = [f[0] for f in FRAMES]
LEN = {f[0]: f[1] for f in FRAMES}
R3 = {f: M.hop(f, 0, "L3") for f in F}
R4 = {f: M.hop(f, 0, "L4") for f in F}


def instance():
    tasks, flows = {}, {}
    for name, length, cp, ck in FRAMES:
        tasks["P" + name] = Task("P" + name, HP, cp, "CU_P" + name)
        tasks["K" + name] = Task("K" + name, HP, ck, "CU_K" + name)
        flows[name] = Flow(name, "P" + name, "K" + name, length, ("L3", "L4"), 0)
    return Instance(HP, tasks, flows, frozenset())          # no switch link: no FIFO rule anywhere


def fitting(est, lst, rows):
    """all orders of the four frames on one link that fit, with the earliest start of every frame."""
    out = []
    for perm in itertools.permutations(F):
        t, st = 0, {}
        for f in perm:
            s = max(est[rows[f]], t)
            if s > lst[rows[f]]:
                break
            st[f] = s
            t = s + LEN[f]
        else:
            out.append((perm, st))
    return out


def fmt(perm, st):
    return "  ".join(f"{f} {st[f]}-{st[f] + LEN[f]}" for f in perm)


if __name__ == "__main__":
    inst = instance()
    jl = [(f, 0, 0) for f in F]
    tb0, _ = M.build(inst, jl)
    print("time ranges [earliest start, latest start]")
    for f in F:
        print(f"  {f}: length {LEN[f]},  L3 [{tb0.est[R3[f]]},{tb0.lst[R3[f]]}],  L4 [{tb0.est[R4[f]]},{tb0.lst[R4[f]]}]")

    tr = []
    c = M.Checker(inst, trace=tr)
    for j in jl:
        c.add_jld(*j)
    print("\ntwo rules:", "not rejected" if c.run() else "rejected", "  |  exact solver:",
          "schedulable" if M.exact(inst, jl, fifo=False) else "NOT schedulable")
    for ev in tr:
        if ev[0] in ("always", "tighten"):
            print("   ", ev[:-2])
    tb = c.tb
    fit3, fit4 = fitting(tb.est, tb.lst, R3), fitting(tb.est, tb.lst, R4)
    for link, rows, fit in (("L3", R3, fit3), ("L4", R4, fit4)):
        print(f"\n{link} on its own: " + ", ".join(f"{f} [{tb.est[rows[f]]},{tb.lst[rows[f]]}]" for f in F))
        for p, st in fit:
            print("   ", fmt(p, st))

    print("\nevery L3 order: when the frames reach L4, and how many L4 orders fit then")
    for p, st in fit3:
        est = dict(tb0.est)
        for f in F:
            est[R4[f]] = st[f] + LEN[f]
        print(f"  L3 {fmt(p, st)}:  reach L4 " + ", ".join(f"{f} {st[f] + LEN[f]}" for f in F)
              + f";  L4 orders that fit: {len(fitting(est, tb0.lst, R4))}")

    print("\nevery L4 order: the latest starts it needs on L3, and how many L3 orders fit then")
    for p, st in fit4:
        lst, t = dict(tb0.lst), 10 ** 9
        for f in reversed(p):
            t = min(tb0.lst[R4[f]], t - LEN[f])
            lst[R3[f]] = min(tb0.lst[R3[f]], t - LEN[f])
        print(f"  L4 {' '.join(p)}:  latest start on L3 " + ", ".join(f"{f} {lst[R3[f]]}" for f in F)
              + f";  L3 orders that fit: {len(fitting(tb0.est, lst, R3))}")

    print("\nthe same order on both links, with the times joined")
    for p, st in fit3:
        alone = next((s for q, s in fit4 if q == p), None)
        if alone is None:
            continue
        t, joined = 0, {}
        for f in p:
            joined[f] = max(st[f] + LEN[f], t)
            t = joined[f] + LEN[f]
        late = [f"{f} starts {joined[f]}, latest {tb0.lst[R4[f]]}" for f in p if joined[f] > tb0.lst[R4[f]]]
        print(f"  {' '.join(p)}:  L3 {fmt(p, st)} | L4 alone {fmt(p, alone)} | L4 joined {fmt(p, joined)}  ->  too late: {late}")

    print("\nall combinations of an L3 order and an L4 order:")
    n = 0
    for (p3, _), (p4, _) in itertools.product(fit3, fit4):
        arcs = [(rows[a], rows[b], LEN[a]) for p, rows in ((p3, R3), (p4, R4)) for a, b in zip(p, p[1:])]
        n += tb.trial(arcs) is not None
    print(f"  {len(fit3)} x {len(fit4)} = {len(fit3) * len(fit4)} combinations, {n} fit")

    print("\none level of trying, x and y on L3:")
    for a, b in (("y", "x"), ("x", "y")):
        steps = []
        c1 = c.copy(trace=steps)
        ok = c1._impose(R3[a], R3[b]) and c1._run()
        print(f"  assume {a} before {b} on L3, then the two rules: {'not rejected' if ok else 'rejected'}")
        for ev in steps:
            if ev[0] in ("always", "tighten", "reject"):
                print("     ", ev[:-2])
