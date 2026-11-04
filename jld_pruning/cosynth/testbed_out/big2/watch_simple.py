"""watch_simple.py [secs]   (local; 10-22, the user's design)
Pure gate-shift watch with NO other traffic: a simple gate list on all 8 ports (class 7 open 0-5 ms, class 6 open 5-10 ms
of every 10-ms cycle), and probe frames only: every 10 ms one class-7 probe at 4.0 ms and one class-6 probe at 9.0 ms
(the user's two, near the END of their windows: they are held when the gates run EARLY), plus one class-7 probe at
0.5 ms and one class-6 probe at 5.5 ms (near the START: held when the gates run LATE).  Probes bypass the host shaper
(tc rules: dst port -> VLAN PCP, socket priority 0).  Departures are captured on ES3, arrivals on ES1 (PTP clocks);
delay per probe = arrival - departure; expected ~30 us when its gate is open, else the wait for the next opening.
Output: runs/watch_simple_<stamp>.{txt,png}: per-second median delay of the 4 streams and every step change."""
import json, os, re, statistics, sys, time
import tb

HERE = os.path.dirname(os.path.abspath(__file__))
ANALYZE = len(sys.argv) > 2 and sys.argv[1] == "analyze"
SECS = 100 if ANALYZE else (int(sys.argv[1]) if len(sys.argv) > 1 else 100)
STREAMS = {  # port: (pcp, phase ms, label)
    7999: (7, 4.0, "c7 @4.0 (end of 0-5 window)"), 7998: (6, 9.0, "c6 @9.0 (end of 5-10 window)"),
    7996: (7, 0.5, "c7 @0.5 (start of window)"), 7995: (6, 5.5, "c6 @5.5 (start of window)")}
stamp = sys.argv[2] if ANALYZE else time.strftime("%H%M%S")
out = os.path.join(HERE, "runs", f"watch_simple_{stamp}")

# 1. simple gate list on all 8 ports
if not ANALYZE:
    g = json.load(open(os.path.join(HERE, "deploy", "big2a", "gcl.json")))
    simple = {"cycle_us": 10000, "ports": {p: {"7": [[0, 5000]], "6": [[5000, 10000]]} for p in g["ports"]}}
    os.makedirs(os.path.join(HERE, "deploy", "simple"), exist_ok=True)
    json.dump(simple, open(os.path.join(HERE, "deploy", "simple", "gcl.json"), "w"), indent=1)
    tb.put(os.path.join(HERE, "deploy", "simple", "gcl.json"), tb.ES1, "/home/ubuntu/gcl_simple.json")
    def quick_check():
        """6 s of the two end-of-window probes: median delay per stream (us); > 1000 = that gate runs early (held)"""
        tb.sh(tb.ES3, "tc filter del dev enp1s0 egress pref 1190 2>/dev/null; tc filter add dev enp1s0 egress protocol ip pref 1190 flower dst_ip 192.168.0.10 ip_proto udp dst_port 7999 action vlan push id 1 priority 7; "
                      "tc filter del dev enp1s0 egress pref 1191 2>/dev/null; tc filter add dev enp1s0 egress protocol ip pref 1191 flower dst_ip 192.168.0.10 ip_proto udp dst_port 7998 action vlan push id 1 priority 6; echo ok")
        tb.sh(tb.ES1, "sudo -n pkill -x tcpdump 2>/dev/null; sudo -n bash -c \"nohup timeout 14 tcpdump -i enp1s0 -nn -tt --time-stamp-precision=nano -l 'src host 192.168.0.11 and udp and (dst port 7999 or dst port 7998)' > /tmp/ws_q.txt 2>/dev/null &\"; sleep 2; echo on")
        tb.sh(tb.ES3, "setsid nohup python3 /home/pwh24004/phase_flood.py 192.168.0.10 7999 4.0 100 10 6 1 > /root/ws_q1.txt 2>&1 < /dev/null & "
                      "setsid nohup python3 /home/pwh24004/phase_flood.py 192.168.0.10 7998 9.0 100 10 6 1 > /root/ws_q2.txt 2>&1 < /dev/null & echo started")
        time.sleep(9)
        o = tb.sh(tb.ES1, "sleep 3; awk '{split($1,a,\".\"); ns=substr(a[2],1,9); ph=((a[1] % 1)*1e6 + ns/1000) % 10000; port=$5; sub(/:/,\"\",port); "
                          "d=(port ~ /7999$/) ? ph-4000 : ph-9000; if (d<0) d+=10000; print port, d}' /tmp/ws_q.txt | "
                          "awk '{n[$1]++; s[$1]+=$2} END {for (k in n) printf \"%s %.0f %d\n\", k, s[k]/n[k], n[k]}'")
        res = {}
        for line in o.strip().splitlines():
            parts = line.split()
            if len(parts) == 3:
                res[parts[0][-4:]] = (float(parts[1]), int(parts[2]))
        return res
    for attempt in range(4):
        o = tb.sh(tb.ES1, f"cd {tb.D1}; {tb.PY1} tools/gcl_sched.py install /home/ubuntu/gcl_simple.json 2>&1 | grep -c 'rc=0'", timeout=300)
        time.sleep(6)
        q = quick_check()
        held = [k for k, (d, n) in q.items() if d > 1000]
        print(f"simple gate list installed (try {attempt + 1}) on {o.strip()} ports; quick check (mean arrival-phase - send-phase, us): {q} -> {'HELD ' + str(held) + ', installing again' if held else 'aligned'}", flush=True)
        if not held and q:
            break

    # 2. bypass rules on ES3 (one per probe port), captures, senders
    rules = "; ".join(f"tc filter del dev enp1s0 egress pref {1190 + i} 2>/dev/null; tc filter add dev enp1s0 egress protocol ip pref {1190 + i} "
                      f"flower dst_ip 192.168.0.10 ip_proto udp dst_port {port} action vlan push id 1 priority {pcp}"
                      for i, (port, (pcp, ph, lb)) in enumerate(STREAMS.items()))
    tb.sh(tb.ES3, rules + "; echo rules ok")
    flt = " or ".join(f"dst port {p}" for p in STREAMS)
    tb.sh(tb.ES3, f"pkill -f '[p]hase_flood' 2>/dev/null; setsid nohup timeout {SECS + 20} tcpdump -i enp1s0 -nn -tt --time-stamp-precision=nano -l "
                  f"\"udp and src host 192.168.0.11 and dst host 192.168.0.10 and ({flt})\" > /root/ws_dep.txt 2>/dev/null < /dev/null & sleep 1; echo dep on")
    tb.sh(tb.ES1, f"sudo -n pkill -x tcpdump 2>/dev/null; sudo -n bash -c \"nohup timeout {SECS + 20} tcpdump -i enp1s0 -nn -tt --time-stamp-precision=nano -l "
                  f"'src host 192.168.0.11 and udp and ({flt})' > /tmp/ws_arr.txt 2>/dev/null &\"; sleep 2; echo arr on")
    for port, (pcp, ph, lb) in STREAMS.items():
        tb.sh(tb.ES3, f"setsid nohup python3 /home/pwh24004/phase_flood.py 192.168.0.10 {port} {ph} 100 10 {SECS} 1 > /root/ws_send_{port}.txt 2>&1 < /dev/null & echo started")
    t0 = time.time()
    print(f"4 probe streams running for {SECS} s (one frame per stream every 10 ms), started {time.strftime('%H:%M:%S')} local", flush=True)
    time.sleep(SECS + 8)
    sent = {p: tb.sh(tb.ES3, f"tail -1 /root/ws_send_{p}.txt").strip()[:90] for p in STREAMS}
    for p, s in sent.items():
        print(f"   port {p}: {s}")

