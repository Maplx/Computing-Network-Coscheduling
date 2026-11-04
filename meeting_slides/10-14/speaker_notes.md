# Speaker draft — 10-14 (27 slides, 35–40 min)

One paragraph per slide. The last sentence of each entry is the bridge to the next slide. Words in **bold** are the terms the audience must leave the slide with.

---

## 1 — Title

Today I present the paper from the system model to the method. I will not show evaluation results; the goal is that every definition and every step of the method is clear, so that the evaluation next time needs no further explanation.

## 2 — The problem

Let me state the problem as input and output. The input has three parts: the platform, ECUs with computing units connected by TSN switches; the application, periodic tasks with data edges, where a remote edge carries frames with a given size, route and queue; and the cause-effect chains, each with a data-age bound. The output is two things together: a set of **job-level dependencies**, and a **schedule**, that is, the start time of every job and of every frame on every link, from which the gate control lists follow. Every deadline and every data-age bound must hold. If that is impossible, the method says so.

The three contributions are the three parts of the talk. First, among all JLD sets that guarantee the data-age bounds, only the minimal ones have to be examined. Second, a construction that produces exactly these minimal sets, one JLD at a time. Third, a schedulability check that runs after every added JLD and accounts for the FIFO queues of TSN; whenever it rejects, it is right.

To make these three statements precise, I first need the model.

## 3 — Platform

The platform has two kinds of resources. Computing units execute one job at a time, without preemption, from a time-triggered table. Directed links transmit one frame at a time; switches are store-and-forward. The TSN-specific part is the egress port: it has one FIFO queue per priority, and a gate control list opens and closes the gates on a cycle. Routes and queues are given, clocks are synchronized.

Keep one fact in mind for later: on a computing unit, the table chooses the job; on a port, the GCL chooses the queue, and inside the queue the order is first-in first-out. We will come back to this in the check.

## 4 — Application and the periodic model

The application is a DAG of periodic tasks with implicit deadlines, each on one computing unit. An edge is local when both tasks share an ECU — communication through a register — and remote otherwise — every producer job sends one frame. Chains are paths in the DAG, each with a bound L_E.

On the right is the job model. Job k of task i is released at kT_i and due at (k+1)T_i; there are n_i jobs per hyperperiod. We also need jobs of the preceding hyperperiod: index k − n_i is job k shifted back by H. That is all the notation for jobs.

Here is the example that runs through the talk.

## 5 — The running example

An automated-driving function on two zone controllers, a central computer and a vehicle-control ECU, with two switches. Camera sampling and perception on the first zone controller, localization on the second, fusion and planning on the central computer, control on the control ECU. Two chains: the long one from the camera to control, and the short one from localization to control. The two remote edges into the central computer share the same queue on the two links between the switches — that is where FIFO will matter.

Now, what is a schedule in this model.

## 6 — Schedule

A **schedule** assigns a start time to every job and to every frame on every link. It repeats every hyperperiod, which is why a job may read data of the preceding hyperperiod. It is **feasible** under four constraints: S1, releases and deadlines; S2, one activity at a time per computing unit and per link; S3, a frame leaves after its producer finishes and moves hop by hop, frames of one flow in order; S4, frames of one queue are transmitted in arrival order. S4 is the TSN constraint.

Two quantities are determined by the schedule. α_{e,k} is the instant at which the output of producer job k becomes available to the consumer: the finish of the job on a local edge, the arrival of its frame on a remote edge. And rd_S(e,l) — "read" — is the index of the producer job that consumer job l actually reads: the latest one available when it starts.

With rd we can define the data age.

## 7 — Job chain, data age, problem

Start at a sink job and follow rd backward, edge by edge, until a source job: that is the **job chain** of the sink job. Its **data age** is the finish of the sink job minus the start of its source job.

So the problem is: find a JLD set Ψ and a feasible schedule that realizes it such that every sink job's data age is within the bound, or report that none exists. I have not yet said what a JLD set is, but I can already state the two requirements on it: it must be **DA-guaranteed** — every schedule that realizes it meets the bounds — and **schedulable** — some feasible schedule realizes it. The whole method is organized around these two requirements. So let me now define JLDs.

## 8 — A JLD is a precedence constraint between two jobs

A JLD, written as in Becker et al., says: job l of the consumer uses the output of job k of the producer, or of a later job. The figure shows why this bounds the data age: both placements of B_0 meet its deadline, but without the JLD B_0 may read A_0, with the JLD it waits for A_1 and reads fresher data.

