"""Class-6 / class-7 gate windows for the DE-IP switches from a tb_jld schedule (testbed_out/tb_big_jld.json).

Rule ("wide" windows, 2026-10-19): a producer job publishes somewhere between its planned start and its
planned finish (= start + WCET), and the hosts do not shape their egress, so the window of a frame at
every switch port must cover the whole interval in which the frame can appear there:
    [t_hop - (WCET(src) + EARLY), t_hop + length + LATE]      t_hop = planned hop instant of the schedule
The DE-IP class queue holds only 31 frames; a frame that reaches a port while its class is closed waits
there, so the windows must be wide enough that no frame has to wait (measured 2026-10-19: with the
narrow windows [t-400, t+len+200] the queues overflowed, Q DROP = tx_errors on the switch).
Windows that cross the cycle boundary are split.  One window list per traffic class (= the flow's queue,
6 or 7); output format = that of gcl_sched.py: ports[port] = {"6": [[a,b],...], "7": [[a,b],...]}.

With host-side shaping (make_host_tas.py, 2026-10-19) a frame cannot leave its host before its planned first-hop
instant, so the WCET term is not needed: --hostshaped uses [t_hop - EARLY, t_hop + length + LATE].

Measured 2026-10-19 (host shaping on, probes with PCP 7 sent at controlled phases): the switches' effective gate
phase wanders by several hundred us over minutes relative to the hosts' clocks (deptp reports ns offsets), so the
windows need a margin of about 1 ms on both sides; frames held at a shifted gate arrive late but are not lost.
--early=/--late= override the margins (us).

usage: python make_gcl.py [tb_jld.json] [out.json] [--cycle=5000] [--shift=0] [--hostshaped] [--early=150] [--late=200]
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from testbed_pipeline import make_instance

CYCLE = 5000      # us, divides H = 100 ms; DE-IP cycle max 16 ms
EARLY = 150       # us before the producer's planned START (release jitter + DDS_TX uncertainty)
LATE = 200        # us after the planned end of the frame at that port
CLASSES = ("6", "7")
# 10-26: egress ports of the links the switches REALLY use (testbed_pipeline routes; measured with big3/path_probe.py).
# The 17-port map of the assumed chain (s1>s3 .1:sw0p4, s3>s5 .3:sw0p4, s5>s7 .5:sw0p5, s7>s8 .7:sw0p5, s8>s6 .8:sw0p4,
# s6>s4 .6:sw0p5, s4>s2 .4:sw0p4, s2>s4 .2:sw0p4, s4>s6 .4:sw0p5, s6>s8 .6:sw0p4, s8>s7 .8:sw0p5, s7>s5 .7:sw0p4,
# s5>s3 .5:sw0p4, s3>s1 .3:sw0p5) is gone: deployments made before 10-26 (gcl.json carries its own link_to_port) still
# restore correctly, because disable_gates.py reads the ports from the json.
LINK_TO_PORT = {'s1>s2': '192.168.0.1:sw0p5', 's2>s1': '192.168.0.2:sw0p5',
                's1>s5': '192.168.0.1:sw0p4', 's5>s1': '192.168.0.5:sw0p4',
                's5>s6': '192.168.0.5:sw0p2', 's6>s5': '192.168.0.6:sw0p2',
                's6>s8': '192.168.0.6:sw0p4', 's8>s6': '192.168.0.8:sw0p4',
                's1>es2': '192.168.0.1:sw0p2', 's2>es1': '192.168.0.2:sw0p2', 's8>es3': '192.168.0.8:sw0p2'}


def _merged(ws):
    ws = sorted(ws)
    out = []
    for a, b in ws:
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _fold(a, b, cycle):
    """[a, b] (absolute us, b - a < cycle) folded into [0, cycle); split at the boundary."""
    a_m, b_m = a % cycle, a % cycle + (b - a)
    return [[a_m, b_m]] if b_m <= cycle else [[a_m, cycle], [0, b_m - cycle]]


def windows(sched_us, inst, cycle=CYCLE, early=EARLY, late=LATE, wcet=True):
    ports = {}
    for key, t in sched_us.items():
        if '@' not in key:
            continue
        fk, link = key.split('@')
        if link not in LINK_TO_PORT:        # host egress links: no gate on the hosts
            continue
        f = inst.flows[fk.split('.')[0]]
        q = str(getattr(f, "queue", 6))
        a = t - ((inst.tasks[f.src].C if wcet else 0) + early)
        b = t + f.length + late
        if b - a >= cycle:      # BIG3: a multi-frame message longer than the gate cycle -> that class stays open on the port
            ports.setdefault(LINK_TO_PORT[link], {c: [] for c in CLASSES})[q].append([0, cycle])
            continue
        ports.setdefault(LINK_TO_PORT[link], {c: [] for c in CLASSES})[q].extend(_fold(a, b, cycle))
    return {p: {c: _merged(ws) for c, ws in byq.items()} for p, byq in ports.items()}


def shifted(ports, shift, cycle=CYCLE):
    """the same windows displaced by `shift` us inside the cycle (control experiment)."""
    out = {}
    for p, byq in ports.items():
        out[p] = {}
        for c, ws in byq.items():
            new = []
            for a, b in ws:
                new.extend(_fold(a + shift, b + shift, cycle))
            out[p][c] = _merged(new)
    return out


def report(ports, cycle=CYCLE):
    for p, byq in sorted(ports.items()):
        parts = []
        for c in CLASSES:
            ws = byq.get(c, [])
            open_us = sum(b - a for a, b in ws)
            gaps = [ws[i + 1][0] - ws[i][1] for i in range(len(ws) - 1)]
            if ws:
                wrap = (cycle - ws[-1][1]) + ws[0][0]
                if wrap > 0:
                    gaps.append(wrap)
            parts.append(f"c{c}: open {open_us / cycle * 100:5.1f}% closed<= {max(gaps) if gaps else (cycle if not ws else 0):5d} us {ws}")
        print(f"{p:22s} " + "  |  ".join(parts))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    shift = next((int(a.split("=")[1]) for a in sys.argv[1:] if a.startswith("--shift=")), 0)
    cycle = next((int(a.split("=")[1]) for a in sys.argv[1:] if a.startswith("--cycle=")), CYCLE)
    hostshaped = "--hostshaped" in sys.argv
    early = next((int(a.split("=")[1]) for a in sys.argv[1:] if a.startswith("--early=")), EARLY)
    late = next((int(a.split("=")[1]) for a in sys.argv[1:] if a.startswith("--late=")), LATE)
    assert cycle <= 16000 and 100000 % cycle == 0, cycle
    here = os.path.dirname(os.path.abspath(__file__))
    src = args[0] if args else os.path.join(here, "tb_jld.json")
    dst = args[1] if len(args) > 1 else os.path.join(here, f"gcl_tb_jld_wide{'_shift%d' % shift if shift else ''}.json")
    pj = json.load(open(src))
    if "tasks" in pj and "flows" in pj:          # the JSON carries its own instance (testbed_pipeline >= 2026-10-19)
        from types import SimpleNamespace as NS
        inst = NS(tasks={n: NS(**v) for n, v in pj["tasks"].items()}, flows={n: NS(**v) for n, v in pj["flows"].items()})
    else:
        inst = make_instance()
    ports = windows(pj["sched_us"], inst, cycle=cycle, early=early, late=late, wcet=not hostshaped)
    if shift:
        ports = shifted(ports, shift, cycle=cycle)
    report(ports, cycle=cycle)
    json.dump({"cycle_us": cycle, "table": os.path.basename(src).replace(".json", ""),
               "rule": f"[t_hop-{'' if hostshaped else '(WCET_src+'}{early}{'' if hostshaped else ')'}, t_hop+len+{late}] per class (flow queue)",
               "hostshaped": hostshaped,
               "early_us": early, "late_us": late, "shift_us": shift, "ports": ports, "link_to_port": LINK_TO_PORT},
              open(dst, "w"), indent=1)
    print("wrote", dst, len(ports), "ports")
