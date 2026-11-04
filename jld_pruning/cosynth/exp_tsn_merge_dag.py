"""How much does the check catch on bigger applications: chains of several tasks and layered DAGs?

Same network and referee as exp_tsn_merge.py.  What changes is the application: a task can have several
incoming and outgoing edges, an edge between two tasks on the same ECU is local (no frame), every other
edge is a flow.

Two profiles:
  shared   one computing unit per ECU (tasks compete for the CU), frame lengths 1..3
  own      every task has its own computing unit (only the network is contended), frame lengths 1..6
Four ways of drawing a JLD set.  "share" = share of the (edge, consumer job) pairs that get a JLD at all;
the producer job is drawn among those the consumer job can wait for:
  full tight   share 1.0,  60% the freshest, else any
  full loose   share 1.0,  70% the oldest, else any
  half         share 0.5,  40% the freshest, else any
  sparse       share 0.25, 60% the freshest, else any
A platform is kept only if it is schedulable without any JLD.

  python exp_tsn_merge_dag.py pilot                 a few instances per configuration: sizes and timing
  python exp_tsn_merge_dag.py run [N] [M] [procs]   N platforms per configuration and profile, M JLD sets per way
                                                    of drawing; every finished platform is appended to
                                                    figures/exp_tsn_merge_dag.jsonl, a rerun skips what is there
  python exp_tsn_merge_dag.py report                tables from whatever is in the .jsonl file so far

Checks compared:
  two      the two rules of tsn_merge.Checker (per link / per CU interleavings + FIFO along shared paths)
  two+in   + same incoming link: two same-queue frames that reach the switch over the same link are queued
           in the order in which that link sends them (both directions)
  try1     one level of trying, run only on the sets two+in misses: assume one order of one undecided
           pair, apply the rules, reject if both orders fail
"""
from __future__ import annotations
import json
import random
import sys
import time

import tsn_merge as M
from tsn_merge import Task, Flow, Instance, hop
from exp_tsn_merge import ROUTES, HP, OUT

ECUS = ["E1", "E2", "E3", "E4"]
TL_EXACT = 30.0          # referee time limit per call
TL_TRY = 60.0            # budget of the one-level trying per missed set
JSONL = OUT / "exp_tsn_merge_dag.jsonl"
MODES = {"full tight": (1.0, 0.6, 0.0), "full loose": (1.0, 0.0, 0.7),      # (share, P freshest, P oldest), else any
         "half": (0.5, 0.4, 0.0), "sparse": (0.25, 0.6, 0.0)}


def pick(rng, n, mode):
    """index into a list of n candidates ordered from oldest to freshest, or None: no JLD for this consumer job."""
    share, p_fresh, p_old = MODES[mode]
    if rng.random() >= share:
        return None
    r = rng.random()
    return n - 1 if r < p_fresh else 0 if r < p_fresh + p_old else rng.randrange(n)

CONFIGS = [
    ("chains 2x4", ("chains", 2, 4)),
    ("chains 3x5", ("chains", 3, 5)),
    ("chains 3x8", ("chains", 3, 8)),
    ("chains 4x8", ("chains", 4, 8)),
    ("dag 3-4-3", ("dag", (3, 4, 3))),
    ("dag 3-4-4-3", ("dag", (3, 4, 4, 3))),
    ("dag 4-5-5-4", ("dag", (4, 5, 5, 4))),
    ("dag 4-6-6-6-4", ("dag", (4, 6, 6, 6, 4))),
    ("dag 5-7-7-7-5", ("dag", (5, 7, 7, 7, 5))),
    ("dag 6-8-8-8-6", ("dag", (6, 8, 8, 8, 6))),
]