A schedule **realizes** a JLD if the output of job k is available before job l starts, α_{e,k} ≤ s_{j,l}; equivalently rd_S(e,l) ≥ k. The producer index may be −1, the last job of the preceding hyperperiod. That JLD is realized by every schedule, because the output of job −1 is available at time 0: it imposes no constraint. We will use −1 as the "no constraint" value.

Not every JLD can be realized at all, which brings us to Follows.

## 9 — Which JLDs can be realized at all: Follows

This slide needs no schedule. In any feasible schedule the consumer job starts no later than its deadline minus its WCET, and the producer's output is available no earlier than the producer's release plus its WCET, plus the transmission times along the route on a remote edge. If even this earliest availability is later than the latest start, no schedule can realize the JLD. The producer jobs that pass this test form **Follows(e,l)**. It always contains −1, and it is an initial segment: −1, 0, up to some maximum. From now on, a JLD always has its producer index in Follows. The test looks at one producer job and one consumer job, so it is necessary, not sufficient — whether a whole set of JLDs can be scheduled is the question of the check.

Now the design object: a set of JLDs.

## 10 — JLD set

A **JLD set** Ψ contains exactly one JLD for every edge and every consumer job, with the producer index in Follows. We call that index the **entry** Ψ(e,l). Entry −1 means no constraint. Entries are non-decreasing along the consumer's jobs: a later consumer job never waits for an older producer job than an earlier one.

A schedule realizes Ψ if it realizes every JLD in it, that is, rd_S(e,l) ≥ Ψ(e,l) everywhere. Ψ is schedulable if some feasible schedule realizes it. That is the second requirement. The first requirement, DA-guaranteed, can be decided from the entries alone.

## 11 — The data-age guarantee of a JLD set

Take a sink job and follow the entries of Ψ backward, edge by edge, to the source task. The source job you arrive at is the **guaranteed source** γ_Ψ(E,l): in any feasible schedule that realizes Ψ, the sink job depends on this source job or on a later one. The lemma makes this precise: the actual job chain ends at the guaranteed source or later, hence the data age is at most the sink's deadline minus the guaranteed source's release.

Since releases are multiples of T_1, the bound becomes a threshold: Ψ is DA-guaranteed if and only if, for every sink job, the guaranteed source index is at least θ_E(l) = floor((d − L)/T_1) + 1. Two remarks. The threshold may be negative; on a two-task chain, θ ≤ −1 means the entry −1 already suffices. And there is no separate network term: whatever the network does happens between the release of the source job and the deadline of the sink job, which is exactly the interval the bound uses.

So DA-guaranteed is a condition on entries; schedulable is a condition on the platform. The next section shows how the two interact.

## 12 — An order on JLD sets and two monotonicity lemmas

Order JLD sets entry by entry: Ψ ⪯ Ψ' if every entry of Ψ' is at least as large — Ψ' is at least as strong, every consumer job waits for the same or a fresher producer job.

The two requirements behave in opposite directions along this order. DA guarantee goes upward: a stronger set moves every guaranteed source forward, so it stays DA-guaranteed. Schedulability goes downward: a schedule that realizes the stronger set has rd ≥ Ψ' ≥ Ψ, so it also realizes the weaker set. These two lemmas are all we need for the theorem.

## 13 — Only the minimal sets need to be examined for schedulability

A **minimal** DA-guaranteed set is one in which no entry can be decreased without losing the guarantee. The theorem: a DA-guaranteed and schedulable set exists if and only if a schedulable minimal DA-guaranteed set exists. The proof is two lines: take any DA-guaranteed schedulable set, go down to a minimal one below it — it exists because the sets are finite — and that minimal set is schedulable by the second lemma.

The corollary is the contrapositive: if a set is not schedulable, nothing stronger is either.

Two consequences for the method. First, the search space is the minimal DA-guaranteed sets. Second, the sets are built one JLD at a time, and the check runs after every added JLD; a rejected partial set is abandoned together with every set that contains it, because those are all at least as strong. Let me show what minimal sets look like on a small example.

## 14 — Example: two minimal DA-guaranteed JLD sets

A three-task chain A → B → C, periods 10, 20, 40, all WCETs 1, hyperperiod 40, bound 35. The threshold for C_0 is 1: C_0 needs the source job A_1 or later. There are two ways to achieve that, and they are incomparable. In Ψ_1, C_0 reads B_0 and B_0 reads A_1; the path is C_0 → B_0 → A_1. The gray arrow is the entry of B_1, forced to be at least 1 by monotonicity, and always satisfied. In Ψ_2, C_0 reads B_1 and B_1 reads A_1, while B_0 has no constraint. Both reach A_1, both are minimal, and neither is stronger than the other. This is the general picture: on a two-task chain there is exactly one minimal set; with an intermediate task the requirement can pass through different jobs of that task.

