"""Scenario definitions for TSN E2E demo.

This module defines realistic automotive scenarios with platform topology,
task configurations, and multi-hop chains.
"""

from __future__ import annotations

from .models import (
    TaskSpec, StreamSpec, GateSchedule, ChainSpec,
    EndSystem, Link, Switch, Platform
)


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
            compute_unit="CPU_V1",
            period_ms= 25.0,
            wcet_ms=8.0,
            offset_ms=0.0,
        ),
        "Perc": TaskSpec(
            name="Perc",
            es="ES2",
            compute_unit="GPU_F1",
            period_ms=50.0,
            wcet_ms=12.0,
            offset_ms=20.0,
        ),
        "Plan": TaskSpec(
            name="Plan",
            es="ES3",
            compute_unit="CPU_P1",
            period_ms=75.0,
            wcet_ms=15.0,
            offset_ms=40.0,
        ),

        # Chain B
        "Radar": TaskSpec(
            name="Radar",
            es="ES4",
            compute_unit="CPU_R1",
            period_ms=50.0,
            wcet_ms=5.0,
            offset_ms=0.0,
        ),
        "Local": TaskSpec(
            name="Local",
            es="ES2",
            compute_unit="GPU_F2",
            period_ms=25.0,
            wcet_ms=10.0,
            offset_ms=10.0,
        ),
        "Tracking": TaskSpec(
            name="Tracking",
            es="ES3",
            compute_unit="CPU_T1",
            period_ms=50.0,
            wcet_ms=10.0,
            offset_ms=25.0,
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
            size_bytes=1200*100,
        ),
        "perc_plan": StreamSpec(
            name="perc_plan",
            producer_task="Perc",
            consumer_task="Plan",
            src_es="ES2",
            dst_es="ES3",
            queue=0,
            size_bytes=900,
        ),

        # Chain B streams
        "radar_local": StreamSpec(
            name="radar_local",
            producer_task="Radar",
            consumer_task="Local",
            src_es="ES4",
            dst_es="ES2",
            queue=1,
            size_bytes=600,
        ),
        "local_tracking": StreamSpec(
            name="local_tracking",
            producer_task="Local",
            consumer_task="Tracking",
            src_es="ES2",
            dst_es="ES3",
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
        "ES1": EndSystem(name="ES1", compute_units=["CPU_V1"]),
        "ES2": EndSystem(name="ES2", compute_units=["GPU_F1", "GPU_F2"]),
        "ES3": EndSystem(name="ES3", compute_units=["CPU_P1", "CPU_T1"]),
        "ES4": EndSystem(name="ES4", compute_units=["CPU_R1"]),
    }

    # Topology: Each ES connects to Switch via ingress and egress links
    links = [
        # Ingress links (ES -> Switch)
        Link(src="ES1", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="ES2", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="ES3", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="ES4", dst="Switch", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        
        # Egress links (Switch -> ES)
        Link(src="Switch", dst="ES1", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="Switch", dst="ES2", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="Switch", dst="ES3", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
        Link(src="Switch", dst="ES4", bandwidth_mbps=1000.0, prop_delay_ms=0.05),
    ]

    switch = Switch(
        egress_schedules={
            "ES2": GateSchedule(
                cycle_ms=10.0,
                open_intervals={
                    0: [(1.0, 3.0), (6.0, 8.0)],
                    1: [(3.0, 5.0), (8.0, 9.5)],
                },
            ),
            "ES3": GateSchedule(
                cycle_ms=10.0,
                open_intervals={
                    0: [(1.5, 3.5), (6.5, 8.5)],
                    1: [(3.5, 5.5), (8.5, 9.8)],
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
            offset_ms=15.0,       # Start after data arrives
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


SCENARIOS = {
    "automotive": build_automotive_camera_perception_scenario,
    "simple": build_simple_two_task_scenario,
}
