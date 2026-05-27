#!/usr/bin/env python3
"""
TSN E2E Latency Demo: Job-level chain analysis with multi-hop scheduling.

This script demonstrates TSN 802.1Qbv gate-controlled scheduling for
automotive multi-hop task chains with job-level origin tracking.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make `from tsn_e2e_demo.*` resolvable when running this script directly
# from inside the tsn_e2e_demo/ folder.
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tsn_e2e_demo.scenarios import SCENARIOS
from tsn_e2e_demo.simulation import (
    schedule_scenario,
    analyze_chain_instances,
    print_chain_analysis,
)
from tsn_e2e_demo.analysis import calculate_hyperperiod
from tsn_e2e_demo.visualization import build_network_layers, plot_schedule


def run_scenario(scenario_name: str = "automotive", show_plot: bool = True) -> None:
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

    network_layers = build_network_layers(platform, streams)

    if network_layers:
        plot_schedule(
            jobs_by_task,
            frames_by_stream,
            tasks,
            streams,
            list(tasks.keys()),
            network_layers=network_layers,
            chains=chains,
            chain_analysis=analysis,
            time_window=(0.0, horizon_ms),
            title=f"Task Schedule & Data Flow with Job-Level Chains ({scenario_name})",
            show_plot=show_plot,
        )
    
    print(f"\n{'='*100}")
    print("SIMULATION COMPLETE")
    print(f"{'='*100}\n")


def main():
    """Main entry point."""
    scenario_name = "automotive"
    show_plot = True

    for arg in sys.argv[1:]:
        if arg == "--no-plot":
            show_plot = False
        else:
            scenario_name = arg

    if scenario_name not in SCENARIOS:
        available = ", ".join(sorted(SCENARIOS.keys()))
        raise SystemExit(f"Unknown scenario '{scenario_name}'. Available scenarios: {available}")

    run_scenario(scenario_name=scenario_name, show_plot=show_plot)


if __name__ == "__main__":
    main()
