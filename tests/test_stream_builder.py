from src.dependency_builder import build_dependencies
from src.job_generation import generate_jobs
from src.models import (
    ComputingUnit, DirectedLink, ECU, Network, Route, Switch, Task, TaskEdge,
)
from src.stream_builder import build_streams


def _net():
    ecus = {
        "E1": ECU("E1", (ComputingUnit("C1"),)),
        "E2": ECU("E2", (ComputingUnit("C1"),)),
    }
    sws = {"SW": Switch("SW")}
    links = [
        DirectedLink("E1", "SW", 100e6),
        DirectedLink("SW", "E2", 100e6),
    ]
    n = Network(ecus=ecus, switches=sws, links=links)
    route = Route(links=(n.get_link("E1", "SW"), n.get_link("SW", "E2")))
    return n, {("E1", "E2"): route}


def test_mtu_split_produces_three_frames():
    A = Task("A", 10, 1, 2, 10, "E1", "C1", {"B": 3500})
    B = Task("B", 10, 1, 2, 10, "E2", "C1")
    jobs = generate_jobs([A, B], 10)
    deps = build_dependencies(jobs, [TaskEdge("A", "B")])
    _net_, routes = _net()
    streams = build_streams(deps, jobs, {"A": A, "B": B}, routes, mtu_bytes=1500)
    assert len(streams) == 1
    s = streams[0]
    assert [f.size_bytes for f in s.frames] == [1500, 1500, 500]
    assert all(f.stream_id == s.stream_id for f in s.frames)


def test_local_dep_produces_no_stream():
    A = Task("A", 10, 1, 2, 10, "E1", "C1", {"B": 3500})
    B = Task("B", 10, 1, 2, 10, "E1", "C2")
    jobs = generate_jobs([A, B], 10)
    deps = build_dependencies(jobs, [TaskEdge("A", "B")])
    _net_, routes = _net()
    streams = build_streams(deps, jobs, {"A": A, "B": B}, routes)
    assert streams == []
    assert all(d.stream_id is None for d in deps)


def test_zero_payload_produces_empty_frame_list():
    A = Task("A", 10, 1, 2, 10, "E1", "C1", {"B": 0})
    B = Task("B", 10, 1, 2, 10, "E2", "C1")
    jobs = generate_jobs([A, B], 10)
    deps = build_dependencies(jobs, [TaskEdge("A", "B")])
    _net_, routes = _net()
    streams = build_streams(deps, jobs, {"A": A, "B": B}, routes)
    assert len(streams) == 1
    assert streams[0].frames == []
