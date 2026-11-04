"""delay_series.py <logdir> <consumer port> <payload bytes> [bin_s]   (ES1)
Network delay of one ES3 -> ES1 flow over the run: every frame's arrival at ES1 (cap_cnc.txt) minus its departure
from ES3 (cap_rs_out.txt), per 10-s bin and per veh job (departure phase quarter of the 100-ms hyperperiod), in us.
Shows WHEN the switches started holding frames (from the first frame, or at some instant of the run).  10-21."""
import os, re, sys, time

HDR = re.compile(r"^(\d+\.\d+) IP (\d+\.\d+\.\d+\.\d+)\.(\d+) > (\d+\.\d+\.\d+\.\d+)\.(\d+): UDP, length (\d+)")
d, port, length = sys.argv[1], sys.argv[2], sys.argv[3]
binw = float(sys.argv[4]) if len(sys.argv) > 4 else 10.0


def load(fn):
    out = []
    for line in open(os.path.join(d, fn), errors="replace"):
        m = HDR.match(line)
        if m and m.group(2) == "192.168.0.11" and m.group(4) == "192.168.0.10" and m.group(5) == port and m.group(6) == length:
            out.append(float(m.group(1)))
    return out


dep, arr = load("cap_rs_out.txt"), load("cap_cnc.txt")
print(f"departures {len(dep)}  arrivals {len(arr)}")
j = 0
bins = {}
for t in dep:
    while j < len(arr) and arr[j] < t - 0.0005:
        j += 1
    if j < len(arr) and arr[j] - t < 0.02:
        b = int((t - dep[0]) // binw)
        q = int((t * 1e6) % 100000) // 25000          # veh job 0..3 by the departure's quarter of the hyperperiod
        bins.setdefault(b, {}).setdefault(q, []).append((arr[j] - t) * 1e6)
print("bin start (s after first frame, local clock)   per veh job: n / median delay us")
for b in sorted(bins):
    t = dep[0] + b * binw
    cells = []
    for q in range(4):
        v = sorted(bins[b].get(q, []))
        cells.append(f"j{q}: {len(v):3d}/{int(v[len(v)//2]) if v else 0:5d}")
    print(f"  +{b * binw:5.0f} s  {time.strftime('%H:%M:%S', time.localtime(t))}   " + "   ".join(cells))
