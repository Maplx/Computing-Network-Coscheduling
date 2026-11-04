#!/usr/bin/env python3
"""big2_snapshot.py [seconds=5]: inside the container during a run -- node list, the route / operation-mode services,
and for every /tt/*, /planning/*, /localization/*, /system/*, /control/*, /output/* topic the message count in the window."""
import subprocess, sys, time
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from rosidl_runtime_py.utilities import get_message

secs = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
rclpy.init()
n = Node("big2_snapshot")
time.sleep(2.0)       # discovery
names = n.get_node_names()
print("nodes:", " ".join(sorted(names)))
svc = n.get_service_names_and_types()
print("services:", " ".join(sorted(s for s, t in svc if "route" in s or "operation_mode" in s or "control_mode" in s)))
topics = n.get_topic_names_and_types()
want = [(t, ty[0]) for t, ty in topics if t.startswith(("/tt/", "/planning/", "/localization/", "/system/", "/control/", "/output/", "/vehicle/", "/map/", "/initialpose", "/controller/"))]
counts = {}
subs = []
for t, ty in sorted(want):
    try:
        cls = get_message(ty)
    except Exception as e:
        print("skip", t, ty, e)
        continue
    counts[t] = 0

    def cb(m, t=t):
        counts[t] += 1
    tl = t.startswith(("/map/", "/system/", "/planning/mission", "/control/command/gear"))
    q = QoSProfile(depth=5, reliability=ReliabilityPolicy.BEST_EFFORT if not tl else ReliabilityPolicy.RELIABLE,
                   durability=DurabilityPolicy.TRANSIENT_LOCAL if tl else DurabilityPolicy.VOLATILE)
    subs.append(n.create_subscription(cls, t, cb, q))
ego = []
from nav_msgs.msg import Odometry
n.create_subscription(Odometry, "/localization/kinematic_state",
                      lambda m: ego.append((m.pose.pose.position.x, m.pose.pose.position.y, m.twist.twist.linear.x)), 5)
t0 = time.monotonic()
while time.monotonic() - t0 < secs:
    rclpy.spin_once(n, timeout_sec=0.05)
if ego:
    print(f"ego: first x={ego[0][0]:.2f} y={ego[0][1]:.2f} v={ego[0][2]:.2f}  last x={ego[-1][0]:.2f} y={ego[-1][1]:.2f} v={ego[-1][2]:.2f}  "
          f"moved {((ego[-1][0] - ego[0][0]) ** 2 + (ego[-1][1] - ego[0][1]) ** 2) ** 0.5:.2f} m in {secs:.0f} s")
pubs = {t: n.count_publishers(t) for t in counts}
print(f"topic counts in {secs:.0f} s (publishers):")
for t in sorted(counts):
    print(f"  {t:60s} {counts[t]:5d}  pub={pubs[t]}")
rclpy.shutdown()
