#!/usr/bin/env python3
"""BIG3 testbed pipeline (10-23): the BIG2 pipeline (big2/tb.py: deploy / run / restore unchanged) with its own make.

  python tb3.py make <tag>            tb_big3_nocheck.json (big3_instance.py) -> deploy/<tag>/ (json, run table, GCL
                                      1-ms cycle, cfg, rules, host shapers) + manifest.json
  python tb3.py deploy|run|restore    = big2/tb.py with HERE = this folder
"""
import hashlib, json, os, shutil, subprocess, sys, time
os.environ["BIG3"] = "1"          # ES2 participant indices + 100, big-message DDS configs (testbed_pipeline / make_cfg)
HERE = os.path.dirname(os.path.abspath(__file__))              # testbed_out/big3
OUT = os.path.dirname(HERE)                                      # testbed_out
sys.path.insert(0, os.path.join(OUT, "big2")); sys.path.insert(0, os.path.dirname(OUT))
import tb                                                        # noqa: E402  (big2/tb.py)
tb.HERE = HERE
# BIG3 has no veh->sf flow: the BIG2 gate-map / phase probes keyed on it are skipped (the GCL read-back still runs)
tb.gate_map = lambda tag, R=print: (True, ["gate map probe skipped for BIG3 (no f_veh_sf hop to key on)"])
tb.probe = lambda: [0.0]
# 10-25: filtered captures (first IP fragments of data ports only) analysed directly from the pcap (tb.py knobs)
tb.CAP_SCRIPT = "run_tb3_cap.sh"
tb.ANALYZE_EXTRA = "--pcap" + (" --lap=2,5" if os.environ.get("BIG3_GROUPED") else "")   # 10-25 (plan 7.1 D): lap 2 only
import testbed_pipeline as tp                                    # noqa: E402

HOSTS = ("cnc", "es2", "rs")


