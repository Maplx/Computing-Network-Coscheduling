# README — Computing + Networking Co-Scheduling Project Context

## 0. Project Summary

This project studies **data-aware real-time scheduling for distributed automotive/industrial systems with both computing and TSN networking**.

The current focus is the **layer-one problem**:

> Given a multi-rate task DAG, a distributed ECU/switch/link platform, and a data-aware EDF runtime scheduler, synthesize and verify a realizable job-chain set and TSN frame-hop schedule such that all compute jobs meet deadlines, all cause-effect chains satisfy latency bounds, and all remote data transmissions are physically schedulable on TSN links.

This is not only a computing scheduling problem and not only a TSN scheduling problem. The hard part is the coupling:

* computing jobs need specific producer data before they become ready;
* producer-consumer job pairings are not known in advance for multi-rate chains;
* remote producer-consumer dependencies require TSN transmissions;
* TSN transmissions have physical constraints such as link serialization, gate control, multi-hop order, frame fragmentation, and FIFO queue order.

The current research direction is to extend existing **job-level dependency / single-rate DAG generation** methods with **network-aware frame-hop nodes** and **TSN physical consistency constraints**.

---

## 1. Layer-One Problem

### 1.1 Informal Problem Statement

We are given a distributed real-time application consisting of periodic tasks with data dependencies. Tasks are mapped to ECUs/compute units. If two dependent tasks are on different ECUs, data must be transmitted over a TSN network.

At runtime, each compute unit runs **data-aware EDF**:

> A job is visible to EDF only after its release time has arrived and all required producer data has arrived.

Therefore, we must decide not only when network frames are sent, but also **which producer job feeds which consumer job**.

The output of layer one is:

1. A **job-chain set** for each task-level cause-effect chain.
2. A **job-level DAG** that explicitly represents selected producer-consumer dependencies.
3. A **TSN frame-hop schedule** for every remote data dependency.
4. A verification result showing that:

   * every compute job can meet its deadline;
   * every selected cause-effect job chain satisfies its latency bound;
   * every frame transmission is schedulable on the TSN network;
   * all physical network constraints are respected.

---

## 2. Application Model

### 2.1 Task DAG

The application is modeled as a directed acyclic graph:

```text
G_task = (T, E_task)
```

where:

* `T` is the set of periodic tasks.
* `E_task` is the set of task-level data dependencies.

A task is denoted:

```text
τ_i = (C_i, T_i, D_i, ECU_i, core_i)
```

where:

* `C_i`: worst-case execution time;
* `T_i`: period;
* `D_i`: relative deadline;
* `ECU_i`: ECU where the task executes;
* `core_i` or `compute_unit_i`: compute resource where the task runs.

A task dependency is denoted:

```text
τ_p -> τ_c
```

meaning task `τ_c` consumes data produced by task `τ_p`.

Important: A task-level edge does not directly tell us which job of `τ_p` feeds which job of `τ_c`. That job-level pairing is the core decision variable.

---

### 2.2 Job Model

Each periodic task generates job instances over a hyperperiod or analysis horizon.

A job is denoted:

```text
τ_i^k
```

where:

* `i` is the task index;
* `k` is the job index.

Each job has:

```text
release time: r_i^k
deadline: d_i^k
WCET: C_i
```

A task-level dependency:

```text
τ_p -> τ_c
```

expands into candidate job-level dependencies:

```text
τ_p^a -> τ_c^b
```

The problem must choose which candidate producer job is used by each consumer job.

---

### 2.3 Cause-Effect Chain

A cause-effect chain is a path in the task DAG:

```text
τ_1 -> τ_2 -> ... -> τ_m
```

A corresponding job chain is:

```text
τ_1^{k1} -> τ_2^{k2} -> ... -> τ_m^{km}
```

A **job-chain set** is the set of all job chains generated for one task-level cause-effect chain over the analysis horizon.

Each cause-effect chain has a latency or data-age bound. The selected job-level dependencies must make all resulting job chains satisfy that bound.

---

## 3. System Model

### 3.1 Distributed Platform

The platform contains:

* ECUs;
* compute units inside ECUs;
* TSN switches;
* directed links between ECUs and switches;
* output queues per link;
* link rates;
* TSN gate-control schedules.

The platform can be modeled as a directed network graph:

```text
G_net = (V_net, E_net)
```

where:

* `V_net` contains ECUs and switches;
* `E_net` contains directed physical links.

A route from source ECU to destination ECU may be assumed given in the current formulation, unless route synthesis is explicitly added as another layer.

