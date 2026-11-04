# From JLDs to the check: the whole method, step by step, with examples

This document walks through the current method from beginning to end: what a JLD is, what a set of JLDs is, when it is schedulable, when it guarantees the data-age bounds (DA-guaranteed), why only the minimal JLD sets have to be examined for schedulability, how the minimal sets are built one JLD at a time (GENERATE), how each new JLD is checked for schedulability (CHECK), why the check can miss, and what the experiments say. Every step comes with an example.

Three examples are used throughout:

| Example | Content | Used for |
|---|---|---|
| Example 1 | The chain C → D of Example 3: both periods 10; hyperperiod 20 because of the other tasks | JLD, sets, DA-guaranteed |
| Example 2 | Three-task chain A (5) → B (10) → C (20), L = 18, three ECUs, two hops per edge | DA-guaranteed through a middle task, minimal sets, GENERATE |
| Example 3 | Three flows f, g, h sharing three switch ports, two queues | CHECK |

Two more small examples: the FIFO counterexample in Section 5 (why a TSN link is not a computing unit) and the four-frame example in Section 11 (why the check can miss).

---

## 1. The problem

**Input.**

- Tasks: period T, execution time C, deadline = period, and the ECU and computing unit (CU) each task runs on. Data edges producer → consumer between tasks.
- Network: ECUs, switches, links. An edge whose two tasks sit on different ECUs is a flow: its frame length, its queue (given by the PCP) and its route are all input and are never changed.
- Chains and data-age bounds: a chain is a path τ1 → τ2 → … → τn in the task graph; τ1 is the source, τn the sink. Each chain has a bound L.

**Time.** One hyperperiod, starting at 0. Job k of task τ is written τk; its release is k·T, its deadline (k+1)·T. Every producer job sends one frame when it finishes; the frames of one flow go in index order; every frame must arrive before the end of the hyperperiod.

**Data age.** The time at which a sink job finishes minus the time at which the source job whose data it used started. "Whose data it used" is traced back along the chain: which job of the middle task the sink job read, which job of the task before that one read, and so on down to the source. Every job chain realized by the output schedule must have a data age of at most L.

**Output.** Two things:

-  a JLD set (Sections 2 and 3);
- a schedule: the start time of every job and the start time of every frame on every link. The GCL of every port follows directly from the frame times.

**Goal.** A set of JLDs and a schedule such that (a) every job finishes by its deadline and (b) every job chain's data age is at most L. A feasible solution is wanted, not an optimal one.

---

## 2. What a JLD is

**Definition** (as in Becker et al., RTCSA 2016). On a data edge P → C, the JLD (k, l) says: job l of the consumer uses the data of job k of the producer, **or of a later job**.

**How a schedule realizes it.** It is one precedence constraint:

- edge inside one ECU: C_l starts after P_k has finished;
- edge across ECUs: C_l starts after the frame of P_k has arrived.

**Example 1.** C → D, both periods 10. It is the chain C → D of Example 3, whose other tasks have period 20, so the hyperperiod is 20 and holds C0, C1, D0, D1; C0 sends frame g0, C1 sends frame g1. The JLD (C0, D0) means: D0 uses the data of C0 or of a later job; realized as: D0 starts after g0 has arrived.

**Why "or later", not "exactly C0".** These answer two different questions. "Which job did D0 actually read" is known only once the schedule exists. At design time the question is: which precedence constraints have to be added so that D0 never reads data that is too old. "D0 after g0" already removes every too-old case; demanding "exactly C0" on top of it would only forbid the better case where g1 has arrived as well and D0 reads the fresher C1. That gains nothing for data age and only takes freedom away from the schedule. So the JLDs are nested on purpose: "after C1" is **stronger** than "after C0", and a weak one is used whenever it suffices.

**A job without a JLD** reads whatever data is present when it starts and waits for nobody.

**Inheritance.** The jobs of one task execute in order, the frames of one flow arrive in order. So the data D0 waited for is also present when D1 starts. With (C0, D0) in place, D1 is automatically "after C0" as well; (C0, D1) need not be written.

---

## 3. A set of JLDs, and what the scheduler does with it

The design object is a **set** Ψ of JLDs. Ψ is what is handed to the scheduler, together with the platform: every JLD in Ψ is one precedence constraint, "C_l starts after P_k has finished" or "C_l starts after the frame of P_k has arrived". The scheduler's job is to find a schedule that realizes Ψ.

**A schedule realizes Ψ if:** every job starts after its release and finishes by its deadline; every CU and every link does one thing at a time; every frame goes hop by hop, starting a hop only after the previous hop has finished; the frames of one flow go in index order; inside one queue the frame that arrived first is sent first (TSN); and every JLD of Ψ holds.

**Example 1.** Ψ = {(C0, D0)}: the only constraint Ψ adds is that D0 starts after g0 has arrived. D1 may be placed anywhere between its release and its deadline; it is "after C0" automatically (inheritance). With Ψ = {(C0, D0), (C1, D1)}, D1 must in addition start after g1 has arrived.

**What is wanted from Ψ.** Two things.

1. A schedule that realizes Ψ must exist; otherwise the scheduler returns nothing.
2. Ψ must carry the data-age bounds: its JLDs must be enough that **every** schedule realizing Ψ meets every chain's bound. Then the scheduler never has to look at data age. The bounds enter only through Ψ, as precedence constraints the scheduler can enforce.

**Example 1, continued.** With the bound 30 on C → D, Ψ = {(C0, D0)} is enough: in every schedule that realizes it, D0 and D1 use the data of C0 or later, and the data age is at most 20 (Section 6 shows the computation). With the bound 15 it is not enough: a schedule in which D1 reads C0 realizes Ψ and has data age 20, which exceeds 15. Ψ must then contain (C1, D1) as well.

---

## 4. Two requirements on a set of JLDs

A set Ψ is a solution when it meets the two requirements of Section 3:

1. **Schedulable.** Some schedule realizes Ψ. This needs the platform: computing units, links, queues.
2. **DA-guaranteed.** Every schedule that realizes Ψ meets every chain's data-age bound. Only the JLDs decide this, so it can be read off from releases, deadlines and periods: no schedule, no network.

The second requirement presupposes the first: "every schedule that realizes Ψ" says nothing when there is none. So these are not two independent metrics. A DA-guaranteed set that is not schedulable is worth nothing; a schedulable set that is not DA-guaranteed cannot be used either, because the scheduler would then have to be told about data age, which it cannot handle. A solution is a schedulable JLD set whose every realizing schedule meets the bounds; then any schedule the scheduler returns is correct.

**Why the method handles DA first.** In the logic, schedulability comes first; the method works the other way round, because of cost. Deciding DA-guaranteed is easy: for every sink job, compare its deadline and the release of its source job with the bound (Section 6). No schedule, no platform, no search. Deciding schedulability of a JLD set is expensive in any form. An exact answer needs a schedule of jobs and frames on the platform, which is search (NP-hard). Even the one-sided check of Section 10, which only looks for a contradiction and never builds a schedule, works on a table with a time range for every job and for every frame on every link, propagates times through all of them, and lists the send orders of every link. Both cost far more than checking if a JLD set is DA-guaranteed. So the cheap requirement is used to **generate** the candidates — and, by Section 7, only the minimal ones — and the expensive requirement is examined on those few: the check first, the exact scheduler only on what the check does not reject.

