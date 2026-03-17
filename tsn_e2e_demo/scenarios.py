"""Scenario definitions for TSN E2E demo.

This module defines realistic automotive scenarios with platform topology,
task configurations, and multi-hop chains.
"""

from __future__ import annotations

from .models import (
    TaskSpec, StreamSpec, GateSchedule, ChainSpec,
    EndSystem, Link, Switch, Platform
)
from .dual_switch_two_ecu_spec import SCENARIO_SPEC as DUAL_SWITCH_TWO_ECU_SPEC


def build_automotive_camera_perception_scenario() -> tuple:
    """Build a multi-chain automotive scenario on four end systems.

    Chains:
      Chain A: VisionCapture -> VisionFusion -> Planning
      Chain B: RadarCapture  -> RadarFusion  -> Tracking

    End systems (all connected to the TSN switch):
      ES1 (Vision), ES2 (Fusion), ES3 (Planning/Tracking), ES4 (Radar)

    Returns:
        Tuple of (platform, tasks, streams, chains)
    """

    tasks = {
        # Chain A
        "Cam": TaskSpec(
            name="Cam",
            es="ES1",
            compute_unit="CPU1",
            period_ms=25.0,
            wcet_ms=8.0,
            offset_ms=0.0,
        ),
        "Perc": TaskSpec(
            name="Perc",
            es="ES2",
            compute_unit="GPU1",
            period_ms=50.0,
            wcet_ms=12.0,
            offset_ms=0.0,
        ),
        "Plan": TaskSpec(
            name="Plan",
            es="ES2",
            compute_unit="CPU2",
            period_ms=75.0,
            wcet_ms=15.0,
            offset_ms=0.0,
        ),

        # Chain B
        "Radar": TaskSpec(
            name="Radar",
            es="ES1",
            compute_unit="CPU1",
            period_ms=50.0,
            wcet_ms=5.0,
            offset_ms=0.0,
        ),
        "Local": TaskSpec(
            name="Local",
            es="ES2",
            compute_unit="GPU2",
            period_ms=25.0,
            wcet_ms=10.0,
            offset_ms=0.0,
        ),
        "Tracking": TaskSpec(
            name="Tracking",
            es="ES2",
            compute_unit="CPU2",
            period_ms=50.0,
            wcet_ms=10.0,
            offset_ms=0.0,
        ),
    }

    streams = {
        # Chain A streams
        "cam_perc": StreamSpec(
            name="cam_perc",
            producer_task="Cam",
            consumer_task="Perc",
            src_es="ES1",
            dst_es="ES2",
            queue=0,
            size_bytes=1200*400,
        ),
        "perc_plan": StreamSpec(
            name="perc_plan",
            producer_task="Perc",
            consumer_task="Plan",
            src_es="ES2",
            dst_es="ES2",
            queue=0,
            size_bytes=900,
        ),

        # Chain B streams
        "radar_local": StreamSpec(
            name="radar_local",
            producer_task="Radar",
            consumer_task="Local",
            src_es="ES1",
            dst_es="ES2",
            queue=1,
            size_bytes=600,
        ),
        "local_tracking": StreamSpec(
            name="local_tracking",
            producer_task="Local",
            consumer_task="Tracking",
            src_es="ES2",
            dst_es="ES2",
            queue=1,
            size_bytes=500,
        ),
    }

    chains = [
        ChainSpec(
            name="Chain A (Vision)",
            streams=["cam_perc", "perc_plan"],
            tasks=["Cam", "Perc", "Plan"],
        ),
        ChainSpec(
            name="Chain B (Radar)",
            streams=["radar_local", "local_tracking"],
            tasks=["Radar", "Local", "Tracking"],
        ),
    ]

    end_systems = {
        "ES1": EndSystem(name="ES1", compute_units=["CPU1"]),
        "ES2": EndSystem(name="ES2", compute_units=["GPU1", "GPU2", "CPU2"]),
    }

    # Topology: Each ES connects to Switch via ingress and egress links
    links = [
        # Ingress links (ES -> Switch)
        Link(src="ES1", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="ES2", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        
        # Egress links (Switch -> ES)
        Link(src="Switch", dst="ES1", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="Switch", dst="ES2", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
    ]

    switch = Switch(
        egress_schedules={
            "ES2": GateSchedule(
                cycle_ms=4.0,
                open_intervals={
                    0: [(0.0, 1.0)],
                    1: [(3.0, 4.0)],
                },
            ),
        },
    )

    platform = Platform(
        end_systems=end_systems,
        switch=switch,
        links=links,
    )

    return platform, tasks, streams, chains


def build_simple_two_task_scenario() -> tuple:
    """Build a simple 2-task scenario for testing.
    
    Timing:
    - Task1 job 0: starts 0ms, finishes 5ms
    - Stream arrives at Task2 ES around 7ms (transmission + propagation)
    - Task2 job 0: starts 15ms (after data arrives), finishes 25ms
    
    Returns:
        Tuple of (platform, tasks, streams, chains)
    """
    
    tasks = {
        "Task1": TaskSpec(
            name="Task1",
            es="ES1",
            compute_unit="CPU1",
            period_ms=50.0,
            wcet_ms=5.0,
            offset_ms=0.0,
        ),
        "Task2": TaskSpec(
            name="Task2",
            es="ES2",
            compute_unit="CPU2",
            period_ms=50.0,
            wcet_ms=10.0,
            #offset_ms=15.0,       # Start after data arrives
            offset_ms= 0.0,
        ),
    }
    
    streams = {
        "Stream1": StreamSpec(
            name="Stream1",
            producer_task="Task1",
            consumer_task="Task2",
            src_es="ES1",
            dst_es="ES2",
            queue=0,
            size_bytes=500,
        ),
    }
    
    chains = [
        ChainSpec(
            name="Simple_Chain",
            streams=["Stream1"],
            tasks=["Task1", "Task2"],
        ),
    ]
    
    end_systems = {
        "ES1": EndSystem(name="ES1", compute_units=["CPU1"]),
        "ES2": EndSystem(name="ES2", compute_units=["CPU2"]),
    }
    
    # Topology: Each ES connects to Switch via ingress and egress links
    links = [
        # Ingress links (ES -> Switch)
        Link(src="ES1", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="ES2", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        
        # Egress links (Switch -> ES)
        Link(src="Switch", dst="ES1", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="Switch", dst="ES2", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
    ]
    
    switch = Switch(
        egress_schedules={
            "ES2": GateSchedule(
                cycle_ms=10.0,
                open_intervals={
                    0: [(2.0, 4.0), (7.0, 9.0)],
                },
            ),
        },
    )
    
    platform = Platform(
        end_systems=end_systems,
        switch=switch,
        links=links,
    )
    
    return platform, tasks, streams, chains


def build_zonal_autonomous_scenario() -> tuple:
    """Build the 9-task zonal autonomous-driving scenario.

    Platform intent (from discussion):
      - 5 ECUs: front_left, front_right, rear_left, rear_right, hpc
      - hpc has two GPUs and three CPUs
      - all other ECUs have one CPU each
      - 4 TSN queues

    Note:
      The current simulator models one logical TSN switch object. We encode the
      discussed dual-zonal-switch architecture as an equivalent logical switch
      with per-destination gate schedules and 1 Gbps links.
    """

    tasks = {
        # Edge ECUs
        "GPS": TaskSpec(
            name="GPS",
            es="rear_left",
            compute_unit="cpu_rl",
            period_ms=50.0,
            wcet_ms=7.0,
            offset_ms=0.0,
        ),
        "Lidar": TaskSpec(
            name="Lidar",
            es="front_right",
            compute_unit="cpu_fr",
            period_ms=50.0,
            wcet_ms=12.0,
            offset_ms=0.0,
        ),
        "Camera": TaskSpec(
            name="Camera",
            es="front_left",
            compute_unit="cpu_fl",
            period_ms=25.0,
            wcet_ms=2.0,
            offset_ms=0.0,
        ),
        "Control": TaskSpec(
            name="Control",
            es="rear_right",
            compute_unit="cpu_rr",
            period_ms=10.0,
            wcet_ms=4.5,
            offset_ms=0.0,
        ),

        # HPC
        "Localization": TaskSpec(
            name="Localization",
            es="hpc",
            compute_unit="gpu0",
            period_ms=50.0,
            wcet_ms=28.0,
            offset_ms=0.0,
        ),
        "Detection": TaskSpec(
            name="Detection",
            es="hpc",
            compute_unit="gpu1",
            period_ms=50.0,
            wcet_ms=28.0,
            offset_ms=0.0,
        ),
        "Fusion": TaskSpec(
            name="Fusion",
            es="hpc",
            compute_unit="cpu0",
            period_ms=50.0,
            wcet_ms=25.0,
            offset_ms=0.0,
        ),
        "EKF": TaskSpec(
            name="EKF",
            es="hpc",
            compute_unit="cpu1",
            period_ms=10.0,
            wcet_ms=6.5,
            offset_ms=0.0,
        ),
        "Planner": TaskSpec(
            name="Planner",
            es="hpc",
            compute_unit="cpu2",
            period_ms=10.0,
            wcet_ms=5.0,
            offset_ms=0.0,
        ),
    }

    streams = {
        # Cross-ECU streams
        "camera_detection": StreamSpec(
            name="camera_detection",
            producer_task="Camera",
            consumer_task="Detection",
            src_es="front_left",
            dst_es="hpc",
            queue=3,
            size_bytes=1_500_000,
        ),
        "lidar_localization": StreamSpec(
            name="lidar_localization",
            producer_task="Lidar",
            consumer_task="Localization",
            src_es="front_right",
            dst_es="hpc",
            queue=3,
            size_bytes=180_000,
        ),
        "gps_localization": StreamSpec(
            name="gps_localization",
            producer_task="GPS",
            consumer_task="Localization",
            src_es="rear_left",
            dst_es="hpc",
            queue=1,
            size_bytes=200,
        ),
        "planner_control": StreamSpec(
            name="planner_control",
            producer_task="Planner",
            consumer_task="Control",
            src_es="hpc",
            dst_es="rear_right",
            queue=0,
            size_bytes=3_072,
        ),

        # Same-ES streams (instant in this simulator)
        "detection_fusion": StreamSpec(
            name="detection_fusion",
            producer_task="Detection",
            consumer_task="Fusion",
            src_es="hpc",
            dst_es="hpc",
            queue=2,
            size_bytes=24_576,
        ),
        "localization_ekf": StreamSpec(
            name="localization_ekf",
            producer_task="Localization",
            consumer_task="EKF",
            src_es="hpc",
            dst_es="hpc",
            queue=1,
            size_bytes=1_024,
        ),
        "fusion_planner": StreamSpec(
            name="fusion_planner",
            producer_task="Fusion",
            consumer_task="Planner",
            src_es="hpc",
            dst_es="hpc",
            queue=2,
            size_bytes=8_192,
        ),
        "ekf_planner": StreamSpec(
            name="ekf_planner",
            producer_task="EKF",
            consumer_task="Planner",
            src_es="hpc",
            dst_es="hpc",
            queue=1,
            size_bytes=512,
        ),
    }

    chains = [
        ChainSpec(
            name="Vision Chain",
            streams=["camera_detection", "detection_fusion"],
            tasks=["Camera", "Detection", "Fusion"],
        ),
        ChainSpec(
            name="GPS Localization-Control Chain",
            streams=["gps_localization", "localization_ekf", "ekf_planner", "planner_control"],
            tasks=["GPS", "Localization", "EKF", "Planner", "Control"],
        ),
        ChainSpec(
            name="Lidar Localization-Control Chain",
            streams=["lidar_localization", "localization_ekf", "ekf_planner", "planner_control"],
            tasks=["Lidar", "Localization", "EKF", "Planner", "Control"],
        ),
        ChainSpec(
            name="Vision Planning-Control Chain",
            streams=["camera_detection", "detection_fusion", "fusion_planner", "planner_control"],
            tasks=["Camera", "Detection", "Fusion", "Planner", "Control"],
        ),
    ]

    end_systems = {
        "front_left": EndSystem(name="front_left", compute_units=["cpu_fl"]),
        "front_right": EndSystem(name="front_right", compute_units=["cpu_fr"]),
        "rear_left": EndSystem(name="rear_left", compute_units=["cpu_rl"]),
        "rear_right": EndSystem(name="rear_right", compute_units=["cpu_rr"]),
        "hpc": EndSystem(name="hpc", compute_units=["gpu0", "gpu1", "cpu0", "cpu1", "cpu2"]),
    }

    links = [
        # Ingress links (ES -> Switch)
        Link(src="front_left", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="front_right", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="rear_left", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="rear_right", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="hpc", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        # Egress links (Switch -> ES)
        Link(src="Switch", dst="front_left", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="Switch", dst="front_right", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="Switch", dst="rear_left", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="Switch", dst="rear_right", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="Switch", dst="hpc", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
    ]

    always_open_4q = {
        0: [(0.0, 10.0)],
        1: [(0.0, 10.0)],
        2: [(0.0, 10.0)],
        3: [(0.0, 10.0)],
    }
    switch = Switch(
        egress_schedules={
            "hpc": GateSchedule(cycle_ms=10.0, open_intervals=always_open_4q),
            "rear_right": GateSchedule(cycle_ms=10.0, open_intervals=always_open_4q),
        },
    )

    platform = Platform(end_systems=end_systems, switch=switch, links=links)

    return platform, tasks, streams, chains


def build_dual_switch_two_ecu_scenario() -> tuple:
    """Build the executable two-ECU, two-switch scenario.

    Physical topology:
      ECU1 -> Switch1 -> Switch2 -> ECU2

    Chains:
      Camera -> Perception -> Planning
      Radar -> Localization -> Planning
    """

    spec = DUAL_SWITCH_TWO_ECU_SPEC

    tasks = {
        entry["name"]: TaskSpec(
            name=entry["name"],
            es=entry["ecu"],
            compute_unit=entry["compute_unit"],
            period_ms=entry["period_ms"],
            wcet_ms=entry["wcet_ms"],
            offset_ms=entry["offset_ms"],
        )
        for entry in spec["tasks"]
    }

    streams = {
        entry["name"]: StreamSpec(
            name=entry["name"],
            producer_task=entry["producer"],
            consumer_task=entry["consumer"],
            src_es=entry["src"],
            dst_es=entry["dst"],
            queue=0 if entry["queue"] is None else entry["queue"],
            size_bytes=entry["size_bytes"],
        )
        for entry in spec["streams"]
    }

    chains = [
        ChainSpec(
            name=entry["name"],
            streams=entry["streams"],
            tasks=entry["tasks"],
        )
        for entry in spec["chains"]
    ]

    end_systems = {
        "ECU1": EndSystem(name="ECU1", compute_units=spec["compute_units"]["ECU1"]),
        "ECU2": EndSystem(name="ECU2", compute_units=spec["compute_units"]["ECU2"]),
    }

    links = [
        Link(src="ECU1", dst="Switch1", bandwidth_mbps=spec["link_bandwidth_mbps"], prop_delay_ms=0.05),
        Link(src="Switch1", dst="Switch2", bandwidth_mbps=spec["link_bandwidth_mbps"], prop_delay_ms=0.05),
        Link(src="Switch2", dst="ECU2", bandwidth_mbps=spec["link_bandwidth_mbps"], prop_delay_ms=0.05),
    ]

    switches = {
        "Switch1": Switch(
            name="Switch1",
            egress_schedules={
                "Switch2": GateSchedule(
                    cycle_ms=spec["gate_cycle_ms"],
                    open_intervals=spec["gate_windows"],
                )
            },
        ),
        "Switch2": Switch(
            name="Switch2",
            egress_schedules={
                "ECU2": GateSchedule(
                    cycle_ms=spec["gate_cycle_ms"],
                    open_intervals=spec["gate_windows"],
                )
            },
        ),
    }

    platform = Platform(
        end_systems=end_systems,
        links=links,
        switches=switches,
    )

    return platform, tasks, streams, chains


SCENARIOS = {
    "automotive": build_automotive_camera_perception_scenario,
    "simple": build_simple_two_task_scenario,
    "zonal": build_zonal_autonomous_scenario,
    "dual_switch_two_ecu": build_dual_switch_two_ecu_scenario,
}
