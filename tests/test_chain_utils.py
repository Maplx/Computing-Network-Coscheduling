from src.chain_utils import build_job_chain_set, reconstruct_job_chains
from src.dag_utils import extract_task_chains
from src.dependency_builder import build_dependencies
from src.job_generation import generate_jobs
from src.models import Task, TaskChain, TaskEdge


def test_three_task_chain_reconstruction():
    A = Task("A", 10, 1, 2, 10, "E1", "C1", {"B": 100})
    B = Task("B", 10, 1, 2, 10, "E2", "C1", {"C": 100})
    C = Task("C", 20, 1, 4, 20, "E3", "C1")
    jobs = generate_jobs([A, B, C], 20)
    deps = build_dependencies(jobs, [TaskEdge("A", "B"), TaskEdge("B", "C")])
    tc = TaskChain(name="A->B->C", tasks=("A", "B", "C"))
    chains = reconstruct_job_chains(tc, deps, jobs)
    assert chains == [["A_0", "B_0", "C_0"]]


def test_extract_task_chains_finds_all_paths():
    A = Task("A", 10, 1, 2, 10, "E1", "C1", {"B": 100, "C": 100})
    B = Task("B", 10, 1, 2, 10, "E2", "C1", {"D": 100})
    C = Task("C", 10, 1, 2, 10, "E3", "C1", {"D": 100})
    D = Task("D", 10, 1, 2, 10, "E4", "C1")
    chains = extract_task_chains(
        [A, B, C, D],
        [TaskEdge("A", "B"), TaskEdge("A", "C"),
         TaskEdge("B", "D"), TaskEdge("C", "D")],
    )
    path_sets = {tuple(c.tasks) for c in chains}
    assert path_sets == {("A", "B", "D"), ("A", "C", "D")}


def test_job_chain_set_groups_by_task_chain():
    A = Task("A", 10, 1, 2, 10, "E1", "C1", {"B": 100})
    B = Task("B", 10, 1, 2, 10, "E2", "C1")
    jobs = generate_jobs([A, B], 20)
    deps = build_dependencies(jobs, [TaskEdge("A", "B")])
    tcs = [TaskChain("A->B", ("A", "B"))]
    out = build_job_chain_set(tcs, deps, jobs)
    assert out == {"A->B": [["A_0", "B_0"], ["A_1", "B_1"]]}
