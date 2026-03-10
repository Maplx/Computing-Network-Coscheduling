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


def gen_jobs_asap(tasks: Dict[str, TaskSpec], horizon_ms: float) -> Dict[str, List[Job]]:
    """Generate jobs with ASAP scheduling per compute unit.

    Each compute unit executes one job at a time. A job is released at 
    offset + k*period and starts ASAP when the compute unit is idle.
    """
    jobs_by_task: Dict[str, List[Job]] = {name: [] for name in tasks}
    next_idx: Dict[str, int] = {name: 0 for name in tasks}

    # Group tasks by compute unit
    tasks_by_cu: Dict[str, List[TaskSpec]] = {}
    for task in tasks.values():
        tasks_by_cu.setdefault(task.compute_unit, []).append(task)

    for compute_unit, cu_tasks in tasks_by_cu.items():
        # Build release events for this compute unit
        events: List[Tuple[float, str]] = []
        for task in cu_tasks:
            k = 0
            while True:
                release = task.offset_ms + k * task.period_ms  # Include offset!
                if release >= horizon_ms:
                    break
                events.append((release, task.name))
                k += 1

        # Order by release time, then task name for deterministic ties
        events.sort(key=lambda x: (x[0], x[1]))

        available_time = 0.0
        for release, task_name in events:
            task = tasks[task_name]
            start = max(release, available_time)
            finish = start + task.wcet_ms
            idx = next_idx[task_name]
            next_idx[task_name] += 1

            job = Job(
                task=task.name,
                es=task.es,
                idx=idx,
                release_ms=release,
                start_ms=start,
                finish_ms=finish,
                outgoing_stream=None,
            )
            jobs_by_task[task_name].append(job)
            available_time = finish

    return jobs_by_task


def tx_time_ms(size_bytes: int, bandwidth_mbps: float) -> float:
    """Compute transmission time in milliseconds.
    
    Args:
        size_bytes: Frame size in bytes
        bandwidth_mbps: Link bandwidth in Mbps
    
    Returns:
        Transmission time in milliseconds
    """
    return (size_bytes * 8.0) / (bandwidth_mbps * 1e6) * 1000.0


def schedule_frame_with_gate_windows(
    t_earliest_ms: float,
    sched: GateSchedule,
    queue: int,
    tx_duration_ms: float,
    max_cycles: int = 1000,
) -> Tuple[Optional[float], Optional[float], Optional[List[Tuple[float, float]]]]:
    """Schedule frame transmission across multiple gate windows if needed.
    
    Frame transmission can be interrupted by gate closures and resume when gate reopens.
    This simulates real TSN behavior where frames transmit only during open windows.
    
    Args:
        t_earliest_ms: Earliest time frame can start transmitting
        sched: Gate schedule for this destination
        queue: Queue number
        tx_duration_ms: Total time needed to transmit the complete frame
        max_cycles: Maximum number of cycles to search
    
    Returns:
        Tuple of (tx_start_ms, tx_end_ms, tx_segments) where tx_segments is a list of
        (start, end) tuples for each continuous transmission period, or (None, None, None) if cannot schedule
    """
    cycle = sched.cycle_ms
    intervals = sched.open_intervals.get(queue, [])
    if not intervals:
        return None, None, None
    
    remaining_tx = tx_duration_ms
    tx_start = None
    current_time = t_earliest_ms
    tx_segments = []
    
    # Search through gate windows until frame is fully transmitted
    for cycle_num in range(max_cycles):
        t_cycle_base = int(current_time / cycle) * cycle + (cycle_num - int(current_time / cycle)) * cycle
        
        for start_in_cycle, end_in_cycle in intervals:
            window_start = t_cycle_base + start_in_cycle
            window_end = t_cycle_base + end_in_cycle
            
            # Skip windows in the past
            if window_end <= current_time:
                continue
            
            # Effective start is the later of window start or current time
            effective_start = max(window_start, current_time)
            available_time = window_end - effective_start
            
            if available_time <= 0:
                continue
            
            # Record the very first transmission start time
            if tx_start is None:
                tx_start = effective_start
            
            # Transmit as much as possible in this window
            transmitted_in_window = min(remaining_tx, available_time)
            segment_end = effective_start + transmitted_in_window
            tx_segments.append((effective_start, segment_end))
            
            remaining_tx -= transmitted_in_window
            current_time = segment_end
            
            # Check if we're done
            if remaining_tx <= 0:
                return tx_start, current_time, tx_segments
    
    # Could not schedule within max_cycles
    return None, None, None