---

## 5. Schedulable, and why a TSN link is not a computing unit

### 5.1 Definition

Ψ is **schedulable** if some schedule realizes it (Section 3). Whether it is depends on the platform. The example below is a set that is schedulable on a plain network, where a link may send its frames in any order, and not on TSN, where the frames of one queue leave in the order in which they arrived.

### 5.2 A set that is schedulable on a plain network but not on TSN

![FIFO counterexample](../../meeting_slides/09-30/fifo_schedules.png)

Platform: ECU1 → link 1 → SW1 → link 2 → ECU2. The port of SW1 towards ECU2 has one queue. Nothing else on the links.

Application: A → B with frame f, 3 ms on the wire; C → D with frame g, 1 ms. A (execution 1) and C (execution 3) on CU1 in ECU1; B (execution 1) and D (execution 3) on CU2 in ECU2. All periods and deadlines 10. Required: B0 starts after f, D0 starts after g, i.e. the JLDs (A0, B0) and (C0, D0). B0 must finish by 10, so f must arrive by 9; D0 takes 3 ms, so g must arrive by 7.

**On a plain network (any order on a link) it is schedulable.** CU1: A [0, 1], C [1, 4]. f is ready at 1, g at 4. Link 1: f [1, 4], g [4, 5]. Link 2: g first, [5, 6], then f [6, 9]. g arrives at 6 (≤ 7), f at 9 (≤ 9). D0 [6, 9], B0 [9, 10]. Everything on time.

**On TSN it is not.** Both frames are in one queue; whichever enters first leaves first.

- f first: f enters the queue at 4, g at 5. Link 2: f [4, 7], g [7, 8]. g arrives at 8 > 7; D0 cannot finish. Closing the gate to hold f holds g as well: same queue.
- g first: for g to enter first, f must wait until g has left link 1: f on link 1 [5, 8], link 2 [8, 11]. f arrives at 11 > 9; B0 cannot finish.
- The other order on CU1 (C before A): A finishes at 4 at the earliest, f needs 3 + 3 ms of wire, arrives at 10 > 9 on any network.

So for every compute order and every send order these two JLDs are not schedulable on TSN.

**Where the difference is.** A time table on a CU picks **a job**; a GCL picks **a queue**, and inside a queue the order is first-in first-out; closing a gate holds the whole queue. So frames of one queue cannot overtake each other along shared hops. With equal frame lengths and idle links FIFO loses nothing; with unequal frame lengths or contention it does, as above.

**Two conclusions.**

1. Schedulability is a property of the whole set of JLDs and the whole platform; it cannot be decided edge by edge.
2. Network delay is not a constant of an edge: g's delay on link 2 is 1 ms ahead of f and 4 ms behind it, depending on the other chain's JLD and on the compute order.

---

## 6. DA-guaranteed

### 6.1 The worst data age when a sink job reads a source job

Worst case: the sink job finishes exactly at its deadline, the source job starts exactly at its release. So

> worst data age = deadline of the sink job − release of the source job.

No extra term for the network: the transmission happens after the source job starts and before the sink job finishes, so it is already inside this difference.

**Example 1.** C → D, both periods 10.

| sink job | reads | worst data age |
|---|---|---|
| D0 | C0 | 10 − 0 = 10 |
| D1 | C0 | 20 − 0 = 20 |
| D1 | C1 | 20 − 10 = 10 |

With L = 30, 20 ≤ 30 and D1 may use C0: one JLD (C0, D0), D1 inherits it. With L = 15, 20 > 15 and D1 needs C1: two JLDs (C0, D0) and (C1, D1).

### 6.2 The requirement as "at least which job"

Reading a later source job means a later release and a smaller data age. So the requirement of a sink job is one number:

> the source index must be at least θ = ⌈(deadline(sink job) − L) / T_source⌉, and at least 0.

"At least 0" says that every job must read real data: it may not be scheduled before any data has arrived.

**Example 2.** A (period 5) → B (10) → C (20), all execution times 1, L = 18. One hyperperiod holds A0, A1, A2, A3, B0, B1, C0. C0's deadline is 20, A's period is 5: θ = ⌈(20 − 18) / 5⌉ = 1. So C0's source must be A1 or later. Directly: with A0 the worst age is 20 − 0 = 20, more than 18; with A1 it is 20 − 5 = 15, within 18.

### 6.3 Chains of more than two tasks: the requirement passes through the middle tasks

The source of a sink job is traced back along the JLDs. For a set Ψ:

1. what the sink job waits for (its JLD in Ψ, or the one inherited from an earlier job of its task);
2. what that job waits for;
3. and so on to the source task, which gives a source index.

**Ψ is DA-guaranteed if and only if, for every sink job of every chain, the source index traced in this way is ≥ its θ.** If at some step there is no JLD to follow, there is no guarantee.

**Example 2.** θ(C0) = 1. A set is written as (what B0 waits for, what B1 waits for, what C0 waits for).

| set | C0 waits for | which waits for | source | DA-guaranteed? |
|---|---|---|---|---|
| (A1, A1, B0) | B0 | A1 | A1 | yes |
| (A0, A1, B1) | B1 | A1 | A1 | yes |
| (A0, A1, B0) | B0 | A0 | A0 | no |

---

## 7. Two facts, minimal sets, a theorem

**Comparing two sets.** Ψ ≤ Ψ' (Ψ is weaker than Ψ') if for every consumer job, the producer job that Ψ guarantees it waits for is not fresher than the one Ψ' guarantees (a job with no JLD and nothing inherited counts as weakest). Not every two sets are comparable, so this is a partial order.

**Example 1.** Three sets: {(C0, D0)}, {(C0, D0), (C1, D1)} and {(C1, D1)}.

- {(C0, D0)} ≤ {(C0, D0), (C1, D1)}: at D0 both guarantee C0; at D1 the first guarantees C0 (inherited), the second C1. The first is weaker.
- {(C0, D0)} and {(C1, D1)} are incomparable: at D0 the first is stronger (D0 waits for C0; in the second it waits for nobody); at D1 the second is stronger (C1 against the inherited C0).

The goal is a set that is **as few and as weak as possible**: one JLD less, or (k, l) replaced by the older (k−1, l), leaves the schedule more room. The two facts below say why this is the right goal.

**Fact 1.** Take a DA-guaranteed set of JLDs. Make one of its JLDs stronger, or add a JLD: it is still DA-guaranteed. (The traced source only gets fresher, the data age only smaller.)

**Fact 2.** Take a schedulable set of JLDs. Make one of its JLDs weaker, or remove one: it is still schedulable. (The same schedule still realizes it: weakening only removes a constraint.) This holds on TSN too: the job times, the frame times and the order in every queue need not change.

**Minimal DA-guaranteed set**: DA-guaranteed, but removing any JLD or weakening any JLD loses the guarantee.

