"""Host-side time-aware shaping from a tb_jld schedule: one taprio qdisc per host whose per-class windows are the
first-hop send windows of the schedule (software gate control on CLOCK_TAI).  This realises the ECU -> switch hop of
the schedule on the testbed.

    class 7 (queue 7 flows) -> skb priority 7 -> taprio tc0 -> NIC queue 0 (etf offload)
    class 6 (queue 6 flows) -> skb priority 3 -> taprio tc1 -> NIC queue 1 (etf offload)
    everything else         -> skb priority 0 -> taprio tc2 -> NIC queues 2-3, always open
(skb priorities are set by the tc flower rules of make_cfg.py; the VLAN PCP for the switches is set there as well.)

Window of frame k of flow f on its host: [s, s + length + LATE] with s = the schedule's first-hop instant.  A frame
published before s waits in its class queue and leaves when the gate opens at s (hrtimer precision, tens of us with
the C-state cap of the runs); the schedule has s >= finish + DDS_TX (300 us), so a job that finishes within its WCET
sends at s.  LATE covers a late finish; a frame that misses its window waits for the next window of its class
(visible as a late arrival).  The txtime-assist mode with the etf launch-time offload (first attempt, 10-19) was
dropped: every packet gets a launch time there, the I210 reset by the offload toggle and the etf expiry drops
(hrtimer wake-up > delta on an idle core) broke ptp4l on the grandmaster.

usage: python make_host_tas.py [tb_big_jld.json]      -> host_tas_<host>.sh  (run as root: on | off | show)
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from testbed_pipeline import HOST

H = 100000                 # us, hyperperiod = taprio cycle
BIG3_BIG = {"dec_top", "dec_left", "dec_right", "cbs_top", "cbm_top", "dc_top", "rof_top", "cbs_left", "cbm_left", "dc_left", "rof_left",
            "cbs_right", "cbm_right", "dc_right", "rof_right", "concat", "loc_crop", "loc_vox", "loc_rand", "obs_crop", "ground", "occ_raw",
            "occ_obs", "occ_grid", "occ_out", "det_vox", "det_cmap", "cluster", "valid", "shape", "dofr", "ndt"}   # = make_cfg.BIG3_BIG
LATE = 200                 # us after the planned end of the frame on the host link (= the switch windows' late margin)
CLASS_TC = {"7": 0, "6": 1}
OPEN_ALWAYS = 1 << 2       # tc2

here = os.path.dirname(os.path.abspath(__file__))
src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "tb_big_jld.json")
here = os.environ.get("TB_OUT", here)        # output dir (BIG2 artefacts go to big2/out/, the 14-task ones stay here)
os.makedirs(here, exist_ok=True)
pj = json.load(open(src))
tasks, flows, sched = pj["tasks"], pj["flows"], pj["sched_us"]


def merged(ws):
    out = []
    for a, b in sorted(ws):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def fold(a, b):
    a_m, b_m = a % H, a % H + (b - a)
    return [[a_m, b_m]] if b_m <= H else [[a_m, H], [0, b_m - H]]


def windows(host):
    byq = {"7": [], "6": []}
    for key, t in sched.items():
        if "@" not in key:
            continue
        fk, link = key.split("@")
        es = link.split(">")[0]
        if not es.startswith("es") or HOST[es] != host:
            continue
        f = flows[fk.split(".")[0]]
        if os.environ.get("BIG3") and f["src"] in BIG3_BIG and os.environ.get("CLASSIFY_FRAGMENTED", "1") != "1":
            continue        # BIG3: point clouds unclassified (class 5) only with CLASSIFY_FRAGMENTED=0, see make_cfg.py
        byq[str(f["queue"])].extend(fold(t, t + f["length"] + LATE))
    return {q: merged(ws) for q, ws in byq.items()}


def entries(byq):
    """taprio sched-entries over one cycle: the gate mask changes at every window edge."""
    edges = {0, H}
    for q, ws in byq.items():
        for a, b in ws:
            edges.update((a, b))
    edges = sorted(edges)
    out = []
    for a, b in zip(edges, edges[1:]):
        mask = OPEN_ALWAYS
        for q, ws in byq.items():
            if not ws:                              # a class without flows on this host: leave it open
                mask |= 1 << CLASS_TC[q]
            elif any(x <= a and b <= y for x, y in ws):
                mask |= 1 << CLASS_TC[q]
        if out and out[-1][0] == mask:
            out[-1][1] += b - a
        else:
            out.append([mask, b - a])
    out = compact(out)
    assert sum(d for _, d in out) == H
    return out


# 10-26 (BIG3 plan 8, deploy big3h): ES2's list had 31 entries -- `tc` packs them into one netlink attribute of at most
# 1024 bytes ("addattr_l ERROR: message exceeded bound of 1024"), the truncated list was rejected as "Invalid interval
# for schedule entry", and ES2 was left without shaper (and without PTP: the script exits before restarting it).
# Overlapping windows of the two classes also cut 6-9 us slivers.  compact(): merge every entry shorter than MIN_US and,
# while there are more than MAX_ENTRIES, the shortest entry, into its shorter neighbour with the UNION of the open gates
# -- a gate only opens longer, never shorter, so no scheduled frame is held back.
MIN_US, MAX_ENTRIES = 50, 20


def compact(out):
    out = [list(e) for e in out]
    while len(out) > 1:
        i = min(range(len(out)), key=lambda k: out[k][1])
        if out[i][1] >= MIN_US and len(out) <= MAX_ENTRIES:
            break
        j = 1 if i == 0 else (i - 1 if i == len(out) - 1 or out[i - 1][1] <= out[i + 1][1] else i + 1)
        a, b = min(i, j), max(i, j)
        out[a] = [out[a][0] | out[b][0], out[a][1] + out[b][1]]
        del out[b]
        k = 0
        while k < len(out) - 1:                       # neighbours with the same gates become one entry
            if out[k][0] == out[k + 1][0]:
                out[k][1] += out[k + 1][1]; del out[k + 1]
            else:
                k += 1
    return out


SCRIPT = """#!/bin/bash
# host_tas_{host}.sh on|off|show   (root)   generated by make_host_tas.py from {src}
# on:   taprio (software gates, cycle 100 ms, base time = a TAI second boundary = a hyperperiod start of the tt_load
#       nodes) with the first-hop windows of the schedule per class: class 7 -> tc0 (queue 0), class 6 -> tc1
#       (queue 1), everything else -> tc2 (queues 2-3, always open).
# off:  back to the original mqprio + etf of tsn-gptp (launchtime on).
# Removing / re-adding the etf offload resets the NIC and its PTP clock, so PTP is stopped around the change and
# restarted exactly as tsn-gptp launchtime does.  Do the grandmaster (ES1) first.
#   class 7 windows: {w7}
#   class 6 windows: {w6}
set -u
. /etc/linuxptp/tsn-gptp.env
restart_ptp() {{
  for w in $(seq 30); do [ "$(cat /sys/class/net/$IF/carrier 2>/dev/null)" = 1 ] && break; sleep 1; done
  sleep 2
  t0=$(date +%s)
  systemctl start tsn-ptp4l
  for w in $(seq 90); do
    journalctl -u tsn-ptp4l --since "@$t0" -o cat --no-pager | grep -qE 'grand master role|rms +[0-9]{{1,3}} max' && break
    sleep 1
  done
  systemctl start tsn-phc2sys
}}
case ${{1:-}} in
  on)
    systemctl stop tsn-phc2sys tsn-ptp4l
    tc qdisc del dev $IF root 2>/dev/null
    # removing the etf offload resets the NIC; taprio reads the link speed when it is added (an unknown speed
    # makes every interval 'invalid'), so wait for the link to be back at 1 Gb/s first
    for w in $(seq 30); do [ "$(cat /sys/class/net/$IF/carrier 2>/dev/null)" = 1 ] && [ "$(cat /sys/class/net/$IF/speed 2>/dev/null)" = 1000 ] && break; sleep 1; done; sleep 1
    BASE=$(( $(date +%s) * 1000000000 + 37000000000 ))
    tc qdisc add dev $IF parent root handle 100 taprio num_tc 3 map 2 2 2 1 2 2 2 0 2 2 2 2 2 2 2 2 queues 1@0 1@1 2@2 \
      base-time $BASE cycle-time {H}000 \
      {entries} \
      clockid CLOCK_TAI || exit 1
    # 10-25 (BIG3 plan section 7, step A): the always-open class (tc2 = taprio children 100:3, 100:4) gets a 4096-frame
    # queue instead of txqueuelen's 1000: with the lean egress filter list a 3-MB cloud (2156 frames) reaches the qdisc
    # in ~4 ms while the wire needs 26.5 ms, and a 1000-frame child dropped 421 frames in 20 test bursts on ES3.
    for q in 3 4; do tc qdisc replace dev $IF parent 100:$q pfifo limit 4096 || exit 1; done
    # 10-26 (plan section 8): the point clouds are shaped now -- a whole cloud (3 MB = 2156 frames) waits in the class-6
    # child until its window opens -> the gated children 100:1 (class 7) / 100:2 (class 6) get 8192 frames as well
    for q in 1 2; do tc qdisc replace dev $IF parent 100:$q pfifo limit 8192 || exit 1; done
    restart_ptp
    tc qdisc show dev $IF | grep -E 'taprio|etf' | cut -c1-120 ;;
  off)
    /usr/local/sbin/tsn-gptp launchtime on ;;
  show)
    tc -s qdisc show dev $IF | grep -A3 -E 'taprio|etf' | cut -c1-160 ;;
  *) echo "usage: $0 on|off|show"; exit 1 ;;
esac
"""

for host in ("cnc", "es2", "rs"):
    byq = windows(host)
    ent = entries(byq)
    for q, ws in byq.items():
        print(f"{host} class {q}: {len(ws):2d} windows, open {sum(b - a for a, b in ws) / H * 100:5.1f}%  {ws}")
    print(f"{host}: {len(ent)} sched-entries")
    txt = SCRIPT.format(host=host, src=os.path.basename(src), w7=byq["7"], w6=byq["6"], H=H,
                        entries=" ".join(f"sched-entry S {m:02x} {d}000" for m, d in ent))
    open(os.path.join(here, f"host_tas_{host}.sh"), "w", newline="\n").write(txt)
print("wrote host_tas_{cnc,es2,rs}.sh")
