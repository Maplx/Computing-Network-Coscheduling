# TSN End-to-End Co-Scheduling Simulation
## Automotive Camera-Radar Perception System

---

## Slide 1: Scenario Overview

**Automotive Multi-Chain Scenario**

- **Application Domain**: Autonomous driving perception system
- **Two processing pipelines**:
  - **Chain A (Vision)**: Camera → Perception → Planning
  - **Chain B (Radar)**: Radar → Localization → Tracking
- **Platform**: Distributed automotive ECUs connected via TSN switch
- **Goal**: Co-optimize compute scheduling and network transmission to minimize end-to-end latency

---

## Slide 2: Platform Architecture

**Distributed Heterogeneous Computing Platform**

```
┌─────────────────────────────────────────────────────────────────┐
│                         TSN Switch                              │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  Egress Port to ES2 (Time-Triggered Gate Schedule)       │   │
│  │  • Queue 0:                                              │   │
│  │  • Queue 1: [2-4ms]   (Standard Priority - Radar)        │   │
│  │  • Cycle: 4ms                                            │   │
│  └──────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
     ↑                ↓             ↑                ↓
     │ 1 Gbps         │ 1 Gbps      │ 1 Gbps         │ 1 Gbps
     │ 0.05ms delay   │             │ 0.05ms delay   │
     
┌──────────┐                     ┌─────────────────────────────┐
│   ES1    │                     │           ES2               │
│  (Sensor)│                     │      (Compute ECU)          │
├──────────┤                     ├─────────────────────────────┤
│   CPU1   │                     │   GPU1  │  GPU2  │   CPU2   │
│          │                     │         │        │          │
│  Camera  │                     │  Perc   │ Local  │  Plan    │
│  Radar   │                     │         │        │ Tracking │
└──────────┘                     └─────────────────────────────┘
```

**Platform Components**:
- **ES1**: Sensor ECU with single CPU (Camera + Radar acquisition)
- **ES2**: Multi-core compute ECU (GPU1, GPU2, CPU2) for processing
- **TSN Switch**: Time-sensitive networking with priority queues
- **Links**: 1 Gbps bandwidth, 0.05ms propagation delay

---

## Slide 3: Task Specifications - Chain A (Vision Pipeline)

**Vision Processing Chain**

| Task | Location | Compute Unit | Period | WCET | Offset |
|------|----------|--------------|--------|------|--------|
| **Cam** (Camera Capture) | ES1 | CPU1 | 25 ms | 8 ms | 0 ms |
| **Perc** (Perception) | ES2 | GPU1 | 50 ms | 12 ms | 0 ms |
| **Plan** (Path Planning) | ES2 | CPU2 | 75 ms | 15 ms | 0 ms |

**Data Streams**:
- **cam_perc**: 480 KB (1200×400 image data) → Queue 0 (Vision priority)
- **perc_plan**: 900 bytes (processed features) → Queue 0 (local to ES2)

**Characteristics**:
- High data volume from camera sensor
- GPU-accelerated perception processing
- End-to-end deadline: Critical for safety-critical planning

---

## Slide 4: Task Specifications - Chain B (Radar Pipeline)

**Radar Processing Chain**

| Task | Location | Compute Unit | Period | WCET | Offset |
|------|----------|--------------|--------|------|--------|
| **Radar** (Radar Capture) | ES1 | CPU1 | 50 ms | 5 ms | 0 ms |
| **Local** (Localization) | ES2 | GPU2 | 25 ms | 10 ms | 0 ms |
| **Tracking** (Object Tracking) | ES2 | CPU2 | 50 ms | 10 ms | 0 ms |

**Data Streams**:
- **radar_local**: 600 bytes (radar point cloud) → Queue 1 (Radar priority)
- **local_tracking**: 500 bytes (position estimates) → Queue 1 (local to ES2)

