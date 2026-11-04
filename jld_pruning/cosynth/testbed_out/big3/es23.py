#!/usr/bin/env python3
"""es23.py <tag> <secs> <TAG> [probe_s,...]   (local) -- ES2 + ES3 only debug run, for when ES1 is unreachable
(10-25: ES1's Tailscale SSH asked for an interactive re-authentication in the middle of the night).
Cleans ES2/ES3 like clean_testbed, starts run_table.py for es2 and rs with the deployed table /ws/tables/<tag>.csv
(LOGDIR=/ws/logs/<TAG>), takes udp_probe.sh snapshots on ES2 at the given seconds, waits, fetches the job CSVs and
node logs into runs/<TAG>/{es2,rs}/ and prints onset.py.  Nothing on ES1 runs (no planners, no map loader on ES1);
switch GCL / host shapers / PTP are left as deployed."""
import os, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "big2")); sys.path.insert(0, HERE)
import tb, clean_testbed as ct

tag, secs, TAG = sys.argv[1], int(sys.argv[2]), sys.argv[3]
probe_at = [int(x) for x in sys.argv[4].split(",")] if len(sys.argv) > 4 else [100, 190, 290]
HOSTS = (("ES2", tb.ES2, "es2"), ("ES3", tb.ES3, "rs"))
rd = os.path.join(HERE, "runs", TAG); os.makedirs(rd, exist_ok=True)


def clean():
    ok = True
    for name, host, _ in HOSTS:
        tb.sh(host, f"docker exec ttdev bash -c \"{ct.KILL_CONTAINER}\"; {ct.KILL_HOST.format(sudo='')}; true", timeout=120)
        o = tb.sh(host, f"docker exec ttdev bash -c \"{ct.CHECK_CONTAINER}\"; {ct.CHECK_HOST}", timeout=60)
        kv = dict(l.split("=", 1) for l in o.splitlines() if "=" in l and l.split("=")[0] in ("PROCS", "PORTS", "HPROCS"))
        c = kv.get("PROCS") == "0" and kv.get("PORTS") == "0"
        ok &= c
        print(f"[{'CLEAN' if c else 'DIRTY'}] {name}: ros processes {kv.get('PROCS')}, DDS ports {kv.get('PORTS')}", flush=True)
    return ok


if not clean():
    print("ES2/ES3 not clean, refusing to run"); sys.exit(1)
for name, host, key in HOSTS:
    tb.sh(host, f"docker exec ttdev bash -c 'chmod +x /ws/chain_node.sh /ws/big3_env.sh; rm -rf /ws/logs/{TAG}; mkdir -p /ws/logs/{TAG}'")
t0 = time.time()
for name, host, key in HOSTS:
    tb.sh(host, f"docker exec -d ttdev bash -c 'cd /ws; source /opt/autoware/setup.bash; WS=/ws LOGDIR=/ws/logs/{TAG} python3 /ws/run_table.py "
                f"/ws/tables/{tag}.csv {key} {secs} > /ws/logs/{TAG}/run_table_{key}.log 2>&1'")
print(f"started es2 + rs tables at {time.strftime('%H:%M:%S')}", flush=True)
probes = []
def probe():
    for at in probe_at:
        time.sleep(max(0, at - (time.time() - t0)))
        try:
            probes.append(tb.sh(tb.ES2, f"bash /home/pwh24004/big2_deploy/sample/udp_probe.sh +{at}s 2>&1 | head -6", timeout=60).strip())
            if os.environ.get("TFPROBE"):     # cloud stamp vs newest map->base_link (tf_probe.py)
                probes.append(tb.sh(tb.ES2, "docker exec ttdev bash -c 'source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash 2>/dev/null; "
                                            "timeout 60 python3 /ws/tf_probe.py 15 2>&1 | grep -v Warn'", timeout=90).strip())
            if os.environ.get("TOPICS"):      # rate of each listed topic, seen from ES2 (topic_probe.py)
                probes.append(tb.sh(tb.ES2, "docker exec ttdev bash -c 'source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash 2>/dev/null; "
                                            f"timeout 60 python3 /ws/topic_probe.py 10 {os.environ['TOPICS']} 2>&1 | grep -v Warn'", timeout=90).strip())
        except Exception as e:
            probes.append(f"probe +{at}s failed: {e}")
th = threading.Thread(target=probe, daemon=True); th.start()
time.sleep(max(0, secs + 90 - (time.time() - t0)))      # run_table adds env3 / bag delays; tt_load runs secs + 10
th.join(timeout=60)
open(os.path.join(rd, "probes.txt"), "w").write("\n".join(probes) + "\n")
print("\n".join(probes))
for name, host, key in HOSTS:
    tmp = f"/home/pwh24004/{TAG}_{key}.tgz"
    tb.sh(host, f"docker exec ttdev bash -c 'cd /ws/logs && tar czf /tmp/{TAG}_{key}.tgz {TAG}'; docker cp ttdev:/tmp/{TAG}_{key}.tgz {tmp}", timeout=300)
    tb.get(host, tmp, os.path.join(rd, f"{key}.tgz"))
    os.makedirs(os.path.join(rd, key), exist_ok=True)
    subprocess.run(["tar", "xzf", f"{key}.tgz", "-C", key, "--strip-components=1"], cwd=rd)
    os.remove(os.path.join(rd, f"{key}.tgz"))
    print(f"{key}: {len(os.listdir(os.path.join(rd, key)))} files", flush=True)
subprocess.run([sys.executable, os.path.join(HERE, "onset.py"), rd])
