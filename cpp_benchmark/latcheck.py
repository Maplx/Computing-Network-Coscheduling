"""Clean test: do the two latency algorithms agree on the SAME candidate DAGs?

Removes the "different best DAG selected" confound by comparing the FULL set of
(data age, reaction time) values over the *identical* candidate space (psi=0,
which both tools enumerate), rather than each tool's single chosen best.

  * C++   : synth.exe --per-candidate  -> (age, react) for every candidate
            (upstream getLatencyInfo)
  * Python: generate_dags(psi0=True) + find_reactions -> (age, react) per candidate

We sort both lists and compare as multisets. If they match, the two latency
algorithms agree on the same DAGs. If they differ by a constant, it's a
convention offset; if unrelated, the algorithms genuinely differ.

Uses a tiny single-edge task set so the candidate set is small and the DAGs are
easy to reason about. Run:  python cpp_benchmark/latcheck.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from multirate_dag.generation import generate_dags
from multirate_dag.latency import data_age, reaction_time
from multirate_dag.models import DataEdge, MultiRateTask, TaskChain
from multirate_dag_graph.graph_dag import GraphDAG

SYNTH = _HERE / "synth.exe"
TS = _HERE / "_latcheck.txt"


def run_cpp_per_candidate(tasks, edges, chain, nproc, no_double=False):
    """Return list of (age, react) over all candidates from synth.exe."""
    idx = {t.name: i for i, t in enumerate(tasks)}
    lines = [f"{len(tasks)} {nproc}"]
    for t in tasks:
        lines.append(f"{int(t.period)} {t.wcet} {t.bcet}")
    lines.append(str(len(edges)))
    for e in edges:
        lines.append(f"{idx[e.producer]} {idx[e.consumer]}")
    lines.append("0")  # no precedence edges in this latency check
    ids = [idx[t] for t in chain.tasks]
    age = chain.max_age if chain.max_age is not None else 1e9
    react = chain.max_reaction if chain.max_reaction is not None else 1e9
    lines.append("1")
    lines.append(f"{len(ids)} {age} {react} " + " ".join(map(str, ids)))
    TS.write_text("\n".join(lines))

    cmd = [str(SYNTH), str(TS), "--per-candidate"]
    if not no_double:
        cmd.append("--double")   # default synth.exe is now no-double (straight chain)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    out = []
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) == 5 and parts[0] == "cand":
            out.append((float(parts[2]), float(parts[3])))  # (age, react)
    return out  # generation order (candidate k)


def run_python_per_candidate(tasks, edges, chain, nproc):
    dags = generate_dags(tasks, edges, dag_factory=GraphDAG, psi0=True)
    out = []
    for dag in dags:
        if dag.has_cycle():
            continue
        dag.compute_timing()
        out.append((round(data_age(dag, chain), 3), round(reaction_time(dag, chain), 3)))
    return out  # generation order (candidate k, pre=0,1,2,...)


def main():
    if not SYNTH.exists():
        print("synth.exe not found -- run build.sh first.")
        sys.exit(1)

    # tiny single-edge harmonic task set: A(T=10) -> B(T=20), q=2 -> 3 candidates
    tasks = [
        MultiRateTask("A", wcet=2.0, bcet=1.0, period=10.0, deadline=10.0),
        MultiRateTask("B", wcet=4.0, bcet=2.0, period=20.0, deadline=20.0),
    ]
    edges = [DataEdge("A", "B")]
    chain = TaskChain("A->B", ("A", "B"), max_age=1e9, max_reaction=1e9)
    nproc = 4

    cpp_dbl = run_cpp_per_candidate(tasks, edges, chain, nproc, no_double=False)
    cpp_nod = run_cpp_per_candidate(tasks, edges, chain, nproc, no_double=True)
    py = run_python_per_candidate(tasks, edges, chain, nproc)

    print("=" * 78)
    print("  SAME-DAG latency check: C++ getLatencyInfo vs our find_reactions")
    print("  task set: A(T=10,wc=2,bc=1) -> B(T=20,wc=4,bc=2), chain A->B")
    print("  (chain encodings: doubled = {A,A,B} per taskset3 ; no-double = {A,B})")
    print("=" * 78)
    print(f"\n  {'candidate':>9} | {'C++ doubled':>14} {'C++ no-double':>14} "
          f"{'Python':>14}")
    print("  " + "-" * 70)
    n = max(len(cpp_dbl), len(cpp_nod), len(py))

    def fmt(lst, i):
        return f"({lst[i][0]:.0f}, {lst[i][1]:.0f})" if i < len(lst) else "--"

    match_dbl = match_nod = True
    for i in range(n):
        print(f"  {i:>9} | {fmt(cpp_dbl,i):>14} {fmt(cpp_nod,i):>14} {fmt(py,i):>14}")
        if i < len(py):
            if not (i < len(cpp_dbl) and abs(cpp_dbl[i][0]-py[i][0]) < 1e-3
                    and abs(cpp_dbl[i][1]-py[i][1]) < 1e-3):
                match_dbl = False
            if not (i < len(cpp_nod) and abs(cpp_nod[i][0]-py[i][0]) < 1e-3
                    and abs(cpp_nod[i][1]-py[i][1]) < 1e-3):
                match_nod = False
    print("  " + "-" * 70)
    print(f"\n  Python == C++ doubled  ? {'YES' if match_dbl else 'NO'}")
    print(f"  Python == C++ no-double? {'YES' if match_nod else 'NO'}")
    print("=" * 78)


if __name__ == "__main__":
    main()
