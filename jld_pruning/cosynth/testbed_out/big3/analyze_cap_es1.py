"""Measured reads, data ages and JLD realization from PASSIVE PACKET CAPTURES at the consumer hosts (no observers).

usage: python analyze_cap.py <logdir> <tb_big_jld.json>
Inputs: per node <role>_<host>.csv (job logs, PTP clock); cap_cnc.txt / cap_es2.txt / cap_rs.txt = `tcpdump -nn -tt -x`
of every UDP datagram that arrived at the host's TSN address during the run (run_tb_cap.sh, snaplen 160 B).
The RTPS header and the DATA / DATA_FRAG submessage are parsed from the hex dump: a message is identified by
(sender GUID prefix, writer entity id, sequence number); a fragmented sample is complete when all its fragments
have arrived (arrival = last fragment, send = first fragment); retransmissions (same sequence number) are ignored.
Every (consumer host, sender host, consumer participant port, writer id) is one stream; the streams are matched to
the flows of the schedule by the planned arrival phase in the hyperperiod and the message size.
A consumer job reads the latest message of the flow that arrived before its start; the producer job of a message is
the producer's job running when the first fragment was sent (last job started before it).  Local edges: the last
producer job that ended before the consumer started.  The harness publishes at the cycle start: its job is the
cycle of the arrival.
"""
import bisect, csv, json, math, os, re, sys

MS = 1_000_000
H_NS = 100 * MS
IP_HOST = {"192.168.0.10": "cnc", "192.168.0.12": "es2", "192.168.0.11": "rs"}
HOST_KEY = {"es1": "cnc", "es2": "es2", "es3": "rs"}
ROLE = {"track": "track", "pred": "pred", "cruise": "cruise", "vs": "vs", "pv": "pv", "ctrl": "ctrl", "gate": "gate2",
        "veh": "sim", "olf": "olf", "sf": "sf", "sd": "sd", "cv": "cv", "pe": "pe"}
ROLE_FILE = {"olf": "rs/olf_rs.csv", "track": "es2/track_es2.csv", "pred": "es2/pred_es2.csv", "cruise": "cruise_cnc.csv",
             "vs": "vs_cnc.csv", "pv": "pv_cnc.csv", "ctrl": "rs/ctrl_rs.csv", "gate": "rs/gate2_rs.csv", "veh": "rs/sim_rs.csv",
             "sf": "sf_cnc.csv", "sd": "sd_cnc.csv", "cv": "es2/cv_es2.csv", "pe": "rs/pe_rs.csv"}
CAP_FILE = {"cnc": "cap_cnc.txt", "es2": "cap_es2.txt", "rs": "cap_rs.txt"}
TRIM = 40
TIMER_DRIVEN = {"ctrl"}   # Autoware nodes that publish from a timer at every job (controller, ctrl_period 20 ms), not per input
DDS_RX = 25        # us, consumer-side DDS cost (testbed_pipeline.DDS_RX): planned availability = last hop arrival + length + DDS_RX
HDR_RE = re.compile(r"^(\d+\.\d+) IP (\d+\.\d+\.\d+\.\d+)\.(\d+) > (\d+\.\d+\.\d+\.\d+)\.(\d+): UDP, length (\d+)")


def rtps_data(payload):
    """(writer_id, seq, frag_start, frags_in_msg, frag_size, sample_size) of the first DATA/DATA_FRAG submessage, or None."""
    if len(payload) < 24 or payload[:4] != b"RTPS":
        return None
    i = 20
    while i + 4 <= len(payload):
        sid, flags = payload[i], payload[i + 1]
        bo = "little" if flags & 1 else "big"
        ln = int.from_bytes(payload[i + 2:i + 4], bo)
        b = i + 4
        if sid in (0x15, 0x16) and b + 20 <= len(payload):
            writer = payload[b + 8:b + 12].hex()
            seq = (int.from_bytes(payload[b + 12:b + 16], bo, signed=True) << 32) + int.from_bytes(payload[b + 16:b + 20], bo)
            if sid == 0x15:
                return writer, seq, 1, 1, 0, 0
            if b + 32 <= len(payload):
                fs = int.from_bytes(payload[b + 20:b + 24], bo); fn = int.from_bytes(payload[b + 24:b + 26], bo)
                fsz = int.from_bytes(payload[b + 26:b + 28], bo); ss = int.from_bytes(payload[b + 28:b + 32], bo)
                return writer, seq, fs, fn, fsz, ss
            return None
        if ln == 0:
            return None
        i = b + ln
    return None


