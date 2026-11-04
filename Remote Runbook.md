# Remote runbook — deploy a schedule to the TSN testbed and run an experiment

Written 2026-10-14, **state re-verified 2026-10-19** for an operator (human or agent) who has
**no prior context** on this testbed. Read this top to bottom before touching anything.
Deeper references at the end.

> **Verified green on 2026-10-19:** all three hosts reachable on the TSN subnet, gPTP locked
> (offsets −56 / −77 / −28 ns), `ttdev` container running on all three, 0 stale nodes.
>
> **Switches: you MAY configure them — gate scheduling is the point of this project — but two rules.**
>
> 1. **The testbed is shared with another student.** Coordinate before changing gate lists, and
>    **dump what is there first** (`tsntool st show <port>`, `tsntool st rdocl <port>`) so his
>    configuration can be restored. Put gates back to all-open when you finish a run.
> 2. **Query switches gently — one at a time, with a pause.** Their management CPUs are weak:
>    opening ~24 SSH sessions across the eight switches in quick succession took the whole
>    management plane offline for five days (2026-10-14 → 10-19), recoverable only by a physical
>    reboot. The data plane kept forwarding throughout, so the failure is silent until you try to
>    configure something. Never loop SSH over all eight in parallel.
>
> **Current gate state (verified 2026-10-19, after the reboot): `GatesEnabled: NO`, 0 entries on
> every port checked (.1, .2, .8 — host ports and links).** The 800 µs / 11–32-entry schedule seen
> on 10-14 was runtime-only and did **not** survive the reboot. So the fabric is effectively
> ungated right now — a clean slate for gate experiments, and the other student will need to
> re-install his schedule.

---

## 0. What this testbed is, in one paragraph

Three Linux machines (**ES1, ES2, ES3**) wired to **four TTTech TSN switches**. All six share one
clock via **gPTP (802.1AS)**. On top of that we run **8 real, unmodified Autoware nodes** split
across the three machines. Each node runs in its own process, pinned to its own CPU core, and is
released by a **static schedule table** instead of by incoming data — so execution is
time-triggered. We measure (a) how precisely each node starts on its slot (**release jitter**) and
(b) how long data takes to cross the network. The research goal this feeds: **keep the network
(GCL) schedule fixed and only re-plan the compute schedule**, and measure what that costs.

---

## 1. Access (Tailscale — no UConn VPN needed)

All three machines are on the tailnet `yaphetsyyf2009@`. Installed 2026-10-14.

| host | role | Tailscale IP | tailnet name | campus / lab name |
|---|---|---|---|---|
| **ES1** | planning · gPTP grandmaster · **run everything from here** | `100.73.13.77` | `ubuntu-optiplex-7050` | OptiPlex-7050 (the lab PC with the repo) |
| **ES2** | perception | `100.82.143.113` | `62cr5k3` | 62cr5k3.engr.uconn.edu |
| **ES3** | control + vehicle model (**shared machine**) | `100.101.106.88` | `ite-319` | ite-319.engr.uconn.edu (137.99.253.167) |

Other devices on the same tailnet (not part of the testbed): `kefan`, `mapl`, `s-macbook-air`.

### Getting connected from the home machine

**Prerequisite: the machine you are running on must be on the same tailnet** (`yaphetsyyf2009@`).
If `tailscale status` does not list `ubuntu-optiplex-7050`, you are not on it — stop and tell the
user; you cannot reach the lab without it (the alternative is the UConn VPN).

```bash
# 1. is Tailscale installed and up on THIS machine?
tailscale status          # must list ubuntu-optiplex-7050 / 62cr5k3 / ite-319

#    if not installed:        curl -fsSL https://tailscale.com/install.sh | sh
#    if installed but logged out:  sudo tailscale up      → open the printed URL and approve
#    (approving needs a browser + the user's Tailscale account — ask the user, you cannot do it)

# 2. reach ES1
ping -c3 100.73.13.77

# 3. log in  (user on ES1 is `ubuntu`)
ssh ubuntu@100.73.13.77
cd /home/ubuntu/Documents/Kefan/experiments/distributed_tt
```

