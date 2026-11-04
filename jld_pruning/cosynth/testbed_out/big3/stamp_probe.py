#!/usr/bin/env python3
"""stamp_probe.py <secs> <topic> [<topic> ...]   (inside ttdev on ES2, during a run; read-only diagnosis, 10-25)
Like topic_probe.py, but records for every message its receive time (monotonic) and header stamp.  Prints per topic: rate,
receive-time gaps (how often 0 / 1 / 2 messages arrive per 100 ms), the receive delay relative to the newest stamp, and for
every pair of topics how many header stamps they share (an exact-time synchronizer, e.g. the occupancy grid map's raw +
obstacle clouds, fires only on shared stamps)."""
import os, re, sys, time, collections
cfg = open(os.environ.get("PROBE_CFG", "/ws/cfg/obs.xml")).read()
cfg = re.sub(r"<ParticipantIndex>\d+</ParticipantIndex>", "<ParticipantIndex>auto</ParticipantIndex>", cfg)
cfg = cfg.replace("<MaxAutoParticipantIndex>32</MaxAutoParticipantIndex>", "<MaxAutoParticipantIndex>300</MaxAutoParticipantIndex>")
open("/tmp/stamp_probe.xml", "w").write(cfg)
os.environ["CYCLONEDDS_URI"] = "file:///tmp/stamp_probe.xml"
os.environ.setdefault("RMW_IMPLEMENTATION", "rmw_cyclonedds_cpp")
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, HistoryPolicy
from rosidl_runtime_py.utilities import get_message

secs = float(sys.argv[1]); topics = sys.argv[2:]
rclpy.init(args=["--ros-args", "-p", "use_sim_time:=false"])
n = Node("stamp_probe")
qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)
rec, subs = collections.defaultdict(list), {}
t_end = time.monotonic() + 20
while time.monotonic() < t_end and len(subs) < len(topics):
    rclpy.spin_once(n, timeout_sec=0.2)
    known = dict(n.get_topic_names_and_types())
    for t in topics:
        if t in subs or t not in known:
            continue
        typ = get_message(known[t][0])
        # 10-25: raw (serialized) messages -- MB-sized clouds are not deserialized; every message type used here starts with a
        # std_msgs/Header, so after the 4-byte CDR encapsulation header come stamp.sec (int32) and stamp.nanosec (uint32)
        import struct
        def cb(msg, t=t):
            b = bytes(msg[:12]) if not isinstance(msg, (bytes, bytearray)) else msg[:12]
            sec, nsec = struct.unpack_from("<iI", b, 4)
            rec[t].append((time.monotonic(), sec + nsec * 1e-9))
        subs[t] = n.create_subscription(typ, t, cb, qos, raw=True)
t0 = time.monotonic()
while time.monotonic() - t0 < secs:
    rclpy.spin_once(n, timeout_sec=0.01)
el = time.monotonic() - t0
for t in topics:
    r = [x for x in rec[t] if x[0] >= t0]
    if not r:
        print(f"  {t}: no messages" + ("" if t in subs else " (topic not in graph)")); continue
    per = collections.Counter(int((x[0] - t0) / 0.1) for x in r)
    bins = collections.Counter(per.get(i, 0) for i in range(int(el / 0.1)))
    gaps = sorted(b[0] - a[0] for a, b in zip(r, r[1:]))
    dst = sorted(b[1] - a[1] for a, b in zip(r, r[1:]))
    print(f"  {t}: {len(r)} msgs {len(r) / el:5.1f} Hz | per 100 ms: " + ", ".join(f"{k} msg x{v}" for k, v in sorted(bins.items()))
          + f" | recv gap med {gaps[len(gaps)//2]*1e3:.0f} ms p10 {gaps[len(gaps)//10]*1e3:.0f} p90 {gaps[int(len(gaps)*.9)]*1e3:.0f}"
          + f" | stamp step med {dst[len(dst)//2]*1e3:.0f} ms, distinct stamps {len(set(round(x[1], 4) for x in r))}")
# timeline of the first 3 s: receive time (ms from the window start), topic, header stamp (ms relative to the first stamp)
allm = sorted((x[0], t, x[1]) for t in topics for x in rec[t] if t0 <= x[0] < t0 + 3.0)
if allm:
    s0 = min(m[2] for m in allm)
    print("  timeline (first 3 s): recv ms | topic | stamp ms")
    for r, t, s in allm:
        print(f"    {(r - t0) * 1e3:7.1f}  {'/'.join(t.split('/')[-2:]):45s} {(s - s0) * 1e3:8.1f}")
stamps = {t: set(round(x[1], 4) for x in rec[t] if x[0] >= t0) for t in topics}
for i, a in enumerate(topics):
    for b in topics[i + 1:]:
        if stamps[a] and stamps[b]:
            print(f"  shared stamps {a.split('/')[-2]}/{a.split('/')[-1]} & {b.split('/')[-2]}/{b.split('/')[-1]}: {len(stamps[a] & stamps[b])} "
                  f"(only first {len(stamps[a] - stamps[b])}, only second {len(stamps[b] - stamps[a])})")
rclpy.shutdown()