# 3. fetch and analyse
os.makedirs(os.path.join(HERE, "runs"), exist_ok=True)
if not ANALYZE:
    tb.get(tb.ES3, "/root/ws_dep.txt", out + "_dep.txt")
    tb.get(tb.ES1, "/tmp/ws_arr.txt", out + "_arr.txt")
HDR = re.compile(r"^(\d+\.\d+) IP 192\.168\.0\.11\.\d+ > 192\.168\.0\.10\.(\d+): UDP, length 100")


def load(fn):
    d = {p: [] for p in STREAMS}
    for line in open(fn, errors="replace"):
        m = HDR.match(line)
        if m and int(m.group(2)) in d:
            d[int(m.group(2))].append(float(m.group(1)))
    return d


dep, arr = load(out + "_dep.txt"), load(out + "_arr.txt")
lines = [f"watch_simple {stamp}: {SECS} s, gate list class7 0-5 ms / class6 5-10 ms, probes only (no other traffic)"]
series = {}
for port, (pcp, ph, lb) in STREAMS.items():
    pairs, j = [], 0
    for t in dep[port]:
        while j < len(arr[port]) and arr[port][j] < t - 0.0005:
            j += 1
        if j < len(arr[port]) and 0 <= arr[port][j] - t < 0.02:
            pairs.append((t, (arr[port][j] - t) * 1e6)); j += 1
    series[port] = pairs
    lines.append(f"stream {lb}: sent {len(dep[port])} arrived {len(arr[port])} paired {len(pairs)}")
T0 = min(p[0][0] for p in series.values() if p)
lines.append("second  " + "  ".join(f"{STREAMS[p][2][:10]:>10s}" for p in STREAMS) + "    (median delay us per 1-s bin)")
steps = []
prev = {}
for b in range(SECS + 2):
    row = []
    for port in STREAMS:
        v = [d for t, d in series[port] if b <= t - T0 < b + 1]
        m = statistics.median(v) if v else float("nan")
        row.append(m)
        if v and port in prev and abs(m - prev[port]) > 300:
            steps.append((b, port, prev[port], m))
        if v:
            prev[port] = m
    if any(v == v for v in row):
        lines.append(f"{b:5d}   " + "  ".join(f"{m:10.0f}" for m in row))
lines.append("")
if steps:
    for b, port, a, m in steps:
        lines.append(f"STEP at +{b} s: {STREAMS[port][2]} delay {a:.0f} -> {m:.0f} us")
else:
    lines.append("no step change > 300 us in any stream: the gate phase did not move during the watch")
open(out + ".txt", "w").write("\n".join(lines) + "\n")
print("\n".join(lines[:6] + lines[-(len(steps) + 1):]))
try:
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(14, 5))
    for port, (pcp, ph, lb) in STREAMS.items():
        ax.plot([t - T0 for t, d in series[port]], [d / 1000 for t, d in series[port]], ".", ms=2, label=lb)
    ax.set_xlabel("s since the first probe"); ax.set_ylabel("delay ES3 -> ES1 (ms)"); ax.set_title(f"probe-only gate watch {stamp}: class 7 open 0-5 ms, class 6 open 5-10 ms; one probe per stream every 10 ms")
    ax.legend(); ax.grid(alpha=0.3); fig.tight_layout(); fig.savefig(out + ".png", dpi=120)
    print("plot:", out + ".png")
except Exception as e:
    print("plot skipped:", e)
if not ANALYZE:
    tb.sh(tb.ES3, "pkill -f '[p]hase_flood' 2>/dev/null; echo senders stopped")
