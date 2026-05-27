"""Visualizations for Layer 1 runs.

Two entry points:
  - `plot_system_overview` — one figure with system topology (ECUs with
    CUs and tasks placed inside, switches, directed links), task DAG,
    and a task→ECU.CU mapping table. Use this to describe the input.
  - `plot_chain` — per-chain Gantt-style schedule trace. Use this to
    inspect a scheduling result.

`plot_chain` produces one figure per task chain. Row order follows the
chain itself: each task's (ECU, CU) row is followed by the link rows of
the route to the next task's ECU (skipped for intra-ECU edges), then the
next task's row, and so on. This way you can read the figure top-down
along the chain's data flow.

Each task row also shows upward "release" arrows at every periodic
release time of that task; deadlines are not drawn because Layer 1
assumes deadline == period (the next release arrow doubles as the
previous job's deadline). Deadline misses are still flagged with a red X.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle
from matplotlib.text import Annotation

from .dag_utils import topological_task_order
from .models import (
    Network,
    SimulationResult,
    Task,
    TaskChain,
    TaskEdge,
)


_PALETTE = ["#E74C3C", "#3498DB", "#2ECC71", "#F39C12", "#9B59B6", "#E91E63",
            "#1ABC9C", "#34495E", "#D35400", "#7F8C8D"]


def _color_map(keys: Sequence[str]) -> Dict[str, str]:
    return {k: _PALETTE[i % len(_PALETTE)] for i, k in enumerate(keys)}


def _chain_row_layout(
    task_chain: TaskChain,
    tasks_by_name: Mapping[str, Task],
    chain_streams,
    result: SimulationResult,
) -> List[tuple]:
    """Build the ordered list of rows for one chain.

    Each row is either ("cu", ecu, cu, task_name) or ("link", src, dst).
    Inter-ECU edges contribute one link row per hop on the route; intra-ECU
    edges contribute no link rows (the consumer's CU row sits directly
    under the producer's CU row).
    """
    sample_stream_for_edge: Dict[Tuple[str, str], object] = {}
    for s in chain_streams:
        key = (
            result.jobs[s.producer_job_id].task,
            result.jobs[s.consumer_job_id].task,
        )
        sample_stream_for_edge.setdefault(key, s)

    rows: List[tuple] = []
    for i, task_name in enumerate(task_chain.tasks):
        t = tasks_by_name[task_name]
        rows.append(("cu", t.ecu, t.cu, task_name))
        if i + 1 >= len(task_chain.tasks):
            continue
        next_task = tasks_by_name[task_chain.tasks[i + 1]]
        if t.ecu == next_task.ecu:
            continue  # intra-ECU edge: no link rows
        sample = sample_stream_for_edge.get((task_name, next_task.name))
        if sample is None:
            continue
        for link in sample.route.links:
            rows.append(("link", link.src, link.dst))
    return rows


def plot_chain(
    result: SimulationResult,
    task_chain: TaskChain,
    job_chains: Sequence[Sequence[str]],
    tasks_by_name: Mapping[str, Task],
    *,
    title: Optional[str] = None,
    save_path: Optional[str] = None,
    show_plot: bool = True,
    time_window: Optional[Tuple[float, float]] = None,
) -> None:
    """Draw the per-chain Gantt and (optionally) save / show it.

    Args:
        result: full SimulationResult from `run_layer1`.
        task_chain: the chain to draw.
        job_chains: list of job-chain paths (each a list of job_ids) that
            realize ``task_chain`` over the hyperperiod — used to draw the
            producer-finish → consumer-start arrows.
        tasks_by_name: lookup so the layout can find each task's (ECU, CU).
    """
    t_start = 0.0 if time_window is None else time_window[0]
    t_end = result.hyperperiod_ms if time_window is None else time_window[1]

    chain_edges = set(zip(task_chain.tasks, task_chain.tasks[1:]))
    chain_streams = [
        s for s in result.streams
        if (
            result.jobs[s.producer_job_id].task,
            result.jobs[s.consumer_job_id].task,
        ) in chain_edges
    ]

    rows = _chain_row_layout(task_chain, tasks_by_name, chain_streams, result)
    if not rows:
        return

    task_colors = _color_map(list(task_chain.tasks))

    n_rows = len(rows)
    fig_height = max(4.0, 0.85 * n_rows + 1.4)
    fig_width = max(12.0, 0.05 * (t_end - t_start) + 8.0)
    fig = plt.figure(figsize=(fig_width, fig_height))
    gs = fig.add_gridspec(n_rows, 1, height_ratios=[1] * n_rows, hspace=0.55)

    # Index CU axes by (ecu, cu, task) so chain arrows can target the right row
    # even when one CU hosts multiple chain tasks across different rows.
    axes_by_cu_task: Dict[Tuple[str, str, str], plt.Axes] = {}

    for r_idx, row in enumerate(rows):
        ax = fig.add_subplot(gs[r_idx])
        ax.set_xlim(t_start, t_end)
        ax.set_ylim(0, 1)
        ax.set_yticks([])
        ax.grid(True, axis="x", alpha=0.25, linestyle="--")

        if row[0] == "cu":
            _draw_cu_row(
                ax,
                ecu=row[1],
                cu=row[2],
                task_name=row[3],
                color=task_colors[row[3]],
                result=result,
                chain_streams=chain_streams,
                t_start=t_start,
                t_end=t_end,
            )
            axes_by_cu_task[(row[1], row[2], row[3])] = ax
        else:  # link row
            _draw_link_row(
                ax,
                src=row[1],
                dst=row[2],
                chain_streams=chain_streams,
                task_colors=task_colors,
                result=result,
                t_start=t_start,
                t_end=t_end,
            )

    fig.suptitle(
        title or f"Layer 1 — {task_chain.name}",
        fontsize=13, weight="bold", y=0.995,
    )
    last_ax = fig.get_axes()[-1]
    last_ax.set_xlabel("time (ms)", fontsize=10, weight="bold")
    fig.subplots_adjust(left=0.12, right=0.98, top=0.94, bottom=0.07)

    # Chain arrows: producer-finish → consumer-start, hopping across rows.
    for chain_path in job_chains:
        for a, b in zip(chain_path, chain_path[1:]):
            ea = result.executions.get(a)
            eb = result.executions.get(b)
            if ea is None or eb is None:
                continue
            ta = result.jobs[a].task
            tb = result.jobs[b].task
            ax_a = axes_by_cu_task.get((ea.ecu, ea.cu, ta))
            ax_b = axes_by_cu_task.get((eb.ecu, eb.cu, tb))
            if ax_a is None or ax_b is None:
                continue
            _draw_chain_arrow(
                fig, ax_a, ax_b,
                ea.finish_ms, eb.start_ms,
                0.5, 0.5, "#444",
            )

    if save_path:
        fig.savefig(save_path, dpi=180)
    if show_plot:
        plt.show()
    else:
        plt.close(fig)


def _draw_cu_row(
    ax,
    *,
    ecu: str,
    cu: str,
    task_name: str,
    color: str,
    result: SimulationResult,
    chain_streams,
    t_start: float,
    t_end: float,
) -> None:
    ax.set_ylabel(f"{ecu}.{cu}\n[{task_name}]", fontsize=9, weight="bold")

    task_jobs = [j for j in result.jobs.values() if j.task == task_name]
    task_jobs.sort(key=lambda j: j.release_ms)

    for j in task_jobs:
        # Upward release arrow.
        if t_start <= j.release_ms <= t_end:
            ax.annotate(
                "", xy=(j.release_ms, 0.95), xytext=(j.release_ms, 0.05),
                arrowprops=dict(arrowstyle="->", color="black",
                                lw=0.9, shrinkA=0, shrinkB=0),
            )
            ax.text(
                j.release_ms, 0.98, f"r{j.instance_idx + 1}",
                ha="center", va="bottom", fontsize=6, color="black",
            )

        # Execution rectangle.
        e = result.executions.get(j.job_id)
        if e is None:
            continue
        rect = Rectangle(
            (e.start_ms, 0.32),
            max(0.001, e.finish_ms - e.start_ms),
            0.36,
            linewidth=1.2,
            edgecolor="black",
            facecolor=color,
            alpha=0.85,
        )
        ax.add_patch(rect)
        ax.text(
            (e.start_ms + e.finish_ms) / 2, 0.5, j.job_id,
            ha="center", va="center", fontsize=7, weight="bold",
        )
        if e.deadline_miss:
            ax.plot(
                e.deadline_ms, 0.85, marker="x",
                color="red", markersize=9, markeredgewidth=2,
            )

    # Stream arrival markers for streams this task CONSUMES (chain only).
    for s in chain_streams:
        cj = result.jobs.get(s.consumer_job_id)
        if cj is None or cj.task != task_name:
            continue
        arr = s.arrival_ms
        if arr is None or arr < t_start or arr > t_end:
            continue
        ax.plot(
            arr, 0.18, marker="v", markersize=7,
            color="#444", markeredgecolor="black", markeredgewidth=1,
        )


def _draw_link_row(
    ax,
    *,
    src: str,
    dst: str,
    chain_streams,
    task_colors: Dict[str, str],
    result: SimulationResult,
    t_start: float,
    t_end: float,
) -> None:
    ax.set_ylabel(f"{src}\n→ {dst}", fontsize=8, weight="bold")

    for s in chain_streams:
        producer_task = result.jobs[s.producer_job_id].task
        color = task_colors.get(producer_task, "#888")
        for f in s.frames:
            for seg in f.segments:
                if seg.link.src != src or seg.link.dst != dst:
                    continue
                if seg.end_ms < t_start or seg.start_ms > t_end:
                    continue
                rect = Rectangle(
                    (seg.start_ms, 0.32),
                    max(0.001, seg.end_ms - seg.start_ms),
                    0.36,
                    linewidth=0.8,
                    edgecolor="black",
                    facecolor=color,
                    alpha=0.9,
                )
                ax.add_patch(rect)
                ax.text(
                    (seg.start_ms + seg.end_ms) / 2, 0.5,
                    f"{s.producer_job_id}.f{f.frame_idx}",
                    ha="center", va="center", fontsize=5,
                )


def _draw_chain_arrow(
    fig: plt.Figure,
    ax_from: plt.Axes, ax_to: plt.Axes,
    x_from: float, x_to: float,
    y_from: float, y_to: float,
    color: str,
) -> None:
    src_disp = ax_from.transData.transform((x_from, y_from))
    dst_disp = ax_to.transData.transform((x_to, y_to))
    src_fig = fig.transFigure.inverted().transform(src_disp)
    dst_fig = fig.transFigure.inverted().transform(dst_disp)
    fig.add_artist(Annotation(
        "", xy=dst_fig, xytext=src_fig,
        xycoords="figure fraction", textcoords="figure fraction",
        arrowprops=dict(arrowstyle="->", color=color, lw=1.2, alpha=0.55),
    ))


# ============================================================
# System overview: topology, task DAG, and mapping table
# (three independent figures — each renderable on its own)
# ============================================================

_SWITCH_FILL = "#FFC107"
_SWITCH_EDGE = "#7A5500"


def _ecu_colors_for(network: Network) -> Dict[str, str]:
    """Deterministic per-ECU palette so the three figures stay consistent."""
    return _color_map(sorted(network.ecus.keys()))


def plot_topology(
    network: Network,
    tasks: Sequence[Task],
    *,
    title: str = "System topology",
    save_path: Optional[str] = None,
    show_plot: bool = True,
    ecu_colors: Optional[Dict[str, str]] = None,
) -> None:
    """Render the hardware topology as its own figure.

    ECUs are drawn as boxes containing their ComputingUnits as sub-boxes;
    each task is listed inside its assigned CU. Switches are diamonds;
    directed links are arrows (curved when a reverse link also exists).
    """
    if ecu_colors is None:
        ecu_colors = _ecu_colors_for(network)

    fig, ax = plt.subplots(figsize=(11, 8))
    _draw_topology(ax, network, tasks, ecu_colors)
    fig.suptitle(title, fontsize=14, weight="bold", y=0.98)
    fig.subplots_adjust(left=0.03, right=0.97, top=0.92, bottom=0.03)
    _finalize(fig, save_path, show_plot)


def plot_task_dag(
    tasks: Sequence[Task],
    edges: Sequence[TaskEdge],
    *,
    title: str = "Task DAG",
    save_path: Optional[str] = None,
    show_plot: bool = True,
    ecu_colors: Optional[Dict[str, str]] = None,
) -> None:
    """Render the task DAG as its own figure.

    Nodes are laid out by topological depth (left → right) and colored by
    their host ECU. Edges are labeled with the producer's declared
    ``output_sizes`` (in bytes) when known.
    """
    if ecu_colors is None:
        ecu_colors = _color_map(sorted({t.ecu for t in tasks}))

    fig, ax = plt.subplots(figsize=(11, 7))
    _draw_task_dag(ax, tasks, edges, ecu_colors)
    fig.suptitle(title, fontsize=14, weight="bold", y=0.98)
    fig.subplots_adjust(left=0.03, right=0.97, top=0.92, bottom=0.03)
    _finalize(fig, save_path, show_plot)


def plot_mapping_table(
    tasks: Sequence[Task],
    *,
    title: str = "Task → ECU.CU mapping",
    save_path: Optional[str] = None,
    show_plot: bool = True,
    ecu_colors: Optional[Dict[str, str]] = None,
) -> None:
    """Render the task → ECU.CU mapping as a standalone table figure."""
    if ecu_colors is None:
        ecu_colors = _color_map(sorted({t.ecu for t in tasks}))

    fig_h = max(2.6, 0.55 * len(tasks) + 1.6)
    fig, ax = plt.subplots(figsize=(13, fig_h))
    _draw_mapping_table(ax, tasks, ecu_colors)
    fig.suptitle(title, fontsize=14, weight="bold", y=0.98)
    fig.subplots_adjust(left=0.03, right=0.97, top=0.85, bottom=0.05)
    _finalize(fig, save_path, show_plot)


def _finalize(fig: plt.Figure, save_path: Optional[str], show_plot: bool) -> None:
    if save_path:
        fig.savefig(save_path, dpi=180, bbox_inches="tight")
    if show_plot:
        plt.show()
    else:
        plt.close(fig)


def _lighten(hex_color: str, factor: float = 0.7) -> str:
    """Blend hex color with white. factor=1.0 keeps original, 0.0 returns white."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r = int(r * factor + 255 * (1 - factor))
    g = int(g * factor + 255 * (1 - factor))
    b = int(b * factor + 255 * (1 - factor))
    return f"#{r:02x}{g:02x}{b:02x}"


def _topology_positions(network: Network) -> Dict[str, Tuple[float, float]]:
    """Deterministic layered layout: switches in a center band, ECUs split into
    a top row and a bottom row by alphabetical order (even idx → top)."""
    sw_names = sorted(network.switches.keys())
    ecu_names = sorted(network.ecus.keys())
    positions: Dict[str, Tuple[float, float]] = {}

    if sw_names:
        for i, name in enumerate(sw_names):
            positions[name] = ((i + 1) / (len(sw_names) + 1), 0.5)
        top = [n for i, n in enumerate(ecu_names) if i % 2 == 0]
        bot = [n for i, n in enumerate(ecu_names) if i % 2 == 1]
        for i, name in enumerate(top):
            positions[name] = ((i + 1) / (len(top) + 1), 0.86)
        for i, name in enumerate(bot):
            positions[name] = ((i + 1) / (len(bot) + 1), 0.14)
    else:
        # No switches: spread ECUs in a single row
        for i, name in enumerate(ecu_names):
            positions[name] = ((i + 1) / (len(ecu_names) + 1), 0.5)
    return positions


_ECU_LINE_H = 0.040
_ECU_HEADER_H = 0.058
_ECU_PAD = 0.008
_ECU_BOX_W = 0.28
_SWITCH_HALF = 0.055


def _ecu_box_dims(
    ecu, tasks_by_cu: Dict[Tuple[str, str], List[Task]]
) -> Tuple[float, float]:
    """Return (width, height) of the ECU box matching what `_draw_ecu_box` paints."""
    cus = list(ecu.computing_units)
    cu_block_h = 0.0
    for cu in cus:
        cu_tasks = tasks_by_cu.get((ecu.name, cu.name), [])
        rows = max(1, len(cu_tasks))
        cu_block_h += _ECU_LINE_H * (rows + 1)
    return _ECU_BOX_W, _ECU_HEADER_H + cu_block_h + _ECU_PAD * 2


def _node_anchor(
    geom: Tuple[str, Tuple[float, float], Tuple[float, ...]],
    target: Tuple[float, float],
) -> Tuple[float, float]:
    """Boundary intersection on `geom` for a ray from its center toward `target`.

    Supports three shape kinds, all in data coordinates:
      - ``("rect",    (cx, cy), (w, h))`` axis-aligned rectangle
      - ``("diamond", (cx, cy), (half,))`` rhombus with axis-aligned vertices
      - ``("ellipse", (cx, cy), (a, b))`` ellipse with semi-axes a (x) and b (y)
    """
    kind, (cx, cy), params = geom
    dx, dy = target[0] - cx, target[1] - cy
    if dx == 0.0 and dy == 0.0:
        return (cx, cy)
    if kind == "rect":
        w, h = params
        scale = max(abs(dx) / (w / 2), abs(dy) / (h / 2))
        if scale == 0.0:
            return (cx, cy)
        return (cx + dx / scale, cy + dy / scale)
    if kind == "diamond":
        (half,) = params
        t = half / (abs(dx) + abs(dy))
        return (cx + t * dx, cy + t * dy)
    if kind == "ellipse":
        a, b = params
        denom = (dx / a) ** 2 + (dy / b) ** 2
        if denom <= 0.0:
            return (cx, cy)
        t = 1.0 / (denom ** 0.5)
        return (cx + t * dx, cy + t * dy)
    return (cx, cy)


def _draw_topology(
    ax: plt.Axes,
    network: Network,
    tasks: Sequence[Task],
    ecu_colors: Dict[str, str],
) -> None:
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("auto")
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)

    positions = _topology_positions(network)

    # Group tasks by (ecu, cu) for quick lookup
    tasks_by_cu: Dict[Tuple[str, str], List[Task]] = {}
    for t in tasks:
        tasks_by_cu.setdefault((t.ecu, t.cu), []).append(t)

    # Pre-compute node geometries so arrows can anchor on actual box edges
    # (each ECU box height depends on its CU/task content).
    geoms: Dict[str, Tuple[str, Tuple[float, float], Tuple[float, ...]]] = {}
    for ecu_name, pos in positions.items():
        if network.is_ecu(ecu_name):
            w, h = _ecu_box_dims(network.ecus[ecu_name], tasks_by_cu)
            geoms[ecu_name] = ("rect", pos, (w, h))
        elif network.is_switch(ecu_name):
            geoms[ecu_name] = ("diamond", pos, (_SWITCH_HALF,))

    # Set of all (src, dst) link pairs for fast bidirectional check
    link_pairs = {(ln.src, ln.dst) for ln in network.links}

    # 1) Draw directed links first (so they sit underneath nodes).
    #    Anchor arrows on the actual node boundaries.
    for ln in network.links:
        if ln.src not in geoms or ln.dst not in geoms:
            continue
        rad = 0.16 if (ln.dst, ln.src) in link_pairs else 0.0
        a_src = _node_anchor(geoms[ln.src], positions[ln.dst])
        a_dst = _node_anchor(geoms[ln.dst], positions[ln.src])
        arrow = FancyArrowPatch(
            a_src, a_dst,
            arrowstyle="-|>", mutation_scale=14,
            color="#6c7a89", lw=1.2, alpha=0.85,
            connectionstyle=f"arc3,rad={rad}",
        )
        ax.add_patch(arrow)

    # 2) Draw switches
    for sw_name, pos in positions.items():
        if not network.is_switch(sw_name):
            continue
        cx, cy = pos
        diamond = Polygon(
            [(cx, cy + _SWITCH_HALF), (cx + _SWITCH_HALF, cy),
             (cx, cy - _SWITCH_HALF), (cx - _SWITCH_HALF, cy)],
            closed=True,
            facecolor=_SWITCH_FILL, edgecolor=_SWITCH_EDGE, linewidth=1.5,
        )
        ax.add_patch(diamond)
        ax.text(cx, cy, sw_name, ha="center", va="center",
                fontsize=13, weight="bold", color="black")

    # 3) Draw ECUs (boxed with CUs inside)
    for ecu_name, pos in positions.items():
        if not network.is_ecu(ecu_name):
            continue
        _draw_ecu_box(ax, network.ecus[ecu_name], pos,
                      tasks_by_cu, ecu_colors[ecu_name])