def schedule_frames_on_switch(
    frames: List[Frame],
    platform: Platform,
) -> None:
    """Compute tx_start/tx_end/arrival for each frame using TSN gate scheduling (in-place).
    
    For same-ES delivery (src_es == dst_es), frames arrive instantly at producer.finish_ms.
    For cross-ES delivery, frames are scheduled through the switch using gate schedules.
    Frames can ONLY transmit during open gate windows and must complete before gate closes.
    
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
            fr.tx_segments = [(fr.ready_ms, fr.ready_ms)]  # Single point segment for same-ES
        else:
            # Cross-ES: go through switch with ingress and egress
            
            # Step 1: Ingress transmission (ES -> Switch)
            ingress_link = platform.get_ingress_link(fr.src_es)
            if ingress_link is None:
                fr.tx_start_ms = float("inf")
                fr.tx_end_ms = float("inf")
                fr.arrival_ms = float("inf")
                fr.tx_segments = None
                continue
            
            ingress_tx_time = tx_time_ms(fr.size_bytes, ingress_link.bandwidth_mbps)
            ingress_start = fr.ready_ms
            ingress_end = ingress_start + ingress_tx_time
            switch_arrival = ingress_end + ingress_link.prop_delay_ms
            
            # Step 2: Egress scheduling (Switch -> ES)
            sched = platform.switch.egress_schedules.get(fr.dst_es)
            if sched is None:
                # No schedule for this destination; cannot schedule
                fr.tx_start_ms = float("inf")
                fr.tx_end_ms = float("inf")
                fr.arrival_ms = float("inf")
                fr.tx_segments = None
                continue

            # Get egress link bandwidth for transmission time
            egress_link = platform.get_egress_link(fr.dst_es)
            if egress_link is None:
                fr.tx_start_ms = float("inf")
                fr.tx_end_ms = float("inf")
                fr.arrival_ms = float("inf")
                fr.tx_segments = None
                continue
            
            egress_tx_duration = tx_time_ms(fr.size_bytes, egress_link.bandwidth_mbps)
            
            # Find earliest time this frame can start on egress (switch arrival or after previous frame)
            key = (fr.dst_es, fr.queue)
            t_earliest = max(switch_arrival, next_free.get(key, 0.0))
            
            # Schedule frame egress across gate windows (may span multiple windows)
            egress_start, egress_end, tx_segments = schedule_frame_with_gate_windows(
                t_earliest, sched, fr.queue, egress_tx_duration
            )
            
            if egress_start is None or egress_end is None:
                # Cannot schedule (no open windows or exceeded max cycles)
                fr.tx_start_ms = float("inf")
                fr.tx_end_ms = float("inf")
                fr.arrival_ms = float("inf")
                fr.tx_segments = None
                continue
            
            # Step 3: Final arrival at destination
            final_arrival = egress_end + egress_link.prop_delay_ms
            
            # Store combined timing (ingress start to final arrival)
            fr.tx_start_ms = ingress_start  # Start of ingress transmission
            fr.tx_end_ms = egress_end       # End of egress transmission
            fr.arrival_ms = final_arrival
            fr.tx_segments = tx_segments    # Only egress segments (for visualization)
            next_free[key] = egress_end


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
    # Generate all job instances (ASAP scheduling per compute unit)
    jobs_by_task: Dict[str, List[Job]] = gen_jobs_asap(tasks, horizon_ms)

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
                # Frame is ready after producer task finishes (no ingress delay at first hop)
                for pj in producer_jobs:
                    frame = Frame(
                        stream=stream.name,
                        seq=pj.idx,
                        src_es=stream.src_es,
                        dst_es=stream.dst_es,
                        queue=stream.queue,
                        size_bytes=stream.size_bytes,
                        ready_ms=pj.finish_ms,  # Ready immediately after task completion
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
                        ready_ms=mj.finish_ms,  # Ready immediately after task completion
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
    """Analyze job-level chain instances for chains of any length.
    
    For each chain (T1→T2→...→TN), finds all complete job sequences where each
    task consumes the latest-arriving data from the previous task before its start.
    
    Returns:
        Dict mapping chain name to list of job sequence records:
        {
            "chain_name": [
                {
                    "task_indices": [t1_idx, t2_idx, ..., tN_idx],
                    "task_start_ms": [t1_start, ..., tN_start],
                    "task_finish_ms": [t1_finish, ..., tN_finish],
                    "hop_arrival_ms": [arrive_1_2, ..., arrive_{N-1}_N],
                    "e2e_latency_ms": tN_finish - t1_start,
                    "first_idx": t1_idx,
                    "first_start_ms": t1_start,
                    "first_finish_ms": t1_finish,
                    "last_idx": tN_idx,
                    "last_start_ms": tN_start,
                    "last_finish_ms": tN_finish,
                }
                ...
            ]
        }
    """
    results: Dict[str, list] = {}

    # Pre-index frames by stream for faster lookup
    frames_by_stream: Dict[str, List[Frame]] = {}
    for fr in all_frames:
        frames_by_stream.setdefault(fr.stream, []).append(fr)

    for chain in chains:
        chain_sequences: List[dict] = []

        task_names = chain.tasks
        stream_names = chain.streams

        if len(task_names) < 2 or len(stream_names) != len(task_names) - 1:
            results[chain.name] = []
            continue

        last_task_name = task_names[-1]
        last_task_jobs = jobs_by_task[last_task_name]

        # For each last-task job, trace backward across hops
        for last_job in last_task_jobs:
            task_indices: List[Optional[int]] = [None] * len(task_names)
            hop_arrivals: List[Optional[float]] = [None] * (len(task_names) - 1)

            task_indices[-1] = last_job.idx
            current_idx = last_job.idx
            current_start = last_job.start_ms

            complete = True

            for hop in range(len(stream_names) - 1, -1, -1):
                stream_name = stream_names[hop]
                upstream_task = task_names[hop]
                upstream_jobs = jobs_by_task[upstream_task]
                frames = frames_by_stream.get(stream_name, [])

                best_upstream_idx: Optional[int] = None
                best_arrival = -1.0
                for fr in frames:
                    if fr.seq < len(upstream_jobs) and fr.arrival_ms is not None:
                        if fr.arrival_ms <= current_start and fr.arrival_ms > best_arrival:
                            best_arrival = fr.arrival_ms
                            best_upstream_idx = fr.seq

                if best_upstream_idx is None:
                    complete = False
                    break

                task_indices[hop] = best_upstream_idx
                hop_arrivals[hop] = best_arrival

                current_idx = best_upstream_idx
                current_start = upstream_jobs[best_upstream_idx].start_ms

            if not complete or any(idx is None for idx in task_indices):
                continue

            # Build timing arrays
            task_starts = [jobs_by_task[task_names[i]][idx].start_ms for i, idx in enumerate(task_indices)]
            task_finishes = [jobs_by_task[task_names[i]][idx].finish_ms for i, idx in enumerate(task_indices)]

            t1_start = task_starts[0]
            t1_finish = task_finishes[0]
            tN_start = task_starts[-1]
            tN_finish = task_finishes[-1]

            sequence = {
                "task_indices": task_indices,
                "task_start_ms": task_starts,
                "task_finish_ms": task_finishes,
                "hop_arrival_ms": hop_arrivals,
                "e2e_latency_ms": tN_finish - t1_start,
                "first_idx": task_indices[0],
                "first_start_ms": t1_start,
                "first_finish_ms": t1_finish,
                "last_idx": task_indices[-1],
                "last_start_ms": tN_start,
                "last_finish_ms": tN_finish,
            }

            # Add classic fields for 3-task chains for table compatibility
            if len(task_indices) == 3:
                sequence.update({
                    "t2_idx": task_indices[1],
                    "t2_start_ms": task_starts[1],
                    "t2_finish_ms": task_finishes[1],
                    "hop1_arrival_ms": hop_arrivals[0],
                    "hop2_arrival_ms": hop_arrivals[1],
                })

            chain_sequences.append(sequence)

        results[chain.name] = chain_sequences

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

        print(f"  Total chains in hyperperiod: {len(triplets)}")
        print()

        # Header
        task_indices = triplets[0].get("task_indices", [])
        n_tasks = len(task_indices)

        if n_tasks == 0:
            print("  (No task index data available)")
        else:
            idx_header = "  " + "  ".join([f"T{i+1}_idx" for i in range(n_tasks)])
            time_header = "  ".join([f"T{i+1}_start  T{i+1}_finish" for i in range(n_tasks)])
            hop_header = "  ".join([f"Hop{i+1}_arr" for i in range(n_tasks - 1)])

            header = f"{idx_header}  |  {time_header}"
            if hop_header:
                header += f"  |  {hop_header}"
            header += "  |  E2E_latency"

            print(header)
            print("  " + "-" * (len(header) - 2))

            for triplet in triplets:
                idxs = triplet.get("task_indices", [])
                starts = triplet.get("task_start_ms", [])
                finishes = triplet.get("task_finish_ms", [])
                hops = triplet.get("hop_arrival_ms", [])
                e2e = triplet.get("e2e_latency_ms", 0.0)

                idx_str = "  " + "  ".join([f"{idx:>5}" for idx in idxs])
                time_str = "  ".join([
                    f"{starts[i]:>9.2f}  {finishes[i]:>10.2f}"
                    for i in range(n_tasks)
                ])
                hop_str = "  ".join([
                    f"{h:>9.2f}" if h is not None else f"{'None':>9}"
                    for h in hops
                ])

                line = f"{idx_str}  |  {time_str}"
                if hop_str:
                    line += f"  |  {hop_str}"
                line += f"  |  {e2e:>10.2f}"

                print(line)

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
            last_finish = float(t["last_finish_ms"])
            first_start = float(t["first_start_ms"])
            ages.append(last_finish - first_start)

            # reaction uses previous producer start time (t1_idx - 1)
            first_idx = int(t["first_idx"])
            prev_idx = first_idx - 1
            if jobs_by_task is not None and producer_task is not None and prev_idx >= 0:
                prod_jobs = jobs_by_task.get(producer_task, [])
                if prev_idx < len(prod_jobs):
                    prev_start = float(prod_jobs[prev_idx].start_ms)
                    reactions.append(last_finish - prev_start)
                else:
                    reactions.append(last_finish - first_start)
            else:
                reactions.append(last_finish - first_start)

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