---

### 3.2 Local vs Remote Dependency

For a selected job-level dependency:

```text
τ_p^a -> τ_c^b
```

there are two cases.

#### Case 1: Local Dependency

If producer and consumer execute on the same ECU:

```text
ECU_p = ECU_c
```

then the data is available when the producer job finishes.

The dependency can be represented directly:

```text
τ_p^a -> τ_c^b
```

#### Case 2: Remote Dependency

If producer and consumer execute on different ECUs:

```text
ECU_p != ECU_c
```

then the data must be transmitted over the TSN network.

The dependency is expanded into frame-hop nodes:

```text
τ_p^a -> X_{f,1} -> X_{f,2} -> ... -> X_{f,h} -> τ_c^b
```

If the data size is larger than the MTU, it is split into multiple frames. Each frame has its own hop nodes.

---

## 4. Runtime Scheduler Model: Data-Aware EDF

Each compute unit runs EDF, but with an additional data-ready rule.

A job is ready only if:

```text
current time >= release time
AND
all required producer data has arrived
```

Only data-ready jobs are visible to the EDF scheduler.

This is important because we are not directly synthesizing compute-job start times. Instead, we synthesize the producer-consumer dependency structure and the network schedule that determine when each job becomes data-ready.

### 4.1 Buffer Identity

To implement data-aware EDF, data in buffers must carry logical producer identity.

Each produced data item should include:

```text
producer task id
producer job id
payload
```

For remote data, the TSN frame should carry equivalent application-layer identity:

```text
producer task id
producer job id
consumer task id / flow id if needed
payload fragment id if fragmented
```

This allows the receiver to know exactly which producer job generated the data.

The scheduler can then release a consumer job to EDF only when the required producer identity has arrived.

---

## 5. Network Model

### 5.1 Flow and Frame Model

For a remote producer-consumer dependency, data is transmitted as a stream or flow.

A flow instance may be fragmented into frames:

```text
flow f -> frames f_1, f_2, ..., f_m
```

Each frame follows a route:

```text
link_1 -> link_2 -> ... -> link_H
```

Instead of modeling a whole flow as one network job, we model each **frame-hop transmission** as a job-like DAG node.

A frame-hop node is denoted:

```text
X_{f,h}
```

where:

* `f`: frame identity;
* `h`: hop index.

A useful attribute tuple is:

```text
X_{f,h} = (
    flow_id,
    frame_id,
    hop_id,
    link,
    queue,
    transmission_time,
    r_LB,
    d_UB
)
```

where:

* `link`: output link used by this hop;
* `queue`: TSN queue used on this output port;
* `transmission_time`: frame transmission duration;
* `r_LB`: earliest possible ready/arrival time;
* `d_UB`: latest allowed completion time.

---

### 5.2 Why Frame-as-Job Is Needed

A naive model might treat an entire network flow as one job per link. That is too pessimistic because it forces the whole flow to finish one hop before any part of it starts the next hop.

In reality, if the flow has multiple frames, frame 1 can move to hop 2 before frame 2 and frame 3 finish hop 1.

Therefore:

```text
flow-as-job: too pessimistic
frame-hop-as-job: more accurate
```

Frame-hop modeling captures multi-hop and multi-frame pipelining.

---

### 5.3 TSN Physical Constraints

A TSN frame-hop transmission can occur only if:

1. the previous hop has completed;
2. the frame has arrived at the output port;
3. the corresponding gate is open;
4. the output link is idle;
5. the frame is at the head of the FIFO queue.

The FIFO queue-head condition is the key difficulty. A normal DAG does not automatically capture it.

---

## 6. Network-Aware DAG Construction

The current approach is to construct a unified DAG containing both compute jobs and network frame-hop nodes.

### 6.1 Compute Nodes

Each compute job is a node:

```text
τ_i^k
```

### 6.2 Network Nodes

Each frame-hop transmission is a node:

```text
X_{f,h}
```

### 6.3 Local Data Edge

For local producer-consumer dependency:

```text
τ_p^a -> τ_c^b
```

add a direct edge.

### 6.4 Remote Data Edge

For remote dependency, insert frame-hop nodes:

```text
τ_p^a -> X_{f,1} -> X_{f,2} -> ... -> X_{f,H} -> τ_c^b
```

If the data has multiple frames, all required frames must arrive before the consumer job becomes data-ready.

---

## 7. TSN Constraint Encoding as DAG Edges

### 7.1 Hop Order Edges

For the same frame:

