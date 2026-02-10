"""TSN scheduler and simulation engine.

This module provides the core scheduling logic:
  - gen_jobs: generate periodic jobs up to a horizon
  - schedule_scenario: schedule all frames for chains in a scenario,
    computing arrivals and populating job.outgoing_stream
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .models import (
    TaskSpec, Job, JobStream, StreamSpec, GateSchedule,
    ChainSpec, Frame, Platform
)


def gen_jobs(task: TaskSpec, horizon_ms: float) -> List[Job]:
    """Generate all job instances for a task up to a time horizon.
    
    Args:
        task: TaskSpec defining the periodic task
        horizon_ms: time limit for generation
    
    Returns:
        List of Job instances, each with outgoing_stream=None (to be populated by scheduler)
    """
    jobs: List[Job] = []
    k = 0
    while True:
        release = task.offset_ms + k * task.period_ms
        if release >= horizon_ms:
            break
        start = release  # table-driven: start = release
        finish = start + task.wcet_ms
        job = Job(
            task=task.name,
            es=task.es,
            idx=k,
            release_ms=release,
            start_ms=start,
            finish_ms=finish,
            outgoing_stream=None
        )
        jobs.append(job)
        k += 1
    return jobs


def tx_time_ms(size_bytes: int, bandwidth_mbps: float) -> float:
    """Compute transmission time in milliseconds.
    
    Args:
        size_bytes: Frame size in bytes
        bandwidth_mbps: Link bandwidth in Mbps
    
    Returns:
        Transmission time in milliseconds
    """
    return (size_bytes * 8.0) / (bandwidth_mbps * 1e6) * 1000.0


def link_bandwidth_mbps(platform: Platform, src_es: str, dst_es: str) -> float:
    """Get bandwidth for link from src_es to dst_es.
    
    Returns:
        Bandwidth in Mbps, or 1000.0 if link not found (fallback)
    """
    for link in platform.links:
        if link.src_es == src_es and link.dst_es == dst_es:
            return link.bandwidth_mbps
    return 1000.0  # fallback


def link_propagation_delay_ms(platform: Platform, src_es: str, dst_es: str) -> float:
    """Get propagation delay for link from src_es to dst_es.
    
    Returns:
        Delay in milliseconds, or 0.0 if link not found
    """
    for link in platform.links:
        if link.src_es == src_es and link.dst_es == dst_es:
            return link.prop_delay_ms
    return 0.0


def is_open_in_cycle(t_in_cycle: float, intervals: List[Tuple[float, float]]) -> bool:
    """Check if time t_in_cycle (relative to cycle start) falls in any open interval."""
    return any(a <= t_in_cycle < b for a, b in intervals)


def next_open_time(t_ms: float, sched: GateSchedule, queue: int) -> float:
    """Find the earliest time >= t_ms when gate for queue is open.
    
    Args:
        t_ms: Current time in milliseconds
        sched: Gate schedule for this destination
        queue: Queue number (egress port for this stream)
    
    Returns:
        Time in milliseconds when gate is next open, or inf if no schedule defined
    """
    cycle = sched.cycle_ms
    intervals = sched.open_intervals.get(queue, [])
    if not intervals:
        return float("inf")

    # Search forward through cycles
    for _ in range(2 * int(cycle) + 1):  # safety bound
        t_in = t_ms % cycle
        if is_open_in_cycle(t_in, intervals):
            return t_ms
        # Find next interval start in current cycle
        next_starts = [a for a, _ in intervals if a > t_in]
        if next_starts:
            return t_ms + (min(next_starts) - t_in)
        # Jump to first interval in next cycle
        return t_ms + (cycle - t_in) + min(a for a, _ in intervals)
    return float("inf")


def schedule_frames_on_switch(
    frames: List[Frame],
    platform: Platform,
) -> None:
    """Compute tx_start/tx_end/arrival for each frame using TSN gate scheduling (in-place).
    
    For same-ES delivery (src_es == dst_es), frames arrive instantly at producer.finish_ms.
    For cross-ES delivery, frames are scheduled through the switch using gate schedules.
    
    Args:
        frames: List of frames to schedule (modified in-place)
        platform: Platform with switch gate schedules and link info
    """
    # Sort frames by ready time for FIFO per queue
    frames.sort(key=lambda fr: fr.ready_ms)

    # Track next available time for each (destination, queue) pair
    next_free: Dict[Tuple[str, int], float] = {}

    for fr in frames:
        if fr.src_es == fr.dst_es:
            # Same-ES: instant delivery
            fr.tx_start_ms = fr.ready_ms
            fr.tx_end_ms = fr.ready_ms
            fr.arrival_ms = fr.ready_ms
        else:
            # Cross-ES: go through switch
            sched = platform.switch.egress_schedules.get(fr.dst_es)
            if sched is None:
                # No schedule for this destination; cannot schedule
                fr.tx_start_ms = float("inf")
                fr.tx_end_ms = float("inf")
                fr.arrival_ms = float("inf")
                continue

            key = (fr.dst_es, fr.queue)
            t0 = max(fr.ready_ms, next_free.get(key, 0.0))
            t_gate = next_open_time(t0, sched, fr.queue)
            
            bw = link_bandwidth_mbps(platform, fr.src_es, fr.dst_es)
            delay = link_propagation_delay_ms(platform, fr.src_es, fr.dst_es)
            
            fr.tx_start_ms = t_gate
            fr.tx_end_ms = t_gate + tx_time_ms(fr.size_bytes, bw)
            fr.arrival_ms = fr.tx_end_ms + delay
            next_free[key] = fr.tx_end_ms


def schedule_scenario(
    platform: Platform,
    tasks: Dict[str, TaskSpec],
    streams: Dict[str, StreamSpec],
    chains: List[ChainSpec],
    horizon_ms: float,
) -> tuple:
    """Schedule all jobs and frames for a scenario.
    
    This is the main scheduling entry point. It:
    1. Generates all job instances for all tasks
    2. Creates frames hop-by-hop per chain, propagating origin producer indices
    3. Schedules frames through the switch (computing tx_start, tx_end, arrival)
    4. Maps consumer jobs to producer jobs using latest-arrival-before-start rule
    5. Populates each job's outgoing_stream with the frame it produces
    
    Args:
        platform: Platform with end systems, switch, and links
        tasks: Dict of TaskSpec by task name
        streams: Dict of StreamSpec by stream name
        chains: List of ChainSpec (multi-hop chains)
        horizon_ms: Time horizon for job generation
    
    Returns:
        Tuple of (jobs_by_task, all_frames) where:
        - jobs_by_task: Dict mapping task name to list of scheduled jobs
        - all_frames: List of all Frame objects with timing info
    """
    """Schedule all jobs and frames for a scenario.
    
    This is the main scheduling entry point. It:
    1. Generates all job instances for all tasks
    2. Creates frames hop-by-hop per chain, propagating origin producer indices
    3. Schedules frames through the switch (computing tx_start, tx_end, arrival)
    4. Maps consumer jobs to producer jobs using latest-arrival-before-start rule
    5. Populates each job's outgoing_stream with the frame it produces
    
    Args:
        platform: Platform with end systems, switch, and links
        tasks: Dict of TaskSpec by task name
        streams: Dict of StreamSpec by stream name
        chains: List of ChainSpec (multi-hop chains)
        horizon_ms: Time horizon for job generation
    
    Returns:
        Dict mapping task name to list of scheduled jobs with outgoing_stream populated
    """
    # Generate all job instances
    jobs_by_task: Dict[str, List[Job]] = {}
    for task_name, task in tasks.items():
        jobs_by_task[task_name] = gen_jobs(task, horizon_ms)

    # Generate and schedule frames hop-by-hop per chain
    # This tracks the producer job and frames for mapping at next hop
    all_frames: List[Frame] = []

    for chain in chains:
        prev_producer_jobs: List[Job] = []
        prev_frames_by_seq: Dict[int, Frame] = {}

        for hop_idx, stream_name in enumerate(chain.streams):
            stream = streams[stream_name]
            producer_task_name = stream.producer_task
            consumer_task_name = stream.consumer_task
            producer_jobs = jobs_by_task[producer_task_name]
            consumer_jobs = jobs_by_task[consumer_task_name]

            # Create frames for this hop
            frames_for_hop: List[Frame] = []

            if hop_idx == 0:
                # First hop: origin_seq is the producer job idx
                bw = link_bandwidth_mbps(platform, stream.src_es, stream.dst_es)
                tx_to_switch = tx_time_ms(stream.size_bytes, bw)
                for pj in producer_jobs:
                    frame = Frame(
                        stream=stream.name,
                        seq=pj.idx,
                        src_es=stream.src_es,
                        dst_es=stream.dst_es,
                        queue=stream.queue,
                        size_bytes=stream.size_bytes,
                        ready_ms=pj.finish_ms + tx_to_switch,
                        origin_seq=pj.idx,
                        tx_start_ms=None,
                        tx_end_ms=None,
                        arrival_ms=None,
                    )
                    frames_for_hop.append(frame)
            else:
                # Subsequent hop: determine origin_seq by job mapping from previous hop
                # Map mid_jobs (consumers of prev hop) to prev_producer jobs by latest arrival
                origin_idx_by_prod_idx: Dict[int, int] = {}
                for fr in prev_frames_by_seq.values():
                    if fr.origin_seq is not None:
                        origin_idx_by_prod_idx[fr.seq] = fr.origin_seq

                bw = link_bandwidth_mbps(platform, stream.src_es, stream.dst_es)
                tx_to_switch = tx_time_ms(stream.size_bytes, bw)

                # For each producer job at this hop, find the prev producer job it depends on
                for mj in producer_jobs:
                    # Find latest arrival from previous hop <= mj.start_ms
                    best_prev_seq: Optional[int] = None
                    best_arrival = -1.0
                    for prev_mj in prev_producer_jobs:
                        prev_frame = prev_frames_by_seq.get(prev_mj.idx)
                        if prev_frame and prev_frame.arrival_ms is not None:
                            if prev_frame.arrival_ms <= mj.start_ms and prev_frame.arrival_ms > best_arrival:
                                best_arrival = prev_frame.arrival_ms
                                best_prev_seq = prev_mj.idx

                    origin_seq: Optional[int] = None
                    if best_prev_seq is not None:
                        origin_seq = origin_idx_by_prod_idx.get(best_prev_seq)

                    frame = Frame(
                        stream=stream.name,
                        seq=mj.idx,
                        src_es=stream.src_es,
                        dst_es=stream.dst_es,
                        queue=stream.queue,
                        size_bytes=stream.size_bytes,
                        ready_ms=mj.finish_ms + tx_to_switch,
                        origin_seq=origin_seq,
                        tx_start_ms=None,
                        tx_end_ms=None,
                        arrival_ms=None,
                    )
                    frames_for_hop.append(frame)

            # Add frames and schedule them
            all_frames.extend(frames_for_hop)
            schedule_frames_on_switch(all_frames, platform)

            # Prepare for next hop
            prev_producer_jobs = producer_jobs
            prev_frames_by_seq = {fr.seq: fr for fr in frames_for_hop}

    # Now map consumer jobs to producer jobs using origin_seq from final hop
    # and populate outgoing_stream for each producer job
    for chain in chains:
        final_stream_name = chain.streams[-1]
        final_stream = streams[final_stream_name]
        original_producer_task = chain.tasks[0]
        final_consumer_task = final_stream.consumer_task

        producer_jobs = jobs_by_task[original_producer_task]
        consumer_jobs = jobs_by_task[final_consumer_task]

        # Build arrival map: origin_seq -> latest arrival at final consumer
        arrival_by_origin: Dict[int, float] = {}
        for frame in all_frames:
            if frame.stream == final_stream_name and frame.origin_seq is not None and frame.arrival_ms is not None:
                prev = arrival_by_origin.get(frame.origin_seq)
                if prev is None or frame.arrival_ms > prev:
                    arrival_by_origin[frame.origin_seq] = frame.arrival_ms

        # Map consumer jobs to origin producer jobs
        for cj in consumer_jobs:
            best_origin_idx: Optional[int] = None
            best_arrival = -1.0
            for origin_idx, arrival in arrival_by_origin.items():
                if arrival <= cj.start_ms and arrival > best_arrival:
                    best_arrival = arrival
                    best_origin_idx = origin_idx

            if best_origin_idx is not None and best_origin_idx < len(producer_jobs):
                pj = producer_jobs[best_origin_idx]
                # Create JobStream for this producer job
                final_frames_for_origin = [
                    fr for fr in all_frames
                    if fr.stream == final_stream_name and fr.origin_seq == best_origin_idx
                ]
                if final_frames_for_origin:
                    fr = final_frames_for_origin[0]  # Use latest/first frame
                    job_stream = JobStream(
                        stream_name=final_stream_name,
                        origin_producer_idx=best_origin_idx,
                        producer_finish_ms=pj.finish_ms,
                        stream_arrival_ms=fr.arrival_ms if fr.arrival_ms is not None else pj.finish_ms,
                        tx_start_ms=fr.tx_start_ms,
                        tx_end_ms=fr.tx_end_ms,
                    )
                    if pj.outgoing_stream is None:
                        pj.outgoing_stream = job_stream

    return jobs_by_task, all_frames


def analyze_chain_instances(
    platform: Platform,
    tasks: Dict[str, TaskSpec],
    streams: Dict[str, StreamSpec],
    chains: List[ChainSpec],
    jobs_by_task: Dict[str, List[Job]],
    all_frames: List[Frame],
) -> Dict[str, list]:
    """Analyze job-level chain instances (complete job triplets for multi-hop chains).
    
    For each chain (e.g., T1→T2→T3), finds all complete job triplets where:
    - T1 job produced data
    - T2 job consumed it and produced new data
    - T3 job consumed that data
    
    Returns:
        Dict mapping chain name to list of job triplet records:
        {
            "chain_name": [
                {
                    "t1_idx": int,
                    "t2_idx": int,
                    "t3_idx": int,
                    "t1_start_ms": float,
                    "t1_finish_ms": float,
                    "t2_start_ms": float,
                    "t2_finish_ms": float,
                    "t3_start_ms": float,
                    "t3_finish_ms": float,
                    "hop1_arrival_ms": float,
                    "hop2_arrival_ms": float,
                    "e2e_latency_ms": float,  # T3 finish - T1 start
                }
                ...
            ]
        }
    """
    results: Dict[str, list] = {}
    
    for chain in chains:
        chain_triplets = []
        
        # Get task and stream names
        task_names = chain.tasks  # [T1, T2, T3, ...]
        stream_names = chain.streams  # [Stream1, Stream2, ...]
        
        if len(task_names) < 2 or len(stream_names) < 1:
            results[chain.name] = []
            continue
        
        # For simplicity, focus on 3-task chains (can extend to N-task)
        if len(task_names) != 3 or len(stream_names) != 2:
            results[chain.name] = []
            continue
        
        t1_name, t2_name, t3_name = task_names
        s1_name, s2_name = stream_names
        
        t1_jobs = jobs_by_task[t1_name]
        t2_jobs = jobs_by_task[t2_name]
        t3_jobs = jobs_by_task[t3_name]
        
        stream1 = streams[s1_name]
        stream2 = streams[s2_name]
        
        # Build frame maps for each stream
        s1_frames = [fr for fr in all_frames if fr.stream == s1_name]
        s2_frames = [fr for fr in all_frames if fr.stream == s2_name]
        
        # For each T3 job, trace backward to find matching T2 and T1
        for t3_job in t3_jobs:
            # T3 reads from which T2 job?
            # Use latest arrival from stream2 <= t3.start_ms
            best_t2_idx: Optional[int] = None
            best_s2_arrival = -1.0
            for fr in s2_frames:
                if fr.seq < len(t2_jobs) and fr.arrival_ms is not None:
                    if fr.arrival_ms <= t3_job.start_ms and fr.arrival_ms > best_s2_arrival:
                        best_s2_arrival = fr.arrival_ms
                        best_t2_idx = fr.seq
            
            if best_t2_idx is None or best_t2_idx >= len(t2_jobs):
                continue
            
            t2_job = t2_jobs[best_t2_idx]
            
            # T2 reads from which T1 job?
            # Use latest arrival from stream1 <= t2.start_ms
            best_t1_idx: Optional[int] = None
            best_s1_arrival = -1.0
            for fr in s1_frames:
                if fr.seq < len(t1_jobs) and fr.arrival_ms is not None:
                    if fr.arrival_ms <= t2_job.start_ms and fr.arrival_ms > best_s1_arrival:
                        best_s1_arrival = fr.arrival_ms
                        best_t1_idx = fr.seq
            
            if best_t1_idx is None or best_t1_idx >= len(t1_jobs):
                continue
            
            t1_job = t1_jobs[best_t1_idx]
            
            # Found a complete triplet
            triplet = {
                "t1_idx": t1_job.idx,
                "t2_idx": t2_job.idx,
                "t3_idx": t3_job.idx,
                "t1_start_ms": t1_job.start_ms,
                "t1_finish_ms": t1_job.finish_ms,
                "t2_start_ms": t2_job.start_ms,
                "t2_finish_ms": t2_job.finish_ms,
                "t3_start_ms": t3_job.start_ms,
                "t3_finish_ms": t3_job.finish_ms,
                "hop1_arrival_ms": best_s1_arrival,
                "hop2_arrival_ms": best_s2_arrival,
                "e2e_latency_ms": t3_job.finish_ms - t1_job.start_ms,
            }
            chain_triplets.append(triplet)
        
        results[chain.name] = chain_triplets
    
    return results


def print_chain_analysis(analysis: Dict[str, list], jobs_by_task: Dict[str, List] | None = None, chains: List | None = None) -> None:
    """Pretty-print job-level chain analysis.

    If `jobs_by_task` and `chains` are provided, compute and print statistics
    for both data age and reaction latency (as defined in analysis.py):
      - data age = finish(t3) - start(current producer t1)
      - reaction = finish(t3) - start(previous producer t1_prev)

    Falls back to only printing triplets if context is not available.
    """
    for chain_name, triplets in analysis.items():
        print("\n" + "="*100)
        print(f"Chain: {chain_name}")
        print("="*100)

        if not triplets:
            print("  (No complete job triplets found)")
            continue

        print(f"  Total triplets in hyperperiod: {len(triplets)}")
        print()

        # Header
        print("  T1_idx  T2_idx  T3_idx  |  T1_start  T1_finish  Hop1_arr  |  T2_start  T2_finish  Hop2_arr  |  T3_start  T3_finish  E2E_latency")
        print("  " + "-" * 115)

        for triplet in triplets:
            print(
                f"  {triplet['t1_idx']:>5}  {triplet['t2_idx']:>5}  {triplet['t3_idx']:>5}  |  "
                f"{triplet['t1_start_ms']:>9.2f}  {triplet['t1_finish_ms']:>10.2f}  {triplet['hop1_arrival_ms']:>9.2f}  |  "
                f"{triplet['t2_start_ms']:>9.2f}  {triplet['t2_finish_ms']:>10.2f}  {triplet['hop2_arrival_ms']:>9.2f}  |  "
                f"{triplet['t3_start_ms']:>9.2f}  {triplet['t3_finish_ms']:>10.2f}  {triplet['e2e_latency_ms']:>10.2f}"
            )

        # Compute and print statistics for data age and reaction if we have context
        ages: List[float] = []
        reactions: List[float] = []

        # Try to locate chain spec to identify producer task
        producer_task = None
        if chains is not None:
            for ch in chains:
                if getattr(ch, 'name', None) == chain_name:
                    prod_tasks = getattr(ch, 'tasks', None)
                    if prod_tasks:
                        producer_task = prod_tasks[0]
                    break

        for t in triplets:
            t3_finish = float(t['t3_finish_ms'])
            t1_start = float(t['t1_start_ms'])
            ages.append(t3_finish - t1_start)

            # reaction uses previous producer start time (t1_idx - 1)
            t1_idx = int(t['t1_idx'])
            prev_idx = t1_idx - 1
            if jobs_by_task is not None and producer_task is not None and prev_idx >= 0:
                prod_jobs = jobs_by_task.get(producer_task, [])
                if prev_idx < len(prod_jobs):
                    prev_start = float(prod_jobs[prev_idx].start_ms)
                    reactions.append(t3_finish - prev_start)

        print()
        print("  Statistics:")
        if ages:
            print(f"    Data age - Min: {min(ages):.2f} ms  Max: {max(ages):.2f} ms  Avg: {sum(ages)/len(ages):.2f} ms")
        else:
            print("    Data age: (no data)")

        if reactions:
            print(f"    Reaction latency - Min: {min(reactions):.2f} ms  Max: {max(reactions):.2f} ms  Avg: {sum(reactions)/len(reactions):.2f} ms")
        else:
            print("    Reaction latency: (no previous-producer matches found)")
