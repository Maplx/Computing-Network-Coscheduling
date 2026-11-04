"""runtime_sim.py -- sim v2: execute a synthesized schedule under RUNTIME DEVIATIONS (the referee in verifier.py executes
it exactly as planned).  Purpose: measure what the data-age guarantee of a JLD set is worth when the run does not go
exactly as planned, compared with a plain time-triggered table.

Deviations (drawn once per job / frame from `seed`, identical for every dispatch mode, so the comparison is paired):
  * execution time  E = WCET * U(bcet, 1); with probability p_over an OVERRUN E = WCET * (1 + over);
  * dispatch jitter J ~ U(0, jitter) us added to every planned start (the time-triggered dispatcher is late);
  * network delay   with probability p_fdelay a frame is published fdelay us after its producer finishes.
Platform behaviour (as in the referee): the GCLs are derived from the planned schedule; the end station launches a
frame at its planned instant or, if the data is not there yet, as soon as it is (planned order per host link); switch
ports are gated per class FIFOs, so a late frame that misses its window waits for the next window.
Dispatch modes:
  * "tt"  : a job starts at max(planned start + jitter, core free); it reads whatever data has arrived (induced read).
  * "jld" : additionally a job with a JLD waits until the data of the designated producer job has arrived
            (the JLD enforced as a precedence constraint at runtime).
A job is never dropped; a job that finishes after its deadline counts as a deadline miss.
Result per run: share of sink jobs whose data age exceeds L, worst DA / L, number of deadline misses."""
from __future__ import annotations
import heapq
import random

from common import job, hop, edge_ends
from verifier import _windows, _fit, INF


def _network(inst, sched, publish, hps):
    """deliveries {(flow, k, m): t} given the publish instant of every frame (producer's actual finish [+ delay])."""
    hp, flows = inst.hp, inst.flows
    win = _windows(inst, sched, hp)
    delivered, queues, busy, heap, seq = {}, {}, {}, [], [0]
    plain = set(f.route[0] for f in flows.values())
    plan = {}
    for f in flows.values():
        for m in range(hps):
            for k in range(inst.nf(f.name)):
                plan.setdefault(f.route[0], []).append((sched[hop(f.name, k, f.route[0])] + m * hp, f.name, k, m))
    for l in plan:
        plan[l].sort()
    pos = {l: 0 for l in plan}
    arrived = {}

    def push(t, kind, payload):
        if kind == "arrive":
            fn, k, m, i = payload
            key = (t, 0, -(sched[hop(fn, k, flows[fn].route[i])] + m * hp), seq[0])
        else:
            key = (t, 1, 0, seq[0])
        heapq.heappush(heap, (key, kind, payload)); seq[0] += 1

    for (fn, k, m), t in publish.items():
        push(t, "arrive", (fn, k, m, 0))

    def forward(t_end, f, k, m, i):
        if i + 1 < len(f.route):
            push(t_end, "arrive", (f.name, k, m, i + 1))
        else:
            delivered[(f.name, k, m)] = t_end

    def try_link(t, link):
        if busy.get(link, 0) > t:
            push(busy[link], "wake", link); return
        if link in plain:
            lst, p = plan.get(link, []), pos.get(link, 0)
            if p >= len(lst):
                return
            planned, fn, k, m = lst[p]
            if (fn, k, m) not in arrived:
                return
            start = max(planned, arrived[(fn, k, m)], t)
            if start > t:
                push(start, "wake", link); return
            f = flows[fn]
            pos[link] = p + 1
            busy[link] = start + f.length
            forward(start + f.length, f, k, m, 0)
            push(busy[link], "wake", link)
            return
        best, nxt = None, INF
        for cls in (7, 6, 5, 4, 3, 2, 1, 0):
            q = queues.get((link, cls))
            if not q:
                continue
            fn, k, m, i = q[0]
            st = _fit(win.get((link, cls), []), hp, t, flows[fn].length)
            if st == t:
                best = (cls, fn, k, m, i); break
            nxt = min(nxt, st)
        if best is None:
            if nxt < INF:
                push(nxt, "wake", link)
            return
        cls, fn, k, m, i = best
        f = flows[fn]
        queues[(link, cls)].pop(0)
        busy[link] = t + f.length
        forward(t + f.length, f, k, m, i)
        push(busy[link], "wake", link)

    horizon = (hps + 3) * hp
    while heap:
        key, kind, payload = heapq.heappop(heap)
        t = key[0]
        if t > horizon:
            break
        if kind == "arrive":
            fn, k, m, i = payload
            link = flows[fn].route[i]
            if link in plain:
                arrived[(fn, k, m)] = t
            else:
                queues.setdefault((link, flows[fn].queue), []).append((fn, k, m, i))
            try_link(t, link)
        else:
            try_link(t, payload)
    return delivered


