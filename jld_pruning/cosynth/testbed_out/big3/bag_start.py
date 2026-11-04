#!/usr/bin/env python3
"""bag_start.py <bag> <rate> <phase_ms> <scan_off_ms> [extra play args]   (runs INSIDE ttdev on ES3, called by the bag role)
10-28 (TBBIG3IW2_1): the top-lidar scans of the bag reach g_lidarpre_top at an arbitrary phase of the 100-ms hyperperiod,
set by the instant the player happens to start.  When that phase lies near the task's release (24 ms) the arrival jitter
straddles the release: one release finds no scan (empty job), the next one two (TT_LATEST_ONLY drops one) -> 5 % of the
scans lost in bursts, every chain through g_grid +100 ms in those cycles.  Here the player is started PAUSED, and playback
is resumed at a wall instant chosen so that the regular top scans arrive at `phase_ms` of the hyperperiod (the hosts'
CLOCK_REALTIME is TAI, the hyperperiod grid is 100 ms of it):  scan k is published at  t_resume + (scan_off + k*104.07)/rate,
so  t_resume mod 100 ms = phase_ms - scan_off/rate  (mod 100).  Prints the same "bag: play starts at <ns>" line as the plain
role (analyze_cap's lap windows), then waits for the player (pkill 'ros2 ba[g]' ends both)."""
import os, subprocess, sys, time
bag, rate, phase_ms, scan_off = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
extra = sys.argv[5:]
env = dict(os.environ)
player = subprocess.Popen(["ros2", "bag", "play", bag, "--loop", "-r", str(rate), "-s", "sqlite3", "--start-paused", *extra], env=env)
# the service client runs in its own participant (the player's bag.xml has a fixed participant index)
import rclpy
from rosbag2_interfaces.srv import Resume
env_cli = dict(os.environ, CYCLONEDDS_URI="file:///ws/cfg/diag.xml")
os.environ["CYCLONEDDS_URI"] = env_cli["CYCLONEDDS_URI"]
rclpy.init()
node = rclpy.create_node("bag_start")
cli = node.create_client(Resume, "/rosbag2_player/resume")
t0 = time.time()
while not cli.wait_for_service(timeout_sec=1.0):
    if time.time() - t0 > 120:
        print("bag_start: resume service not found", flush=True); player.kill(); sys.exit(1)
time.sleep(2.0)                                  # let the player's own discovery settle before the first message burst
want = (phase_ms - (scan_off / rate)) % 100.0    # resume instant modulo 100 ms
now_ms = time.time() * 1000.0
t_res = now_ms + ((want - now_ms) % 100.0) + 300.0        # >= 300 ms ahead, same phase
while time.time() * 1000.0 < t_res - 0.2:
    time.sleep(0.0005)
while time.time() * 1000.0 < t_res:
    pass
fut = cli.call_async(Resume.Request())
t_call = time.time_ns()
rclpy.spin_until_future_complete(node, fut, timeout_sec=2.0)
print(f"bag: play starts at {t_call}", flush=True)       # same wording as the plain role (analyze_cap --lap)
print(f"bag_start: rate {rate} target top-scan phase {phase_ms} ms, resume phase {(t_call / 1e6) % 100:.1f} ms, "
      f"service reply {'ok' if fut.done() else 'TIMEOUT'} after {(time.time_ns() - t_call) / 1e6:.1f} ms", flush=True)
node.destroy_node(); rclpy.shutdown()
sys.exit(player.wait())