**Theorem.** A set of JLDs that is both DA-guaranteed and schedulable exists if and only if some minimal DA-guaranteed set is schedulable.

Proof: take a DA-guaranteed and schedulable Ψ. Sets are finite, so there is a minimal DA-guaranteed set Ψ0 ≤ Ψ. By Fact 2, Ψ0 is schedulable. The other direction is trivial.

**Two consequences.**

1. **Only the minimal sets have to be examined.** If none of them is schedulable, no DA-guaranteed set is.
2. **One rejection removes a family.** If a DA-guaranteed set is not schedulable, neither is any stronger set nor any superset (Fact 2 read backwards).

**Example 2.** The three tasks are on three ECUs, two hops per edge, 1 ms per hop. Frame a_k reaches B's ECU at 5k + 3 (A_k takes 1 ms, then two hops of 1 ms): a0 at 3, a1 at 8, a2 at 13, a3 at 18. Which producer jobs each consumer job can wait for (its Follows list, Section 8): B0 can wait for A0 or A1; B1 for A0, A1 or A2 (a3 arrives at 18, and B1 must start by 17 to get its own frame delivered in time); C0 for B0 or B1. With "a later job never waits for older data than the job before it", there are 5 combinations for B0 and B1 and 2 for C0, **10 sets** in all:

```
(A0, A0, B0)  (A0, A1, B0)  (A0, A2, B0)  (A1, A1, B0)  (A1, A2, B0)
(A0, A0, B1)  (A0, A1, B1)  (A0, A2, B1)  (A1, A1, B1)  (A1, A2, B1)
```

By Section 6.3, 6 of them are DA-guaranteed: with C0 waiting for B0, B0 must wait for A1, 2 sets; with C0 waiting for B1, B1 must wait for A1 or A2, 4 sets. Of the 6, **2** are minimal:

- minimal set 1: (A1, A1, B0), i.e. the JLDs {(A1, B0), (B0, C0)}; B1 inherits A1;
- minimal set 2: (A0, A1, B1), i.e. the JLDs {(A0, B0), (A1, B1), (B1, C0)}.

The other 4 DA-guaranteed sets each lie above one of them. Neither is weaker than the other: set 1 asks more of B0 (A1 instead of A0), set 2 asks more of C0 (B1 instead of B0). The data-age bound cannot rank them; which one is schedulable depends on the platform. In set 1, a1 arrives at 8 and B0 starts at 8, 1 ms before its latest start 9; in set 2, B0 can read a0 early, but b1 arrives at 13 and C0 has to wait until 13.

![The two minimal sets of Example 2 and all 10 sets](../../meeting_slides/10-07/minimal_net.png)

In the right-hand picture fresher is upward; green is DA-guaranteed and only grows upward; the two red boxes are the minimal sets, the lower boundary of the green region.

---

## 8. The method, top-down

![The method](../../meeting_slides/10-07/method_flow.png)

**Preparation (once).** Four things:

- the timing table without JLDs (Section 10.2);
- the **Follows** list of every consumer job: the producer jobs it can wait for at all. P_k is on the list of C_l if and only if the earliest arrival of P_k's frame does not exceed the latest start of C_l (inside one ECU: P_k's earliest finish does not exceed C_l's latest start). The list uses transmission times only; it depends neither on the bounds nor on other jobs. Example 3 (platform in Section 10): B0 can wait for A0; F0 for E0; D0 for C0; D1 for C0 or C1;
- the θ of every sink job (Section 6.2);
- the **reach** of every job: the freshest source job it can get to through Follows (Section 9.2).

**GENERATE** (Section 9) decides which JLD to add next: start from the requirement of the sink jobs, hand it down towards the source, and at every task take the oldest producer job that can still meet it.

**CHECK** (Section 10) answers "can the JLDs added so far still be scheduled": timing table, Rule 1, Rule 2. Two possible answers: "certainly not" or "not rejected".

**They alternate.** Every new JLD is checked at once. Rejected: that choice is dead, and so is every fresher choice for the same job (it would only be stronger, Fact 2); go back to the previous job and take its next choice. A complete set that was never rejected goes to the exact solver (CP-SAT) for a schedule: found, output; not found, next minimal set.

**Effort** = (number of sets examined) × (cost of scheduling one set). This is the cost argument of Section 4 at work: the cheap requirement generates, the expensive one is checked. GENERATE keeps the first factor small (minimal sets only); CHECK cuts dead branches before the solver is ever called.

---

## 9. GENERATE: building a minimal set one JLD at a time

### 9.1 Order

