"""departure_check.py <logdir> <tb_big2.json>   (runs on ES1, where the captures are)

For every flow ES3 -> ES1 and every producer job: when the frame LEFT ES3 (cap_rs_out.txt = tcpdump on ES3 of
`udp and src host 192.168.0.11 and dst host 192.168.0.10`, added to run_tb_cap.sh on 10-21) and when it ARRIVED at
ES1 (cap_cnc.txt), each minus its planned instant (planned first-hop start / planned last-hop end) in us.  A late frame
is then either "held on the host" (it left ES3 late: host shaper / sender) or "held in the switches" (left on time,
arrived late: gate windows).  Added after run TBBIG2_15, where the veh frames of two of its four windows arrived 2.1 ms
late in every hyperperiod while the other two were on time, and the inbound-only captures could not tell where.
Frames are picked by (consumer port, UDP payload length) like the flow table; the medians are robust to the few
start-up frames sent before the schedule began.
"""
import json, os, re, sys

H = 100_000      # hyperperiod, us
HDR = re.compile(r"^(\d+\.\d+) IP (\d+\.\d+\.\d+\.\d+)\.(\d+) > (\d+\.\d+\.\d+\.\d+)\.(\d+): UDP, length (\d+)")
d, pj = sys.argv[1], json.load(open(sys.argv[2]))
tasks, flows, sched, pidx = pj["tasks"], pj["flows"], pj["sched_us"], pj["participant_index"]
ROLE = {"gate": "gate2", "veh": "sim"}


def port(task):
    return 7411 + 2 * pidx["cnc"][ROLE.get(task, task)]


sel = {}                                   # (consumer port, payload bytes) -> flow
for name, f in flows.items():
    if tasks[f["src"]]["cu"].startswith("es3") and tasks[f["dst"]]["cu"].startswith("es1"):
        sel[(port(f["dst"]), f["bytes"])] = name


def load(fn):
    out = {k: [] for k in sel}
    p = os.path.join(d, fn)
    if not os.path.exists(p):
        print("missing", fn)
        return out
    for line in open(p, errors="replace"):
        m = HDR.match(line)
        if not m or m.group(2) != "192.168.0.11" or m.group(4) != "192.168.0.10":
            continue
        key = (int(m.group(5)), int(m.group(6)))
        if key in sel:
            out[key].append(int(float(m.group(1)) * 1e6) % H)     # phase in the hyperperiod (UTC and TAI differ by 37 s = k * 100 ms)
    return out


def delta(ph, planned):
    return (ph - planned + H // 2) % H - H // 2


def med(v):
    return v[len(v) // 2] if v else 0


def p99(v):
    return v[int(.99 * len(v))] if v else 0


dep, arr = load("cap_rs_out.txt"), load("cap_cnc.txt")
print("flow          job  n(left)  left-planned med/p99 us    n(arrived)  arrived-planned med/p99 us   verdict")
for key, name in sorted(sel.items(), key=lambda kv: kv[1]):
    f = flows[name]
    n = H // tasks[f["src"]]["T"]
    ps = [sched[f"{name}.{k}@{f['route'][0]}"] % H for k in range(n)]
    pa = [(sched[f"{name}.{k}@{f['route'][-1]}"] + f["length"]) % H for k in range(n)]
    for k in range(n):
        dl = sorted(delta(ph, ps[k]) for ph in dep[key] if min(range(n), key=lambda i: abs(delta(ph, ps[i]))) == k)
        al = sorted(delta(ph, pa[k]) for ph in arr[key] if min(range(n), key=lambda i: abs(delta(ph, pa[i]))) == k)
        v = ""
        if al and med(al) > 500:
            v = ("late: held on the host (left ES3 late)" if dl and med(dl) > 500 else
                 "late: held in the switches (left ES3 on time)" if dl else "late (no departure capture)")
        print(f"{name:12s} {k:3d}  {len(dl):7d}  {med(dl):7d}/{p99(dl):<7d}             {len(al):7d}  {med(al):7d}/{p99(al):<7d}            {v}")
