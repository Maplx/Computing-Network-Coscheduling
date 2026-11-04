#!/usr/bin/env python3
"""gid_dump.py [wait_s]   (ES2, inside ttdev; started by tb3.run3 at +300 s of a run)
One rclpy participant with the FIXED-index config of the unused role `obs` (in every node's peer list -> discovered in
seconds) lists every publisher of every topic with its node name and GID.  analyze_cap.py maps a flow's producer role
-> node name (job log "node:" line) -> GUID prefixes (first 12 bytes of the GID) and matches capture streams exactly.
Output format = the lines analyze_cap.py parses (== topic / Node name / Node namespace / Endpoint type / GID)."""
import os, sys, time
os.environ.setdefault("CYCLONEDDS_URI", "file:///ws/cfg/obs.xml")
os.environ.setdefault("RMW_IMPLEMENTATION", "rmw_cyclonedds_cpp")
import rclpy
from rclpy.node import Node

wait_s = float(sys.argv[1]) if len(sys.argv) > 1 else 20.0
try:
    rclpy.init()
    n = Node("gid_dump")
    n.get_topic_names_and_types()        # the rmw node is only usable when the participant was created (fixed-index port free)
except Exception as e:                   # fallback: an automatic index with the same peers (TBBIG3_19: "rmw handle is invalid")
    print(f"# fixed-index participant failed ({e!r}); fallback to an automatic index", file=sys.stderr)
    try:
        rclpy.shutdown()
    except Exception:
        pass
    cfg = open("/ws/cfg/obs.xml").read()
    cfg = cfg.replace("<ParticipantIndex>97</ParticipantIndex>", "<ParticipantIndex>auto</ParticipantIndex>").replace("<MaxAutoParticipantIndex>32</MaxAutoParticipantIndex>", "<MaxAutoParticipantIndex>300</MaxAutoParticipantIndex>")
    open("/tmp/gid_auto.xml", "w").write(cfg)
    os.environ["CYCLONEDDS_URI"] = "file:///tmp/gid_auto.xml"
    rclpy.init()
    n = Node("gid_dump")
t0 = time.monotonic()
while time.monotonic() - t0 < wait_s:
    rclpy.spin_once(n, timeout_sec=0.2)
topics = sorted(n.get_topic_names_and_types())
pubs = 0
for topic, types in topics:
    try:
        infos = n.get_publishers_info_by_topic(topic)
    except Exception as e:
        print(f"# {topic}: {e!r}", file=sys.stderr); continue
    if not infos:
        continue
    print(f"== {topic}")
    for info in infos:
        gid = ".".join(f"{b:02x}" for b in bytes(info.endpoint_gid))
        print(f"Node name: {info.node_name}\nNode namespace: {info.node_namespace}\nTopic type: {info.topic_type}\nEndpoint type: PUBLISHER\nGID: {gid}")
        pubs += 1
print(f"# {len(topics)} topics, {pubs} publishers, discovery wait {wait_s:.0f} s", file=sys.stderr)
rclpy.shutdown()
