"""Visualization utilities for TSN E2E demo."""

from __future__ import annotations

from typing import Dict, List, Optional

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.text import Annotation

from tsn_e2e_demo.models import TaskSpec, StreamSpec, GateSchedule, Job, Frame, ChainSpec, Platform


def build_network_layers(platform: Platform, streams: dict[str, StreamSpec]) -> List[tuple[str, GateSchedule]]:
    """Build ordered switch-egress layers used by the active streams."""
    layers: Dict[str, GateSchedule] = {}
    for stream in streams.values():
        if stream.src_es == stream.dst_es:
            continue
        for switch_name, next_hop, schedule in platform.get_route_switch_hops(stream.src_es, stream.dst_es):
            layers[f"{switch_name}->{next_hop}"] = schedule
    return sorted(layers.items(), key=lambda item: item[0])


def draw_task_layer(ax, jobs_by_task: dict[str, list[Job]], tasks: dict[str, TaskSpec],
                    time_window: tuple[float, float], task_colors: dict) -> None:
    """Draw task execution boxes on an axis."""
    t_start, t_end = time_window
    
    for task in tasks.values():
        jobs = jobs_by_task.get(task.name, [])
        for job in jobs:
            if t_start <= job.finish_ms and job.start_ms <= t_end:
                color = task_colors.get(task.name, "#CCCCCC")
                duration = job.finish_ms - job.start_ms
                rect = Rectangle(
                    (job.start_ms, 0.35),
                    duration,
                    0.3,
                    linewidth=2,
                    edgecolor="black",
                    facecolor=color,
                    alpha=0.85,
                )
                ax.add_patch(rect)
                ax.text(
                    job.start_ms + duration / 2,
                    0.5,
                    f"{task.name[0]}{job.idx}",
                    ha="center",
                    va="center",
                    fontsize=7,
                    weight="bold",
                    color="black",
                )


def draw_frame_arrivals(ax, frames_by_stream: dict[str, list[Frame]],
                       streams: dict[str, StreamSpec], dst_task: str,
                       time_window: tuple[float, float], stream_colors: dict) -> None:
    """Draw frame arrival markers on an axis for a task."""
    t_start, t_end = time_window
    arrival_y = 0.08

    for stream_name, frames in frames_by_stream.items():
        stream = streams[stream_name]
        if stream.consumer_task == dst_task:
            for frame in frames:
                arrival_time = frame.tx_end_ms if frame.tx_end_ms is not None else frame.arrival_ms
                if arrival_time is not None and t_start <= arrival_time <= t_end:
                    color = stream_colors.get(stream_name, "#999999")
                    ax.plot(arrival_time, arrival_y, marker="v", markersize=8,
                           color=color, alpha=0.9, markeredgecolor="black", markeredgewidth=1)
                    # Label with the producer's job index (seq = direct producer job idx).
                    origin_idx = frame.seq
                    producer_tag = stream.producer_task[0].upper()
                    ax.text(
                        arrival_time,
                        arrival_y - 0.04,
                        f"{producer_tag}{origin_idx}",
                        ha="center",
                        va="top",
                        fontsize=6,
                        weight="bold",
                    )