def draw_deviations(inst, hps, seed, bcet=0.5, p_over=0.0, over=0.2, jitter=0, p_fdelay=0.0, fdelay=0):
    rng = random.Random(seed)
    E, J, D = {}, {}, {}
    for t in sorted(inst.tasks):
        C = inst.tasks[t].C
        for m in range(hps):
            for k in range(inst.n(t)):
                e = C * (1 + over) if rng.random() < p_over else C * rng.uniform(bcet, 1.0)
                E[(t, k, m)] = max(1, int(e))
                J[(t, k, m)] = int(rng.uniform(0, jitter)) if jitter else 0
    for fn in sorted(inst.flows):
        for m in range(hps):
            for k in range(inst.nf(fn)):
                D[(fn, k, m)] = fdelay if (p_fdelay and rng.random() < p_fdelay) else 0
    return E, J, D


def run(inst, chains, sched, jlds=None, mode="tt", hps=8, dev=None, max_iter=40):
    hp = inst.hp
    E, J, D = dev
    need = {}                                   # consumer job (task, l) -> [(edge, producer k)]
    if mode == "jld":
        for e, k, l in (jlds or []):
            need.setdefault((edge_ends(inst, e)[1], l), []).append((e, k))
    by_core = {}
    for t in inst.tasks.values():
        for m in range(hps):
            for k in range(inst.n(t.name)):
                by_core.setdefault(t.cu, []).append((sched[job(t.name, k)] + m * hp, t.name, k, m))
    for c in by_core:
        by_core[c].sort()
    start = {(t, k, m): p + J[(t, k, m)] for c in by_core for p, t, k, m in by_core[c]}
    delivered = {}
    for _ in range(max_iter):
        finish = {x: s + E[x] for x, s in start.items()}
        publish = {(fn, k, m): finish[(inst.flows[fn].src, k, m)] + D[(fn, k, m)]
                   for fn in inst.flows for m in range(hps) for k in range(inst.nf(fn))}
        delivered = _network(inst, sched, publish, hps)
        new = {}
        for c, lst in by_core.items():
            free = -INF
            for p, t, k, m in lst:
                s = max(p + J[(t, k, m)], free)
                for e, kp in need.get((t, k), ()):
                    src = edge_ends(inst, e)[0]
                    avail = delivered.get((e, kp, m), INF) if e in inst.flows else finish[(src, kp, m)]
                    s = max(s, avail)
                new[(t, k, m)] = s
                free = s + E[(t, k, m)] if s < INF else free
        if new == start:
            break
        start = new
    finish = {x: s + E[x] for x, s in start.items()}
    # reads at the actual start: the latest data that has arrived (local: producer finished; flow: frame delivered)
    avail = {}
    for e in list(inst.flows) + list(inst.locals):
        src, _ = edge_ends(inst, e)
        n = inst.n(src)
        if e in inst.flows:
            avail[e] = sorted((t, k + m * n) for (fn, k, m), t in delivered.items() if fn == e)
        else:
            avail[e] = sorted((finish[(src, k, m)], k + m * n) for m in range(hps) for k in range(n))

    def read(e, t_start):
        lst, best = avail[e], None
        for t, idx in lst:
            if t <= t_start:
                best = idx
            else:
                break
        return best

    viol = total = 0
    worst = 0.0
    for name, tasks, edges, L in chains:
        sink = tasks[-1]
        for m in range(2, hps - 1):
            for l in range(inst.n(sink)):
                idx, mm, da = l, m, None
                for q in range(len(tasks) - 1, 0, -1):
                    e, src = edges[q - 1], tasks[q - 1]
                    s = start[(tasks[q], idx, mm)]
                    r = read(e, s) if s < INF else None
                    if r is None:
                        da = INF; break
                    n = inst.n(src)
                    idx, mm = r % n, r // n
                if da is None:
                    da = finish[(sink, l, m)] - start[(tasks[0], idx, mm)]
                total += 1
                viol += da > L
                worst = max(worst, da / L if da < INF else INF)
    misses = sum(1 for (t, k, m), f in finish.items() if f > (k + 1) * inst.tasks[t].T + m * hp)
    return dict(viol=viol, sinks=total, viol_frac=viol / total if total else 0.0, worst_ratio=worst, deadline_misses=misses)


