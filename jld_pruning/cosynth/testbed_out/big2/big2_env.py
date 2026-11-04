#!/usr/bin/env python3
"""BIG2 environment helper (runs inside the Autoware container, plain rclpy, not scheduled).
  big2_env.py --poses=/exp/distributed_tt/map/poses.json --run=<s> [--engage] [--no-initpose] [--no-route]
Publishes at 10 Hz what the shipped planners insist on but the harness does not provide:
  /tt/none_pc        sensor_msgs/PointCloud2       empty (no ground points)
  /tt/none_grid      nav_msgs/OccupancyGrid        all free, 40 m x 40 m around the route start
  /tt/none_signals   autoware_perception_msgs/TrafficLightGroupArray   empty
  /planning/scenario_planning/max_velocity_default   tier4_planning_msgs/VelocityLimit (transient local, once)
and once, in order: /initialpose (the vehicle at the route start; waits until the simulator subscribes),
the route (service /tt/set_waypoint_route of the mission planner, goal = route end; waits for odometry),
and with --engage the operation mode AUTONOMOUS via /system/operation_mode/change_operation_mode."""
import json, math, sys, time
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from geometry_msgs.msg import PoseWithCovarianceStamped, Pose
from nav_msgs.msg import OccupancyGrid, Odometry
from sensor_msgs.msg import PointCloud2, PointField
from autoware_perception_msgs.msg import TrafficLightGroupArray
from tier4_planning_msgs.msg import VelocityLimit
from tier4_planning_msgs.srv import SetWaypointRoute

args = dict(a.split("=", 1) if "=" in a else (a, "1") for a in sys.argv[1:])
poses = json.load(open(args.get("--poses", "/exp/distributed_tt/map/poses.json")))
run_s = float(args.get("--run", "60"))
engage = "--engage" in args


def pose(d):
    p = Pose()
    p.position.x, p.position.y, p.position.z = float(d["x"]), float(d["y"]), 0.0
    p.orientation.z, p.orientation.w = math.sin(d["yaw"] / 2), math.cos(d["yaw"] / 2)
    return p


