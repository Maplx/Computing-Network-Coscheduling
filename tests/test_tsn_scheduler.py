from src.dependency_builder import build_dependencies
from src.job_generation import generate_jobs
from src.models import (
    ComputingUnit, DirectedLink, ECU, Network, Route, Switch, Task, TaskEdge,
)
from src.stream_builder import build_streams
from src.tsn_scheduler import LinkCalendar, schedule_streams, tx_duration_ms


def test_tx_duration_basic():
    # 1500 bytes at 100 Mbps = 1500*8/100e6 s = 120 us = 0.12 ms
    assert abs(tx_duration_ms(1500, 100e6) - 0.12) < 1e-9


def test_link_calendar_no_overlap():
    cal = LinkCalendar(DirectedLink("a", "b", 100e6))
    s1 = cal.earliest_slot(0.0, 1.0); cal.reserve(s1, s1 + 1.0)
    s2 = cal.earliest_slot(0.0, 1.0); cal.reserve(s2, s2 + 1.0)
    assert s1 == 0.0
    assert s2 == 1.0


def test_frames_in_order_on_destination_link():
    A = Task("A", 10, 1, 2, 10, "E1", "C1", {"B": 3500})
    B = Task("B", 10, 1, 2, 10, "E2", "C1")
    jobs = generate_jobs([A, B], 10)
    deps = build_dependencies(jobs, [TaskEdge("A", "B")])

    ecus = {"E1": ECU("E1", (ComputingUnit("C1"),)),
            "E2": ECU("E2", (ComputingUnit("C1"),))}
    sws = {"SW": Switch("SW")}
    links = [DirectedLink("E1", "SW", 100e6),
             DirectedLink("SW", "E2", 100e6)]
    net = Network(ecus=ecus, switches=sws, links=links)
    route = Route(links=(net.get_link("E1", "SW"), net.get_link("SW", "E2")))
    streams = build_streams(deps, jobs, {"A": A, "B": B},
                            {("E1", "E2"): route})

    schedule_streams(streams, jobs, links, deps)
    arrivals = [f.arrival_ms for f in streams[0].frames]
    assert arrivals == sorted(arrivals)
    # No overlap on the destination link:
    dst_segs = sorted(
        (seg.start_ms, seg.end_ms)
        for f in streams[0].frames for seg in f.segments
        if seg.link.dst == "E2"
    )
    for (s1, e1), (s2, e2) in zip(dst_segs, dst_segs[1:]):
        assert e1 <= s2 + 1e-9


def test_earliest_bound_is_producer_deadline():
    """First-hop start time should be at least producer's absolute deadline."""
    A = Task("A", 10, 1, 2, 10, "E1", "C1", {"B": 1000})
    B = Task("B", 10, 1, 2, 10, "E2", "C1")
    jobs = generate_jobs([A, B], 10)
    deps = build_dependencies(jobs, [TaskEdge("A", "B")])
    ecus = {"E1": ECU("E1", (ComputingUnit("C1"),)),
            "E2": ECU("E2", (ComputingUnit("C1"),))}
    sws = {"SW": Switch("SW")}
    links = [DirectedLink("E1", "SW", 100e6),
             DirectedLink("SW", "E2", 100e6)]
    net = Network(ecus=ecus, switches=sws, links=links)
    route = Route(links=(net.get_link("E1", "SW"), net.get_link("SW", "E2")))
    streams = build_streams(deps, jobs, {"A": A, "B": B},
                            {("E1", "E2"): route})
    schedule_streams(streams, jobs, links, deps)
    first_seg = streams[0].frames[0].segments[0]
    assert first_seg.start_ms >= jobs["A_0"].deadline_ms - 1e-9
