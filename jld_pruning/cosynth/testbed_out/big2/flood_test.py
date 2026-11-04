"""flood_test.py <tag> <name> <pcp> <phase_ms> <bytes> <period_ms> <secs>   (local, 10-22)
Controlled reproduction of the gate-phase shift: re-install the gate lists of deploy/<tag> (re-anchor), measure the
class-7 gate map of the ES3->ES1 path (bypass probes, tb.gate_map), flood ES1 from ES3 with UDP frames of <bytes> at
a FIXED phase of the 10-ms cycle with VLAN PCP <pcp> on the wire (tc rule on a dedicated port, socket priority 0 so the
host shaper never holds them), measure the map again, and print the estimated shift of the gate timetable before and
after (least-absolute-error fit of the installed windows shifted by s, s in 0.1-ms steps).  Results -> runs/flood_tests.log"""
import json, os, re, sys, time
import tb

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = {7: 7999, 6: 7998, 5: 7997}
tag, name, pcp, phase, nbytes, period, secs = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5]), float(sys.argv[6]), float(sys.argv[7])
burst = int(sys.argv[8]) if len(sys.argv) > 8 else 1


def qdrop():
    o = tb.sh(tb.ES1, f"cd {tb.D1}; {tb.PY1} tools/sw_read.py 192.168.0.8 \"ethtool -S sw0p4 | grep 'Q DROP'\"", timeout=60)
    m = re.search(r"Q DROP:\s*(\d+)", o)
    return int(m.group(1)) if m else None


def windows(tag):
    g = json.load(open(os.path.join(HERE, "deploy", tag, "gcl.json")))
    sched = json.load(open(os.path.join(HERE, "deploy", tag, "tb.json")))["sched_us"]
    cyc = g["cycle_us"]
    hop = sched["f_veh_sf.0@s8>s6"] % cyc
    port = [k for k in g["ports"] if k.startswith("192.168.0.8:") and any(a <= hop <= b for a, b in g["ports"][k]["7"])][0]
    return cyc, sorted(g["ports"][port]["7"])


def expected(ph, wins, cyc, shift=0.0):
    """delay (us) of a probe departing at phase ph (us) when the windows are shifted by `shift` us (positive = later)"""
    ws = [(a + shift, b + shift) for a, b in wins]
    ws += [(a - cyc, b - cyc) for a, b in ws] + [(a + cyc, b + cyc) for a, b in ws]
    for a, b in ws:
        if a <= ph <= b:
            return 30
    nxt = min(a for a, b in ws if a > ph)
    return nxt - ph + 30


def gate_map_raw():
    """one sweep: returns [(departure phase us, delay us)] using tb.sh on both hosts (same probes as tb.gate_map)"""
    tb.sh(tb.ES3, "tc filter del dev enp1s0 egress pref 1190 2>/dev/null; tc filter add dev enp1s0 egress protocol ip pref 1190 flower "
                  "dst_ip 192.168.0.10 ip_proto udp dst_port 7999 action vlan push id 1 priority 7; echo ok")
    tb.sh(tb.ES1, "sudo -n pkill -x tcpdump 2>/dev/null; sudo -n bash -c \"nohup timeout 40 tcpdump -i enp1s0 -nn -tt --time-stamp-precision=nano -l "
                  "src host 192.168.0.11 and udp and dst port 7999 > /tmp/gate_cap.txt 2>/dev/null &\"; sleep 3; echo on")
    o = tb.sh(tb.ES3, "python3 /home/pwh24004/phase_sweep.py 0 192.168.0.10 7999 0.2 99.7 0.5", timeout=120)
    sent = [int(x) for x in re.findall(r"actual\s+(\d+)", o)]
    time.sleep(3)
    o = tb.sh(tb.ES1, "sleep 6; awk '{split($1,a,\".\"); ns=substr(a[2],1,9); printf \"%.1f \", ((a[1] % 1)*1e6 + ns/1000) % 100000}' /tmp/gate_cap.txt")
    arr = [float(x) for x in o.split()]
    if len(arr) != len(sent) or not sent:
        return None
    return [(s % 10000, (a - s) % 100000) for s, a in zip(sent, arr)]


def fit_shift(pairs, wins, cyc):
    best = None
    for k in range(-50, 51):
        s = k * 100.0
        err = sum(min(abs(d - expected(ph, wins, cyc, s)), 3000) for ph, d in pairs)
        if best is None or err < best[1]:
            best = (s, err)
    return best