class Env(Node):
    def __init__(self):
        super().__init__("big2_env")
        tl = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.pub_pc = self.create_publisher(PointCloud2, "/tt/none_pc", 1)
        self.pub_grid = self.create_publisher(OccupancyGrid, "/tt/none_grid", 1)
        self.pub_sig = self.create_publisher(TrafficLightGroupArray, "/tt/none_signals", 1)
        self.pub_vlim = self.create_publisher(VelocityLimit, "/planning/scenario_planning/max_velocity_default", tl)
        self.pub_init = self.create_publisher(PoseWithCovarianceStamped, "/initialpose", 1)
        self.odom = None
        self.create_subscription(Odometry, "/localization/kinematic_state", self._odom, 1)
        # laps: when the mission planner reports ARRIVED the vehicle is put back to the route start (initialpose),
        # the route is requested again and AUTONOMOUS re-requested if needed -> continuous driving for long runs
        from autoware_adapi_v1_msgs.msg import RouteState, OperationModeState
        self.RouteState, self.OperationModeState = RouteState, OperationModeState
        self.route_state, self.t_arrived, self.op_mode, self.lap = None, None, None, 0
        self.create_subscription(RouteState, "/planning/mission_planning/state", self._route_state, tl)
        self.create_subscription(OperationModeState, "/system/operation_mode/state", self._op_mode, tl)
        self.cli = self.create_client(SetWaypointRoute, "/tt/set_waypoint_route")
        self.state = "init" if "--no-initpose" not in args else ("route" if "--no-route" not in args else "engage" if engage else "done")
        self.t_state = time.monotonic()
        self.route_future = None
        self.mode_future = None
        v = VelocityLimit()
        v.stamp = self.get_clock().now().to_msg()
        v.max_velocity = 11.1
        self.pub_vlim.publish(v)
        self.timer = self.create_timer(0.1, self.tick)
        self.n = 0

    def _odom(self, m):
        self.odom = m

    def _publish_initialpose(self, now):
        m = PoseWithCovarianceStamped()
        m.header.stamp, m.header.frame_id = now, "map"
        m.pose.pose = pose(poses["initial"])
        m.pose.covariance[0] = m.pose.covariance[7] = 0.25
        m.pose.covariance[35] = 0.07
        self.pub_init.publish(m)
        self.get_logger().info(f"initialpose published at {poses['initial']['x']:.1f},{poses['initial']['y']:.1f}")

    def _route_state(self, m):
        if m.state == self.RouteState.ARRIVED and self.route_state != self.RouteState.ARRIVED:
            self.t_arrived = time.monotonic()
        self.route_state = m.state

    def _op_mode(self, m):
        self.op_mode = m.mode

    def tick(self):
        now = self.get_clock().now().to_msg()
        # the dummies are stamped 50 ms in the PAST: the planners look up the map->base_link transform at the
        # pointcloud / grid stamp with a 10 ms timeout, and the simulator's transform (its job times 0/25/50/75 ms)
        # is older than a "now" stamp whenever this timer fires between 0 and 20 ms of the cycle -> a full 10 ms
        # wait in EVERY bvp job (run TBBIG2_7: constant 10.85 ms; bpp +3 ms, mvp +2 ms), or none, by timer phase
        past = self.get_clock().now() - rclpy.duration.Duration(seconds=0.05)
        past = past.to_msg()
        pc = PointCloud2()
        pc.header.stamp, pc.header.frame_id = past, "base_link"
        pc.height, pc.width, pc.is_dense, pc.point_step, pc.row_step = 1, 0, True, 16, 0
        pc.fields = [PointField(name=n, offset=o, datatype=PointField.FLOAT32, count=1) for n, o in (("x", 0), ("y", 4), ("z", 8))]
        self.pub_pc.publish(pc)
        g = OccupancyGrid()
        g.header.stamp, g.header.frame_id = past, "map"
        g.info.map_load_time = past
        g.info.resolution, g.info.width, g.info.height = 0.5, 80, 80
        g.info.origin.position.x = poses["initial"]["x"] - 20.0
        g.info.origin.position.y = poses["initial"]["y"] - 20.0
        g.info.origin.orientation.w = 1.0
        g.data = [0] * (80 * 80)
        self.pub_grid.publish(g)
        s = TrafficLightGroupArray()
        s.stamp = now
        self.pub_sig.publish(s)
        self.n += 1
        el = time.monotonic() - self.t_state
        if self.state == "init":
            # the pose is re-published every 2 s until odometry flows: across hosts the first reliable sample after
            # discovery was lost once and the simulator stayed uninitialised for 100 s (run TBBIG2_3)
            if self.odom is not None and self.lap == 0 and getattr(self, "n_init", 0) > 0:
                self.get_logger().info("odometry flows: simulator initialised")
                self.state, self.t_state = ("route" if "--no-route" not in args else "engage" if engage else "done"), time.monotonic()
            elif self.pub_init.get_subscription_count() > 0 and el > 1.0 and (self.n % 20 == 0):
                self._publish_initialpose(now)
                self.n_init = getattr(self, "n_init", 0) + 1
            elif self.n % 50 == 0:
                self.get_logger().info("waiting for the simulator to subscribe /initialpose")
        elif self.state == "route":
            if self.route_future is None:
                if self.odom is not None and self.cli.service_is_ready() and el > 2.0:
                    req = SetWaypointRoute.Request()
                    req.header.stamp, req.header.frame_id = now, "map"
                    req.goal_pose = pose(poses["goal"])
                    req.allow_modification = False
                    self.route_future = self.cli.call_async(req)
                    self.get_logger().info("route requested")
                elif self.n % 50 == 0:
                    self.get_logger().info(f"waiting: odom {self.odom is not None}, route service {self.cli.service_is_ready()}")
            elif self.route_future.done():
                r = self.route_future.result()
                self.get_logger().info(f"route response: success={r.status.success} code={r.status.code} '{r.status.message}'")
                if r.status.success:
                    self.state, self.t_state = ("engage" if engage else "done"), time.monotonic()
                else:
                    self.route_future = None
                    self.t_state = time.monotonic()
        elif self.state == "done":
            # arrival detected from the odometry itself (the mission planner's ARRIVED state never came in run B6):
            # within 1.5 m of the goal and stopped for 2 s -> the vehicle is put back to the route start.  The route
            # stays set (same lanelets), so the planners simply drive it again; no re-route / re-engage needed.
            if self.odom is not None and self.n % 50 == 0:
                p = self.odom.pose.pose.position
                self.get_logger().info(f"ego x={p.x:.2f} y={p.y:.2f} v={self.odom.twist.twist.linear.x:.2f} "
                                       f"goal dist {math.hypot(p.x - poses['goal']['x'], p.y - poses['goal']['y']):.1f} m lap {self.lap}")
            if self.odom is not None and el > 8.0:
                p = self.odom.pose.pose.position
                d = math.hypot(p.x - poses["goal"]["x"], p.y - poses["goal"]["y"])
                if d < 12.0 and abs(self.odom.twist.twist.linear.x) < 0.2:     # the controller stopped 2-10 m before the goal (runs 7/8)
                    if self.t_arrived is None:
                        self.t_arrived = time.monotonic()
                    elif time.monotonic() - self.t_arrived > 2.0:
                        self.lap += 1
                        m = PoseWithCovarianceStamped()
                        m.header.stamp, m.header.frame_id = now, "map"
                        m.pose.pose = pose(poses["initial"])
                        m.pose.covariance[0] = m.pose.covariance[7] = 0.25
                        m.pose.covariance[35] = 0.07
                        self.pub_init.publish(m)
                        self.get_logger().info(f"arrived at the goal: lap {self.lap} done, vehicle put back to the route start")
                        self.t_arrived, self.t_state = None, time.monotonic()
                else:
                    self.t_arrived = None
        elif self.state == "engage":
            # always through the transition manager's service: the harness also publishes an AUTONOMOUS state message,
            # so the state topic alone cannot tell whether the vehicle was really engaged (run TBBIG2_2)
            if self.mode_future is None:
                if not hasattr(self, "cli_mode"):
                    # the transition manager's internal interface: tier4_system_msgs (request carries `mode`); the
                    # AD-API one (autoware_adapi_v1_msgs) has an empty request and lives in default_adapi, not here
                    from tier4_system_msgs.srv import ChangeOperationMode
                    self.ChangeOperationMode = ChangeOperationMode
                    self.cli_mode = None
                if self.cli_mode is None and el > 2.0:        # the service name is discovered (its node name is not fixed)
                    names = [(s, t) for s, t in self.get_service_names_and_types() if "change_operation_mode" in s]
                    if names:
                        self.get_logger().info(f"operation mode services: {names} (client type tier4_system_msgs/srv/ChangeOperationMode)")
                        self.cli_mode = self.create_client(self.ChangeOperationMode, names[0][0])
                        self.t_state = time.monotonic()
                    elif self.n % 50 == 0:
                        self.get_logger().info("no change_operation_mode service yet; services: " +
                                               " ".join(sorted(s for s, t in self.get_service_names_and_types() if "mode" in s or "route" in s)))
                if self.cli_mode is not None and (self.cli_mode.service_is_ready() or el > 6.0) and el > 2.0:
                    req = self.ChangeOperationMode.Request()
                    req.mode = 2            # AUTONOMOUS
                    self.mode_future = self.cli_mode.call_async(req)
                    self.t_state = time.monotonic()
                    self.get_logger().info(f"operation mode AUTONOMOUS requested (ready={self.cli_mode.service_is_ready()})")
                elif self.n % 50 == 0:
                    self.get_logger().info("waiting for the operation mode service")
            elif self.mode_future.done():
                r = self.mode_future.result()
                self.get_logger().info(f"mode response: success={r.status.success} code={r.status.code} '{r.status.message}'")
                if r.status.success:
                    self.state = "done"
                else:
                    self.mode_future = None
                    self.t_state = time.monotonic()
            elif el > 8.0:
                self.get_logger().info("mode request: no response in 8 s, retrying")
                self.mode_future = None
                self.t_state = time.monotonic()


def main():
    rclpy.init()
    n = Env()
    t0 = time.monotonic()
    while rclpy.ok() and time.monotonic() - t0 < run_s:
        rclpy.spin_once(n, timeout_sec=0.1)
    n.get_logger().info(f"exit after {run_s:.0f} s, state {n.state}")
    rclpy.shutdown()


if __name__ == "__main__":
    main()
