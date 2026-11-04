"""inrun_probe.py <logdir>   (ES1): the switches' class-7 gate map during the run from the bypass probes (inrun_probe.sh v2:
PCP-7 108-B UDP to ES1:7999 at every phase of the 10-ms gate cycle).  Per 10-s bin and per 0.5-ms phase bin: median
delay departure (ES3 capture) -> arrival (ES1 capture) in us.  Open gate = ~30 us; closed = time to the next opening.
Installed GCL (class 7, every port of the ES3->ES1 path): open 0.60-4.01 and 5.60-7.03 ms.  10-21 evening."""
import os, re, sys, time

HDR = re.compile(r"^(\d+\.\d+) IP (\d+\.\d+\.\d+\.\d+)\.(\d+) > (\d+\.\d+\.\d+\.\d+)\.(\d+): UDP, length (\d+)")
d = sys.argv[1]


def load(fn):
    out = []
    p = os.path.join(d, fn)
    if not os.path.exists(p):
        print("missing", fn)
        return out
    for line in open(p, errors="replace"):
        m = HDR.match(line)
        if m and m.group(2) == "192.168.0.11" and m.group(4) == "192.168.0.10" and m.group(5) == "7999" and m.group(6) == "108":
            out.append(float(m.group(1)))
    return out


dep, arr = load("cap_rs_out.txt"), load("cap_cnc.txt")
print(f"probe departures {len(dep)}  arrivals {len(arr)}")
if not dep or not arr:
    sys.exit(0)
j, bins = 0, {}
for t in dep:
    while j < len(arr) and arr[j] < t - 0.0005:
        j += 1
    if j < len(arr) and arr[j] - t < 0.05:
        ph = (t * 1e3) % 10
        bins.setdefault(int((t - dep[0]) // 10), {}).setdefault(int(ph * 2), []).append((arr[j] - t) * 1e6)
        j += 1
hdr = "bin (local)  " + " ".join(f"{k / 2:4.1f}" for k in range(20))
print(hdr)
for b in sorted(bins):
    cells = []
    for k in range(20):
        v = sorted(bins[b].get(k, []))
        cells.append(f"{v[len(v) // 2]:4.0f}" if v else "   -")
    print(f"  {time.strftime('%H:%M:%S', time.localtime(dep[0] + b * 10))}   " + " ".join(cells))
print("(delay in us per phase bin of the 10-ms cycle; aligned gates: ~30 at 0.5-4.0 and 5.5-7.0, up to ~1600 elsewhere)")