The next slide shows the whole order for this example.

## 15 — Example: the order on the JLD sets

Each node is a JLD set, given by its three entries; an edge means one entry increased by one, so going up means stronger. Green sets are DA-guaranteed; they form an upward-closed region, as the first lemma says. The two red-bordered sets are the minimal ones — the same Ψ_1 and Ψ_2 as before. Everything above them is DA-guaranteed but stronger than necessary; by the second lemma, if something up there is schedulable, the minimal set below it is too. So the method only has to visit the red nodes, and if a red node is rejected, everything above it is dead.

Now the method itself.

## 16 — The method

Two procedures alternate. Generate takes the requirement of a sink job and hands it down toward the source, choosing at every task the oldest producer job that can still meet it; every choice is one new JLD. Check runs on the JLDs added so far and answers "certainly not schedulable" or "not rejected". On a rejection, the branch is dead, including every fresher choice for the same job, and Generate takes the next alternative. A complete set that was never rejected goes to an exact scheduler; the first schedule found is the output, and the GCLs follow from the frame times.

Let me go through Generate first.

## 17 — Construction: from the sink toward the source

The goal is the threshold condition: for every sink job, the path of entries from the sink back to the source must end at a source job with index at least θ. That is why the entries are decided from the sink toward the source. The entry of the sink job picks the job of τ_{n−1} on the path; that job now has to bring the path to a source job with index at least θ — we say it **carries the requirement**. Then its entry is decided, and so on. If the entry is −1, the requirement goes to the last job of the preceding hyperperiod, shifted by n_1.

Which values can the entry of a job take? Three conditions. It must be a JLD, so it lies in Follows. It must respect monotonicity, so it is at least the entry of the previous job of the same task. And it must be able to meet the requirement: from the chosen producer job, taking the freshest entries all the way to the source must reach at least the required index — this is reach. These values are the **candidates**. If already the sink job cannot reach its threshold, no DA-guaranteed set exists, and we stop.

Among the candidates, which one to take?

## 18 — Construction: which candidate to take

Three cases. Case one: the entry inherited from the previous job of the same task already meets the requirement; keep it, nothing stronger is added. Case two: the next task is the source task; take the smallest candidate, the oldest source job that meets the requirement — that is the weakest JLD, and there is nothing to branch on. Case three: the next task is an intermediate task; the candidates send the requirement through different jobs of that task, and no single one is weakest, as we saw with B_0 and B_1. So every candidate opens its own branch, tried from the oldest to the freshest, and the check prunes.

Here is the construction on the example.

## 19 — The construction on the example

Same chain, same numbers. C_0 carries the requirement 1. Its candidates are B_0 and B_1; B_{−1} is excluded because from there the source index −1 cannot be reached. Case three: two branches. Left branch: entry 0, the check does not reject, B_0 carries the requirement; B_0's only candidate is A_1 — A is the source, case two — so its entry is 1; B_1 carries nothing, inherits entry 1, case one. The complete set is Ψ_1. Right branch: entry 1, B_1 carries the requirement; B_0 carries nothing and takes −1; B_1's candidates are 1, 2, 3, the smallest is 1. The complete set is Ψ_2. Both pass the minimality test.

Two more pieces of Generate: pruning by the check, and the minimality test.

## 20 — Pruning by the check

The check runs after every added JLD on the partial set. Why can we stop at the first rejection? Let Ψ_0 be the partial set and k'_1 < k'_2 < … the candidates of the job being decided. Extending Ψ_0 by k'_i and by k'_j differ in this one entry only, so the extension with the smaller candidate is the weaker one. If the check rejects the weaker extension, every stronger extension is unschedulable by the corollary. So the candidates are tried in increasing order, and the first rejection ends the loop for this job.

## 21 — Minimality test and the output of the construction

The branching can also produce sets that are DA-guaranteed but not minimal. The test is simple: decrease each entry by one, one at a time; if none of the results is DA-guaranteed, the set is minimal. The proof uses the first lemma: if some weaker DA-guaranteed set existed below Ψ, then decreasing one entry of Ψ by one in the right place would land between them, hence be DA-guaranteed too.

