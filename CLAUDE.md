# CLAUDE.md

Project-level context for Claude Code. Tracked in git so it follows the repo across machines. Mirrors the load-bearing facts that would otherwise only live in per-machine `~/.claude/.../memory/`.

## Scope: only Simulator A (`src/`) is in scope

Do not work on, modify, or propose changes to `tsn_e2e_demo/` (Simulator B) or its run scripts (`run_demo.py`, `run_demo_optimized.py`, `run_dual_switch_search.py`, `dual_switch_two_ecu_spec.{md,py}`). Treat that folder as a parked archive.

**Why:** the user explicitly stated they only care about the `src/` simulator and moved every Simulator-B-related file into `tsn_e2e_demo/` to get it out of the repo root. Reopening that folder wastes their time.

**How to apply:**
- New features, visualizations, refactors, tests → land in `src/`, `examples/`, `tests/` only.
- If a request is ambiguous about which simulator, assume Simulator A and confirm before touching `tsn_e2e_demo/`.
- If a change in `src/` would require parallel updates in `tsn_e2e_demo/` to stay consistent, skip the `tsn_e2e_demo/` side and note it in the response rather than silently editing.
- The only acceptable edits inside `tsn_e2e_demo/` are mechanical moves/cleanups the user explicitly requests.

## Repo layout

```
src/                                  # Simulator A: "Layer 1" baseline (data-aware EDF + MTU frames)
  models.py                           # dataclasses for every concept (ECU, CU, Switch, Task, Job, Stream, ...)
  job_generation.py                   # hyperperiod + periodic job generation
  dag_utils.py                        # topological sort, task-chain extraction
  dependency_builder.py               # latest-previous-producer selector
  stream_builder.py                   # MTU-based frame splitting for inter-ECU deps
  tsn_scheduler.py                    # per-link calendar + earliest-feasible insertion
  edf_scheduler.py                    # non-preemptive data-aware EDF per CU + inline stream scheduling
  chain_utils.py                      # job chain reconstruction from a task chain
  layer1_synthesizer.py               # end-to-end pipeline (entry point)
  visualization.py                    # plot_topology / plot_task_dag / plot_mapping_table / plot_chain
examples/small_example.py             # Driver for Simulator A
tests/                                # pytest suite for Simulator A
tsn_e2e_demo/                         # Simulator B — PARKED, do not modify (see scope above)
outputs/                              # Generated figures (Gantt PNGs etc.)
```

**Entry point:** `python -m examples.small_example` (runs A→B→C task chain in 2 configs and saves overview + Gantt PNGs).
**Tests:** `python -m pytest tests/ -v`.

## Simulator A — Layer 1 baseline

**Goal**: produce one feasible design point under WCET; no optimization.

**Pipeline** (`layer1_synthesizer.run_layer1`):
1. `job_generation.generate_jobs` — periodic jobs across one hyperperiod.
2. `dependency_builder.build_dependencies` — latest-previous-producer selector per task edge.
3. `stream_builder.build_streams` — MTU-sized frames for **inter-ECU** deps only (same-ECU = instant via EDF readiness).
4. `edf_scheduler.simulate_edf` — **joint** non-preemptive data-aware EDF + inline stream scheduling, **one scheduler per CU** (not per ECU). When a producer job finishes, its outgoing inter-ECU streams are placed on the per-link calendars immediately, using the producer's actual `finish_ms` as the earliest first-hop start. Ties broken by deadline, then release, then job_id.
5. Returns `SimulationResult` with executions, deadline misses, feasibility verdict, plus the populated per-link calendars.

**Legacy conservative bound**: `tsn_scheduler.schedule_streams` still exists as a standalone utility that uses producer absolute deadline as the first-hop bound — kept for offline worst-case envelope analyses and direct tests. The main pipeline does NOT call it.

## Key design rules

- **WCET-only execution by default.** Every `Job` carries `bcet_ms`, `wcet_ms`, and `c_ms` (actual compute time, defaults to `wcet_ms` via `__post_init__`). The EDF scheduler uses `j.c_ms` — override at the job level for sensitivity studies, no scheduler changes needed.
- **No offline compute timetable.** Each CU runs non-preemptive data-aware EDF.
- **Latest-previous-producer heuristic.** For every task edge `u -> v` and every consumer job `v_j`, select the latest producer `u_i` with `release(u_i) <= release(v_j)` (fall back to `u_0`). Producers can fan out to multiple consumers.
- **No stream for local deps.** Same-ECU dependencies do not transmit; the consumer waits for the producer's `finish_ms` via EDF readiness.
- **Stream-on-finish network availability.** Streams are scheduled inline by the EDF simulator the moment their producer job finishes — the first hop's earliest start is the producer's actual `finish_ms`.
- **No detailed TSN GCL yet.** Each directed link owns a sorted reservation calendar; frame placement is earliest-feasible insertion.
- **Routes are given manually.** No routing algorithm in this version. See below.
- **Same-ECU deps generate no stream** — consumer just waits for producer's `finish_ms`.

## Routing is out of scope

This project does not implement any routing algorithm. The Layer 1 simulator does not compute paths between ECUs. Routes are always given by the user as a manual `Dict[(src_ecu, dst_ecu), Route]` and passed into `run_layer1`.

**Why:** the user explicitly scoped this out for the baseline ("我们都不做routing，默认routing是给定的"; Layer 1 spec, section 1: "For now, routes can be given manually. Do not implement routing algorithms yet.").

**How to apply:**
- Never add BFS / shortest-path / multi-path routing to `src/models.py::Network` or anywhere else.
- When adding new scenarios or examples, hand-build the `routes` dict by calling `network.get_link(src, dst)` and assembling `Route(links=(...))` tuples manually.
- If a new dependency requests a route that isn't in the table, raise a clear error (`stream_builder.build_streams` already does this).
- Do not suggest auto-routing as a "next step" or improvement.

## Concept glossary

| Concept | Definition |
| --- | --- |
| **ECU** | Compute node hosting one or more computing units. Runs tasks. |
| **Computing Unit (CU)** | One scheduling domain inside an ECU. **EDF is per CU**, not per ECU. |
| **Switch** | Network node that only forwards frames; runs no tasks. |
| **Directed Link** | One direction of a physical Ethernet connection. A bidirectional connection is two directed links. |
| **Route** | Ordered list of directed links from source ECU to destination ECU. |
| **Task** | Periodic computation template: `period, BCET, WCET, deadline, ECU/CU, output sizes per successor`. |
| **Task DAG** | Directed acyclic graph of tasks; edges are data dependencies. |
| **Task Chain** | A path in the task DAG, e.g. `A -> B -> C`. |
| **Job** | One periodic instance of a task within the hyperperiod (e.g. `A_0`). Carries `bcet_ms`, `wcet_ms`, and `c_ms` (actual compute time, defaults to WCET). |
| **Job-level Dependency** | A selected producer-job → consumer-job pair derived from a task edge. |
| **Intra-ECU dependency** | Producer and consumer share the same ECU; **no stream**. Consumer waits for producer's finish. |
| **Inter-ECU dependency** | Producer and consumer on different ECUs; produces a stream. |
| **Stream Instance** | A logical transmission tied to one inter-ECU dependency. |
| **Frame** | One MTU-sized fragment of a stream. Walks its route hop-by-hop. |
| **Job Chain** | A concrete realization of a task chain — one job per task, traced **backward from a sink job**. Each sink job corresponds to one job chain. |
| **Job Chain Set** | All job chains realizing one task chain over the hyperperiod. |
