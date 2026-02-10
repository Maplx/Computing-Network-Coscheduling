# TSN E2E Demo (2 Chains, 2 Flows, 3 Queues)

This tiny repo is a **hand-checkable** example showing how **TSN gate windows** affect
end-to-end timing under **last-is-best buffering** on end systems.

## Platform
- 4 end systems connected to **one TSN switch**
- One egress gate schedule (802.1Qbv-style) per destination end system
- Bandwidth: 100 Mbps

## Two job-level chains (two flows)
Chain-1: `Cam (ES1_A) -> F_cam (queue 0) -> Percep (ES2_B)`  
Chain-2: `Radar (ES3_C) -> F_radar (queue 1) -> Track (ES4_D)`

Compute is **table-driven** (fixed offset + WCET).  
Network uses **3 queues** and a periodic gate schedule.

## Gate windows (what you asked for)
Three queues open **periodically**, each for **10 ms**, then repeat:

- Q0 open: [0, 10) ms
- Q1 open: [10, 20) ms
- Q2 open: [20, 30) ms  
Cycle length = 30 ms.

A frame that becomes ready when its queue is closed must **wait until the next open window**.
This waiting dominates end-to-end latency in many TSN settings.

## End-system read/write semantics (double buffering)
- Producer publishes at **job completion**
- Frame arrival updates an **update buffer** (last-is-best overwrite)
- Consumer reads at **job start** from the **active buffer**
- Updates do not interfere with ongoing reads (instant buffer swap / commit)

## Run
```bash
python3 run_demo.py
```

It prints, **per chain**:
- worst-case **reaction latency**
- worst-case **data age**