def _draw_ecu_box(
    ax: plt.Axes,
    ecu,
    pos: Tuple[float, float],
    tasks_by_cu: Dict[Tuple[str, str], List[Task]],
    ecu_color: str,
) -> None:
    cx, cy = pos
    cus = list(ecu.computing_units)

    line_h = _ECU_LINE_H
    header_h = _ECU_HEADER_H
    pad = _ECU_PAD
    box_w, box_h = _ecu_box_dims(ecu, tasks_by_cu)

    # Pre-compute per-CU row counts (1 header line + task lines)
    cu_rows = []
    for cu in cus:
        cu_tasks = tasks_by_cu.get((ecu.name, cu.name), [])
        rows = max(1, len(cu_tasks))
        cu_rows.append((cu, cu_tasks, rows))

    # ECU outer box
    outer = FancyBboxPatch(
        (cx - box_w / 2, cy - box_h / 2),
        box_w, box_h,
        boxstyle="round,pad=0.004,rounding_size=0.012",
        edgecolor=ecu_color,
        facecolor=_lighten(ecu_color, 0.18),
        linewidth=2,
    )
    ax.add_patch(outer)

    # ECU title
    ax.text(
        cx, cy + box_h / 2 - header_h * 0.55, ecu.name,
        ha="center", va="center", fontsize=14, weight="bold", color="black",
    )

    # Stack CUs top-to-bottom
    y_top = cy + box_h / 2 - header_h - pad
    for cu, cu_tasks, rows in cu_rows:
        cu_h = line_h * (rows + 1)
        cu_y_bottom = y_top - cu_h
        sub = Rectangle(
            (cx - box_w / 2 + pad, cu_y_bottom),
            box_w - 2 * pad, cu_h,
            edgecolor=ecu_color, facecolor="white",
            linewidth=1.0, alpha=0.95,
        )
        ax.add_patch(sub)
        # CU header
        ax.text(
            cx - box_w / 2 + 2 * pad, y_top - line_h * 0.5, cu.name,
            ha="left", va="center", fontsize=11, color="black",
            weight="bold",
        )
        # Task list inside CU (name only — period/WCET live in the mapping table).
        if cu_tasks:
            for ti, t in enumerate(cu_tasks):
                ax.text(
                    cx, y_top - line_h * (1.0 + ti + 0.5),
                    t.name,
                    ha="center", va="center", fontsize=13,
                    weight="bold", color="black",
                )
        else:
            ax.text(
                cx, y_top - line_h * 1.5, "(idle)",
                ha="center", va="center", fontsize=11,
                weight="bold", color="black",
            )
        y_top = cu_y_bottom