```text
X_{f,h} -> X_{f,h+1}
```

because a later hop cannot transmit before the previous hop completes.

---

### 7.2 Same Output Link Serialization

Two frame-hop nodes using the same output link cannot overlap in time.

If two nodes share the same link:

```text
link(X_a) = link(X_b)
```

then the candidate schedule must impose one of:

```text
X_a -> X_b
```

or

```text
X_b -> X_a
```

This is a disjunctive ordering decision.

---

### 7.3 Same Queue FIFO Order

If two frame-hop nodes share the same output link and same queue, then their order must be consistent with FIFO behavior.

For a pair:

```text
X_a, X_b
```

if:

```text
link(X_a) = link(X_b)
queue(X_a) = queue(X_b)
```

then the DAG must ensure that the frame that enters the queue first is transmitted first.

---

### 7.4 FIFO-Consistency Pruning

This is one of the current important insights.

Let two frame-hop nodes be:

```text
a and b
```

and their next-hop nodes be:

```text
next(a) = c
next(b) = d
```

If the next-hop nodes use the same output link and queue:

```text
link(c) = link(d)
queue(c) = queue(d)
```

then the ordering of `a` and `b` must be preserved at the next hop.

If the candidate DAG implies:

```text
a -> b
```

then it must also imply:

```text
c -> d
```

Otherwise, the DAG is physically invalid, because the frame order entering the FIFO queue can conflict with the order assumed at the next output port.

This invalidity may occur even when the graph has no cycle, so simple cycle detection is not enough.

---

## 8. Current Synthesis Pipeline

The intended pipeline is:

### Step 1: Generate Compute-Only Candidate Job DAG

Start from the task DAG.

For each task-level edge:

```text
τ_p -> τ_c
```

generate possible job-level producer-consumer dependencies:

```text
τ_p^a -> τ_c^b
```

This step is inspired by existing multi-rate DAG / job-level dependency generation work.

Prune compute-side invalid candidates using:

* cycle check;
* release/deadline semantics;
* data-age constraints;
* reaction-time constraints;
* consumer consistency;
* chain-latency bound;
* schedulability under data-aware EDF assumptions.

---

### Step 2: Expand Remote Edges into Frame-Hop Nodes

For every selected remote dependency:

```text
τ_p^a -> τ_c^b
```

insert frame-hop transmission nodes along the route:

```text
τ_p^a -> X_{f,1} -> X_{f,2} -> ... -> X_{f,H} -> τ_c^b
```

This transforms the compute-only DAG into a compute + network DAG.

---

### Step 3: Add TSN Physical Constraint Edges

Add ordering edges for:

* same-frame hop order;
* same output link serialization;
* same queue FIFO order;
* FIFO-consistency across hops.

This creates a candidate network-aware job DAG.

---

### Step 4: Verify Candidate DAG

For each candidate DAG, run:

1. cycle check;
2. reachability / transitive closure;
3. FIFO-consistency validation;
4. transitive reduction if needed;
5. longest WCET path analysis;
6. earliest start / latest finish timing analysis;
7. chain latency / data-age / reaction-time evaluation;
8. TSN schedule feasibility check.

---

### Step 5: Choose Best Candidate

Among feasible candidates, choose one according to an objective such as:

* minimize weighted end-to-end latency;
* minimize data age;
* minimize reaction time;
* maximize schedulability slack;
* minimize TSN bandwidth usage;
* minimize number of network transmissions;
* or a weighted combination.

The exact objective is still open.

---

## 9. Relation to SOTA

### 9.1 Job-Level Dependency / Multi-Rate DAG Generation

The most relevant compute-side baseline is the RTAS 2020 paper:

```text
Latency-Aware Generation of Single-Rate DAGs from Multi-Rate Task Sets
```

Its core idea:

1. replicate periodic tasks into jobs over the hyperperiod;
2. insert synchronization and dummy nodes to preserve release/deadline semantics;
3. enumerate job-level dependency arrangements for multi-rate data edges;
4. reduce/prune invalid DAGs;
5. evaluate age, reaction time, and schedulability.

This is directly relevant because our compute-side problem also needs to convert task-level dependencies into job-level dependencies.

However, this method is compute-only. It does not model:

* distributed ECUs;
* TSN links;
* frame fragmentation;
* multi-hop frame transmission;
* link serialization;
* TSN gates;
* FIFO queue-head constraints.

Therefore, it cannot directly solve our layer-one problem.

---

### 9.2 Automotive Job-Level Dependency Work

