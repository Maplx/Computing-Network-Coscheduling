#!/usr/bin/env python3
"""big3_reinit.py --run=<s> [--start=100] [--dist=20] [--hold=2]     (ES2, inside ttdev, started by big3_env.sh v5)
Localization watchdog.  The rosbag is a 30-s drive repeated with a time shift, so the vehicle TELEPORTS back to the
start every 30 s; the EKF rejects the NDT pose after the teleport (Mahalanobis gate) and dead-reckons away, NDT loses
the map (TBBIG3_17).  This node calls /localization/initialize (GNSS pose -> NDT align -> EKF reset, 3-15 s with the
50-particle align) whenever
  * the initialization state is not INITIALIZED (3), or
  * the EKF pose (/localization/kinematic_state) is more than --dist m from the GNSS pose for --hold s,
one call at a time (the align blocks the pose initializer; a second request would queue behind it), 5 s cooldown.
Logs every 10 s: state, EKF-GNSS distance, calls made / succeeded.
"""
import math, sys, time
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
from nav_msgs.msg import Odometry
from geometry_msgs.msg import PoseWithCovarianceStamped
from autoware_adapi_v1_msgs.msg import LocalizationInitializationState
from tier4_localization_msgs.srv import InitializeLocalization

args = dict(a.split("=", 1) if "=" in a else (a, "1") for a in sys.argv[1:])
run_s = float(args.get("--run", "300"))
start_s = float(args.get("--start", "100"))
DIST, HOLD, COOLDOWN, CALL_TIMEOUT = float(args.get("--dist", "20")), float(args.get("--hold", "2")), 5.0, 240.0
FIRST_GNSS = int(args.get("--first-gnss", "4"))


