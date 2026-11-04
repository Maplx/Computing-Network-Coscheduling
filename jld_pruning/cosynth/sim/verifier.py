"""The common referee: is a given schedule realizable on the TSN platform and does it meet every chain's data-age
bound?  Every method (ours and the baselines) is judged by this function only.

1. Validity of the schedule itself: every job inside its period, no overlap on a core or a link, hops of a frame
   in route order with store-and-forward (the switch processing is part of the per-hop length), first hop not
   before the producer finishes.
2. Gate control lists are DERIVED from the schedule: on every switch port and for every traffic class the gate is
   open exactly during the union of the scheduled slots of that class.
3. The schedule is EXECUTED on the platform by a discrete-event simulation: a frame is published when its producer
   job finishes; the ECU sends it on its host link at the scheduled instant (one launch time per frame, the
   paper's model of the end station); at every switch port it enters the FIFO of its class, and the port
   transmits the head of the highest-priority class whose gate is open and stays open until the frame would end
   (guard band); frames of one class never overtake each other.  Several hyperperiods are simulated so that the
   steady state is observed.
4. Every consumer job reads, at its start, the latest data that has actually arrived (induced read); the data
   age of every sink job in the last simulated hyperperiod is computed by walking back the actual reads.
   Success = valid schedule, every frame delivered within a hyperperiod of its release (no growing backlog),
   every data age <= L.

`fifo=False` executes the same schedule on an idealised network where every port sends every frame in its own
slot in the planned order (no shared queues): what a method that ignores the queues assumes.
"""
from __future__ import annotations
import heapq
from dataclasses import dataclass, field

from common import job, hop, edge_ends

INF = float("inf")


@dataclass
class VerifyResult:
    valid: bool
    ok: bool
    reasons: list = field(default_factory=list)
    da: dict = field(default_factory=dict)          # (chain name, sink index) -> data age (us), INF if no data
    max_da: dict = field(default_factory=dict)      # chain name -> max data age
    worst_ratio: float = 0.0                        # max over chains of max DA / L
    delivered_per_hp: list = field(default_factory=list)
    hop_delay: dict = field(default_factory=dict)   # (flow, k) -> actual delivery - planned delivery
    jld_realized: dict = field(default_factory=dict)  # (e, k, l) -> (bool, actual read index)

    def summary(self):
        return ("OK" if self.ok else "FAIL") + (f" ({self.reasons[0]})" if self.reasons else "") + f" worst DA/L {self.worst_ratio:.2f}"


def _windows(inst, sched, hp):
    """(link, class) -> sorted merged open windows [a, b) within [0, hp)."""
    w = {}
    for f in inst.flows.values():
        for k in range(inst.nf(f.name)):
            for l in f.route:
                s = sched[hop(f.name, k, l)] % hp
                e = s + f.length
                segs = [(s, e)] if e <= hp else [(s, hp), (0, e - hp)]
                w.setdefault((l, f.queue), []).extend(segs)
    out = {}
    for key, segs in w.items():
        segs.sort()
        merged = []
        for a, b in segs:
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        out[key] = [(a, b) for a, b in merged]
    return out