Earlier automotive JLD work studies how to synthesize job-level dependencies for multi-rate effect chains so that end-to-end data-age constraints are satisfied.

This is relevant because it addresses the semantic gap between:

```text
task-level dependency
```

and:

```text
job-level producer-consumer dependency
```

But it does not solve the TSN network part of our problem.

---

### 9.3 Compute + Network Co-Scheduling Work

There is existing work on ADAS platform configuration and compute/network co-scheduling. These works often consider:

* mapping tasks to cores;
* scheduling tasks;
* scheduling messages;
* generating TSN gate-control lists;
* optimizing latency and resource usage.

These works are closer to our full system than compute-only DAG generation.

However, the major difference is that they usually assume the communication instances are already known or are aligned with a static schedule. They do not infer producer-consumer job chains under data-aware EDF.

In our problem, the network schedule depends on the selected job-level data dependencies, and the compute readiness depends on the network schedule. That circular dependency is the main novelty.

---

### 9.4 TSN Scheduling Work

There is a large body of work on TSN/802.1Qbv scheduling.

These works usually answer:

> Given flows, routes, release times, deadlines, and frame sizes, can we generate a TSN schedule?

Our problem asks something earlier and more coupled:

> Which producer job should send data to which consumer job, and can the resulting remote dependencies be scheduled on TSN while preserving data-aware EDF correctness?

Therefore, TSN scheduling is a subproblem, not the whole problem.

---

## 10. Current Progress

### Solved / Mostly Solved

1. **Layer-one formulation**

   * Input and output are now clear.
   * The problem is synthesis + verification of job-chain sets and TSN schedules.

2. **Data-aware EDF model**

   * EDF only sees jobs whose release time has arrived and whose required producer data is available.
   * Local data arrival and remote data arrival are distinguished.

3. **Buffer identity design**

   * Data must carry producer task id and producer job id.
   * Remote TSN frames should carry equivalent identity in the application-layer header.

4. **Flow-as-job gap**

   * Whole-flow modeling is too pessimistic.
   * Frame-hop-as-job modeling is more accurate and supports pipelining.

5. **TSN FIFO gap**

   * Naive DAGs cannot capture FIFO queue-head constraints.
   * We add frame-to-frame precedence edges and FIFO-consistency pruning.

6. **Network release/deadline issue**

   * Network frames do not have natural periodic release/deadline.
   * Their timing windows are induced by the selected producer-consumer dependency.
   * This is not a fundamental blocker.

7. **Graph-based candidate analysis**

   * Reimplemented RTAS-style matrix operations using graph algorithms.
   * Cycle check: Kahn topological sort.
   * Longest path: topological DP.
   * EST/LFT timing: forward/backward DAG pass.
   * This reduces per-candidate analysis cost.

---

## 11. Current Open Problems

### 11.1 Exponential Candidate Space

The biggest unresolved issue is the number of candidate DAGs.

The total complexity is roughly:

```text
number of candidate DAGs × cost per DAG
```

We improved the per-DAG cost, but the number of candidate DAGs can still be exponential.

Therefore, the next fundamental question is:

> Is exact layer-one synthesis NP-hard?

If yes, then a general polynomial exact algorithm is impossible unless P = NP. The goal should shift to:

* proving hardness;
* identifying tractable special cases;
* designing exact algorithms for small cases;
* designing heuristics for large cases.

---

### 11.2 Need for NP-Hardness or Tractability Boundary

A useful formal decision problem:

> Given a multi-rate task DAG, platform, routes, queues, deadlines, and latency bounds, does there exist a job-chain set and TSN schedule such that all compute jobs and network frames are feasible?

Candidate reductions may come from:

* job-shop scheduling;
* disjunctive scheduling;
* multiprocessor scheduling;
* TSN scheduling;
* path/chain selection with timing constraints.

Potential tractable cases to investigate:

* single cause-effect chain;
* edge-disjoint chains;
* same-period communicating tasks;
* one-hop network;
* fixed producer-consumer pairing;
* fixed TSN schedule;
* no shared output links;
* one queue per link;
* bounded number of candidate producer jobs per consumer;
* bounded coupling between chains.

---

### 11.3 Objective Function

The feasibility problem is already hard. The optimization objective is still open.

Possible objectives:

```text
minimize weighted end-to-end latency
minimize maximum chain latency
minimize data age
minimize reaction time
maximize slack
minimize number of remote transmissions
minimize TSN bandwidth usage
maximize robustness to EDF jitter
```

The right objective depends on the final paper story.

---

