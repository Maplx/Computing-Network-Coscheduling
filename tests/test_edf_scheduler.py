from src.edf_scheduler import simulate_edf
from src.job_generation import generate_jobs
from src.models import JobDependency, Task


def test_single_cu_edf_picks_earliest_deadline():
    # Both released at 0; B has earlier deadline -> runs first on the shared CU.
    A = Task("A", 10, 1, 2, 10, "E1", "C1")  # deadline 10
    B = Task("B", 10, 1, 2,  5, "E1", "C1")  # deadline 5
    jobs = generate_jobs([A, B], 10)
    execs, misses, unfin, feas, _cals = simulate_edf(jobs, [], [])
    assert execs["B_0"].start_ms == 0.0
    assert execs["A_0"].start_ms == 2.0  # after B finishes
    assert not misses and not unfin and feas


def test_local_dep_blocks_consumer_until_producer_finish():
    A = Task("A", 10, 1, 3, 10, "E1", "C1")
    B = Task("B", 10, 1, 2, 10, "E1", "C2")
    jobs = generate_jobs([A, B], 10)
    deps = [JobDependency("A_0", "B_0", "A", "B", is_local=True)]
    execs, _, _, feas, _cals = simulate_edf(jobs, deps, [])
    assert execs["B_0"].start_ms >= execs["A_0"].finish_ms - 1e-9
    assert feas


def test_deadline_miss_is_detected():
    # WCET > deadline.
    A = Task("A", 10, 1, 12, 10, "E1", "C1")
    jobs = generate_jobs([A], 10)
    execs, misses, _unfin, feas, _cals = simulate_edf(jobs, [], [])
    assert misses == ["A_0"]
    assert not feas
    assert execs["A_0"].deadline_miss is True


def test_deadlock_returns_unfinished():
    # Job depends on a stream that has no arrival -> unschedulable.
    A = Task("A", 10, 1, 2, 10, "E1", "C1")
    jobs = generate_jobs([A], 10)
    # Reference a producer that doesn't exist in `executions`; mark inter-ECU.
    deps = [JobDependency("X_0", "A_0", "X", "A", is_local=True)]
    execs, _misses, unfin, feas, _cals = simulate_edf(jobs, deps, [])
    assert "A_0" in unfin
    assert not feas
