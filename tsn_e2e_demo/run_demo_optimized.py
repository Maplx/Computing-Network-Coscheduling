#!/usr/bin/env python3
"""Optimized scheduler demo: find best schedule for job-level chains and data age.

This script:
1. Loads the automotive scenario
2. Runs the optimizer to search for best schedules
3. Applies the best schedule to the platform
4. Displays and visualizes the optimized schedule
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import math
import os
import sys

# Make `from tsn_e2e_demo.*` resolvable when running this script directly
# from inside the tsn_e2e_demo/ folder.
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tsn_e2e_demo.scenarios import build_zonal_autonomous_scenario
from tsn_e2e_demo.scheduler_optimizer import (
    search_schedules,
    print_results,
)
from tsn_e2e_demo.simulation import schedule_scenario, analyze_chain_instances
from tsn_e2e_demo.analysis import calculate_hyperperiod
from tsn_e2e_demo.visualization import plot_schedule
from tsn_e2e_demo.models import TaskSpec, StreamSpec, Platform, Switch


def _safe_name(name: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "_" for ch in name).strip("_")


def print_and_check_fifo(all_frames) -> None:
    """Print per-port/queue egress order and verify FIFO by switch-arrival time."""
    groups = {}
    for fr in all_frames:
        if fr.src_es == fr.dst_es:
            continue
        groups.setdefault((fr.dst_es, fr.queue), []).append(fr)

    print(f"\n{'='*100}")
    print("FIFO SELF-CHECK (cross-ES only)")
    print(f"{'='*100}")

    any_violation = False
    for (dst_es, queue_id), frames in sorted(groups.items()):
        scheduled = [
            fr for fr in frames
            if fr.tx_end_ms is not None and not math.isinf(fr.tx_end_ms)
        ]
        scheduled.sort(key=lambda fr: fr.tx_end_ms)

        print(f"\nPort={dst_es}, Queue={queue_id}, Scheduled={len(scheduled)}, Total={len(frames)}")
        print("  order: stream seq origin switch_arrival -> egress_end")

        prev_arrival = -float("inf")
        for fr in scheduled:
            switch_arrival = getattr(fr, "_switch_arrival", float("nan"))
            origin = fr.seq
            print(
                f"    {fr.stream:24s} {fr.seq:4d} {origin:5d} "
                f"{switch_arrival:12.4f} -> {fr.tx_end_ms:10.4f}"
            )
            if switch_arrival + 1e-9 < prev_arrival:
                any_violation = True
                print("      !! FIFO violation: switch_arrival decreased in egress order")
            prev_arrival = max(prev_arrival, switch_arrival)

    if any_violation:
        print("\nFIFO CHECK RESULT: FAILED (violation found)")
    else:
        print("\nFIFO CHECK RESULT: PASSED (no violation found)")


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
    egress_ports = list(platform.switch.egress_schedules.keys())
    if not egress_ports:
        egress_ports = [s.dst_es for s in streams_optimized.values()]
    switch_optimized = Switch(
        egress_schedules={
            port: GateSchedule(
                cycle_ms=best_config.cycle_ms,
                open_intervals=best_config.queue_windows,
            )
            for port in sorted(set(egress_ports))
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
    
    # Load zonal scenario
    platform, tasks, streams, chains = build_zonal_autonomous_scenario()
    
    # Calculate horizon
    periods = [t.period_ms for t in tasks.values()]
    hyperperiod = calculate_hyperperiod(periods)
    horizon_ms = hyperperiod * 3
    
    print(f"Hyperperiod: {hyperperiod:.1f} ms")
    print(f"Horizon: {horizon_ms:.1f} ms")
    print(f"Number of tasks: {len(tasks)}")
    print(f"Number of streams: {len(streams)}")
    print(f"Number of chains: {len(chains)}")
    
    print(f"\n{'='*100}")
    print("SEARCHING FOR OPTIMAL SCHEDULE...")
    print(f"{'='*100}\n")
    
    # Run optimizer
    num_candidates = int(os.getenv("DEMO_NUM_CANDIDATES", "15000"))
    use_job_phase_search = os.getenv("DEMO_JOB_PHASE_MODE", "0") == "1"
    random_seed = int(os.getenv("DEMO_RANDOM_SEED", "42"))
    results = search_schedules(
        platform=platform,
        tasks=tasks,
        streams=streams,
        chains=chains,
        horizon_ms=horizon_ms,
        num_candidates=num_candidates,
        use_job_phase_search=use_job_phase_search,
        random_seed=random_seed,
    )
    
    # Print top results
    print_results(results, top_k=5)
    
    # Select by strict priority:
    # 1) minimum deadline misses
    # 2) maximum complete chains
    # 3) minimum latency/age
    min_deadline_miss = min(m.deadline_miss_count for m in results)
    deadline_feasible = [m for m in results if m.deadline_miss_count == min_deadline_miss]
    max_complete_chains = max(m.complete_chains for m in deadline_feasible)
    top_chain_results = [m for m in deadline_feasible if m.complete_chains == max_complete_chains]
    selected_metrics = min(top_chain_results, key=lambda m: (m.avg_e2e_latency_ms, m.avg_data_age_ms))
    selected_config = selected_metrics.config

    print(f"\n{'='*100}")
    print("SELECTED BEST-LATENCY CONFIG")
    print(f"{'='*100}\n")
    print(f"Max complete chains: {max_complete_chains}")
    print(f"Selected complete chains: {selected_metrics.complete_chains}")
    print(f"Selected deadline misses: {selected_metrics.deadline_miss_count} ({selected_metrics.deadline_miss_rate:.1%})")
    print(f"Selected max deadline tardiness: {selected_metrics.max_deadline_tardiness_ms:.2f} ms")
    print(f"Selected avg E2E latency: {selected_metrics.avg_e2e_latency_ms:.2f} ms")
    print(f"Selected avg data age: {selected_metrics.avg_data_age_ms:.2f} ms")
    print(f"Selected producer fanout: {selected_metrics.max_producer_fanout}")
    print(f"Job-level phase mode: {'ON' if selected_config.job_phases is not None else 'OFF'}")

    print("\nQueue windows:")
    for queue_id in sorted(selected_config.queue_windows.keys()):
        print(f"  Queue {queue_id}: {selected_config.queue_windows[queue_id]}")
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
        job_phase_overrides=selected_config.job_phases,
    )

    print_and_check_fifo(all_frames)
    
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
        out_dir = Path("outputs") / "demo_figures" / datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"\nSaving figures to: {out_dir}")

        for chain in chains:
            chain_task_set = set(chain.tasks)
            chain_stream_set = set(chain.streams)

            tasks_for_chain = {
                name: spec for name, spec in tasks_opt.items() if name in chain_task_set
            }
            streams_for_chain = {
                name: spec for name, spec in streams_opt.items() if name in chain_stream_set
            }
            frames_for_chain = {
                name: frames_by_stream.get(name, []) for name in streams_for_chain.keys()
            }
            analysis_for_chain = {chain.name: analysis.get(chain.name, [])}

            fig_name = f"{_safe_name(chain.name)}.png"
            fig_path = out_dir / fig_name

            plot_schedule(
                jobs_by_task,
                frames_for_chain,
                tasks_for_chain,
                streams_for_chain,
                list(chain.tasks),
                egress_schedule,
                chains=[chain],
                chain_analysis=analysis_for_chain,
                time_window=(0.0, horizon_ms),
                title=f"Best-Latency Configuration - {chain.name}",
                save_path=str(fig_path),
                show_plot=True,
            )
    
    print(f"\n{'='*100}")
    print("OPTIMIZATION COMPLETE")
    print(f"{'='*100}\n")


if __name__ == "__main__":
    run_optimized_demo()