### 11.4 Exact Solver vs Heuristic

Possible solution strategies:

#### A. Unified Exact Solver

Formulate everything as SMT/ILP/CP:

* producer-consumer selection variables;
* frame-hop ordering variables;
* TSN schedule variables;
* deadline constraints;
* latency constraints;
* FIFO consistency constraints.

Pros:

* clean correctness story;
* good for small examples;
* useful as an oracle baseline.

Cons:

* likely does not scale;
* may hide structural insights.

#### B. Chain-First Then Schedule

First choose job chains, then generate TSN schedule.

Pros:

* conceptually close to RTAS/JLD work;
* easier to reason about data semantics.

Cons:

* may choose chains that are impossible for the network;
* may require backtracking.

#### C. Schedule-First Then Bind Consumers

First schedule possible producer publications, then decide which consumers can use them.

Pros:

* network feasibility is handled early;
* may reduce impossible job-chain choices.

Cons:

* may generate unnecessary transmissions;
* may miss latency-optimal chain choices;
* consumer binding becomes nontrivial.

#### D. Hybrid / Iterative Pruning

Use graph constraints to prune candidate chains before full TSN scheduling.

Pros:

* likely the most practical direction;
* preserves structure;
* can combine exact and heuristic methods.

Cons:

* need strong pruning rules and proof of safety.

---

## 12. Important Terminology

### Task DAG

A DAG whose nodes are periodic tasks and whose edges are task-level data dependencies.

### Job DAG

A DAG whose nodes are job instances and possibly network frame-hop nodes. Edges represent concrete precedence/data constraints.

### Job Chain

One concrete instance of a cause-effect chain at the job level.

Example:

```text
A_1 -> B_2 -> C_2
```

### Job-Chain Set

The set of all job chains corresponding to one task-level cause-effect chain over the analysis horizon.

### Data-Aware EDF

EDF variant where jobs are released to the EDF queue only after both:

```text
release time has arrived
required producer data has arrived
```

### Frame-Hop Node

A job-like node representing transmission of one frame over one network hop.

### FIFO-Consistency

A physical validity rule requiring frame order to be preserved across same-queue next-hop conflicts.

---

## 13. Current Paper Story

The paper story can be framed as:

1. Existing job-level dependency generation solves multi-rate compute-side data semantics, but assumes a computing-only platform.
2. Existing TSN/co-scheduling work schedules known messages, but does not infer producer-consumer job dependencies under data-aware EDF.
3. Our problem sits between them: selected job-level dependencies induce network transmissions, and network transmission completion controls compute-job readiness.
4. We propose a network-aware job DAG formulation:

   * compute jobs as nodes;
   * frame-hop transmissions as nodes;
   * local dependencies as direct edges;
   * remote dependencies expanded into frame-hop chains.
5. We identify TSN-specific physical constraints that a normal DAG does not capture, especially FIFO queue-head behavior.
6. We introduce FIFO-consistency pruning and graph-based candidate verification.
7. The remaining challenge is exponential candidate generation; we will either prove hardness or characterize tractable cases and design scalable heuristics.

---

## 14. What Not to Claim Yet

Do not claim:

* that homogeneous arrangements are always latency-optimal;
* that flow-as-job modeling is accurate;
* that cycle-free DAG implies TSN physical feasibility;
* that per-link utilization less than 1 implies TSN schedulability;
* that the full problem is polynomial-time solvable;
* that graph algorithms solve the exponential candidate-space problem.

The safe claim is:

> We reduce the per-candidate verification cost and add network-aware pruning, but the global candidate-selection problem may still be exponential and likely requires hardness analysis or restricted tractable cases.

---

## 15. What to Ask ChatGPT Next

When using this README as context, useful next prompts include:

```text
Based on this README, formalize the layer-one decision problem mathematically.
```

```text
Based on this README, write the problem formulation section for a paper.
```

```text
Based on this README, propose an NP-hardness proof direction.
```

```text
Based on this README, write slides explaining why SOTA does not solve our problem.
```

```text
Based on this README, design an exact SMT formulation for small instances.
```

```text
Based on this README, design a scalable heuristic pipeline.
```

```text
Based on this README, write a 5-minute advisor meeting update.
```

---

## 16. One-Sentence Context Summary

We are extending multi-rate job-level dependency generation from computing-only DAGs to distributed compute + TSN systems by modeling remote data dependencies as frame-hop DAG nodes, enforcing TSN physical constraints such as FIFO consistency, and synthesizing job-chain sets plus network schedules for data-aware EDF execution.