Every sink job has a requirement (its θ). But the search does not trace one sink job all the way to the source and then move to the next sink job; it goes **task by task from the sink backwards**: first all jobs of the sink task (0 to last) pick what they wait for, then all jobs of the task before it, down to the second task (the source task's jobs pick nothing). One set Ψ is under construction the whole time.

Why task by task: a producer job may be waited for by several consumer jobs, and its requirement is the strictest of the ones they hand down. It is final only once the whole consumer layer has picked.

Why all sink jobs in one search: one set of JLDs has to satisfy all sink jobs at once, and sink jobs share JLDs (by inheritance, or by waiting for the same producer job).

### 9.2 What a job picks

When job j is up, among the producer jobs in its Follows list that are not older than what the previous job of j's task waits for:

| case | pick |
|---|---|
| j has no requirement | the oldest one (it still has to read real data) |
| the producer is the source task | the oldest one with index ≥ req(j); none: dead end |
| the producer is a middle task | each one that can still pass the requirement on, **unless** the one before it can already pass it on with no new JLD |

**How "can still pass the requirement on" is known.** Before the search, every job gets one number, **reach**: the freshest source job it can get to through Follows. It is computed once, from the source task upward: reach of a job of the second task = the largest index among the source jobs it can wait for; reach of a job further down = the largest reach among the jobs it can wait for. A producer job can take a requirement r if and only if its reach is ≥ r. So a job whose reach is too small is never offered as a choice, and a sink job whose θ is above its own reach cannot be served by anybody: then no DA-guaranteed set exists at all, which is known before any platform is looked at.

Only the third case has several choices; branches come from here only. For each chosen p, the JLD (p, j) is added (not if an earlier job of j's task already covers it), CHECK runs at once, and j's requirement is handed to p: req(p) ← max(req(p), req(j)).

### 9.3 Pseudocode

![GENERATE pseudocode](../../meeting_slides/10-07/generate_pseudocode.png)

```
Input   chains E = (τ1 → … → τn), each with its bound L; Follows of every consumer job; the timing table without JLDs
Output  OUT = the minimal DA-guaranteed sets that CHECK does not reject

Ψ ← ∅;  OUT ← ∅
for each chain, for each job l of its sink task:  req(l) ← θ(l)
JOBS ← empty list
for each chain E = (τ1 → … → τn):
    for q = n, n−1, …, 2:
        for l = 0, 1, …, last:  append the job τq,l to JOBS
SEARCH(1)

SEARCH(i)
    i > |JOBS|:  add a copy of Ψ to OUT;  return
    j ← JOBS[i]
    for each p in CHOICES(j), oldest first:
        add the JLD (p, j) to Ψ            (unless an earlier job of j's task already covers it)
        CHECK(Ψ);  rejected:  remove it;  return
        req(p) ← max(req(p), req(j))
        SEARCH(i + 1)
        remove (p, j) from Ψ;  give p its old req back
    no p left:  return
```

How to read it: the loop inside SEARCH(i) runs over the choices of one job j, not over jobs. Moving from one job to the next is the call SEARCH(i+1) inside SEARCH(i); the calls nest until the list is exhausted and only then is a set stored. A return goes back to the SEARCH(i−1) that made the call, to the line after the call, which removes the JLD and tries the next p. The return of SEARCH(1) has no caller: the search is over.

### 9.4 Example 2 in full

JOBS = C0, B0, B1. req(C0) = 1. Lines with the same indentation belong to the same SEARCH call; on the right is Ψ at that moment.

```
SEARCH(1)  j = C0 (requirement: A1 or later), choices B0, B1
           try p = B0: add (B0, C0), CHECK passes, hand the requirement to B0    Ψ = {(B0,C0)}
    SEARCH(2)  j = B0 (requirement: A1 or later), only choice A1
               try p = A1: add (A1, B0), CHECK passes                            Ψ = {(B0,C0), (A1,B0)}
        SEARCH(3)  j = B1 (no requirement, not older than B0's), only choice A1
                   try p = A1: already covered by (A1, B0), nothing added
            SEARCH(4)  4 > 3, list exhausted: copy Ψ into OUT, return             OUT = {set 1}
        back in SEARCH(3): nothing added, nothing to remove; no p left, return
    back in SEARCH(2): remove (A1, B0); no p left, return                         Ψ = {(B0,C0)}
back in SEARCH(1): remove (B0, C0), restore B0's requirement                      Ψ = { }
           try p = B1: add (B1, C0), CHECK passes, hand the requirement to B1    Ψ = {(B1,C0)}
    SEARCH(2)  j = B0 (no requirement), only choice: the oldest, A0
               try p = A0: add (A0, B0), CHECK passes                            Ψ = {(B1,C0), (A0,B0)}
        SEARCH(3)  j = B1 (requirement: A1 or later), only choice A1
                   try p = A1: add (A1, B1), CHECK passes                        Ψ = {(B1,C0), (A0,B0), (A1,B1)}
            SEARCH(4)  4 > 3, list exhausted: copy Ψ into OUT, return             OUT = {set 1, set 2}
        back in SEARCH(3): remove (A1, B1); no p left, return                     Ψ = {(B1,C0), (A0,B0)}
    back in SEARCH(2): remove (A0, B0); no p left, return                         Ψ = {(B1,C0)}
back in SEARCH(1): remove (B1, C0), restore B1's requirement                      Ψ = { }
           no third p, SEARCH(1) returns: the search is over
```

Set 1 = {(B0, C0), (A1, B0)}, set 2 = {(B1, C0), (A0, B0), (A1, B1)}: exactly the two minimal sets of Section 7. None of the 10 sets was enumerated.

Why C0 tries both: B0 can pass the requirement on, but needs the new JLD (A1, B0) for it; B1 can pass it on too. "Unless the one before it can already pass it on with no new JLD" does not apply, so B1 is a choice as well. Neither result is weaker than the other.

![GENERATE on Example 2](../../meeting_slides/10-07/generate_tree.png)

### 9.5 Why it is built this way

DA-guaranteed is a condition on sink jobs only; a middle job's requirement can only come from the sink, so the construction runs from the sink to the source. Minimal means no JLD can be weakened, and weaker is older, so every step takes the oldest producer job that still suffices. When the requirement has to pass through a middle task, more than one job may be able to take it, and different takers give incomparable sets, so every taker is followed: this is the only source of branches. One JLD at a time, so that every JLD is checked the moment it is added and a rejection cuts the whole subtree.

### 9.6 After a rejection

CHECK says "certainly not": the JLD is removed, this job tries no fresher choice (fresher = stronger = not schedulable either), and the search goes back to the previous job's next choice. If every branch dies, OUT is empty: no DA-guaranteed set is schedulable on this platform.

---

## 10. CHECK: after one JLD is added, can the set still be scheduled?

### 10.1 How the check works, before the details

Input: the set Ψ so far and the platform. Output: "certainly not" (this JLD cannot be added) or "not rejected" (continue; this is not "certainly schedulable").

**The check never builds a schedule.** It keeps two things about the JLDs added so far, and makes them as tight as it can prove them to be:

1. **one time table for the whole system**: for every job, and for every frame on every link it crosses, a time range [earliest start, latest start]: the moments at which it can still start in a schedule that realizes the JLDs so far;
2. **for every link and every CU, the certain orders**: pairs "x is sent before y on this link" (or "x runs before y on this CU") that hold in every such schedule.

Everything in the two is something that every schedule realizing Ψ has to obey. So if a time range becomes empty, or a link has no send order left that fits, no such schedule exists: "certainly not". If nothing of the kind happens, the check says "not rejected". It does not claim that a schedule exists, because it has not looked for one; that is the exact solver's job afterwards.

**What happens when a JLD is added.** The new JLD is one more constraint of the form "this cannot start before that has finished": the consumer job cannot start before the frame of the producer has arrived. The check then updates the two tables in a loop until nothing changes any more:

- **Push the times.** The consumer cannot start before the frame has arrived, and the frame must have arrived before the consumer starts. So the earliest start of the consumer goes up, and the latest starts of everything upstream of it, the frame on every link and the producer job, go down (10.3). Pushing only follows constraints that are already known; the next two steps are what produce new ones.
- **Look at each link on its own.** Tighter time ranges leave fewer send orders that fit on a link. Rule 1 takes one link (or CU) with all its frames (jobs), lists the orders that still fit, and keeps what holds in all of them: an order that is the same in every fitting order is now certain, and the earliest and latest start of each frame can be tightened to what the fitting orders allow (10.4).
- **Carry orders along a queue.** A queue is FIFO, so an order of two frames of the same queue that is certain on one port holds on every port the two frames share, and already at their arrival in the first shared switch. Rule 2 carries such orders along the path (10.5).
- The three feed each other: a new certain order lowers a latest start, which removes an order that used to fit on another link, which makes another order certain, and so on. Time ranges only shrink and certain orders only accumulate, so the loop stops (10.6).

The rest of this section fills in each piece: 10.2 what the two tables hold exactly and how the time table is built; 10.3 pushing the times; 10.4 Rule 1; 10.5 Rule 2; 10.6 the loop and the verdict; 10.7 pseudocode; 10.8 Example 3 from the platform to the verdict, with both tables listed after every step; 10.9 why it is built this way; 10.10 what it guarantees. 10.2 to 10.7 are general; every number is in 10.8.

### 10.2 What the check keeps

**The time table.** One table for the whole system: for every job and for every transmission of a frame on a link, its **earliest start** and its **latest start**, together its **time range**. Before any JLD the numbers come from the task and flow parameters alone, earliest starts forwards and latest starts backwards:

| | earliest start | latest start |
|---|---|---|
| job | release | deadline − execution time; if its frame has to leave, also in time for the frame's latest departure |
| frame on its first link | producer job's earliest finish | next hop's latest start − frame length |
| frame on a later link | previous hop's earliest finish | next hop's latest start − frame length; last hop: hyperperiod − frame length |
| same flow | | the earlier frame must be sent before the later one |

A time range says what is possible in some schedule, not what any particular schedule does. The jobs of all CUs and the frames of all links are in the same table because the table is not about resources: it is about one job, or one frame on one link, at a time.

**What ties the time ranges together.** A job or a frame cannot start before certain others have finished:

- a frame on the next link, not before its transmission on the previous link;
- a frame on its first link, not before its producer job;
- frame k+1 of a flow, not before frame k, on every link;
- job l+1 of a task, not before job l;
- a consumer job with a JLD, not before the frame of its producer (same ECU: not before the producer job);
- on one link or CU, the later frame (job) of a certain order, not before the earlier one.

Pushing the times (10.3) carries the time ranges through all of these. Releases and deadlines are not of this kind; they are the starting values of the earliest and latest starts.

**Per link and per CU: the certain orders.** For every link, the frames that cross it; for every CU, the jobs that run on it. Among them, the pairs whose order is already certain. Orders are kept per resource because an order only means something on one resource: the same two frames can be ordered for certain on one link and still be free on another (Rule 2 is the exception that carries orders between ports, and only inside one queue). A certain order is one of the constraints listed above, so pushing the times uses it.

### 10.3 Pushing the times

One constraint "y cannot start before x has finished", where x takes d time units, does two things to the time table:

- forwards: y cannot start before x has finished. If x starts at e at the earliest, y starts at e + d at the earliest. If the table has a smaller earliest start for y, raise it.
- backwards: x must have finished before y starts. If y starts by l at the latest, x starts by l − d at the latest. If the table has a larger latest start for x, lower it.

Pushing the times means doing these two steps along every constraint, again and again, until no number moves. Earliest starts only move later and latest starts only move earlier, so it stops. If the earliest start of some job or frame ends up later than its latest start, its time range is empty: no time satisfies all the constraints at once, "certainly not".

A JLD is one constraint, but through the chains of constraints one JLD moves numbers far away: the consumer's latest start bounds the frame on its last link, which bounds the frame on the link before, and so on back to the producer job (10.8, step 1).

### 10.4 Rule 1: one link or one CU at a time

Pushing the times does not know that a link sends one frame at a time, and such conflicts cannot be seen two frames at a time: three frames can be fine in pairs and still not fit together (10.8, step 2). Rule 1, for one link:

1. take every frame that crosses it, whatever its flow or queue;
2. list every send order that fits: the frames sent one after the other in that order, each within its time range;
3. no order fits: "certainly not". Otherwise keep two things. Every order "x before y" that holds in all fitting orders is now certain, and from now on pushing the times uses it. For each frame, the earliest and the latest start over all fitting orders replace the numbers in the table where they are tighter.

The same for a CU with its jobs. On one resource this is exact for any number of frames, any frame lengths and any number of queues. But it is one resource at a time, which is why the check can miss (Section 11).

### 10.5 Rule 2: FIFO carries orders across ports

An order found by Rule 1 lives on one link. FIFO is exactly cross-link: a queue sends its frames in the order in which they arrived, so once two frames of the same queue are ordered, they are ordered on every port they share. Rule 2, for two frames x and y of the same queue:

- **(a)** x certainly reaches their first shared port before y ⇒ x before y on every shared port;
- **(b)** x before y is certain on one shared port ⇒ x before y on every shared port, and x arrives first at the first shared switch;
- **(c)** both enter the switch over the same link ⇒ their order on that link is their order in the queue (prototype, not in the main code yet).

Frames of different queues have no such rule: the GCL is ours and may open either queue first. They still share the link, which is Rule 1. Every order Rule 2 finds holds on each port concerned, and pushing the times uses it there.

### 10.6 The loop and the verdict

Pushing the times only uses what is already known; the two rules are what make new orders certain and tighten time ranges beyond that. So, after a JLD is added: push the times; Rule 1 on every link and every CU, push the times; Rule 2 on every pair of same-queue frames, push the times; repeat until nothing changes. Time ranges only shrink and certain orders only accumulate, so the loop stops. An empty time range, or a link without a fitting order, at any point: "certainly not". Otherwise: "not rejected".

Everything written into the table holds in every schedule that realizes Ψ, so "certainly not" is never wrong.

### 10.7 Pseudocode

![CHECK pseudocode](../../meeting_slides/10-07/check_pseudocode.png)

```
CHECK(Ψ)
    write the newest JLD as a constraint: j starts after the frame of p has arrived (same ECU: after p finishes)
    PROPAGATE;  a time range with earliest > latest:  return "certainly not"
    repeat:
        Rule 1, for every link and every CU:
            ORDERS ← all orders that fit;  empty:  return "certainly not"
            earliest / latest of each frame (job) ← min / max over ORDERS;  PROPAGATE
            every order common to all of ORDERS becomes a constraint "y starts after x finishes"
        Rule 2, for every two frames of one queue:  (a)(b)(c);  new orders become constraints;  PROPAGATE
    until nothing changed
    return "not rejected"
```

### 10.8 Example 3, from the platform to the verdict

#### The platform and the application

4 ECUs, 3 switches. The ports SW1>SW2, SW2>SW3 and SW3>ECU4 each have queue 0 and queue 1. One CU per task. Hyperperiod 20.

| flow | edge | frame length | queue | route | period | execution times |
|---|---|---|---|---|---|---|
| f | A → B | 3 | 0 | ECU1 > SW1 > SW2 > SW3 > ECU4 | 20 | A 1, B 2 |
| g | C → D | 1 | 0 | ECU2 > SW1 > SW2 > SW3 > ECU4 | 10 | C 1, D 3 |
| h | E → F | 4 | 1 | ECU3 > SW2 > SW3 > ECU4 | 20 | E 2, F 2 |

![Platform of Example 3](figures/tsn_walk_setup.png)

f and g share three ports in one queue; h is in the other queue and joins at SW2. Jobs: A0, B0, C0, C1, D0, D1, E0, F0; frames: f0, g0, g1, h0. The bound of every chain is 30.

#### The time table without JLDs

**How the numbers of f0 are computed** (the recipe of 10.2). A0 starts at 0 and finishes at 1 at the earliest, so f0 on ECU1>SW1 starts at 1 at the earliest; frame length 3, so each hop adds 3: SW1>SW2 at 4, SW2>SW3 at 7, SW3>ECU4 at 10, arrival at 13. The last hop must deliver before 20: latest start 17; backwards each hop subtracts 3: 14, 11, 8. A0 must finish before f0 leaves: latest start 8 − 1 = 7. The other three frames the same way, g0 in addition before g1 on every link.

| job / frame on link | time range |
|---|---|
| A0 | [0, 7] |
| f0 on ECU1>SW1 | [1, 8] |
| f0 on SW1>SW2 | [4, 11] |
| f0 on SW2>SW3 | [7, 14] |
| f0 on SW3>ECU4 | [10, 17] |
| B0 | [0, 18] |
| C0 | [0, 9] |
| C1 | [10, 15] |
| g0 on ECU2>SW1 | [1, 15] |
| g0 on SW1>SW2 | [2, 16] |
| g0 on SW2>SW3 | [3, 17] |
| g0 on SW3>ECU4 | [4, 18] |
| g1 on ECU2>SW1 | [11, 16] |
| g1 on SW1>SW2 | [12, 17] |
| g1 on SW2>SW3 | [13, 18] |
| g1 on SW3>ECU4 | [14, 19] |
| D0 | [0, 7] |
| D1 | [10, 17] |
| E0 | [0, 6] |
| h0 on ECU3>SW2 | [2, 8] |
| h0 on SW2>SW3 | [6, 12] |
| h0 on SW3>ECU4 | [10, 16] |
| F0 | [0, 18] |

![The time table without JLDs](figures/tsn_walk_t0.png)

**What ties the time ranges together at the start:** the four transmissions of each frame in sequence (f0, g0, g1 over four links, h0 over three); each first transmission after its producer job (f0 after A0, g0 after C0, g1 after C1, h0 after E0); g0 before g1 on each of the four links of g; C1 after C0, D1 after D0.

**Per link, the frames; per CU, the jobs.** SW1>SW2: g0, f0, g1. SW2>SW3: g0, h0, f0, g1. SW3>ECU4: g0, f0, h0, g1. The three ECU links each carry one flow only (ECU1>SW1: f0; ECU2>SW1: g0, g1; ECU3>SW2: h0), so Rule 1 has nothing to decide there, and every CU runs one task, so Rule 1 has nothing to decide on the CUs either. Certain orders at the start, from the same-flow constraint only:

| port | certain orders (where from) | still open |
|---|---|---|
| SW1>SW2 | g0 before g1 (same flow) | g0 ? f0; f0 ? g1 |
| SW2>SW3 | g0 before g1 (same flow) | g0 ? h0; g0 ? f0; h0 ? f0; h0 ? g1; f0 ? g1 |
| SW3>ECU4 | g0 before g1 (same flow) | g0 ? f0; g0 ? h0; f0 ? h0; f0 ? g1; h0 ? g1 |

#### The JLDs to add

GENERATE (Section 9) gives them. All three chains have two tasks, so JOBS = B0, D0, D1, F0. With L = 30:

| sink job | deadline | θ | Follows | pick | add |
|---|---|---|---|---|---|
| B0 | 20 | ⌈(20−30)/20⌉ = 0 | A0 | A0 | (A0, B0) |
| D0 | 10 | ⌈(10−30)/10⌉ = −2 → 0 | C0 | C0 | (C0, D0) |
| D1 | 20 | ⌈(20−30)/10⌉ = −1 → 0 | C0, C1 | C0 | nothing: covered by (C0, D0) |
| F0 | 20 | 0 | E0 | E0 | (E0, F0) |

Every job has exactly one choice, so there is one minimal set: {(A0, B0), (E0, F0), (C0, D0)}. Below they are added in the order A→B, E→F, C→D (the order does not change the result). Before the first one, the check runs once on the table as it is (step 0).

After every step the time table is listed in full (changed time ranges in bold) and so are the certain orders on the three shared ports (new ones in bold). The figure collects the orders of all steps in one picture: an arrow x → y means "x before y", a dashed question mark means both orders are still possible. All numbers are printed by `tsn_merge_example.py`.

![The certain orders after each step](../../meeting_slides/10-07/check_orders.png)

#### Step 0: no JLD yet, the loop on the table above

**Rule 2(a) on queue 0.** f0 starts on ECU1>SW1 by 8 and takes 3, so it reaches SW1 by 11 at the latest. g1 starts on ECU2>SW1 at 11 at the earliest and takes 1, so it reaches SW1 at 12 at the earliest. f0 certainly arrives first: **f0 before g1** on SW1>SW2, SW2>SW3 and SW3>ECU4. Pushing the times through these three orders: on SW3>ECU4, f0 must have finished before g1 starts, and g1 starts by 19, so f0 starts by 16 (was 17); backwards 13, 10, 7 on the earlier links (were 14, 11, 8), and A0 by 6 (was 7).

**Rule 1 on SW2>SW3.** Frames g0, h0, f0, g1. h0 has [6, 12] and takes 4; g1 has [13, 18] and takes 1. With g1 first, h0 could not start before 14, past its latest start 12. So **h0 before g1** on this port. h is in the other queue, so Rule 2 does not carry this order anywhere. No time changes.

Rule 1 on the other links and on the CUs finds nothing.

Time table after step 0 (bold: changed against the table without JLDs):

| job / frame on link | time range |
|---|---|
| A0 | **[0, 6]** |
| f0 on ECU1>SW1 | **[1, 7]** |
| f0 on SW1>SW2 | **[4, 10]** |
| f0 on SW2>SW3 | **[7, 13]** |
| f0 on SW3>ECU4 | **[10, 16]** |
| B0 | [0, 18] |
| C0 | [0, 9] |
| C1 | [10, 15] |
| g0 on ECU2>SW1 | [1, 15] |
| g0 on SW1>SW2 | [2, 16] |
| g0 on SW2>SW3 | [3, 17] |
| g0 on SW3>ECU4 | [4, 18] |
| g1 on ECU2>SW1 | [11, 16] |
| g1 on SW1>SW2 | [12, 17] |
| g1 on SW2>SW3 | [13, 18] |
| g1 on SW3>ECU4 | [14, 19] |
| D0 | [0, 7] |
| D1 | [10, 17] |
| E0 | [0, 6] |
| h0 on ECU3>SW2 | [2, 8] |
| h0 on SW2>SW3 | [6, 12] |
| h0 on SW3>ECU4 | [10, 16] |
| F0 | [0, 18] |

Certain orders after step 0:

| port | certain orders (where from) | still open |
|---|---|---|
| SW1>SW2 | g0 before g1 (same flow); **f0 before g1 (Rule 2a)** | g0 ? f0 |
| SW2>SW3 | g0 before g1 (same flow); **f0 before g1 (Rule 2a)**; **h0 before g1 (Rule 1)** | g0 ? h0; g0 ? f0; h0 ? f0 |
| SW3>ECU4 | g0 before g1 (same flow); **f0 before g1 (Rule 2a)** | g0 ? f0; g0 ? h0; f0 ? h0; h0 ? g1 |

![After step 0](figures/tsn_walk_t1.png)

#### Step 1: add (A0, B0)

**The new constraint:** B0 after f0 on SW3>ECU4.

**Pushing the times.** Forwards, one step: f0 on SW3>ECU4 starts at 10 at the earliest and takes 3, so B0 starts at 13 at the earliest (was 0). Backwards, a chain of steps, each one feeding the next:

| | latest start before | why | latest start after |
|---|---|---|---|
| B0 | 18 | unchanged | 18 |
| f0 on SW3>ECU4 | 16 | must finish before B0 starts: 18 − 3 | 15 |
| f0 on SW2>SW3 | 13 | must finish before the next transmission: 15 − 3 | 12 |
| f0 on SW1>SW2 | 10 | 12 − 3 | 9 |
| f0 on ECU1>SW1 | 7 | 9 − 3 | 6 |
| A0 | 6 | must finish before f0 leaves: 6 − 1 | 5 |

One JLD at the consumer end has moved numbers all the way back to the producer job, five links away.

**Rules:** every link and every CU looked at again with the new time ranges; nothing new.

Time table after step 1:

| job / frame on link | time range |
|---|---|
| A0 | **[0, 5]** |
| f0 on ECU1>SW1 | **[1, 6]** |
| f0 on SW1>SW2 | **[4, 9]** |
| f0 on SW2>SW3 | **[7, 12]** |
| f0 on SW3>ECU4 | **[10, 15]** |
| B0 | **[13, 18]** |
| C0 | [0, 9] |
| C1 | [10, 15] |
| g0 on ECU2>SW1 | [1, 15] |
| g0 on SW1>SW2 | [2, 16] |
| g0 on SW2>SW3 | [3, 17] |
| g0 on SW3>ECU4 | [4, 18] |
| g1 on ECU2>SW1 | [11, 16] |
| g1 on SW1>SW2 | [12, 17] |
| g1 on SW2>SW3 | [13, 18] |
| g1 on SW3>ECU4 | [14, 19] |
| D0 | [0, 7] |
| D1 | [10, 17] |
| E0 | [0, 6] |
| h0 on ECU3>SW2 | [2, 8] |
| h0 on SW2>SW3 | [6, 12] |
| h0 on SW3>ECU4 | [10, 16] |
| F0 | [0, 18] |

Certain orders after step 1 (unchanged):

| port | certain orders (where from) | still open |
|---|---|---|
| SW1>SW2 | g0 before g1 (same flow); f0 before g1 (Rule 2a) | g0 ? f0 |
| SW2>SW3 | g0 before g1 (same flow); f0 before g1 (Rule 2a); h0 before g1 (Rule 1) | g0 ? h0; g0 ? f0; h0 ? f0 |
| SW3>ECU4 | g0 before g1 (same flow); f0 before g1 (Rule 2a) | g0 ? f0; g0 ? h0; f0 ? h0; h0 ? g1 |

**Verdict:** no time range is empty, no link without a fitting order: not rejected.

![After step 1](figures/tsn_walk_t2b.png)

#### Step 2: add (E0, F0)

**The new constraint:** F0 after h0 on SW3>ECU4.

**Pushing the times.** F0 starts at 14 at the earliest (h0 arrives at 14). Backwards: F0 starts by 18, so h0 on SW3>ECU4 by 14 (was 16), on SW2>SW3 by 10 (was 12), on ECU3>SW2 by 6 (was 8), and E0 by 4 (was 6).

**Rule 1 on SW3>ECU4.** Now:

| frame | queue | earliest | latest | length |
|---|---|---|---|---|
| g0 | 0 | 4 | 18 | 1 |
| f0 | 0 | 10 | 15 | 3 |
| h0 | 1 | 10 | 14 | 4 |
| g1 | 0 | 14 | 19 | 1 |

f0 before g1 is certain (step 0). g0 can go first without affecting anything. For f0, h0, g1 three orders remain:

| order | timing | fits? |
|---|---|---|
| f0, g1, h0 | f0 10–13, g1 14–15, h0 from 15 | no: h0 by 14 at the latest |
| f0, h0, g1 | f0 10–13, h0 13–17, g1 from 17 | yes |
| h0, f0, g1 | h0 10–14, f0 14–17, g1 from 17 | yes |

![The three orders on the last link](figures/tsn_walk_last_hop.png)

In both fitting orders g1 is last and starts at 17. So **h0 before g1** on this port (h is in the other queue: Rule 2 carries nothing), and g1 on SW3>ECU4 becomes [17, 19]: it reaches ECU4 at 18 at the earliest (was 15). Looking at f0 and g1 alone, or at h0 and g1 alone, g1 could still start at 14; only the three together show 17.

**Rule 1 on SW2>SW3** with the new range of h0, [6, 10]: h0-f0 and f0-h0 both still fit; nothing new. Pushing the new range of g1 forwards: nothing waits for g1 yet.

Time table after step 2:

| job / frame on link | time range |
|---|---|
| A0 | [0, 5] |
| f0 on ECU1>SW1 | [1, 6] |
| f0 on SW1>SW2 | [4, 9] |
| f0 on SW2>SW3 | [7, 12] |
| f0 on SW3>ECU4 | [10, 15] |
| B0 | [13, 18] |
| C0 | [0, 9] |
| C1 | [10, 15] |
| g0 on ECU2>SW1 | [1, 15] |
| g0 on SW1>SW2 | [2, 16] |
| g0 on SW2>SW3 | [3, 17] |
| g0 on SW3>ECU4 | [4, 18] |
| g1 on ECU2>SW1 | [11, 16] |
| g1 on SW1>SW2 | [12, 17] |
| g1 on SW2>SW3 | [13, 18] |
| g1 on SW3>ECU4 | **[17, 19]** |
| D0 | [0, 7] |
| D1 | [10, 17] |
| E0 | **[0, 4]** |
| h0 on ECU3>SW2 | **[2, 6]** |
| h0 on SW2>SW3 | **[6, 10]** |
| h0 on SW3>ECU4 | **[10, 14]** |
| F0 | **[14, 18]** |

Certain orders after step 2:

| port | certain orders (where from) | still open |
|---|---|---|
| SW1>SW2 | g0 before g1 (same flow); f0 before g1 (Rule 2a) | g0 ? f0 |
| SW2>SW3 | g0 before g1 (same flow); f0 before g1 (Rule 2a); h0 before g1 (Rule 1) | g0 ? h0; g0 ? f0; h0 ? f0 |
| SW3>ECU4 | g0 before g1 (same flow); f0 before g1 (Rule 2a); **h0 before g1 (Rule 1)** | g0 ? f0; g0 ? h0; f0 ? h0 |

**Verdict:** not rejected. Nobody waits for g1 yet, so its late arrival does no harm.

![After step 2](figures/tsn_walk_t3b.png)

#### Step 3: add (C0, D0)

**The new constraint:** D0 after g0 on SW3>ECU4.

**Pushing the times.** D0 starts at 5 at the earliest (g0 arrives at 5). Backwards: D0 starts by 7, so g0 on SW3>ECU4 by 6 (was 18), on SW2>SW3 by 5, on SW1>SW2 by 4, on ECU2>SW1 by 3, and C0 by 2 (was 9).

**Rule 1 on SW1>SW2:** g0 [2, 4] takes 1, f0 [4, 9] takes 3, g1 [12, 17] takes 1. With f0 first, g0 could not start before 7, past its latest start 4. So **g0 before f0**.

**Rule 2(b):** g0 and f0 are in the same queue, so g0 before f0 holds on SW2>SW3 and SW3>ECU4 as well. On those two ports the time ranges alone also give **g0 before h0** (on SW2>SW3 g0 is done by 6 and h0 starts at 6 at the earliest; on SW3>ECU4 g0 is done by 7 and h0 starts at 10 at the earliest). No time changes. Queue 0 is now completely ordered on all three ports: g0, f0, g1.

Time table after step 3:

| job / frame on link | time range |
|---|---|
| A0 | [0, 5] |
| f0 on ECU1>SW1 | [1, 6] |
| f0 on SW1>SW2 | [4, 9] |
| f0 on SW2>SW3 | [7, 12] |
| f0 on SW3>ECU4 | [10, 15] |
| B0 | [13, 18] |
| C0 | **[0, 2]** |
| C1 | [10, 15] |
| g0 on ECU2>SW1 | **[1, 3]** |
| g0 on SW1>SW2 | **[2, 4]** |
| g0 on SW2>SW3 | **[3, 5]** |
| g0 on SW3>ECU4 | **[4, 6]** |
| g1 on ECU2>SW1 | [11, 16] |
| g1 on SW1>SW2 | [12, 17] |
| g1 on SW2>SW3 | [13, 18] |
| g1 on SW3>ECU4 | [17, 19] |
| D0 | **[5, 7]** |
| D1 | [10, 17] |
| E0 | [0, 4] |
| h0 on ECU3>SW2 | [2, 6] |
| h0 on SW2>SW3 | [6, 10] |
| h0 on SW3>ECU4 | [10, 14] |
| F0 | [14, 18] |

Certain orders after step 3:

| port | certain orders (where from) | still open |
|---|---|---|
| SW1>SW2 | g0 before g1 (same flow); f0 before g1 (Rule 2a); **g0 before f0 (Rule 1)** | none |
| SW2>SW3 | g0 before g1 (same flow); f0 before g1 (Rule 2a); h0 before g1 (Rule 1); **g0 before f0 (Rule 2b)**; **g0 before h0 (time ranges)** | h0 ? f0 |
| SW3>ECU4 | g0 before g1 (same flow); f0 before g1 (Rule 2a); h0 before g1 (Rule 1); **g0 before f0 (Rule 2b)**; **g0 before h0 (time ranges)** | f0 ? h0 |

**Verdict:** not rejected.

![After step 3](figures/tsn_walk_t4b.png)

#### The schedule

All three JLDs are in; CP-SAT is asked for a schedule and finds one:

![Schedule](figures/tsn_walk_schedule.png)

On SW2>SW3: g0 at 3, h0 at 6, f0 at 10, g1 at 13; on SW3>ECU4: g0 at 4, h0 at 10, f0 at 14, g1 at 17, matching the "g1 at 17 at the earliest" of step 2. The program verified independently: deadlines, no overlaps, hop by hop, FIFO in every queue, the three JLDs. Data ages: B0 19, F0 16, D0 8, D1 13, all within 30.

#### Step 4: the bound of C → D is tightened to 15, add (C1, D1)

D1 now has θ = ⌈(20−15)/10⌉ = 1 (with C0 its worst data age would be 20 > 15): D1 must read C1 at least. C1 is in the Follows list of D1 (as a pair: g1 arrives at 15 at the earliest, D1 starts by 17, in time). GENERATE adds the fourth JLD (C1, D1); CHECK:

**The new constraint:** D1 after g1 on SW3>ECU4.

**Pushing the times.** g1 starts on SW3>ECU4 at 17 at the earliest (step 2) and takes 1, so D1 starts at 18 at the earliest. D1 has deadline 20 and runs 3, so it must start by 17. Its time range becomes [18, 17]: **empty**.

Time table after step 4:

| job / frame on link | time range |
|---|---|
| A0 | [0, 5] |
| f0 on ECU1>SW1 | [1, 6] |
| f0 on SW1>SW2 | [4, 9] |
| f0 on SW2>SW3 | [7, 12] |
| f0 on SW3>ECU4 | [10, 15] |
| B0 | [13, 18] |
| C0 | [0, 2] |
| C1 | [10, 15] |
| g0 on ECU2>SW1 | [1, 3] |
| g0 on SW1>SW2 | [2, 4] |
| g0 on SW2>SW3 | [3, 5] |
| g0 on SW3>ECU4 | [4, 6] |
| g1 on ECU2>SW1 | [11, 16] |
| g1 on SW1>SW2 | [12, 17] |
| g1 on SW2>SW3 | [13, 18] |
| g1 on SW3>ECU4 | [17, 19] |
| D0 | [5, 7] |
| D1 | **[18, 17] — empty** |
| E0 | [0, 4] |
| h0 on ECU3>SW2 | [2, 6] |
| h0 on SW2>SW3 | [6, 10] |
| h0 on SW3>ECU4 | [10, 14] |
| F0 | [14, 18] |

Certain orders after step 4 (unchanged):

| port | certain orders (where from) | still open |
|---|---|---|
| SW1>SW2 | g0 before g1 (same flow); f0 before g1 (Rule 2a); g0 before f0 (Rule 1) | none |
| SW2>SW3 | g0 before g1 (same flow); f0 before g1 (Rule 2a); h0 before g1 (Rule 1); g0 before f0 (Rule 2b); g0 before h0 (time ranges) | h0 ? f0 |
| SW3>ECU4 | g0 before g1 (same flow); f0 before g1 (Rule 2a); h0 before g1 (Rule 1); g0 before f0 (Rule 2b); g0 before h0 (time ranges) | f0 ? h0 |

**Verdict: certainly not schedulable.** The JLD (C1, D1) cannot be added.

![Step 4](figures/tsn_walk_t5.png)

**Tracing the cause back.** D1 must wait for g1, and g1 cannot start on the last link before 17 because f0 and h0 are both ahead of it there: 7 ms of frames that cannot start before 10. h0 is ahead because (E0, F0) requires it (step 2). f0 is ahead because it entered the shared queue first (step 0). Every job has this one choice only, so GENERATE backs all the way out and OUT is empty: these requirements have no solution on this platform. The exact solver confirms it.

### 10.9 Why the check is built this way

"Schedulable" needs a schedule, which is search; "certainly not" needs one contradiction, which is deduction. The check only does the latter, which is what keeps it cheap. Every constraint has the one shape "y after x", so propagation gives the tightest windows they imply together, in polynomial time, and it already sees chained waiting that pairwise Follows cannot. Propagation does not see that a resource does one thing at a time, and such conflicts are invisible two frames at a time, so Rule 1 takes all frames of one link together, lists every fitting order and keeps only what they share. An order belongs to one resource and propagation cannot carry it elsewhere, while FIFO is exactly cross-link, so Rule 2 is the rule that carries orders along the shared path. The three feed each other, so they are repeated until nothing changes.

Listing all orders in Rule 1 is exponential on one resource (on the order of the factorial of the number of flows crossing the link; the program counts them with a dynamic program over "how many frames of each flow are done", with a cap on the number of states); propagation and Rule 2 are polynomial.

### 10.10 What it guarantees and what it does not

- "Certainly not" is always right: everything written into the table holds in every feasible schedule. (This is an argument, not yet a formal proof.)
- "Not rejected" does not mean schedulable: that is why a schedule is computed at the end.
- Both cannot be had: an exact decision means trying every undecided order, which is search.

---



`