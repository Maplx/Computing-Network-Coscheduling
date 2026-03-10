#!/usr/bin/env python3
"""
TSN E2E Latency Demo: Job-level chain analysis with multi-hop scheduling.

This script demonstrates TSN 802.1Qbv gate-controlled scheduling for
automotive multi-hop task chains with job-level origin tracking.
"""

from __future__ import annotations

from tsn_e2e_demo.scenarios import SCENARIOS
from tsn_e2e_demo.simulation import (
    schedule_scenario,
    analyze_chain_instances,
    print_chain_analysis,
)
from tsn_e2e_demo.analysis import calculate_hyperperiod
from tsn_e2e_demo.visualization import plot_schedule


def run_scenario(scenario_name: str = "automotive") -> None:
    """Run a complete scenario with scheduling and analysis.
    
    Args:
        scenario_name: Name of scenario ("automotive" or "simple")
    """
    
    # Get scenario builder function and call it
    scenario_builder = SCENARIOS[scenario_name]
    platform, tasks, streams, chains = scenario_builder()
    
    print(f"\n{'='*100}")
    print(f"Scenario: {scenario_name.upper()}")
    print(f"{'='*100}")
    
    # Calculate horizon (time limit for job generation)
    periods = [t.period_ms for t in tasks.values()]
    hyperperiod = calculate_hyperperiod(periods) *1
    horizon_ms = hyperperiod * 1  # Simulate for 1 hyperperiod
    
    print(f"\nHyperperiod: {hyperperiod:.1f} ms")
    print(f"Horizon: {horizon_ms:.1f} ms")
    print(f"Number of tasks: {len(tasks)}")
    print(f"Number of streams: {len(streams)}")
    print(f"Number of chains: {len(chains)}")
    
    print(f"\nTasks:")
    for task_name, task in tasks.items():
        print(f"  {task_name}: period={task.period_ms}ms, wcet={task.wcet_ms}ms, "
              f"offset={task.offset_ms}ms, es={task.es}, compute_unit={task.compute_unit}")
    
    print(f"\nChains:")
    for chain in chains:
        print(f"  {chain.name}: {' -> '.join(chain.tasks)}")
    
    print(f"\n{'='*100}")
    print("SCHEDULING IN PROGRESS...")
    print(f"{'='*100}")
    
    # Run the scheduler (returns both jobs and frames)
    jobs_by_task, all_frames = schedule_scenario(
        platform=platform,
        tasks=tasks,
        streams=streams,
        chains=chains,
        horizon_ms=horizon_ms,
    )
    
    print(f"Scheduling complete!")
    print(f"Generated jobs per task:")
    for task_name, jobs in jobs_by_task.items():
        print(f"  {task_name}: {len(jobs)} job instances")
    print(f"Generated {len(all_frames)} frame objects total")
    
    print(f"\n{'='*100}")
    print("JOB-LEVEL CHAIN ANALYSIS")
    print(f"{'='*100}")
    
    # Analyze job-level chain instances
    analysis = analyze_chain_instances(
        platform=platform,
        tasks=tasks,
        streams=streams,
        chains=chains,
        jobs_by_task=jobs_by_task,
        all_frames=all_frames,
    )
    
    # Print analysis
    print_chain_analysis(analysis, jobs_by_task=jobs_by_task, chains=chains)

    frames_by_stream = {}
    for fr in all_frames:
        frames_by_stream.setdefault(fr.stream, []).append(fr)

    egress_schedules = platform.switch.egress_schedules
    egress_schedule = next(iter(egress_schedules.values())) if egress_schedules else None

    if egress_schedule is not None:
        plot_schedule(
            jobs_by_task,
            frames_by_stream,
            tasks,
            streams,
            list(tasks.keys()),
            egress_schedule,
            chains=chains,
            chain_analysis=analysis,
            time_window=(0.0, horizon_ms),
            title=f"Task Schedule & Data Flow with Job-Level Chains ({scenario_name})",
        )
    
    print(f"\n{'='*100}")
    print("SIMULATION COMPLETE")
    print(f"{'='*100}\n")


def main():
    """Main entry point."""
    # Run automotive scenario
    run_scenario(scenario_name="automotive")
    
    # Optionally run simple scenario
    # run_scenario(scenario_name="simple")


if __name__ == "__main__":
    main()
