#!/usr/bin/env python3
"""clean_testbed.py [--check]   (local; also `python tb3.py clean`)
Kill EVERY leftover of a previous run on the three hosts and VERIFY that nothing is left:
  in the ttdev container : tt_load, dag_driver, the rosbag player, the Autoware environment launch (ros2 launch python
                           process + every node it spawned), component containers, any process with --ros-args or
                           /opt/autoware or /opt/ros in its command line
  on the host            : run_tb*.sh, run_dag_exp.sh, run_table.py, tcpdump, probe senders (phase_sweep, inrun_probe,
                           cm_sender, burst_sender, phase_flood)
Verification = process counts AND the UDP ports 7400-7999 (DDS participants) bound inside the container; a leftover
participant keeps a port and makes the next run's fixed-index node fail ("failed to create unicast sockets").
Exit status 0 only when all three hosts are clean.  --check only verifies, kills nothing.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "big2"))
import tb

HOSTS = (("ES1", tb.ES1, True), ("ES2", tb.ES2, False), ("ES3", tb.ES3, False))
# [x] in the patterns keeps pkill from matching the shell that runs the pkill itself
KILL_CONTAINER = ("pkill -9 -x tt_load; pkill -9 -x dag_driver; pkill -9 -f 'ros2 ba[g]'; pkill -9 -f 'ros2 launc[h]'; pkill -9 -f big3_en[v]; "
                  "pkill -9 -f logging_simulato[r]; pkill -9 -f component_containe[r]; pkill -9 -f ros-arg[s]; pkill -9 -f /opt/autowar[e]; "
                  "pkill -9 -f /opt/ros/humbl[e]; pkill -9 -f run_tabl[e]; pkill -9 -f ros2cli.daemo[n]; sleep 2; pkill -9 -f ros-arg[s]; pkill -9 -f /opt/autowar[e]; sleep 1")
KILL_HOST = ("pkill -9 -f 'bash /home/ubuntu/run_t[b]'; pkill -9 -f run_dag_ex[p]; pkill -9 -f run_tabl[e]; pkill -9 -f phase_swee[p]; "
             "pkill -9 -f inrun_prob[e]; pkill -9 -f cm_sende[r]; pkill -9 -f burst_sende[r]; pkill -9 -f phase_floo[d]; {sudo}pkill -x tcpdump; sleep 1")
CHECK_CONTAINER = ("echo PROCS=$(ps -eo stat,args | awk '$1 !~ /Z/' | grep -vE 'ps -e[o]|PROCS[=]|docker exe[c]' | grep -cE 'ros-arg[s]|/opt/autowar[e]|/opt/ros/humbl[e]|tt_loa[d]|dag_drive[r]|ros2 ba[g]|ros2 launc[h]|ros2cli.daemo[n]'); "
                   "echo PORTS=$(python3 -c 'import sys; print(sum(1 for l in open(\"/proc/net/udp\").readlines()[1:] if 7400 <= int(l.split()[1].split(\":\")[1], 16) < 8000))'); "
                   "echo ZOMBIES=$(ps -eo stat,comm | awk '$1 ~ /Z/ && $2 ~ /tt_load|ros2|python3/' | wc -l)")
CHECK_HOST = "echo HPROCS=$(pgrep -fc 'run_t[b]|run_dag_ex[p]|run_tabl[e]|phase_swee[p]|inrun_prob[e]|cm_sende[r]|burst_sende[r]|phase_floo[d]|tcpdum[p]')"


def clean(check_only=False):
    ok = True
    for name, host, sudo in HOSTS:
        s = "sudo -n " if sudo else ""
        if not check_only:
            tb.sh(host, f"docker exec ttdev bash -c \"{KILL_CONTAINER}\"; {KILL_HOST.format(sudo=s)}; true", timeout=120)
        o = tb.sh(host, f"docker exec ttdev bash -c \"{CHECK_CONTAINER}\"; {CHECK_HOST}", timeout=60)
        kv = dict(l.split("=", 1) for l in o.splitlines() if "=" in l and l.split("=")[0] in ("PROCS", "PORTS", "ZOMBIES", "HPROCS"))
        clean_host = kv.get("PROCS") == "0" and kv.get("PORTS") == "0" and kv.get("HPROCS") == "0"
        ok &= clean_host
        print(f"[{'CLEAN' if clean_host else 'DIRTY'}] {name}: container ros processes {kv.get('PROCS', '?')}, DDS ports bound {kv.get('PORTS', '?')}, "
              f"zombies {kv.get('ZOMBIES', '?')}, host run scripts/probes/tcpdump {kv.get('HPROCS', '?')}", flush=True)
    return ok


if __name__ == "__main__":
    sys.exit(0 if clean("--check" in sys.argv) else 1)