def draw_tsn_gates(ax, egress_schedule: GateSchedule, time_window: tuple[float, float],
                   queue_colors: dict) -> None:
    """Draw TSN gate open windows (light background)."""
    t_start, t_end = time_window
    used_queues = sorted(egress_schedule.open_intervals.keys())
    
    for i, queue_id in enumerate(used_queues):
        color = queue_colors.get(queue_id, "#CCCCCC")
        y_pos = len(used_queues) - i - 0.5
        intervals = egress_schedule.open_intervals.get(queue_id, [])
        
        cycle = egress_schedule.cycle_ms
        t_cycle_start = int(t_start // cycle) * cycle
        t_cycle_end = int(t_end // cycle + 2) * cycle
        
        for t_base in range(int(t_cycle_start), int(t_cycle_end), int(cycle)):
            for start, end in intervals:
                gate_start = t_base + start
                gate_end = t_base + end
                
                if t_start <= gate_end and gate_start <= t_end:
                    rect = Rectangle(
                        (max(gate_start, t_start), y_pos - 0.35),
                        min(gate_end, t_end) - max(gate_start, t_start),
                        0.7,
                        linewidth=1,
                        edgecolor="gray",
                        facecolor=color,
                        alpha=0.15,
                    )
                    ax.add_patch(rect)


def draw_tsn_transmissions(ax, frames_by_stream: dict[str, list[Frame]],
                          streams: dict[str, StreamSpec], egress_schedule: GateSchedule,
                          layer_key: str,
                          time_window: tuple[float, float], stream_colors: dict) -> None:
    """Draw actual frame transmissions (dark boxes) showing fragmented transmission across gate windows."""
    t_start, t_end = time_window
    used_queues = sorted(egress_schedule.open_intervals.keys())
    
    for stream_name, frames in frames_by_stream.items():
        stream = streams[stream_name]
        
        # Skip same-ES streams (local delivery doesn't use switch egress)
        if stream.src_es == stream.dst_es:
            continue
        
        queue_id = stream.queue
        if queue_id not in used_queues:
            continue
        
        y_pos = len(used_queues) - used_queues.index(queue_id) - 0.5
        color = stream_colors.get(stream_name, "#999999")
        
        for frame in frames:
            segments: List[tuple[float, float]] = []
            if frame.hop_tx_segments is not None:
                segments = frame.hop_tx_segments.get(layer_key, [])
            elif frame.tx_segments is not None:
                segments = frame.tx_segments

            if segments:
                for seg_start, seg_end in segments:
                    if t_start <= seg_end and seg_start <= t_end:
                        seg_duration = seg_end - seg_start
                        rect = Rectangle(
                            (seg_start, y_pos - 0.25),
                            seg_duration,
                            0.5,
                            linewidth=2,
                            edgecolor="black",
                            facecolor=color,
                            alpha=0.9,
                        )
                        ax.add_patch(rect)
            elif frame.tx_start_ms is not None and frame.tx_end_ms is not None:
                if t_start <= frame.tx_end_ms and frame.tx_start_ms <= t_end:
                    tx_duration = frame.tx_end_ms - frame.tx_start_ms
                    rect = Rectangle(
                        (frame.tx_start_ms, y_pos - 0.25),
                        tx_duration,
                        0.5,
                        linewidth=2,
                        edgecolor="black",
                        facecolor=color,
                        alpha=0.9,
                    )
                    ax.add_patch(rect)


def _build_color_map(names: List[str], palette: List[str]) -> Dict[str, str]:
    colors: Dict[str, str] = {}
    for i, name in enumerate(names):
        colors[name] = palette[i % len(palette)]
    return colors


def _draw_chain_arrow(
    fig: plt.Figure,
    ax_from: plt.Axes,
    ax_to: plt.Axes,
    x_from: float,
    x_to: float,
    y_from: float,
    y_to: float,
    color: str,
    alpha: float,
) -> None:
    src_disp = ax_from.transData.transform((x_from, y_from))
    dst_disp = ax_to.transData.transform((x_to, y_to))
    src_fig = fig.transFigure.inverted().transform(src_disp)
    dst_fig = fig.transFigure.inverted().transform(dst_disp)
    ann = Annotation(
        "",
        xy=dst_fig,
        xytext=src_fig,
        xycoords="figure fraction",
        textcoords="figure fraction",
        arrowprops=dict(arrowstyle="->", color=color, lw=1.4, alpha=alpha),
    )
    fig.add_artist(ann)


def draw_chain_arrows(
    fig: plt.Figure,
    axes_by_task: Dict[str, plt.Axes],
    jobs_by_task: dict[str, list[Job]],
    tasks: dict[str, TaskSpec],
    chains: List[ChainSpec],
    chain_analysis: Dict[str, list],
    time_window: tuple[float, float],
    chain_colors: Dict[str, str],
) -> None:
    t_start, t_end = time_window
    for chain in chains:
        sequences = chain_analysis.get(chain.name, [])
        if not sequences or len(chain.tasks) < 2:
            continue
        color = chain_colors.get(chain.name, "#444444")

        for seq_idx, sequence in enumerate(sequences):
            task_indices = sequence.get("task_indices", [])
            if len(task_indices) != len(chain.tasks):
                continue

            # Light vertical staggering to reduce overlap in dense chains.
            y_offset = 0.02 * (seq_idx % 3 - 1)

            for hop in range(len(chain.tasks) - 1):
                src_task = chain.tasks[hop]
                dst_task = chain.tasks[hop + 1]
                src_idx = task_indices[hop]
                dst_idx = task_indices[hop + 1]
                if src_idx is None or dst_idx is None:
                    continue

                src_job = jobs_by_task[src_task][src_idx]
                dst_job = jobs_by_task[dst_task][dst_idx]

                if src_job.finish_ms < t_start and dst_job.start_ms > t_end:
                    continue

                _draw_chain_arrow(
                    fig,
                    axes_by_task[src_task],
                    axes_by_task[dst_task],
                    src_job.finish_ms,
                    dst_job.start_ms,
                    0.5 + y_offset,
                    0.5 - y_offset,
                    color,
                    0.5,
                )


def plot_schedule(jobs_by_task: dict[str, list[Job]],
                 frames_by_stream: dict[str, list[Frame]],
                 tasks: dict[str, TaskSpec],
                 streams: dict[str, StreamSpec],
                 task_order: list[str],
                 egress_schedule: Optional[GateSchedule] = None,
                 network_layers: Optional[List[tuple[str, GateSchedule]]] = None,
                 chains: Optional[List[ChainSpec]] = None,
                 chain_analysis: Optional[Dict[str, list]] = None,
                 time_window: tuple[float, float] = (0.0, 120.0),
                 title: str = "Task Schedule & Data Flow",
                 save_path: Optional[str] = None,
                 show_plot: bool = True) -> None:
    """Create comprehensive timeline visualization."""
    t_start, t_end = time_window
    
    # Use highly distinct color palette for better differentiation
    palette = ["#E74C3C", "#3498DB", "#2ECC71", "#F39C12", "#9B59B6", "#E91E63"]
    
    # Group tasks by (end_system, compute_unit) and assign same color
    es_cu_pairs = list(set((task.es, task.compute_unit) for task in tasks.values()))
    es_cu_pairs.sort()  # Ensure consistent ordering
    es_cu_colors = _build_color_map([f"{es}_{cu}" for es, cu in es_cu_pairs], palette)
    
    # Assign task colors based on their (ES, CU) pair
    task_colors = {}
    for task_name, task in tasks.items():
        es_cu_key = f"{task.es}_{task.compute_unit}"
        task_colors[task_name] = es_cu_colors[es_cu_key]
    
    stream_colors = _build_color_map(list(streams.keys()), palette)
    chain_colors = _build_color_map(
        [c.name for c in chains] if chains else [],
        ["#2E86AB", "#A23B72", "#3E885B", "#C06E52"],
    )
    queue_colors = {0: "#FF6B6B", 1: "#FFE66D", 2: "#95E1D3"}

    if network_layers is None:
        network_layers = []
        if egress_schedule is not None:
            network_layers.append(("TSN", egress_schedule))
    
    # Create figure with dynamic size for larger task/chains scenarios.
    network_row_count = max(1, len(network_layers))
    fig_height = max(12, 1.6 * (len(task_order) + network_row_count) + 2)
    fig_width = max(20, min(30, 18 + 0.8 * len(task_order)))
    fig = plt.figure(figsize=(fig_width, fig_height))
    gs = fig.add_gridspec(len(task_order) + network_row_count, 1, 
                         height_ratios=[2.2] * len(task_order) + [2.5] * network_row_count, 
                         hspace=0.45)
    
    # Draw task layers (one axis per task)
    axes_by_task: Dict[str, plt.Axes] = {}
    for ax_idx, task_name in enumerate(task_order):
        ax = fig.add_subplot(gs[ax_idx])
        axes_by_task[task_name] = ax
        task = tasks[task_name]
        
        # Draw tasks
        draw_task_layer(ax, jobs_by_task, {task.name: task},
                       time_window, task_colors)
        
        # Draw frame arrivals for this task
        draw_frame_arrivals(ax, frames_by_stream, streams, task_name, time_window, stream_colors)
        
        # Formatting
        ax.set_ylim(-0.1, 1)
        ax.set_ylabel(task_name, fontsize=11, weight="bold")
        ax.set_yticks([])
        ax.grid(True, axis="x", alpha=0.2, linestyle="--")
        ax.set_xlim(t_start, t_end)
        if ax_idx < len(task_order) - 1:
            ax.set_xticklabels([])
    
    for layer_idx in range(network_row_count):
        ax_switch = fig.add_subplot(gs[len(task_order) + layer_idx])

        if layer_idx < len(network_layers):
            layer_name, schedule = network_layers[layer_idx]
            draw_tsn_gates(ax_switch, schedule, time_window, queue_colors)
            draw_tsn_transmissions(
                ax_switch,
                frames_by_stream,
                streams,
                schedule,
                layer_name,
                time_window,
                stream_colors,
            )

            used_queues = sorted(schedule.open_intervals.keys())
            for i, queue_id in enumerate(used_queues):
                y_pos = len(used_queues) - i - 0.5
                ax_switch.text(t_start - 2, y_pos, f"Q{queue_id}", fontsize=10, weight="bold",
                              ha="right", va="center")

            ax_switch.set_ylim(-0.5, len(used_queues) + 0.5)
            ax_switch.set_title(
                f"TSN Gate Windows & Frame Transmissions ({layer_name})",
                fontsize=10,
                style="italic",
                weight="bold",
            )
        else:
            ax_switch.set_ylim(-0.5, 1.5)
            ax_switch.set_title("No TSN transmission layers", fontsize=10, style="italic", weight="bold")

        ax_switch.set_yticks([])
        ax_switch.grid(True, axis="x", alpha=0.2, linestyle="--")
        ax_switch.set_xlim(t_start, t_end)
        ax_switch.set_xlabel("Time (ms)", fontsize=11, weight="bold")
    
    fig.suptitle(title, fontsize=14, weight="bold", y=0.995)
    axes = [fig.get_axes()[i] for i in range(len(task_order))]
    axes[0].set_title("Task Execution (arrival markers = data received)",
                     fontsize=10, style="italic", loc="left")
    
    # Finalize axes layout before drawing figure-level arrows.
    fig.subplots_adjust(left=0.06, right=0.98, top=0.95, bottom=0.06, hspace=0.5)

    if chains and chain_analysis:
        draw_chain_arrows(
            fig,
            axes_by_task,
            jobs_by_task,
            tasks,
            chains,
            chain_analysis,
            time_window,
            chain_colors,
        )

    if save_path:
        fig.savefig(save_path, dpi=180)

    if show_plot:
        plt.show()
    else:
        plt.close(fig)
