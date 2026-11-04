#!/usr/bin/env python3
"""The ONLY way to touch the testbed (10-21): four commands, every step checked, every run keeps the manifest of
what was deployed.

  python tb.py make <tag> [2cores|3cores]      instance -> schedule -> deploy/<tag>/ (json, table, GCL, cfg, rules,
                                              host shapers) + manifest.json (md5s, rule counts, loads)
  python tb.py deploy <tag>                   copy to the 3 hosts (md5 checked), shapers on (GM first), rules, C-state
                                              cap, PTP verify x3, GCL last, read-back, ES3->ES1 phase probe (re-install
                                              once if > 0.5 ms); stops at the first FAIL
  python tb.py run <tag> <secs> <TAG>         ONE claude.exe locally, preflight on ES1 (gates, taprio, rule counts,
                                              PTP, leftovers), run with captures, analysis, config re-check,
                                              runs/<TAG>/report.txt with a VALID / INVALID verdict and the reasons
  python tb.py restore <tag>                  gates off, shapers off (GM first), rules off, PTP verify x3, re-check

Hosts: ES1 ubuntu@100.73.13.77 (sudo -n), ES2 root@100.82.143.113, ES3 root@100.101.106.88 (direct ssh over
Tailscale).  ES2/ES3 containers see the host dir /home/pwh24004/big2_deploy as /exp; their /ws is internal (docker cp).
"""
import glob, csv, concurrent.futures as cf
import hashlib, json, os, re, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))              # testbed_out/big2
OUT = os.path.dirname(HERE)                                      # testbed_out
ES1, ES2, ES3 = "ubuntu@100.73.13.77", "root@100.82.143.113", "root@100.101.106.88"
D1 = "/home/ubuntu/Documents/Kefan/experiments/distributed_tt"   # ES1 working dir (= /exp/distributed_tt in ttdev)
D23 = "/home/pwh24004/big2_deploy"                               # ES2/ES3 staging dir
HOSTS = {"cnc": ES1, "es2": ES2, "rs": ES3}
PY1 = "/home/ubuntu/anaconda3/bin/python3"
CAP_SCRIPT = "run_tb_cap.sh"      # BIG3 (10-25): run_tb3_cap.sh = first IP fragments of data ports only, no text conversion
ANALYZE_EXTRA = ""                # BIG3: "--pcap" (analyze_cap reads the pcap directly)


# ---------------------------------------------------------------------------------------------- helpers
def sh(host, cmd, timeout=180, check=False):
    """run a shell command on a host; returns stdout+stderr without the Tailscale banner lines"""
    r = subprocess.run(["ssh", "-o", "ConnectTimeout=25", "-o", "BatchMode=yes", host, cmd],
                       capture_output=True, text=True, timeout=timeout)
    out = "\n".join(l for l in (r.stdout + r.stderr).splitlines()
                    if "Tailscale" not in l and "authenticate" not in l and "Authentication" not in l)
    if check and r.returncode != 0:
        raise RuntimeError(f"{host}: {cmd[:60]} -> rc {r.returncode}\n{out[-800:]}")
    return out


def put(local, host, remote, timeout=300):
    r = subprocess.run(["scp", "-o", "ConnectTimeout=25", "-o", "BatchMode=yes", "-r", local, f"{host}:{remote}"],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"scp {local} -> {host}:{remote} failed: {r.stderr[-500:]}")


def get(host, remote, local, timeout=600):
    r = subprocess.run(["scp", "-o", "ConnectTimeout=25", "-o", "BatchMode=yes", f"{host}:{remote}", local],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"scp {host}:{remote} failed: {r.stderr[-500:]}")


class _NoPool:
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def step(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""), flush=True)
    return ok


def claude_processes():
    """number of claude.exe processes on this PC, minus the PIDs named in TB_IGNORE_PIDS (comma-separated): used 10-21
    evening for PID 19380, the leftover process of THIS conversation under a disconnected remote-desktop login session
    (started 13:26 from the university workstation; not killable from the local session). The ignored PIDs are printed."""
    ignore = {x.strip() for x in os.environ.get("TB_IGNORE_PIDS", "").split(",") if x.strip()}
    r = subprocess.run(["tasklist"], capture_output=True, text=True)
    n, seen = 0, []
    for l in r.stdout.splitlines():
        if l.lower().startswith("claude.exe"):
            pid = l.split()[1]
            (seen if pid in ignore else [None]).append(pid)
            n += pid not in ignore
    if seen:
        print(f"   (ignoring known stale claude.exe PIDs {seen} per TB_IGNORE_PIDS)", flush=True)
    return n