def make(tag, src=os.path.join(OUT, os.environ.get("BIG3_SRC", "tb_big3_nocheck.json"))):
    dep = os.path.join(HERE, "deploy", tag)
    os.makedirs(os.path.join(dep, "cfg"), exist_ok=True)
    log = open(os.path.join(dep, "make_log.txt"), "w")
    pj = json.load(open(src))
    pj["participant_index"] = tp.PARTICIPANT_INDEX
    pj["entries"] = {f"{e}|{l}": k for e, k, l in pj["jlds"]}
    pj["bag_rate"] = float(os.environ.get("BIG3_BAG_RATE", "1.0"))     # 10-28: bag replay rate (export_big3 bag row; analyze_cap lap length)
    json.dump(pj, open(os.path.join(dep, "tb.json"), "w"), indent=1)
    r = subprocess.run([sys.executable, os.path.join(HERE, "export_big3.py"), os.path.join(dep, "tb.json"), os.path.join(dep, "tb.csv")],
                       capture_output=True, text=True)
    log.write(r.stdout + r.stderr)
    if not tb.step("run table", r.returncode == 0, r.stdout.strip()[-80:]):
        return False
    env = dict(os.environ, TB_OUT=dep)
    for args in (["make_gcl.py", os.path.join(dep, "tb.json"), os.path.join(dep, "gcl.json"), "--cycle=1000", "--hostshaped",
                  "--early=150", "--late=250"], ["make_cfg.py", os.path.join(dep, "tb.json")], ["make_host_tas.py", os.path.join(dep, "tb.json")]):
        rr = subprocess.run([sys.executable, *args], cwd=OUT, capture_output=True, text=True, env=env, timeout=600)
        log.write(rr.stdout + rr.stderr)
        if not tb.step(args[0], rr.returncode == 0, (rr.stdout.strip().splitlines()[-1][:100] if rr.stdout.strip() else rr.stderr[-200:])):
            return False
    rules = {h: sum(1 for l in open(os.path.join(dep, f"tsn_q7_{h}.sh")) if l.startswith("tc filter add") and "skbedit" in l) for h in HOSTS}
    core, link = {}, {}
    H = 100000
    for t, v in pj["tasks"].items():
        core[v["cu"]] = core.get(v["cu"], 0) + (H // v["T"]) * v["C"]
    for f in pj["flows"].values():
        for l in f["route"]:
            link[l] = link.get(l, 0) + (H // pj["tasks"][f["src"]]["T"]) * f["length"]
    man = {"tag": tag, "made": time.strftime("%Y-%m-%d %H:%M:%S"), "placement": "big3", "args": ["--nocheck"],
           "guard_us": int(os.environ.get("BIG3_GUARD", 1000)), "alpha": pj.get("alpha"),
           "tasks": len(pj["tasks"]), "flows": len(pj["flows"]), "chains": len(pj["chains"]), "jlds": len(pj["jlds"]),
           "core_load_wcet": {k: round(v / H, 3) for k, v in sorted(core.items())},
           "max_link_load": round(max(link.values()) / H, 4), "rules": rules,
           "md5": {f: tb.md5(os.path.join(dep, f)) for f in ("tb.json", "tb.csv", "gcl.json")}}
    json.dump(man, open(os.path.join(dep, "manifest.json"), "w"), indent=1)
    tb.step("manifest", True, json.dumps({k: man[k] for k in ("core_load_wcet", "max_link_load", "rules", "jlds")}))
    g = json.load(open(os.path.join(dep, "gcl.json")))
    for p, byq in sorted(g["ports"].items()):
        print(f"   {p:22s} " + "  ".join(f"c{c}: open {sum(b - a for a, b in ws) / g['cycle_us'] * 100:5.1f}%" for c, ws in sorted(byq.items())))
    print("deploy folder:", dep)
    return True


def clean_hosts():
    """kill leftover launchers / ROS processes of the previous run on the three hosts (the BIG2 pipeline only kills tt_load)"""
    print("ES1", tb.sh(tb.ES1, "pkill -f 'bash /home/ubuntu/run_tb'; pkill -f run_dag_exp; pkill -f 'tools/run_table'; sudo -n pkill -x tcpdump; "
                              "docker exec ttdev bash -c 'pkill -9 -x tt_load; pkill -9 -f ros-arg[s]'; sleep 1; echo leftovers $(pgrep -fc 'run_tb|run_dag|run_table')").strip()[-40:])
    for host in (tb.ES2, tb.ES3):
        print(host, tb.sh(host, "docker exec ttdev bash -c 'pkill -9 -f \"ros2 bag play\"; pkill -9 -f big3_env.sh; pkill -9 -f logging_simulator.launch; "
                                "pkill -9 -f component_container; pkill -9 -f /opt/autoware/lib/; pkill -9 -x tt_load; pkill -9 -f ros-arg[s]; pkill -9 -f \"ros2 ba[g]\"; "
                                "pkill -9 -f \"ros2 launc[h]\"; pkill -9 -f /opt/ros/humbl[e]; pkill -9 -f /opt/autowar[e]; sleep 2; pkill -9 -f ros-arg[s]; "
                                "chmod +x /ws/chain_node.sh /ws/big3_env.sh 2>/dev/null; sleep 1; echo leftovers $(pgrep -fc ros-arg[s]) $(pgrep -fc /opt/autowar[e])'").strip()[-60:])


def deploy3(tag):
    import clean_testbed
    if not clean_testbed.clean():
        print("hosts not clean, refusing to deploy"); return False
    return tb.deploy(tag)


def run3(tag, secs, TAG):
    import clean_testbed
    if not clean_testbed.clean():
        print("hosts not clean, refusing to run"); return False
    """BIG3: the environment roles (rosbag player on ES3, Autoware launch on ES2) are not tt_load processes, so the
    launcher's stale-process kill does not catch them; kill them here before the run (TBBIG3_3: a bag player of the
    previous run was still looping, the new one failed on its fixed DDS port)."""
    print("ES1", tb.sh(tb.ES1, "pkill -f 'bash /home/ubuntu/run_tb'; pkill -f run_dag_exp; pkill -f 'tools/run_table'; sudo -n pkill -x tcpdump; "
                              "docker exec ttdev bash -c 'pkill -9 -x tt_load; pkill -9 -f ros-arg[s]'; sleep 1; echo leftovers $(pgrep -fc 'run_tb|run_dag|run_table')").strip()[-40:])
    for host in (tb.ES2, tb.ES3):
        print(host, tb.sh(host, "docker exec ttdev bash -c 'pkill -9 -f \"ros2 bag play\"; pkill -9 -f big3_env.sh; pkill -9 -f logging_simulator.launch; "
                                "pkill -9 -f component_container; pkill -9 -f /opt/autoware/lib/; pkill -9 -x tt_load; pkill -9 -f ros-arg[s]; pkill -9 -f \"ros2 ba[g]\"; chmod +x /ws/chain_node.sh /ws/big3_env.sh 2>/dev/null; "
                                "sleep 1; echo leftovers $(pgrep -c -f /opt/autoware/lib/)'").strip()[-60:])
    rd = os.path.join(HERE, "runs", TAG); os.makedirs(rd, exist_ok=True)
    # GID map (10-24): `ros2 topic info -v` on ES2 at +300 s lists every publisher's GID with its node name; analyze_cap
    # uses it to match a flow's stream to its PRODUCER exactly (two producers to one consumer at 10 Hz and similar
    # size were confused: sf/pred/t2a in TBBIG3_15..17)
    import threading
    def gid_dump():
        # two attempts: +300 s and +560 s (the later one has more publishers matched); 10-25 (plan 7.1 D) short runs: once,
        # at 55 % of the run (the bag starts after the discovery check, ~30-60 s, and lap 2 ends ~60 s later)
        for delay in ((300, 260) if secs >= 600 else (int(secs * 0.55),)):
            time.sleep(delay)
            cmd = ("docker exec ttdev bash -c 'source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash 2>/dev/null; "
                   "CYCLONEDDS_URI=file:///ws/cfg/diag.xml python3 /ws/gid_dump.py 25 > /tmp/gid_map_es2.txt 2>/tmp/gid_dump.err; cat /tmp/gid_dump.err; wc -l /tmp/gid_map_es2.txt'")
            try:
                print("gid dump:", tb.sh(tb.ES2, cmd, timeout=900).strip()[-120:])
                # into the run dir on ES1 right away, so that the on-host analysis at the end of the run can use it
                tb.sh(tb.ES2, "docker cp ttdev:/tmp/gid_map_es2.txt /tmp/gid_map_es2.txt")   # written inside the container (TBBIG3_22)
                tb.get(tb.ES2, "/tmp/gid_map_es2.txt", os.path.join(rd, "gid_map_es2.txt"))
                tb.sh(tb.ES1, f"mkdir -p {tb.D1}/logs/dag/{TAG}")
                tb.put(os.path.join(rd, "gid_map_es2.txt"), tb.ES1, f"{tb.D1}/logs/dag/{TAG}/gid_map_es2.txt")
                print("gid map on ES1")
            except Exception as e:
                print("gid dump failed:", e)
    th = threading.Thread(target=gid_dump, daemon=True); th.start()
    # optional (10-25): topic rates seen on ES1 at +330 s (PROBE_ES1="topic topic ..."), e.g. the planner trajectories
    def es1_probe():
        time.sleep(330)
        try:
            o = tb.sh(tb.ES1, "docker exec ttdev bash -c 'source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash 2>/dev/null; "
                              f"PROBE_CFG=/exp/distributed_tt/cfg/diag.xml timeout 60 python3 /exp/distributed_tt/tools/topic_probe.py 10 {os.environ['PROBE_ES1']} 2>&1 | grep -v Warn'", timeout=90)
            open(os.path.join(rd, "probe_es1.txt"), "w").write(o)
            print("ES1 topic probe:")
            print(o.strip())
        except Exception as e:
            print("ES1 probe failed:", e)
    if os.environ.get("PROBE_ES1"):
        threading.Thread(target=es1_probe, daemon=True).start()
    def es3_probe():         # 10-25: what ES3 actually receives (pv's trajectories: 6.5 Hz on ES1, ~8 % complete in the capture)
        time.sleep(340)
        try:
            o = tb.sh(tb.ES3, "docker exec ttdev bash -c 'source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash 2>/dev/null; "
                              f"PROBE_CFG=/ws/cfg/diag.xml timeout 60 python3 /ws/topic_probe.py 10 {os.environ['PROBE_ES3']} 2>&1 | grep -v Warn'", timeout=90)
            open(os.path.join(rd, "probe_es3.txt"), "w").write(o)
            print("ES3 topic probe:")
            print(o.strip())
        except Exception as e:
            print("ES3 probe failed:", e)
    if os.environ.get("PROBE_ES3"):
        threading.Thread(target=es3_probe, daemon=True).start()
    def es2_stamp():        # 10-25: header stamps / arrival pattern of the occupancy-grid inputs on ES2 (read-only diagnosis)
        time.sleep(330)
        try:
            o = tb.sh(tb.ES2, "docker exec ttdev bash -c 'source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash 2>/dev/null; "
                              f"PROBE_CFG=/ws/cfg/obs.xml timeout 70 python3 /ws/stamp_probe.py 20 {os.environ['STAMP_ES2']} 2>&1 | grep -v Warn'", timeout=100)
            open(os.path.join(rd, "stamp_es2.txt"), "w").write(o)
            print("ES2 stamp probe:")
            print(o.strip())
        except Exception as e:
            print("ES2 stamp probe failed:", e)
    if os.environ.get("STAMP_ES2"):
        threading.Thread(target=es2_stamp, daemon=True).start()
    def es2_ss():           # 10-25: per-socket UDP drop counters on ES2 at +300 s (read-only; which reader loses clouds)
        time.sleep(300)
        try:
            o = tb.sh(tb.ES2, "nstat -az UdpRcvbufErrors UdpInErrors 2>/dev/null | tail -2; ss -uamp 2>/dev/null", timeout=60)
            open(os.path.join(rd, "ss_es2.txt"), "w").write(o)
            import re as _re
            lines = o.splitlines()
            print("ES2 UDP sockets with drops at +300 s:")
            for a, b in zip(lines, lines[1:]):
                m = _re.search(r"skmem:\(.*?rb(\d+).*?d(\d+)\)", b)
                if m and int(m.group(2)) > 0:
                    port = a.split()[3] if len(a.split()) > 3 else "?"
                    who = _re.search(r'users:\(\("([^"]+)",pid=(\d+)', a)
                    print(f"  {port:22s} rb {int(m.group(1)) >> 20} MB  drops {m.group(2):>8s}  {who.group(1) + ' ' + who.group(2) if who else ''}")
            print("\n".join(lines[:2]))
        except Exception as e:
            print("ES2 ss failed:", e)
    if os.environ.get("SS_ES2"):
        threading.Thread(target=es2_ss, daemon=True).start()
    def net_counters():     # 10-25: IP reassembly / UDP / NIC drop counters on ES2 and ES3 at +60 s and +420 s (read-only)
        cmd = ("nstat -az IpReasmReqds IpReasmOKs IpReasmFails IpReasmTimeout UdpRcvbufErrors UdpInErrors 2>/dev/null | tail -6; "
               "ethtool -S enp1s0 2>/dev/null | grep -iE 'drop|miss|no_buf|fifo|err' | grep -v ': 0$'")
        snaps = {}
        for at in (60, 420):
            time.sleep(at - (60 if at == 420 else 0))
            for name, host in (("es2", tb.ES2), ("rs", tb.ES3)):
                try:
                    snaps[(name, at)] = tb.sh(host, cmd, timeout=60)
                except Exception as e:
                    snaps[(name, at)] = f"failed: {e}"
        lines = []
        for name in ("es2", "rs"):
            a = dict(l.split()[:2] for l in snaps[(name, 60)].splitlines() if len(l.split()) >= 2 and not l.startswith("failed"))
            b = dict(l.split()[:2] for l in snaps[(name, 420)].splitlines() if len(l.split()) >= 2 and not l.startswith("failed"))
            for k in b:
                try:
                    d = int(b[k]) - int(a.get(k, b[k]))
                except ValueError:
                    continue
                if d:
                    lines.append(f"  {name} {k.rstrip(':'):28s} +{d} in 360 s")
        o = "\n".join(lines) or "  no counter changed"
        open(os.path.join(rd, "net_counters.txt"), "w").write(o + "\n\n" + "\n".join(f"{k}: {v}" for k, v in snaps.items()))
        print("network counters (+60 s -> +420 s):")
        print(o)
    if os.environ.get("NET_ES2"):
        threading.Thread(target=net_counters, daemon=True).start()
    def frag_es2():         # 10-25: are ES3's cloud datagrams complete on the wire at ES2? (read-only, +300 s, 10 s)
        time.sleep(300)
        try:
            tx = "ip -s -s link show enp1s0 | awk '/TX:/{getline; print $2}'"
            a = tb.sh(tb.ES3, tx, timeout=30).strip()
            o = tb.sh(tb.ES2, "rm -f /tmp/frag.pcap; timeout 10 tcpdump -i enp1s0 -s 64 -w /tmp/frag.pcap 'src host 192.168.0.11' 2>&1 | tail -2; "
                              "python3 /home/pwh24004/frag_check.py /tmp/frag.pcap 192.168.0.11", timeout=90)
            b = tb.sh(tb.ES3, tx, timeout=30).strip()
            msg = f"ES3 TX packets during the window: {int(b) - int(a)} (incl. ~2 s of ssh overhead)\n{o}"
        except Exception as e:
            msg = f"frag check failed: {e}"
        open(os.path.join(rd, "frag_es2.txt"), "w").write(msg)
        print("ES3 -> ES2 fragment check (+300 s, 10 s):")
        print(msg)
    if os.environ.get("FRAG_ES2"):
        threading.Thread(target=frag_es2, daemon=True).start()
    ok = tb.run(tag, secs, TAG)
    th.join(timeout=600)
    try:    # the BIG2 run() packs cnc + rs logs only; BIG3 schedules 38 nodes on ES2
        tb.sh(tb.ES1, f"cd {tb.D1}/logs/dag && tar czf /home/ubuntu/{TAG}_es2.tgz {TAG}/es2 2>/dev/null; echo ok")
        tb.get(tb.ES1, f"/home/ubuntu/{TAG}_es2.tgz", os.path.join(rd, f"{TAG}_es2.tgz"))
        subprocess.run(["tar", "xzf", f"{TAG}_es2.tgz", "--strip-components=1"], cwd=rd)
        os.remove(os.path.join(rd, f"{TAG}_es2.tgz"))
        print("es2 logs fetched:", len(os.listdir(os.path.join(rd, "es2"))), "files")
    except Exception as e:
        print("es2 log fetch failed:", e)
    # BIG3 completion criterion (the BIG2 verdict needs vehicle laps): all chains measured, flows >= 90 %, GID-matched
    v = subprocess.run([sys.executable, os.path.join(HERE, "big3_verdict.py"), rd, os.path.join(HERE, "deploy", tag, "tb.json")],
                       capture_output=True, text=True)
    open(os.path.join(rd, "verdict_big3.txt"), "w").write(v.stdout + v.stderr)
    print(v.stdout[-3000:] + v.stderr[-500:])
    return v.returncode == 0


def quick(tag, secs, TAG):
    """debug iteration without captures / preflight / analysis: start the table on the three hosts for `secs` s, fetch the
    job CSVs + node logs into runs/<TAG>/ and print per-node processing counts.  ~secs + 100 s."""
    import clean_testbed
    if not clean_testbed.clean():
        print("hosts not clean, refusing to run"); return False
    rd = os.path.join(HERE, "runs", TAG); os.makedirs(rd, exist_ok=True)
    o = tb.sh(tb.ES1, f"cd {tb.D1}; mkdir -p logs/big2; bash /home/ubuntu/run_tb.sh {tag} {TAG} {secs} > logs/big2/{TAG}.out 2>&1; "
                      f"cd logs/dag && tar czf /home/ubuntu/{TAG}.tgz {TAG}/*.csv {TAG}/*.log {TAG}/rs {TAG}/es2 2>/dev/null; echo TAR=$?", timeout=secs + 400)
    print(o.strip()[-80:])
    tb.get(tb.ES1, f"/home/ubuntu/{TAG}.tgz", os.path.join(rd, f"{TAG}.tgz"))
    subprocess.run(["tar", "xzf", f"{TAG}.tgz", "--strip-components=1"], cwd=rd); os.remove(os.path.join(rd, f"{TAG}.tgz"))
    import csv, glob
    print(f"{'node':12s} {'jobs':>5s} {'exec med':>9s} {'p90':>7s} {'max':>7s} {'late max':>9s}")
    for f in sorted(glob.glob(os.path.join(rd, "*.csv")) + glob.glob(os.path.join(rd, "rs", "*.csv")) + glob.glob(os.path.join(rd, "es2", "*.csv"))):
        try:
            rows = list(csv.DictReader(open(f)))
            v = sorted((int(x["end_ns"]) - int(x["start_ns"])) / 1e6 for x in rows if x.get("end_ns"))
            late = max((int(x["start_ns"]) - int(x["planned_ns"])) / 1e6 for x in rows)
            print(f"{os.path.basename(f)[:-4]:12s} {len(v):5d} {v[len(v)//2]:9.2f} {v[int(len(v)*.9)]:7.2f} {v[-1]:7.1f} {late:9.1f}")
        except Exception:
            pass
    return True


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "make":
        ok = make(sys.argv[2])
    elif cmd == "deploy":
        ok = deploy3(sys.argv[2])
    elif cmd == "run":
        ok = run3(sys.argv[2], int(sys.argv[3]), sys.argv[4])
    elif cmd == "clean":
        import clean_testbed
        ok = clean_testbed.clean("--check" in sys.argv)
    elif cmd == "quick":
        ok = quick(sys.argv[2], int(sys.argv[3]), sys.argv[4])
    elif cmd == "restore":
        ok = tb.restore(sys.argv[2])
    else:
        print(__doc__); ok = False
    sys.exit(0 if ok else 1)
