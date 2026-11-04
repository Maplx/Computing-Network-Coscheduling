# 09-30 Speaker notes (English, following 09-30.pdf, 11 pages)

Each page: script (can be read as is), what to stress, likely questions.
Throughout: "invalid" / "not schedulable" = there is no feasible schedule (page 4 definition) that realizes
the JLD_G. Frame sizes and PCPs are inputs of the problem; never present changing them as a fix.

---

## 1 Overview

**Script.** Last week I presented three things: the latency-safe class of JLD_G, the minimal safe
elements inside that class, and a construction that produces exactly those minimal elements without
enumerating the space. The feedback was direct: that method has no network in it. It is built from
release times, deadlines, WCETs and the latency bounds, and nothing else.

So this week I was asked one question: does TSN change what a valid JLD_G is, or is a link simply one more
computing unit that we add to the platform? The answer is that it changes it, and I have two concrete
claims. First, a latency-only construction outputs JLD_G that no compute plus network schedule can
realize. Such a JLD_G is not merely hard to schedule; it is wrong, because the latency guarantee it
carries assumes a schedule that does not exist. Second, TSN's FIFO queues make the shortcut "treat a
link as a CU and a network task as a compute task" unsound. There are JLD_G that are schedulable on a
generic network and not schedulable on TSN. I will show one example for each claim. No methodology
today; that is next week.

**Stress.** Today is about the problem statement, not a new algorithm.

---

## 2 The problem: synthesis of JLDs and a schedule

**Script.** Same problem as before. Input: the task DAG with periods, deadlines, WCETs; the cause-effect
chains with their latency bounds; and the placement of tasks onto computing units. Output: a JLD_G and a
time-triggered schedule, where the schedule covers both the computing side, start times of jobs, and the
networking side, when each frame is transmitted on each link, which is what the GCL encodes. Two things
must hold: every job meets its deadline, and every chain meets its latency bound.

**Stress.** The GCL is part of the output now, not an input. That is the change from two weeks ago.

**Question: why synthesize the GCL?** Because this is the setting we want: compute and network
schedules are generated together for the application.

---

## 3 Job-Level Dependency

**Script.** The definition follows Becker's RTCSA'16 Definition 1. A JLD from task i to task j, written
(k, l), means that the l-th job of j reads data produced by the k-th job of i, or by a later job of i.
The "or later" is important: a JLD is a lower bound on freshness, not a statement that exactly job k is
read. If the schedule happens to deliver a newer value, the data age only gets smaller.

A JLD_G is the set of all such dependencies for the whole application graph within one hyperperiod: for
every consumer job and every producer task it reads from, exactly one JLD. A JLD_G is one candidate
design; it fixes which producer job each consumer job depends on.

**Stress.** JLD is a constraint on the schedule, not a record of what happened.

---

## 4 Three kinds of JLD_G

**Script.** First what a feasible schedule for a JLD_G means. Two conditions. Every job finishes before
its deadline. And every dependency in the JLD_G is realized. For a local dependency, realized means the
consumer starts after the producer has finished. For a remote dependency, realized means the frame that
carries the producer's data has arrived at the consumer's ECU before the consumer starts. So the network
is inside the definition of a feasible schedule.

Then the three kinds. Latency-safe: the data age bound holds under every feasible schedule. Possible: it
holds under some feasible schedule. Impossible: under none. We work with the latency-safe class, because
for a latency-safe JLD_G any feasible schedule is enough; we never have to check data age on the
schedule itself.

**Stress.** Keep this definition in mind for the rest of the talk: "no feasible schedule for this JLD_G"
is exactly what I will mean by invalid, or not schedulable.

---

## 5 The latency-only construction never sees a resource

**Script.** How did the construction pick candidate producers for a consumer job? From the release,
deadline and WCET of the two tasks: producer job k is a candidate for consumer job l if k can finish
before l's latest start time. That is the whole test. Everything else in the construction is about the
latency bound: thresholds per sink, demands propagated backwards, minimality.

What is never consulted: the computing units, the links, the queues, the transmission times. Feasibility
of the schedule was something we checked afterwards, per candidate.