**Authentication — all three were tested on 2026-10-19. Tailscale gives you the *network path*
(no UConn VPN); the *login* on top of it is a separate choice.**

| method | status | good for an agent? |
|---|---|---|
| **Tailscale SSH** | **enabled** on ES1 (`RunSSH: true`), but the tailnet policy is in **`check` mode** | ⚠️ **No.** Tested from ES2: the connection stops with `Tailscale SSH requires an additional check` and a `https://login.tailscale.com/a/...` URL the user must open in a browser. Re-prompts periodically (~12 h). Fine interactively, bad unattended. |
| **SSH key** | ✅ **configured 2026-10-19** — the home machine's ed25519 key (`kefan@Mapl`) is in `/home/ubuntu/.ssh/authorized_keys` on ES1 | ✅ **Use this.** `ssh ubuntu@100.73.13.77` logs in with no password, no browser prompt, no expiry. To add another machine, append its `~/.ssh/id_ed25519.pub` to the same file. |
| password | works (`PasswordAuthentication yes`) | ⚠️ Works, but the user must hand over the password each time — never write it to a file or log. |

**To make Tailscale SSH seamless instead** (optional, user-only action): in the Tailscale admin
console → *Access Controls*, change the `ssh` rule's `"action"` from `"check"` to `"accept"` for
`autogroup:self`. After that `ssh ubuntu@100.73.13.77` just works with no key and no prompt.

**Recommended, and already in place:** the SSH key. Tailscale provides the network path (no UConn
VPN); the key handles the login. Just run `ssh ubuntu@100.73.13.77`.

Once you are on ES1, you do **not** need Tailscale again: ES1 reaches ES2/ES3 over the campus
network via `tools/es.py`, which already has their credentials.

### The one rule: work *from* ES1

The repo, all tooling, and the experiment launcher live on **ES1**. ES1 reaches ES2/ES3 over the
campus network, which works from inside the lab. So:

```bash
ssh ubuntu@100.73.13.77          # from home, over Tailscale
cd /home/ubuntu/Documents/Kefan/experiments/distributed_tt
```

Everything below assumes that working directory on ES1.

You *can* SSH straight into ES2/ES3 over Tailscale for debugging, but do **not** try to drive an
experiment from outside ES1 — the launcher orchestrates all three hosts and expects to run there.

### Credentials

`tools/es.py` already embeds the ES2/ES3 login, so you never type a password.
`test.txt` in the repo root also holds credentials in plaintext —
**never copy its contents into another file, a chat, a commit, or any external service.**

---

## 2. The hardware

### End stations

| | ES1 | ES2 | ES3 |
|---|---|---|---|
| TSN NIC / IP | enp1s0 · 192.168.0.10 | enp1s0 · 192.168.0.12 | enp1s0 · 192.168.0.11 |
| cores | 8 | 16 | 6 |
| host OS / kernel | Ubuntu 24.04 / 6.17 | Ubuntu 26.04 / 7.0 | Ubuntu 24.04 / 6.17 |
| NIC | Intel I219-LM (igb, 1 Gbps) | same | same |
| switch port | sw00 p2 | sw00 p3 | sw03 p4 |
| sudo | passwordless | passwordless | passwordless |
| note | runs your desktop session too | — | **shared with other users** (jdg24001, sfc23007; their weaviate/mongo containers run here — do not touch) |

ROS 2 **Humble** runs inside the `ttdev` Docker container on every host (container = Ubuntu 22.04),
not on the host OS. Container flags: `--net=host --cap-add=SYS_NICE --ulimit rtprio=99`.
ES1 mounts the repo at `/exp`; ES2/ES3 have a `/ws` copy of the tools, tables and map.

