#!/usr/bin/env python3
"""big3_route.py --run=<s> [--goal=x,y,yaw] [--engage] [--no-route]      (ES1 ttdev container, role `route3` of chain_node.sh)
BIG3 planning environment on ES1 (the BIG2 helper minus the simulator parts: the vehicle is driven by the rosbag, so no
/initialpose and no laps).  It publishes, at 10 Hz, the empty traffic-light input the shipped planners insist on
(/tt/none_signals) and the default velocity limit, and gives the planners a ROUTE:
  * the goal is LEARNED from the odometry unless --goal is given: the rosbag is a 30-s drive repeated with a time shift,
    so the vehicle jumps back to the start every 30 s; the pose 1.5 s before the first jump = end of the drive = goal.
  * the route (service /tt/set_waypoint_route of the mission planner, role `mission`) is requested once odometry flows
    and the goal is known, and requested again (after /tt/clear_route) 3 s after every jump back to the start.
  * --engage: operation mode AUTONOMOUS through the transition manager (role omtm), one attempt per route; not required
    for the chains.
"""
import json, math, sys, time
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
from geometry_msgs.msg import Pose
from nav_msgs.msg import Odometry
from geometry_msgs.msg import PoseWithCovarianceStamped
from autoware_perception_msgs.msg import TrafficLightGroupArray
from tier4_planning_msgs.msg import VelocityLimit
from tier4_planning_msgs.srv import SetWaypointRoute
from autoware_adapi_v1_msgs.srv import ClearRoute
from autoware_adapi_v1_msgs.msg import RouteState, OperationModeState

args = dict(a.split("=", 1) if "=" in a else (a, "1") for a in sys.argv[1:])
run_s = float(args.get("--run", "60"))
engage = "--engage" in args
JUMP_M, LEAD_S, REROUTE_S, MIN_DRIVE_S, MIN_SAMPLES = 15.0, 1.5, 3.0, 20.0, 10   # GNSS pose is 1 Hz
# 10-25 (TBBIG3_28): every route was requested from the STALE end-of-drive pose (the EKF is re-initialized ~5 s after the jump,
# the re-route came after 3 s) -> one-lanelet route behind the ego, bpp "ego pose is beyond goal".  A route is requested only
# when the odometry is within EGO_OK_M of the newest GNSS fix (localization back at the drive start), at the latest
# EGO_WAIT_S after the jump.
EGO_OK_M, EGO_WAIT_S = 10.0, 20.0


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def pose(d):
    p = Pose()
    p.position.x, p.position.y, p.position.z = float(d["x"]), float(d["y"]), float(d.get("z", 0.0))
    p.orientation.z, p.orientation.w = math.sin(d["yaw"] / 2), math.cos(d["yaw"] / 2)
    return p