The consequence on a networked platform: the output can be an invalid JLD_G, one for which no feasible
schedule exists. By the definition on the previous page it is still formally latency-safe, because the
bound holds under every feasible schedule when there is none, but that guarantee is empty. The next
page shows the simplest case.

**Stress.** The candidate test was meant to be a necessary condition for a dependency to be realizable.
On a network it is not even that.

---

## 6 Example 1: the frame cannot arrive in time (figure)

**Script.** Two tasks. A on ECU1, period 10, WCET 4. B on ECU2, period 20, WCET 5, so B0 must start by
15. Between them one switch, two hops, one millisecond per hop, store-and-forward. No GCL, no other
traffic, nothing but transmission time.

The compute-only test for "B0 after A1": A1 finishes at 14 at the earliest, B0 may start as late as 15,
so the test passes and the construction prescribes B0 after A1. Now look at the frame. A1's frame leaves
at 14, takes hop one in [14, 15], hop two in [15, 16], and arrives at 16. B0 must start by 15. There is
no schedule that realizes "B0 after A1".

What happens at run time: B0 starts at 15 as designed. A1's frame is not there. The receive buffer holds
A0's frame, which arrived at 6. B0 computes on A0's data. Its data age is 20 minus 0, that is 20,
instead of the claimed 20 minus 10, that is 10. The red box shows the alternative: if B0 waited for A1
it would start at 16 and finish at 21, past its deadline.

**Stress.** This is the simplest possible instance: one dependency, idle links. Two milliseconds of
transmission are enough to make the compute-only candidate wrong.

**Question: just add the hop delay to the window?** That fixes this example. The next example shows why
a per-dependency delay, constant or not, is not enough.

---

## 7 Can we just treat the link as a CU?

**Script.** The natural fix is to make the network part of the platform model. A link is one
non-preemptive resource. A frame on a hop is a job whose execution time is the transmission time. A
remote edge becomes a chain of such jobs, one per hop. And since we synthesize the GCL ourselves, the GCL
is simply the TT table of that resource. If this abstraction were exact, the network would add
resources and jobs but no new kind of constraint.

Here is where it breaks. A TT table on a CU picks a job: at time t, run this job, whatever else is
ready. A GCL picks a queue: at time t, open this queue. What is sent is the frame at the head of that
queue, and inside a queue the order is FIFO by enqueue time. The scheduler cannot pick a frame; it can
only pick a queue. And closing a gate to hold one frame holds every frame in that queue.

Because of this it is possible to construct a JLD_G that is schedulable under a generic network model,
the link-as-CU model, but not schedulable under TSN. The next four pages are that construction.

**Stress.** "Picks a job" versus "picks a queue" is the one sentence to remember.

---

## 8 The example: setup (figure)

**Script.** Panel (a), the platform. ECU1 with CU1, one switch SW1, ECU2 with CU2. Two links, one
millisecond per millisecond of frame. On SW1's port towards ECU2 the TT traffic uses one FIFO queue.
The GCL is ours to synthesize. Nothing else uses the links.

Panel (b), the application. Two independent chains. A to B: A on CU1 with WCET 1, B on CU2 with WCET 1,
frame f is 3 ms on the wire. C to D: C on CU1 with WCET 3, D on CU2 with WCET 3, frame g is 1 ms. All
periods and deadlines are 10, all jobs are released at 0. Both edges go ECU1, SW1, ECU2, and both have
the same PCP, so their frames share the same queue at SW1. The latency bound is 12 on both chains.

Panel (c), the extended DAG. Each remote edge becomes producer, network job on hop one, network job on
hop two, consumer. The black arrows are fixed: A_k's frame follows A_k. The red arrows are the JLD
choices: B0 after the frame of A0, D0 after the frame of C0. That is the JLD_G we study. It is
latency-safe: worst-case data age is deadline of the sink minus release of the source, 10 minus 0, below
12. It requires f to arrive at ECU2 by 9, which is B's deadline minus B's WCET, and g by 7, D's
deadline minus D's WCET.

With one job per task in the period there is nothing else to choose: this JLD_G is exactly what the
latency-only construction outputs. The only question is whether a schedule exists.

**Stress.** Three facts carry the example: f is three times longer than g, both share one queue, links
are otherwise idle.

