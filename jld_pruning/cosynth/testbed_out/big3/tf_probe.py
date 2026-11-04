#!/usr/bin/env python3
"""tf_probe.py <secs>   (inside ttdev on ES2, during a run)
Why does the occupancy grid drop half of its inputs?  For every obstacle downsample cloud (an input of the grid node)
records its header stamp and, at its arrival, the newest map->base_link stamp received on /tf.  lead = cloud stamp -
newest TF stamp: > 0 means a lookup at the cloud stamp would need extrapolation into the future (the grid node drops
the cloud).  Also the map->base_link rate and the /clock rate.  Automatic participant index (peers from obs.xml)."""
import os, re, sys, time
cfg = open("/ws/cfg/obs.xml").read()
cfg = re.sub(r"<ParticipantIndex>\d+</ParticipantIndex>", "<ParticipantIndex>auto</ParticipantIndex>", cfg)
cfg = cfg.replace("<MaxAutoParticipantIndex>32</MaxAutoParticipantIndex>", "<MaxAutoParticipantIndex>300</MaxAutoParticipantIndex>")
open("/tmp/tf_probe.xml", "w").write(cfg)
os.environ["CYCLONEDDS_URI"] = "file:///tmp/tf_probe.xml"
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data, QoSProfile, ReliabilityPolicy, DurabilityPolicy
from tf2_msgs.msg import TFMessage
from sensor_msgs.msg import PointCloud2
from rosgraph_msgs.msg import Clock

secs = float(sys.argv[1]) if len(sys.argv) > 1 else 15
st = lambda s: s.sec + s.nanosec * 1e-9
rclpy.init()
n = Node("tf_probe")
newest = [None]; tf_n = [0]; clk = [0, None]; leads = []
def on_tf(m):
    for t in m.transforms:
        if t.header.frame_id == "map" and t.child_frame_id == "base_link":
            tf_n[0] += 1
            s = st(t.header.stamp)
            if newest[0] is None or s > newest[0]:
                newest[0] = s
def on_cloud(m):
    obs_st.add((m.header.stamp.sec, m.header.stamp.nanosec))
    arr["obs"].setdefault((m.header.stamp.sec, m.header.stamp.nanosec), time.monotonic())
    leads.append(st(m.header.stamp) - newest[0] if newest[0] is not None else None)
raw_st, obs_st = set(), set()
arr = {"raw": {}, "obs": {}, "grid": {}}      # stamp -> first arrival (monotonic)
def on_raw(m):
    raw_st.add((m.header.stamp.sec, m.header.stamp.nanosec))
    arr["raw"].setdefault((m.header.stamp.sec, m.header.stamp.nanosec), time.monotonic())
def on_grid(m):
    arr["grid"].setdefault((m.header.stamp.sec, m.header.stamp.nanosec), time.monotonic())
def on_clock(m):
    clk[0] += 1; clk[1] = st(m.clock)
n.create_subscription(TFMessage, "/tf", on_tf, QoSProfile(depth=100, reliability=ReliabilityPolicy.BEST_EFFORT))
n.create_subscription(PointCloud2, "/perception/occupancy_grid_map/obstacle/downsample/pointcloud", on_cloud, qos_profile_sensor_data)
n.create_subscription(PointCloud2, "/perception/occupancy_grid_map/raw/downsample/pointcloud", on_raw, qos_profile_sensor_data)
from nav_msgs.msg import OccupancyGrid
n.create_subscription(OccupancyGrid, "/perception/occupancy_grid_map/map", on_grid, QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))
n.create_subscription(Clock, "/clock", on_clock, QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))
t0 = time.monotonic()
while time.monotonic() - t0 < 20 and not leads:
    rclpy.spin_once(n, timeout_sec=0.1)
leads.clear(); tf_n[0] = 0; clk[0] = 0; raw_st.clear(); obs_st.clear(); [v.clear() for v in arr.values()]
t0 = time.monotonic()
while time.monotonic() - t0 < secs:
    rclpy.spin_once(n, timeout_sec=0.05)
el = time.monotonic() - t0
v = sorted(x for x in leads if x is not None)
print(f"  map->base_link on /tf: {tf_n[0] / el:.1f} Hz; /clock {clk[0] / el:.1f} Hz; clouds {len(leads)} ({len(leads) / el:.1f} Hz)")
if v:
    pos = sum(1 for x in v if x > 0)
    q = lambda f: v[min(len(v) - 1, int(f * len(v)))] * 1000
    print(f"  lead = cloud stamp - newest TF stamp at arrival [ms]: min {v[0]*1000:.0f} p25 {q(.25):.0f} med {q(.5):.0f} p75 {q(.75):.0f} max {v[-1]*1000:.0f}; "
          f"cloud newer than every TF (lookup would extrapolate): {pos}/{len(v)}")
both = raw_st & obs_st
print(f"  ExactTime inputs: raw stamps {len(raw_st)}, obstacle stamps {len(obs_st)}, identical stamps {len(both)}"
      f" -> pairable {len(both) / max(1, max(len(raw_st), len(obs_st))) * 100:.0f} %")
if raw_st and obs_st:
    r = sorted(a + b * 1e-9 for a, b in raw_st); o = sorted(a + b * 1e-9 for a, b in obs_st)
    d = sorted(min(abs(x - y) for y in r) * 1000 for x in o if (int(x), 0) is not None)
    print(f"  obstacle stamp - nearest raw stamp [ms]: med {d[len(d)//2]:.1f} p90 {d[int(len(d)*.9)]:.1f} max {d[-1]:.1f}")
# which input pairs produced a grid?  lag = obstacle arrival - raw arrival; newer = raw clouds with a later stamp that had
# arrived before this stamp's obstacle cloud (the grid node's ExactTime queue must hold them all)
rows = []
for s in sorted(set(arr["raw"]) & set(arr["obs"])):
    lag = (arr["obs"][s] - arr["raw"][s]) * 1000
    newer = sum(1 for s2, t2 in arr["raw"].items() if s2 > s and t2 < arr["obs"][s])
    rows.append((s in arr["grid"], lag, newer))
gs = sorted(arr["grid"]); print(f"  grid outputs {len(gs)}; pairs seen {len(rows)}; produced {sum(r[0] for r in rows)}")
import collections
by = collections.defaultdict(lambda: [0, 0])
for g, lag, nw in rows:
    by[nw][0 if g else 1] += 1
print("  newer raw clouds before the obstacle cloud -> produced / dropped:", {k: tuple(v) for k, v in sorted(by.items())})
lp = sorted(r[1] for r in rows if r[0]); ld = sorted(r[1] for r in rows if not r[0])
if lp: print(f"  lag obstacle-raw [ms] produced: med {lp[len(lp)//2]:.0f} [{lp[0]:.0f}..{lp[-1]:.0f}]")
if ld: print(f"  lag obstacle-raw [ms] dropped:  med {ld[len(ld)//2]:.0f} [{ld[0]:.0f}..{ld[-1]:.0f}]")
rclpy.shutdown()
