"""numba version of tsn_merge.merge_dp (10-30).  Same inputs, same outputs, same reasoning: a dynamic programme over
"how many rows of each stream are done" that enumerates every interleaving of the streams on one resource exactly.

Representation: the progress vector s is one integer in mixed radix (stride[c] = prod_{c' < c} (n[c'] + 1)), so the
whole state space is a dense array of size S = prod (n[c] + 1); the step of a state is sum(s), so one array holds all
layers and processing states in increasing index order processes every predecessor first (s + stride[c] > s).
f[idx] = earliest finish of the rows done so far (INF = unreachable), b[idx] = latest instant at which the remaining
rows can start (BNONE = no fitting continuation).  Times are integers (us), the Python version's -INF/INF start and
end sentinels are kept.

cap: the Python version gives up ('cap') when one LAYER holds more than `cap` states; here the natural measure is the
dense size S, so 'cap' is returned when S > cap (the default keeps two int64 arrays of S entries <= 320 MB).  The two
versions therefore may skip different resources, but a skipped resource only loses pruning (the check stays a
necessary condition), never soundness.  verify_against_python() checks output identity where neither version skips.
"""
from __future__ import annotations
import numpy as np
from numba import njit

INF = 1 << 60
NEG = -INF
BNONE = INF + 1
DEFAULT_CAP = 20_000_000


@njit(cache=True)
def _dp(k, n, stride, ch, est, lst, dur, need, S):
    f = np.full(S, INF, np.int64)
    f[0] = NEG
    s = np.zeros(k, np.int64)
    total = 0
    for c in range(k):
        total += n[c]
    earliest = np.full(total, INF, np.int64)
    latest = np.full(total, NEG, np.int64)
    lo = np.full((total, k), INF, np.int64)
    hi = np.full((total, k), -1, np.int64)
    # ---- forward: earliest finish of every reachable progress vector ------------------------------------
    for idx in range(S):
        t = f[idx]
        if t == INF:
            continue
        rem = idx
        for c in range(k):
            s[c] = rem % (n[c] + 1)
            rem //= (n[c] + 1)
        dead = False
        for c in range(k):
            if s[c] < n[c] and lst[ch[c, s[c]]] < t:
                dead = True
                break
        if dead:
            continue
        for c in range(k):
            i = s[c]
            if i >= n[c]:
                continue
            x = ch[c, i]
            blocked = False
            for c2 in range(k):
                if s[c2] < need[x, c2]:
                    blocked = True
                    break
            if blocked:
                continue
            st = est[x] if est[x] > t else t
            if st > lst[x]:
                continue
            e = st + dur[x]
            j = idx + stride[c]
            if e < f[j]:
                f[j] = e
    if f[S - 1] == INF:
        return 0, earliest, latest, lo, hi           # infeasible
    # ---- backward: latest start of the rest; earliest/latest start and lo/hi progress per row ------------
    b = np.full(S, BNONE, np.int64)
    b[S - 1] = INF
    for idx in range(S - 2, -1, -1):
        t = f[idx]
        if t == INF:
            continue
        rem = idx
        for c in range(k):
            s[c] = rem % (n[c] + 1)
            rem //= (n[c] + 1)
        best = NEG
        for c in range(k):
            i = s[c]
            if i >= n[c]:
                continue
            x = ch[c, i]
            blocked = False
            for c2 in range(k):
                if s[c2] < need[x, c2]:
                    blocked = True
                    break
            if blocked:
                continue
            b2 = b[idx + stride[c]]
            if b2 == BNONE or est[x] + dur[x] > b2:
                continue
            cand = lst[x] if lst[x] < b2 - dur[x] else b2 - dur[x]
            if cand > best:
                best = cand
            if t <= cand:
                e = est[x] if est[x] > t else t
                if e < earliest[x]:
                    earliest[x] = e
                if cand > latest[x]:
                    latest[x] = cand
                for c2 in range(k):
                    if s[c2] < lo[x, c2]:
                        lo[x, c2] = s[c2]
                    if s[c2] > hi[x, c2]:
                        hi[x, c2] = s[c2]
        if best > NEG:
            b[idx] = best
    if b[0] == BNONE:
        return 0, earliest, latest, lo, hi
    return 1, earliest, latest, lo, hi


