#!/usr/bin/env python3
"""Random search for compute+TSN scheduling on the dual-switch scenario.

This script explores:
  - Task offsets (compute phasing)
  - Stream queue assignment
  - Gate window split between queues

Objective: minimize worst-case chain E2E latency (max across all chain instances).
It also reports avg E2E and completion counts, and visualizes baseline vs best.
"""

from __future__ import annotations

import argparse
import random
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

from tsn_e2e_demo.analysis import calculate_hyperperiod
from tsn_e2e_demo.models import GateSchedule, Platform, StreamSpec, Switch, TaskSpec
from tsn_e2e_demo.scenarios import build_dual_switch_two_ecu_scenario
from tsn_e2e_demo.simulation import analyze_chain_instances, schedule_scenario, print_chain_analysis
from tsn_e2e_demo.visualization import build_network_layers, plot_schedule


@dataclass
class SearchConfig:
    task_offsets: Dict[str, float]
    stream_queues: Dict[str, int]
    queue_windows: Dict[int, List[Tuple[float, float]]]
    cycle_ms: float


@dataclass
class SearchMetrics:
    config: SearchConfig
    worst_e2e_ms: float
    avg_e2e_ms: float
    complete_chains: int
    total_chain_instances: int
    per_chain_counts: Dict[str, int]
    all_chains_present: bool


def _compute_metrics(analysis: Dict[str, list]) -> Tuple[float, float, int, int, Dict[str, int], bool]:
    all_e2e: List[float] = []
    total_instances = 0
    per_chain_counts: Dict[str, int] = {}

    for chain_name, chain_instances in analysis.items():
        per_chain_counts[chain_name] = len(chain_instances)
        for instance in chain_instances:
            e2e = float(instance.get("e2e_latency_ms", 0.0))
            all_e2e.append(e2e)
            total_instances += 1

    all_chains_present = all(count > 0 for count in per_chain_counts.values())

    if not all_e2e:
        return float("inf"), float("inf"), 0, total_instances, per_chain_counts, all_chains_present

    worst = max(all_e2e)
    avg = sum(all_e2e) / len(all_e2e)
    return worst, avg, len(all_e2e), total_instances, per_chain_counts, all_chains_present


def _apply_config(
    config: SearchConfig,
    platform_template: Platform,
    tasks: Dict[str, TaskSpec],
    streams: Dict[str, StreamSpec],
) -> Tuple[Platform, Dict[str, TaskSpec], Dict[str, StreamSpec]]:
    tasks_mod: Dict[str, TaskSpec] = {}
    for name, task in tasks.items():
        offset = config.task_offsets.get(name, task.offset_ms)
        tasks_mod[name] = TaskSpec(
            name=task.name,
            es=task.es,
            compute_unit=task.compute_unit,
            period_ms=task.period_ms,
            wcet_ms=task.wcet_ms,
            offset_ms=offset,
        )

    streams_mod: Dict[str, StreamSpec] = {}
    for name, stream in streams.items():
        queue = config.stream_queues.get(name, stream.queue)
        streams_mod[name] = StreamSpec(
            name=stream.name,
            producer_task=stream.producer_task,
            consumer_task=stream.consumer_task,
            src_es=stream.src_es,
            dst_es=stream.dst_es,
            queue=queue,
            size_bytes=stream.size_bytes,
        )

    switches_mod: Dict[str, Switch] = {}
    if platform_template.switches:
        for switch_name, switch in platform_template.switches.items():
            egress_schedules = {
                dst: GateSchedule(
                    cycle_ms=config.cycle_ms,
                    open_intervals=config.queue_windows,
                )
                for dst in switch.egress_schedules.keys()
            }
            switches_mod[switch_name] = Switch(
                name=switch_name,
                egress_schedules=egress_schedules,
            )

    platform_mod = Platform(
        end_systems=platform_template.end_systems,
        links=platform_template.links,
        switches=switches_mod,
    )

    return platform_mod, tasks_mod, streams_mod