**Characteristics**:
- Lightweight radar data (800× smaller than camera)
- Fast acquisition with low computation overhead
- Complementary sensing modality to vision

---

## Slide 5: Resource Constraints & Isolation

**Compute Resource Management**

- **CPU1 @ ES1**: Shared by Camera (25ms period) and Radar (50ms period)
  - ASAP scheduling with priority-based preemption
  - Jobs execute as soon as compute unit is available

- **ES2 Multi-Core**: Isolated compute units
  - **GPU1**: Dedicated to Perception processing
  - **GPU2**: Dedicated to Localization
  - **CPU2**: Shared by Planning and Tracking (non-preemptive)

**Network Resource Management**

- **TSN Priority Queues**: Time-triggered gate control
  - **Queue 0 (Vision)**: 2ms transmission window [0-2ms]
  - **Queue 1 (Radar)**: 2ms transmission window [2-4ms]
  
- **Egress Port Bandwidth**: 1 Gbps (1000 Mbps)
  - Camera frame transmission: ~3.84ms @ 1 Gbps
  - Radar data transmission: ~0.005ms @ 1 Gbps

---

## Slide 6: Scheduling Optimization Problem

**Multi-Objective Co-Scheduling**

**Decision Variables**:
- **Job Start Times**: Task offset phase alignment (0/6, 1/6, 2/6, ..., 6/6 of period)
- **Queue Assignments**: Stream-to-queue mapping
- **Gate Schedules**: Queue window timing (fixed: Queue 0=[0-2ms], Queue 1=[2-4ms])

**Optimization Objectives**:
1. **Maximize Job-Level Chains**: Complete producer-consumer data dependencies
2. **Minimize Average Data Age**: Reduce staleness from producer completion to consumer start
3. **Minimize E2E Latency**: Total time from first task start to last task completion

**Search Space**:
- 7 phase alignment options per task × 6 tasks = **117,649 configurations**
- Brute-force exploration with chain-prioritized scoring (chain_weight=10.0)

**Constraints**:
- Compute unit isolation (no overlap on same CU)
- TSN gate schedule compliance (frames released during queue open intervals)
- Precedence constraints (consumer must start after producer data arrives)

---

## Slide 7: Simulation Parameters

**System Configuration**

- **Hyperperiod**: 300 ms (LCM of all task periods: 25, 50, 75)
- **Simulation Horizon**: 300 ms (one full hyperperiod)
- **Scheduling Policy**: ASAP (As Soon As Possible) per compute unit
- **Network Model**: TSN with time-triggered egress gates
- **Queue Discipline**: Strict priority, non-preemptive frame transmission

**Expected Job Instances per Chain**:
- **Chain A**: Cam (12 jobs) → Perc (6 jobs) → Plan (4 jobs)
- **Chain B**: Radar (6 jobs) → Local (12 jobs) → Tracking (6 jobs)

**Analysis Metrics**:
- Complete job-level chain count with origin tracking
- Average data age across all valid chains
- Average end-to-end latency (first producer start → last consumer finish)
- Producer fan-out detection (one-to-many chain patterns)

---

## Slide 8: Key Insights from Optimization

**Discovered Trade-offs**

1. **Chain Completion vs. Latency**:
   - Optimal job alignment maximizes chain count
   - Same chain count achievable with higher E2E latency
   - Producer fan-out causes latency inflation (1 producer → multiple consumer instances)

2. **Queue Window Configuration**:
   - Queue 0 (Vision) requires larger window for 480KB camera frames
   - Fixed 2ms/2ms split empirically outperforms other ratios
   - Job offset optimization more impactful than queue pairing

3. **Compute-Network Coupling**:
   - Task phase alignment affects frame arrival timing at TSN gates
   - Missed gate windows cascade to downstream chain disruption
   - ASAP scheduling with isolated CUs enables independent stream pipelining

**Optimization Runtime**: ~10-30 minutes for exhaustive search of 117K configurations