### Switches — 8 × TTTech DE-IP, linear chain  ⚠ re-surveyed 2026-10-14

**The testbed was rebuilt since September. There are eight switches (192.168.0.1 – .8) in a chain,
not four in a ring.** Full detail and method: `docs/testbed/topology_2026-10-14.md`.
The older `docs/testbed/topology.md` is superseded — do not plan against it.

```
ES2                                                                      ES1
 |                                                                        |
[.1] --- [.3] --- [.5] --- [.7] --- [.8] --- [.6] --- [.4] --- [.2]
                                     |
                                    ES3
```

Host attachment (from switch FDB): **ES1 → .2 p2**, **ES2 → .1 p2**, **ES3 → .8 p2**.
Ports are `p1..p5`; **p1 is the internal CPU port**. Middle switches link on p4/p5.

| flow | switches crossed |
|---|---|
| ES1 ↔ ES3 | **4** (.2 → .4 → .6 → .8) |
| ES1 ↔ ES2 | **8** (the whole chain) |
| ES2 ↔ ES3 | **5** (.1 → .3 → .5 → .7 → .8) |

Switch access is SSH as `root` with *none* authentication. Read-only helpers:
`tools/sw_read.py`, `sw_survey.py`, `sw_trace.py` — **but these only know the four old switches
(.1, .2, .4, .5) and will give incomplete answers on this fabric.** Trace across all eight.

**⚠ Gates are NOT all-open any more.** Every inter-switch port and the three host-facing ports have
`GatesEnabled: YES`, an 11–32 entry control list, and an **800 µs** cycle (`1/1250 s`). This
schedule was not installed by this project — **dump it before touching anything**
(`tsntool st show <port>`, `tsntool st rdocl <port>`) and ask the owner before overwriting.
Gate-list tooling: `tools/gcl_window.py` (DE-IP limits: cycle ≤ 16 ms, intervals multiples of 320 ns).

---

## 3. The application DAG and its periods

Base cycle **H = 100 ms**. Table syntax `H:o1,o2,...` = hyperperiod in ms, then release offsets in ms.
A node fires at `t0 + k·H + offset`, where `t0` is the next multiple of H on the shared clock —
every host computes the same `t0` independently, so no coordination messages are needed.

| host | core | node | what it does | period | slots in cycle (ms) |
|---|---|---|---|---|---|
| ES2 | 2 | MultiObjectTracker | links detections across frames, estimates object velocities | 100 ms | 5 |
| ES2 | 3 | MapBasedPrediction | predicts each object's future path using the HD map | 100 ms | 15 |
| ES2 | – | map loaders | load the HD map once; static, **no schedule** | one-shot | – |
| ES1 | 2 | ObstacleCruise | sets speed profile to follow/stop for obstacles | 100 ms | 25 |
| ES1 | 3 | VelocitySmoother | makes the speed profile drivable (accel/jerk limits) | 100 ms | 40 |
| ES1 | 4 | PlanningValidator | safety/validity check on the trajectory | 100 ms | 55 |
| ES3 | 2 | Controller (MPC + PID) | steering + acceleration to track the trajectory | **30 ms** | 5, 35, 65, 95 (`300:5,35,…,275`) |
| ES3 | 3 | VehicleCmdGate | safety gate in front of the vehicle | 100 ms | 70 |
| ES3 | 4 | SimplePlanningSimulator | vehicle model; integrates commands into motion | **25 ms** | 2, 27, 52, 77 |
| ES3 | 5 | observer | timestamps arrivals (measurement only) | continuous | – |
| ES1 | – | harness (`dag` role) | injects objects + reference route, observes | 100 ms | 0 |

Hyperperiod of the whole set = **300 ms** (lcm of 100, 30, 25).

**Same-cycle dependency chain** (verified: 0 misses):
`tracker@5 → prediction@15 →[network]→ cruise@25 → smoother@40 → validator@55 →[network]→ controller@65 → gate@70 → simulator@77`

