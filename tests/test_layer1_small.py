"""End-to-end smoke test: both small-example configurations."""

from examples.small_example import (
    build_network_three_ecus,
    tasks_config1,
    tasks_config2,
)
from src.dag_utils import extract_task_chains
from src.layer1_synthesizer import run_layer1
from src.models import TaskEdge


_EDGES = [TaskEdge("A", "B"), TaskEdge("B", "C")]


def test_config2_is_feasible():
    network, routes = build_network_three_ecus()
    result, _ = run_layer1(tasks_config2(), _EDGES, network, routes)
    assert result.feasible is True
    assert not result.deadline_misses
    assert not result.unfinished_jobs


def test_config1_local_to_remote_picks_up_stream_only_for_inter_ecu():
    network, routes = build_network_three_ecus()
    result, _ = run_layer1(tasks_config1(), _EDGES, network, routes)
    # All three deps are inter-ECU in config1.
    assert all(not d.is_local for d in result.dependencies)
    assert len(result.streams) == len(result.dependencies)


def test_task_chains_extracted_from_dag():
    chains = extract_task_chains(tasks_config1(), _EDGES)
    assert len(chains) == 1
    assert chains[0].tasks == ("A", "B", "C")
