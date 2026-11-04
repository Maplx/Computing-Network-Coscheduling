#!/usr/bin/env python3
"""topic_probe.py <secs> <topic> [<topic> ...]   (inside ttdev on a host, during a run)
One participant (automatic index; peers/ports from /ws/cfg/obs.xml) subscribes to every listed topic with a best-effort,
volatile QoS (matches reliable and best-effort publishers), waits up to 20 s for discovery, counts messages for <secs>
and prints per topic: publishers seen, messages, rate, median size.  /tf is additionally broken down by frame pair."""
import os, re, sys, time, collections
cfg = open(os.environ.get("PROBE_CFG", "/ws/cfg/obs.xml")).read()   # ES1: /exp/distributed_tt/cfg/obs.xml
cfg = re.sub(r"<ParticipantIndex>\d+</ParticipantIndex>", "<ParticipantIndex>auto</ParticipantIndex>", cfg)
cfg = cfg.replace("<MaxAutoParticipantIndex>32</MaxAutoParticipantIndex>", "<MaxAutoParticipantIndex>300</MaxAutoParticipantIndex>")
open("/tmp/topic_probe.xml", "w").write(cfg)
os.environ["CYCLONEDDS_URI"] = "file:///tmp/topic_probe.xml"
os.environ.setdefault("RMW_IMPLEMENTATION", "rmw_cyclonedds_cpp")
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, HistoryPolicy
from rosidl_runtime_py.utilities import get_message

secs = float(sys.argv[1]); topics = sys.argv[2:]
rclpy.init(args=["--ros-args", "-p", "use_sim_time:=false"])
n = Node("topic_probe")
qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)
cnt, size, tfpairs, subs = collections.Counter(), collections.defaultdict(list), collections.Counter(), {}
t_end = time.monotonic() + 20
while time.monotonic() < t_end and len(subs) < len(topics):
    rclpy.spin_once(n, timeout_sec=0.2)
    known = dict(n.get_topic_names_and_types())
    for t in topics:
        if t in subs or t not in known:
            continue
        typ = get_message(known[t][0])
        def cb(msg, t=t):
            cnt[t] += 1
            try:
                size[t].append(len(msg.data))
            except Exception:
                pass
            if t == "/tf":
                for tr in msg.transforms:
                    tfpairs[f"{tr.header.frame_id}->{tr.child_frame_id}"] += 1
        subs[t] = n.create_subscription(typ, t, cb, qos, raw=False)
t0 = time.monotonic()
while time.monotonic() - t0 < secs:
    rclpy.spin_once(n, timeout_sec=0.1)
el = time.monotonic() - t0
for t in topics:
    pubs = len(n.get_publishers_info_by_topic(t))
    s = sorted(size[t]); med = s[len(s) // 2] if s else 0
    print(f"  {t:70s} pubs {pubs}  msgs {cnt[t]:5d}  {cnt[t] / el:6.1f} Hz  size {med}" + ("" if t in subs else "   (topic not in graph)"))
if tfpairs:
    print("  /tf frame pairs:", ", ".join(f"{k} {v}" for k, v in tfpairs.most_common(6)))
rclpy.shutdown()
