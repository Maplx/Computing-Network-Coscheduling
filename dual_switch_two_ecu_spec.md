# Dual-Switch Two-ECU Scenario

This file captures a two-switch scenario specification separate from the current executable demo scenarios. The existing simulator models one logical switch, so this is a design spec for the physical topology:

ECU1 -- Switch1 -- Switch2 -- ECU2

## Topology

| Item | Value |
| --- | --- |
| End systems | ECU1, ECU2 |
| Compute units | CPU_ECU1 on ECU1, CPU_ECU2 on ECU2 |
| TSN switches | Switch1, Switch2 |
| Link bandwidth | 100 Mbps on each hop |
| Gate cycle | 20.0 ms |
| Switch1 egress to Switch2 | Queue 0: [0.0, 10.0) ms, Queue 1: [10.0, 20.0) ms |
| Switch2 egress to ECU2 | Queue 0: [0.0, 10.0) ms, Queue 1: [10.0, 20.0) ms |

## Task Table

| Task | ECU | Compute Unit | Period (ms) | WCET (ms) | Offset (ms) | Utilization |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Camera | ECU1 | CPU_ECU1 | 50.0 | 10.0 | 0.0 | 20.0% |
| Radar | ECU1 | CPU_ECU1 | 50.0 | 8.0 | 12.0 | 16.0% |
| Perception | ECU2 | CPU_ECU2 | 50.0 | 14.0 | 50.0 | 28.0% |
| Localization | ECU2 | CPU_ECU2 | 50.0 | 10.0 | 58.0 | 20.0% |
| Planning | ECU2 | CPU_ECU2 | 100.0 | 12.0 | 74.0 | 12.0% |

## Stream Table

| Stream | Producer | Consumer | Transport | Queue | Size (bytes) | Period (ms) | Path | Link Utilization |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: |
| camera_to_perception | Camera | Perception | TSN | 0 | 120000 | 50.0 | ECU1 -> Switch1 -> Switch2 -> ECU2 | 19.2% |
| perception_to_planning | Perception | Planning | Local | - | 0 | 50.0 | ECU2 local delivery | 0.0% |
| radar_to_localization | Radar | Localization | TSN | 1 | 80000 | 50.0 | ECU1 -> Switch1 -> Switch2 -> ECU2 | 12.8% |
| localization_to_planning | Localization | Planning | Local | - | 0 | 50.0 | ECU2 local delivery | 0.0% |

## Chain Table

| Chain | Ordered Tasks | Ordered Streams |
| --- | --- | --- |
| camera-perception-planning | Camera -> Perception -> Planning | camera_to_perception -> perception_to_planning |
| radar-localization-planning | Radar -> Localization -> Planning | radar_to_localization -> localization_to_planning |

## Utilization Summary

| Device | Type | Utilization | Bound |
| --- | --- | ---: | ---: |
| ECU1 | Compute | 36.0% | 80.0% |
| ECU2 | Compute | 60.0% | 80.0% |
| ECU1 TSN port | Network | 32.0% | 80.0% |
| Switch1 forwarding path | Network | 32.0% | 80.0% |
| Switch2 forwarding path | Network | 32.0% | 80.0% |
| ECU2 TSN port | Network | 32.0% | 80.0% |

## Notes

- The two cross-ECU streams are the only network flows, so every active network device on the path sees the same 32.0% load.
- Planning is shared by both chains and runs at 100 ms to keep ECU2 compute utilization comfortably below the 80% cap.
- If you want this to become an executable scenario, the simulator needs to be extended from a single-switch model to a multi-switch topology model.