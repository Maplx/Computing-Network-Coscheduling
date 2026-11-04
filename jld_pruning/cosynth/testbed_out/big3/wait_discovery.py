#!/usr/bin/env python3
"""wait_discovery.py [--min=20] [--quiet=10] [--timeout=180] [--nodes=N]   (BIG3 plan 7.1 D; run by the `bag` role before playing)
Replaces the fixed 150-s bag delay: block until the ROS graph seen from this host has settled -- at least --min seconds
after start, at least --nodes nodes, and the endpoint set (topic, #publishers, #subscribers) unchanged for --quiet s --
or until --timeout.  Prints one line with the outcome and the counts."""
import sys, time
import rclpy

args = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
t_min, quiet, timeout = float(args.get("--min", 20)), float(args.get("--quiet", 10)), float(args.get("--timeout", 180))
n_nodes = int(args.get("--nodes", 0))
rclpy.init()
node = rclpy.create_node("wait_discovery")
t0 = time.time(); last_sig = None; last_change = t0
while True:
    rclpy.spin_once(node, timeout_sec=0.5)
    names = node.get_node_names_and_namespaces()
    topics = node.get_topic_names_and_types()
    sig = tuple(sorted((t, node.count_publishers(t), node.count_subscribers(t)) for t, _ in topics))
    now = time.time()
    if sig != last_sig:
        last_sig, last_change = sig, now
    if now - t0 >= t_min and len(names) >= n_nodes and now - last_change >= quiet:
        print(f"wait_discovery: SETTLED after {now - t0:.1f} s: {len(names)} nodes, {len(topics)} topics", flush=True)
        break
    if now - t0 >= timeout:
        print(f"wait_discovery: TIMEOUT after {now - t0:.1f} s: {len(names)} nodes (want {n_nodes}), {len(topics)} topics, "
              f"last change {now - last_change:.1f} s ago", flush=True)
        break
node.destroy_node(); rclpy.shutdown()
