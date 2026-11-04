"""split_wrap.py [restore]   (ES1, conda python: paramiko)
Hypothesis test (10-21 night): the installed gate lists have a class-6 window that spans the 10-ms cycle boundary (last
entry 0x7F + first entry 0x7F).  A synthetic class-6 flood shifts the class-7 gate phase by ~ -1.3 ms = the length of that
last entry, so the firmware may mishandle the wrap while class-6 frames are queued.  This re-installs the SAME lists on the
four ES3->ES1 ports with the last 10 us of the cycle closed for every class (0x3F), so no window spans the boundary.
`restore` re-installs the unmodified oper lists read back before the change (saved in /home/ubuntu/split_wrap_orig.json)."""
import json, os, socket, sys, time
import paramiko

PORTS = ["192.168.0.8:sw0p4", "192.168.0.6:sw0p5", "192.168.0.4:sw0p4", "192.168.0.2:sw0p2"]
SAVE = "/home/ubuntu/split_wrap_orig.json"
TAIL_NS = 9_920            # last 9.92 us of the cycle (31 x 320 ns tick): all gates closed; 10 us is not a tick multiple (rc=22)


def run(ip, cmd):
    sock = socket.create_connection((ip, 22), timeout=5); t = paramiko.Transport(sock); t.start_client(timeout=5); t.auth_none("root")
    ch = t.open_session(); ch.settimeout(60); ch.exec_command(cmd); out = b""
    while True:
        d = ch.recv(65536)
        if not d:
            break
        out += d
    t.close(); return out.decode(errors="replace")


def read_list(ip, port):
    out = run(ip, f"tsntool st rdocl {port} | tr -s ' '")
    ent = []
    for line in out.splitlines():
        p = line.split()
        if len(p) == 3 and p[0] == "sgs":
            ent.append((int(p[1]), p[2]))
    return ent


def install(ip, port, ent, name):
    cfg = "\\n".join(f"sgs {n} {m}" for n, m in ent) + "\\n"
    return run(ip, f"cd /home/root && printf '{cfg}' > {name} && tsntool st wrcl {port} {name} && tsntool st configure 0.0 1/100 0 {port}; echo rc=$?")


if len(sys.argv) > 1 and sys.argv[1] == "restore":
    orig = json.load(open(SAVE))
    for tgt in PORTS:
        ip, port = tgt.split(":")
        print(tgt, "restore:", install(ip, port, [tuple(e) for e in orig[tgt]], f"ORIG_{port}.cfg").strip()); time.sleep(2)
    sys.exit(0)

orig = {}
for tgt in PORTS:
    ip, port = tgt.split(":")
    ent = read_list(ip, port)
    orig[tgt] = ent
    assert sum(n for n, m in ent) == 10_000_000, (tgt, ent)
    last_n, last_m = ent[-1]
    new = ent[:-1] + [(last_n - TAIL_NS, last_m), (TAIL_NS, "0x3F")]
    print(tgt, f"{len(ent)} entries, last {last_n} {last_m} + first {ent[0][0]} {ent[0][1]} -> split; install:",
          install(ip, port, new, f"SPLIT_{port}.cfg").strip())
    time.sleep(2)
json.dump(orig, open(SAVE, "w"))
print("original lists saved to", SAVE)
for tgt in PORTS:
    ip, port = tgt.split(":")
    print(tgt, "now:", read_list(ip, port)[-3:])
