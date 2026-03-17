"""Scheduler optimizer to maximize job-level chain completion and minimize data age.

This module searches over:
  - Queue window configurations (split of cycle time between queues)
  - Job release offsets (task phase shifts)
  - Queue assignments (which stream uses which queue)

For each candidate, it evaluates using the existing scheduler and computes:
  - Number of complete job-level chains
  - Average data age (time from producer finish to consumer start)
  - Completion rate

Outputs the best schedule configuration.
"""

from __future__ import annotations

from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
import random

from .models import TaskSpec, StreamSpec, GateSchedule, ChainSpec, Platform
from .simulation import schedule_scenario, analyze_chain_instances


@dataclass
class ScheduleConfig:
    """A candidate schedule configuration."""
    queue_windows: Dict[int, List[Tuple[float, float]]]  # queue_id -> [(start, end), ...]
    cycle_ms: float
    task_offsets: Dict[str, float]  # task_name -> offset_ms
    stream_queues: Dict[str, int]   # stream_name -> queue_id
    job_phases: Optional[Dict[str, Dict[int, float]]] = None  # task_name -> {job_idx: phase_ms}
    
    def __repr__(self) -> str:
        return (f"ScheduleConfig(cycle={self.cycle_ms}ms, "
                f"q0_window={self.queue_windows.get(0)}, "
                f"q1_window={self.queue_windows.get(1)})")


@dataclass
class ScheduleMetrics:
    """Metrics for a schedule configuration."""
    config: ScheduleConfig
    complete_chains: int
    total_hops: int
    avg_data_age_ms: float
    avg_e2e_latency_ms: float
    max_data_age_ms: float
    completion_rate: float
    has_producer_fanout: bool
    max_producer_fanout: int
    deadline_miss_count: int
    max_deadline_tardiness_ms: float
    deadline_miss_rate: float
    
    def score(self, chain_weight: float = 1.0, age_weight: float = 1.0) -> float:
        """Compute aggregate score: maximize chains, minimize age."""
        # Normalize: chains (higher is better), age (lower is better)
        chain_score = self.complete_chains * chain_weight
        age_score = -self.avg_data_age_ms * age_weight
        return chain_score + age_score


def compute_deadline_stats(
    tasks: Dict[str, TaskSpec],
    jobs_by_task: Dict[str, List],
) -> Tuple[int, float, float]:
    """Compute implicit-deadline miss stats (deadline = release + period)."""
    total_jobs = 0
    miss_count = 0
    max_tardiness = 0.0

    for task_name, jobs in jobs_by_task.items():
        period = tasks[task_name].period_ms
        for job in jobs:
            total_jobs += 1
            deadline = job.release_ms + period
            tardiness = job.finish_ms - deadline
            if tardiness > 1e-9:
                miss_count += 1
                if tardiness > max_tardiness:
                    max_tardiness = tardiness

    miss_rate = miss_count / total_jobs if total_jobs > 0 else 0.0
    return miss_count, max_tardiness, miss_rate


def compute_data_ages(
    platform: Platform,
    tasks: Dict[str, TaskSpec],
    streams: Dict[str, StreamSpec],
    chains: List[ChainSpec],
    jobs_by_task: Dict[str, List],
    all_frames: List,
) -> Tuple[float, int, float, bool, int]:
    """Compute average data age and count complete job-level chains using real chain analysis.
    
    Uses the actual analyze_chain_instances to get proper job-level chains with origin tracking.
    
    Returns:
        (avg_data_age_ms, complete_chain_count, avg_e2e_latency_ms, has_producer_fanout, max_producer_fanout)
    """
    # Use the real chain analyzer
    analysis = analyze_chain_instances(
        platform=platform,
        tasks=tasks,
        streams=streams,
        chains=chains,
        jobs_by_task=jobs_by_task,
        all_frames=all_frames,
    )
    
    total_age = 0.0
    total_e2e = 0.0
    chain_count = 0
    producer_counts: Dict[Tuple[str, int], int] = {}
    
    for chain_name, chain_instances in analysis.items():
        for instance in chain_instances:
            # Data age = finish of last task - start of first task
            first_start = instance.get("first_start_ms", 0.0)
            last_finish = instance.get("last_finish_ms", 0.0)
            
            data_age = last_finish - first_start
            e2e_latency = instance.get("e2e_latency_ms", 0.0)
            
            total_age += data_age
            total_e2e += e2e_latency
            chain_count += 1

            first_idx = instance.get("first_idx")
            if first_idx is not None:
                key = (chain_name, int(first_idx))
                producer_counts[key] = producer_counts.get(key, 0) + 1
    
    avg_age = total_age / chain_count if chain_count > 0 else float('inf')
    avg_e2e = total_e2e / chain_count if chain_count > 0 else float('inf')
    max_fanout = max(producer_counts.values()) if producer_counts else 0
    has_fanout = max_fanout > 1
    
    return avg_age, chain_count, avg_e2e, has_fanout, max_fanout