**Cross-machine flows:**

| flow | from → to | hops | period | on-wire size | frames | NIC→NIC latency |
|---|---|---|---|---|---|---|
| predicted objects | ES2 → ES1 | **8 switches** | 100 ms | 5.8 KB | 4 (IP-fragmented) | 0.26 ms *(measured on the OLD 1-switch fabric — stale)* |
| validated trajectory | ES1 → ES3 | **4 switches** | 100 ms | 8.1 KB | 6 (IP-fragmented) | 0.23 ms *(measured on the OLD 3-switch fabric — stale)* |

Plus plant feedback (odometry / steering / acceleration) ES3 → others every 25 ms, consumed as
latest-available (job-level dependency), not a within-cycle DAG edge.

---

## 4. Running an experiment

### 4.0 Preflight — check this first, every time (2 minutes)

A broken link here looks like "the experiment ran but produced no data", which wastes far more time
than the check.

**Fastest path — run the health check on each host** (it covers IP, link, gPTP + offset, tag service,
container, stale nodes, and peer reachability):

```bash
bash tools/health_check.sh                                   # on ES1
for ip in 62cr5k3.engr.uconn.edu 137.99.253.167; do
  ES_HOST=$ip python3 tools/es.py --put tools/health_check.sh /home/pwh24004/health_check.sh
  ES_HOST=$ip python3 tools/es.py 'bash /home/pwh24004/health_check.sh'
done
```

Want: IP present, `ptp4l`/`phc2sys` both `active`, offset in **hundreds of ns**, `container: 1`,
`live tt_load: 0`, both peers `OK`.

**If `container: 0`** — the `ttdev` container is stopped. Its restart policy is `no`, so **it does
not come back after a host reboot**. This bit us on 2026-10-19 (ES2 had been down since its 09-30
reboot). Fix:

```bash
ES_HOST=<host> python3 tools/es.py 'docker start ttdev'
```

The manual equivalents, if you want them individually:

```bash
# (a) all three TSN addresses must answer
ping -c2 -W2 192.168.0.11 && ping -c2 -W2 192.168.0.12 && ip -4 addr show enp1s0 | grep inet

# (b) the clock must be disciplined on all three
systemctl is-active tsn-ptp4l tsn-phc2sys
for ip in 62cr5k3.engr.uconn.edu 137.99.253.167; do
  ES_HOST=$ip python3 tools/es.py 'systemctl is-active tsn-ptp4l tsn-phc2sys; journalctl -u tsn-phc2sys -n 1 --no-pager -o cat'
done
```

Expect: both pings succeed, every service `active`, and phc2sys offsets in the **hundreds of
nanoseconds**. If an offset is in milliseconds the clock is not locked — wait or restart the service.

**If ES2 does not answer on 192.168.0.12** its NetworkManager profile has reverted. Check and fix:

```bash
ES_HOST=62cr5k3.engr.uconn.edu python3 tools/es.py 'ip -4 addr show enp1s0 | grep inet'
# if it shows 10.42.0.1 (or nothing), restore the static TSN address:
ES_HOST=62cr5k3.engr.uconn.edu python3 tools/es.py \
  'sudo -n nmcli connection modify "Wired connection 1" ipv4.method manual ipv4.addresses 192.168.0.12/24 ipv4.gateway "" && sudo -n nmcli connection up "Wired connection 1"'
```

(Quoting through `es.py` is fragile — if that line misbehaves, put it in a script and `--put` it,
per §5.1. Note the profile name contains spaces.)

Observed 2026-10-14: ES2 had booted on 2026-09-30 with `ipv4.method=shared`, so enp1s0 held
10.42.0.1 and nothing could reach it over TSN — while gPTP still reported `active`, because gPTP is
layer 2 and does not need the IP. **A healthy PTP status does not prove the data path works.**