def merge_dp(chains, est, lst, dur, need, cap=DEFAULT_CAP):
    """drop-in for tsn_merge.merge_dp (see module docstring for the meaning of cap)."""
    k = len(chains)
    n = np.array([len(c) for c in chains], np.int64)
    S = 1
    stride = np.zeros(k, np.int64)
    for c in range(k):
        stride[c] = S
        S *= int(n[c]) + 1
    if S > cap:
        return "cap"
    rows = [x for c in chains for x in c]
    rid = {x: i for i, x in enumerate(rows)}
    total = len(rows)
    ch = np.full((k, int(n.max()) if k else 1), -1, np.int64)
    for c, cc in enumerate(chains):
        for i, x in enumerate(cc):
            ch[c, i] = rid[x]
    est_a = np.array([est[x] for x in rows], np.int64)
    lst_a = np.array([lst[x] for x in rows], np.int64)
    dur_a = np.array([dur[x] for x in rows], np.int64)
    need_a = np.zeros((total, k), np.int64)
    for x, d in need.items():
        if x in rid:
            for c2, r in d.items():
                need_a[rid[x], c2] = r
    ok, e_a, l_a, lo_a, hi_a = _dp(k, n, stride, ch, est_a, lst_a, dur_a, need_a, S)
    if not ok:
        return None
    earliest = {x: int(e_a[i]) for i, x in enumerate(rows)}
    latest = {x: int(l_a[i]) for i, x in enumerate(rows)}
    lo = {x: [int(v) for v in lo_a[i]] for i, x in enumerate(rows)}
    hi = {x: [int(v) for v in hi_a[i]] for i, x in enumerate(rows)}
    return earliest, latest, lo, hi


def verify_against_python(trials=3000, seed=1, kmax=4, verbose=True):
    """random resources (streams, windows, durations, a few required orders): outputs must be identical to the
    Python merge_dp with an unlimited layer cap."""
    import random
    import tsn_merge as M
    rng = random.Random(seed)
    nfeas = 0
    for it in range(trials):
        k = rng.randint(2, kmax)
        chains, est, lst, dur = [], {}, {}, {}
        for c in range(k):
            chn, t = [], 0
            for i in range(rng.choice([1, 2, 3, 4])):
                x = f"c{c}_{i}"
                dur[x] = rng.choice([1, 2, 3])
                est[x] = t + rng.randrange(0, 4)
                lst[x] = est[x] + rng.randrange(0, 7)
                t = est[x] + 1
                chn.append(x)
            chains.append(chn)
        need = {}
        for _ in range(rng.choice([0, 0, 1, 2])):
            c1, c2 = rng.sample(range(k), 2)
            x = rng.choice(chains[c1])
            need.setdefault(x, {})[c2] = rng.randrange(1, len(chains[c2]) + 1)
        py = M.merge_dp_py(chains, est, lst, dur, need, cap=10 ** 12)
        nb = merge_dp(chains, est, lst, dur, need)
        assert (py is None) == (nb is None), (it, chains, est, lst, dur, need)
        if py is None:
            continue
        nfeas += 1
        pe, pl, plo, phi = py
        ne, nl, nlo, nhi = nb
        assert pe == ne and pl == nl, (it, pe, ne, pl, nl)
        assert {x: list(v) for x, v in plo.items()} == nlo and {x: list(v) for x, v in phi.items()} == nhi, (it,)
    if verbose:
        print(f"merge_dp numba == python on {trials} random resources ({nfeas} feasible)")
    return True


if __name__ == "__main__":
    verify_against_python()