def _fit(windows, hp, t, length):
    """earliest time >= t at which a frame of `length` fits entirely inside one open window (gate stays open)."""
    if not windows:
        return INF
    base = (t // hp) * hp
    phase = t - base
    for _ in range(3):
        for a, b in windows:
            start = max(a, phase)
            if start + length <= b:
                return base + start
        base += hp
        phase = 0
    return INF


def check_valid(inst, sched):
    errs = []
    hp = inst.hp
    for t in inst.tasks.values():
        for k in range(inst.n(t.name)):
            n = job(t.name, k)
            if n not in sched:
                errs.append(f"missing {n}"); continue
            s = sched[n]
            if not (k * t.T <= s and s + t.C <= (k + 1) * t.T):
                errs.append(f"job {n} outside its period: start {s}")
    for f in inst.flows.values():
        for k in range(inst.nf(f.name)):
            prev = None
            for l in f.route:
                n = hop(f.name, k, l)
                if n not in sched:
                    errs.append(f"missing {n}"); break
                s = sched[n]
                if prev is None:
                    fin = sched.get(job(f.src, k), 0) + inst.tasks[f.src].C
                    if s < fin:
                        errs.append(f"{n} starts {s} before its producer finishes {fin}")
                elif s < prev + f.length:
                    errs.append(f"{n} starts {s} before the previous hop ends {prev + f.length}")
                prev = s
    by_res = {}
    for t in inst.tasks.values():
        for k in range(inst.n(t.name)):
            n = job(t.name, k)
            if n in sched:
                by_res.setdefault(t.cu, []).append((sched[n], sched[n] + t.C, n))
    for f in inst.flows.values():
        for k in range(inst.nf(f.name)):
            for l in f.route:
                n = hop(f.name, k, l)
                if n in sched:
                    by_res.setdefault(l, []).append((sched[n], sched[n] + f.length, n))
    for r, slots in by_res.items():
        # the schedule repeats every hyperperiod: fold every slot into [0, hp) (a slot that crosses a hyperperiod
        # boundary becomes two pieces) and check the folded pieces for overlap.  10-30: the earlier check compared
        # only the last slot's spill-over with the FIRST slot's start and flagged pairs that did not overlap
        # (false "overlap across the hyperperiod end" for hops placed past the hyperperiod end).
        folded = []
        for a, b, x in slots:
            a0 = a % hp
            b0 = a0 + (b - a)
            if b0 <= hp:
                folded.append((a0, b0, x))
            else:
                folded.append((a0, hp, x))
                folded.append((0, b0 - hp, x))
        folded.sort()
        for (a, b, x), (c, d, y) in zip(folded, folded[1:]):
            if c < b:
                errs.append(f"overlap on {r}: {x} [{a},{b}) and {y} [{c},{d})")
    return errs


def simulate(inst, sched, hps=6, fifo=True):
    """execute the schedule; returns delivery times {(flow, k, m): t_abs} and actual hop starts
    {(flow, k, m, link): t_abs}."""
    hp = inst.hp
    win = _windows(inst, sched, hp)
    flows = inst.flows
    delivered, starts = {}, {}
    queues = {}                     # (link, class) -> list of ((flow, k, m, hop index), arrival)
    busy = {}                       # link -> busy until
    heap = []
    seq = [0]

    def push(t, kind, payload):
        # events at the same instant: arrivals before port wake-ups; frames arriving at the same port in the same
        # microsecond are enqueued in an order the schedule cannot rely on -> the order worst for the schedule
        # (the later-planned frame first)
        if kind == "arrive":
            fn, k, m, i = payload
            key = (t, 0, -(sched[hop(fn, k, flows[fn].route[i])] + m * hp), seq[0])
        else:
            key = (t, 1, 0, seq[0])
        heapq.heappush(heap, (key, kind, payload)); seq[0] += 1

    # links executed in the planned per-frame order ("launch time" semantics): the host egress links always
    # (the ECU sends each frame at its scheduled instant), every link if fifo=False; switch ports are gated FIFOs
    plain_links = set(f.route[0] for f in flows.values()) if fifo else set(l for f in flows.values() for l in f.route)
    link_plan = {}
    for f in flows.values():
        for m in range(hps):
            for k in range(inst.nf(f.name)):
                for i, l in enumerate(f.route):
                    if l in plain_links:
                        link_plan.setdefault(l, []).append((sched[hop(f.name, k, l)] + m * hp, f.name, k, m, i))
    for l in link_plan:
        link_plan[l].sort()
    plain_pos = {l: 0 for l in link_plan}
    arrived = {}

    for f in flows.values():
        C = inst.tasks[f.src].C
        for m in range(hps):
            for k in range(inst.nf(f.name)):
                push(sched[job(f.src, k)] + C + m * hp, "arrive", (f.name, k, m, 0))

    def forward(t_end, f, k, m, i):
        if i + 1 < len(f.route):
            push(t_end, "arrive", (f.name, k, m, i + 1))
        else:
            delivered[(f.name, k, m)] = t_end

    def try_link(t, link):
        if busy.get(link, 0) > t:
            push(busy[link], "wake", link); return
        if link in plain_links:
            lst = link_plan.get(link, [])
            p = plain_pos[link]
            if p >= len(lst):
                return
            planned, fn, k, m, i = lst[p]
            key = (fn, k, m, i)
            if key not in arrived:
                return
            start = max(planned, arrived[key], t)
            if start > t:
                push(start, "wake", link); return
            f = flows[fn]
            plain_pos[link] = p + 1
            busy[link] = start + f.length
            starts[(fn, k, m, link)] = start
            forward(start + f.length, f, k, m, i)
            push(busy[link], "wake", link)
            return
        best, next_wake = None, INF
        for cls in (7, 6, 5, 4, 3, 2, 1, 0):
            q = queues.get((link, cls))
            if not q:
                continue
            fn, k, m, i = q[0][0]
            st = _fit(win.get((link, cls), []), hp, t, flows[fn].length)
            if st == t:
                best = (cls, fn, k, m, i); break
            next_wake = min(next_wake, st)
        if best is None:
            if next_wake < INF:
                push(next_wake, "wake", link)
            return
        cls, fn, k, m, i = best
        f = flows[fn]
        queues[(link, cls)].pop(0)
        busy[link] = t + f.length
        starts[(fn, k, m, link)] = t
        forward(t + f.length, f, k, m, i)
        push(busy[link], "wake", link)

    horizon = (hps + 1) * hp
    while heap:
        key, kind, payload = heapq.heappop(heap)
        t = key[0]
        if t > horizon:
            break
        if kind == "arrive":
            fn, k, m, i = payload
            link = flows[fn].route[i]
            if link in plain_links:
                arrived[(fn, k, m, i)] = t
            else:
                queues.setdefault((link, flows[fn].queue), []).append(((fn, k, m, i), t))
            try_link(t, link)
        else:
            try_link(t, payload)
    return delivered, starts


def actual_reads(inst, sched, delivered, hps):
    """(edge, consumer job l, hyperperiod m) -> absolute producer job index read (k + m_producer * n_src), or None.
    A consumer reads the latest frame delivered (flow) / the latest producer job finished (local) before its start."""
    hp = inst.hp
    dl = {}
    for (fn, k, m), t in delivered.items():
        dl.setdefault(fn, []).append((t, k + m * inst.nf(fn)))
    for fn in dl:
        dl[fn].sort()
    reads = {}
    for e in list(inst.flows) + list(inst.locals):
        src, dst = edge_ends(inst, e)
        n_src, C = inst.n(src), inst.tasks[src].C
        if e in inst.flows:
            lst = dl.get(e, [])
        else:
            lst = sorted((sched[job(src, k)] + C + m * hp, k + m * n_src) for m in range(hps) for k in range(n_src))
        for m in range(hps):
            for l in range(inst.n(dst)):
                start = sched[job(dst, l)] + m * hp
                lo, hi = 0, len(lst)
                while lo < hi:                       # bisect on the delivery / finish time
                    mid = (lo + hi) // 2
                    if lst[mid][0] <= start:
                        lo = mid + 1
                    else:
                        hi = mid
                reads[(e, l, m)] = lst[lo - 1][1] if lo > 0 else None
    return reads


def data_ages(inst, chains, sched, reads, eval_hp):
    hp = inst.hp
    out = {}
    for name, tasks, edges, L in chains:
        for l in range(inst.n(tasks[-1])):
            idx, m = l, eval_hp
            path = [(tasks[-1], l, m)]
            da = None
            for q in range(len(tasks) - 1, 0, -1):
                e = edges[q - 1]
                src = tasks[q - 1]
                r = reads.get((e, idx, m))
                if r is None:
                    da = INF; break
                n_src = inst.n(src)
                idx, m = r % n_src, r // n_src
                path.append((src, idx, m))
            if da is None:
                sink_fin = sched[job(tasks[-1], l)] + inst.tasks[tasks[-1]].C + eval_hp * hp
                src_start = sched[job(tasks[0], idx)] + m * hp
                da = sink_fin - src_start
            out[(name, l)] = (da, L, path)
    return out


def verify_schedule(inst, chains, sched, fifo=True, hps=6, jlds=None):
    """the referee.  `sched` = {"task.k": start, "flow.k@link": start} in us within one hyperperiod."""
    res = VerifyResult(valid=False, ok=False)
    errs = check_valid(inst, sched)
    if errs:
        res.reasons = ["invalid schedule: " + errs[0]] + errs[1:5]
        return res
    res.valid = True
    hp = inst.hp
    delivered, starts = simulate(inst, sched, hps=hps, fifo=fifo)
    n_frames = sum(inst.nf(f) for f in inst.flows)
    per_hp = [0] * hps
    for (fn, k, m), t in delivered.items():
        if t < (m + 2) * hp:
            per_hp[m] += 1
    res.delivered_per_hp = per_hp
    eval_hp = hps - 1
    if n_frames and min(per_hp[2:eval_hp]) < n_frames:
        res.reasons.append(f"frames not delivered within one hyperperiod after release: {n_frames - min(per_hp[2:eval_hp])} of {n_frames} (queue backlog)")
    reads = actual_reads(inst, sched, delivered, hps)
    ages = data_ages(inst, chains, sched, reads, eval_hp)
    res.da = {k: v[0] for k, v in ages.items()}
    worst = 0.0
    for name, tasks, edges, L in chains:
        mx = max((res.da[(name, l)] for l in range(inst.n(tasks[-1]))), default=0)
        res.max_da[name] = mx
        if mx > L:
            res.reasons.append(f"chain {name}: data age {mx if mx < INF else 'inf'} > L {L}")
        worst = max(worst, (mx / L) if mx < INF else INF)
    res.worst_ratio = worst
    for f in inst.flows.values():
        for k in range(inst.nf(f.name)):
            planned = sched[hop(f.name, k, f.route[-1])] + f.length
            act = delivered.get((f.name, k, eval_hp - 1))
            res.hop_delay[(f.name, k)] = (act - (eval_hp - 1) * hp - planned) if act is not None else INF
    if jlds:
        for e, k, l in jlds:
            src, dst = edge_ends(inst, e)
            r = reads.get((e, l, eval_hp))
            got = None if r is None else r - eval_hp * inst.n(src)
            res.jld_realized[(e, k, l)] = (got is not None and got >= k, got)
    res.ok = not res.reasons
    return res