def measure(label, wins, cyc):
    pairs = None
    for attempt in range(3):
        pairs = gate_map_raw()
        if pairs is not None:
            break
        print(f"   {label}: gate map attempt {attempt + 1} failed (probe/arrival count mismatch), retrying", flush=True)
        time.sleep(5)
    if pairs is None:
        return None
    s, err = fit_shift(pairs, wins, cyc)
    off = sum(1 for ph, d in pairs if abs(d - expected(ph, wins, cyc)) > 400)
    print(f"   {label}: {len(pairs)} probes, {off} off the installed windows by >400 us, best-fit shift {s/1000:+.1f} ms (err {err:.0f})", flush=True)
    return s


cyc, wins = windows(tag)
print(f"== flood test '{name}': PCP {pcp} port {PORT[pcp]}, {burst} x {nbytes} B at phase {phase} ms every {period} ms for {secs:.0f} s; windows {wins}", flush=True)
tb.put(os.path.join(HERE, "deploy", tag, "gcl.json"), tb.ES1, f"/home/ubuntu/gcl_{tag}.json")
PRE = os.environ.get("PRE_DISABLE") == "1"     # disable all gates (all-open, GatesEnabled NO) before every install
q0 = qdrop()
s0 = None
for attempt in range(3):
    if PRE:
        o = tb.sh(tb.ES1, f"cd {tb.D1}; {tb.PY1} tools/disable_gates.py /home/ubuntu/gcl_{tag}.json 2>&1 | tail -1", timeout=300)
        print(f"   gates disabled first: {o.strip()[-60:]}", flush=True); time.sleep(5)
    o = tb.sh(tb.ES1, f"cd {tb.D1}; {tb.PY1} tools/gcl_sched.py install /home/ubuntu/gcl_{tag}.json 2>&1 | grep -c 'rc=0'", timeout=300)
    print(f"   GCL {tag} installed (try {attempt + 1}{', after disable' if PRE else ''}): rc0 ports {o.strip()}", flush=True)
    time.sleep(8)
    s0 = measure("before", wins, cyc)
    if s0 is not None and abs(s0) <= 300:
        break
    print("   not aligned after the re-install, installing again", flush=True)
tb.sh(tb.ES3, f"tc filter del dev enp1s0 egress pref 119{8-pcp} 2>/dev/null; tc filter add dev enp1s0 egress protocol ip pref 119{8-pcp} flower "
              f"dst_ip 192.168.0.10 ip_proto udp dst_port {PORT[pcp]} action vlan push id 1 priority {pcp}; echo ok")
es1 = os.environ.get("FLOOD_ES1")      # "<port> <phase> <bytes> <period> <secs> <burst>": concurrent ES1->ES3 flood (class 5 via ES1's catch-all rule)
if es1 and secs > 0:
    tb.sh(tb.ES1, f"sudo -n bash -c 'nohup python3 /home/ubuntu/phase_flood.py 192.168.0.11 {es1} > /tmp/flood_es1.txt 2>&1 &'; echo started")
    print(f"   ES1->ES3 concurrent flood started: {es1}", flush=True)
if secs > 0:
    o = tb.sh(tb.ES3, f"python3 /home/pwh24004/phase_flood.py 192.168.0.10 {PORT[pcp]} {phase} {nbytes} {period} {secs} {burst}", timeout=int(secs) + 60)
    print("   " + o.strip().splitlines()[-1], flush=True)
else:
    print(f"   no flood: idle wait {period:.0f} s", flush=True); time.sleep(period)
q1 = qdrop()
print(f"   Q DROP on sw08:sw0p4: {q0} -> {q1} (+{(q1 or 0) - (q0 or 0)})", flush=True)
if es1 and secs > 0:
    print("   " + tb.sh(tb.ES1, "sleep 2; tail -1 /tmp/flood_es1.txt").strip(), flush=True)
s1 = measure("after", wins, cyc)
time.sleep(20)
s2 = measure("after+20s", wins, cyc)
with open(os.path.join(HERE, "runs", "flood_tests.log"), "a") as f:
    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {name}: pcp {pcp} phase {phase} bytes {nbytes} x{burst} period {period} secs {secs:.0f} qdrop +{(q1 or 0) - (q0 or 0)} -> shift before {s0} after {s1} after+20s {s2} us\n")
print(f"RESULT {name}: shift before {s0} us, after {s1} us, after+20s {s2} us")