def _dag_positions(
    tasks: Sequence[Task], edges: Sequence[TaskEdge]
) -> Dict[str, Tuple[float, float]]:
    """Layered DAG layout: x = topological depth, y = within-layer slot."""
    task_names = [t.name for t in tasks]
    pred: Dict[str, List[str]] = {n: [] for n in task_names}
    for e in edges:
        if e.consumer in pred and e.producer in pred:
            pred[e.consumer].append(e.producer)

    depth: Dict[str, int] = {n: 0 for n in task_names}
    for n in topological_task_order(tasks, edges):
        if pred[n]:
            depth[n] = max(depth[p] for p in pred[n]) + 1

    by_depth: Dict[int, List[str]] = {}
    for n, d in depth.items():
        by_depth.setdefault(d, []).append(n)

    max_d = max(depth.values()) if depth else 0
    positions: Dict[str, Tuple[float, float]] = {}
    for d, layer in sorted(by_depth.items()):
        layer = sorted(layer)
        for i, n in enumerate(layer):
            x = (d + 1) / (max_d + 2)
            y = 1.0 - (i + 1) / (len(layer) + 1)
            positions[n] = (x, y)
    return positions


def _draw_task_dag(
    ax: plt.Axes,
    tasks: Sequence[Task],
    edges: Sequence[TaskEdge],
    ecu_colors: Dict[str, str],
) -> None:
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("auto")
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)

    tasks_by_name = {t.name: t for t in tasks}
    positions = _dag_positions(tasks, edges)

    # Node ellipse geometry (data coords): larger so bold text fits.
    node_w, node_h = 0.22, 0.16
    geoms = {
        name: ("ellipse", pos, (node_w / 2, node_h / 2))
        for name, pos in positions.items()
    }

    # Edges first (so they sit behind nodes). Anchor on ellipse boundaries.
    for e in edges:
        if e.producer not in positions or e.consumer not in positions:
            continue
        src = positions[e.producer]
        dst = positions[e.consumer]
        a_src = _node_anchor(geoms[e.producer], dst)
        a_dst = _node_anchor(geoms[e.consumer], src)
        arrow = FancyArrowPatch(
            a_src, a_dst,
            arrowstyle="-|>", mutation_scale=18,
            color="black", lw=1.6, alpha=0.95,
            connectionstyle="arc3,rad=0.08",
        )
        ax.add_patch(arrow)
        # Edge label: output bytes if producer declared it
        producer = tasks_by_name.get(e.producer)
        bytes_ = producer.output_sizes.get(e.consumer) if producer else None
        if bytes_ is not None:
            mx = (src[0] + dst[0]) / 2
            my = (src[1] + dst[1]) / 2 + 0.030
            ax.text(
                mx, my, f"{bytes_} B",
                ha="center", va="center", fontsize=12,
                weight="bold", color="black",
                bbox=dict(boxstyle="round,pad=0.25",
                          facecolor="white", edgecolor="black", linewidth=1.0),
            )

    # Nodes: white fill + thick colored border so black text reads cleanly.
    for name, (cx, cy) in positions.items():
        t = tasks_by_name[name]
        color = ecu_colors.get(t.ecu, "#888")
        ellipse = Ellipse(
            (cx, cy), node_w, node_h,
            facecolor=_lighten(color, 0.15), edgecolor=color, linewidth=3.5,
        )
        ax.add_patch(ellipse)
        ax.text(cx, cy + 0.018, name,
                ha="center", va="center", fontsize=16,
                weight="bold", color="black")
        ax.text(cx, cy - 0.030, f"{t.ecu}.{t.cu}",
                ha="center", va="center", fontsize=11,
                weight="bold", color="black")