def evaluate_schedule(
    config: ScheduleConfig,
    platform_template: Platform,
    tasks: Dict[str, TaskSpec],
    streams: Dict[str, StreamSpec],
    chains: List[ChainSpec],
    horizon_ms: float,
) -> ScheduleMetrics:
    """Evaluate a schedule configuration.
    
    Creates a temporary platform with the config's gate schedule,
    adjusts task offsets, reassigns stream queues, then runs scheduler.
    
    Returns:
        ScheduleMetrics with evaluation results
    """
    # Create modified tasks with new offsets
    tasks_copy = {}
    for name, task in tasks.items():
        offset = config.task_offsets.get(name, task.offset_ms)
        tasks_copy[name] = TaskSpec(
            name=task.name,
            es=task.es,
            compute_unit=task.compute_unit,
            period_ms=task.period_ms,
            wcet_ms=task.wcet_ms,
            offset_ms=offset,
        )
    
    # Create modified streams with new queue assignments
    streams_copy = {}
    for name, stream in streams.items():
        queue = config.stream_queues.get(name, stream.queue)
        streams_copy[name] = StreamSpec(
            name=stream.name,
            producer_task=stream.producer_task,
            consumer_task=stream.consumer_task,
            src_es=stream.src_es,
            dst_es=stream.dst_es,
            queue=queue,
            size_bytes=stream.size_bytes,
        )
    
    # Create modified platform with new gate schedule
    from .models import Switch
    egress_ports = list(platform_template.switch.egress_schedules.keys())
    if not egress_ports:
        egress_ports = [stream.dst_es for stream in streams_copy.values()]
    egress_schedules = {
        port: GateSchedule(
            cycle_ms=config.cycle_ms,
            open_intervals=config.queue_windows,
        )
        for port in sorted(set(egress_ports))
    }
    switch = Switch(egress_schedules=egress_schedules)
    platform = Platform(
        end_systems=platform_template.end_systems,
        switch=switch,
        links=platform_template.links,
    )
    
    # Run scheduler
    try:
        jobs_by_task, all_frames = schedule_scenario(
            platform=platform,
            tasks=tasks_copy,
            streams=streams_copy,
            chains=chains,
            horizon_ms=horizon_ms,
            job_phase_overrides=config.job_phases,
        )
        
        # Compute metrics using real chain analysis
        avg_age, complete_chains, avg_e2e, has_fanout, max_fanout = compute_data_ages(
            platform, tasks_copy, streams_copy, chains, jobs_by_task, all_frames
        )
        miss_count, max_tardiness, miss_rate = compute_deadline_stats(tasks_copy, jobs_by_task)
        
        # Count total hops and compute completion rate
        total_hops = sum(len(chain.streams) for chain in chains)
        completion_rate = complete_chains / len(chains) if chains else 0.0
        
        return ScheduleMetrics(
            config=config,
            complete_chains=complete_chains,
            total_hops=total_hops,
            avg_data_age_ms=avg_age,
            avg_e2e_latency_ms=avg_e2e,
            max_data_age_ms=float('inf'),  # Could compute from actual data
            completion_rate=completion_rate,
            has_producer_fanout=has_fanout,
            max_producer_fanout=max_fanout,
            deadline_miss_count=miss_count,
            max_deadline_tardiness_ms=max_tardiness,
            deadline_miss_rate=miss_rate,
        )
    except Exception as e:
        # If scheduling fails, return worst metrics
        return ScheduleMetrics(
            config=config,
            complete_chains=0,
            total_hops=sum(len(chain.streams) for chain in chains),
            avg_data_age_ms=float('inf'),
            avg_e2e_latency_ms=float('inf'),
            max_data_age_ms=float('inf'),
            completion_rate=0.0,
            has_producer_fanout=False,
            max_producer_fanout=0,
            deadline_miss_count=10**9,
            max_deadline_tardiness_ms=float('inf'),
            deadline_miss_rate=1.0,
        )