class Reinit(Node):
    def __init__(self):
        super().__init__("big3_reinit")
        tl = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.state, self.ekf, self.gnss, self.t_ekf, self.t_gnss = None, None, None, 0.0, 0.0
        self.create_subscription(LocalizationInitializationState, "/localization/initialization_state", self._state, tl)
        self.create_subscription(Odometry, "/localization/kinematic_state", self._ekf, 1)
        self.create_subscription(PoseWithCovarianceStamped, "/sensing/gnss/pose_with_covariance", self._gnss, 1)
        self.cli = self.create_client(InitializeLocalization, "/localization/initialize")
        self.future, self.t_call, self.t_far, self.t_done = None, None, None, 0.0
        self.calls, self.ok, self.t0 = 0, 0, time.monotonic()
        self.gnss_msgs, self.last_direct_failed, self.direct_calls = [], False, 0
        self.start_pose, self.capture_armed, self.ekf_pose, self.pending_reason = None, False, None, ""
        if "--start-pose" in args:        # 10-25 (plan 7.1 D): x,y,z,qx,qy,qz,qw of an earlier run -> DIRECT from the first jump
            from geometry_msgs.msg import Pose
            v = [float(s) for s in args["--start-pose"].split(",")]
            self.start_pose = Pose()
            (self.start_pose.position.x, self.start_pose.position.y, self.start_pose.position.z,
             self.start_pose.orientation.x, self.start_pose.orientation.y, self.start_pose.orientation.z, self.start_pose.orientation.w) = v
            self.get_logger().info(f"start pose given: {v}")
        self.create_subscription(PoseWithCovarianceStamped, "/initialpose3d", self._initpose, 10)
        self.timer = self.create_timer(0.2, self.tick)
        self.n = 0

    def _state(self, m):
        if m.state != self.state:
            self.get_logger().info(f"initialization_state {self.state} -> {m.state}")
        self.state = m.state

    def _ekf(self, m):
        self.ekf, self.t_ekf = m.pose.pose.position, time.monotonic()
        self.ekf_pose = m.pose.pose

    def _initpose(self, m):
        # 10-25 (TBBIG3_27): the drive always restarts at the same place and the car stands still there, so two GNSS fixes give
        # no heading.  The pose initializer publishes its NDT-aligned result on /initialpose3d; the first one after an AUTO
        # init that followed a jump IS the drive's start pose (with heading) -> stored once, used by every later DIRECT init
        if self.capture_armed and self.start_pose is None:
            self.start_pose, self.capture_armed = m.pose.pose, False
            q = m.pose.pose.orientation
            self.get_logger().info(f"start pose stored from /initialpose3d: ({m.pose.pose.position.x:.1f},{m.pose.pose.position.y:.1f}) "
                                   f"yaw {math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)):.2f}; "
                                   f"--start-pose={m.pose.pose.position.x:.3f},{m.pose.pose.position.y:.3f},{m.pose.pose.position.z:.3f},"
                                   f"{q.x:.6f},{q.y:.6f},{q.z:.6f},{q.w:.6f}")

    def _gnss(self, m):
        self.gnss, self.t_gnss = m.pose.pose.position, time.monotonic()
        self.n_gnss_total = getattr(self, "n_gnss_total", 0) + 1
        self.gnss_msgs.append(m)
        del self.gnss_msgs[:-5]

    def dist(self):
        now = time.monotonic()
        if self.ekf is None or self.gnss is None or now - self.t_ekf > 1.0 or now - self.t_gnss > 2.0:
            return None
        return math.hypot(self.ekf.x - self.gnss.x, self.ekf.y - self.gnss.y)

    def direct_request(self):
        if self.start_pose is not None and self.gnss_msgs:
            g = self.gnss_msgs[-1].pose.pose.position
            if math.hypot(g.x - self.start_pose.position.x, g.y - self.start_pose.position.y) < 10.0:
                m = PoseWithCovarianceStamped()
                m.header.frame_id = "map"
                m.header.stamp = self.gnss_msgs[-1].header.stamp
                m.pose.pose = self.start_pose
                cov = [0.0] * 36
                cov[0] = cov[7] = 0.25; cov[14] = 0.1; cov[21] = cov[28] = 0.01; cov[35] = 0.01
                m.pose.covariance = cov
                return m
        return self.direct_from_gnss()

    def direct_from_gnss(self):
        """PoseWithCovarianceStamped in map from the newest GNSS fix; yaw from the two newest fixes (>= 0.5 m apart, both
        after the jump, i.e. within 15 m of each other); None if no usable heading yet"""
        if len(self.gnss_msgs) < 2:
            return None
        a, b = self.gnss_msgs[-2].pose.pose.position, self.gnss_msgs[-1].pose.pose.position
        d = math.hypot(b.x - a.x, b.y - a.y)
        if d < 0.5 or d > 15.0:
            return None
        yaw = math.atan2(b.y - a.y, b.x - a.x)
        m = PoseWithCovarianceStamped()
        m.header.frame_id = "map"
        m.header.stamp = self.gnss_msgs[-1].header.stamp
        m.pose.pose.position = b
        m.pose.pose.orientation.z, m.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        cov = [0.0] * 36
        cov[0] = cov[7] = 1.0; cov[14] = 0.1; cov[21] = cov[28] = 0.01; cov[35] = 0.05
        m.pose.covariance = cov
        return m

    def tick(self):
        self.n += 1
        now = time.monotonic()
        d = self.dist()
        if self.n % 50 == 0:
            self.get_logger().info(f"state {self.state} ekf-gnss {f'{d:.1f} m' if d is not None else '-'} "
                                   f"(ekf {'fresh' if now - self.t_ekf < 1 else 'stale'}, gnss {'fresh' if now - self.t_gnss < 2 else 'stale'}) "
                                   f"calls {self.calls} ok {self.ok} {'IN PROGRESS' if self.future is not None else ''}")
        if self.future is not None:
            if self.future.done():
                r = self.future.result()
                ok = r is not None and r.status.success
                self.ok += 1 if ok else 0
                self.last_direct_failed = getattr(self, "pending_direct", False) and not ok
                self.get_logger().info(f"initialize returned after {now - self.t_call:.1f} s: success={ok}"
                                       + (f" code={r.status.code} '{r.status.message}'" if r is not None else " (no result)"))
                self.future, self.t_done, self.t_far = None, now, None
            elif now - self.t_call > CALL_TIMEOUT:
                self.get_logger().info(f"initialize: no response in {CALL_TIMEOUT:.0f} s, dropping the request")
                self.future, self.t_done, self.t_far = None, now, None
            return
        if now - self.t0 < start_s or now - self.t_done < COOLDOWN:
            return
        reason = None
        if self.state is not None and self.state != LocalizationInitializationState.INITIALIZED:
            # 10-25 (plan 7.1 D, TBBIG3G_7): a first AUTO call right at the bag start found NDT without scans and the align
            # failed after 20 s -> wait for FIRST_GNSS fixes (1 Hz) so that NDT has received clouds for a few seconds
            if getattr(self, "n_gnss_total", 0) < FIRST_GNSS:
                return
            reason = f"state {self.state}"
        elif d is not None and d > DIST:
            if self.t_far is None:
                self.t_far = now
            elif now - self.t_far >= HOLD:
                reason = f"ekf-gnss {d:.1f} m for {now - self.t_far:.1f} s"
        else:
            self.t_far = None
        if reason and self.cli.service_is_ready():
            self.calls += 1
            req = InitializeLocalization.Request()
            # 10-25 (TBBIG3_25): after the 30-s drive jumps back to its start, an AUTO init (GNSS + 50-particle NDT align)
            # left the EKF/stop filter silent for ~5-7 s per loop (sf flows 82 %, 5-s spikes in the short chains).  DIRECT
            # init with the GNSS position and the heading of the last two GNSS samples resets the EKF at once; NDT then
            # tracks from there.  AUTO stays for the first init (state != 3) and after a failed DIRECT attempt.
            direct = self.direct_request() if (reason.startswith("ekf-gnss") and not self.last_direct_failed) else None
            if direct is None and reason.startswith("ekf-gnss") and not self.last_direct_failed and now - (self.t_far or now) < 3.0:
                return      # GNSS is 1 Hz: wait for the 2nd fix after the jump (TBBIG3_26: the two newest straddled it -> AUTO)
            if direct is not None:
                req.method = InitializeLocalization.Request.DIRECT
                req.pose_with_covariance = [direct]
                self.direct_calls += 1
            self.pending_direct = direct is not None
            self.pending_reason = reason
            if direct is None and reason.startswith("ekf-gnss") and self.start_pose is None:
                self.capture_armed = True
            self.future, self.t_call = self.cli.call_async(req), now
            self.get_logger().info(f"initialize call #{self.calls} ({'DIRECT' if direct is not None else 'AUTO'}): {reason}")
        elif reason and self.n % 50 == 0:
            self.get_logger().info(f"would re-initialize ({reason}) but the service is not ready")


def main():
    rclpy.init(args=["--ros-args", "-p", "use_sim_time:=true"])
    n = Reinit()
    t0 = time.monotonic()
    while rclpy.ok() and time.monotonic() - t0 < run_s:
        rclpy.spin_once(n, timeout_sec=0.1)
    n.get_logger().info(f"end: calls {n.calls} ok {n.ok} direct {n.direct_calls} state {n.state}")
    rclpy.shutdown()


if __name__ == "__main__":
    main()