The proposition states what the construction outputs: every output set is a minimal DA-guaranteed set, and every minimal DA-guaranteed set is either output or unschedulable. Together with the theorem, this is the correctness of the method: if a DA-guaranteed schedulable set exists at all, one of the output sets is schedulable and the exact scheduler will find a schedule for it.

Now the check.

## 22 — The timing table

The check works on a **timing table**. The activities are all jobs and all frame transmissions, each with a duration. A **resource** is a directed link or a computing unit; its activities are executed one after the other by S2. The table has two parts: a window of start times per activity, and a set P of precedence constraints, "v starts after u completes". P contains every order between two activities that is known to hold in every schedule we still consider: initially the dependencies from S1 and S3; then the JLDs we add; and then the orders the check itself derives from the current windows and P — that is what the two rules do. Propagation tightens the windows along P: a successor cannot start before a predecessor finishes, and a predecessor cannot finish after the successor's latest start. If a window becomes empty, no schedule satisfies P: the table is inconsistent. A JLD is one more constraint in P: the consumer job after the producer job, or after the last hop of its frame.

Here is the idea of the check in one slide.

## 23 — The check: idea

The invariant is: every window and every constraint in P holds in every feasible schedule that realizes the JLDs added so far. Adding a JLD puts one constraint into P, and propagation narrows the windows on both sides of it.

Narrower windows have two further consequences, and these are the two rules. First, two activities of one resource may now fit in only one order; that order holds in every schedule, and it narrows the windows further — Rule 1. Second, if those two activities are frames in the same queue, S4 forces the same order on every port the two frames share, which narrows the windows on those other links as well — Rule 2. The procedure: add the constraint, propagate, apply the two rules until the table stops changing. An empty window means the partial set is rejected; otherwise it is not rejected — which is not the same as schedulable.

## 24 — Rule 1: orders forced on a resource

Rule 1 on one resource. Under the current windows and P, take all orders in which the resource's activities can be executed one after the other with every start inside its window and every constraint of P respected — these are the orders a schedule can still use on this resource. If there is none, the table is inconsistent. Otherwise, narrow every window to the start times that occur in at least one of these orders; a start time outside occurs in no order, hence in no schedule. And every pair that is ordered the same way in all of these orders is added to P. So Rule 1 turns the windows on one resource into forced orders and tighter windows, on that resource.

Rule 2 is what makes TSN different.

## 25 — Rule 2: queue order equals arrival order

Take two frames of different flows in the same queue, sharing the ports p_1 to p_m; w is the switch of p_1. Part (a): if x surely arrives at w before y, then x precedes y on p_1. Part (b): if P already says x precedes y on one shared port, then it holds on all of them. Part (c) handles the case where both frames come from the same ECU over the same link: the order on that link and the order in the queue coincide.

Part (b) is the TSN-specific step: an order found on one port — by Rule 1, for instance — is transferred to other ports, where it narrows windows and may empty one. On a network without FIFO queues no such transfer exists. Frames in different queues are not affected, because the GCL is part of our output and may serve either queue first.

Let me show the two rules on a concrete table.

## 26 — Rules 1 and 2 on an example

Two frames in one queue on the two links between the switches: f_1, three milliseconds, and g_3, one millisecond. The windows come from the table; g_3's consumer needs it by 35, which gives it the window 33 to 34 on the second link. On the first link, g_3 ahead of f_1 would push f_1 to 33, past its latest start 31 — so Rule 1 adds f_1 before g_3. Rule 2 carries that order to the second link, where g_3 now cannot start before 35 but must start by 34. The window is empty, the table is inconsistent, and the partial JLD set that produced these windows is rejected. Note that without Rule 2, g_3 could overtake f_1 on the second link and everything would fit — that is the free-order network, not TSN.

What happens with a set that is not rejected: the exact scheduler.

## 27 — The exact scheduler (CP-SAT)

The exact scheduler takes a complete set that was never rejected and decides it with CP-SAT, using the same model. One start-time variable per activity, with the table's window as its domain. Four groups of constraints: every precedence constraint of the table, including the JLDs; no overlap per computing unit and per link, that is S2; FIFO, S4, as one Boolean per pair of frames in a queue, forcing the same order on every shared port and the arrival order to match; and no objective, it is a feasibility question. The output is all start times, and the GCLs are read off the frame transmissions per port and per queue.

That closes the loop from the problem slide: the construction gives the minimal DA-guaranteed sets, the check removes the ones that certainly cannot be scheduled, and the exact scheduler produces the schedule and the GCLs for the first one that can. The evaluation — how many unschedulable sets the check catches, and how many of those fail only because of FIFO — is what I will show next time.
