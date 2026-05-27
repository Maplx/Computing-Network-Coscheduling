from src.job_generation import generate_jobs, hyperperiod_ms
from src.models import Task


def _t(name, period, wcet=1.0, ecu="E", cu="C"):
    return Task(name=name, period_ms=period, bcet_ms=0.5, wcet_ms=wcet,
                deadline_ms=period, ecu=ecu, cu=cu)


def test_hyperperiod_integer_periods():
    assert hyperperiod_ms([_t("A", 10), _t("B", 10), _t("C", 20)]) == 20.0


def test_hyperperiod_fractional_periods():
    # lcm(2.5, 5.0) = 5.0
    assert hyperperiod_ms([_t("A", 2.5), _t("B", 5.0)]) == 5.0


def test_job_counts_over_hyperperiod():
    tasks = [_t("A", 10), _t("B", 10), _t("C", 20)]
    jobs = generate_jobs(tasks, horizon_ms=20.0)
    counts = {}
    for j in jobs.values():
        counts[j.task] = counts.get(j.task, 0) + 1
    assert counts == {"A": 2, "B": 2, "C": 1}


def test_job_release_and_deadline():
    [j] = list(generate_jobs([_t("A", 10)], horizon_ms=10).values())
    assert j.release_ms == 0.0
    assert j.deadline_ms == 10.0
    assert j.instance_idx == 0
    assert j.job_id == "A_0"