### 4.1 Define the schedule

Tables live in `tables/*.csv`. Current reference: **`tables/dag8_obs.csv`**.
Columns: `host,role,table,jld_offset,extra`.

```csv
host,role,table,jld_offset,extra
es2,maps,-,,MAP=/ws/map
es2,track,100:5,,"RT=""chrt -f 80 taskset -c 2"""
es2,pred,100:15,,"RT=""chrt -f 80 taskset -c 3"""
cnc,cruise,100:25,,"RT=""chrt -f 80 taskset -c 2"""
cnc,vs,100:40,,"VS_IN=/tt/traj_cruise RT=""chrt -f 80 taskset -c 3"""
cnc,pv,100:55,,"RT=""chrt -f 80 taskset -c 4"""
rs,ctrl,"300:5,35,65,95,125,155,185,215,245,275",,"RT=""chrt -f 80 taskset -c 2"""
rs,gate2,100:70,,"RT=""chrt -f 80 taskset -c 3"""
rs,sim,"100:2,27,52,77",,"RT=""chrt -f 80 taskset -c 4"""
rs,obs,-,,"RT=""chrt -f 80 taskset -c 5"""
cnc,dag,-,,DAG_ROUTE=/exp/distributed_tt/map/route_real.csv
```

Notes: host keys are **`cnc` (=ES1), `es2`, `rs` (=ES3)** — legacy names, don't rename them.
The `RT=` value must stay quoted so it survives as one token.
To change the schedule, edit the `table` column. To change which core, edit `taskset -c N`.

### 4.2 Push the table to ES2 and ES3

**This is the #1 thing people get wrong.** `run_dag_exp.sh` reads the table from `/ws/tables/` on the
remote hosts — editing it only on ES1 silently runs the *old* schedule there. Set `ES_HOST`
explicitly per host (a loop without it sends both copies to the same machine):

```bash
T=dag8_obs
for ip in 62cr5k3.engr.uconn.edu 137.99.253.167; do
  ES_HOST=$ip python3 tools/es.py --put tables/$T.csv /home/pwh24004/$T.csv
  ES_HOST=$ip python3 tools/es.py "docker cp /home/pwh24004/$T.csv ttdev:/ws/tables/$T.csv"
done
```

### 4.3 Clear stale processes

Old `tt_load` / `dag_driver` from a previous run will corrupt results. Zombies (state `Z`) are
harmless and can be ignored; only *live* ones matter.

```bash
docker exec ttdev bash -c 'pkill -9 -x tt_load; pkill -9 -x dag_driver; true'
for ip in 62cr5k3.engr.uconn.edu 137.99.253.167; do
  ES_HOST=$ip python3 tools/es.py "docker exec ttdev bash -c 'pkill -9 -x tt_load; pkill -9 -x dag_driver; true'"
  ES_HOST=$ip python3 tools/es.py "docker exec ttdev bash -c 'ps -o stat= -C tt_load | grep -vc Z'"   # want 0
done
```

### 4.4 Apply the real-time setup — **mandatory, and it expires**

Without step (c) the release jitter is ~640 µs instead of ~7 µs. This was the single biggest
finding of the project. All three are **run-time only** — they do not survive a reboot, and the
C-state holder exits after its timeout, so **start it immediately before the run and give it a
duration longer than the run**.

