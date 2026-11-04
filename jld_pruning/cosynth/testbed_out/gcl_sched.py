#!/usr/bin/env python3
"""Install the class-6 gate windows derived from a schedule on the DE-IP switches (several windows per cycle).
Derived from tools/gcl_window.py (same base-time rule, same masks).  Run on ES1 with the conda python.

  gcl_sched.py install <windows.json>     windows.json: {"cycle_us": 5000, "ports": {"192.168.0.8:sw0p4": [[a_us,b_us], ...], ...}}
  gcl_sched.py show    <windows.json>
  gcl_sched.py allopen <windows.json>

Rules: cycle <= 16 ms (DE-IP SupportedCycleMax); every interval a multiple of 320 ns; class 6 open only inside the
windows (mask 0xFF), every other class always open (mask 0xBF) so that ARP / gPTP / management never wait.
Base time = next multiple of the cycle on the TAI axis, >= 3 s ahead (coincides with the hosts' t0 grid).
Touch the switches ONE AT A TIME with a pause (their management CPUs are weak).
"""
import json, socket, sys, time
import paramiko
from fractions import Fraction

UTC_TAI = 37
TICK_NS = 320


def run(ip, cmd):
    sock = socket.create_connection((ip, 22), timeout=5)
    t = paramiko.Transport(sock); t.start_client(timeout=5); t.auth_none("root")
    ch = t.open_session(); ch.settimeout(30); ch.exec_command(cmd); out = b""
    while True:
        d = ch.recv(65536)
        if not d:
            break
        out += d
    t.close()
    return out.decode(errors="replace")


def show(ip, port):
    return run(ip, f"tsntool st show {port} | egrep 'GatesEnabled|OperCycleTime:|OperControlListLength|OperBaseTime' | tr -s ' ' | tr '\\n' ' '; echo; tsntool st rdocl {port} | tr -s ' ' | tr '\\n' ';'")


def round_tick(ns):
    return (ns // TICK_NS) * TICK_NS


def _merge(windows_us):
    wins = sorted((round_tick(a * 1000), round_tick(b * 1000)) for a, b in windows_us)
    merged = []
    for a, b in wins:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def entries(cycle_us, windows):
    """gate list for one port.  `windows` is either a list of [a_us, b_us] (class 6 only; class 7 always open, the
    2026-10-19 morning format) or {"6": [...], "7": [...]} (two scheduled classes).  Classes 0-5 are always open
    (0x3F); bit 6 / bit 7 are set while the class's windows are open; consecutive equal states are merged."""
    cyc = cycle_us * 1000
    if isinstance(windows, list):
        windows = {"6": windows, "7": [[0, cycle_us]]}
    opens = {int(c): _merge(ws) for c, ws in windows.items()}
    for ws in opens.values():
        for a, b in ws:
            assert 0 <= a < b <= cyc, (a, b, cyc)
    bounds = sorted({0, cyc} | {x for ws in opens.values() for a, b in ws for x in (a, b)})
    states = []
    for t0, t1 in zip(bounds, bounds[1:]):
        mask = 0x3F
        for c, ws in opens.items():
            if any(a <= t0 < b for a, b in ws):
                mask |= 1 << c
        if states and states[-1][1] == mask:
            states[-1][0] += t1 - t0
        else:
            states.append([t1 - t0, mask])
    cfg = [f"sgs {d} 0x{m:02X}" for d, m in states]
    assert sum(int(x.split()[1]) for x in cfg) == cyc
    return cfg


def main():
    mode, spec = sys.argv[1], json.load(open(sys.argv[2]))
    cycle_us, ports = spec["cycle_us"], spec["ports"]
    assert cycle_us <= 16000 and 100000 % cycle_us == 0
    if mode == "show":
        for tgt in ports:
            ip, port = tgt.split(":")
            print(tgt, show(ip, port))
            time.sleep(2)
        return
    if mode == "allopen":
        for tgt in ports:
            ip, port = tgt.split(":")
            out = run(ip, f"cd /home/root && printf 'sgs {cycle_us*1000} 0xFF\\n' > ALLOPEN.cfg && tsntool st wrcl {port} ALLOPEN.cfg && tsntool st configure 0.0 1/1000 0 {port}; echo rc=$?")
            print(tgt, "all-open:", out.strip())
            time.sleep(2)
        return
    assert mode == "install"
    cycle_ns = cycle_us * 1000
    fr = Fraction(cycle_us, 1000000)
    frac = f"{fr.numerator}/{fr.denominator}"
    now_tai_ns = int((time.time() + UTC_TAI) * 1e9)
    base_ns = ((now_tai_ns + 3_000_000_000) // cycle_ns + 1) * cycle_ns
    base_str = f"{base_ns // 1000000000}.{base_ns % 1000000000:09d}"
    for tgt, wins in ports.items():
        ip, port = tgt.split(":")
        cfg = entries(cycle_us, wins)
        name = f"SCHED_{port}_{cycle_us}.cfg"
        out = run(ip, f"cd /home/root && printf '{chr(10).join(cfg)}\\n' > {name} && tsntool st wrcl {port} {name} && tsntool st configure {base_str} {frac} 0 {port}; echo rc=$?")
        print(f"{tgt}: {len(cfg)} entries, windows {wins} us of every {cycle_us} us, base TAI {base_str}: {out.strip()}")
        time.sleep(3)


if __name__ == "__main__":
    main()