class Route(Node):
    def __init__(self):
        super().__init__("big3_route")
        tl = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.pub_sig = self.create_publisher(TrafficLightGroupArray, "/tt/none_signals", 1)
        self.pub_vlim = self.create_publisher(VelocityLimit, "/planning/scenario_planning/max_velocity_default", tl)
        # 10-25: operation mode for mission planner / scenario selector / velocity smoother (ES1) and controller / gate (ES3).
        # The operation-mode transition manager never publishes it here: it waits for a control-mode report of a vehicle
        # (BIG2: the simulator) and for the controller's command, which needs a trajectory, which needs a route, which needs
        # this state.  Like BIG2's harness, the environment provides it -- on its own topic (OPMODE_IN of those roles), so
        # it never competes with the manager on /system/operation_mode/state.
        self.pub_mode = self.create_publisher(OperationModeState, "/tt/op_mode_state", tl)
        self.odom, self.track, self.n_odom = None, [], 0            # track: (monotonic, x, y, z, yaw) of the current drive
        self.goal = None
        if "--goal" in args:
            v = [float(s) for s in args["--goal"].split(",")]        # x,y,yaw or (10-25) x,y,z,yaw
            x, y, z, yaw = (v[0], v[1], 0.0, v[2]) if len(v) == 3 else v
            self.goal = {"x": x, "y": y, "z": z, "yaw": yaw}
        self.create_subscription(Odometry, "/localization/kinematic_state", self._odom, 1)
        # v3 (10-24): the loop end (teleport back to the start) is detected on the GNSS pose, which does not drift; the
        # EKF pose (TBBIG3_17) drifted away after the teleport and never showed the jump
        self.create_subscription(PoseWithCovarianceStamped, "/sensing/gnss/pose_with_covariance", self._gnss, 1)
        self.n_gnss, self.gnss_xy, self.t_gnss = 0, None, 0.0
        self.route_state = None
        self.create_subscription(RouteState, "/planning/mission_planning/state", self._route_state, tl)
        self.cli = self.create_client(SetWaypointRoute, "/tt/set_waypoint_route")
        self.cli_clear = self.create_client(ClearRoute, "/tt/clear_route")
        self.route_future, self.clear_future, self.mode_future = None, None, None
        self.jumps, self.routes_ok, self.t_jump, self.glitches = 0, 0, None, 0
        self.state = "route" if "--no-route" not in args else ("engage" if engage else "done")
        self.t_state = time.monotonic()
        v = VelocityLimit()
        v.stamp = self.get_clock().now().to_msg()
        v.max_velocity = 11.1
        self.pub_vlim.publish(v)
        self.timer = self.create_timer(0.1, self.tick)
        self.n = 0

    def _route_state(self, m):
        if m.state != self.route_state:
            self.get_logger().info(f"route state {self.route_state} -> {m.state}")
        self.route_state = m.state

    def _odom(self, m):
        self.n_odom += 1
        self.odom = m

    def _gnss(self, m):
        p = m.pose.pose.position
        now = time.monotonic()
        self.n_gnss += 1
        self.gnss_xy, self.t_gnss = (p.x, p.y), now
        if self.track and math.hypot(p.x - self.track[-1][1], p.y - self.track[-1][2]) > JUMP_M:
            if now - self.track[0][0] < MIN_DRIVE_S or len(self.track) < MIN_SAMPLES:
                # a jump inside a short "drive" is a localization glitch (TBBIG3_16: 10 jumps in one second), not the
                # loop end: start a new track, learn nothing, do not re-route
                self.glitches += 1
                if self.glitches % 20 == 1:
                    self.get_logger().info(f"pose glitch #{self.glitches}: ({self.track[-1][1]:.1f},{self.track[-1][2]:.1f}) -> ({p.x:.1f},{p.y:.1f}) after {now - self.track[0][0]:.1f} s; ignored")
                self.track = [(now, p.x, p.y, p.z, yaw_of(m.pose.pose.orientation))]
                return
            self.jumps += 1
            if self.goal is None:
                cand = [t for t in self.track if t[0] <= self.track[-1][0] - LEAD_S] or self.track[:1]
                t = cand[-1]
                prev = [q for q in self.track if q[0] <= t[0] - 1.0] or [self.track[0]]
                dx, dy = t[1] - prev[-1][1], t[2] - prev[-1][2]
                yaw = math.atan2(dy, dx) if math.hypot(dx, dy) > 0.5 else t[4]     # heading from the track (no INS orientation in the bag)
                self.goal = {"x": t[1], "y": t[2], "z": t[3], "yaw": yaw}
                self.get_logger().info(f"goal learned from the first jump back ({self.track[-1][1]:.1f},{self.track[-1][2]:.1f} -> {p.x:.1f},{p.y:.1f}): "
                                       f"{json.dumps({k: round(v, 3) for k, v in self.goal.items()})} ({len(self.track)} odometry samples, drive "
                                       f"{self.track[-1][0] - self.track[0][0]:.1f} s)")
            else:
                self.get_logger().info(f"jump back to the start #{self.jumps} ({self.track[-1][1]:.1f},{self.track[-1][2]:.1f} -> {p.x:.1f},{p.y:.1f}); re-route in {REROUTE_S} s")
            self.track = []
            self.t_jump = self.t_jump_seen = now
        self.track.append((now, p.x, p.y, p.z, yaw_of(m.pose.pose.orientation)))
        if len(self.track) > 4000:
            del self.track[:2000]

    def ego_ok(self):
        """odometry within EGO_OK_M of the newest GNSS fix (None: no data yet)"""
        if self.odom is None or self.gnss_xy is None:
            return False
        q = self.odom.pose.pose.position
        return math.hypot(q.x - self.gnss_xy[0], q.y - self.gnss_xy[1]) < EGO_OK_M

    def request_route(self, now):
        req = SetWaypointRoute.Request()
        req.header.stamp, req.header.frame_id = now, "map"
        req.goal_pose = pose(self.goal)
        req.allow_modification = False
        self.route_future = self.cli.call_async(req)
        self.get_logger().info(f"route requested: goal ({self.goal['x']:.1f},{self.goal['y']:.1f},yaw {self.goal['yaw']:.2f}), ego "
                               f"({self.odom.pose.pose.position.x:.1f},{self.odom.pose.pose.position.y:.1f})")

    def publish_mode(self, now):
        m = OperationModeState()
        m.stamp = now
        m.mode = OperationModeState.AUTONOMOUS
        m.is_in_transition = False
        m.is_stop_mode_available = m.is_autonomous_mode_available = True
        m.is_local_mode_available = m.is_remote_mode_available = False
        self.pub_mode.publish(m)

    def tick(self):
        now = self.get_clock().now().to_msg()
        if self.n % 10 == 0:            # 1 Hz (transient local: late joiners get the last one)
            self.publish_mode(now)
        s = TrafficLightGroupArray()
        s.stamp = now
        self.pub_sig.publish(s)
        self.n += 1
        el = time.monotonic() - self.t_state
        if self.n % 100 == 0:
            p = self.odom.pose.pose.position if self.odom else None
            ego = f"({p.x:.1f},{p.y:.1f})" if p else "-"
            self.get_logger().info(f"state {self.state} odom {self.n_odom} gnss {self.n_gnss} ego {ego} goal {'yes' if self.goal else 'no'} "
                                   f"jumps {self.jumps} glitches {self.glitches} routes ok {self.routes_ok} route_state {self.route_state} service {self.cli.service_is_ready()}")
        # re-route after a jump back to the start (the vehicle is at the route start again; the planners need a fresh route)
        if self.t_jump is not None and self.routes_ok > 0 and time.monotonic() - self.t_jump > REROUTE_S and self.state in ("done", "engage")                 and (self.ego_ok() or time.monotonic() - self.t_jump > EGO_WAIT_S):
            if not self.ego_ok():
                self.get_logger().info(f"re-route without localization at the start ({EGO_WAIT_S:.0f} s after the jump)")
            self.t_jump = None
            self.state, self.t_state, self.route_future, self.clear_future = "route", time.monotonic(), None, None
        if self.state == "route":
            if self.odom is None or self.goal is None:
                if self.n % 50 == 0:
                    self.get_logger().info(f"waiting: odometry {self.odom is not None}, gnss {self.n_gnss}, goal {self.goal is not None} (track {len(self.track)} samples)")
                return
            if self.route_future is None:
                if self.route_state == RouteState.SET and self.clear_future is None:
                    if self.cli_clear.service_is_ready():
                        self.clear_future = self.cli_clear.call_async(ClearRoute.Request())
                        self.get_logger().info("route already set: clear_route requested")
                    return
                if self.clear_future is not None and not self.clear_future.done():
                    return
                waited = time.monotonic() - (self.t_jump_seen if getattr(self, "t_jump_seen", None) else self.t_state)
                if not self.ego_ok() and waited < EGO_WAIT_S:
                    if self.n % 20 == 0:
                        self.get_logger().info("route: waiting for the localization to reach the GNSS pose")
                    return
                if self.cli.service_is_ready() and el > 2.0:
                    self.request_route(now)
                elif self.n % 50 == 0:
                    self.get_logger().info(f"waiting: route service {self.cli.service_is_ready()}")
            elif self.route_future.done():
                r = self.route_future.result()
                self.get_logger().info(f"route response: success={r.status.success} code={r.status.code} '{r.status.message}'")
                if r.status.success:
                    self.routes_ok += 1
                    self.state, self.t_state = ("engage" if engage else "done"), time.monotonic()
                else:
                    self.route_future, self.clear_future, self.t_state = None, None, time.monotonic()
            elif el > 10.0:
                self.get_logger().info("route request: no response in 10 s, retrying")
                self.route_future, self.clear_future, self.t_state = None, None, time.monotonic()
        elif self.state == "engage":
            if self.mode_future is None:
                if not hasattr(self, "cli_mode"):
                    from tier4_system_msgs.srv import ChangeOperationMode
                    self.ChangeOperationMode, self.cli_mode = ChangeOperationMode, None
                if self.cli_mode is None and el > 2.0:
                    names = [(s_, t) for s_, t in self.get_service_names_and_types() if "change_operation_mode" in s_]
                    if names:
                        self.get_logger().info(f"operation mode services: {names}")
                        self.cli_mode = self.create_client(self.ChangeOperationMode, names[0][0])
                        self.t_state = time.monotonic()
                    elif self.n % 100 == 0:
                        self.get_logger().info("no change_operation_mode service yet")
                if self.cli_mode is not None and (self.cli_mode.service_is_ready() or el > 6.0) and el > 2.0:
                    req = self.ChangeOperationMode.Request()
                    req.mode = 2            # AUTONOMOUS
                    self.mode_future = self.cli_mode.call_async(req)
                    self.t_state = time.monotonic()
                    self.get_logger().info(f"operation mode AUTONOMOUS requested (ready={self.cli_mode.service_is_ready()})")
            elif self.mode_future.done():
                r = self.mode_future.result()
                self.get_logger().info(f"mode response: success={r.status.success} code={r.status.code} '{r.status.message}'")
                self.state = "done"          # one attempt per route: the bag drives the car, engagement is not needed for the chains
                self.mode_future = None
            elif el > 8.0:
                self.get_logger().info("mode request: no response in 8 s, giving up for this route")
                self.mode_future, self.state = None, "done"


def main():
    rclpy.init(args=["--ros-args", "-p", "use_sim_time:=true"])
    n = Route()
    t0 = time.monotonic()
    while rclpy.ok() and time.monotonic() - t0 < run_s:
        rclpy.spin_once(n, timeout_sec=0.1)
    n.get_logger().info(f"end: jumps {n.jumps}, routes ok {n.routes_ok}, goal {n.goal}")
    rclpy.shutdown()


if __name__ == "__main__":
    main()