```bash
# (a) core isolation: move IRQs and other tasks off the reserved cores (2–4)
sudo -n bash tools/isolate_cores.sh 0,1,5,6,7                       # ES1 (8 cores)
ES_HOST=62cr5k3.engr.uconn.edu python3 tools/es.py --put tools/isolate_cores.sh /home/pwh24004/isolate_cores.sh
ES_HOST=62cr5k3.engr.uconn.edu python3 tools/es.py "sudo -n bash /home/pwh24004/isolate_cores.sh 0,1,4,5,6,7,8,9,10,11,12,13,14,15"
ES_HOST=137.99.253.167 python3 tools/es.py --put tools/isolate_cores.sh /home/pwh24004/isolate_cores.sh
ES_HOST=137.99.253.167 python3 tools/es.py "sudo -n bash /home/pwh24004/isolate_cores.sh 0,1,5"      # ES3 (6 cores)

# (b) optional: full kernel preemption (tested, made no measurable difference)
echo full | sudo -n tee /sys/kernel/debug/sched/preempt

# (c) THE IMPORTANT ONE: cap deep C-state exit latency + performance governor, for 220 s
sudo -n bash -c 'nohup python3 /home/ubuntu/Documents/Kefan/experiments/distributed_tt/tools/pm_latency.py 220 >/dev/null 2>&1 &'
for ip in 62cr5k3.engr.uconn.edu 137.99.253.167; do
  ES_HOST=$ip python3 tools/es.py --put tools/pm_latency.py /home/pwh24004/pm_latency.py
  ES_HOST=$ip python3 tools/es.py "sudo -n bash -c 'nohup python3 /home/pwh24004/pm_latency.py 220 >/dev/null 2>&1 &'"
done
```

*Why (c) matters:* each node runs ~1 ms then idles ~99 ms, so its reserved core drops into deep
sleep (C6) and takes hundreds of µs to wake. Capping `/dev/cpu_dma_latency` to 0 keeps cores in
shallow idle. Symptom if you forget: median jitter ~100 µs but p99 ~640 µs, *identical on every
node of the same host*.

### 4.5 Run

```bash
bash tools/run_dag_exp.sh dag8_obs MYTAG 60
```

Arguments: table basename, output tag, run seconds. It starts ES2/ES3 rows detached, runs the ES1
rows plus the harness in the foreground, then collects every log into `logs/dag/MYTAG/`
(ES2 under `es2/`, ES3 under `rs/`). Takes roughly `run_s + 30` seconds.

**Timing caveat:** the harness starts 15 s after the nodes and runs for `run_s`, while the ES1
nodes stop at `run_s + 10` — so the harness outlives them by ~5 s. Trim the first and last ~40
cycles when analysing, or the tail looks like dropped data when it is just shutdown.

### 4.6 Analyse

```bash
python3 tools/analyze_dag.py logs/dag/MYTAG
```

Per node: execution time and release jitter (mean / p99 / max, in µs). For percentiles with
warm-up and teardown trimmed, see the inline analysis in `RESULTS_crossmachine.md`.

Each node's CSV (`<role>_<host>.csv`) has one row per release:
`hyper_idx, release_idx, planned_ns, start_ns, end_ns, late_us, exec_us`.
**Release jitter = `start_ns − planned_ns`** on that node's own PTP-disciplined clock.
The observer CSV (`dag_cnc_arrivals.csv`, `rs/obs_rs.csv`) records every message arrival with its
cycle id — use it to confirm each stage produced output every cycle.

### What a healthy run looks like

- release jitter: **median 3–5 µs, p99 4–7 µs** on all 8 nodes
- execution: 0.1–1.5 ms mean (VelocitySmoother is the heaviest, p99 ≈ 3.7 ms)
- **0 data misses** — every stage publishes every cycle
- cross-machine arrivals land at ≈ 25.4 / 41.1 / 55.3 ms in the cycle

If jitter is hundreds of µs → you forgot §4.4(c). If a stage is missing cycles → check the table
actually reached `/ws/tables` on that host (§4.2).

---

## 5. Gotchas that will cost you an hour

1. **`es.py` quoting.** Commands pass through several shells. Nested quotes and `$VAR` get eaten —
   you will see `no URL specified`, `missing operand`, or a literal `$VAR`. **Fix:** write a small
   script, `--put` it, and run `bash /home/pwh24004/x.sh`. Avoid `$` and nested quotes inline.