# --------------------------------------------------------------------------------------------------
# two rules + same incoming link
# --------------------------------------------------------------------------------------------------
class CheckerIn(M.Checker):
    def copy(self, trace=None):
        c = super().copy(trace)
        c.__class__ = type(self)
        return c

    def _run(self):
        inst, tb, decided = self.inst, self.tb, self.decided

        def first(a, b):          # a is certainly sent before b on their common link
            return (a, b) in decided or tb.est[b] + tb.dur[b] > tb.lst[a]

        while True:
            if not super()._run():
                return False
            changed = False
            for f, g, sh, pf, pg in self.cpl:
                if pf != pg:
                    continue
                for kf in range(inst.nf(f.name)):
                    for kg in range(inst.nf(g.name)):
                        xin, yin = hop(f.name, kf, pf), hop(g.name, kg, pg)
                        xq, yq = hop(f.name, kf, sh[0]), hop(g.name, kg, sh[0])
                        for ain, bin_, aq, bq in ((xin, yin, xq, yq), (yin, xin, yq, xq)):
                            if first(ain, bin_) and (aq, bq) not in decided:        # incoming link -> queue
                                if not self._impose(aq, bq):
                                    return False
                                changed = True
                            if (aq, bq) in decided and (ain, bin_) not in decided:  # queue -> incoming link
                                if not self._impose(ain, bin_):
                                    return False
                                changed = True
            if not changed:
                return True


def run_check(cls, inst, jl, stats=None):
    c = cls(inst, stats=stats)
    for j in jl:
        if not c.add_jld(*j):
            return False, c
    return c.run(), c


def try_one(c, budget=TL_TRY):
    """one level of trying on a checker that did not reject.  'reject' / 'no' / 'timeout', pairs tried."""
    tb, t0, n = c.tb, time.time(), 0
    for r, chains in c.res.items():
        for i, cha in enumerate(chains):
            for chb in chains[i + 1:]:
                for a in cha:
                    for b in chb:
                        if (a, b) in c.decided or (b, a) in c.decided:
                            continue
                        if not (tb.est[a] < tb.lst[b] + tb.dur[b] and tb.est[b] < tb.lst[a] + tb.dur[a]):
                            continue
                        if time.time() - t0 > budget:
                            return "timeout", n
                        n += 1
                        c1 = c.copy()
                        if c1._impose(a, b) and c1._run():
                            continue
                        c2 = c.copy()
                        if not (c2._impose(b, a) and c2._run()):
                            return "reject", n
    return "no", n


# --------------------------------------------------------------------------------------------------
# applications
# --------------------------------------------------------------------------------------------------
def chain_edges(nchains, ntasks):
    names = [[f"c{c}t{i}" for i in range(ntasks)] for c in range(nchains)]
    return [t for ch in names for t in ch], [(ch[i], ch[i + 1]) for ch in names for i in range(ntasks - 1)]


def dag_edges(rng, widths):
    layers = [[f"l{i}t{j}" for j in range(w)] for i, w in enumerate(widths)]
    edges = set()
    for up, down in zip(layers, layers[1:]):
        for v in down:
            for u in rng.sample(up, min(len(up), rng.choice([1, 1, 2]))):
                edges.add((u, v))
        for u in up:
            if not any(e[0] == u for e in edges):
                edges.add((u, rng.choice(down)))
    return [t for lay in layers for t in lay], sorted(edges)


def make_instance(rng, spec, profile, nq=2):
    own = profile == "own"
    for _ in range(400):
        names, edges = chain_edges(spec[1], spec[2]) if spec[0] == "chains" else dag_edges(rng, spec[1])
        ecu = {t: rng.choice(ECUS) for t in names}
        tasks = {t: Task(t, rng.choice([10, 20, 30, 60]), rng.choice([1, 1, 2]), "CU_" + (t if own else ecu[t])) for t in names}
        flows, local = {}, {}
        for i, (u, v) in enumerate(edges):
            if ecu[u] == ecu[v]:
                local[f"e{i}"] = (u, v)
            else:
                length = rng.choice([1, 1, 2, 4, 6] if own else [1, 1, 2, 3])
                flows[f"e{i}"] = Flow(f"e{i}", u, v, length, ROUTES[(ecu[u], ecu[v])], rng.randrange(nq))
        util = {}
        for t in tasks.values():
            util[t.cu] = util.get(t.cu, 0) + t.C / t.T
        for f in flows.values():
            for link in f.route:
                util[link] = util.get(link, 0) + f.length / tasks[f.src].T
        if flows and max(util.values()) <= (0.85 if own else 0.8):
            sw = frozenset(l for f in flows.values() for l in f.route if l.startswith("S"))
            return Instance(HP, tasks, flows, sw, local)
    return None


def edge_dst(inst, name):
    return inst.flows[name].dst if name in inst.flows else inst.locals[name][1]


