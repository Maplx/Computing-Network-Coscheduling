"""trace_hold.py <xmit_trace.txt>: per frame length, how long the ES3 host shaper held the frame between the qdisc
enqueue (net_dev_queue) and the hand-over to the driver (net_dev_xmit), from trace_hold.sh (TAI clock).  Frames with a
hold > 500 us are listed with their enqueue phase in the hyperperiod.  10-21 evening."""
import re, sys

RE = re.compile(r"\s(\d+\.\d+): (net_dev_queue|net_dev_xmit): dev=enp1s0 skbaddr=(\w+) len=(\d+)")
q, holds = {}, {}
for line in open(sys.argv[1], errors="replace"):
    m = RE.search(line)
    if not m:
        continue
    ts, ev, skb, ln = float(m.group(1)), m.group(2), m.group(3), int(m.group(4))
    if ev == "net_dev_queue":
        q[skb] = (ts, ln)
    elif skb in q:
        t0, ln0 = q.pop(skb)
        holds.setdefault(ln0, []).append((t0, (ts - t0) * 1e6))
print("len   n     hold us: med    p99    max      (frames held > 500 us: enqueue phase ms -> hold ms)")
for ln in sorted(holds, key=lambda k: -len(holds[k])):
    v = holds[ln]
    h = sorted(x[1] for x in v)
    late = [(t0, hh) for t0, hh in v if hh > 500]
    tail = "  ".join(f"{(t0 % 0.1) * 1e3:5.2f}->{hh / 1e3:.2f}" for t0, hh in late[:8])
    print(f"{ln:5d} {len(v):5d}  {h[len(h) // 2]:7.0f} {h[int(.99 * len(h))]:7.0f} {h[-1]:7.0f}      {len(late):4d} held: {tail}")
print(f"unmatched enqueues (no xmit seen): {len(q)}")