def search_schedules(
    platform: Platform,
    tasks: Dict[str, TaskSpec],
    streams: Dict[str, StreamSpec],
    chains: List[ChainSpec],
    horizon_ms: float,
    num_candidates: int = None,  # Ignored (brute force)
    num_queues: int = 4,
    cycle_ms: float = 10.0,
    use_job_phase_search: bool = False,
    random_seed: int = 42,
) -> List[ScheduleMetrics]:
    """Search for a compute-first baseline schedule.

    This phase keeps TSN queues always-open (no gate contention) and searches
    task offsets only. This isolates compute phasing effects before gate-window
    optimization.
    
    Args:
        platform: Platform template
        tasks: Task specifications
        streams: Stream specifications
        chains: Chain definitions
        horizon_ms: Simulation horizon
        num_candidates: Ignored (brute force explores all)
        num_queues: Number of TSN queues to keep always-open
        cycle_ms: Gate cycle length used for the always-open configuration
    
    Returns:
        List of ScheduleMetrics sorted by priority:
        1) min deadline misses, 2) max complete chains,
        3) min avg E2E latency, 4) min avg data age
    """
    candidates: List[ScheduleConfig] = []

    # Keep all queues open for the full cycle to remove gate-induced delays.
    queue_windows_fixed = {
        q: [(0.0, cycle_ms)] for q in range(num_queues)
    }

    # Keep existing stream queue assignments if valid, otherwise wrap into range.
    stream_queues_fixed: Dict[str, int] = {}
    for name, stream in streams.items():
        if 0 <= stream.queue < num_queues:
            stream_queues_fixed[name] = stream.queue
        else:
            stream_queues_fixed[name] = stream.queue % num_queues
    
    if use_job_phase_search:
        rng = random.Random(random_seed)
        task_offsets_fixed = {name: spec.offset_ms for name, spec in tasks.items()}

        # Coarse phase choices to keep random search stable and debuggable.
        phase_fractions = [0.0, 0.25, 0.5, 0.75]
        sample_count = num_candidates if num_candidates is not None else 2000

        # Include a deterministic baseline candidate with no per-job phase.
        candidates.append(
            ScheduleConfig(
                queue_windows=queue_windows_fixed,
                cycle_ms=cycle_ms,
                task_offsets=task_offsets_fixed,
                job_phases=None,
                stream_queues=stream_queues_fixed,
            )
        )

        print(f"\nOptimization search space:")
        print(f"  Queue configuration: FIXED ({num_queues} queues always-open, cycle={cycle_ms}ms)")
        print(f"  Queue assignments: FIXED (from stream definitions)")
        print(f"  Mode: JOB-LEVEL phase search (random sampling)")
        print(f"  Candidates: {sample_count + 1:,} (including baseline)")
        print(f"  Phase fractions per job: {phase_fractions}")
        print()

        def _job_count(task: TaskSpec) -> int:
            k = 0
            while True:
                nominal_release = task.offset_ms + k * task.period_ms
                if nominal_release >= horizon_ms:
                    break
                k += 1
            return k

        for _ in range(sample_count):
            job_phases: Dict[str, Dict[int, float]] = {}
            for task_name, task in tasks.items():
                count = _job_count(task)
                per_job: Dict[int, float] = {}
                for job_idx in range(count):
                    frac = rng.choice(phase_fractions)
                    per_job[job_idx] = round(frac * task.period_ms, 2)
                job_phases[task_name] = per_job

            config = ScheduleConfig(
                queue_windows=queue_windows_fixed,
                cycle_ms=cycle_ms,
                task_offsets=task_offsets_fixed,
                job_phases=job_phases,
                stream_queues=stream_queues_fixed,
            )
            candidates.append(config)

        print(f"Generated {len(candidates)} unique configurations")
        print(f"Starting evaluation (job-level phase search)...")
        print()

        results: List[ScheduleMetrics] = []
        for idx, config in enumerate(candidates, 1):
            if idx % max(1, len(candidates) // 20) == 0 or idx == len(candidates):
                pct = 100 * idx / len(candidates)
                print(f"  Evaluated {idx}/{len(candidates)} ({pct:.0f}%)")

            metrics = evaluate_schedule(
                config, platform, tasks, streams, chains, horizon_ms
            )
            results.append(metrics)

        print(f"\nEvaluation complete!")
        results.sort(
            key=lambda m: (
                m.deadline_miss_count,
                m.max_deadline_tardiness_ms,
                -m.complete_chains,
                m.avg_e2e_latency_ms,
                m.avg_data_age_ms,
            )
        )
        return results

    # FOCUS: Task-level offset search with adaptive granularity for tractable runtime.
    task_list = list(tasks.keys())
    if len(task_list) <= 7:
        phase_fractions = [i / 4.0 for i in range(5)]  # 5 values
    else:
        # Coarser grid for larger tasksets (e.g., 9-task zonal case)
        phase_fractions = [0.0, 0.5, 1.0]  # 3 values
    
    # Generate offset patterns: each task offset = phase_fraction * task_period
    offset_patterns = []
    from itertools import product as iter_product
    
    print(f"\nGenerating offset patterns...")
    print(f"  Phase fractions: {len(phase_fractions)} per task")
    print(f"  Total patterns: {len(phase_fractions) ** len(task_list):,}")
    
    for phase_combo in iter_product(phase_fractions, repeat=len(task_list)):
        task_offsets = {}
        for i, task_name in enumerate(task_list):
            task_period = tasks[task_name].period_ms
            task_offsets[task_name] = round(phase_combo[i] * task_period, 2)
        offset_patterns.append(task_offsets)

    if num_candidates is not None and num_candidates > 0 and len(offset_patterns) > num_candidates:
        stride = max(1, len(offset_patterns) // num_candidates)
        offset_patterns = offset_patterns[::stride][:num_candidates]
    
    total_configs = len(offset_patterns)
    print(f"\nOptimization search space:")
    print(f"  Queue configuration: FIXED ({num_queues} queues always-open, cycle={cycle_ms}ms)")
    print(f"  Queue assignments: FIXED (from stream definitions)")
    print(f"  Job offset patterns: {total_configs:,} ({len(phase_fractions)} phase values per task)")
    print(f"  Estimated time: {total_configs * 5 / 1000:.0f}s - {total_configs * 15 / 1000:.0f}s (5-15ms per config)")
    print()
    
    config_count = 0
    
    # Generate configurations (only varying job offsets)
    for task_offsets in offset_patterns:
        config = ScheduleConfig(
            queue_windows=queue_windows_fixed,
            cycle_ms=cycle_ms,
            task_offsets=task_offsets,
            job_phases=None,
            stream_queues=stream_queues_fixed,
        )
        candidates.append(config)
        config_count += 1
    
    print(f"Generated {config_count} unique configurations")
    print(f"Starting evaluation (this will take 4-8 minutes)...")
    print()
    
    # Evaluate all candidates
    results: List[ScheduleMetrics] = []
    for idx, config in enumerate(candidates, 1):
        if idx % max(1, len(candidates) // 20) == 0 or idx == len(candidates):
            pct = 100 * idx / len(candidates)
            print(f"  Evaluated {idx}/{len(candidates)} ({pct:.0f}%)")
        
        metrics = evaluate_schedule(
            config, platform, tasks, streams, chains, horizon_ms
        )
        results.append(metrics)
    
    print(f"\nEvaluation complete!")
    
    # Sort by requested priority:
    # 1) minimize deadline misses
    # 2) maximize complete chains
    # 3) minimize avg E2E latency
    # 4) minimize avg data age
    results.sort(
        key=lambda m: (
            m.deadline_miss_count,
            m.max_deadline_tardiness_ms,
            -m.complete_chains,
            m.avg_e2e_latency_ms,
            m.avg_data_age_ms,
        )
    )
    
    return results


def print_results(results: List[ScheduleMetrics], top_k: int = 5) -> None:
    """Print top-k results."""
    print(f"\n{'='*100}")
    print(f"TOP {top_k} SCHEDULE CONFIGURATIONS")
    print(f"{'='*100}\n")
    
    for rank, metrics in enumerate(results[:top_k], 1):
        print(f"Rank {rank}: {metrics.config}")
        print(f"  Deadline Misses: {metrics.deadline_miss_count} ({metrics.deadline_miss_rate:.1%})")
        print(f"  Max Deadline Tardiness: {metrics.max_deadline_tardiness_ms:.2f} ms")
        print(f"  Complete Chains: {metrics.complete_chains}")
        print(f"  Completion Rate: {metrics.completion_rate:.1%}")
        print(f"  Avg Data Age: {metrics.avg_data_age_ms:.2f} ms")
        print(f"  Avg E2E Latency: {metrics.avg_e2e_latency_ms:.2f} ms")
        print(f"  Producer Fanout: {metrics.max_producer_fanout} (has_fanout={metrics.has_producer_fanout})")
        print(f"  Score (legacy): {metrics.score(chain_weight=10.0, age_weight=0.1):.2f}")
        print()


def get_best_config(results: List[ScheduleMetrics]) -> ScheduleConfig:
    """Return the best configuration."""
    return results[0].config if results else None