def _draw_mapping_table(
    ax: plt.Axes,
    tasks: Sequence[Task],
    ecu_colors: Dict[str, str],
) -> None:
    ax.axis("off")

    headers = ["Task", "Period (ms)", "BCET (ms)", "WCET (ms)", "Deadline (ms)",
               "ECU", "CU", "Outputs (bytes)"]
    rows = []
    for t in tasks:
        outs = ", ".join(f"→{k}:{v}" for k, v in sorted(t.output_sizes.items()))
        rows.append([
            t.name,
            f"{t.period_ms:g}", f"{t.bcet_ms:g}", f"{t.wcet_ms:g}",
            f"{t.deadline_ms:g}",
            t.ecu, t.cu, outs or "—",
        ])

    table = ax.table(
        cellText=rows, colLabels=headers,
        loc="center", cellLoc="center",
        colWidths=[0.07, 0.11, 0.10, 0.10, 0.13, 0.09, 0.09, 0.31],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(13)
    table.scale(1.0, 2.0)

    # Header row styling
    for col_i in range(len(headers)):
        cell = table[(0, col_i)]
        cell.set_facecolor("#2C3E50")
        cell.set_text_props(color="white", weight="bold", fontsize=13)
        cell.set_edgecolor("#1B2631")

    # Body: all bold black; ECU column tinted per ECU, zebra-stripe everything else
    ecu_col = headers.index("ECU")
    cu_col = headers.index("CU")
    for r_i, t in enumerate(tasks, start=1):
        base = "#F8F9FA" if r_i % 2 else "#FFFFFF"
        for col_i in range(len(headers)):
            cell = table[(r_i, col_i)]
            cell.set_facecolor(base)
            cell.set_edgecolor("#888")
            cell.set_text_props(color="black", weight="bold", fontsize=13)
        ecu_tint = _lighten(ecu_colors.get(t.ecu, "#888"), 0.35)
        table[(r_i, ecu_col)].set_facecolor(ecu_tint)
        table[(r_i, cu_col)].set_facecolor(_lighten(ecu_colors.get(t.ecu, "#888"), 0.18))