2. **Always set `ES_HOST` explicitly** in loops over hosts, or both copies land on one machine.
3. **The RT setup expires** (§4.4) — re-apply before every run.
4. **ES1 is also the desktop.** Browser/compiler activity lands on cores 2–4 unless isolated.
5. **ES3 is shared.** Don't kill processes you don't recognise; leave weaviate/mongo alone.
6. **Never overwrite result CSVs.** New experiment → new filename. Raw data is append-only.
7. **All figure and table text must be English**, even though discussion is in Chinese.
8. **Switch gate-list changes are runtime-only** and lost on switch reboot; restore all-open when done.

---

## 6. What is persistent vs per-run

| | state |
|---|---|
| **Persistent (survives reboot)** | gPTP services (`tsn-ptp4l`, `tsn-phc2sys`) on all three; `tsn-tag.service` (VLAN 1 / PCP 6 tagging incl. ARP); `ttdev` container; Tailscale; ES3's TSN IP |
| **Runtime only (re-apply each run)** | core isolation; C-state cap; `preempt=full`; switch gate windows |
| **Known fragile** | **ES2's TSN IP is NOT reliably persistent** — its NetworkManager profile has been seen reset to `ipv4.method=shared` (interface ends up on 10.42.0.1 and the whole TSN data path dies). Always run the preflight in §4.0. |

Verify the clock before trusting any timing result:

```bash
systemctl is-active tsn-ptp4l tsn-phc2sys        # expect active active
journalctl -u tsn-phc2sys -n 1 --no-pager -o cat  # offset should be in the hundreds of ns
```

---

## 7. Measurement techniques already validated

- **Release jitter** — from each node's own release log (`start − planned`), PTP clock.
- **Network latency, NIC→NIC** — `tcpdump` on sender *and* receiver simultaneously, match the same
  datagram by IP id, take first-frame-out → last-frame-in. Excludes all DDS software.
- **Switch cost in isolation** — compare the 1-switch and 3-switch paths; host overhead cancels in
  the difference → ≈ 1.5 µs/hop.
- **DDS software vs payload** — `ddsperf ping`/`pong` size sweep → ≈ 22 µs fixed software cost plus
  a payload-dependent part. *Synthetic benchmark, not real nodes — label it as such.*
- **Do not** use "producer release-log `end`" as a send timestamp: measurements showed 100 % of
  messages were already on the wire before the callback returned, so it understates latency.

---

## 8. Reference documents

| file | what's in it |
|---|---|
| `experiments/distributed_tt/TESTBED_PROTOCOL.md` | onboarding a new machine or node, phase by phase |
| `experiments/distributed_tt/RESULTS_crossmachine.md` | every experiment and result, chronological |
| `docs/testbed/topology.md` | verified port-by-port topology and how it was traced |
| `experiments/ptp/README.md` | gPTP setup and the autostart units |
| `docs/meeting_notes/slides_2026-09-15/` | figures + the scripts that generate them |
| `CLAUDE.md` | scope rules — **writes are confined to this folder**; read it first |

---

## 9. The next experiment (what this is all for)

The research claim is the **fixed-GCL deployment model**: the network schedule is configured once
and left alone, and only the compute schedule is re-planned for new workloads. The experiment that
demonstrates the trade-off (already run once at smaller scale, see `RESULTS_crossmachine.md`
milestone 5):

- **E0/E1** — gate window aligned with the compute slot → no penalty (~0.4 ms).
- **E2** — move the compute slot by 5 ms, **leave the gate window fixed** → the packet waits for the
  next window: **+4.7 ms**. *This is the cost of the fixed-GCL model.*
- **E3** — re-phase the gate window to match → penalty disappears (~0.3 ms).

Tool: `tools/gcl_window.py window <cycle_us> <open_us> <width_us> <sw_ip>:<port> ...`, with windows
installed on every egress port of the path. Restore with `gcl_window.py allopen ...` afterwards.