def run_dynamic(inst, chains, jlds=None, enforce=True, hps=8, dev=None):
    """DYNAMIC runtime (no timetable): every core runs work-conserving non-preemptive EDF over the released jobs; with
    enforce=True a job with a JLD is ready only when the data of its designated producer job has arrived (the JLD as a
    precedence constraint); frames are sent as soon as they are published and every port is a strict-priority FIFO
    per class without gates (no schedule exists to derive a GCL from).  The paper's guarantee (Lemma 1) says: if every
    job meets its deadline and every JLD is realized, every data age is <= L -- whatever the order of execution.
    Returns the same metrics as run()."""
    hp = inst.hp
    E, _J, D = dev
    need = {}
    if enforce:
        for e, k, l in (jlds or []):
            need.setdefault((edge_ends(inst, e)[1], l), []).append((e, k))
    cores = sorted({t.cu for t in inst.tasks.values()})
    pending = {c: [] for c in cores}            # released, not started: (deadline, release, task, k, m)
    busy_until = {c: -1 for c in cores}
    start, finish, delivered = {}, {}, {}
    queues, link_busy = {}, {}
    heap, seq = [], [0]

    def push(t, kind, payload):
        heapq.heappush(heap, (t, kind, seq[0], payload)); seq[0] += 1

    for t in inst.tasks.values():
        for m in range(hps):
            for k in range(inst.n(t.name)):
                push(k * t.T + m * hp, 0, (t.name, k, m))            # kind 0 = release
    by_src = {}
    for f in inst.flows.values():
        by_src.setdefault(f.src, []).append(f)

    def data_ready(tk, k, m):
        for e, kp in need.get((tk, k), ()):
            src = edge_ends(inst, e)[0]
            if e in inst.flows:
                if (e, kp, m) not in delivered:
                    return False
            elif (src, kp, m) not in finish:
                return False
        return True

    def dispatch(c, t):
        if busy_until[c] > t:
            return
        ready = [x for x in pending[c] if data_ready(x[2], x[3], x[4])]
        if not ready:
            return
        x = min(ready)
        pending[c].remove(x)
        _, _, tk, k, m = x
        start[(tk, k, m)] = t
        fin = t + E[(tk, k, m)]
        busy_until[c] = fin
        push(fin, 1, (tk, k, m))                                     # kind 1 = finish

    def link_kick(link, t):
        if link_busy.get(link, -1) > t:
            return
        for cls in (7, 6, 5, 4, 3, 2, 1, 0):
            q = queues.get((link, cls))
            if q:
                fn, k, m, i = q.pop(0)
                f = inst.flows[fn]
                link_busy[link] = t + f.length
                push(t + f.length, 2, (fn, k, m, i))                  # kind 2 = hop done
                return

    def enqueue(fn, k, m, i, t):
        f = inst.flows[fn]
        queues.setdefault((f.route[i], f.queue), []).append((fn, k, m, i))
        link_kick(f.route[i], t)

    horizon = (hps + 3) * hp
    while heap:
        t, kind, _, p = heapq.heappop(heap)
        if t > horizon:
            break
        if kind == 0:
            tk, k, m = p
            T = inst.tasks[tk]
            pending[T.cu].append(((k + 1) * T.T + m * hp, k * T.T + m * hp, tk, k, m))
            dispatch(T.cu, t)
        elif kind == 1:
            tk, k, m = p
            finish[(tk, k, m)] = t
            c = inst.tasks[tk].cu
            for f in by_src.get(tk, ()):
                push(t + D[(f.name, k, m)], 3, (f.name, k, m))      # kind 3 = publish
            for cc in cores:                                         # local data may unblock other cores
                dispatch(cc, t)
        elif kind == 3:
            fn, k, m = p
            enqueue(fn, k, m, 0, t)
        else:                                                        # hop done
            fn, k, m, i = p
            f = inst.flows[fn]
            link_kick(f.route[i], t)
            if i + 1 < len(f.route):
                enqueue(fn, k, m, i + 1, t)
            else:
                delivered[(fn, k, m)] = t
                dispatch(inst.tasks[f.dst].cu, t)
        if kind in (2, 3):
            pass
    # idle cores whose jobs were blocked are re-dispatched at every event above; whatever never ran stays INF
    avail = {}
    for e in list(inst.flows) + list(inst.locals):
        src, _ = edge_ends(inst, e)
        n = inst.n(src)
        if e in inst.flows:
            avail[e] = sorted((tt, k + m * n) for (fn, k, m), tt in delivered.items() if fn == e)
        else:
            avail[e] = sorted((tt, k + m * n) for (s2, k, m), tt in finish.items() if s2 == src)

    def read(e, ts):
        best = None
        for tt, idx in avail[e]:
            if tt <= ts:
                best = idx
            else:
                break
        return best

    viol = total = 0
    worst = 0.0
    for name, tasks, edges, L in chains:
        sink = tasks[-1]
        for m in range(2, hps - 1):
            for l in range(inst.n(sink)):
                if (sink, l, m) not in finish:
                    total += 1; viol += 1; worst = INF; continue
                idx, mm, da = l, m, None
                for q in range(len(tasks) - 1, 0, -1):
                    e, src = edges[q - 1], tasks[q - 1]
                    s = start.get((tasks[q], idx, mm), INF)
                    r = read(e, s) if s < INF else None
                    if r is None:
                        da = INF; break
                    n = inst.n(src)
                    idx, mm = r % n, r // n
                if da is None:
                    da = finish[(sink, l, m)] - start.get((tasks[0], idx, mm), -INF)
                total += 1
                viol += da > L
                worst = max(worst, da / L if da < INF else INF)
    misses = sum(1 for t in inst.tasks.values() for m in range(hps) for k in range(inst.n(t.name))
                 if finish.get((t.name, k, m), INF) > (k + 1) * t.T + m * hp)
    return dict(viol=viol, sinks=total, viol_frac=viol / total if total else 0.0, worst_ratio=worst, deadline_misses=misses)