def iter_pcap(path):
    """(t_ns, src ip, sport, dport, udp payload length, IP packet bytes) of every captured UDP datagram (first IP fragment;
    non-first fragments carry no UDP header and were skipped by the text loader as well).  Ethernet with/without VLAN tags
    and Linux cooked captures; microsecond or nanosecond pcap."""
    import struct
    with open(path, "rb") as f:
        gh = f.read(24)
        magic = struct.unpack("<I", gh[:4])[0]
        e, nano = {0xa1b2c3d4: ("<", False), 0xd4c3b2a1: (">", False), 0xa1b23c4d: ("<", True), 0x4d3cb2a1: (">", True)}[magic]
        link = struct.unpack(e + "I", gh[20:24])[0]
        rec = struct.Struct(e + "IIII")
        while True:
            h = f.read(16)
            if len(h) < 16:
                return
            ts, tf, incl, _ = rec.unpack(h)
            d = f.read(incl)
            if link == 1:
                et, off = int.from_bytes(d[12:14], "big"), 14
                while et in (0x8100, 0x88A8) and off + 4 <= len(d):
                    et, off = int.from_bytes(d[off + 2:off + 4], "big"), off + 4
            elif link == 113:
                et, off = int.from_bytes(d[14:16], "big"), 16
            else:
                continue
            if et != 0x0800:
                continue
            ip = d[off:]
            if len(ip) < 28 or ip[9] != 17 or (int.from_bytes(ip[6:8], "big") & 0x1FFF):
                continue
            ihl = (ip[0] & 15) * 4
            u = ip[ihl:ihl + 8]
            yield (ts * 1_000_000_000 + (tf if nano else tf * 1000), "%d.%d.%d.%d" % tuple(ip[12:16]),
                   int.from_bytes(u[0:2], "big"), int.from_bytes(u[2:4], "big"), int.from_bytes(u[4:6], "big") - 8, ip)


def load_messages(path):
    """stream key (src ip, dport, writer id) -> [(t_complete_ns, t_first_ns, size, rtps seq)] of completed messages."""
    streams = {}
    sports = {}               # stream key -> {source port: count}  (BIG3 10-24: the producer's fixed participant port identifies the sender)
    frag = {}                 # (src ip, sport, dport, prefix, writer, seq) -> [first_t, set(fragments), total, size]
    done = set()
    cur, hexs = None, []

    def flush():
        if cur is None:
            return
        process(*cur, bytes.fromhex("".join(hexs)))

    def process(t, s, sp, dp, ln, raw):
        if len(raw) < 48:
            return
        pl = raw[28:]
        r = rtps_data(pl)
        if r is None:
            return
        writer, seq, fs, fn, fsz, ss = r
        prefix = pl[8:20].hex()
        key = (s, dp, prefix, writer, seq)          # no source port: a retransmission may leave another socket
        if key in done:
            return
        sp_cnt = sports.setdefault((s, dp, prefix, writer), {}); sp_cnt[sp] = sp_cnt.get(sp, 0) + 1
        if fsz == 0:                                   # unfragmented DATA
            streams.setdefault((s, dp, prefix, writer), []).append((t, t, ln, seq)); done.add(key); return
        total = (ss + fsz - 1) // fsz
        e = frag.setdefault(key, [t, set(), total, ss])
        e[1].update(range(fs, fs + fn))
        if len(e[1]) >= e[2]:
            streams.setdefault((s, dp, prefix, writer), []).append((t, e[0], ss, seq)); done.add(key); del frag[key]
    if path.endswith(".pcap"):          # 10-25: read the capture directly (the tcpdump -x text was 3x the pcap, 14 GB for ES2)
        for t_ns, s, sp, dp, ln, raw in iter_pcap(path):
            process(t_ns, s, sp, dp, ln, raw)
        lines = ()
    else:
        lines = open(path, errors="replace")
    for line in lines:
        m = HDR_RE.match(line)
        if m:
            flush()
            t, s, sp, d, dp, ln = m.groups()
            cur, hexs = (int(float(t) * 1e9), s, int(sp), int(dp), int(ln)), []
        elif line.lstrip().startswith("0x"):
            hexs.append(line.split(":", 1)[1].replace(" ", "").strip())
        else:
            flush(); cur = None
    flush()
    for v in streams.values():
        v.sort()
    load_messages.sports = {k: max(c, key=c.get) for k, c in sports.items()}   # dominant source port per stream
    return streams


