"""frame_log.py <logdir> <tb.json> <out.csv>   (ES1)
One line per captured frame of every flow (all directions): hyperperiod index since the run's first frame, flow,
producer job, planned arrival (us in the hyperperiod), measured arrival (us in the hyperperiod), measured - planned (us).
Frames are picked from the consumer host's capture by (sender IP, consumer port, UDP payload length) like the flow
table; the producer job = the planned arrival phase nearest to the measured one.  10-21 evening, for the per-frame view."""
import json, os, re, sys

H = 100_000
HDR = re.compile(r"^(\d+\.\d+) IP (\d+\.\d+\.\d+\.\d+)\.(\d+) > (\d+\.\d+\.\d+\.\d+)\.(\d+): UDP, length (\d+)")
d, pj, out = sys.argv[1], json.load(open(sys.argv[2])), sys.argv[3]
tasks, flows, sched, pidx = pj["tasks"], pj["flows"], pj["sched_us"], pj["participant_index"]
HOST = {"es1": "cnc", "es2": "es2", "es3": "rs"}
IP = {"cnc": "192.168.0.10", "es2": "192.168.0.12", "rs": "192.168.0.11"}
CAP = {"cnc": "cap_cnc.txt", "es2": "cap_es2.txt", "rs": "cap_rs.txt"}
ROLE = {"gate": "gate2", "veh": "sim"}


def host(t):
    return HOST[tasks[t]["cu"].split(":")[0]]


def port(t):
    return 7411 + 2 * pidx[host(t)][ROLE.get(t, t)]


sel = {}            # (consumer host, sender ip, consumer port, bytes) -> (flow, planned phases)
for name, f in flows.items():
    n = H // tasks[f["src"]]["T"]
    pp = [(sched[f"{name}.{k}@{f['route'][-1]}"] + f["length"]) % H for k in range(n)]
    sel[(host(f["dst"]), IP[host(f["src"])], port(f["dst"]), f["bytes"])] = (name, pp)
rows, t_first = [], None
for ch in ("cnc", "rs", "es2"):
    p = os.path.join(d, CAP[ch])
    if not os.path.exists(p):
        continue
    for line in open(p, errors="replace"):
        m = HDR.match(line)
        if not m:
            continue
        key = (ch, m.group(2), int(m.group(5)), int(m.group(6)))
        if key not in sel:
            continue
        t = float(m.group(1))
        name, pp = sel[key]
        ph = (t * 1e6) % H
        k = min(range(len(pp)), key=lambda i: abs((ph - pp[i] + H / 2) % H - H / 2))
        diff = (ph - pp[k] + H / 2) % H - H / 2
        rows.append((t, name, k, pp[k], ph, diff))
rows.sort()
t0 = rows[0][0] if rows else 0
with open(out, "w") as f:
    f.write("hp,time_local,flow,job,planned_us,arrival_us,diff_us\n")
    for t, name, k, pl, ph, diff in rows:
        f.write(f"{int((t - t0) // 0.1)},{t:.6f},{name},{k},{pl:.0f},{ph:.0f},{diff:.0f}\n")
print(f"{len(rows)} frames -> {out}")