# ---------------------------------------------------------------------------------------------- make
def make(tag, placement="2cores", extra=("--nocheck", "--one-to-one")):
    dep = os.path.join(HERE, "deploy", tag)
    os.makedirs(os.path.join(dep, "cfg"), exist_ok=True)
    log = open(os.path.join(dep, "make_log.txt"), "w")
    r = subprocess.run([sys.executable, "-u", "big2_instance.py", placement, "600", "300", *extra],
                       cwd=OUT, capture_output=True, text=True, timeout=3600)
    log.write(r.stdout + r.stderr)
    src = os.path.join(OUT, f"tb_big2_{placement}{'_1to1' if '--one-to-one' in extra else ''}{'_nocheck' if '--nocheck' in extra else ''}")
    if not step("schedule", "written" in r.stdout and os.path.exists(src + ".json"), r.stdout[-200:].replace("\n", " ")):
        return False
    pj = json.load(open(src + ".json"))
    sys.path.insert(0, os.path.dirname(OUT)); import testbed_pipeline as tp          # noqa: E402
    pj["participant_index"] = tp.PARTICIPANT_INDEX
    pj["entries"] = {f"{e}|{l}": k for e, k, l in pj["jlds"]}
    json.dump(pj, open(os.path.join(dep, "tb.json"), "w"), indent=1)
    shutil.copy(src + ".csv", os.path.join(dep, "tb.csv"))
    env = dict(os.environ, TB_OUT=dep)
    for args in (["make_gcl.py", os.path.join(dep, "tb.json"), os.path.join(dep, "gcl.json"), "--cycle=10000", "--hostshaped",
                  "--early=700", "--late=700"], ["make_cfg.py", os.path.join(dep, "tb.json")], ["make_host_tas.py", os.path.join(dep, "tb.json")]):
        rr = subprocess.run([sys.executable, *args], cwd=OUT, capture_output=True, text=True, env=env, timeout=600)
        log.write(rr.stdout + rr.stderr)
        if not step(args[0], rr.returncode == 0, rr.stdout.strip().splitlines()[-1][:100] if rr.stdout.strip() else ""):
            return False
    # installed filters with a skbedit action (flower flow rules + u32 control rules) = what `tc filter show | grep -c skbedit`
    # reports on the host; the script's own echo line also contains the word and must not be counted
    rules = {h: sum(1 for l in open(os.path.join(dep, f"tsn_q7_{h}.sh")) if l.startswith("tc filter add") and "skbedit" in l) for h in HOSTS}
    core, link = {}, {}
    H = 100000
    for t, v in pj["tasks"].items():
        core[v["cu"]] = core.get(v["cu"], 0) + (H // v["T"]) * v["C"]
    for f in pj["flows"].values():
        for l in f["route"]:
            link[l] = link.get(l, 0) + (H // pj["tasks"][f["src"]]["T"]) * f["length"]
    man = {"tag": tag, "made": time.strftime("%Y-%m-%d %H:%M:%S"), "placement": placement, "args": list(extra),
           "guard_us": int(os.environ.get("BIG2_GUARD", 1000)),
           "tasks": len(pj["tasks"]), "flows": len(pj["flows"]), "chains": len(pj["chains"]), "jlds": len(pj["jlds"]),
           "core_load_wcet": {k: round(v / H, 3) for k, v in sorted(core.items())},
           "max_link_load": round(max(link.values()) / H, 4), "rules": rules,
           "md5": {f: md5(os.path.join(dep, f)) for f in ("tb.json", "tb.csv", "gcl.json")}}
    json.dump(man, open(os.path.join(dep, "manifest.json"), "w"), indent=1)
    step("manifest", True, json.dumps({k: man[k] for k in ("core_load_wcet", "max_link_load", "rules", "jlds")}))
    print("deploy folder:", dep)
    return True


# ---------------------------------------------------------------------------------------------- deploy
def probe():
    """ES3->ES1 class-7 probe at the planned window phases; returns the list of arrival-send delays (us)"""
    sh(ES1, "sudo -n pkill -x tcpdump 2>/dev/null; sudo -n bash -c \"nohup timeout 30 tcpdump -i enp1s0 -nn -tt --time-stamp-precision=nano -l "
            "src host 192.168.0.11 and udp and dst port 7457 > /tmp/probe_cap.txt 2>/dev/null &\"; sleep 3; echo on")
    sent = []
    for _ in range(3):
        o = sh(ES3, "python3 /home/pwh24004/phase_sweep.py 7 192.168.0.10 7457 1.32 76.32 25")
        sent += [int(x) for x in re.findall(r"actual\s+(\d+)", o)]
    time.sleep(4)
    o = sh(ES1, "sleep 10; awk '{split($1,a,\".\"); ns=substr(a[2],1,9); printf \"%.1f \", ((a[1] % 1)*1e6 + ns/1000) % 100000}' /tmp/probe_cap.txt")
    arr = [float(x) for x in o.split()]
    if len(arr) != len(sent):
        return None
    return [((a - s) + 50000) % 100000 - 50000 for a, s in zip(arr, sent)]


def gate_map(tag, R=print):
    """Measure the switches' class-7 gate map on the ES3->ES1 path with probes that bypass the ES3 host shaper (tc rule
    pref 1190: dst port 7999 -> VLAN PCP 7; the probe socket uses priority 0 = the always-open host class (run 21: with
    socket priority 7 the probes sat in the host shaper up to 15 ms); the rule stays for the in-run
    probe loop).  One sweep = 200 probes at phases 0.2..99.7 ms step 0.5 (every 0.5 ms of the 10-ms gate cycle).  Expected
    delay per phase from the installed class-7 windows of the first port of the path (deploy/<tag>/gcl.json): ~30 us
    inside a window, time-to-next-opening outside.  Returns (ok, lines): ok when >= 95 % of the probes are within 400 us
    of the expectation.  10-21 evening: runs 15/17 held frames 1-3 ms in the switches while the old 2-phase probe passed."""
    g = json.load(open(os.path.join(HERE, "deploy", tag, "gcl.json")))
    cyc = g["cycle_us"]
    # the first switch of the ES3->ES1 path has two gated ports (one per direction): take the one whose class-7 windows
    # contain the phase of veh's frame to sf (schedule hop es3>s8 -> s8>s6)
    sched = json.load(open(os.path.join(HERE, "deploy", tag, "tb.json")))["sched_us"]
    hop = sched["f_veh_sf.0@s8>s6"] % cyc
    # the first switch port of the ES3->ES1 path is sw08:sw0p4 (verified 10-22 by the MAC table and ping counters); the old
    # "any sw08 port whose class-7 window contains the hop phase" pick chose the ES1->ES3 port once the cycle was 5 ms
    port = "192.168.0.8:sw0p4" if "192.168.0.8:sw0p4" in g["ports"] else         [k for k in g["ports"] if k.startswith("192.168.0.8:") and any(a <= hop <= b for a, b in g["ports"][k]["7"])][0]
    wins = sorted(g["ports"][port]["7"])
    def expected(ph):
        for a, b in wins:
            if a <= ph <= b:
                return 30
        nxt = min([a for a, b in wins if a > ph] + [wins[0][0] + cyc])
        return nxt - ph + 30
    sh(ES3, "tc filter del dev enp1s0 egress pref 1190 2>/dev/null; tc filter add dev enp1s0 egress protocol ip pref 1190 flower "
            "dst_ip 192.168.0.10 ip_proto udp dst_port 7999 action vlan push id 1 priority 7; echo ok")
    sh(ES1, "sudo -n pkill -x tcpdump 2>/dev/null; sudo -n bash -c \"nohup timeout 40 tcpdump -i enp1s0 -nn -tt --time-stamp-precision=nano -l "
            "src host 192.168.0.11 and udp and dst port 7999 > /tmp/gate_cap.txt 2>/dev/null &\"; sleep 3; echo on")
    o = sh(ES3, "python3 /home/pwh24004/phase_sweep.py 0 192.168.0.10 7999 0.2 99.7 0.5", timeout=120)
    sent = [int(x) for x in re.findall(r"actual\s+(\d+)", o)]
    time.sleep(3)
    o = sh(ES1, "sleep 6; awk '{split($1,a,\".\"); ns=substr(a[2],1,9); printf \"%.1f \", ((a[1] % 1)*1e6 + ns/1000) % 100000}' /tmp/gate_cap.txt")
    arr = [float(x) for x in o.split()]
    if len(arr) != len(sent) or not sent:
        return False, [f"gate map: {len(sent)} probes sent, {len(arr)} arrived"]
    rows, bad = [], 0
    for sp, ap in zip(sent, arr):
        d = ((ap - sp) + 50000) % 100000 - 50000
        ph = sp % cyc
        e = expected(ph)
        if abs(d - e) > 400:
            bad += 1
        rows.append((ph, d, e))
    rows.sort()
    cells = []
    for k in range(cyc // 500):
        v = [d for ph, d, e in rows if k * 500 <= ph < (k + 1) * 500]
        cells.append(f"{sorted(v)[len(v) // 2]:5.0f}" if v else "    -")
    lines = ["phase ms: " + " ".join(f"{k / 2:5.1f}" for k in range(cyc // 500)),
             "delay us: " + " ".join(cells),
             "expect  : " + " ".join(f"{expected(k * 500 + 250):5.0f}" for k in range(cyc // 500)),
             f"{bad} of {len(rows)} probes more than 400 us off the installed windows {wins}"]
    return bad <= 0.05 * len(rows), lines


def deploy(tag):
    dep = os.path.join(HERE, "deploy", tag)
    man = json.load(open(os.path.join(dep, "manifest.json")))
    log = open(os.path.join(dep, "deploy_log.txt"), "a")
    log.write(f"\n=== deploy {time.strftime('%H:%M:%S')}\n")
    # 0 pre-flight of the environment: one claude process, no run scripts / leftovers
    if not step("one claude.exe on this machine", claude_processes() == 1, f"found {claude_processes()}"):
        return False
    o = sh(ES1, f"pgrep -fc '^bash /home/ubuntu/run_tb|^bash tools/big2_local'; docker exec ttdev bash -c 'pgrep -a tt_load | grep -vc \"^[0-9]* tt_load$\"'")
    if not step("no run script / live node on ES1", o.split() == ["0", "0"], o.replace("\n", " ")):
        return False
    # 1 files: ONE archive per host (10-25: one scp per file = ~220 SSH connections over Tailscale, several minutes)
    import tarfile, tempfile
    def pack(members):
        fd, path = tempfile.mkstemp(suffix=".tgz"); os.close(fd)
        with tarfile.open(path, "w:gz") as tf:
            for lp, an in members:
                tf.add(lp, arcname=an)
        return path
    m1 = [(os.path.join(dep, "tb.csv"), f"tables/{tag}.csv")] + \
         [(os.path.join(dep, f), f"big2_deploy/{f}") for f in ("tb.json", "gcl.json", "manifest.json", "tsn_q7_cnc.sh", "host_tas_cnc.sh")] + \
         [(os.path.join(dep, "cfg", "cnc", f), f"cfg/{f}") for f in os.listdir(os.path.join(dep, "cfg", "cnc"))]
    a = pack(m1)
    sh(ES1, f"mkdir -p {D1}/big2_deploy/cfg {D1}/tables {D1}/cfg")
    put(a, ES1, "/home/ubuntu/deploy_bundle.tgz"); os.remove(a)
    sh(ES1, f"tar xzf /home/ubuntu/deploy_bundle.tgz -C {D1} && cp {D1}/big2_deploy/tb.json /home/ubuntu/tb_big2.json", check=True)
    for h, host in (("es2", ES2), ("rs", ES3)):
        mh = [(os.path.join(dep, "tb.csv"), f"{tag}.csv")] + \
             [(os.path.join(dep, f), f) for f in (f"tsn_q7_{h}.sh", f"host_tas_{h}.sh", "manifest.json")] + \
             [(os.path.join(dep, "cfg", h, f), f"cfg/{f}") for f in os.listdir(os.path.join(dep, "cfg", h))]
        a = pack(mh)
        sh(host, f"mkdir -p {D23}/cfg")
        put(a, host, f"{D23}/deploy_bundle.tgz"); os.remove(a)
        sh(host, f"cd {D23} && tar xzf deploy_bundle.tgz && docker cp {D23}/{tag}.csv ttdev:/ws/tables/{tag}.csv && "
                 f"for f in {D23}/cfg/*.xml; do docker cp $f ttdev:/ws/cfg/$(basename $f); done", check=True, timeout=300)
    m = man["md5"]["tb.csv"]
    o1 = sh(ES1, f"md5sum {D1}/tables/{tag}.csv | cut -c1-32").strip()
    o2 = sh(ES2, f"docker exec ttdev md5sum /ws/tables/{tag}.csv | cut -c1-32").strip()
    o3 = sh(ES3, f"docker exec ttdev md5sum /ws/tables/{tag}.csv | cut -c1-32").strip()
    if not step("table md5 identical on 3 hosts", o1 == o2 == o3 == m, f"{o1[:8]} {o2[:8]} {o3[:8]} local {m[:8]}"):
        return False
    # 2 host shapers (GM first) + rules -- 10-25: skipped per host when the two scripts are byte-identical to the ones last
    # installed there (marker file) and the host still runs taprio; then the PTP restart + 50-s settle + verify is skipped too
    sig = {h: hashlib.md5(open(os.path.join(dep, f"host_tas_{h}.sh"), "rb").read() + open(os.path.join(dep, f"tsn_q7_{h}.sh"), "rb").read()).hexdigest()
           for h in ("cnc", "es2", "rs")}
    mark = {"cnc": f"{D1}/big2_deploy/installed_shaper.md5", "es2": f"{D23}/installed_shaper.md5", "rs": f"{D23}/installed_shaper.md5"}
    reinstalled = []
    for h, host in (("cnc", ES1), ("es2", ES2), ("rs", ES3)):
        cur = sh(host, f"cat {mark[h]} 2>/dev/null; tc qdisc show dev enp1s0 | head -1 | awk '{{print $2}}'").split()
        if cur[:2] == [sig[h], "taprio"]:
            step(f"{h} shaper + rules", True, "unchanged since last install, skipped")
            continue
        if h == "cnc":
            o = sh(ES1, f"cd {D1}; sudo -n bash big2_deploy/host_tas_cnc.sh on 2>&1 | tail -1; sudo -n bash big2_deploy/tsn_q7_cnc.sh del >/dev/null; "
                        f"sudo -n bash big2_deploy/tsn_q7_cnc.sh | tail -1; tc qdisc show dev enp1s0 | head -1 | awk '{{print $2}}'", timeout=240)
        else:
            o = sh(host, f"cd {D23}; bash host_tas_{h}.sh on 2>&1 | tail -1; bash tsn_q7_{h}.sh del >/dev/null; bash tsn_q7_{h}.sh | tail -1; "
                         f"tc qdisc show dev enp1s0 | head -1 | awk '{{print $2}}'", timeout=240)
        ok = "taprio" in o and f"flow rules: {man['rules'][h]}" in o
        step(f"{h} shaper + rules", ok, o.replace("\n", " ")[-120:])
        if ok:
            sh(host, f"echo {sig[h]} > {mark[h]}")
        reinstalled.append(h)
    # 3 C-state cap + PTP (parallel, after the restarts settle)
    sh(ES1, f"sudo -n bash -c 'nohup /usr/bin/python3 {D1}/tools/pm_latency.py 1800 >/dev/null 2>&1 &'")
    for host in (ES2, ES3):
        sh(host, "nohup python3 /home/pwh24004/pm_latency.py 1800 >/dev/null 2>&1 & sleep 1; echo ok")
    if not reinstalled:
        print("   no shaper reinstalled: PTP was not restarted, settle + verify skipped (the run's preflight checks PTP)", flush=True)
        ptp = {"cnc": "PASS (not restarted)", "es2": "PASS (not restarted)", "rs": "PASS (not restarted)"}
    else:
        # 10-25 (big3z deploy): the grandmaster (ES1) restarted with its new shaper, ES3's shaper was unchanged and skipped;
        # ES3's ptp4l re-locked at once but its phc2sys had to SLEW the system clock back ~0.4 s at max rate (verify FAIL
        # after 50 s, rms 1 s).  A restarted phc2sys steps once -> restart it on every host whose PTP was not restarted.
        if "cnc" in reinstalled:
            for h, host in (("es2", ES2), ("rs", ES3)):
                if h not in reinstalled:
                    sh(host, "systemctl restart tsn-phc2sys; echo ok")
                    print(f"   GM restarted: phc2sys restarted on {h} (its shaper was unchanged)", flush=True)
        print("   waiting 50 s for PTP to settle", flush=True)
        time.sleep(50)
    with (cf.ThreadPoolExecutor(3) if reinstalled else _NoPool()) as ex:
        if reinstalled:
            fut = {n: ex.submit(sh, h, ("sudo -n " if h == ES1 else "") + "tsn-gptp verify 45 2>&1 | tail -1", 150)
                   for n, h in (("cnc", ES1), ("es2", ES2), ("rs", ES3))}
            ptp = {n: f.result() for n, f in fut.items()}
    if not all(step(f"PTP {n}", "PASS" in v, v.strip()[-40:]) for n, v in ptp.items()):
        return False
    # 4 GCL last + read-back + probe (one re-install allowed) -- 10-25: skipped when gcl.json is identical to the installed
    # one (marker) and the read-back shows all gates enabled with 0 DIFF; the run's preflight re-installs it anyway
    gsig = md5(os.path.join(dep, "gcl.json")); nports = len(json.load(open(os.path.join(dep, "gcl.json")))["ports"])
    o = sh(ES1, f"cd {D1}; cat big2_deploy/installed_gcl.md5 2>/dev/null; {PY1} /home/ubuntu/gcl_verify.py big2_deploy/gcl.json 2>&1 | grep -c 'GatesEnabled: *YES'; "
                f"{PY1} /home/ubuntu/gcl_verify.py big2_deploy/gcl.json 2>&1 | grep -c 'DIFF'", timeout=300).split()
    if len(o) >= 3 and o[0] == gsig and o[1] == str(nports) and o[2] == "0":
        step("GCL", True, "identical to the installed one, read-back 0 DIFF: install skipped")
        log.write("deploy PASS (GCL unchanged)\n")
        print("DEPLOY PASS", tag)
        return True
    for attempt in (1, 2):
        o = sh(ES1, f"cd {D1}; {PY1} tools/gcl_sched.py install big2_deploy/gcl.json 2>&1 | grep -c 'rc=0'; sleep 2; "
                    f"{PY1} /home/ubuntu/gcl_verify.py big2_deploy/gcl.json 2>&1 | grep -c 'GatesEnabled: *YES'; "
                    f"{PY1} /home/ubuntu/gcl_verify.py big2_deploy/gcl.json 2>&1 | grep -c 'DIFF'", timeout=300)
        inst, yes, diff = (o.split() + ["?", "?", "?"])[:3]
        step(f"GCL install (attempt {attempt})", inst == yes and diff == "0", f"rc0 {inst} enabled {yes} diffs {diff}")
        if inst == yes and diff == "0":
            sh(ES1, f"echo {gsig} > {D1}/big2_deploy/installed_gcl.md5")
        d = probe()
        ok = d is not None and max(abs(x) for x in d) < 1000 and sorted(d)[len(d) // 2] < 500
        step("ES3->ES1 class-7 phase probe", ok, "arrival-send us: " + (" ".join(f"{x:.0f}" for x in d) if d else "no arrivals"))
        log.write(f"probe {attempt}: {d}\n")
        if ok:
            break
    else:
        return False
    log.write("deploy PASS\n")
    print("DEPLOY PASS", tag)
    return True


# ---------------------------------------------------------------------------------------------- run
TAI_OFFSET = 37          # s; the job tables and the schedule are in TAI, the ROS/env log stamps in UTC (10-21)


def env_times(rd):
    """(engage, first motion) in s after the planned start of the run, from env_cnc.log; the planned start = earliest
    planned job over every job log (as slot_check_big2.py defines it)."""
    t0 = None
    for f in glob.glob(os.path.join(rd, "*.csv")) + glob.glob(os.path.join(rd, "rs", "*.csv")) + glob.glob(os.path.join(rd, "es2", "*.csv")):
        try:
            rows = list(csv.DictReader(open(f)))
        except Exception:
            continue
        if rows and "planned_ns" in rows[0]:
            vals = [int(r["planned_ns"]) for r in rows if r.get("planned_ns") and r["planned_ns"].isdigit()]   # BIG3: a few corrupt rows
            if not vals:
                continue
            v = min(vals)
            t0 = v if t0 is None else min(t0, v)
    if t0 is None:
        return None, None
    eng = mot = None
    p = os.path.join(rd, "env_cnc.log")
    if os.path.exists(p):
        for line in open(p, errors="replace"):
            m = re.search(r"\[(\d+\.\d+)\]", line)
            if not m:
                continue
            t = float(m.group(1)) + TAI_OFFSET - t0 / 1e9
            if eng is None and "mode response: success=True" in line:
                eng = t
            mv = re.search(r" v=(-?[\d.]+) ", line)
            if mot is None and mv and abs(float(mv.group(1))) >= 0.3:
                mot = t
    return eng, mot


def run(tag, secs, TAG):
    dep = os.path.join(HERE, "deploy", tag)
    man = json.load(open(os.path.join(dep, "manifest.json")))
    rd = os.path.join(HERE, "runs", TAG)
    if os.path.exists(os.path.join(rd, "report.txt")):
        print(f"refusing: runs/{TAG}/report.txt exists - results are never overwritten, choose a new TAG"); return False
    os.makedirs(rd, exist_ok=True)
    rep = open(os.path.join(rd, "report.txt"), "w")
    reasons = []

    def R(line=""):
        print(line, flush=True); rep.write(line + "\n")
    R(f"run {TAG}  deployment {tag}  made {man['made']}  started {time.strftime('%Y-%m-%d %H:%M:%S')}  length {secs} s")
    R(f"instance: {man['tasks']} tasks {man['flows']} flows {man['chains']} chains {man['jlds']} JLDs; core load (WCET) {man['core_load_wcet']}; max link load {man['max_link_load']}")
    R(f"md5: {man['md5']}")
    n = claude_processes()
    if not step("one claude.exe", n == 1, f"found {n}"):
        reasons.append(f"{n} claude processes"); R("INVALID: " + reasons[-1]); return False
    # C-state cap re-armed for this run: pm_latency.py holds /dev/cpu_dma_latency only for its argument's seconds, and the
    # deploy's 1800 s had expired two minutes before run TBBIG2_15 started (the preflight now checks it is alive)
    hold = secs + 600
    sh(ES1, f"sudo -n pkill -f '^/usr/bin/python3 .*pm_latency.py'; sudo -n bash -c 'nohup /usr/bin/python3 {D1}/tools/pm_latency.py {hold} >/dev/null 2>&1 &'; echo ok")
    for host in (ES2, ES3):
        sh(host, f"pkill -f '^python3 /home/pwh24004/pm_latency.py'; nohup python3 /home/pwh24004/pm_latency.py {hold} >/dev/null 2>&1 & sleep 1; echo ok")
    rules = f"{man['rules']['cnc']},{man['rules']['es2']},{man['rules']['rs']}"
    for attempt in (1, 2, 3):
        pre = sh(ES1, f"cd {D1}; bash tools/big2_preflight.sh big2_deploy/gcl.json {rules} 2>&1", timeout=400)
        R(f"--- preflight (attempt {attempt})"); R(pre)
        if "PREFLIGHT OK" in pre:
            break
        # only PTP failing = the hosts are re-settling after a grandmaster fault (ES1's ptp4l goes FAULTY on a "rogue peer
        # delay response" several times an hour, 16 s each; the switches re-sync): wait and check again
        fails = [l for l in pre.splitlines() if "RESULT: FAIL" in l]
        other = re.findall(r"(window diffs [1-9]|qdisc (?!taprio)\w+|live tt_load [1-9?]|run scripts [1-9]|disabled [1-9])", pre)
        if fails and not other and attempt < 3:
            R("    PTP not settled, waiting 60 s"); time.sleep(60); continue
        break
    if not step("preflight", "PREFLIGHT OK" in pre):
        reasons.append("preflight failed"); R("INVALID: preflight"); return False
    # the GCL is re-installed right before EVERY run (re-anchors the switches' gate cycle; the phase of the gates drifted
    # 1-3 ms between runs 15/17/19 with identical configuration), then the class-7 gate map is measured at every phase
    for attempt in (1, 2):
        o = sh(ES1, f"cd {D1}; {PY1} tools/gcl_sched.py install big2_deploy/gcl.json 2>&1 | grep -c 'rc=0'; sleep 2; "
                    f"{PY1} /home/ubuntu/gcl_verify.py big2_deploy/gcl.json 2>&1 | grep -c 'DIFF'", timeout=300)
        R(f"--- GCL re-installed (attempt {attempt}): ports rc=0 {o.split()[0] if o.split() else '?'}, window diffs {o.split()[-1] if o.split() else '?'}")
        ok, lines = gate_map(tag)
        R("--- switch class-7 gate map right before the run (probes bypassing the host shaper)")
        for l in lines: R("  " + l)
        if ok or attempt == 2:
            break
        R("    gate map off, re-installing once more")
    if not step("gate map", ok):
        reasons.append("switch gate map off after re-install"); R("INVALID: gate map"); return False
    # in-run diagnostics (10-21 evening, after runs 15/17 held frames 1-3 ms in the switches although the pre-run probe had
    # passed): a continuous class-7 probe from ES3 at closed gate phases (delay 1.40 ms when aligned, + the shift otherwise),
    # the PTP offset of the first and last switch every 15 s, and a 20-s kernel trace of the ES3 NIC queue at +100 s
    # (no switch PTP poll during the run: run 19 showed its SSH traffic into the switches rides the gated class-6 queues and
    # cost ES1->ES3 class-6 frames in ~10 % of the cycles; the switches' offsets were +-50 ns anyway)
    sh(ES3, "tc filter del dev enp1s0 egress pref 1190 2>/dev/null; tc filter add dev enp1s0 egress protocol ip pref 1190 flower dst_ip 192.168.0.10 ip_proto udp dst_port 7999 "
            "action vlan push id 1 priority 7; rm -f /home/pwh24004/inrun_probe.log /home/pwh24004/xmit_trace.txt; nohup bash /home/pwh24004/inrun_probe.sh >/dev/null 2>&1 & echo ok")
    sh(ES1, f"cd {D1}; mkdir -p logs/big2; nohup bash /home/ubuntu/{CAP_SCRIPT} {tag} {TAG} {secs} > logs/big2/{TAG}.out 2>&1 &\n"
            f"sudo -n bash -c \"nohup bash -c 'sleep 75; timeout 15 tcpdump -i enp1s0 -e -x -s 200 -nn -tt -l vlan and udp > /tmp/pcp_cap_{TAG}.txt 2>/dev/null' >/dev/null 2>&1 &\"; sleep 1; echo started")
    R(f"--- run started {time.strftime('%H:%M:%S')}, {secs} s")
    t0 = time.time()
    traced = False
    while time.time() - t0 < secs + 300:
        if not traced and time.time() - t0 > 100:
            sh(ES3, "nohup bash /home/pwh24004/trace_hold.sh 20 >/dev/null 2>&1 & echo ok"); traced = True
        o = sh(ES1, f"cd {D1}; grep -c 'cap_rs.txt' logs/big2/{TAG}.out; [ -s logs/dag/{TAG}/cap_rs.txt ] && echo yes || echo no", timeout=60)
        if o.split()[-2:] == ["1", "yes"] or (o.split() and o.split()[0] != "0" and o.split()[-1] == "yes"):
            break
        time.sleep(10)
    else:
        reasons.append("run did not finish in time")
    sh(ES3, "pkill -f inrun_probe.sh; pkill -f phase_sweep.py; tc filter del dev enp1s0 egress pref 1190 2>/dev/null; echo stopped")
    # analysis on ES1 (the captures stay there): flows + chains + JLD realization with per-job lateness, departure vs
    # arrival of the ES3->ES1 frames, traffic classes; the slot check runs locally on the fetched job logs
    o = sh(ES1, f"cd {D1}; L=logs/dag/{TAG}; "
                f"echo LAPS=$(grep -c 'lap .* done' $L/env_cnc.log) ENGAGE=$(grep -c 'mode response: success=True' $L/env_cnc.log) "
                f"CRASH=$(grep -l 'terminate called' $L/*_cnc.log $L/rs/*_rs.log 2>/dev/null | wc -l); "
                f"python3 /home/ubuntu/analyze_cap.py $L /home/ubuntu/tb_big2.json --perjob {ANALYZE_EXTRA} > $L/analysis.txt 2>&1; "
                f"python3 /home/ubuntu/departure_check.py $L /home/ubuntu/tb_big2.json > $L/departure.txt 2>&1; "
                f"python3 /home/ubuntu/inrun_probe.py $L > $L/inrun.txt 2>&1; "
                f"cp /tmp/pcp_cap_{TAG}.txt $L/pcp_cap.txt 2>/dev/null; python3 /home/ubuntu/pcp_count.py $L/pcp_cap.txt > $L/pcp_count.txt 2>&1; "
                f"echo GATES=$({PY1} /home/ubuntu/gcl_verify.py big2_deploy/gcl.json 2>&1 | grep -c 'GatesEnabled: *YES') QDISC=$(tc qdisc show dev enp1s0 | head -1 | awk '{{print $2}}'); "
                f"docker exec ttdev bash -c 'pgrep -a tt_load | grep -vc \"^[0-9]* tt_load$\"' | sed s/^/LEFT=/; "
                f"cd logs/dag && tar czf /home/ubuntu/{TAG}.tgz {TAG}/analysis.txt {TAG}/departure.txt {TAG}/inrun.txt {TAG}/pcp_count.txt {TAG}/*.csv {TAG}/rs/*.csv {TAG}/*.log {TAG}/rs/*.log 2>/dev/null; echo TAR=ok", timeout=2400)
    kv = dict(re.findall(r"(LAPS|ENGAGE|CRASH|GATES|QDISC|LEFT|TAR)=(\S+)", o))
    get(ES1, f"/home/ubuntu/{TAG}.tgz", os.path.join(rd, f"{TAG}.tgz"))
    subprocess.run(["tar", "xzf", f"{TAG}.tgz", "--strip-components=1"], cwd=rd)
    os.remove(os.path.join(rd, f"{TAG}.tgz"))
    shutil.copy(os.path.join(dep, "manifest.json"), os.path.join(rd, "deploy_manifest.json"))
    for f in ("xmit_trace.txt", "inrun_probe.log"):
        try:
            get(ES3, f"/home/pwh24004/{f}", os.path.join(rd, f))
        except Exception as e:
            print("fetch", f, "failed:", e)
    if os.path.exists(os.path.join(rd, "xmit_trace.txt")):
        with open(os.path.join(rd, "trace_hold.txt"), "w") as f:
            subprocess.run([sys.executable, os.path.join(HERE, "trace_hold.py"), os.path.join(rd, "xmit_trace.txt")], stdout=f, stderr=subprocess.STDOUT)
    # slot check from engage + 5 s: before engage the gate runs 31-ms jobs without a control input, and the first plan
    # after engage costs bpp/bvp/mvp 100-180 ms once (run 15, +50.3 s); both are start-up, not the schedule
    eng, mot = env_times(rd)
    skip = eng + 5 if eng is not None else 40
    with open(os.path.join(rd, "slot.txt"), "w") as f:
        subprocess.run([sys.executable, os.path.join(HERE, "slot_check_big2.py"), rd, os.path.join(dep, "tb.json"), f"{skip:.1f}"], stdout=f, stderr=subprocess.STDOUT)
    # report
    R("--- vehicle / nodes / config after the run")
    R(f"laps {kv.get('LAPS')}  engage {kv.get('ENGAGE')}  node crashes {kv.get('CRASH')}  gates enabled after run {kv.get('GATES')}  ES1 qdisc after run {kv.get('QDISC')}  leftover nodes {kv.get('LEFT')}")
    R(f"engage at +{eng:.1f} s, first motion at +{mot:.1f} s (after the planned start)" if eng is not None and mot is not None
      else f"engage at {eng}, first motion at {mot}")
    if kv.get("CRASH", "1") != "0": reasons.append("a node crashed")
    if kv.get("LAPS", "0") == "0": reasons.append("vehicle did not complete a lap")
    if kv.get("QDISC") != "taprio" or kv.get("GATES") != str(len(json.load(open(os.path.join(dep, 'gcl.json')))["ports"])):
        reasons.append("deployment changed during the run")
    slot = open(os.path.join(rd, "slot.txt")).read()
    tot = re.search(r"total jobs outside their slot: (\d+)", slot)
    R(f"--- slot check (jobs after +{skip:.0f} s = engage + 5 s)"); R(f"total outside slot: {tot.group(1) if tot else '?'}")
    for l in slot.splitlines():
        p = l.split()
        if len(p) >= 7 and p[0] not in ("task",) and p[4].isdigit() and int(p[5]) > 0:
            R("  " + l[:100])
    an = open(os.path.join(rd, "analysis.txt")).read()
    R("--- flows (n / expected, arrival-planned median us; per producer job k: n, med, p99)")
    low = []
    for l in an.splitlines():
        m = re.match(r"\s+(\S+)\s+\S+\s+->\S+\s+q\d\s+n=\s*(\d+)\s+expected\s+(\d+)\s+arrival-planned med\s+(-?\d+)", l)
        if m:
            name, nn, ex, med = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
            R(f"  {name:14s} {nn:5d}/{ex:5d}  med {med:6d}")
            if ex and nn < 0.9 * ex: low.append(name)
        elif l.strip().startswith("per job"):
            R("      " + l.strip())
    if low: reasons.append("flows with < 90 % of the expected frames: " + ", ".join(low))
    # JLD realization = the paper's criterion: every planned read (k->l) measured in >= 98 % of the analysed cycles
    R("--- JLD realization (consumer job l read producer job k or later: cycles ok / cycles analysed, oldest producer read)")
    bad = []
    for l in an.splitlines():
        m = re.match(r"\s+(\S+?)\s*\((-?\d+)->(\d+)\)\s+\S+\s*->\S+\s*:\s*(\d+)/\s*(\d+)\s+oldest\s+(-?\d+)", l)
        if m:
            name, k, j, okn, nn, old = m.group(1), m.group(2), m.group(3), int(m.group(4)), int(m.group(5)), m.group(6)
            flag = "" if nn and okn >= 0.98 * nn else "   <-- NOT realized"
            if flag: bad.append(f"{name} ({k}->{j}) {okn}/{nn}")
            R(f"  {name:13s} ({k}->{j}) {okn:5d}/{nn:5d}  oldest {old}{flag}")
    if bad: reasons.append("JLDs not realized: " + ", ".join(bad))
    dpt = open(os.path.join(rd, "departure.txt")).read() if os.path.exists(os.path.join(rd, "departure.txt")) else ""
    R("--- ES3->ES1 frames per producer job: left ES3 - planned send / arrived ES1 - planned arrival (us)")
    for l in dpt.splitlines():
        if l.strip(): R("  " + l.rstrip()[:150])
    R("--- in-run SWITCH gate map from ES3 (PCP-7 probes bypassing the host shaper, port 7999, all phases 0.2..9.7 ms): per 10-s bin, delay per phase (us)")
    txt = open(os.path.join(rd, "inrun.txt")).read() if os.path.exists(os.path.join(rd, "inrun.txt")) else ""
    for l in txt.splitlines():
        if l.strip(): R("  " + l.rstrip()[:150])
    R("--- ES3 NIC queue hold (kernel trace, 20 s at +100 s): per frame length n / hold med p99 max us / frames held > 500 us")
    txt = open(os.path.join(rd, "trace_hold.txt")).read() if os.path.exists(os.path.join(rd, "trace_hold.txt")) else "(no trace)"
    for l in txt.splitlines()[:12]:
        if l.strip(): R("  " + l.rstrip()[:150])
    R("--- chains (n, median, max, violations, L)")
    viol = 0
    for l in an.splitlines():
        m = re.match(r"\s+(E\d+)\s+(\S+)\s+n=\s*(\d+)\s+min\s+[\d.]+\s+med\s+([\d.]+)\s+p99\s+[\d.]+\s+max\s+([\d.]+)\s+L\s+(\d+)\s+violations\s+(\d+)", l)
        if m:
            R(f"  {m.group(1):4s} n={m.group(3):>5s} med {m.group(4):>8s} max {m.group(5):>8s} viol {m.group(7):>4s} L {m.group(6)}")
            viol += int(m.group(7))
        elif re.match(r"\s+E\d+: no measurable", l):
            R("  " + l.strip()[:90])
    pcp = open(os.path.join(rd, "pcp_count.txt")).read() if os.path.exists(os.path.join(rd, "pcp_count.txt")) else ""
    R("--- traffic classes in the tagged capture"); R(pcp.strip()[:400])
    if re.search(r"PCP 7\s+HB/ACK\s+[1-9]", pcp) or re.search(r"PCP 6\s+HB/ACK\s+[1-9]", pcp): reasons.append("control traffic in a scheduled class")
    verdict = "VALID" if not reasons else "INVALID"
    R(f"=== {verdict}" + (": " + "; ".join(reasons) if reasons else "") + f"  (chain violations total {viol})")
    rep.close()
    print("report:", os.path.join(rd, "report.txt"))
    return verdict == "VALID"


# ---------------------------------------------------------------------------------------------- restore
def restore(tag):
    o = sh(ES1, f"cd {D1}; {PY1} tools/disable_gates.py big2_deploy/gcl.json 2>&1 | tail -1; sudo -n bash big2_deploy/host_tas_cnc.sh off 2>&1 | tail -1; "
                f"sudo -n bash big2_deploy/tsn_q7_cnc.sh del | tail -1", timeout=300)
    print(o)
    for h, host in (("es2", ES2), ("rs", ES3)):
        print(sh(host, f"cd {D23}; bash host_tas_{h}.sh off 2>&1 | tail -1; bash tsn_q7_{h}.sh del | tail -1", timeout=300))
    time.sleep(50)
    with cf.ThreadPoolExecutor(3) as ex:
        fut = {n: ex.submit(sh, h, ("sudo -n " if h == ES1 else "") + "tsn-gptp verify 45 2>&1 | tail -1; tc qdisc show dev enp1s0 | head -1 | awk '{print $2}'; tc filter show dev enp1s0 egress | grep -c skbedit", 150)
               for n, h in (("cnc", ES1), ("es2", ES2), ("rs", ES3))}
        res = {n: f.result() for n, f in fut.items()}
    ok = True
    for n, v in res.items():
        ok &= step(f"{n} restored", "PASS" in v and "mqprio" in v and v.split()[-1] == "0", v.replace("\n", " ")[-80:])
    g = sh(ES1, f"cd {D1}; {PY1} /home/ubuntu/gcl_verify.py big2_deploy/gcl.json 2>&1 | grep -c 'GatesEnabled: *NO'")
    ok &= step("switch gates disabled", g.strip() == str(len(json.load(open(os.path.join(HERE, 'deploy', tag, 'gcl.json')))["ports"])), g.strip())
    print("RESTORE", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "make":
        ok = make(sys.argv[2], *(sys.argv[3:4] or ["2cores"]))
    elif cmd == "deploy":
        ok = deploy(sys.argv[2])
    elif cmd == "run":
        ok = run(sys.argv[2], int(sys.argv[3]), sys.argv[4])
    elif cmd == "restore":
        ok = restore(sys.argv[2])
    else:
        print(__doc__); ok = False
    sys.exit(0 if ok else 1)
