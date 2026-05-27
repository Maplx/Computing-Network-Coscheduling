"""Layer 1 small example: task chain A -> B -> C in two configurations.

Configuration 1 (all inter-ECU):
  A on ECU1.CU1, B on ECU2.CU1, C on ECU3.CU1
Configuration 2 (mixed local + inter-ECU):
  A on ECU1.CU1, B on ECU1.CU2, C on ECU2.CU1

Run from the repo root:
    python -m examples.small_example
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Tuple

# Allow `python examples/small_example.py` from the repo root.
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.chain_utils import build_job_chain_set
from src.dag_utils import extract_task_chains
from src.layer1_synthesizer import run_layer1
from src.models import (
    DirectedLink,
    ECU,
    ComputingUnit,
    Network,
    Route,
    Switch,
    Task,
    TaskEdge,
)
from src.stream_builder import DEFAULT_MTU_BYTES
from src.visualization import (
    plot_chain,
    plot_mapping_table,
    plot_task_dag,
    plot_topology,
)


DEFAULT_LINK_RATE_BPS = 100e6  # 100 Mbps


# ============================================================
# Platform builders
# ============================================================

def build_network_three_ecus(rate_bps: float = DEFAULT_LINK_RATE_BPS) -> Tuple[
    Network, Dict[Tuple[str, str], Route]
]:
    """ECU1, ECU2, ECU3 each connected bidirectionally to one switch SW1."""
    ecus = {
        "ECU1": ECU(name="ECU1", computing_units=(ComputingUnit("CU1"), ComputingUnit("CU2"))),
        "ECU2": ECU(name="ECU2", computing_units=(ComputingUnit("CU1"),)),
        "ECU3": ECU(name="ECU3", computing_units=(ComputingUnit("CU1"),)),
    }
    switches = {"SW1": Switch(name="SW1")}
    links = [
        DirectedLink("ECU1", "SW1", rate_bps),
        DirectedLink("SW1", "ECU1", rate_bps),
        DirectedLink("ECU2", "SW1", rate_bps),
        DirectedLink("SW1", "ECU2", rate_bps),
        DirectedLink("ECU3", "SW1", rate_bps),
        DirectedLink("SW1", "ECU3", rate_bps),
    ]
    network = Network(ecus=ecus, switches=switches, links=links)

    def by(src: str, dst: str) -> DirectedLink:
        return network.get_link(src, dst)  # type: ignore[return-value]

    routes = {
        ("ECU1", "ECU2"): Route(links=(by("ECU1", "SW1"), by("SW1", "ECU2"))),
        ("ECU1", "ECU3"): Route(links=(by("ECU1", "SW1"), by("SW1", "ECU3"))),
        ("ECU2", "ECU1"): Route(links=(by("ECU2", "SW1"), by("SW1", "ECU1"))),
        ("ECU2", "ECU3"): Route(links=(by("ECU2", "SW1"), by("SW1", "ECU3"))),
        ("ECU3", "ECU1"): Route(links=(by("ECU3", "SW1"), by("SW1", "ECU1"))),
        ("ECU3", "ECU2"): Route(links=(by("ECU3", "SW1"), by("SW1", "ECU2"))),
    }
    return network, routes


# ============================================================
# Task sets
# ============================================================

def tasks_config1():
    """Every task on its own ECU: A->B->C are all inter-ECU."""
    return [
        Task(name="A", period_ms=10.0, bcet_ms=1.0, wcet_ms=3.0,
             deadline_ms=10.0, ecu="ECU1", cu="CU1",
             output_sizes={"B": 3500}),
        Task(name="B", period_ms=10.0, bcet_ms=1.0, wcet_ms=2.0,
             deadline_ms=10.0, ecu="ECU2", cu="CU1",
             output_sizes={"C": 1000}),
        Task(name="C", period_ms=20.0, bcet_ms=2.0, wcet_ms=4.0,
             deadline_ms=20.0, ecu="ECU3", cu="CU1"),
    ]


def tasks_config2():
    """A and B share ECU1 (different CUs); C on ECU2."""
    return [
        Task(name="A", period_ms=10.0, bcet_ms=1.0, wcet_ms=3.0,
             deadline_ms=10.0, ecu="ECU1", cu="CU1",
             output_sizes={"B": 3500}),
        Task(name="B", period_ms=10.0, bcet_ms=1.0, wcet_ms=2.0,
             deadline_ms=10.0, ecu="ECU1", cu="CU2",
             output_sizes={"C": 1000}),
        Task(name="C", period_ms=20.0, bcet_ms=2.0, wcet_ms=4.0,
             deadline_ms=20.0, ecu="ECU2", cu="CU1"),
    ]


# ============================================================
# Pretty printing
# ============================================================

def print_platform_summary(network: Network) -> None:
    print("\n--- Platform ---")
    for ecu in network.ecus.values():
        cus = [cu.name for cu in ecu.computing_units]
        print(f"  ECU {ecu.name}: CUs={cus}")
    print(f"  Switches: {sorted(network.switches.keys())}")
    print(f"  Links:")
    for ln in network.links:
        print(f"    {ln.src} -> {ln.dst} @ {ln.rate_bps/1e6:.0f} Mbps")


def print_jobs(result) -> None:
    print("\n--- Generated jobs ---")
    for j in sorted(result.jobs.values(),
                    key=lambda j: (j.release_ms, j.task, j.instance_idx)):
        print(f"  {j.job_id:6s}  release={j.release_ms:5.1f}ms  "
              f"deadline={j.deadline_ms:5.1f}ms  on {j.ecu}.{j.cu}")


def print_dependencies(result) -> None:
    print("\n--- Selected job-level dependencies ---")
    for d in result.dependencies:
        kind = "LOCAL" if d.is_local else "NET  "
        link_info = f"stream={d.stream_id}" if d.stream_id else ""
        print(f"  [{kind}] {d.producer_job_id} -> {d.consumer_job_id}  {link_info}")


def print_streams(result) -> None:
    print("\n--- Streams and frames ---")
    if not result.streams:
        print("  (no inter-ECU streams)")
        return
    for s in result.streams:
        print(f"  {s.stream_id}: {s.src_ecu} -> {s.dst_ecu}  "
              f"size={s.size_bytes}B  frames={len(s.frames)}  "
              f"arrival={s.arrival_ms:.4f}ms")
        for f in s.frames:
            seg_str = "; ".join(
                f"{seg.link.src}->{seg.link.dst} [{seg.start_ms:.4f},{seg.end_ms:.4f})"
                for seg in f.segments
            )
            print(f"    {f.frame_id} ({f.size_bytes}B): {seg_str}")


def print_executions(result) -> None:
    print("\n--- EDF execution trace (per CU) ---")
    by_cu = {}
    for e in result.executions.values():
        by_cu.setdefault((e.ecu, e.cu), []).append(e)
    for cu_key in sorted(by_cu):
        ecu, cu = cu_key
        print(f"  {ecu}.{cu}:")
        for e in sorted(by_cu[cu_key], key=lambda e: e.start_ms):
            tag = "MISS" if e.deadline_miss else "ok"
            print(f"    {e.job_id:6s}  [{e.start_ms:6.3f}, {e.finish_ms:6.3f})  "
                  f"dl={e.deadline_ms:5.1f}  [{tag}]")


def print_job_chains(task_chains, jcs) -> None:
    print("\n--- Job chains ---")
    for tc in task_chains:
        print(f"  Task chain '{tc.name}':")
        for chain in jcs.get(tc.name, []):
            print(f"    {' -> '.join(chain)}")


def print_feasibility(result) -> None:
    print("\n--- Feasibility ---")
    print(f"  hyperperiod: {result.hyperperiod_ms} ms")
    print(f"  jobs scheduled: {len(result.executions)} / {len(result.jobs)}")
    print(f"  deadline misses: {result.deadline_misses or 'none'}")
    print(f"  unfinished:      {result.unfinished_jobs or 'none'}")
    print(f"  FEASIBLE = {result.feasible}")


# ============================================================
# Run one configuration end-to-end
# ============================================================

def run_one(config_name: str, tasks, network, routes, save_dir: Path):
    edges = [TaskEdge("A", "B"), TaskEdge("B", "C")]
    task_chains = extract_task_chains(tasks, edges)

    print("\n" + "=" * 78)
    print(f"  Configuration: {config_name}")
    print("=" * 78)

    print_platform_summary(network)

    save_dir.mkdir(parents=True, exist_ok=True)
    topo_path = save_dir / f"{config_name}__topology.png"
    dag_path = save_dir / f"{config_name}__dag.png"
    map_path = save_dir / f"{config_name}__mapping.png"
    plot_topology(
        network=network, tasks=tasks,
        title=f"{config_name} — system topology",
        save_path=str(topo_path), show_plot=False,
    )
    plot_task_dag(
        tasks=tasks, edges=edges,
        title=f"{config_name} — task DAG",
        save_path=str(dag_path), show_plot=False,
    )
    plot_mapping_table(
        tasks=tasks,
        title=f"{config_name} — task → ECU.CU mapping",
        save_path=str(map_path), show_plot=False,
    )
    print(f"  topology figure saved to: {topo_path}")
    print(f"  DAG figure saved to:      {dag_path}")
    print(f"  mapping table saved to:   {map_path}")

    result, _calendars = run_layer1(tasks, edges, network, routes,
                                    mtu_bytes=DEFAULT_MTU_BYTES)

    print_jobs(result)
    print_dependencies(result)
    print_streams(result)
    print_executions(result)

    jcs = build_job_chain_set(task_chains, result.dependencies, result.jobs)
    print_job_chains(task_chains, jcs)
    print_feasibility(result)

    tasks_by_name = {t.name: t for t in tasks}
    for tc in task_chains:
        safe_chain = "".join(
            ch if ch.isalnum() else "_" for ch in tc.name
        ).strip("_")
        fig_path = save_dir / f"{config_name}__{safe_chain}.png"
        plot_chain(
            result,
            task_chain=tc,
            job_chains=jcs.get(tc.name, []),
            tasks_by_name=tasks_by_name,
            title=f"{config_name} — {tc.name}",
            save_path=str(fig_path),
            show_plot=False,
        )
        print(f"  chain figure saved to: {fig_path}")
    return result


def main() -> None:
    network, routes = build_network_three_ecus()
    out = Path("outputs") / "layer1_figures" / datetime.now().strftime("%Y%m%d_%H%M%S")

    run_one("config1_all_inter_ecu", tasks_config1(), network, routes, out)
    run_one("config2_mixed_local",   tasks_config2(), network, routes, out)


if __name__ == "__main__":
    main()
