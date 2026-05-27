# Compute + TSN Co-Scheduling — Layer 1 Baseline Simulator

A small Python research simulator for distributed real-time applications
that mix compute scheduling (on ECU computing units) with network
transmission (on directed TSN-style links).

**Layer 1** is intentionally a *safe baseline*. It does not optimize
anything; it constructs one feasible design point under WCET so that
later layers can refine it. The compute side is driven by **data-aware
EDF schedulers, one per computing unit** — there is no offline timetable.

## What the simulator does

Given a task-level DAG, a task-to-platform mapping, a network topology,
and a route table, Layer 1:

1. generates periodic jobs over one hyperperiod,
2. selects one job-level producer per consumer for every task edge,
3. creates stream instances + frames **only for inter-ECU dependencies**,
4. schedules those frames on per-link calendars (earliest-feasible insertion),
5. simulates non-preemptive data-aware EDF on every computing unit,
6. reports per-job execution, deadline misses, and a feasibility verdict.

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
| **Job** | One periodic instance of a task within the hyperperiod (e.g. `A_0`). |
| **Job-level Dependency** | A selected producer-job → consumer-job pair derived from a task edge. |
| **Intra-ECU dependency** | Producer and consumer share the same ECU; **no stream**. Consumer waits for producer's finish. |
| **Inter-ECU dependency** | Producer and consumer on different ECUs; produces a stream. |
| **Stream Instance** | A logical transmission tied to one inter-ECU dependency. |
| **Frame** | One MTU-sized fragment of a stream. Walks its route hop-by-hop. |
| **Job Chain** | A concrete realization of a task chain — one job per task, traced **backward from a sink job**. Each sink job corresponds to one job chain. |
| **Job Chain Set** | All job chains realizing one task chain over the hyperperiod. |

## Key design rules (Layer 1)

- **WCET only.** Every job runs for exactly its WCET. BCET is stored for future layers.
- **No offline compute timetable.** Each CU runs non-preemptive data-aware EDF.
- **Latest-previous-producer heuristic.** For every task edge `u -> v` and every consumer job `v_j`, select the latest producer `u_i` with `release(u_i) <= release(v_j)` (fall back to `u_0`). Producers can fan out to multiple consumers.
- **No stream for local deps.** Same-ECU dependencies do not transmit; the consumer waits for the producer's `finish_ms` via EDF readiness.
- **Stream-on-finish network availability.** Streams are scheduled inline by the EDF simulator the moment their producer job finishes — the first hop's earliest start is the producer's actual `finish_ms`. The legacy "producer absolute deadline" bound is still available as `tsn_scheduler.schedule_streams` for offline analyses that want a worst-case envelope.
- **No detailed TSN GCL yet.** Each directed link owns a sorted reservation calendar; frame placement is earliest-feasible insertion. Headers and inter-frame gap are intentionally ignored; replace `tx_duration_ms` to add overhead.
- **Routes are given manually.** No routing algorithm in this version.

## Repo layout

```
src/
  models.py             dataclasses for every concept above
  job_generation.py     hyperperiod + periodic job generation
  dag_utils.py          topological sort, task-chain extraction
  dependency_builder.py latest-previous-producer selector
  stream_builder.py     MTU-based frame splitting for inter-ECU deps
  tsn_scheduler.py      per-link calendar + earliest-feasible insertion
  edf_scheduler.py      non-preemptive data-aware EDF per CU
  chain_utils.py        job chain reconstruction from a task chain
  layer1_synthesizer.py end-to-end pipeline (entry point)
  visualization.py      plot_topology / plot_task_dag / plot_mapping_table
                        plot_chain (per-chain Gantt: CU rows + link rows + chain arrows)

examples/
  small_example.py      two configurations of the A -> B -> C example

tests/
  test_*.py             pytest suite (25 tests)

outputs/
  layer1_figures/<ts>/  saved figures from example runs
```

## Running

```powershell
# Run the small example. Saves figures under outputs/layer1_figures/<timestamp>/
python -m examples.small_example

# Run the test suite
python -m pytest tests/ -v
```

## The small example

Task DAG: `A -> B -> C` with periods 10, 10, 20 ms (hyperperiod = 20 ms).

| Task | period | WCET | deadline | output |
| --- | ---: | ---: | ---: | --- |
| A | 10 | 3 | 10 | 3500 B → B |
| B | 10 | 2 | 10 | 1000 B → C |
| C | 20 | 4 | 20 | — |

Two task-to-platform mappings are exercised:

- **Config 1** — every task on its own ECU (`A@ECU1.CU1`, `B@ECU2.CU1`, `C@ECU3.CU1`). All three dependencies are inter-ECU and turn into streams.
- **Config 2** — `A` and `B` share `ECU1` on different CUs (`A@ECU1.CU1`, `B@ECU1.CU2`); `C@ECU2.CU1`. Edge `A→B` is a local dep (no stream); `B→C` is inter-ECU.

The example prints platform summary, jobs, selected dependencies, streams + frames, the per-CU EDF trace, reconstructed job chains, and a feasibility verdict. For each configuration it saves four PNGs:

- `<config>__topology.png` — hardware topology with ECUs (CUs and tasks inside), switches, directed links.
- `<config>__dag.png` — task DAG colored by host ECU, edges labeled with output bytes.
- `<config>__mapping.png` — task → ECU.CU mapping table.
- `<config>__<chain>.png` — per-chain Gantt with CU rows, link rows, and chain arrows.

Expected results with the stream-on-finish bound (each stream's first hop starts at its producer's actual `finish_ms`):

- **Config 1**: FEASIBLE — A_0 finishes at 3 ms, stream A→B arrives at B's ECU around 3.40 ms (three MTU-sized frames), B_0 finishes at 5.40 ms (within its 10 ms deadline), stream B→C arrives at 5.56 ms, C_0 finishes at 9.56 ms.
- **Config 2**: FEASIBLE — A → B is local and instant, B → C only needs the 0.16 ms stream and fits inside C's 20 ms deadline.

Under the legacy conservative bound (producer absolute deadline as first-hop earliest), Config 1 was INFEASIBLE because B's stream could not start before A's 10 ms deadline. That standalone bound is still available via `tsn_scheduler.schedule_streams` if you want to reproduce the worst-case envelope outside the main pipeline.

## Extending

- **Different dependency selectors**: replace `build_dependencies` in `src/dependency_builder.py`; downstream code only consumes `JobDependency` objects.
- **Alternative network bound**: the main pipeline uses producer `finish_ms`. To experiment with other bounds, change the `schedule_outgoing_streams` call site in `src/edf_scheduler.py::simulate_edf`, or call `tsn_scheduler.schedule_streams` directly (which still uses the conservative producer-deadline bound).
- **Real TSN gating**: add gate windows to `LinkCalendar.earliest_slot`.
- **Routing**: precompute or BFS routes from `Network`, then feed the same `routes` map to `run_layer1`.

## Status

- 25 unit tests pass.
- Small example runs end-to-end and saves PNG visualizations.
- No optimization layer yet — that is Layer 2+.