def sample_independent(rng, inst, tb0, mode):
    """every edge on its own: for every consumer job one producer job from its Follows list (as in exp_tsn_merge)."""
    out = []
    for name in list(inst.flows) + list(inst.locals):
        prev = 0
        for l in range(inst.n(edge_dst(inst, name))):
            cand = [k for k in M.candidates(inst, tb0, name, l) if k >= prev]
            if not cand:
                continue
            i = pick(rng, len(cand), mode)
            if i is not None:
                out.append((name, cand[i], l))
                prev = cand[i]
    return out


def sample_jlds(rng, inst, mode):
    """one JLD at a time, edges in topological order.  The producer job is drawn among those the consumer job
    can still wait for on the table as it is now; if adding it empties a range (pushing the times alone, no
    rule), the next older one is taken.  So every set drawn here passes the table without any rule."""
    tb, _ = M.build(inst, [])
    order = {t: i for i, t in enumerate(inst.tasks)}
    out = []
    for name in sorted(list(inst.flows) + list(inst.locals), key=lambda e: order[edge_dst(inst, e)]):
        prev = 0
        for l in range(inst.n(edge_dst(inst, name))):
            cand = [k for k in M.candidates(inst, tb, name, l) if k >= prev]
            if not cand:
                continue
            i = pick(rng, len(cand), mode)
            while i is not None and i >= 0:
                arc = M.jld_arc(inst, name, cand[i], l)
                if tb.trial([arc]) is not None:
                    tb.commit([arc])
                    out.append((name, cand[i], l))
                    prev = cand[i]
                    break
                i -= 1
    return out


# --------------------------------------------------------------------------------------------------
def work(args):
    title, spec, profile, seed, msets = args
    rng = random.Random(seed)
    inst = make_instance(rng, spec, profile)
    if inst is None:
        return []
    tb0, ok = M.build(inst, [])
    if not ok:
        return []
    if M.exact(inst, [], fifo=True, time_limit=TL_EXACT) is not True:     # the platform must work without any JLD
        return [dict(title=title, profile=profile, seed=seed, dropped=True)]
    rows = []
    for mode in MODES:
        for i in range(msets):
            ind_dead = M.build(inst, sample_independent(rng, inst, tb0, mode))[1] is False
            jl = sample_jlds(rng, inst, mode)
            rec = dict(title=title, profile=profile, seed=seed, mode=mode, i=i, tasks=len(inst.tasks), flows=len(inst.flows),
                       locals=len(inst.locals), rows=len(tb0.est), njld=len(jl), ind_dead=ind_dead)
            t = time.time()
            rec["tsn"] = M.exact(inst, jl, fifo=True, time_limit=TL_EXACT)
            rec["plain"] = M.exact(inst, jl, fifo=False, time_limit=TL_EXACT) if rec["tsn"] is False else True
            rec["t_exact"] = time.time() - t
            last = None
            for name, cls in (("two", M.Checker), ("two+in", CheckerIn)):
                t, st = time.time(), {}
                rec[name], last = run_check(cls, inst, jl, st)
                rec["t_" + name] = time.time() - t
                if st.get("cap"):
                    rec["cap"] = True
            if rec["tsn"] is False and rec["two+in"] is True:      # missed: would one level of trying catch it?
                t = time.time()
                rec["try1"], rec["try1_pairs"] = try_one(last)
                rec["t_try1"] = time.time() - t
            rows.append(rec)
    return rows


