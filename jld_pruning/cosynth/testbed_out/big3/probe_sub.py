#!/usr/bin/env python3
"""probe_sub.py <seconds> <out.txt> <topic> [<topic> ...]   (inside ttdev on ES2, CYCLONEDDS_URI = diag.xml)
Independent subscriber: for every sample of the given PointCloud2 topics it logs  <recv wall ns> <topic> <header stamp ns>
<width*height> <data bytes>.  10-28 (TBBIG3IW6_3): g_grid's job finds none of its three clouds in 12 of 228 cycles although
all of them reach the host on time; a second reader in another process tells whether the samples exist at the DDS level
(publisher / wire fine, g_grid's own reader loses them) or not.  Left / right only (150 KB): a third reader of the 3-MB top
cloud would cost ES3 another unicast copy on the link."""
import sys, time
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from sensor_msgs.msg import PointCloud2
secs, out, topics = float(sys.argv[1]), sys.argv[2], sys.argv[3:]
rclpy.init()
node = Node("probe_sub")
f = open(out, "w", buffering=1)
qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, history=HistoryPolicy.KEEP_LAST, depth=5)   # the lidar publishers are SensorDataQoS (best effort): a reliable reader is incompatible (TBBIG3IW6_4: 0 samples)
def mk(topic):
    def cb(msg):
        f.write(f"{time.time_ns()} {topic} {msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec} {msg.width * msg.height} {len(msg.data)}\n")
    return cb
subs = [node.create_subscription(PointCloud2, t, mk(t), qos) for t in topics]
t_end = time.time() + secs
while rclpy.ok() and time.time() < t_end:
    rclpy.spin_once(node, timeout_sec=0.05)
f.close(); node.destroy_node(); rclpy.shutdown()