def _random_config(
    rng: random.Random,
    tasks: Dict[str, TaskSpec],
    streams: Dict[str, StreamSpec],
    cycle_ms: float,
    queue_ids: List[int],
) -> SearchConfig:
    phase_fractions = [0.0, 0.25, 0.5, 0.75]
    task_offsets = {
        name: round(rng.choice(phase_fractions) * spec.period_ms, 2)
        for name, spec in tasks.items()
    }

    stream_queues = {}
    for name, stream in streams.items():
        stream_queues[name] = rng.choice(queue_ids)

    # Simple split: queue0 first, queue1 second.
    min_window = max(1.0, 0.1 * cycle_ms)
    split = rng.uniform(min_window, cycle_ms - min_window)
    split = round(split, 2)
    queue_windows = {
        queue_ids[0]: [(0.0, split)],
        queue_ids[1]: [(split, cycle_ms)],
    }

    return SearchConfig(
        task_offsets=task_offsets,
        stream_queues=stream_queues,
        queue_windows=queue_windows,
        cycle_ms=cycle_ms,
    )


def _run_schedule(
    platform: Platform,
    tasks: Dict[str, TaskSpec],
    streams: Dict[str, StreamSpec],
    chains,
    horizon_ms: float,
) -> Tuple[Dict[str, list], Dict[str, list], Dict[str, list]]:
    jobs_by_task, all_frames = schedule_scenario(
        platform=platform,
        tasks=tasks,
        streams=streams,
        chains=chains,
        horizon_ms=horizon_ms,
    )
    analysis = analyze_chain_instances(
        platform=platform,
        tasks=tasks,
        streams=streams,
        chains=chains,
        jobs_by_task=jobs_by_task,
        all_frames=all_frames,
    )
    frames_by_stream = {}
    for fr in all_frames:
        frames_by_stream.setdefault(fr.stream, []).append(fr)

    return jobs_by_task, frames_by_stream, analysis


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-plot", action="store_true")
    args = parser.parse_args()

    platform, tasks, streams, chains = build_dual_switch_two_ecu_scenario()

    periods = [t.period_ms for t in tasks.values()]
    hyperperiod = calculate_hyperperiod(periods)
    horizon_ms = hyperperiod

    queue_ids = sorted({s.queue for s in streams.values()})
    if len(queue_ids) < 2:
        queue_ids = [0, 1]

    rng = random.Random(args.seed)

    print(f"\n{'='*100}")
    print("DUAL-SWITCH COMPUTE+TSN RANDOM SEARCH")
    print(f"{'='*100}\n")
    print(f"Hyperperiod: {hyperperiod:.1f} ms")
    print(f"Horizon: {horizon_ms:.1f} ms")
    print(f"Candidates: {args.candidates}")
    print(f"Queues: {queue_ids}")

    # Baseline (original scenario)
    baseline_jobs, baseline_frames, baseline_analysis = _run_schedule(
        platform, tasks, streams, chains, horizon_ms
    )
    base_worst, base_avg, base_complete, base_total, base_counts, base_all = _compute_metrics(baseline_analysis)

    print(f"\nBaseline worst-case E2E: {base_worst:.2f} ms")
    print(f"Baseline avg E2E: {base_avg:.2f} ms")
    print(f"Baseline complete instances: {base_complete}/{base_total}")

    best_metrics: SearchMetrics | None = None
    best_pack = None
    best_feasible: SearchMetrics | None = None
    best_feasible_pack = None

    for idx in range(1, args.candidates + 1):
        config = _random_config(rng, tasks, streams, platform.switches["Switch1"].egress_schedules["Switch2"].cycle_ms, queue_ids)
        platform_mod, tasks_mod, streams_mod = _apply_config(config, platform, tasks, streams)
        jobs, frames, analysis = _run_schedule(
            platform_mod, tasks_mod, streams_mod, chains, horizon_ms
        )
        worst, avg, complete, total, per_chain_counts, all_chains_present = _compute_metrics(analysis)
        metrics = SearchMetrics(
            config=config,
            worst_e2e_ms=worst,
            avg_e2e_ms=avg,
            complete_chains=complete,
            total_chain_instances=total,
            per_chain_counts=per_chain_counts,
            all_chains_present=all_chains_present,
        )

        if best_metrics is None:
            best_metrics = metrics
            best_pack = (platform_mod, tasks_mod, streams_mod, jobs, frames, analysis)
        else:
            better = (
                metrics.worst_e2e_ms < best_metrics.worst_e2e_ms
                or (
                    metrics.worst_e2e_ms == best_metrics.worst_e2e_ms
                    and metrics.complete_chains > best_metrics.complete_chains
                )
                or (
                    metrics.worst_e2e_ms == best_metrics.worst_e2e_ms
                    and metrics.complete_chains == best_metrics.complete_chains
                    and metrics.avg_e2e_ms < best_metrics.avg_e2e_ms
                )
            )
            if better:
                best_metrics = metrics
                best_pack = (platform_mod, tasks_mod, streams_mod, jobs, frames, analysis)

        if metrics.all_chains_present:
            if best_feasible is None:
                best_feasible = metrics
                best_feasible_pack = (platform_mod, tasks_mod, streams_mod, jobs, frames, analysis)
            else:
                better_feasible = (
                    metrics.worst_e2e_ms < best_feasible.worst_e2e_ms
                    or (
                        metrics.worst_e2e_ms == best_feasible.worst_e2e_ms
                        and metrics.complete_chains > best_feasible.complete_chains
                    )
                    or (
                        metrics.worst_e2e_ms == best_feasible.worst_e2e_ms
                        and metrics.complete_chains == best_feasible.complete_chains
                        and metrics.avg_e2e_ms < best_feasible.avg_e2e_ms
                    )
                )
                if better_feasible:
                    best_feasible = metrics
                    best_feasible_pack = (platform_mod, tasks_mod, streams_mod, jobs, frames, analysis)

        if idx % max(1, args.candidates // 10) == 0:
            print(f"  Evaluated {idx}/{args.candidates}")

    if best_metrics is None or best_pack is None:
        print("No feasible configurations found.")
        return

    selected_metrics = best_feasible if best_feasible is not None else best_metrics
    selected_pack = best_feasible_pack if best_feasible_pack is not None else best_pack

    print(f"\n{'='*100}")
    if best_feasible is not None:
        print("BEST CONFIGURATION (ALL CHAINS PRESENT)")
    else:
        print("BEST CONFIGURATION (NOT ALL CHAINS PRESENT)")
    print(f"{'='*100}\n")
    print(f"Worst-case E2E: {selected_metrics.worst_e2e_ms:.2f} ms")
    print(f"Avg E2E: {selected_metrics.avg_e2e_ms:.2f} ms")
    print(f"Complete instances: {selected_metrics.complete_chains}/{selected_metrics.total_chain_instances}")
    print("Per-chain counts:")
    for chain_name, count in selected_metrics.per_chain_counts.items():
        print(f"  {chain_name}: {count}")
    print("\nQueue windows:")
    for queue_id in sorted(selected_metrics.config.queue_windows.keys()):
        print(f"  Q{queue_id}: {selected_metrics.config.queue_windows[queue_id]}")
    print("\nStream queues:")
    for stream_name, queue in selected_metrics.config.stream_queues.items():
        print(f"  {stream_name}: Q{queue}")
    print("\nTask offsets:")
    for task_name, offset in selected_metrics.config.task_offsets.items():
        print(f"  {task_name}: {offset:.2f} ms")

    # Detailed chain analysis for best config
    best_platform, best_tasks, best_streams, best_jobs, best_frames, best_analysis = selected_pack
    print(f"\n{'='*100}")
    print("JOB-LEVEL CHAIN ANALYSIS (BEST)")
    print(f"{'='*100}")
    print_chain_analysis(best_analysis, jobs_by_task=best_jobs, chains=chains)

    # Visualization: baseline vs best
    out_dir = Path("outputs") / "demo_figures" / datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    baseline_layers = build_network_layers(platform, streams)
    best_layers = build_network_layers(best_platform, best_streams)

    plot_schedule(
        baseline_jobs,
        baseline_frames,
        tasks,
        streams,
        list(tasks.keys()),
        network_layers=baseline_layers,
        chains=chains,
        chain_analysis=baseline_analysis,
        time_window=(0.0, horizon_ms),
        title="Dual-Switch Baseline (Compute+TSN)",
        save_path=str(out_dir / "dual_switch_baseline.png"),
        show_plot=not args.no_plot,
    )

    plot_schedule(
        best_jobs,
        best_frames,
        best_tasks,
        best_streams,
        list(best_tasks.keys()),
        network_layers=best_layers,
        chains=chains,
        chain_analysis=best_analysis,
        time_window=(0.0, horizon_ms),
        title="Dual-Switch Best (Min Worst-Case E2E)",
        save_path=str(out_dir / "dual_switch_best.png"),
        show_plot=not args.no_plot,
    )

    print(f"\nFigures saved to: {out_dir}")


if __name__ == "__main__":
    main()
