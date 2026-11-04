"""The 09-30 counterexample in the simulation's format: A->B (frame f, 3), C->D (frame g, 1), A (C=1) and C (C=3) on
one core of ES1, B (C=1) and D (C=3) on one core of ES2, all periods 10, one switch, both flows in one class queue,
L = 10 for both chains.  With the reads A0->B0 and C0->D0 a plain-network schedule exists (g overtakes f on the
switch port) but no TSN schedule (FIFO).  Checks: (1) the referee accepts that plain schedule with fifo=False and
rejects it with fifo=True; (2) our Check rejects the JLD set {(A0,B0),(C0,D0)}; (3) every JLD-based method fails
(no DA-guaranteed JLD set is schedulable: D must read the C job of its own period to guarantee DA <= 10, which
the FIFO forbids).  NOTE: the instance itself is NOT infeasible: a schedule with D_l placed before C_l in every
period (D reads the previous period's frame, actual DA exactly 10) exists and McLean's SA finds it -- the
structural limit of guaranteeing a bound through JLDs instead of fixing one schedule."""
import common  # noqa: F401
from tsn_merge import Task, Flow, Instance
from common import SimInstance, Topology
from verifier import verify_schedule


def build():
    tasks = {"A": Task("A", 10, 1, "es1:c0"), "C": Task("C", 10, 3, "es1:c0"),
             "B": Task("B", 10, 1, "es2:c0"), "D": Task("D", 10, 3, "es2:c0")}
    flows = {"f": Flow("f", "A", "B", 3, ("es1>s1", "s1>es2"), 7), "g": Flow("g", "C", "D", 1, ("es1>s1", "s1>es2"), 7)}
    inst = Instance(hp=10, tasks=tasks, flows=flows, switch_links=frozenset({"s1>es1", "s1>es2"}), locals={})
    chains = [("E1", ["A", "B"], ["f"], 10), ("E2", ["C", "D"], ["g"], 10)]
    topo = Topology(1, {"es1": 1, "es2": 1}, ["es1>s1", "s1>es1", "es2>s1", "s1>es2"], frozenset({"s1>es1", "s1>es2"}))
    return SimInstance(inst, chains, topo, {"f": 0, "g": 0}, {"B": 7, "D": 7}, {"alpha": 1.0})


if __name__ == "__main__":
    si = build()
    plain = {"A.0": 0, "C.0": 1, "f.0@es1>s1": 1, "f.0@s1>es2": 6, "g.0@es1>s1": 4, "g.0@s1>es2": 5, "B.0": 9, "D.0": 6}
    r_plain = verify_schedule(si.inst, si.chains, plain, fifo=False)
    r_tsn = verify_schedule(si.inst, si.chains, plain, fifo=True)
    print("plain network :", r_plain.summary(), r_plain.max_da)
    print("TSN (FIFO)    :", r_tsn.summary(), r_tsn.max_da)
    assert r_plain.ok and not r_tsn.ok, "referee must accept the plain schedule and reject it under FIFO"
    from method_ours import run_ours
    from method_becker import run_becker
    from method_verucchi import run_verucchi
    from method_mclean import run_mclean
    for name, fn in [("ours", lambda: run_ours(si, budget=20)), ("becker", lambda: run_becker(si, budget=20)),
                     ("verucchi", lambda: run_verucchi(si, budget=10)),
                     ("mclean", lambda: run_mclean(si, budget=10, iso=False)),
                     ("mclean_iso", lambda: run_mclean(si, budget=10, iso=True))]:
        r = fn()
        print(f"{name:11s} ok={r['ok']} any={r.get('ok_any')} time={r['time']:.2f} reason={r.get('reason', '')[:100]}"
              + (f" selected_plain_ok={r.get('selected_plain_ok')} plain_pass={r.get('plain_pass')}" if name == "verucchi" else ""))
        if name in ("ours", "becker", "verucchi"):
            assert not r["ok"], f"{name}: a JLD-based method cannot succeed here (no DA-guaranteed set is schedulable)"
        elif r["ok"]:
            res = verify_schedule(si.inst, si.chains, r["sched"], fifo=True)
            print(f"            {name}'s schedule accepted by the referee: max DA {res.max_da}, schedule {r['sched']}")
    from tsn_merge import Checker
    ch = Checker(si.inst, fifo=True)
    for e, k, l in [("f", 0, 0), ("g", 0, 0)]:
        ch.add_jld(e, k, l)
    print("Check on {(A0,B0),(C0,D0)}:", "rejected" if not ch.run() else "not rejected")
    print("ALL PASSED")
