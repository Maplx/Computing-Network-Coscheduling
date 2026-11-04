#!/usr/bin/env python3
"""es3_recover.py [--check]   (local) -- bring ES3 back after a host reboot (10-26: ES3 was rebooted at 13:13 with kernel
7.0.0-38; the ttdev container has restart policy `no` and the BIG3 sysctls are runtime-only, so both were gone).
  * docker start ttdev (idempotent), chmod +x the BIG3 scripts inside it
  * sysctl: net.ipv4.ipfrag_high_thresh 256 MB (Q16: 3-MB clouds in flight), net.core.rmem_max 32 MB / wmem_max 64 MB
    (TBBIG3_4: UDP receive-buffer errors) -- the values ES1 / ES2 carry
  * verify: container running, sysctl values, TSN IP 192.168.0.11, PTP services active, pm_latency.py present
--check only verifies.  Exit 0 only when everything is in place."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "big2"))
import tb

SYSCTL = {"net.ipv4.ipfrag_high_thresh": "268435456", "net.core.rmem_max": "33554432", "net.core.wmem_max": "67108864"}


def recover(check_only=False):
    if not check_only:
        print(tb.sh(tb.ES3, "docker start ttdev; sleep 2; docker exec ttdev chmod +x /ws/chain_node.sh /ws/big3_env.sh /ws/run_logsim.sh 2>/dev/null; "
                            + " ".join(f"sysctl -w {k}={v};" for k, v in SYSCTL.items()) + " echo applied", timeout=120).strip()[-300:])
    o = tb.sh(tb.ES3, "echo CONT=$(docker inspect ttdev --format '{{.State.Running}}'); "
                      + "; ".join(f"echo {k}=$(sysctl -n {k})" for k in SYSCTL) + "; "
                      "echo IP=$(ip -4 addr show enp1s0 | grep -c 192.168.0.11); echo PTP=$(systemctl is-active tsn-ptp4l tsn-phc2sys | grep -c active); "
                      "echo PM=$(ls /home/pwh24004/pm_latency.py 2>/dev/null | wc -l); echo WS=$(docker exec ttdev ls /ws/chain_node.sh /ws/wait_discovery.py 2>/dev/null | wc -l)", timeout=60)
    kv = dict(l.split("=", 1) for l in o.splitlines() if "=" in l)
    # ES3 holds the BIG3 launcher + the bag gate only; big3_env.sh (the Autoware environment) lives on ES2
    ok = kv.get("CONT") == "true" and all(kv.get(k) == v for k, v in SYSCTL.items()) and kv.get("IP") == "1" and kv.get("PTP") == "2" \
        and kv.get("PM") == "1" and kv.get("WS") == "2"
    print(f"[{'OK' if ok else 'NOT OK'}] ES3: " + " ".join(f"{k}={v}" for k, v in kv.items()))
    return ok


if __name__ == "__main__":
    sys.exit(0 if recover("--check" in sys.argv) else 1)
