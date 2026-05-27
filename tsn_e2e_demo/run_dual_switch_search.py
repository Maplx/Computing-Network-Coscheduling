#!/usr/bin/env python3
"""Random search for compute+TSN scheduling on the dual-switch scenario.

This script explores:
    - Per-job phase offsets (compute phasing)

For this first-stage search, all queue gates are kept open for the full cycle
and stream queue assignments are fixed from the scenario definition.

Job-phase offsets are sampled with 2 ms granularity and capped per task at:
    max_offset_ms = period_ms - wcet_ms

Objective: minimize worst-case chain E2E latency (max across all chain instances).
It also reports avg E2E and completion counts, and visualizes baseline vs best.
"""

from __future__ import annotations

import argparse
import random
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

# Make `from tsn_e2e_demo.*` resolvable when running this script directly
# from inside the tsn_e2e_demo/ folder.
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tsn_e2e_demo.analysis import calculate_hyperperiod
from tsn_e2e_demo.models import GateSchedule, Platform, StreamSpec, Switch, TaskSpec
from tsn_e2e_demo.scenarios import build_dual_switch_two_ecu_scenario
from tsn_e2e_demo.simulation import analyze_chain_instances, schedule_scenario, print_chain_analysis
from tsn_e2e_demo.visualization import build_network_layers, plot_schedule


@dataclass
class SearchConfig:
    job_phases: Dict[str, Dict[int, float]]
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
        tasks_mod[name] = TaskSpec(
            name=task.name,
            es=task.es,
            compute_unit=task.compute_unit,
            period_ms=task.period_ms,
            wcet_ms=task.wcet_ms,
            offset_ms=task.offset_ms,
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
    horizon_ms: float,
    cycle_ms: float,
    queue_ids: List[int],
    fixed_stream_queues: Dict[str, int],
) -> SearchConfig:
    job_phases: Dict[str, Dict[int, float]] = {}

    for task_name, task in tasks.items():
        max_offset_ms = max(0.0, task.period_ms - task.wcet_ms)
        # Search job offsets on a 2 ms grid, bounded by deadline-wcet.
        phase_choices = [
            round(v, 2)
            for v in _frange(0.0, max_offset_ms, 2.0)
        ]
        if not phase_choices:
            phase_choices = [0.0]

        per_job: Dict[int, float] = {}
        job_idx = 0
        while True:
            nominal_release = task.offset_ms + job_idx * task.period_ms
            if nominal_release >= horizon_ms:
                break
            per_job[job_idx] = rng.choice(phase_choices)
            job_idx += 1
        job_phases[task_name] = per_job

    queue_windows = {q: [(0.0, cycle_ms)] for q in queue_ids}

    return SearchConfig(
        job_phases=job_phases,
        stream_queues=dict(fixed_stream_queues),
        queue_windows=queue_windows,
        cycle_ms=cycle_ms,
    )


def _frange(start: float, stop: float, step: float) -> List[float]:
    values: List[float] = []
    cur = start
    while cur <= stop + 1e-9:
        values.append(cur)
        cur += step
    return values


def _run_schedule(
    platform: Platform,
    tasks: Dict[str, TaskSpec],
    streams: Dict[str, StreamSpec],
    chains,
    horizon_ms: float,
    job_phases: Dict[str, Dict[int, float]] | None = None,
) -> Tuple[Dict[str, list], Dict[str, list], Dict[str, list]]:
    jobs_by_task, all_frames = schedule_scenario(
        platform=platform,
        tasks=tasks,
        streams=streams,
        chains=chains,
        horizon_ms=horizon_ms,
        job_phase_overrides=job_phases,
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
    fixed_stream_queues = {name: stream.queue for name, stream in streams.items()}
    cycle_ms = platform.switches["Switch1"].egress_schedules["Switch2"].cycle_ms

    rng = random.Random(args.seed)

    print(f"\n{'='*100}")
    print("DUAL-SWITCH JOB-PHASE SEARCH (ALL QUEUES OPEN)")
    print(f"{'='*100}\n")
    print(f"Hyperperiod: {hyperperiod:.1f} ms")
    print(f"Horizon: {horizon_ms:.1f} ms")
    print(f"Candidates: {args.candidates}")
    print(f"Queues: {queue_ids}")
    print(f"Gate windows: always-open [0.0, {cycle_ms:.2f}] for all queues")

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
        config = _random_config(
            rng,
            tasks,
            horizon_ms,
            cycle_ms,
            queue_ids,
            fixed_stream_queues,
        )
        platform_mod, tasks_mod, streams_mod = _apply_config(config, platform, tasks, streams)
        jobs, frames, analysis = _run_schedule(
            platform_mod,
            tasks_mod,
            streams_mod,
            chains,
            horizon_ms,
            job_phases=config.job_phases,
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
    print("\nJob phase offsets (first 6 jobs per task):")
    for task_name, per_job in selected_metrics.config.job_phases.items():
        first_keys = sorted(per_job.keys())[:6]
        summary = ", ".join(f"j{k}={per_job[k]:.2f}" for k in first_keys)
        extra = "" if len(per_job) <= 6 else f", ... ({len(per_job)} jobs)"
        print(f"  {task_name}: {summary}{extra}")

    # Detailed chain analysis for best config
    best_platform, best_tasks, best_streams, best_jobs, best_frames, best_analysis = selected_pack
    print(f"\n{'='*100}")
    print("JOB-LEVEL CHAIN ANALYSIS (BEST)")
    print(f"{'='*100}")
    print_chain_analysis(best_analysis, jobs_by_task=best_jobs, chains=chains)

    # Visualization: one figure per chain for clarity
    out_dir = Path("outputs") / "demo_figures" / datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    best_layers = build_network_layers(best_platform, best_streams)

    for chain in chains:
        chain_task_set = set(chain.tasks)
        chain_stream_set = set(chain.streams)

        tasks_for_chain = {
            name: spec for name, spec in best_tasks.items() if name in chain_task_set
        }
        streams_for_chain = {
            name: spec for name, spec in best_streams.items() if name in chain_stream_set
        }
        frames_for_chain = {
            name: best_frames.get(name, []) for name in streams_for_chain.keys()
        }
        analysis_for_chain = {chain.name: best_analysis.get(chain.name, [])}

        fig_path = out_dir / f"dual_switch_best_{chain.name}.png"

        plot_schedule(
            best_jobs,
            frames_for_chain,
            tasks_for_chain,
            streams_for_chain,
            list(chain.tasks),
            network_layers=best_layers,
            chains=[chain],
            chain_analysis=analysis_for_chain,
            time_window=(0.0, horizon_ms),
            title=f"Dual-Switch Best - {chain.name}",
            save_path=str(fig_path),
            show_plot=not args.no_plot,
        )

    print(f"\nFigures saved to: {out_dir}")


if __name__ == "__main__":
    main()
