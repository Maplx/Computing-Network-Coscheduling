#!/usr/bin/env python3
"""Optimized scheduler demo: find best schedule for job-level chains and data age.

This script:
1. Loads the automotive scenario
2. Runs the optimizer to search for best schedules
3. Applies the best schedule to the platform
4. Displays and visualizes the optimized schedule
"""

from __future__ import annotations

from tsn_e2e_demo.scenarios import build_automotive_camera_perception_scenario
from tsn_e2e_demo.scheduler_optimizer import (
    search_schedules,
    print_results,
)
from tsn_e2e_demo.simulation import schedule_scenario, analyze_chain_instances
from tsn_e2e_demo.analysis import calculate_hyperperiod
from tsn_e2e_demo.visualization import plot_schedule
from tsn_e2e_demo.models import TaskSpec, StreamSpec, Platform, Switch


def apply_best_config(best_config, platform, tasks, streams):
    """Apply best config to create new platform, tasks, and streams."""
    # Create new tasks with optimized offsets
    tasks_optimized = {}
    for name, task in tasks.items():
        offset = best_config.task_offsets.get(name, task.offset_ms)
        tasks_optimized[name] = TaskSpec(
            name=task.name,
            es=task.es,
            compute_unit=task.compute_unit,
            period_ms=task.period_ms,
            wcet_ms=task.wcet_ms,
            offset_ms=offset,
        )
    
    # Create new streams with optimized queue assignments
    streams_optimized = {}
    for name, stream in streams.items():
        queue = best_config.stream_queues.get(name, stream.queue)
        streams_optimized[name] = StreamSpec(
            name=stream.name,
            producer_task=stream.producer_task,
            consumer_task=stream.consumer_task,
            src_es=stream.src_es,
            dst_es=stream.dst_es,
            queue=queue,
            size_bytes=stream.size_bytes,
        )
    
    # Create new platform with optimized gate schedule
    from tsn_e2e_demo.models import GateSchedule
    switch_optimized = Switch(
        egress_schedules={
            "ES2": GateSchedule(
                cycle_ms=best_config.cycle_ms,
                open_intervals=best_config.queue_windows,
            ),
        },
    )
    platform_optimized = Platform(
        end_systems=platform.end_systems,
        switch=switch_optimized,
        links=platform.links,
    )
    
    return platform_optimized, tasks_optimized, streams_optimized


def run_optimized_demo():
    """Main optimizer demo entry point."""
    
    print(f"\n{'='*100}")
    print("SCHEDULER OPTIMIZER: Maximize Job-Level Chains & Minimize Data Age")
    print(f"{'='*100}\n")
    
    # Load automotive scenario
    platform, tasks, streams, chains = build_automotive_camera_perception_scenario()
    
    # Calculate horizon
    periods = [t.period_ms for t in tasks.values()]
    hyperperiod = calculate_hyperperiod(periods)
    horizon_ms = hyperperiod * 1  
    
    print(f"Hyperperiod: {hyperperiod:.1f} ms")
    print(f"Horizon: {horizon_ms:.1f} ms")
    print(f"Number of tasks: {len(tasks)}")
    print(f"Number of streams: {len(streams)}")
    print(f"Number of chains: {len(chains)}")
    
    print(f"\n{'='*100}")
    print("SEARCHING FOR OPTIMAL SCHEDULE...")
    print(f"{'='*100}\n")
    
    # Run optimizer
    results = search_schedules(
        platform=platform,
        tasks=tasks,
        streams=streams,
        chains=chains,
        horizon_ms=horizon_ms,
        num_candidates=None,  # Brute force, ignore this param
    )
    
    # Print top results
    print_results(results, top_k=5)
    
    # Select the true best-latency configuration among those with maximum
    # complete chains.
    max_complete_chains = max(m.complete_chains for m in results)
    top_chain_results = [m for m in results if m.complete_chains == max_complete_chains]
    selected_metrics = min(
        top_chain_results,
        key=lambda m: (m.avg_e2e_latency_ms, m.avg_data_age_ms),
    )
    selected_config = selected_metrics.config

    print(f"\n{'='*100}")
    print("SELECTED BEST-LATENCY CONFIG")
    print(f"{'='*100}\n")
    print(f"Max complete chains: {max_complete_chains}")
    print(f"Selected complete chains: {selected_metrics.complete_chains}")
    print(f"Selected avg E2E latency: {selected_metrics.avg_e2e_latency_ms:.2f} ms")
    print(f"Selected avg data age: {selected_metrics.avg_data_age_ms:.2f} ms")
    print(f"Selected producer fanout: {selected_metrics.max_producer_fanout}")

    print(f"\nQueue 0 window: {selected_config.queue_windows[0]}")
    print(f"Queue 1 window: {selected_config.queue_windows[1]}")
    print(f"\nTask offsets:")
    for task_name, offset in selected_config.task_offsets.items():
        print(f"  {task_name}: {offset:.2f} ms")
    print(f"\nStream queue assignments:")
    for stream_name, queue in selected_config.stream_queues.items():
        print(f"  {stream_name}: queue {queue}")

    # Apply selected configuration and schedule
    platform_opt, tasks_opt, streams_opt = apply_best_config(
        selected_config, platform, tasks, streams
    )
    
    print(f"\n{'='*100}")
    print("SCHEDULING WITH SELECTED CONFIGURATION...")
    print(f"{'='*100}\n")
    
    jobs_by_task, all_frames = schedule_scenario(
        platform=platform_opt,
        tasks=tasks_opt,
        streams=streams_opt,
        chains=chains,
        horizon_ms=horizon_ms,
    )
    
    print(f"Generated jobs per task:")
    for task_name, jobs in jobs_by_task.items():
        print(f"  {task_name}: {len(jobs)} job instances")
    
    # Analyze chain instances
    from tsn_e2e_demo.simulation import print_chain_analysis
    analysis = analyze_chain_instances(
        platform=platform_opt,
        tasks=tasks_opt,
        streams=streams_opt,
        chains=chains,
        jobs_by_task=jobs_by_task,
        all_frames=all_frames,
    )
    
    print(f"\n{'='*100}")
    print("JOB-LEVEL CHAIN ANALYSIS")
    print(f"{'='*100}")
    
    # Print detailed chain analysis
    print_chain_analysis(analysis, jobs_by_task=jobs_by_task, chains=chains)
    
    print(f"\n{'='*100}")
    print("BEST-LATENCY CONFIG VISUALIZATION")
    print(f"{'='*100}\n")
    
    # Prepare for visualization
    frames_by_stream = {}
    for fr in all_frames:
        frames_by_stream.setdefault(fr.stream, []).append(fr)

    egress_schedules = platform_opt.switch.egress_schedules
    egress_schedule = next(iter(egress_schedules.values())) if egress_schedules else None

    if egress_schedule is not None:
        plot_schedule(
            jobs_by_task,
            frames_by_stream,
            tasks_opt,
            streams_opt,
            list(tasks_opt.keys()),
            egress_schedule,
            chains=chains,
            chain_analysis=analysis,
            time_window=(0.0, horizon_ms),
            title="Best-Latency Configuration",
        )
    
    print(f"\n{'='*100}")
    print("OPTIMIZATION COMPLETE")
    print(f"{'='*100}\n")


if __name__ == "__main__":
    run_optimized_demo()