---

## 9 Generic network: feasible (figure)

**Script.** Take the link-as-CU model: any ready frame may be sent in any order. Compute table on CU1:
A in [0, 1], C in [1, 4]. So f is ready at 1 and g at 4. Link one: f in [1, 4], g in [4, 5]. At SW1, f
is present from 4 and g from 5. Link two: g first in [5, 6], then f in [6, 9]. g arrives at 6, within its
due time 7; f arrives at 9, within its due time 9. On CU2, D runs in [6, 9] and B in [9, 10]. Every
deadline is met.

The one thing this schedule needs is the dashed box: f waits at SW1 from 4 to 6 while g, which arrived
later, is sent first. g overtakes f inside the switch. On a plain resource that is just a scheduling
decision.

**Stress.** Point at the dashed box. Everything that follows is about whether that overtaking is
possible.

---

## 10 TSN, one FIFO queue, f enqueued first (figure)

**Script.** Same compute table, same link one. Now the queue at SW1 is a FIFO. f enters at 4, g enters
at 5, so f is at the head. When the gate opens, f goes: f occupies link two in [4, 7], and g follows in
[7, 8]. g arrives at 8, its due time was 7. D would run in [8, 11], past its deadline 10. D misses.

Could we close the gate and hold f until g has passed? No: closing the gate holds the whole queue, and g
is in that queue. The hatched box is g waiting behind f; nothing in the GCL can change that order.

**Stress.** The gate opens a queue, not a frame.

---

## 11 TSN, one FIFO queue, g enqueued first (figure)

**Script.** The only other order a FIFO queue allows is g ahead of f, which means g must enter the queue
first. g is ready at 4, so f has to be held at ECU1 until g has left link one: g in [4, 5], then f in
[5, 8]. f reaches SW1 at 8, goes out in [8, 11] and arrives at 11. Its due time was 9. B would have to
run in [11, 12], past its deadline 10. B misses.

What about the other compute order, C before A? Then A finishes at 4 at the earliest, f needs three
milliseconds on each of two hops, and arrives at 10, after 9. That is dead on any network, so no compute
table helps either.

So we have covered everything: two compute orders, and for the feasible one the two FIFO orders. None
of them gives a feasible schedule. This JLD_G is schedulable on a generic network and not schedulable on
TSN.

**Closing (oral).** Let me put the two examples together. Example 1 says the latency-only construction
does not see transmission at all, so it outputs dependencies that no schedule realizes. The second
example says that even after we put the network into the platform model as a plain resource, TSN is
still different: the FIFO queue removes a scheduling decision that a CU has, and a JLD_G that is
schedulable with that decision becomes not schedulable without it. The difference does not come from
jitter, from gates being fixed, or from external traffic; links are idle and everything is time
triggered.

The conclusion for the method is that the resources, computing units, links and queues, have to enter the
construction of the JLD_G itself, not a check that runs afterwards. How to do that without falling back
to enumeration is next week.

---

## Likely questions

- **Isn't "invalid" just "not schedulable"?** Yes. Invalid means there is no feasible schedule in the
  sense of page 4: deadlines met and every dependency realized, with frames arriving before their
  consumers start. I use the two words interchangeably.
- **Why not put the two flows in different queues?** PCP and frame sizes are inputs of the problem, part
  of the application specification. The example uses the given PCP; the point is what the construction
  must handle for a given input.
- **Could the frames be split?** Frame sizes are given as well. The example takes them as specified.
- **Did you try the other compute order?** Yes, page 11: C before A makes f arrive at 10 on any network.
- **Is jitter needed?** No. Everything is WCET, time triggered, and the talker sends at a scheduled
  offset. The example is purely about ordering inside the queue.
- **How does this relate to frame isolation in TSN scheduling papers?** Those constraints encode the same
  FIFO property for a given set of flows when a GCL is synthesized. The difference here is that the JLD_G
  is the variable: it decides which frame must arrive before which job, so the constraint has to enter
  the construction of the JLD_G.
- **What is next week?** The construction with resource state on partial JLD_G: windows on CUs and
  links, order inside queues, pruning of partial candidates. Not today.