def main(d, pipeline_json):
    pj = json.load(open(pipeline_json))
    tasks, flows, locals_, sched = pj["tasks"], pj["flows"], pj["locals"], pj["sched_us"]
    pidx = pj["participant_index"]
    # roles / job-log files from the JSON itself (BIG2, 10-21: 25 tasks; the 14-task instance gives the same map as
    # the fixed tables above): <role>_<host>.csv, in the host's sub-directory for es2 / rs
    role_file = {}
    for t, v in tasks.items():
        if t == "dag":
            continue
        h = HOST_KEY[v["cu"].split(":")[0]]
        ROLE.setdefault(t, t)
        role_file[t] = f"{ROLE[t]}_{h}.csv" if h == "cnc" else f"{h}/{ROLE[t]}_{h}.csv"
    jobs = {}
    for role, f in role_file.items():
        p = os.path.join(d, f)
        if os.path.exists(p):
            jobs[role] = sorted((int(r["start_ns"]), int(r["end_ns"]), int(r["planned_ns"]) // H_NS, int(r["release_idx"]),
                                 int(r["exec_us"]), int(r["late_us"])) for r in csv.DictReader(open(p)) if all(r.get(k) for k in ("start_ns", "end_ns", "planned_ns", "release_idx", "exec_us", "late_us")))   # BIG3: skip unfinished rows
    jobs = {r: js for r, js in jobs.items() if js}   # BIG3: drop roles whose log has no complete row
    starts = {r: [j[0] for j in js] for r, js in jobs.items()}
    ends = {r: [j[1] for j in js] for r, js in jobs.items()}
    n_jobs = {r: len({j[3] for j in js}) for r, js in jobs.items()}

    def host_of(task):
        return HOST_KEY[tasks[task]["cu"].split(":")[0]]

    def ip_of(task):
        return [ip for ip, h in IP_HOST.items() if h == host_of(task)][0]

    def port_of(task):
        return 7411 + 2 * pidx[host_of(task)][ROLE[task]]

    def phase_of(flow):          # planned arrival of job 0 at the consumer, us in the hyperperiod
        f = flows[flow]
        return (sched[f"{flow}.0@{f['route'][-1]}"] + f["length"]) % 100000

    # producer identity (BIG3 10-24): <role>_<host>.log has "node: /<name>", gid_map_es2.txt (ros2 topic info -v during
    # the run) has every publisher's GID with its node name -> the set of GUID prefixes a task publishes from
    node_of_role = {}        # role -> list of node names (10-25: a GROUP process (tt_load --group) logs several "node:" lines;
    part_prefix = {}         # all its nodes share the process's one DDS participant, so their prefixes are merged)
    for role, f in role_file.items():
        lp = os.path.join(d, f[:-4] + ".log")
        if os.path.exists(lp):
            for line in open(lp, errors="replace"):
                m = re.search(r"^\s*node:\s*(/\S+)", line)
                if m:
                    node_of_role.setdefault(role, []).append(m.group(1))
                # 10-25 (plan 7.1 G): tt_load prints its participant's GUID prefix -> attribution without the GID dump
                mp = re.search(r"^participant prefix: ([0-9a-f]{24})", line)
                if mp:
                    part_prefix[role] = mp.group(1)
    prefixes_of_node = {}
    gp = os.path.join(d, "gid_map_es2.txt")
    if os.path.exists(gp):
        name = ns = None
        for line in open(gp, errors="replace"):
            m = re.search(r"Node name:\s*(\S+)", line)
            if m: name = m.group(1); continue
            m = re.search(r"Node namespace:\s*(\S+)", line)
            if m: ns = m.group(1); continue
            m = re.search(r"GID:\s*([0-9a-f.]+)", line)
            if m and name:
                full = ("/" if ns in (None, "/") else ns.rstrip("/") + "/") + name
                prefixes_of_node.setdefault(full, set()).add(m.group(1).replace(".", "")[:24])
    prefixes_of_role = {r: set().union(*(prefixes_of_node.get(n, set()) for n in ns)) for r, ns in node_of_role.items()}
    for r, pfx in part_prefix.items():
        prefixes_of_role.setdefault(r, set()).add(pfx)
    print(f"producer identity: {len(node_of_role)} roles with node names, {len(prefixes_of_node)} nodes in the GID map, "
          f"{len(part_prefix)} roles with a printed participant prefix, "
          f"{sum(1 for v in prefixes_of_role.values() if v)} roles with known prefixes")
    # streams from the captures, matched to flows
    streams, sport_of = {}, {}
    for ch, cf in CAP_FILE.items():
        p = os.path.join(d, cf)
        if "--pcap" in sys.argv and os.path.exists(p[:-4] + ".pcap"):
            p, cf = p[:-4] + ".pcap", cf[:-4] + ".pcap"
        if not os.path.exists(p):
            print("missing capture", cf); continue
        st = load_messages(p)
        for (s, dp, pre, w), ms in st.items():
            if dp % 2 == 0:
                continue                           # even ports = discovery traffic
            streams[(ch, s, dp, pre, w)] = ms
            sport_of[(ch, s, dp, pre, w)] = load_messages.sports.get((s, dp, pre, w), 0)
        print(f"capture {cf}: {sum(len(v) for v in st.values())} messages in {len(st)} streams")
    if "--streams" in sys.argv:
        print("\nstreams (consumer host, sender, consumer port, writer id): n, phase med us, size med B")
        for key, ms in sorted(streams.items()):
            ph = sorted(((m[0] % H_NS) // 1000) for m in ms); sz = sorted(m[2] for m in ms)
            print(f"  {key[0]:3s} {key[1]:14s} {key[2]:5d} {key[3][:8]} {key[4]}  n={len(ms):5d}  phase {ph[len(ph)//2]:6d}  size {sz[len(sz)//2]:6d}")

    def planned_phases(flow):     # planned arrival of every job of the flow at the consumer, us in the hyperperiod
        f = flows[flow]
        return [(sched[f"{flow}.{k}@{f['route'][-1]}"] + f["length"]) % 100000 for k in range(100000 // tasks[f["src"]]["T"])]

    def score(flow, ms):
        """mean distance of the stream's arrivals to the nearest planned arrival (phase dominates), size as tie-break"""
        pp = planned_phases(flow)
        tot = 0.0
        for m in ms[::max(1, len(ms) // 200)]:
            ph = (m[0] % H_NS) // 1000
            tot += min(min(abs(ph - p), 100000 - abs(ph - p)) for p in pp)
        n = len(ms[::max(1, len(ms) // 200)])
        size = sorted(m[2] for m in ms)[len(ms) // 2]
        span = max(1, ms[-1][0] // H_NS - ms[0][0] // H_NS + 1)          # hyperperiods covered by the stream
        rate = len(ms) / span / len(pp)                                   # messages per producer job
        return (tot / n / 100000 + 0.02 * abs(math.log((size + 1) / (flows[flow]["bytes"] + 1)))
                + 0.02 * abs(math.log(max(rate, 1e-3))))

    # global greedy assignment of streams to flows (best scores first), one stream per flow
    pairs = []
    # 10-25 (TBBIG3G_12): once the producer's participant is known, its writers to the consumer port also include
    # heartbeat / parameter / discovery-info streams with a few dozen messages; such a stream can sit closer to the planned
    # phase than the real data stream (an unshaped class-5 grid, or a 112-B object list planned as 8.6 KB) and won the
    # assignment.  Only writers with at least 30 % of the busiest writer's message count of that participant are candidates.
    busiest = {}
    for key, ms in streams.items():
        busiest[key[:4]] = max(busiest.get(key[:4], 0), len(ms))
    for name, f in flows.items():
        ch, s, dp = host_of(f["dst"]), ip_of(f["src"]), port_of(f["dst"])
        for key, ms in streams.items():
            if key[:3] == (ch, s, dp) and len(ms) >= 10:
                if key[3] in prefixes_of_role.get(f["src"], set()) and len(ms) < 0.3 * busiest[key[:4]]:
                    continue
                # writer 0x00000403 is the participant's ros_discovery_info (one per process, size ~ number of endpoints,
                # sent to every peer): never an application flow (it beat g_plan's 13-KB trajectory in TBBIG3G_12)
                if key[4] == "00000403":
                    continue
                # BIG3 (10-24): several producers publish to the same consumer at the same rate and size (sf and pred ->
                # cruise in TBBIG3_15); the producer's participant has a fixed unicast port (7411 + 2*index), so a stream
                # sent from another port than the flow's producer is penalised far beyond any phase/size distance
                known = prefixes_of_role.get(f["src"], set())
                pen = (0.0 if key[3] in known else 1.0) if known else 0.0     # GID map available for this producer: other prefixes lose
                pairs.append((score(name, ms) + pen, name, key))
    pairs.sort()
    msgs, used, used_by = {}, set(), {}
    for sc, name, key in pairs:
        if name in msgs or key in used:
            continue
        msgs[name] = streams[key]; used.add(key); used_by[name] = key
    print("\nstream chosen per flow (score, sender, consumer port, participant/writer, n, phase med us, size med B):")
    for name, key in used_by.items():
        ms = streams[key]; ph = sorted(((m[0] % H_NS) // 1000) for m in ms); sz = sorted(m[2] for m in ms)
        sc = min(sc for sc, nm, k in pairs if nm == name and k == key)
        print(f"  {name:10s} {sc:.4f} {key[1]:14s} {key[2]:5d} {key[3][:8]}/{key[4]}  n={len(ms):5d}  phase {ph[len(ph)//2]:6d}  size {sz[len(sz)//2]:6d}"
              + ("" if not prefixes_of_role.get(flows[name]["src"]) else ("   [producer prefix ok]" if key[3] in prefixes_of_role[flows[name]["src"]] else "   <-- NOT the producer's prefix")))
    for name in flows:
        if name not in msgs:
            print(f"  no stream for flow {name}; candidates (score, sender, port, writer, n, phase, size):")
            for sc, nm, key in pairs:
                if nm == name:
                    ms = streams[key]; ph = sorted(((m[0] % H_NS) // 1000) for m in ms); sz = sorted(m[2] for m in ms)
                    taken = [n for n, k in used_by.items() if k == key]
                    print(f"      {sc:.4f} {key[1]} {key[2]} {key[3][:8]}/{key[4]} n={len(ms)} phase {ph[len(ph)//2]} size {sz[len(sz)//2]}"
                          + (f"  (taken by {taken[0]})" if taken else ""))
            msgs[name] = []
    arr_last = {name: [m[0] for m in ms] for name, ms in msgs.items()}
    # the analysed window comes from the streams that cover the run: a stream with few messages (a flow whose frames
    # were mostly lost, or a mis-matched short stream) must not collapse it (run TBBIG2_5: 22 messages -> -78 cycles)
    long_ms = [ms for ms in msgs.values() if len(ms) >= 0.2 * max(len(v) for v in msgs.values() if v)]
    first_msg = max(ms[0][0] for ms in long_ms)
    last_msg = min(ms[-1][0] for ms in long_ms)
    cyc_lo = max(max(min(j[2] for j in js) for js in jobs.values()), first_msg // H_NS) + TRIM
    cyc_hi = min(min(max(j[2] for j in js) for js in jobs.values()), last_msg // H_NS) - TRIM
    if cyc_hi <= cyc_lo:
        # BIG3 (10-24): flows that start late (odometry only after the localization initialised) made the stream-based
        # window empty (TBBIG3_16: -3122 cycles); fall back to the window covered by every job log, from the latest
        # stream start on (the late flows are then measured from the time they exist)
        lo_jobs = max(min(j[2] for j in js) for js in jobs.values()) + TRIM
        hi_jobs = min(max(j[2] for j in js) for js in jobs.values()) - TRIM
        starts_ = sorted(ms[0][0] // H_NS for ms in msgs.values() if ms and len(ms) >= 0.2 * max(len(v) for v in msgs.values() if v))
        cyc_lo = max(lo_jobs, starts_[-1] + TRIM) if starts_ else lo_jobs
        cyc_hi = hi_jobs
        if cyc_hi - cyc_lo < 300:        # still too short (a flow began near the end): the whole job-log window
            cyc_lo = lo_jobs
        print(f"(stream-based window empty; using job-log window from the latest stream start: {cyc_lo}..{cyc_hi})")
    # 10-25 (BIG3 plan 7.1 D): --lap=N[,margin_s] analyses only lap N of the bag: each lap is one repetition of the 30-s
    # recorded drive (sample-rosbag-1200s = 40 repetitions, shift LAP_S), the vehicle jumps back to the start at every lap
    # boundary; the window runs from margin_s (default 5: re-initialisation) after the jump to 1 s before the next one.
    # The bag role prints "bag: play starts at <UTC ns>" (chain_node.sh, patch_bag_wait.py) into rs/bag_rs.log.
    lap_arg = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--lap=")), None)
    if lap_arg:
        LAP_S = 29.98 / float(pj.get("bag_rate", 1.0))     # 10-28: the bag may be replayed faster (BIG3_BAG_RATE, tb3.make)
        nlap, margin = (lap_arg.split(",") + ["5"])[:2]
        nlap, margin = int(nlap), float(margin)
        bl = os.path.join(d, "rs", "bag_rs.log")
        t_bag = None
        if os.path.exists(bl):
            for line in open(bl, errors="replace"):
                mm = re.search(r"bag: play starts at (\d+)", line)
                if mm:
                    t_bag = int(mm.group(1)) + 37 * 10**9            # UTC -> TAI (the job tables are TAI)
        if t_bag is None:
            print(f"--lap={lap_arg}: no 'bag: play starts at' in {bl} -> default window")
        else:
            lo = (t_bag + int(((nlap - 1) * LAP_S + margin) * 1e9)) // H_NS + 1
            hi = (t_bag + int((nlap * LAP_S - 1.0) * 1e9)) // H_NS - 1
            print(f"lap {nlap}: bag started at TAI {t_bag}; default window {cyc_lo}..{cyc_hi} -> lap window {lo}..{hi}")
            cyc_lo, cyc_hi = lo, hi
    print(f"cycles analysed: {cyc_lo}..{cyc_hi} ({cyc_hi - cyc_lo + 1})")
    def planned_reads(task):
        """per job of `task`: the planned read (producer job index, negative = previous hyperperiod) of every incoming edge."""
        n = 100000 // tasks[task]["T"]
        ins = []
        for e, f in flows.items():
            if f["dst"] == task:
                np_ = 100000 // tasks[f["src"]]["T"]
                ins.append((e, np_, [sched[f"{e}.{k}@{f['route'][-1]}"] + f["length"] + DDS_RX for k in range(np_)]))
        for e, (src, dst) in locals_.items():
            if dst == task:
                np_ = 100000 // tasks[src]["T"]
                ins.append((e, np_, [sched[f"{src}.{k}"] + tasks[src]["C"] for k in range(np_)]))
        out = []
        for j in range(n):
            start = sched[f"{task}.{j}"]
            rd = {}
            for e, np_, av in ins:
                ks = [k for k in range(np_) if av[k] <= start] or [k - np_ for k in range(np_) if av[k] - 100000 <= start]
                rd[e] = (max(ks), np_)
            out.append(rd)
        return out

    def publishes_per_cycle(task):
        """jobs with new input per hyperperiod.  An Autoware node publishes from a callback, i.e. only when a job has a
        message it has not processed yet: the planned read of some incoming edge differs from the previous job's.
        Source tasks (no incoming edge) publish every job."""
        rd = planned_reads(task)
        if not rd or not rd[0] or task in TIMER_DRIVEN:
            return len(rd) or n_jobs.get(task, 1)
        cnt = 0
        for j in range(len(rd)):
            prev = rd[j - 1] if j else {e: (k - np_, np_) for e, (k, np_) in rd[-1].items()}
            cnt += any(rd[j][e][0] != prev[e][0] for e in rd[j])
        return cnt

    print("\nmessages per flow in the analysed cycles (expected = producer jobs with new input per cycle), arrival - planned (us), size:")
    for name, ms in msgs.items():
        sel = [m for m in ms if cyc_lo <= m[0] // H_NS <= cyc_hi]
        f = flows[name]
        exp = publishes_per_cycle(f["src"]) * (cyc_hi - cyc_lo + 1)
        pp = planned_phases(name)
        errs = sorted(min((((m[0] % H_NS) // 1000 - p + 50000) % 100000 - 50000 for p in pp), key=abs) for m in sel)
        sizes = sorted(m[2] for m in sel)
        flag = "" if len(sel) >= exp - 1 else "   <-- missing"        # -1: a message at the window edge
        print(f"  {name:10s} {f['src']:6s}->{f['dst']:6s} q{f['queue']} n={len(sel):5d} expected {exp:5d}"
              f"  arrival-planned med {errs[len(errs)//2] if errs else 0:6d} min {errs[0] if errs else 0:6d}"
              f" p99 {errs[int(.99 * len(errs))] if errs else 0:6d} max {errs[-1] if errs else 0:6d}"
              f"  size {sizes[len(sizes)//2] if sizes else 0:6d}{flag}")
        # per producer job (10-21, run TBBIG2_15): a flow's lateness is not one number - the frames of a single
        # job's windows can be late while the others are on time (veh jobs 0 and 2 vs 1 and 3 there)
        if "--perjob" in sys.argv and len(pp) > 1:
            byjob = {}
            for m in sel:
                ph = (m[0] % H_NS) // 1000
                k = min(range(len(pp)), key=lambda i: abs((ph - pp[i] + 50000) % 100000 - 50000))
                byjob.setdefault(k, []).append((ph - pp[k] + 50000) % 100000 - 50000)
            print("             per job (k: n, med, p99 us): " + "  ".join(
                f"{k}: {len(v)}, {sorted(v)[len(v)//2]}, {sorted(v)[int(.99*len(v))]}" for k, v in sorted(byjob.items())))

    def read_of(e, c_start):
        lst = arr_last[e]
        i = bisect.bisect_left(lst, c_start) - 1
        return msgs[e][i] if i >= 0 else None

    def producer_of(e, prod, c_start):
        if e in flows:
            m = read_of(e, c_start)
            if m is None:
                return -1
            return bisect.bisect_right(starts[prod], m[1]) - 1
        return bisect.bisect_right(ends[prod], c_start) - 1

    print("\nnode timing (cycles analysed): exec_us p99 / max, release jitter p99 / max (us)")
    for r, js in jobs.items():
        sel = [j for j in js if cyc_lo <= j[2] <= cyc_hi]
        ex = sorted(j[4] for j in sel); la = sorted(j[5] for j in sel)
        if ex:
            print(f"  {r:7s} n={len(ex):5d}  exec p99 {ex[int(.99 * len(ex))]:6d} max {ex[-1]:6d}   late p99 {la[int(.99 * len(la))]:4d} max {la[-1]:6d}")

    print("\nchains: data age of every sink job (ms)")
    for ch in pj["chains"]:
        try:
            name, tks, edges, L = ch["name"], ch["tasks"], ch["edges"], ch["L"] / 1000
            sink = tks[-1]
            ages, viol, fail, allp = [], [], {}, []
            for (s_start, s_end, cyc, ri, _, _) in jobs.get(sink, []):
                if not (cyc_lo <= cyc <= cyc_hi):
                    continue
                cur_start = s_start
                path = [(sink, cyc, ri, s_start)]
                src_start, ok = None, True
                for q in range(len(tks) - 1, 0, -1):
                    e, prod = edges[q - 1], tks[q - 1]
                    if prod == "dag":
                        m = read_of(e, cur_start)
                        if m is None:
                            ok = False; fail[e] = fail.get(e, 0) + 1; break
                        src_start = (m[0] // H_NS) * H_NS
                        path.append(("dag", m[0] // H_NS, 0))
                        break
                    i = producer_of(e, prod, cur_start)
                    if i < 0:
                        if e not in fail and "--why" in sys.argv:     # 10-25: first failure per chain/edge, why
                            m = read_of(e, cur_start) if e in flows else None
                            fm = msgs.get(e) or []
                            print(f"    why {name} {e}: consumer start {cur_start} ({tks[q]}), msgs {len(fm)} "
                                  f"[{fm[0][0] if fm else '-'} .. {fm[-1][0] if fm else '-'}], read {m[:2] if m else None}, "
                                  f"{prod} jobs {len(starts.get(prod, []))} first start {starts[prod][0] if starts.get(prod) else '-'}")
                        ok = False; fail[e] = fail.get(e, 0) + 1; break
                    p = jobs[prod][i]
                    path.append((prod, p[2], p[3], p[0]))
                    cur_start, src_start = p[0], p[0]
                if not ok or src_start is None:
                    continue
                da = (s_end - src_start) / MS
                ages.append(da)
                allp.append((da, path))
                if da > L:
                    viol.append((cyc, ri, round(da, 2), path))
            if ages:
                ages.sort()
                print(f"  {name:3s} {'->'.join(tks):52s} n={len(ages):4d} min {ages[0]:7.2f} med {ages[len(ages)//2]:7.2f} "
                      f"p99 {ages[int(.99*len(ages))]:7.2f} max {ages[-1]:7.2f}  L {L:4.0f}  violations {len(viol)}"
                      + (f"  (walk failed {fail})" if fail else ""))
                for v in viol[:3]:
                    print("      violation:", v[:3])
                if "--path" in sys.argv:      # 10-25: hops of the median sink job, start relative to the sink start (ms)
                    allp.sort(key=lambda x: x[0]); da, pth = allp[len(allp) // 2]; s0 = pth[0][3]
                    print("      median path: " + "  ".join(f"{h[0]}@{(h[3] - s0) / 1e6:+.0f}" for h in pth))
            else:
                print(f"  {name}: no measurable sink jobs {fail}")

        except KeyError as e:
            print(f"  {ch['name']}: no job log for role {e} (free / environment process), chain skipped")
    print("\nJLD realization: consumer jobs that read producer job k or later / measured  (oldest index read)")
    for e, k, l in pj["jlds"]:
        src, dst = (flows[e]["src"], flows[e]["dst"]) if e in flows else locals_[e]
        n_ok = n = 0
        worst = None
        for (c_start, c_end, cyc, ri, _, _) in jobs.get(dst, []):
            if ri != l or not (cyc_lo <= cyc <= cyc_hi):
                continue
            if src == "dag":
                m = read_of(e, c_start)
                if m is None:
                    continue
                idx = m[0] // H_NS - cyc
            else:
                i = producer_of(e, src, c_start)
                if i < 0:
                    continue
                p = jobs[src][i]
                idx = p[3] + (p[2] - cyc) * n_jobs[src]
            n += 1
            n_ok += idx >= k
            worst = idx if worst is None else min(worst, idx)
        flag = "" if n and n_ok == n else "   <-- "
        print(f"  {e:10s}({k}->{l}) {src:6s}->{dst:6s}: {n_ok:4d}/{n:4d}  oldest {worst}{flag}")
    # ---- sequence-number attribution (10-21): the RTPS sequence number counts the writer's messages; if every job of
    # the producer publishes exactly once, seq = job index + constant.  Anchor the constant on the first analysed
    # message (time-based attribution) and compare both attributions message by message.
    print("\nsequence-number attribution vs time-based (per flow): agree / messages, seq gaps (jobs that published nothing), first mismatch")
    for name in flows:
        ms = [m for m in msgs.get(name, []) if cyc_lo <= m[1] // H_NS <= cyc_hi]
        src = flows[name]["src"]
        if not ms or src == "dag" or src not in jobs:
            continue
        anchor = None
        agree = n = gaps = 0
        first_bad = None
        prev_seq = None
        for m in ms:
            i = producer_of(name, src, m[1] + 1)         # job running when the first fragment was sent
            if i < 0:
                continue
            j = jobs[src][i]
            job_abs = j[3] + j[2] * n_jobs[src]           # absolute job index
            if anchor is None:
                anchor = job_abs - m[3]
            if prev_seq is not None and m[3] - prev_seq > 1:
                gaps += m[3] - prev_seq - 1
            prev_seq = m[3]
            n += 1
            if m[3] + anchor == job_abs:
                agree += 1
            elif first_bad is None:
                first_bad = (m[3], m[3] + anchor - j[2] * n_jobs[src], j[3], j[2])
        print(f"  {name:10s} {src:6s}: {agree:5d}/{n:5d}  seq gaps {gaps:4d}" + (f"  first mismatch: seq {first_bad[0]} -> job {first_bad[1]} by seq, {first_bad[2]} by time (cycle {first_bad[3]})" if first_bad else ""))
    # the matched data, for plotting (plot_chains_tb.py): jobs[role] = [(start_ns, end_ns, cycle, release_idx, exec_us,
    # late_us)], msgs[flow] = [(t_last_fragment_ns, t_first_fragment_ns, size)], analysed cycle range
    return dict(jobs=jobs, msgs=msgs, cyc_lo=cyc_lo, cyc_hi=cyc_hi, pj=pj)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