def summarize(rows, title):
    dropped = sum(1 for r in rows if r.get("dropped"))
    rows = [r for r in rows if not r.get("dropped")]
    und = [r for r in rows if r["tsn"] is None or r["plain"] is None]
    rows = [r for r in rows if r["tsn"] is not None and r["plain"] is not None]
    n = len(rows)
    bad = [r for r in rows if r["tsn"] is False]
    only = [r for r in bad if r["plain"] is True]
    avg = lambda key, rs=rows: sum(r[key] for r in rs) / max(len(rs), 1)
    out = dict(n=n, undecided=len(und), bad=len(bad), fifo_only=len(only), tasks=avg("tasks"), flows=avg("flows"),
               rows=avg("rows"), njld=avg("njld"), cap=sum(1 for r in rows if r.get("cap")), ms_exact=1000 * avg("t_exact"),
               ind_dead=sum(1 for r in rows if r["ind_dead"]), platforms=len({r["seed"] for r in rows}), dropped=dropped)
    print(f"\n=== {title}: {out['platforms']} platforms (+{dropped} dropped: not schedulable even without JLDs)")
    print(f"    {n} JLD sets (+{len(und)} the referee could not decide), tasks {out['tasks']:.0f}, flows {out['flows']:.1f},"
          f" table rows {out['rows']:.0f}, JLDs {out['njld']:.0f};  not schedulable {len(bad)} ({100 * len(bad) / max(n, 1):.0f}%), FIFO-only {len(only)}")
    print(f"    (sets drawn edge by edge, independently: {out['ind_dead']} / {n} are empty on the table before any rule)")
    for name in ("two", "two+in"):
        wrong = sum(1 for r in rows if r[name] is False and r["tsn"] is True)
        c = sum(1 for r in bad if r[name] is False)
        co = sum(1 for r in only if r[name] is False)
        out[name] = dict(caught=c, caught_only=co, wrong=wrong, ms=1000 * avg("t_" + name))
        print(f"    {name:<8s} caught {c:>4d} / {len(bad):<4d} {100 * c / max(len(bad), 1):>5.1f}%   FIFO-only {co:>3d} / {len(only):<3d}"
              f"   wrong {wrong}   {out[name]['ms']:>7.0f} ms")
    miss = [r for r in bad if r["two+in"] is True]
    tr = {k: sum(1 for r in miss if r.get("try1") == k) for k in ("reject", "no", "timeout")}
    out["missed"] = len(miss)
    out["missed_fifo_only"] = sum(1 for r in miss if r["plain"] is True)
    out["try1"] = tr
    print(f"    missed by two+in: {len(miss)} ({out['missed_fifo_only']} FIFO-only);  one level of trying: catches {tr['reject']},"
          f" does not {tr['no']}, out of time {tr['timeout']}")
    print(f"    referee {out['ms_exact']:.0f} ms per set;  sets where a table hit the size cap: {out['cap']}")
    return out


def work_keyed(args):
    return dict(key=[args[0], args[2], args[3]], rows=work(args))


def load():
    """(platforms already done, all rows) from the .jsonl file."""
    done, rows = set(), []
    if JSONL.exists():
        for line in JSONL.read_text().splitlines():
            if line.strip():
                part = json.loads(line)
                done.add(tuple(part["key"]))
                rows += part["rows"]
    return done, rows


def report(rows):
    for profile in ("shared", "own"):
        rs = [r for r in rows if r["profile"] == profile]
        for title, _ in CONFIGS:
            summarize([r for r in rs if r["title"] == title], f"{profile}, {title}")
        for mode in MODES:
            summarize([r for r in rs if r.get("dropped") or r["mode"] == mode], f"{profile}, all sizes, {mode} JLDs")
        summarize(rs, f"{profile}, all sizes")
    summarize(rows, "both profiles, all sizes")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "pilot"
    if mode == "pilot":
        for profile in ("shared", "own"):
            for ci, (title, spec) in enumerate(CONFIGS):
                rows = [r for s in range(3) for r in work((title, spec, profile, 100000 * (ci + 1) + s, 2))]
                summarize(rows, f"{profile}, {title}")
    elif mode == "report":
        report(load()[1])
    else:
        N = int(sys.argv[2]) if len(sys.argv) > 2 else 40
        Msets = int(sys.argv[3]) if len(sys.argv) > 3 else 3
        procs = int(sys.argv[4]) if len(sys.argv) > 4 else 8
        from multiprocessing import Pool
        OUT.mkdir(exist_ok=True)
        done, _ = load()
        # platform index outermost: a run that is stopped early still covers every size and both profiles
        jobs = [(title, spec, profile, 100000 * (ci + 1) + i, Msets) for i in range(N) for profile in ("shared", "own")
                for ci, (title, spec) in enumerate(CONFIGS) if (title, profile, 100000 * (ci + 1) + i) not in done]
        print(f"{len(jobs)} platforms to do, {len(done)} already in {JSONL.name}", flush=True)
        t0 = time.time()
        with Pool(procs) as pool, open(JSONL, "a") as fh:
            for n, part in enumerate(pool.imap_unordered(work_keyed, jobs), 1):
                fh.write(json.dumps(part) + "\n")
                fh.flush()
                if n % 50 == 0:
                    print(f"    {n} / {len(jobs)} platforms, {time.time() - t0:.0f} s", flush=True)
        report(load()[1])
